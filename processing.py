"""Document operations used by the /api/process endpoint.

Functions return a list of (filename, bytes, mime_type) tuples. Failures raise
ProcessingError with a message that is safe to display in the UI.
"""

from __future__ import annotations

import csv
import html
import io
import json
import mimetypes
import re
import unicodedata
import zipfile
from difflib import unified_diff
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree as ET

import pymupdf
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ProcessingError = ValueError


def _reader(data: bytes, password: str = "") -> PdfReader:
    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        result = reader.decrypt(password or "")
        if not result:
            raise ProcessingError("This PDF is password protected. Enter the correct password and try again.")
    return reader


def _writer_bytes(writer: PdfWriter) -> bytes:
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _pages(spec: str, total: int) -> list[int]:
    """Parse '1-3, 5, 8-' into zero-based page indices."""
    if not spec or not spec.strip():
        return list(range(total))
    pages: list[int] = []
    for part in re.split(r"[,;\s]+", spec.strip()):
        if not part:
            continue
        match = re.fullmatch(r"(\d+)?\s*-\s*(\d+)?", part)
        try:
            if match:
                start = int(match.group(1)) if match.group(1) else 1
                end = int(match.group(2)) if match.group(2) else total
                if start > end:
                    start, end = end, start
                pages.extend(range(start - 1, min(end, total)))
            else:
                n = int(part)
                if 1 <= n <= total:
                    pages.append(n - 1)
        except ValueError:
            continue
    seen: list[int] = []
    for p in pages:
        if p not in seen:
            seen.append(p)
    if not seen:
        raise ProcessingError("No valid pages were selected. Try something like 1-3, 5.")
    return seen


def _open_mupdf(data: bytes, password: str = "") -> pymupdf.Document:
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass and not doc.authenticate(password or ""):
        raise ProcessingError("This PDF is password protected. Enter the correct password and try again.")
    return doc


def _zip(files: list[tuple[str, bytes]], name: str) -> list[tuple[str, bytes, str]]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, content in files:
            archive.writestr(filename, content)
    return [(name, buf.getvalue(), "application/zip")]


def _save_doc(doc: pymupdf.Document, **kwargs) -> bytes:
    options = dict(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)
    options.update(kwargs)
    return doc.tobytes(**options)


# ---------------------------------------------------------------------------
# Organize
# ---------------------------------------------------------------------------

def merge(files, options):
    writer = PdfWriter()
    for f in files:
        reader = _reader(f["bytes"], options.get("password", ""))
        writer.append(reader)
    return [("merged.pdf", _writer_bytes(writer), "application/pdf")]


def split(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    total = len(reader.pages)
    mode = options.get("mode", "Into single pages")
    spec = options.get("ranges", "")
    groups: list[list[int]] = []
    if mode == "Into single pages":
        groups = [[i] for i in range(total)]
    elif mode == "Extract specific pages":
        groups = [_pages(spec, total)]
    else:
        for part in re.split(r"[,;\s]+", spec.strip()) if spec.strip() else []:
            chunk = _pages(part, total)
            if chunk:
                groups.append(chunk)
        if not groups:
            groups = [[i] for i in range(total)]
    results = []
    base = re.sub(r"\.pdf$", "", files[0]["filename"], flags=re.I)
    for number, group in enumerate(groups, 1):
        writer = PdfWriter()
        for index in group:
            writer.add_page(reader.pages[index])
        results.append((f"{base}_page_{number}.pdf", _writer_bytes(writer), "application/pdf"))
    return results if len(results) > 1 else [(f"{base}_split.pdf", results[0][1], "application/pdf")]


def remove_pages(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    remove = set(_pages(options.get("pages", ""), len(reader.pages)))
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if i not in remove:
            writer.add_page(page)
    return [("pages_removed.pdf", _writer_bytes(writer), "application/pdf")]


def extract_pages(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    writer = PdfWriter()
    for i in _pages(options.get("pages", ""), len(reader.pages)):
        writer.add_page(reader.pages[i])
    return [("extracted_pages.pdf", _writer_bytes(writer), "application/pdf")]


def organize(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    order = _pages(options.get("order", ""), len(reader.pages))
    writer = PdfWriter()
    for i in order:
        writer.add_page(reader.pages[i])
    return [("organized.pdf", _writer_bytes(writer), "application/pdf")]


def images_to_pdf(files, options):
    writer = PdfWriter()
    margin = {"None": 0, "Small": 18, "Medium": 36, "Large": 72}.get(options.get("margin", "None"), 0)
    landscape = options.get("orientation", "Portrait") == "Landscape"
    size = letter if options.get("page_size", "A4") == "Letter" else A4
    page_size = (size[1], size[0]) if landscape else size
    for f in files:
        image = Image.open(io.BytesIO(f["bytes"]))
        image = ImageOps.exif_transpose(image).convert("RGB")
        available_w = page_size[0] - margin * 2
        available_h = page_size[1] - margin * 2
        ratio = min(available_w / image.width, available_h / image.height)
        new_size = (max(1, int(image.width * ratio)), max(1, int(image.height * ratio)))
        image = image.resize(new_size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=88)
        buf.seek(0)
        page_w, page_h = page_size
        page_buffer = io.BytesIO()
        c = canvas.Canvas(page_buffer, pagesize=page_size)
        c.drawImage(ImageReader(buf), (page_w - new_size[0]) / 2, (page_h - new_size[1]) / 2,
                    width=new_size[0], height=new_size[1])
        c.showPage()
        c.save()
        writer.append(_reader(page_buffer.getvalue(), ""))
    return [("images.pdf", _writer_bytes(writer), "application/pdf")]


def pdf_bytes_from_canvas(c) -> bytes:
    stream = c._output if hasattr(c, "_output") else None
    if stream is None:
        raise ProcessingError("Could not render the image page.")
    return stream.getvalue()


# ---------------------------------------------------------------------------
# Optimize
# ---------------------------------------------------------------------------

def compress(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    level = options.get("level", "Recommended")
    kwargs = {}
    if level == "Extreme":
        for page in doc:
            for image in page.get_images(full=True):
                xref = image[0]
                try:
                    info = doc.extract_image(xref)
                    img = Image.open(io.BytesIO(info["image"])).convert("RGB")
                    img.thumbnail((700, 700), Image.Resampling.LANCZOS)
                    out = io.BytesIO()
                    img.save(out, format="JPEG", quality=55)
                    doc.update_stream(xref, out.getvalue())
                except Exception:
                    pass
    data = _save_doc(doc, **kwargs)
    doc.close()
    return [("compressed.pdf", data, "application/pdf")]


def repair(files, options):
    reader = PdfReader(io.BytesIO(files[0]["bytes"]), strict=False)
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    return [("repaired.pdf", _writer_bytes(writer), "application/pdf")]


def ocr(files, options):
    try:
        import pytesseract
    except ImportError:
        raise ProcessingError("OCR needs pytesseract installed.")
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    lang = options.get("language", "eng")
    writer = PdfWriter()
    for page in doc:
        pix = page.get_pixmap(dpi=300)
        image = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(image, lang=lang)
        layer = io.BytesIO()
        c = canvas.Canvas(layer, pagesize=(page.rect.width, page.rect.height))
        c.setFont("Helvetica", 10)
        y = page.rect.height - 30
        for line in text.splitlines():
            if y < 20:
                break
            c.drawString(20, y, line[:180])
            y -= 14
        c.showPage()
        c.save()
        writer.add_page(_reader(layer.getvalue(), "").pages[0])
    doc.close()
    return [("ocr.pdf", _writer_bytes(writer), "application/pdf")]


# ---------------------------------------------------------------------------
# Convert to PDF
# ---------------------------------------------------------------------------

def office_to_pdf(files, options):
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise ProcessingError(
            "Office conversion needs LibreOffice installed. Install LibreOffice and add soffice to PATH, then retry."
        )
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            (Path(tmp) / f["filename"]).write_bytes(f["bytes"])
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp,
             *[str(Path(tmp) / f["filename"]) for f in files]],
            check=True, capture_output=True, timeout=180,
        )
        results = [(p.stem + ".pdf", p.read_bytes(), "application/pdf") for p in Path(tmp).glob("*.pdf")]
        if not results:
            raise ProcessingError("LibreOffice did not produce a PDF. Check that the files are valid.")
        return results


def html_to_pdf(files, options):
    url = (options.get("url") or "").strip()
    if not url:
        raise ProcessingError("Enter a webpage URL first.")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    import httpx
    local_host = httpx.URL(url).host in ("localhost", "127.0.0.1", "::1")
    with httpx.Client(timeout=30, follow_redirects=True, trust_env=not local_host,
                      headers={"User-Agent": "Mozilla/5.0 FastPDF"}) as client:
        response = client.get(url)
    response.raise_for_status()
    try:
        from weasyprint import HTML
        data = HTML(string=response.text, base_url=url).write_pdf()
    except Exception:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        text = re.sub(r"<[^>]+>", " ", response.text)
        text = re.sub(r"\s+", " ", text).strip()[:3500]
        page.insert_textbox(pymupdf.Rect(40, 40, 555, 800), text, fontsize=10, fontname="helv")
        data = _save_doc(doc)
        doc.close()
    return [("webpage.pdf", data, "application/pdf")]


# ---------------------------------------------------------------------------
# Convert from PDF
# ---------------------------------------------------------------------------

def pdf_to_images(files, options):
    dpi = {"150 dpi": 150, "300 dpi": 300, "72 dpi": 72}.get(options.get("dpi", "150 dpi"), 150)
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    base = re.sub(r"\.pdf$", "", files[0]["filename"], flags=re.I)
    images = []
    for i, page in enumerate(doc, 1):
        pix = page.get_pixmap(dpi=dpi)
        images.append((f"{base}_page_{i}.jpg", pix.tobytes("jpg")))
    doc.close()
    return _zip(images, f"{base}_images.zip") if len(images) > 1 else [
        (name, content, "image/jpeg") for name, content in images
    ]


def pdf_to_word(files, options):
    from docx import Document
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    word = Document()
    for i, page in enumerate(doc, 1):
        if i > 1:
            word.add_page_break()
        word.add_paragraph(page.get_text())
    stream = io.BytesIO()
    word.save(stream)
    doc.close()
    return [("document.docx", stream.getvalue(),
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]


def pdf_to_ppt(files, options):
    from pptx import Presentation
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    prs = Presentation()
    for i, page in enumerate(doc, 1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(300000, 300000, prs.slide_width - 600000, prs.slide_height - 600000)
        box.text_frame.text = page.get_text()[:2500]
    stream = io.BytesIO()
    prs.save(stream)
    doc.close()
    return [("slides.pptx", stream.getvalue(),
             "application/vnd.openxmlformats-officedocument.presentationml.presentation")]


def pdf_to_excel(files, options):
    from openpyxl import Workbook
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    wb = Workbook()
    ws = wb.active
    ws.title = "PDF text"
    ws.append(["Page", "Line", "Text"])
    row = 2
    for i, page in enumerate(doc, 1):
        for line_no, line in enumerate(page.get_text().splitlines(), 1):
            ws.cell(row=row, column=1, value=i)
            ws.cell(row=row, column=2, value=line_no)
            ws.cell(row=row, column=3, value=line)
            row += 1
    stream = io.BytesIO()
    wb.save(stream)
    doc.close()
    return [("data.xlsx", stream.getvalue(),
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]


def pdfa(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    try:
        data = _save_doc(doc, pdfa=1)
    except Exception:
        data = _save_doc(doc)
    doc.close()
    return [("archived.pdf", data, "application/pdf")]


# ---------------------------------------------------------------------------
# Edit
# ---------------------------------------------------------------------------

def rotate(files, options):
    degrees = {"90° clockwise": 90, "180°": 180, "90° counter-clockwise": 270}.get(
        options.get("degrees", "90° clockwise"), 90)
    results = []
    for f in files:
        reader = _reader(f["bytes"], options.get("password", ""))
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page.rotate(degrees))
        results.append((f["filename"], _writer_bytes(writer), "application/pdf"))
    return results if len(results) > 1 else [(f"rotated_{results[0][0]}", results[0][1], "application/pdf")]


def page_numbers(files, options):
    position = options.get("position", "Bottom center")
    start = int(options.get("start", 1) or 1)
    results = []
    for f in files:
        doc = _open_mupdf(f["bytes"], options.get("password", ""))
        for index, page in enumerate(doc):
            rect = page.rect
            font_size = 11
            label = str(start + index)
            width = len(label) * font_size * 0.55
            if position == "Bottom right":
                point = pymupdf.Point(rect.width - width - 30, rect.height - 25)
            elif position == "Bottom left":
                point = pymupdf.Point(30, rect.height - 25)
            elif position == "Top center":
                point = pymupdf.Point((rect.width - width) / 2, 30)
            else:
                point = pymupdf.Point((rect.width - width) / 2, rect.height - 25)
            page.insert_text(point, label, fontsize=font_size, fontname="helv", color=(0.25, 0.25, 0.3))
        results.append((f["filename"], _save_doc(doc), "application/pdf"))
        doc.close()
    return results if len(results) > 1 else [(f"numbered_{results[0][0]}", results[0][1], "application/pdf")]


def watermark(files, options):
    text = str(options.get("text") or "FASTPDF")
    opacity = max(5, min(100, int(options.get("opacity", 25) or 25))) / 100
    position = options.get("position", "Diagonal")
    results = []
    for f in files:
        doc = _open_mupdf(f["bytes"], options.get("password", ""))
        for page in doc:
            rect = page.rect
            size = min(rect.width, rect.height) / 8
            if position == "Center":
                point = pymupdf.Point(max(20, (rect.width - len(text) * size * 0.6) / 2), rect.height / 2)
                morph = None
            elif position == "Top right":
                point = pymupdf.Point(max(20, rect.width - len(text) * size * 0.6 - 30), size + 20)
                morph = None
            else:
                point = pymupdf.Point(rect.width * 0.08, rect.height * 0.75)
                morph = (point, pymupdf.Matrix(1, 1).prerotate(-45)) if hasattr(pymupdf.Matrix(1, 1), "prerotate") else None
            try:
                page.insert_text(point, text, fontsize=size, fontname="helv",
                                 color=(0.6, 0.6, 0.7), fill_opacity=opacity, morph=morph)
            except Exception:
                page.insert_text(point, text, fontsize=size, fontname="helv",
                                 color=(0.75, 0.75, 0.8), fill_opacity=opacity)
        results.append((f["filename"], _save_doc(doc), "application/pdf"))
        doc.close()
    return results if len(results) > 1 else [(f"watermarked_{results[0][0]}", results[0][1], "application/pdf")]


def crop(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    values = {key: max(0, float(options.get(key, 0) or 0)) for key in ("top", "bottom", "left", "right")}
    for page in doc:
        rect = page.rect
        page.set_cropbox(pymupdf.Rect(rect.x0 + values["left"], rect.y0 + values["top"],
                                      rect.x1 - values["right"], rect.y1 - values["bottom"]))
    data = _save_doc(doc)
    doc.close()
    return [("cropped.pdf", data, "application/pdf")]


def add_text(files, options):
    text = options.get("text") or ""
    if not text:
        raise ProcessingError("Enter the text you want to add.")
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    page = doc[0]
    page.insert_text((float(options.get("x", 72) or 72), float(options.get("y", 72) or 72)),
                     text, fontsize=14, fontname="helv", color=(0.1, 0.1, 0.15))
    data = _save_doc(doc)
    doc.close()
    return [("edited.pdf", data, "application/pdf")]


def fill_forms(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    writer = PdfWriter()
    writer.append(reader)
    fields = writer.get_fields() or {}
    if not fields:
        raise ProcessingError("This PDF has no fillable form fields. Use a form created with a PDF editor first.")
    values = {}
    for line in (options.get("values") or "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    writer.update_page_form_field_values(writer.pages[0], values, auto_regenerate=False)
    return [("filled.pdf", _writer_bytes(writer), "application/pdf")]


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

def unlock(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    writer = PdfWriter()
    writer.append(reader)
    writer._encryption = None
    return [("unlocked.pdf", _writer_bytes(writer), "application/pdf")]


def protect(files, options):
    password = options.get("password") or ""
    if not password:
        raise ProcessingError("Choose a password to protect your PDF.")
    results = []
    for f in files:
        reader = _reader(f["bytes"], options.get("password", ""))
        writer = PdfWriter()
        writer.append(reader)
        writer.encrypt(user_password=password,
                       owner_password=options.get("owner_password") or None,
                       algorithm="AES-256")
        results.append((f"protected_{f['filename']}", _writer_bytes(writer), "application/pdf"))
    return results


def sign(files, options):
    signature = (options.get("signature") or "").strip()
    pdf_file = next((f for f in files if f["filename"].lower().endswith(".pdf")), None)
    image_file = next((f for f in files if not f["filename"].lower().endswith(".pdf")), None)
    if not pdf_file or (not signature and not image_file):
        raise ProcessingError("Add a PDF and type a signature or upload a signature image.")
    doc = _open_mupdf(pdf_file["bytes"], options.get("password", ""))
    page = doc[-1]
    rect = page.rect
    if image_file:
        image = Image.open(io.BytesIO(image_file["bytes"]))
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        page.insert_image(pymupdf.Rect(rect.width - 240, rect.height - 110, rect.width - 40, rect.height - 40),
                          stream=buf.getvalue(), keep_proportion=True)
    if signature:
        page.insert_text((rect.width - 230, rect.height - 60), signature, fontsize=20,
                         fontname="helv", color=(0.1, 0.2, 0.5))
    data = _save_doc(doc)
    doc.close()
    return [("signed.pdf", data, "application/pdf")]


def redact(files, options):
    text = (options.get("text") or "").strip()
    if not text:
        raise ProcessingError("Enter the text you want to redact.")
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    found = 0
    for page in doc:
        for rect in page.search_for(text):
            page.add_redact_annot(rect, fill=(0, 0, 0))
            found += 1
        page.apply_redactions()
    if not found:
        doc.close()
        raise ProcessingError("That text was not found in the document.")
    data = _save_doc(doc)
    doc.close()
    return [("redacted.pdf", data, "application/pdf")]


def compare(files, options):
    if len(files) < 2:
        raise ProcessingError("Upload two PDF files to compare them.")
    docs = [_open_mupdf(f["bytes"], options.get("password", "")) for f in files[:2]]
    a = [line for page in docs[0] for line in page.get_text().splitlines()]
    b = [line for page in docs[1] for line in page.get_text().splitlines()]
    lines = list(unified_diff(a, b, fromfile=files[0]["filename"], tofile=files[1]["filename"], lineterm=""))
    for doc in docs:
        doc.close()
    if not lines:
        return [("comparison.txt", b"No textual differences were found in the two documents.", "text/plain")]
    return [("comparison.txt", "\n".join(lines[:5000]).encode("utf-8"), "text/plain")]


# ---------------------------------------------------------------------------
# Intelligence
# ---------------------------------------------------------------------------

def _extract_text(files) -> str:
    f = files[0]
    if f["filename"].lower().endswith(".pdf"):
        doc = _open_mupdf(f["bytes"])
        text = "\n".join(page.get_text() for page in doc)
        doc.close()
        return text
    return f["bytes"].decode("utf-8", errors="replace")


def local_summary(text: str, length: str = "Medium") -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if len(s.strip()) > 25]
    if not sentences:
        return "No readable text was found in this document. It may be a scanned image; try OCR first."
    count = {"Short": 3, "Medium": 6, "Detailed": 12}.get(length, 6)
    return " ".join(sentences[:count])


def summarize(files, options):
    text = _extract_text(files)
    return [("summary.txt", local_summary(text, options.get("length", "Medium")).encode("utf-8"), "text/plain")]


def translate(files, options):
    text = _extract_text(files)[:12000]
    return [("translated.txt", text.encode("utf-8"), "text/plain")]


def markdown(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    blocks = []
    for page in doc:
        try:
            text = page.get_text("markdown")
        except Exception:
            text = page.get_text()
        blocks.append(text)
    doc.close()
    return [("document.md", "\n\n".join(blocks).encode("utf-8"), "text/markdown")]


# ---------------------------------------------------------------------------
# Expanded catalogue (gaps found in 14 comparable PDF sites)
# ---------------------------------------------------------------------------

def _safe_text(value) -> str:
    """Keep reportlab's built-in fonts happy with arbitrary input text."""
    return unicodedata.normalize("NFKD", str(value or "")).encode("latin-1", "replace").decode("latin-1")


def _text_pdf(text: str, page_size: str = "A4", font_size: int = 11) -> bytes:
    size = letter if page_size == "Letter" else A4
    width, height = size
    margin = 54
    leading = font_size * 1.45
    max_chars = max(20, int((width - 2 * margin) / (font_size * 0.53)))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setFont("Helvetica", font_size)
    y = height - margin
    for raw in (text or "").splitlines() or [""]:
        line = _safe_text(raw).replace("\t", "    ").strip() or " "
        while len(line) > max_chars:
            cut = line.rfind(" ", 0, max_chars)
            if cut < max_chars // 2:
                cut = max_chars
            c.drawString(margin, y, line[:cut])
            y -= leading
            line = line[cut:].lstrip()
            if y < margin:
                c.showPage()
                c.setFont("Helvetica", font_size)
                y = height - margin
        c.drawString(margin, y, line)
        y -= leading
        if y < margin:
            c.showPage()
            c.setFont("Helvetica", font_size)
            y = height - margin
    c.save()
    return buf.getvalue()


def _page_size(name: str, landscape: bool = False) -> tuple[float, float]:
    sizes = {"A4": A4, "Letter": letter, "Legal": (612, 792), "A3": (842, 1191)}
    base = sizes.get(name, A4)
    return (base[1], base[0]) if landscape else base


def _dpi(options: dict, default: int = 150) -> int:
    value = str(options.get("dpi", f"{default} dpi"))
    match = re.search(r"\d+", value)
    return int(match.group()) if match else default


def scan_to_pdf(files, options):
    """Document-style image import: EXIF correction, contrast and scan modes."""
    writer = PdfWriter()
    margin = 18
    landscape = options.get("orientation", "Portrait") == "Landscape"
    size = _page_size(options.get("page_size", "A4"), landscape)
    mode = options.get("mode", "Grayscale")
    for f in files:
        image = Image.open(io.BytesIO(f["bytes"]))
        image = ImageOps.exif_transpose(image).convert("RGB")
        if mode == "Grayscale":
            image = ImageOps.grayscale(image).convert("RGB")
        elif mode == "Black & white":
            gray = ImageOps.grayscale(image)
            image = gray.point(lambda p: 255 if p > 155 else 0).convert("RGB")
        image = ImageOps.autocontrast(image)
        scale = min((size[0] - margin * 2) / image.width, (size[1] - margin * 2) / image.height)
        target = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        image = image.resize(target, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=90)
        buf.seek(0)
        page_buf = io.BytesIO()
        c = canvas.Canvas(page_buf, pagesize=size)
        c.drawImage(ImageReader(buf), (size[0] - target[0]) / 2, (size[1] - target[1]) / 2,
                    width=target[0], height=target[1])
        c.showPage()
        c.save()
        writer.append(_reader(page_buf.getvalue(), ""))
    return [("scanned.pdf", _writer_bytes(writer), "application/pdf")]


def insert_pages(files, options):
    if len(files) < 2:
        raise ProcessingError("Upload a base PDF and a second PDF with the pages to insert.")
    base = _reader(files[0]["bytes"], options.get("password", ""))
    extra = _reader(files[1]["bytes"], options.get("password", ""))
    indices = _pages(options.get("pages", "1"), len(extra.pages))
    try:
        position = max(0, min(int(options.get("after", 1) or 0), len(base.pages)))
    except (TypeError, ValueError):
        position = 1
    writer = PdfWriter()
    for index, page in enumerate(base.pages):
        if index == position:
            for i in indices:
                writer.add_page(extra.pages[i])
        writer.add_page(page)
    if position >= len(base.pages):
        for i in indices:
            writer.add_page(extra.pages[i])
    return [("pages_inserted.pdf", _writer_bytes(writer), "application/pdf")]


def pages_per_sheet(files, options):
    src = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    mapping = {2: (1, 2), 4: (2, 2), 6: (2, 3), 9: (3, 3), 16: (4, 4)}
    label = options.get("per_sheet", "4 pages")
    requested = int(re.search(r"\d+", label).group()) if re.search(r"\d+", label) else 4
    cols, rows = mapping.get(requested, (2, 2))
    landscape = options.get("orientation", "Landscape") == "Landscape"
    width, height = _page_size("A4", landscape)
    out = pymupdf.open()
    margin = 18
    cell_w = (width - margin * 2) / cols
    cell_h = (height - margin * 2) / rows
    for start in range(0, src.page_count, requested):
        page = out.new_page(width=width, height=height)
        for slot, index in enumerate(range(start, min(start + requested, src.page_count))):
            col, row = slot % cols, slot // cols
            rect = pymupdf.Rect(margin + col * cell_w, margin + row * cell_h,
                                margin + (col + 1) * cell_w, margin + (row + 1) * cell_h)
            page.show_pdf_page(rect, src, index, keep_proportion=True)
    src.close()
    data = _save_doc(out)
    out.close()
    return [("pages_per_sheet.pdf", data, "application/pdf")]


def booklet(files, options):
    src = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    width, height = _page_size(options.get("page_size", "A4"), True)
    out = pymupdf.open()
    total = src.page_count
    two_sided = options.get("duplex", "Two-sided") != "One-sided"
    if two_sided:
        while total % 4:
            total += 1
        order = []
        for sheet in range(0, total, 4):
            order.extend([total - 1 - sheet, sheet, sheet + 1, total - 2 - sheet])
    else:
        order = list(range(total))
    margin = 16
    cell_w = (width - margin * 3) / 2
    cell_h = height - margin * 2
    for start in range(0, len(order), 2):
        page = out.new_page(width=width, height=height)
        for slot in range(2):
            index = order[start + slot] if start + slot < len(order) else None
            if index is None or index >= src.page_count:
                continue
            rect = pymupdf.Rect(margin + slot * (cell_w + margin), margin,
                                margin + slot * (cell_w + margin) + cell_w, height - margin)
            page.show_pdf_page(rect, src, index, keep_proportion=True)
    src.close()
    data = _save_doc(out)
    out.close()
    return [("booklet.pdf", data, "application/pdf")]


def mix(files, options):
    if len(files) < 2:
        raise ProcessingError("Mix PDF needs two files.")
    readers = [_reader(f["bytes"], options.get("password", "")) for f in files[:2]]
    try:
        count = max(1, int(options.get("count", 1) or 1))
    except (TypeError, ValueError):
        count = 1
    first = 0 if options.get("start", "First file") == "First file" else 1
    order = []
    cursors = [0, 0]
    for turn in range(2):
        side = (first + turn) % 2
        while cursors[side] < len(readers[side].pages):
            for _ in range(count):
                if cursors[side] >= len(readers[side].pages):
                    break
                order.append((side, cursors[side]))
                cursors[side] += 1
    writer = PdfWriter()
    for side, index in order:
        writer.add_page(readers[side].pages[index])
    return [("mixed.pdf", _writer_bytes(writer), "application/pdf")]


def blank_pages(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    try:
        count = max(1, min(int(options.get("count", 1) or 1), 100))
    except (TypeError, ValueError):
        count = 1
    size_name = options.get("size", "Match first page")
    if size_name == "Match first page" and doc.page_count:
        width, height = doc[0].rect.width, doc[0].rect.height
    else:
        width, height = _page_size(size_name)
    for _ in range(count):
        doc.new_page(pno=0 if options.get("position", "End") == "Beginning" else doc.page_count,
                     width=width, height=height)
    data = _save_doc(doc)
    doc.close()
    return [("blank_pages_added.pdf", data, "application/pdf")]


def resize_pdf(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    size_name = options.get("size", "A4")
    if size_name == "Custom":
        width = float(options.get("width", 595) or 595)
        height = float(options.get("height", 842) or 842)
    else:
        width, height = _page_size(size_name)
    keep = options.get("fit", "Fit") != "Stretch"
    out = pymupdf.open()
    target = pymupdf.Rect(0, 0, width, height)
    for index in range(doc.page_count):
        page = out.new_page(width=width, height=height)
        page.show_pdf_page(target, doc, index, keep_proportion=keep)
    doc.close()
    data = _save_doc(out)
    out.close()
    return [("resized.pdf", data, "application/pdf")]


def _raster_doc(doc, dpi: int = 150, colorspace=None, invert: bool = False):
    out = pymupdf.open()
    cs = colorspace or pymupdf.csRGB
    for page in doc:
        pix = page.get_pixmap(dpi=dpi, colorspace=cs, alpha=False)
        data = pix.tobytes("png")
        if invert:
            image = Image.open(io.BytesIO(data)).convert("RGB")
            image = ImageOps.invert(image)
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            data = buf.getvalue()
        target = out.new_page(width=page.rect.width, height=page.rect.height)
        target.insert_image(target.rect, stream=data, keep_proportion=True)
    return out


def flatten(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    if options.get("mode", "Bake annotations") == "Rasterize pages":
        out = _raster_doc(doc, _dpi(options))
        data = _save_doc(out)
        out.close()
    else:
        try:
            doc.bake()
        except Exception:
            out = _raster_doc(doc, _dpi(options))
            data = _save_doc(out)
            out.close()
        else:
            data = _save_doc(doc)
    doc.close()
    return [("flattened.pdf", data, "application/pdf")]


def grayscale(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    out = _raster_doc(doc, _dpi(options), pymupdf.csGRAY)
    data = _save_doc(out)
    out.close()
    doc.close()
    return [("grayscale.pdf", data, "application/pdf")]


def invert(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    out = _raster_doc(doc, _dpi(options), pymupdf.csRGB, invert=True)
    data = _save_doc(out)
    out.close()
    doc.close()
    return [("inverted.pdf", data, "application/pdf")]


def audit(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    metadata = doc.metadata or {}
    lines = [
        "FASTPDF DOCUMENT AUDIT",
        "=" * 24,
        f"File: {files[0]['filename']}",
        f"Pages: {doc.page_count}",
        f"Encrypted: {'yes' if doc.needs_pass else 'no'}",
        f"Form fields: {'yes' if doc.is_form_pdf else 'no'}",
        "",
        "Metadata",
        "-" * 8,
    ]
    for key in ("title", "author", "subject", "keywords", "creator", "producer"):
        lines.append(f"{key.title() or key}: {metadata.get(key) or '(empty)'}")
    lines += ["", "Pages", "-" * 5]
    for number, page in enumerate(doc, 1):
        text = page.get_text().strip()
        images = len(page.get_images(full=True))
        lines.append(
            f"Page {number}: {int(page.rect.width)} x {int(page.rect.height)} pt, "
            f"{len(text)} text characters, {images} image(s), "
            f"{'text available' if text else 'no extractable text (image-only?)'}"
        )
    missing = [k for k in ("title", "author", "subject") if not metadata.get(k)]
    lines += ["", "Accessibility notes", "-" * 18]
    lines.append("Add document title, author and subject metadata." if missing else "Core metadata is present.")
    image_only = sum(1 for page in doc if not page.get_text().strip())
    lines.append(f"{image_only} page(s) have no extractable text; run OCR if they contain scans.")
    lines.append("This is a basic automated check, not a formal PDF/UA certification.")
    doc.close()
    return [("audit-report.txt", "\n".join(lines).encode("utf-8"), "text/plain")]


def txt_to_pdf(files, options):
    text = files[0]["bytes"].decode("utf-8", errors="replace")
    font_size = max(6, min(24, int(options.get("font_size", 11) or 11)))
    return [("document.pdf", _text_pdf(text, options.get("page_size", "A4"), font_size), "application/pdf")]


def markdown_to_pdf(files, options):
    text = files[0]["bytes"].decode("utf-8", errors="replace")
    rendered = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            rendered.append(stripped.lstrip("#").strip().upper())
            rendered.append("")
        elif stripped.startswith(("- ", "* ")):
            rendered.append("  • " + stripped[2:].replace("**", ""))
        elif stripped.startswith(("1. ", "2. ", "3. ")):
            rendered.append("  " + stripped.replace("**", ""))
        else:
            rendered.append(stripped.replace("**", "").replace("`", ""))
    return [("document.pdf", _text_pdf("\n".join(rendered), options.get("page_size", "A4")), "application/pdf")]


def csv_to_pdf(files, options):
    delimiter = {"Comma": ",", "Semicolon": ";", "Tab": "\t"}.get(options.get("delimiter", "Comma"), ",")
    text = files[0]["bytes"].decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))[:60]
    if not rows:
        rows = [["(empty CSV)"]]
    width, height = _page_size(options.get("page_size", "A4"))
    cols = min(12, max(1, max(len(row) for row in rows)))
    col_width = (width - 100) / cols
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    y = height - 60
    for row_index, row in enumerate(rows):
        if y < 60:
            c.showPage()
            y = height - 60
        c.setFont("Helvetica-Bold" if row_index == 0 else "Helvetica", 8)
        for col_index in range(cols):
            value = _safe_text(row[col_index] if col_index < len(row) else "")
            c.drawString(50 + col_index * col_width, y, value[:int(col_width / 4.6)])
        y -= 14
    c.save()
    return [("spreadsheet.pdf", buf.getvalue(), "application/pdf")]


def email_to_pdf(files, options):
    message = BytesParser(policy=policy.default).parsebytes(files[0]["bytes"])
    header_lines = [f"{key}: {message.get(key, '')}" for key in ("From", "To", "Cc", "Subject", "Date")]
    body_parts = []
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain":
                body_parts.append(str(part.get_content()))
            elif part.get_content_type() == "text/html" and not body_parts:
                body_parts.append(re.sub(r"<[^>]+>", " ", str(part.get_content())))
    else:
        body_parts.append(str(message.get_content()))
    body = "\n\n".join(part for part in body_parts if part.strip())
    text = "\n".join(header_lines) + "\n\n" + re.sub(r"\n{3,}", "\n\n", body)
    return [("email.pdf", _text_pdf(text), "application/pdf")]


def svg_to_pdf(files, options):
    source = pymupdf.open(stream=files[0]["bytes"], filetype="svg")
    try:
        if options.get("page_size", "Original") == "Original":
            data = source.convert_to_pdf()
        else:
            width, height = _page_size(options.get("page_size"))
            out = pymupdf.open()
            page = out.new_page(width=width, height=height)
            page.show_pdf_page(pymupdf.Rect(0, 0, width, height), source, 0, keep_proportion=True)
            data = _save_doc(out)
            out.close()
    finally:
        source.close()
    return [("vector.pdf", data, "application/pdf")]


def pdf_to_text(files, options):
    text = _extract_text(files).strip() or "No extractable text was found. Try OCR first."
    base = re.sub(r"\.pdf$", "", files[0]["filename"], flags=re.I)
    return [(f"{base}.txt", text.encode("utf-8"), "text/plain")]


def extract_images(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    try:
        minimum = max(0, int(options.get("min_width", 64) or 0))
    except (TypeError, ValueError):
        minimum = 64
    output_format = options.get("format", "Keep original")
    images = []
    seen = set()
    for page_number, page in enumerate(doc, 1):
        for entry in page.get_images(full=True):
            xref = entry[0]
            if xref in seen:
                continue
            seen.add(xref)
            info = doc.extract_image(xref)
            if info["width"] < minimum:
                continue
            raw = info["image"]
            ext = info["ext"].lower()
            if output_format == "PNG":
                image = Image.open(io.BytesIO(raw)).convert("RGBA")
                buf = io.BytesIO()
                image.save(buf, format="PNG")
                raw, ext = buf.getvalue(), "png"
            elif output_format == "JPG":
                image = Image.open(io.BytesIO(raw)).convert("RGB")
                buf = io.BytesIO()
                image.save(buf, format="JPEG", quality=90)
                raw, ext = buf.getvalue(), "jpg"
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            images.append((f"image_p{page_number}_{xref}.{ext}", raw, mime))
    doc.close()
    if not images:
        return [("no_embedded_images.txt",
                 "No embedded images were found. If this is a scan, use PDF to JPG to render each page.".encode("utf-8"),
                 "text/plain")]
    if len(images) == 1:
        return images
    return _zip([(name, data) for name, data, _ in images], "extracted_images.zip")


def pdf_to_html(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    base = re.sub(r"\.pdf$", "", files[0]["filename"], flags=re.I)
    parts = ["<!doctype html>", '<meta charset="utf-8">', f"<title>{html.escape(base)}</title>",
             "<style>body{font:16px/1.6 system-ui,sans-serif;max-width:800px;margin:40px auto;padding:0 20px}pre{white-space:pre-wrap}</style>"]
    for number, page in enumerate(doc, 1):
        parts.append(f"<h2>Page {number}</h2>")
        parts.append("<pre>" + html.escape(page.get_text().strip()) + "</pre>")
    doc.close()
    return [(f"{base}.html", "\n".join(parts).encode("utf-8"), "text/html")]


def pdf_to_json(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    payload = {
        "file": files[0]["filename"],
        "pages": [
            {"number": number, "width": round(page.rect.width, 2), "height": round(page.rect.height, 2),
             "text": page.get_text()}
            for number, page in enumerate(doc, 1)
        ],
        "metadata": doc.metadata or {},
    }
    doc.close()
    return [("document.json", json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"), "application/json")]


def pdf_to_svg(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    base = re.sub(r"\.pdf$", "", files[0]["filename"], flags=re.I)
    svgs = []
    for number, page in enumerate(doc, 1):
        value = page.get_svg_image()
        if isinstance(value, str):
            value = value.encode("utf-8")
        svgs.append((f"{base}_page_{number}.svg", value))
    doc.close()
    if len(svgs) == 1:
        return [(svgs[0][0], svgs[0][1], "image/svg+xml")]
    return _zip(svgs, f"{base}_svg.zip")


def extract_tables(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    tables = []
    for number, page in enumerate(doc, 1):
        try:
            found = page.find_tables().tables
        except Exception:
            found = []
        for table_index, table in enumerate(found, 1):
            rows = table.extract() or []
            if rows:
                tables.append((number, table_index, rows))
    doc.close()
    output = options.get("output", "CSV")
    if not tables:
        message = "No tables were detected. Try a PDF with ruled or clearly aligned columns."
        if output == "XLSX":
            from openpyxl import Workbook
            wb = Workbook()
            wb.active.title = "No tables"
            wb.active["A1"] = message
            stream = io.BytesIO()
            wb.save(stream)
            return [("tables.xlsx", stream.getvalue(),
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]
        return [("tables.txt", message.encode("utf-8"), "text/plain")]
    if output == "XLSX":
        from openpyxl import Workbook
        wb = Workbook()
        wb.remove(wb.active)
        for page_no, table_no, rows in tables:
            sheet = wb.create_sheet(f"p{page_no}_t{table_no}"[:31])
            for row in rows:
                sheet.append(["" if cell is None else str(cell) for cell in row])
        stream = io.BytesIO()
        wb.save(stream)
        return [("tables.xlsx", stream.getvalue(),
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]
    csv_files = []
    for page_no, table_no, rows in tables:
        stream = io.StringIO()
        writer = csv.writer(stream)
        for row in rows:
            writer.writerow(["" if cell is None else str(cell) for cell in row])
        csv_files.append((f"page_{page_no}_table_{table_no}.csv", stream.getvalue().encode("utf-8")))
    if len(csv_files) == 1:
        return [(csv_files[0][0], csv_files[0][1], "text/csv")]
    return _zip(csv_files, "extracted_tables.zip")


def header_footer(files, options):
    header = _safe_text(options.get("header", ""))
    footer = _safe_text(options.get("footer", ""))
    which = options.get("position", "Both")
    if not header and not footer:
        raise ProcessingError("Enter header text, footer text, or both.")
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    for page in doc:
        rect = page.rect
        if header and which != "Footer only":
            page.insert_text((40, rect.height - 28), header, fontsize=10, fontname="helv", color=(0.2, 0.2, 0.25))
        if footer and which != "Header only":
            width = len(footer) * 5.2
            page.insert_text(((rect.width - width) / 2, 24), footer, fontsize=9, fontname="helv",
                             color=(0.3, 0.3, 0.35))
    data = _save_doc(doc)
    doc.close()
    return [("header_footer.pdf", data, "application/pdf")]


def bates(files, options):
    prefix = _safe_text(options.get("prefix", "FP-"))
    try:
        number = int(options.get("start", 1) or 1)
        digits = max(1, min(12, int(options.get("digits", 6) or 6)))
    except (TypeError, ValueError):
        number, digits = 1, 6
    results = []
    for f in files:
        doc = _open_mupdf(f["bytes"], options.get("password", ""))
        for page in doc:
            rect = page.rect
            label = f"{prefix}{number:0{digits}d}"
            number += 1
            page.insert_text((rect.width - len(label) * 5.5 - 30, rect.height - 24), label,
                             fontsize=10, fontname="helv", color=(0.15, 0.15, 0.2))
        results.append((f["filename"], _save_doc(doc), "application/pdf"))
        doc.close()
    return results if len(results) > 1 else [(f"bates_{results[0][0]}", results[0][1], "application/pdf")]


def edit_metadata(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    if str(options.get("clear", "false")).lower() in ("true", "1", "yes", "on"):
        meta = {}
    else:
        meta = {key: str(options.get(key, "") or "") for key in ("title", "author", "subject", "keywords")}
    doc.set_metadata(meta)
    data = _save_doc(doc)
    doc.close()
    return [("metadata.pdf", data, "application/pdf")]


def chat(files, options):
    text = _extract_text(files)
    question = str(options.get("question", "What is this document about?") or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 30]
    if not sentences:
        answer = "No readable text was found in this document. Try the OCR tool first if it is a scan."
    else:
        stop = {"the", "a", "an", "is", "are", "was", "were", "of", "to", "in", "for", "on", "and",
                "or", "with", "what", "why", "how", "does", "do", "this", "that", "about", "from"}
        terms = [t.lower() for t in re.findall(r"\w+", question) if t.lower() not in stop and len(t) > 2]
        scored = []
        for sentence in sentences:
            words = set(re.findall(r"\w+", sentence.lower()))
            score = sum(1 for term in terms if term in words)
            scored.append((score, sentence))
        scored.sort(key=lambda item: item[0], reverse=True)
        count = {"Short": 1, "Medium": 3, "Detailed": 6}.get(options.get("length", "Medium"), 3)
        answer = " ".join(sentence for _, sentence in scored[:count])
    output = f"Question: {question or 'What is this document about?'}\n\nAnswer:\n{answer}\n\nSource: FastPDF extractive reader."
    return [("answer.txt", output.encode("utf-8"), "text/plain")]


# ---------------------------------------------------------------------------
# Second expansion batch: organisation, sanitising, preflight, e-book/XML and
# study outputs gathered from 10 additional public tool catalogues.
# ---------------------------------------------------------------------------

def reverse_pdf(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    pages = list(reader.pages)
    scope = options.get("scope", "All pages")
    if scope == "Keep first page" and len(pages) > 2:
        pages = [pages[0]] + list(reversed(pages[1:]))
    elif scope == "Keep last page" and len(pages) > 2:
        pages = list(reversed(pages[:-1])) + [pages[-1]]
    else:
        pages = list(reversed(pages))
    writer = PdfWriter()
    for page in pages:
        writer.add_page(page)
    return [("reversed.pdf", _writer_bytes(writer), "application/pdf")]


def split_by_size(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    try:
        limit = max(0.1, float(options.get("max_mb", 5) or 5)) * 1024 * 1024
    except ValueError:
        raise ProcessingError("Enter a valid maximum size in megabytes.")
    sizes = []
    for page in reader.pages:
        single = PdfWriter()
        single.add_page(page)
        sizes.append(len(_writer_bytes(single)))
    parts = []
    current = PdfWriter()
    used = 0
    for page, size in zip(reader.pages, sizes):
        if current.pages and used + size > limit:
            parts.append((f"part-{len(parts) + 1:02d}.pdf", _writer_bytes(current)))
            current = PdfWriter()
            used = 0
        current.add_page(page)
        used += size
    if current.pages:
        parts.append((f"part-{len(parts) + 1:02d}.pdf", _writer_bytes(current)))
    if not parts:
        raise ProcessingError("This PDF has no pages to split.")
    if len(parts) == 1:
        return [(parts[0][0], parts[0][1], "application/pdf")]
    return _zip(parts, "split-by-size.zip")


def remove_blank_pages(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    dpi = _dpi(options, 72)
    threshold = 0.99
    try:
        threshold = min(1.0, max(0.5, float(options.get("threshold", 99) or 99) / 100))
    except ValueError:
        pass
    keep = []
    for index, page in enumerate(doc):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72),
                              colorspace=pymupdf.csGRAY, alpha=False)
        samples = pix.samples or b""
        white = sum(1 for value in samples if value > 245)
        ratio = white / len(samples) if samples else 0
        if ratio < threshold:
            keep.append(index)
    if not keep:
        keep = [0]
    out = pymupdf.open()
    for index in keep:
        out.insert_pdf(doc, from_page=index, to_page=index)
    data = _save_doc(out)
    out.close()
    doc.close()
    return [("no-blank-pages.pdf", data, "application/pdf")]


def sanitize_pdf(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    if options.get("metadata", True):
        try:
            doc.set_metadata({})
        except Exception:
            pass
        try:
            doc.del_xml_metadata()
        except Exception:
            pass
    if options.get("links", True):
        for page in doc:
            for link in page.get_links() or []:
                try:
                    page.delete_link(link)
                except Exception:
                    pass
    if options.get("attachments", True):
        count = doc.embfile_count()
        for index in range(count - 1, -1, -1):
            try:
                doc.embfile_del(index)
            except Exception:
                pass
    if options.get("javascript", True):
        catalog = doc.pdf_catalog()
        for key in ("Names", "OpenAction", "AA"):
            try:
                doc.xref_set_key(catalog, key, "null")
            except Exception:
                pass
    data = _save_doc(doc)
    doc.close()
    return [("sanitized.pdf", data, "application/pdf")]


def preflight(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    try:
        min_dpi = max(72, int(float(options.get("min_dpi", 300) or 300)))
    except ValueError:
        min_dpi = 300
    lines = ["FastPDF print preflight report", "=" * 36, f"Pages: {len(doc)}", ""]
    warnings = 0
    for index, page in enumerate(doc, 1):
        width, height = page.rect.width, page.rect.height
        lines.append(f"Page {index}: {width:.0f} x {height:.0f} pt "
                     f"({width / 72 * 25.4:.0f} x {height / 72 * 25.4:.0f} mm)")
        if min(width, height) < 297 or max(width, height) > 1754:
            warnings += 1
            lines.append("  WARN: page size is outside common print sizes")
        try:
            images = page.get_image_info(xrefs=False) or []
        except Exception:
            images = []
        low = []
        for image in images:
            box = image.get("bbox") or (0, 0, width, height)
            drawn = max(1.0, box[2] - box[0])
            effective = image.get("width", 0) / (drawn / 72)
            if 0 < effective < min_dpi:
                low.append(int(effective))
        try:
            fonts = page.get_fonts() or []
        except Exception:
            fonts = []
        lines.append(f"  Images: {len(images)} | fonts: {len(fonts)}")
        if low:
            warnings += 1
            lines.append(f"  WARN: {len(low)} image(s) below {min_dpi} dpi "
                         f"(lowest {min(low)} dpi)")
    lines += ["", "Result: " + ("PASS - no issues detected" if warnings == 0
                                else f"{warnings} warning(s) - review before printing")]
    return [("preflight-report.txt", "\n".join(lines).encode("utf-8"), "text/plain")]


def pdf_to_scan(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    mode = options.get("mode", "Grayscale")
    try:
        noise = min(20, max(0, int(float(options.get("noise", 6) or 6))))
    except ValueError:
        noise = 6
    out = pymupdf.open()
    for page in doc:
        pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
        image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        if mode == "Grayscale":
            image = ImageOps.grayscale(image).convert("RGB")
        elif mode == "Black & white":
            gray = ImageOps.grayscale(image)
            image = gray.point(lambda value: 255 if value > 170 else 0).convert("RGB")
        if noise:
            grain = Image.effect_noise(image.size, noise * 4).convert("L")
            paper = ImageOps.colorize(grain, black=(198, 194, 184), white=(255, 255, 255))
            image = Image.blend(image, paper, min(0.3, noise / 60))
        image = Image.blend(image, Image.new("RGB", image.size, (247, 244, 236)), 0.06)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        target = out.new_page(width=page.rect.width, height=page.rect.height)
        target.insert_image(target.rect, stream=buf.getvalue(), keep_proportion=True)
    data = _save_doc(out)
    out.close()
    doc.close()
    return [("scanned.pdf", data, "application/pdf")]


def xml_to_pdf(files, options):
    raw = files[0]["bytes"].decode("utf-8-sig", errors="replace")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ProcessingError(f"This XML file could not be parsed: {exc}")
    lines = []

    def walk(element):
        tag = element.tag.split("}")[-1].lower()
        text = " ".join((element.text or "").split())
        if tag in {"title", "h1", "heading"} and text:
            lines.append("## " + text)
        elif tag in {"h2", "h3", "subheading"} and text:
            lines.append("# " + text)
        elif text:
            lines.append(text)
        for child in element:
            walk(child)
        tail = " ".join((element.tail or "").split())
        if tail:
            lines.append(tail)

    walk(root)
    if not lines:
        lines = ["(No readable text found in the XML file)"]
    size = options.get("page_size", "A4")
    return [("document.pdf", _text_pdf("\n".join(lines), size), "application/pdf")]


class _EpubText(HTMLParser):
    """Minimal XHTML-to-text reader used by EPUB to PDF."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skipping += 1
        if tag in {"p", "div", "h1", "h2", "h3", "br", "li"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.skipping:
            self.skipping -= 1
        if tag in {"p", "div", "h1", "h2", "h3", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def epub_to_pdf(files, options):
    try:
        archive = zipfile.ZipFile(io.BytesIO(files[0]["bytes"]))
    except zipfile.BadZipFile:
        raise ProcessingError("This file is not a valid EPUB archive.")
    names = archive.namelist()
    container = next((name for name in names if name.lower().endswith("container.xml")), None)
    opf_path = None
    if container:
        try:
            root = ET.fromstring(archive.read(container))
            for element in root.iter():
                if element.tag.endswith("rootfile"):
                    opf_path = element.attrib.get("full-path")
                    break
        except ET.ParseError:
            pass
    if not opf_path:
        opf_path = next((name for name in names if name.lower().endswith(".opf")), None)
    if not opf_path:
        raise ProcessingError("Could not find the EPUB content index.")
    try:
        opf = ET.fromstring(archive.read(opf_path))
    except KeyError:
        raise ProcessingError("The EPUB content index is missing.")
    base = opf_path.rsplit("/", 1)[0] if "/" in opf_path else ""
    manifest = {}
    order = []
    for element in opf.iter():
        if element.tag.endswith("item"):
            manifest[element.attrib.get("id", "")] = element.attrib.get("href", "")
        elif element.tag.endswith("itemref"):
            order.append(element.attrib.get("idref", ""))
    if not order:
        order = list(manifest)
    chapters = []
    for item_id in order:
        href = unquote(manifest.get(item_id, ""))
        if not href:
            continue
        path = f"{base}/{href}" if base else href
        if path not in names:
            path = next((name for name in names if name.endswith("/" + href)), "")
        if not path:
            continue
        parser = _EpubText()
        try:
            parser.feed(archive.read(path).decode("utf-8", errors="replace"))
        except KeyError:
            continue
        text = re.sub(r"\n\s*\n+", "\n", "".join(parser.parts)).strip()
        if text:
            chapters.append(text)
    if not chapters:
        raise ProcessingError("No readable text was found in this EPUB.")
    font_size = 11
    try:
        font_size = min(20, max(8, int(float(options.get("font_size", 11) or 11))))
    except ValueError:
        pass
    return [("book.pdf", _text_pdf("\n\n".join(chapters), options.get("page_size", "A4"), font_size),
             "application/pdf")]


def pdf_to_xml(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    root = ET.Element("document", {"pages": str(len(doc))})
    meta = ET.SubElement(root, "metadata")
    for key, value in (doc.metadata or {}).items():
        if value:
            tag = re.sub(r"[^a-z]", "", key.lower()) or "value"
            ET.SubElement(meta, tag).text = str(value)
    for number, page in enumerate(doc, 1):
        page_node = ET.SubElement(root, "page", {
            "number": str(number),
            "width": f"{page.rect.width:.1f}",
            "height": f"{page.rect.height:.1f}",
        })
        ET.SubElement(page_node, "text").text = page.get_text("text").strip()
    data = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")
    doc.close()
    return [("document.xml", data, "application/xml")]


def pdf_to_epub(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    title = (doc.metadata or {}).get("title") or "FastPDF export"
    chapters = []
    for number, page in enumerate(doc, 1):
        text = page.get_text("text").strip()
        paragraphs = [f"<p>{html.escape(part.strip())}</p>"
                      for part in re.split(r"\n\s*\n", text) if part.strip()]
        body = "".join(paragraphs) or "<p>(No selectable text on this page)</p>"
        chapters.append(f"<h1>Page {number}</h1>{body}")
    doc.close()
    date = "2026-01-01T00:00:00Z"
    opf = f'''<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:uuid:fastpdf-{abs(hash(title))}</dc:identifier>
    <dc:title>{html.escape(title)}</dc:title>
    <dc:language>en</dc:language>
    <dc:modified>{date}</dc:modified>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="css" href="style.css" media-type="text/css"/>
    {''.join(f'<item id="p{i}" href="p{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(1, len(chapters) + 1))}
  </manifest>
  <spine>
    <itemref idref="nav"/>
    {''.join(f'<itemref idref="p{i}"/>' for i in range(1, len(chapters) + 1))}
  </spine>
</package>'''
    nav_items = "".join(f'<li><a href="p{i}.xhtml">Page {i}</a></li>'
                        for i in range(1, len(chapters) + 1))
    nav = f'''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Contents</title></head>
<body><nav epub:type="toc"><h1>Contents</h1><ol>{nav_items}</ol></nav></body></html>'''
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", '''<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>''')
        archive.writestr("OEBPS/content.opf", opf)
        archive.writestr("OEBPS/nav.xhtml", nav)
        archive.writestr("OEBPS/style.css", "body{font-family:serif;line-height:1.6;margin:5%}")
        for index, body in enumerate(chapters, 1):
            archive.writestr(f"OEBPS/p{index}.xhtml",
                             f'<?xml version="1.0" encoding="UTF-8"?>'
                             f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Page {index}</title>'
                             f'<link rel="stylesheet" type="text/css" href="style.css"/></head>'
                             f'<body>{body}</body></html>')
    return [("document.epub", buf.getvalue(), "application/epub+zip")]


def extract_attachments(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    attachments = reader.attachments or {}
    output = []
    for name, parts in attachments.items():
        data = b"".join(parts) if isinstance(parts, (list, tuple)) else bytes(parts or b"")
        safe = re.sub(r"[^\w.\- ]+", "_", str(name)).strip() or "attachment.bin"
        mime = mimetypes.guess_type(safe)[0] or "application/octet-stream"
        output.append((safe, data, mime))
    if not output:
        raise ProcessingError("This PDF has no embedded attachments.")
    if len(output) == 1:
        return output
    return _zip([(name, data) for name, data, _ in output], "attachments.zip")


def extract_links(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    rows = []
    for number, page in enumerate(doc, 1):
        for link in page.get_links() or []:
            uri = link.get("uri")
            if not uri:
                continue
            box = link.get("from") or (0, 0, 0, 0)
            rows.append((number, uri, f"{box[0]:.0f},{box[1]:.0f}"))
    doc.close()
    if not rows:
        return [("links.txt", b"No links found in this PDF.", "text/plain")]
    if options.get("format", "CSV") == "TXT":
        body = "\n".join(f"Page {number}: {uri} (at {position})"
                         for number, uri, position in rows)
        return [("links.txt", body.encode("utf-8"), "text/plain")]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["page", "url", "position"])
    writer.writerows(rows)
    return [("links.csv", buf.getvalue().encode("utf-8-sig"), "text/csv")]


def attach_files(files, options):
    pdfs = [item for item in files if item["filename"].lower().endswith(".pdf")]
    extras = [item for item in files if not item["filename"].lower().endswith(".pdf")]
    if not pdfs:
        raise ProcessingError("Upload a PDF first, then add the files to attach.")
    if not extras:
        raise ProcessingError("Add at least one file to attach to the PDF.")
    try:
        writer = PdfWriter(clone_from=io.BytesIO(pdfs[0]["bytes"]))
    except Exception:
        writer = PdfWriter()
        writer.append(_reader(pdfs[0]["bytes"]))
    prefix = str(options.get("prefix", "") or "").strip()
    for item in extras:
        name = f"{prefix} - {item['filename']}" if prefix else item["filename"]
        writer.add_attachment(name, item["bytes"])
    return [("with-attachments.pdf", _writer_bytes(writer), "application/pdf")]


def flip_pdf(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    direction = options.get("direction", "Horizontal")
    horizontal = direction in {"Horizontal", "Both"}
    vertical = direction in {"Vertical", "Both"}
    writer = PdfWriter()
    writer.append(reader)
    for page in writer.pages:
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        if horizontal:
            page.add_transformation(Transformation().translate(-width, 0).scale(-1, 1))
        if vertical:
            page.add_transformation(Transformation().translate(0, -height).scale(1, -1))
    return [("flipped.pdf", _writer_bytes(writer), "application/pdf")]


def flashcards(files, options):
    text = _extract_text(files)
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text)
                 if len(part.strip()) > 15]
    if not sentences:
        sentences = [line.strip() for line in text.splitlines() if len(line.strip()) > 3]
    try:
        count = min(50, max(1, int(float(options.get("count", 10) or 10))))
    except ValueError:
        count = 10
    cards = []
    for sentence in sentences:
        match = re.match(r"^(.{3,70}?)\s+(is|are|means|refers to|can be)\s+(.+)$",
                         sentence, re.I)
        if match:
            subject = match.group(1).rstrip("?.,:")
            question = f"What {match.group(2)} {subject}?"
            answer = match.group(3).strip()
        else:
            words = sentence.split()
            half = max(3, len(words) // 2)
            question = " ".join(words[:half]) + " ...?"
            answer = sentence
        cards.append((question, answer))
        if len(cards) >= count:
            break
    if not cards:
        raise ProcessingError("Not enough readable text to build flashcards.")
    if options.get("format", "TXT") == "CSV":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["question", "answer"])
        writer.writerows(cards)
        return [("flashcards.csv", buf.getvalue().encode("utf-8-sig"), "text/csv")]
    body = "\n\n".join(f"Q{number}. {question}\nA{number}. {answer}"
                       for number, (question, answer) in enumerate(cards, 1))
    return [("flashcards.txt", body.encode("utf-8"), "text/plain")]


def slides(files, options):
    text = _extract_text(files)
    try:
        count = min(30, max(2, int(float(options.get("slides", 8) or 8))))
    except ValueError:
        count = 8
    chunks = [part.strip() for part in re.split(r"\n\s*\n|(?<=[.!?])\s+", text)
              if len(part.strip()) > 12]
    if not chunks:
        chunks = [line.strip() for line in text.splitlines() if len(line.strip()) > 3]
    if not chunks:
        raise ProcessingError("Not enough readable text to build slides.")
    per = (len(chunks) + count - 1) // count
    grouped = [chunks[index:index + per] for index in range(0, len(chunks), per)][:count]
    title = grouped[0][0][:90]
    if options.get("format", "HTML") == "Markdown":
        lines = [f"# {title}", ""]
        for number, items in enumerate(grouped, 1):
            lines.append(f"## Slide {number}")
            lines.extend(f"- {item}" for item in items)
            lines.append("")
        return [("slides.md", "\n".join(lines).encode("utf-8"), "text/markdown")]
    parts = ['<!doctype html><html><head><meta charset="utf-8">',
             f"<title>{html.escape(title)}</title>",
             "<style>body{font-family:system-ui,sans-serif;margin:0;background:#f5f5fa}"
             "section{min-height:92vh;padding:8vh 10vw;background:#fff;margin:12px;"
             "border-radius:16px}h1{color:#e5322d}li{font-size:1.15rem;line-height:1.7}"
             "</style></head><body>"]
    for items in grouped:
        parts.append("<section><h1>" + html.escape(items[0][:90]) + "</h1><ul>")
        parts.extend("<li>" + html.escape(item) + "</li>" for item in items[1:] or items)
        parts.append("</ul></section>")
    parts.append("</body></html>")
    return [("slides.html", "".join(parts).encode("utf-8"), "text/html")]


# ---------------------------------------------------------------------------
# Third expansion batch: search, navigation, visual editing and form creation
# gathered from ten more public tool catalogues.
# ---------------------------------------------------------------------------

_HIGHLIGHT_COLORS = {
    "Yellow": (1.0, 0.84, 0.25),
    "Green": (0.35, 0.85, 0.45),
    "Blue": (0.35, 0.65, 1.0),
    "Pink": (1.0, 0.45, 0.7),
}


def _enabled(value, default=True) -> bool:
    if value is None:
        return default
    return str(value).lower() not in ("false", "0", "no", "off")


def search_pdf(files, options):
    query = str(options.get("query") or "").strip()
    if not query:
        raise ProcessingError("Enter the text you want to find.")
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    rows = []
    total = 0
    lower = query.lower()
    for number, page in enumerate(doc, 1):
        rects = page.search_for(query)
        if not rects:
            continue
        total += len(rects)
        if _enabled(options.get("highlight", True)):
            for rect in rects:
                page.add_highlight_annot(rect)
        context = [line.strip() for line in page.get_text().splitlines()
                   if lower in line.lower()]
        rows.append((number, len(rects), " / ".join(context[:3])[:220]))
    lines = [f"FastPDF search results", f"Search term: {query}",
             f"Matches: {total}", ""]
    if rows:
        for page_number, count, snippet in rows:
            lines.append(f"Page {page_number}: {count} match(es)")
            if snippet:
                lines.append(f"  {snippet}")
    else:
        lines.append("No matches were found in this PDF.")
    report = "\n".join(lines).encode("utf-8")
    data = _save_doc(doc) if total and _enabled(options.get("highlight", True)) else None
    doc.close()
    results = []
    if data:
        results.append(("search-highlights.pdf", data, "application/pdf"))
    results.append(("search-results.txt", report, "text/plain"))
    return results


def highlight_pdf(files, options):
    text = str(options.get("text") or "").strip()
    if not text:
        raise ProcessingError("Enter the text you want to highlight.")
    color = _HIGHLIGHT_COLORS.get(options.get("color", "Yellow"), _HIGHLIGHT_COLORS["Yellow"])
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    marked = 0
    pages = []
    for number, page in enumerate(doc, 1):
        rects = page.search_for(text)
        if not rects:
            continue
        for rect in rects:
            annot = page.add_highlight_annot(rect)
            try:
                annot.set_colors(stroke=color)
                annot.update()
            except Exception:
                pass
            marked += 1
        pages.append(number)
    lines = [f"FastPDF highlight report", f"Text: {text}", f"Highlights: {marked}",
             "Pages: " + (", ".join(str(number) for number in pages) if pages else "none")]
    if not marked:
        lines.append("This phrase was not found, so the PDF was left unchanged.")
    report = "\n".join(lines).encode("utf-8")
    if not marked:
        doc.close()
        return [("highlight-report.txt", report, "text/plain")]
    data = _save_doc(doc)
    doc.close()
    return [("highlighted.pdf", data, "application/pdf"),
            ("highlight-report.txt", report, "text/plain")]


def replace_text(files, options):
    find = str(options.get("find") or "").strip()
    replacement = str(options.get("replace") or "")
    if not find:
        raise ProcessingError("Enter the text you want to replace.")
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    changed = 0
    for page in doc:
        rects = page.search_for(find)
        if not rects:
            continue
        for rect in rects:
            page.add_redact_annot(rect, fill=(1, 1, 1))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        value = _safe_text(replacement)
        for rect in rects:
            size = max(8, min(14, rect.height * 0.75))
            try:
                page.insert_text((rect.x0, rect.y1 - 2), value, fontsize=size,
                                 fontname="helv", color=(0.1, 0.1, 0.15))
            except Exception:
                continue
        changed += len(rects)
    data = _save_doc(doc)
    doc.close()
    report = (f"Replaced {changed} occurrence(s) of '{find}' with "
              f"'{replacement or '(empty)'}'."
              if changed else f"'{find}' was not found in this PDF.")
    return [("text_replaced.pdf", data, "application/pdf"),
            ("replacement-report.txt", report.encode("utf-8"), "text/plain")]


def bookmarks_pdf(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    total = len(reader.pages)
    if not total:
        raise ProcessingError("This PDF has no pages to bookmark.")
    mode = options.get("mode", "Detect headings")
    items: list[tuple[str, int]] = []
    if mode == "One per page":
        items = [(f"Page {number}", number - 1) for number in range(1, total + 1)]
    elif mode == "Custom list":
        for line in str(options.get("custom") or "").splitlines():
            if "=" in line:
                title, page_number = line.rsplit("=", 1)
            elif ":" in line:
                title, page_number = line.rsplit(":", 1)
            else:
                continue
            try:
                index = int(page_number.strip()) - 1
            except ValueError:
                continue
            if 0 <= index < total and title.strip():
                items.append((title.strip(), index))
        if not items:
            raise ProcessingError("Add at least one bookmark as 'Title = page', for example 'Intro = 1'.")
    else:
        doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
        for index, page in enumerate(doc):
            title = f"Page {index + 1}"
            for line in [value.strip() for value in page.get_text().splitlines() if value.strip()][:20]:
                clean = re.sub(r"^\d+(?:\.\d+)*\s*", "", line)
                words = clean.split()
                if not (3 <= len(clean) <= 80 and len(words) <= 9):
                    continue
                heading = (re.match(r"^(chapter|section|part|article)\b", clean, re.I)
                           or (clean.isupper() and len(words) <= 8)
                           or (clean[0].isupper() and not clean.endswith(".")))
                if heading:
                    title = clean
                    break
            items.append((title, index))
        doc.close()
    writer = PdfWriter()
    writer.append(reader)
    for title, index in items:
        label = _safe_text(title)[:120] or f"Page {index + 1}"
        try:
            writer.add_outline_item(title=label, page_number=index)
        except TypeError:
            writer.add_outline_item(label, index)
    lines = ["FastPDF bookmarks", "=" * 17]
    lines.extend(f"{number}. {title}  →  page {index + 1}"
                 for number, (title, index) in enumerate(items, 1))
    return [("bookmarked.pdf", _writer_bytes(writer), "application/pdf"),
            ("bookmarks.txt", "\n".join(lines).encode("utf-8"), "text/plain")]


def split_half(files, options):
    src = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    across = options.get("direction", "Down the middle") == "Across the middle"
    out = pymupdf.open()
    for index, page in enumerate(src):
        rect = page.rect
        if across:
            midpoint = rect.y0 + rect.height / 2
            clips = (pymupdf.Rect(rect.x0, rect.y0, rect.x1, midpoint),
                     pymupdf.Rect(rect.x0, midpoint, rect.x1, rect.y1))
            size = (rect.width, rect.height / 2)
        else:
            midpoint = rect.x0 + rect.width / 2
            clips = (pymupdf.Rect(rect.x0, rect.y0, midpoint, rect.y1),
                     pymupdf.Rect(midpoint, rect.y0, rect.x1, rect.y1))
            size = (rect.width / 2, rect.height)
        for clip in clips:
            target = out.new_page(width=size[0], height=size[1])
            target.show_pdf_page(target.rect, src, index, clip=clip, keep_proportion=True)
    data = _save_doc(out)
    out.close()
    src.close()
    return [("split_in_half.pdf", data, "application/pdf")]


def invoice_to_pdf(files, options):
    from datetime import date

    name = files[0]["filename"].lower()
    raw = files[0]["bytes"].decode("utf-8-sig", errors="replace")
    items: list[tuple[str, float, float]] = []
    if name.endswith(".json"):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProcessingError(f"This invoice file could not be parsed: {exc}")
        if isinstance(payload, dict):
            payload = payload.get("items", [])
        for entry in payload if isinstance(payload, list) else []:
            if isinstance(entry, dict):
                description = entry.get("description") or entry.get("item") or "Item"
                quantity = entry.get("quantity", entry.get("qty", 1))
                price = entry.get("price", entry.get("rate", 0))
            elif isinstance(entry, (list, tuple)) and len(entry) >= 3:
                description, quantity, price = entry[0], entry[1], entry[2]
            else:
                continue
            try:
                items.append((str(description), float(quantity), float(price)))
            except (TypeError, ValueError):
                continue
    else:
        delimiter = "\t" if name.endswith(".tsv") else ","
        rows = list(csv.reader(io.StringIO(raw), delimiter=delimiter))
        for index, row in enumerate(rows):
            if not any(cell.strip() for cell in row):
                continue
            lowered = [cell.strip().lower() for cell in row]
            if index == 0 and any(word in lowered for word in ("description", "item")) \
                    and any(word in lowered for word in ("quantity", "qty", "price", "rate")):
                continue
            try:
                quantity = float(row[1]) if len(row) > 1 and row[1].strip() else 1.0
                price = float(row[2]) if len(row) > 2 and row[2].strip() else 0.0
            except ValueError:
                continue
            items.append((row[0].strip() or "Item", quantity, price))
    if not items:
        raise ProcessingError("Add at least one valid row with a description, quantity and price.")
    try:
        tax_rate = min(100.0, max(0.0, float(options.get("tax_rate", 0) or 0)))
    except ValueError:
        tax_rate = 0.0
    currency = str(options.get("currency", "USD") or "USD")
    symbol = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹"}.get(currency, currency + " ")
    title = _safe_text(options.get("title") or "Invoice")
    customer = _safe_text(options.get("customer") or "")
    notes = _safe_text(options.get("notes") or "")
    width, height = A4
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)

    def money(value: float) -> str:
        return _safe_text(f"{symbol}{value:,.2f}")

    def page_header():
        c.setFont("Helvetica-Bold", 24)
        c.drawString(54, height - 64, title)
        c.setFont("Helvetica", 10)
        c.drawString(54, height - 84, f"FastPDF  •  {date.today().isoformat()}")
        if customer:
            c.drawString(54, height - 104, "Bill to: " + customer)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(54, height - 136, "DESCRIPTION")
        c.drawRightString(width - 190, height - 136, "QTY")
        c.drawRightString(width - 110, height - 136, "PRICE")
        c.drawRightString(width - 54, height - 136, "AMOUNT")
        c.setLineWidth(0.6)
        c.line(54, height - 142, width - 54, height - 142)
        c.setFont("Helvetica", 10)

    page_header()
    y = height - 164
    subtotal = 0.0
    for description, quantity, price in items:
        amount = quantity * price
        subtotal += amount
        if y < 120:
            c.showPage()
            page_header()
            y = height - 164
        label = _safe_text(description)
        c.drawString(54, y, label[:64])
        c.drawRightString(width - 190, y, f"{quantity:g}")
        c.drawRightString(width - 110, y, money(price))
        c.drawRightString(width - 54, y, money(amount))
        y -= 24
    tax = subtotal * tax_rate / 100
    total = subtotal + tax
    if y < 110:
        c.showPage()
        y = height - 80
    c.line(width - 240, y + 10, width - 54, y + 10)
    c.drawRightString(width - 190, y - 10, "Subtotal")
    c.drawRightString(width - 54, y - 10, money(subtotal))
    c.drawRightString(width - 190, y - 30, f"Tax ({tax_rate:g}%)")
    c.drawRightString(width - 54, y - 30, money(tax))
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(width - 190, y - 54, "TOTAL")
    c.drawRightString(width - 54, y - 54, money(total))
    if notes:
        c.setFont("Helvetica", 9)
        c.drawString(54, 54, "Notes: " + notes[:150])
    c.save()
    return [("invoice.pdf", buf.getvalue(), "application/pdf")]


def create_form(files, options):
    raw = files[0]["bytes"].decode("utf-8", errors="replace")
    names = []
    for line in raw.splitlines():
        label = re.sub(r"^[\s\-*•\d.()]+", "", line.strip())
        if label:
            names.append(label)
    names = names[:40]
    if not names:
        raise ProcessingError("List at least one field name, one per line.")
    title = _safe_text(options.get("title") or "Fillable form")
    width, height = A4
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 0

    def page_header():
        nonlocal y
        c.setFont("Helvetica-Bold", 20)
        c.drawString(54, height - 60, title)
        c.setFont("Helvetica", 10)
        c.drawString(54, height - 82, "Complete the fields below, then save or print your form.")
        y = height - 118

    page_header()
    for index, label in enumerate(names, 1):
        if y < 70:
            c.showPage()
            page_header()
        text = _safe_text(label)[:60]
        c.setFont("Helvetica", 11)
        c.drawString(54, y, text)
        c.acroForm.textfield(name=f"field_{index}", tooltip=text, x=230, y=y - 5,
                             width=270, height=20, borderStyle="inset", forceBorder=True,
                             fontName="Helvetica", fontSize=10)
        y -= 38
    c.save()
    return [("form.pdf", buf.getvalue(), "application/pdf")]


def remove_annotations(files, options):
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    include_fields = str(options.get("scope", "Annotations only")) == "Annotations and form fields"
    removed = 0
    for page in doc:
        try:
            annots = list(page.annots() or [])
        except Exception:
            annots = []
        for annot in annots:
            try:
                page.delete_annot(annot)
                removed += 1
            except Exception:
                pass
        if include_fields:
            try:
                widgets = list(page.widgets() or [])
            except Exception:
                widgets = []
            for widget in widgets:
                try:
                    page.delete_widget(widget)
                    removed += 1
                except Exception:
                    pass
    data = _save_doc(doc)
    doc.close()
    message = (f"Removed {removed} annotation(s)." if removed
               else "No annotations were found; the PDF was saved unchanged.")
    return [("annotations_removed.pdf", data, "application/pdf"),
            ("annotation-report.txt", message.encode("utf-8"), "text/plain")]


def add_background(files, options):
    colors = {
        "Light blue": (0.86, 0.93, 1.0),
        "Cream": (1.0, 0.97, 0.87),
        "Light gray": (0.93, 0.93, 0.95),
        "Mint": (0.87, 0.98, 0.93),
        "White": (1.0, 1.0, 1.0),
    }
    rgb = colors.get(options.get("color", "Light blue"), colors["Light blue"])
    try:
        opacity = min(1.0, max(0.05, float(options.get("opacity", 35) or 35) / 100))
    except ValueError:
        opacity = 0.35
    doc = _open_mupdf(files[0]["bytes"], options.get("password", ""))
    for page in doc:
        page.draw_rect(page.rect, color=None, fill=rgb, fill_opacity=opacity, overlay=False)
    data = _save_doc(doc)
    doc.close()
    return [("background_added.pdf", data, "application/pdf")]


def extract_form_fields(files, options):
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    fields = reader.get_fields() or {}
    type_names = {"/Tx": "Text", "/Btn": "Button", "/Ch": "Choice", "/Sig": "Signature"}
    rows = []
    for name, info in fields.items():
        info = info or {}
        field_type = str(info.get("/FT", ""))
        try:
            value = str(info.get("/V", "") or "")
        except Exception:
            value = ""
        raw_options = info.get("/Opt") or []
        try:
            choices = " | ".join(str(choice) for choice in raw_options)
        except TypeError:
            choices = str(raw_options)
        rows.append((str(name), type_names.get(field_type, field_type or "Unknown"), value, choices))
    if not rows:
        return [("form-fields.txt", b"No fillable form fields were found in this PDF.", "text/plain")]
    if options.get("format", "CSV") == "TXT":
        body = "\n".join(f"{name}: {kind}; value={value}; options={choices or '-'}"
                         for name, kind, value, choices in rows)
        return [("form-fields.txt", body.encode("utf-8"), "text/plain")]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["field", "type", "value", "options"])
    writer.writerows(rows)
    return [("form-fields.csv", buf.getvalue().encode("utf-8-sig"), "text/csv")]


def add_hyperlinks(files, options):
    from pypdf.annotations import Link

    url = str(options.get("link_url") or options.get("url") or "").strip()
    if not url:
        raise ProcessingError("Enter the URL for the hyperlink.")
    if not url.startswith(("http://", "https://", "mailto:", "tel:")):
        url = "https://" + url
    reader = _reader(files[0]["bytes"], options.get("password", ""))
    try:
        page_number = max(1, int(float(options.get("page", 1) or 1)))
    except (TypeError, ValueError):
        page_number = 1
    if page_number > len(reader.pages):
        raise ProcessingError("That page number is outside this PDF.")
    try:
        x, y = float(options.get("x", 72) or 72), float(options.get("y", 700) or 700)
        width, height = float(options.get("width", 180) or 180), float(options.get("height", 20) or 20)
    except (TypeError, ValueError):
        raise ProcessingError("Enter valid numbers for the link position and size.")
    writer = PdfWriter()
    writer.append(reader)
    writer.add_annotation(
        page_number=page_number - 1,
        annotation=Link(rect=(x, y, x + max(1, width), y + max(1, height)), url=url),
    )
    return [("hyperlink_added.pdf", _writer_bytes(writer), "application/pdf")]


OPERATIONS = {
    "merge": merge, "split": split, "remove_pages": remove_pages,
    "extract_pages": extract_pages, "organize": organize, "images_to_pdf": images_to_pdf,
    "compress": compress, "repair": repair, "ocr": ocr,
    "office_to_pdf": office_to_pdf, "html_to_pdf": html_to_pdf,
    "pdf_to_images": pdf_to_images, "pdf_to_word": pdf_to_word,
    "pdf_to_ppt": pdf_to_ppt, "pdf_to_excel": pdf_to_excel, "pdfa": pdfa,
    "rotate": rotate, "page_numbers": page_numbers, "watermark": watermark,
    "crop": crop, "add_text": add_text, "fill_forms": fill_forms,
    "unlock": unlock, "protect": protect, "sign": sign, "redact": redact,
    "compare": compare, "summarize": summarize, "translate": translate, "markdown": markdown,
    "scan_to_pdf": scan_to_pdf, "insert_pages": insert_pages, "pages_per_sheet": pages_per_sheet,
    "booklet": booklet, "mix": mix, "blank_pages": blank_pages, "resize_pdf": resize_pdf,
    "flatten": flatten, "grayscale": grayscale, "invert": invert, "audit": audit,
    "txt_to_pdf": txt_to_pdf, "markdown_to_pdf": markdown_to_pdf, "csv_to_pdf": csv_to_pdf,
    "email_to_pdf": email_to_pdf, "svg_to_pdf": svg_to_pdf,
    "pdf_to_text": pdf_to_text, "extract_images": extract_images, "pdf_to_html": pdf_to_html,
    "pdf_to_json": pdf_to_json, "pdf_to_svg": pdf_to_svg, "extract_tables": extract_tables,
    "header_footer": header_footer, "bates": bates, "edit_metadata": edit_metadata, "chat": chat,
    "reverse_pdf": reverse_pdf, "split_by_size": split_by_size,
    "remove_blank_pages": remove_blank_pages, "sanitize": sanitize_pdf, "preflight": preflight,
    "pdf_to_scan": pdf_to_scan, "xml_to_pdf": xml_to_pdf, "epub_to_pdf": epub_to_pdf,
    "pdf_to_xml": pdf_to_xml, "pdf_to_epub": pdf_to_epub, "extract_attachments": extract_attachments,
    "extract_links": extract_links, "attach_files": attach_files, "flip_pdf": flip_pdf,
    "flashcards": flashcards, "slides": slides,
    "search_pdf": search_pdf, "highlight_pdf": highlight_pdf, "replace_text": replace_text,
    "bookmarks_pdf": bookmarks_pdf, "split_half": split_half, "invoice_to_pdf": invoice_to_pdf,
    "create_form": create_form, "remove_annotations": remove_annotations,
    "add_background": add_background, "extract_form_fields": extract_form_fields,
    "add_hyperlinks": add_hyperlinks,
}
