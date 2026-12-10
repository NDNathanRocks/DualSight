"""Document parsing for the study library. Free, local, CPU-only.

    PDF   pypdfium2 text layer; pages with no text layer (scans, photos) go through RapidOCR
    DOCX  python-docx (headings become sections, tables become rows)
    PPTX  python-pptx (one section per slide, speaker notes included)
    XLSX  openpyxl (one section per sheet, rows as "a | b | c")
    PNG / JPEG / WEBP / HEIC / GIF / BMP   RapidOCR (screenshots, phone photos of notes or whiteboards)
    TIFF                RapidOCR on every page (multi-page scanner output)
    TXT / MD / HTML     decoded as UTF-8; Markdown headings and HTML text kept

The parent process detects the type from the file's bytes (never the extension) and runs this module in a
subprocess with a timeout (`python -m app.study.parse <path> <kind> <max_pages>`), so a malformed or hostile file
can at worst kill its own process. Output is one JSON object on stdout.
"""
import io
import json
import re
import sys
import zipfile
from html.parser import HTMLParser
from typing import Any

KINDS = ("pdf", "docx", "pptx", "xlsx", "image", "text", "html")
OCR_MIN_CHARS = 30  # a PDF page with less text than this is treated as a scan
MAX_OCR_PAGES = 80
MAX_SHEET_ROWS = 2000


# HEIC/HEIF: an ISO-BMFF "ftyp" box with an image brand. iPhones save photos as HEIC by default.
_HEIF_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1")


def _image_format(data: bytes) -> str | None:
    """Raster image format from magic bytes: png, jpeg, webp, heif, tiff, gif or bmp. None if not an image we read."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS:
        return "heif"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:2] == b"BM" and len(data) > 26:
        return "bmp"
    return None


def detect_kind(data: bytes) -> str | None:
    """File type from magic bytes. None means unsupported (legacy .doc/.ppt, archives, executables, ...)."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
        except zipfile.BadZipFile:
            return None
        if "word/document.xml" in names:
            return "docx"
        if "ppt/presentation.xml" in names:
            return "pptx"
        if "xl/workbook.xml" in names:
            return "xlsx"
        return None
    if _image_format(data):
        return "image"
    if data.lstrip()[:5] == b"{\\rtf":
        return None  # RTF decodes as text but is mostly control words; check_upload explains how to convert it
    head = data[:4096]
    if b"\x00" in head:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1252")
        except UnicodeDecodeError:
            return None
    sample = text[:4000]
    printable = sum(ch.isprintable() or ch in "\n\r\t" for ch in sample)
    if sample and printable / len(sample) < 0.95:
        return None  # binary that happens to decode
    if re.match(r"\s*(<!doctype html|<html)", text[:500], re.I):
        return "html"
    return "text"


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


# ---- OCR ---------------------------------------------------------------------------------------------------------
_ENGINE = None


def _ocr_engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr import RapidOCR

        _ENGINE = RapidOCR()
    return _ENGINE


def ocr_image(img) -> str:
    """OCR a PIL image or numpy array into reading-order lines (top to bottom, then left to right)."""
    import numpy as np

    arr = np.asarray(img.convert("RGB")) if hasattr(img, "convert") else img
    result = _ocr_engine()(arr)
    if result is None or result.boxes is None or not result.txts:
        return ""
    items = []
    for box, txt, score in zip(result.boxes, result.txts, result.scores, strict=False):
        if score < 0.5 or not txt.strip():
            continue
        y = float(min(p[1] for p in box))
        x = float(min(p[0] for p in box))
        h = float(max(p[1] for p in box)) - y
        items.append((y, x, h, txt.strip()))
    items.sort()
    lines: list[list[tuple[float, str]]] = []
    last_y, last_h = -1e9, 0.0
    for y, x, h, txt in items:
        if lines and abs(y - last_y) < max(6.0, 0.5 * last_h):
            lines[-1].append((x, txt))
        else:
            lines.append([(x, txt)])
            last_y, last_h = y, h
    return "\n".join(" ".join(t for _, t in sorted(line)) for line in lines)


def _guard_images() -> None:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = 40_000_000  # Pillow raises DecompressionBombError past 2x this (an 8000x10000 photo)


def _shrink(img, max_side: int = 2400):
    w, h = img.size
    scale = max_side / max(w, h)
    return img.resize((int(w * scale), int(h * scale))) if scale < 1 else img


# ---- parsers -----------------------------------------------------------------------------------------------------
def parse_pdf(data: bytes, max_pages: int) -> dict[str, Any]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    n = len(pdf)
    if n > max_pages:
        raise ValueError(f"PDF has {n} pages; the limit is {max_pages}. Split it into parts.")
    sections, ocr_pages = [], 0
    for i in range(n):
        page = pdf[i]
        text = page.get_textpage().get_text_range() or ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(text.strip()) < OCR_MIN_CHARS and ocr_pages < MAX_OCR_PAGES:
            w, h = page.get_size()  # points; never render a bitmap larger than ~2400 px on its long side
            img = page.render(scale=max(0.1, min(2.0, 2400 / max(w, h, 1)))).to_pil()
            ocr = ocr_image(_shrink(img))
            if len(ocr.strip()) > len(text.strip()):
                text, ocr_pages = ocr, ocr_pages + 1
        if text.strip():
            sections.append({"page": i + 1, "heading": f"Page {i + 1}", "text": text})
    return {"pages": n, "sections": sections, "ocr_pages": ocr_pages}


def parse_docx(data: bytes, max_pages: int) -> dict[str, Any]:
    import docx

    d = docx.Document(io.BytesIO(data))
    sections: list[dict] = []
    heading, buf = "Introduction", []

    def flush() -> None:
        if buf:
            sections.append({"page": None, "heading": heading, "text": "\n".join(buf)})

    body = d.element.body
    for el in body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = docx.text.paragraph.Paragraph(el, d)
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            if style.lower().startswith(("heading", "title")):
                flush()
                heading, buf = t[:120], []
            else:
                buf.append(t)
        elif tag == "tbl":
            table = docx.table.Table(el, d)
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                cells = [c for i, c in enumerate(cells) if c and (i == 0 or c != cells[i - 1])]  # merged cells repeat
                if cells:
                    buf.append("| " + " | ".join(cells) + " |")
    flush()
    return {"pages": None, "sections": sections, "ocr_pages": 0}


def parse_pptx(data: bytes, max_pages: int) -> dict[str, Any]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    sections = []
    for i, slide in enumerate(prs.slides, start=1):
        if i > max_pages:
            break
        title = ""
        lines: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = "\n".join(p.text for p in shape.text_frame.paragraphs if p.text.strip())
                if not t:
                    continue
                if shape == getattr(slide.shapes, "title", None) and not title:
                    title = t.split("\n")[0][:120]
                else:
                    lines.append(t)
            elif getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    lines.append("| " + " | ".join(c.text.strip() for c in row.cells) + " |")
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
            if notes:
                lines.append(f"Speaker notes: {notes}")
        if title or lines:
            sections.append({"page": i, "heading": f"Slide {i}" + (f": {title}" if title else ""), "text": "\n".join(lines) or title})
    return {"pages": len(prs.slides), "sections": sections, "ocr_pages": 0}


def parse_xlsx(data: bytes, max_pages: int) -> dict[str, Any]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sections = []
    for ws in wb.worksheets:
        lines = []
        for n, row in enumerate(ws.iter_rows(values_only=True)):
            if n >= MAX_SHEET_ROWS:
                lines.append(f"(sheet truncated after {MAX_SHEET_ROWS} rows)")
                break
            cells = ["" if v is None else str(v) for v in row]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                lines.append("| " + " | ".join(cells) + " |")
        if lines:
            sections.append({"page": None, "heading": f"Sheet: {ws.title}", "text": "\n".join(lines)})
    return {"pages": len(wb.worksheets), "sections": sections, "ocr_pages": 0}


def parse_image(data: bytes, max_pages: int) -> dict[str, Any]:
    from PIL import Image, ImageOps, ImageSequence

    if _image_format(data) == "heif":
        import pillow_heif

        pillow_heif.register_heif_opener()
    src = Image.open(io.BytesIO(data))
    # Multi-page TIFFs are scanner output: OCR each page. A GIF's later frames are animation, so read only the first.
    frames = ImageSequence.Iterator(src) if src.format == "TIFF" else [src]
    cap = min(max_pages, MAX_OCR_PAGES)
    sections, i = [], 0
    for i, frame in enumerate(frames, 1):
        if i > cap:
            break
        img = ImageOps.exif_transpose(frame).convert("RGB")  # phone photos carry their rotation in EXIF
        text = ocr_image(_shrink(img))
        if text.strip():
            sections.append({"page": i, "heading": "Image text (OCR)" if i == 1 else f"Page {i} (OCR)", "text": text})
    if not sections:
        raise ValueError("No readable text found in the image. Try a sharper photo taken straight on, in good light.")
    pages = min(i, cap)
    return {"pages": pages, "sections": sections, "ocr_pages": pages}


def parse_text(data: bytes, max_pages: int) -> dict[str, Any]:
    text = _decode(data).replace("\r\n", "\n")
    sections, heading, buf = [], "Text", []
    for line in text.split("\n"):
        m = re.match(r"^#{1,4}\s+(.*)", line)
        if m:
            if "\n".join(buf).strip():
                sections.append({"page": None, "heading": heading, "text": "\n".join(buf).strip()})
            heading, buf = m.group(1).strip()[:120], []
        else:
            buf.append(line)
    if "\n".join(buf).strip():
        sections.append({"page": None, "heading": heading, "text": "\n".join(buf).strip()})
    return {"pages": None, "sections": sections, "ocr_pages": 0}


class _HTMLText(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "aside"}
    BLOCK = {"p", "div", "li", "br", "tr", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "td", "th"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2", "h3") and not self.skip:
            self.out.append("\n## ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)


def parse_html(data: bytes, max_pages: int) -> dict[str, Any]:
    p = _HTMLText()
    p.feed(_decode(data))
    text = re.sub(r"[ \t]+", " ", "".join(p.out))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    out = parse_text(text.encode("utf-8"), max_pages)
    out["title"] = re.sub(r"\s+", " ", p.title).strip()[:200]
    return out


PARSERS = {"pdf": parse_pdf, "docx": parse_docx, "pptx": parse_pptx, "xlsx": parse_xlsx, "image": parse_image,
           "text": parse_text, "html": parse_html}


def parse_bytes(data: bytes, kind: str, max_pages: int = 400) -> dict[str, Any]:
    return PARSERS[kind](data, max_pages)


def main() -> None:
    _guard_images()
    path, kind, max_pages = sys.argv[1], sys.argv[2], int(sys.argv[3])
    if kind not in PARSERS:
        raise SystemExit(f"unknown kind {kind}")
    with open(path, "rb") as f:
        data = f.read()
    try:
        out = parse_bytes(data, kind, max_pages)
    except ValueError as e:
        out = {"error": str(e)}
    except Exception as e:  # noqa: BLE001 - reported to the parent as a parse failure, never a crash
        out = {"error": f"Could not read this file ({type(e).__name__})."}
    sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))


if __name__ == "__main__":
    main()
