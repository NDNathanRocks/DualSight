"""One small generated file per supported type, each carrying a distinct fact, with a question and the expected answer.
Generated in code (no binary fixtures in the repo) with the same libraries the parser reads them with."""
import io

FACTS = {
    "txt": ("The mitochondrial matrix hosts the Krebs cycle, which yields 2 ATP per glucose molecule.",
            "How much ATP does the Krebs cycle yield per glucose?", "2 ATP"),
    "md": ("## Photosynthesis\nThe light reactions split water and release oxygen in the thylakoid membrane.",
           "Where do the light reactions of photosynthesis happen?", "thylakoid"),
    "html": ("<html><head><title>Plate tectonics</title><script>var x=1</script></head><body><h1>Plate tectonics</h1>"
             "<p>Oceanic crust is destroyed at subduction zones beneath continental plates.</p></body></html>",
             "Where is oceanic crust destroyed?", "subduction zones"),
    "docx": ("Mitosis has four phases: prophase, metaphase, anaphase and telophase.",
             "What are the four phases of mitosis?", "metaphase"),
    "pptx": ("Ohm's law states that voltage equals current multiplied by resistance.",
             "What does Ohm's law state?", "current multiplied by resistance"),
    "xlsx": ("Avogadro constant", "What is the value of the Avogadro constant?", "6.022e23"),
    "pdf": ("Newton's second law: force equals mass times acceleration.",
            "What is Newton's second law?", "mass times acceleration"),
    "png": ("Insulin lowers blood glucose levels", "What does insulin do to blood glucose?", "lowers blood glucose"),
}


def make_docx(text: str) -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Cell division", level=1)
    d.add_paragraph(text)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Phase", "Event"
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def make_pptx(text: str) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Electric circuits"
    slide.placeholders[1].text = text
    slide.shapes.add_textbox(Inches(1), Inches(5), Inches(4), Inches(1)).text_frame.text = "Units: volts, amperes, ohms"
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def make_xlsx(label: str) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Constants"
    ws.append(["Constant", "Value", "Unit"])
    ws.append([label, "6.022e23", "per mole"])
    ws.append(["Speed of light", "299792458", "m/s"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF with a real text layer (Helvetica), with a correct xref table."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def make_png(text: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1000, 160), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 40)
    except OSError:
        try:
            font = ImageFont.truetype("arial.ttf", 40)
        except OSError:
            font = ImageFont.load_default(size=40)
    ImageDraw.Draw(img).text((30, 50), text, fill="black", font=font)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def make_scanned_pdf(text: str) -> bytes:
    """An image-only PDF (no text layer), like a phone scan: forces the OCR path."""
    from PIL import Image

    png = Image.open(io.BytesIO(make_png(text)))
    page = Image.new("RGB", (1240, 1754), "white")
    page.paste(png, (100, 200))
    b = io.BytesIO()
    page.save(b, "PDF", resolution=150)
    return b.getvalue()


def fixture(kind: str) -> tuple[str, bytes, str, str]:
    """(filename, bytes, question, expected answer substring)."""
    text, question, answer = FACTS[kind]
    data = {
        "txt": lambda: text.encode(), "md": lambda: text.encode(), "html": lambda: text.encode(),
        "docx": lambda: make_docx(text), "pptx": lambda: make_pptx(text), "xlsx": lambda: make_xlsx(text),
        "pdf": lambda: make_pdf(text), "png": lambda: make_png(text),
    }[kind]()
    return f"notes.{kind}", data, question, answer
