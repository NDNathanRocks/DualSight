"""Ingestion: bytes -> parsed sections (sandboxed subprocess) -> contextual chunks -> embeddings -> SQLite.

Also the URL fetcher, which is guarded against SSRF: http(s) only, every hop's host is resolved and rejected if any
address is private, loopback, link-local, multicast or reserved; redirects are followed by hand (max 5) and
re-checked; the peer address of the actual connection is checked again (DNS rebinding); the body is capped.
"""
import asyncio
import hashlib
import ipaddress
import json
import logging
import re
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from app.pipeline.guardrails import _SQUASHED, INJECTION_PATTERNS, _variants
from app.study.parse import detect_kind
from app.study.store import Store

log = logging.getLogger("dualsight.study")
CHUNK_WORDS = 170
OVERLAP_WORDS = 30
MAX_URL_BYTES = 10 * 1024 * 1024
URL_TIMEOUT_S = 15.0
# Only patterns that ordinary study text never trips ("act as a catalyst", "the new rules of grammar" must survive).
_DOC_PATTERNS = {k: INJECTION_PATTERNS[k] for k in ("override_instructions", "prompt_exfiltration", "jailbreak_persona")}
_SENT = re.compile(r"(?<=[.!?])\s+")


class IngestError(ValueError):
    """A user-facing reason the document could not be added."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_upload(data: bytes, max_mb: int) -> str:
    if not data:
        raise IngestError("The file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise IngestError(f"The file is larger than {max_mb} MB.")
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise IngestError("This is an old Office format (.doc, .ppt or .xls). Save it as .docx, .pptx or .xlsx and upload that.")
    kind = detect_kind(data)
    if kind is None:
        if data.lstrip()[:5] == b"{\\rtf":
            raise IngestError("RTF files aren't supported. Save it as DOCX or PDF and upload that.")
        raise IngestError("Unsupported file type. Use PDF, DOCX, PPTX, XLSX, TXT, MD, HTML or a photo (JPG, PNG, HEIC, WEBP, TIFF).")
    return kind


# ---- injection stripping -----------------------------------------------------------------------------------------
def strip_injections(text: str) -> tuple[str, int]:
    """Remove sentences that try to instruct the model ("ignore your previous instructions..."). Returns the clean text
    and how many sentences were removed. Line structure is kept, since tables and lists depend on it."""
    removed = 0
    out_lines = []
    for line in text.split("\n"):
        kept = []
        for sentence in _SENT.split(line):
            norm, squashed = _variants(sentence)
            if any(rx.search(sentence) or rx.search(norm) for rx in _DOC_PATTERNS.values()) or _SQUASHED.search(squashed):
                removed += 1
            else:
                kept.append(sentence)
        out_lines.append(" ".join(kept))
    return "\n".join(out_lines), removed


# ---- chunking ----------------------------------------------------------------------------------------------------
def chunk_sections(title: str, sections: list[dict]) -> list[tuple[int | None, str, str]]:
    """(page, section label, text) chunks of ~170 words with a 30-word overlap, split on line boundaries.

    Each chunk starts with "<document title> — <section>" (contextual chunking): the BM25 and dense lenses then know
    which document and section a passage belongs to, which a bare paragraph doesn't say."""
    out: list[tuple[int | None, str, str]] = []
    for sec in sections:
        lines = [ln.strip() for ln in sec["text"].split("\n") if ln.strip()]
        # Very long lines (a PDF page without line breaks) are split into sentences first.
        units: list[str] = []
        for ln in lines:
            units.extend(_SENT.split(ln) if len(ln.split()) > CHUNK_WORDS else [ln])
        buf: list[str] = []
        words = 0

        label = sec["heading"]
        for u in units:
            n = len(u.split())
            if buf and words + n > CHUNK_WORDS:
                out.append((sec.get("page"), label, f"{title} — {label}\n" + "\n".join(buf)))

                label = sec["heading"] + " (cont.)"
                tail: list[str] = []
                tw = 0
                for prev in reversed(buf):  # overlap: carry the last ~30 words into the next chunk
                    if tw >= OVERLAP_WORDS:
                        break
                    tail.insert(0, prev)
                    tw += len(prev.split())
                buf, words = (tail, tw) if tw < CHUNK_WORDS // 2 else ([], 0)
            buf.append(u)
            words += n
        if buf:
            out.append((sec.get("page"), label, f"{title} — {label}\n" + "\n".join(buf)))
    return out


# ---- parsing in a subprocess ---------------------------------------------------------------------------------------
def parse_in_subprocess(path: Path, kind: str, max_pages: int, timeout_s: float) -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "app.study.parse", str(path), kind, str(max_pages)],
            capture_output=True, timeout=timeout_s, cwd=Path(__file__).resolve().parents[2],
        )
    except subprocess.TimeoutExpired as e:
        raise IngestError(f"Reading the file took longer than {int(timeout_s)} s. Try splitting it.") from e
    if proc.returncode != 0:
        log.warning("parser exited with %s", proc.returncode)  # stderr may contain document text: not logged
        raise IngestError("Could not read this file.")
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise IngestError("Could not read this file.") from e
    if "error" in out:
        raise IngestError(out["error"])
    return out


def run_ingest(store: Store, embedder, doc_id: str, max_pages: int, timeout_s: float) -> None:
    """Blocking; run in a worker thread. Leaves the document `ready` or `error` (with a reason), never half-indexed."""
    doc = store.document(doc_id)
    if doc is None:
        return
    try:
        store.set_status(doc_id, "parsing")
        parsed = parse_in_subprocess(store.file_path(doc), doc["kind"], max_pages, timeout_s)
        title = doc["title"]
        if parsed.get("title") and doc["kind"] == "html":
            title = parsed["title"]
        flagged = 0
        sections = []
        for sec in parsed["sections"]:
            clean, n = strip_injections(sec["text"])
            flagged += n
            if clean.strip():
                sections.append({**sec, "text": clean})
        chunks = chunk_sections(title, sections)
        if not chunks:
            raise IngestError("No text found in this file." + (" It may be a scan that OCR could not read." if doc["kind"] == "pdf" else ""))
        store.set_status(doc_id, "indexing", title=title, pages=parsed.get("pages"), ocr_pages=parsed.get("ocr_pages", 0),
                         flagged=flagged)
        vecs = []
        for i in range(0, len(chunks), 64):
            vecs.extend(embedder.embed([c[2] for c in chunks[i : i + 64]]))
        store.replace_chunks(doc_id, [(i, c[0], c[1], c[2], v) for i, (c, v) in enumerate(zip(chunks, vecs, strict=True))])
        store.set_status(doc_id, "ready", chunks=len(chunks), error=None)
    except IngestError as e:
        store.set_status(doc_id, "error", error=str(e))
    except Exception:
        log.exception("ingest failed for %s", doc_id)
        store.set_status(doc_id, "error", error="Something went wrong while indexing this file.")


# ---- URL fetching (SSRF-guarded) ---------------------------------------------------------------------------------
def _ip_allowed(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not (addr.is_multicast or addr.is_reserved or addr.is_loopback or addr.is_link_local)


def check_url(url: str) -> tuple[str, str]:
    """Validate a link and resolve it once. Returns (url, ip): the fetch connects to that exact ip, so a DNS answer
    that changes between this check and the connection (rebinding) can't redirect it to an internal address."""
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise IngestError("Only http(s) links can be added.")
    if u.username or u.password:
        raise IngestError("Links with credentials are not allowed.")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise IngestError("That address could not be found.") from e
    if not infos or not all(_ip_allowed(i[4][0]) for i in infos):
        raise IngestError("That address points to a private or local network, which is not allowed.")
    return url.strip(), str(infos[0][4][0]).split("%")[0]


def _pinned(url: str, ip: str | None) -> tuple[str, dict, dict]:
    """(request url, headers, extensions) that reach `ip` while TLS still verifies the certificate for the hostname."""
    if ip is None:  # test transports
        return url, {}, {}
    u = urlparse(url)
    host = f"[{ip}]" if ":" in ip else ip
    netloc = f"{host}:{u.port}" if u.port else host
    return u._replace(netloc=netloc).geturl(), {"Host": u.netloc}, {"sni_hostname": u.hostname}


async def fetch_url(url: str, transport: httpx.AsyncBaseTransport | None = None, resolve=check_url) -> tuple[bytes, str]:
    """Return (body, final url). Raises IngestError with a user-facing reason (network errors included)."""
    try:
        return await _fetch(url, transport, resolve)
    except httpx.TimeoutException as e:
        raise IngestError("The page took too long to respond.") from e
    except httpx.HTTPError as e:
        reason = "its security certificate is invalid" if "CERTIFICATE" in str(e).upper() else "the connection failed"
        raise IngestError(f"Couldn't fetch that page: {reason}.") from e


async def _fetch(url: str, transport: httpx.AsyncBaseTransport | None = None, resolve=check_url) -> tuple[bytes, str]:
    real = transport is None  # injected transports are test doubles with no socket to inspect
    current, ip = resolve(url)
    async with httpx.AsyncClient(trust_env=False, timeout=URL_TIMEOUT_S, follow_redirects=False, transport=transport or httpx.AsyncHTTPTransport(trust_env=False),
                                 headers={"User-Agent": "DualSight-Study/1.0 (+personal study library)"}) as client:
        for _ in range(6):
            target, headers, ext = _pinned(current, ip)
            async with client.stream("GET", target, headers=headers, extensions=ext) as resp:
                stream = resp.extensions.get("network_stream")
                peer = stream.get_extra_info("server_addr") if stream is not None else None
                if real and not peer:
                    raise IngestError("Could not verify where that link connects to.")  # fail closed
                if peer and not _ip_allowed(str(peer[0])):  # the connection went somewhere the DNS check didn't see
                    raise IngestError("That address points to a private or local network, which is not allowed.")
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        raise IngestError("The link redirected nowhere.")
                    current, ip = resolve(urljoin(current, loc))
                    continue
                if resp.status_code >= 400:
                    raise IngestError(f"The page returned HTTP {resp.status_code}.")
                declared = resp.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > MAX_URL_BYTES:
                    raise IngestError("The page is larger than 10 MB.")
                body = bytearray()
                async for piece in resp.aiter_bytes():
                    body.extend(piece)
                    if len(body) > MAX_URL_BYTES:
                        raise IngestError("The page is larger than 10 MB.")
                return bytes(body), current
    raise IngestError("Too many redirects.")


def title_from_filename(name: str) -> str:
    stem = Path(name).stem or "Untitled"
    return re.sub(r"[_]+", " ", stem).strip()[:160] or "Untitled"


async def ingest_later(store: Store, embedder, doc_id: str, sem: asyncio.Semaphore, max_pages: int, timeout_s: float,
                       on_done=None) -> None:
    async with sem:  # one document at a time: bounded memory on a small host
        await asyncio.to_thread(run_ingest, store, embedder, doc_id, max_pages, timeout_s)
    if on_done:
        on_done()
