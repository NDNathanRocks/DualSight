"""HTTP API for the private study library (`/api/study/...`). Every route except /status and /login needs the bearer
token from /login. Nothing here logs document text or questions."""
import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.config import Settings
from app.deps import RateLimiter
from app.sse import SSE_HEADERS, Emitter, sse_stream
from app.study import auth
from app.study.answer import LibraryIndex, ask
from app.study.cards import generate_cards
from app.study.ingest import IngestError, check_upload, fetch_url, ingest_later, sha256, title_from_filename
from app.study.llm import ProviderChain
from app.study.store import Store

log = logging.getLogger("dualsight.study")
router = APIRouter(prefix="/study")
MAX_FILES_PER_UPLOAD = 20
_IMAGE_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
                (b"GIF89a", "image/gif"))
# HEIC, TIFF and BMP are served as downloads: most browsers can't display them inline.


def safe_type(kind: str, data: bytes) -> str:
    """Content type from the bytes we verified at upload, never from the filename: a file can only ever be served as
    a PDF, a raster image, plain text, or a download. (HTML is served as text, so it can't run.)"""
    if kind == "pdf" and data.startswith(b"%PDF-"):
        return "application/pdf"
    if kind == "image":
        for magic, t in _IMAGE_MAGIC:
            if data.startswith(magic):
                return t
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
    if kind in ("text", "html"):
        return "text/plain; charset=utf-8"
    return "application/octet-stream"


@dataclass
class StudyApp:
    settings: Settings
    store: Store
    embedder: Any
    llm: ProviderChain
    index: LibraryIndex
    sync: Any = None
    reranker: Any = None  # re-scores search candidates (AGENT_RERANKER; off by default)
    gate: Any = None  # second opinion before a refusal (STUDY_RERANKER)
    ingest_sem: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(1))
    tasks: set = field(default_factory=set)
    throttle: auth.LoginThrottle = field(default_factory=auth.LoginThrottle)
    ask_limiter: RateLimiter = field(default_factory=lambda: RateLimiter(30))

    def spawn(self, doc_id: str) -> None:
        s = self.settings
        t = asyncio.ensure_future(ingest_later(self.store, self.embedder, doc_id, self.ingest_sem,
                                               s.study_max_pages, s.study_parse_timeout_s))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)


def _app(request: Request) -> StudyApp:
    study = getattr(request.app.state, "study", None)
    if study is None:
        raise HTTPException(503, "The study library is not enabled on this server.")
    return study


def _collection(study: StudyApp, cid: str) -> dict:
    col = study.store.collection(cid)
    if col is None:
        raise HTTPException(404, "Collection not found")
    return col


def _document(study: StudyApp, doc_id: str) -> dict:
    doc = study.store.document(doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


Authed = Depends(auth.require)


# ---- session ---------------------------------------------------------------------------------------------------
@router.get("/status")
async def status(request: Request) -> dict:
    return {"enabled": getattr(request.app.state, "study", None) is not None}


class LoginBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
async def login(body: LoginBody, request: Request) -> dict:
    from app.api.race import client_key

    study = _app(request)
    key = auth.throttle_key(client_key(request))
    study.throttle.check(key)
    if not auth.check_password(study.settings, body.password):
        study.throttle.fail(key)
        await asyncio.sleep(0.5)
        raise HTTPException(401, "Wrong password.")
    study.throttle.ok(key)
    token, exp = await asyncio.to_thread(auth.issue, study.settings)
    return {"token": token, "expires": exp}


@router.get("/me", dependencies=[Authed])
async def me(request: Request) -> dict:
    study = _app(request)
    return {
        "providers": study.llm.status(),
        "sync": study.sync.status() if study.sync else None,
        "ingesting": len(study.tasks),
        "limits": {"max_upload_mb": study.settings.study_max_upload_mb, "max_pages": study.settings.study_max_pages},
    }


# ---- collections -----------------------------------------------------------------------------------------------
class NameBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.get("/collections", dependencies=[Authed])
async def collections(request: Request) -> list[dict]:
    return _app(request).store.collections()


@router.post("/collections", dependencies=[Authed])
async def create_collection(body: NameBody, request: Request) -> dict:
    return _app(request).store.create_collection(body.name.strip())


@router.patch("/collections/{cid}", dependencies=[Authed])
async def rename_collection(cid: str, body: NameBody, request: Request) -> dict:
    study = _app(request)
    _collection(study, cid)
    study.store.rename_collection(cid, body.name.strip())
    return {"ok": True}


@router.delete("/collections/{cid}", dependencies=[Authed])
async def delete_collection(cid: str, request: Request) -> dict:
    study = _app(request)
    _collection(study, cid)
    await asyncio.to_thread(study.store.delete_collection, cid)
    if not study.store.collections():  # never leave the app with nowhere to put documents
        study.store.create_collection("My course")
    return {"ok": True}


# ---- documents -------------------------------------------------------------------------------------------------
@router.get("/collections/{cid}/documents", dependencies=[Authed])
async def documents(cid: str, request: Request) -> list[dict]:
    study = _app(request)
    _collection(study, cid)
    return study.store.documents(cid)


@router.post("/collections/{cid}/documents", dependencies=[Authed])
async def upload(cid: str, request: Request, files: Annotated[list[UploadFile], File()]) -> list[dict]:
    study = _app(request)
    _collection(study, cid)
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(413, f"At most {MAX_FILES_PER_UPLOAD} files at a time.")
    limit = study.settings.study_max_upload_mb * 1024 * 1024
    out = []
    for f in files:
        name = (f.filename or "upload").replace("\\", "/").rsplit("/", 1)[-1][:200]
        data = await f.read(limit + 1)
        try:
            kind = check_upload(data, study.settings.study_max_upload_mb)
        except IngestError as e:
            out.append({"filename": name, "error": str(e)})
            continue
        sha = sha256(data)
        dup = study.store.find_duplicate(cid, sha)
        if dup and dup["status"] != "error":
            out.append({"filename": name, "id": dup["id"], "duplicate": True})
            continue
        if dup:
            study.store.delete_document(dup["id"])  # re-uploading a failed file retries it
        doc_id = study.store.add_document(cid, title_from_filename(name), name, kind, data, sha)
        study.spawn(doc_id)
        out.append({"filename": name, "id": doc_id})
    return out


class LinkBody(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


@router.post("/collections/{cid}/links", dependencies=[Authed])
async def add_link(cid: str, body: LinkBody, request: Request) -> dict:
    study = _app(request)
    _collection(study, cid)
    try:
        data, final = await fetch_url(body.url)
        kind = check_upload(data, study.settings.study_max_upload_mb)
    except IngestError as e:
        raise HTTPException(422, str(e)) from e
    sha = sha256(data)
    dup = study.store.find_duplicate(cid, sha)
    if dup and dup["status"] != "error":
        return {"id": dup["id"], "duplicate": True}
    if dup:
        study.store.delete_document(dup["id"])
    title = final.split("//", 1)[-1][:160]
    doc_id = study.store.add_document(cid, title, final[:200], kind, data, sha, source_url=final)
    study.spawn(doc_id)
    return {"id": doc_id}


@router.get("/documents/{doc_id}", dependencies=[Authed])
async def document(doc_id: str, request: Request) -> dict:
    study = _app(request)
    doc = _document(study, doc_id)
    doc.pop("sha256", None)
    return {**doc, "chunks": study.store.doc_chunks(doc_id)}


@router.get("/documents/{doc_id}/file", dependencies=[Authed])
async def document_file(doc_id: str, request: Request) -> Response:
    study = _app(request)
    doc = _document(study, doc_id)
    data = await asyncio.to_thread(study.store.file_path(doc).read_bytes)
    ctype = safe_type(doc["kind"], data)
    headers = {
        "Content-Security-Policy": "sandbox; default-src 'none'",  # a hostile file can't run script on this origin
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if ctype == "application/octet-stream":
        name = re.sub(r"[^\w.\- ]", "_", doc["filename"])[:120] or "document"
        headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return Response(data, media_type=ctype, headers=headers)


@router.post("/documents/{doc_id}/retry", dependencies=[Authed])
async def retry(doc_id: str, request: Request) -> dict:
    study = _app(request)
    doc = _document(study, doc_id)
    if doc["status"] != "error":
        raise HTTPException(409, "Only failed documents can be retried.")
    study.store.set_status(doc_id, "queued", error=None)
    study.spawn(doc_id)
    return {"ok": True}


@router.delete("/documents/{doc_id}", dependencies=[Authed])
async def delete_document(doc_id: str, request: Request) -> dict:
    study = _app(request)
    _document(study, doc_id)
    await asyncio.to_thread(study.store.delete_document, doc_id)
    return {"ok": True}


# ---- asking ----------------------------------------------------------------------------------------------------
class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    style: Literal["concise", "detailed", "simple"] = "concise"


@router.post("/collections/{cid}/ask", dependencies=[Authed])
async def ask_route(cid: str, body: AskBody, request: Request) -> StreamingResponse:
    study = _app(request)
    _collection(study, cid)
    if study.ask_limiter.check("me") is not None:
        raise HTTPException(429, "Slow down: at most 30 questions a minute.")
    em = Emitter("study")

    async def events():
        async for name, data in ask(study.store, study.index, study.llm, study.embedder, cid, body.question,
                                    body.style, study.reranker, study.gate):
            yield {"event": name, "data": data}

    return StreamingResponse(sse_stream(events(), em), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/collections/{cid}/history", dependencies=[Authed])
async def history(cid: str, request: Request) -> list[dict]:
    study = _app(request)
    _collection(study, cid)
    return study.store.history(cid, 50)


@router.delete("/collections/{cid}/history", dependencies=[Authed])
async def clear_history(cid: str, request: Request) -> dict:
    study = _app(request)
    _collection(study, cid)
    study.store.clear_history(cid)
    return {"ok": True}


# ---- flashcards ------------------------------------------------------------------------------------------------
class CardsBody(BaseModel):
    count: int = Field(default=15, ge=3, le=40)


@router.post("/documents/{doc_id}/cards", dependencies=[Authed])
async def make_cards(doc_id: str, body: CardsBody, request: Request) -> dict:
    study = _app(request)
    doc = _document(study, doc_id)
    if doc["status"] != "ready":
        raise HTTPException(409, "The document is still being processed.")
    return await generate_cards(study.store, study.llm, doc["collection_id"], doc_id, body.count)


@router.get("/collections/{cid}/cards", dependencies=[Authed])
async def due_cards(cid: str, request: Request) -> dict:
    study = _app(request)
    _collection(study, cid)
    return {"cards": study.store.due_cards(cid, 30), "stats": study.store.card_stats(cid)}


class ReviewBody(BaseModel):
    grade: Literal["again", "good", "easy"]


@router.post("/cards/{card_id}/review", dependencies=[Authed])
async def review(card_id: str, body: ReviewBody, request: Request) -> dict:
    out = _app(request).store.review(card_id, body.grade)
    if out is None:
        raise HTTPException(404, "Card not found")
    return out


@router.delete("/cards/{card_id}", dependencies=[Authed])
async def delete_card(card_id: str, request: Request) -> dict:
    _app(request).store.delete_card(card_id)
    return {"ok": True}


# ---- lifecycle ---------------------------------------------------------------------------------------------------
def build_study(settings: Settings, embedder) -> StudyApp | None:
    """Called from the app lifespan (in a worker thread). None when STUDY_PASSWORD is unset."""
    if not settings.study_password:
        return None
    if len(settings.study_password) < 10:
        raise RuntimeError("STUDY_PASSWORD must be at least 10 characters.")
    settings.study_data_dir.mkdir(parents=True, exist_ok=True)
    sync = None
    if settings.study_hf_repo and settings.study_hf_token:
        import os

        if os.environ.get("HF_HUB_OFFLINE", "0") not in ("0", "", "false", "False"):
            raise RuntimeError("STUDY_HF_REPO needs network access to Hugging Face: set HF_HUB_OFFLINE=0 for this deployment.")
        from app.study.sync import HubSync

        sync = HubSync(settings.study_hf_repo, settings.study_hf_token, settings.study_data_dir)
        sync.restore()
    store = Store(settings.study_data_dir)
    from app.agent.rerank import get_reranker

    def load(name: str, role: str):
        try:
            return get_reranker(name)
        except Exception:  # noqa: BLE001 - a missing model must never take the library down; it works without one
            log.warning("%s %r unavailable; continuing without it", role, name, exc_info=True)
            return None

    study = StudyApp(settings, store, embedder, ProviderChain(settings), LibraryIndex(store, embedder), sync,
                     load(settings.agent_reranker, "search reranker"), load(settings.study_reranker, "refusal check"))
    if not store.collections():
        store.create_collection("My course")
    if sync:
        sync.start(store)
    return study
