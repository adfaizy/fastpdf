"""Exercise every catalogue entry through the public API."""
import io
import json
import zipfile

import httpx
from PIL import Image
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

BASE = "http://127.0.0.1:8765"


def pdf(pages=2, text="Hello FastPDF"):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for _ in range(pages):
        c.drawString(72, 700, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def image():
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), (230, 60, 50)).save(buf, "JPEG")
    return buf.getvalue()


defaults = {
    "split_pdf": {"mode": "Into single pages", "ranges": ""},
    "remove_pages": {"pages": "2"},
    "extract_pages": {"pages": "1"},
    "organize_pdf": {"order": "2,1"},
    "scan_pdf": {"page_size": "A4", "mode": "Grayscale", "orientation": "Portrait"},
    "insert_pages": {"after": "1", "pages": "1"},
    "pages_per_sheet": {"per_sheet": "4 pages", "orientation": "Landscape"},
    "booklet_pdf": {"page_size": "A4", "duplex": "Two-sided"},
    "mix_pdf": {"start": "First file", "count": "1"},
    "add_blank_page": {"count": "1", "position": "End", "size": "Match first page"},
    "compress_pdf": {"level": "Light"},
    "ocr_pdf": {"language": "eng"},
    "resize_pdf": {"size": "A4", "width": "595", "height": "842", "fit": "Fit"},
    "flatten_pdf": {"mode": "Bake annotations"},
    "grayscale_pdf": {"dpi": "150 dpi"},
    "invert_pdf": {"dpi": "150 dpi"},
    "jpg_to_pdf": {"orientation": "Portrait", "margin": "None"},
    "html_to_pdf": {"url": "https://example.com"},
    "txt_to_pdf": {"font_size": "11", "page_size": "A4"},
    "markdown_to_pdf": {"page_size": "A4"},
    "csv_to_pdf": {"delimiter": "Comma", "page_size": "A4"},
    "svg_to_pdf": {"page_size": "Original"},
    "pdf_to_jpg": {"dpi": "72 dpi"},
    "extract_images": {"min_width": "32", "format": "Keep original"},
    "extract_tables": {"output": "CSV"},
    "rotate_pdf": {"degrees": "180°"},
    "add_page_number": {"position": "Bottom right", "start": "1"},
    "watermark": {"text": "COPY", "opacity": "20", "position": "Center"},
    "crop_pdf": {"top": "5", "bottom": "5", "left": "5", "right": "5"},
    "edit_pdf": {"text": "Edited", "x": "72", "y": "72"},
    "pdf_forms": {"values": "name=Ada"},
    "header_footer": {"header": "FastPDF", "footer": "Confidential", "position": "Both"},
    "bates_number": {"prefix": "FP-", "start": "1", "digits": "6"},
    "edit_metadata": {"title": "Test", "author": "Ada", "subject": "Demo", "keywords": "pdf", "clear": False},
    "unlock_pdf": {"password": ""},
    "protect_pdf": {"password": "abc123", "owner_password": ""},
    "sign_pdf": {"signature": "Ada Lovelace"},
    "redact_pdf": {"text": "Hello"},
    "pdf_summarize": {"length": "Medium"},
    "translate_pdf": {"language": "French"},
    "chat_pdf": {"question": "What is this about?", "length": "Short"},
    "reverse_pdf": {"scope": "All pages"},
    "split_by_size": {"max_mb": "5"},
    "remove_blank_pages": {"dpi": "72 dpi", "threshold": "99"},
    "sanitize_pdf": {"metadata": True, "links": True, "attachments": True, "javascript": True},
    "pdf_preflight": {"min_dpi": "300"},
    "pdf_to_scan": {"mode": "Grayscale", "noise": "6"},
    "xml_to_pdf": {"page_size": "A4"},
    "epub_to_pdf": {"page_size": "A4", "font_size": "11"},
    "extract_links": {"format": "CSV"},
    "attach_files": {"prefix": "Notes"},
    "flip_pdf": {"direction": "Horizontal"},
    "pdf_flashcards": {"count": "3", "format": "TXT"},
    "pdf_slides": {"slides": "3", "format": "HTML"},
    "search_pdf": {"query": "Hello", "highlight": True},
    "bookmarks_pdf": {"mode": "One per page", "custom": ""},
    "split_half": {"direction": "Down the middle"},
    "invoice_to_pdf": {"title": "Invoice", "customer": "Ada", "currency": "USD",
                       "tax_rate": "10", "notes": "Due on receipt"},
    "create_form": {"title": "Test form"},
    "remove_annotations": {"scope": "Annotations only"},
    "add_background": {"color": "Light blue", "opacity": "35"},
    "extract_form_fields": {"format": "CSV"},
    "replace_text": {"find": "Hello", "replace": "Hi"},
    "highlight_pdf": {"text": "Hello", "color": "Yellow"},
    "add_hyperlinks": {"link_url": "https://example.com", "page": "1", "x": "72",
                       "y": "700", "width": "180", "height": "20"},
}

image_tools = {"jpg_to_pdf", "scan_pdf"}
text_tools = {"txt_to_pdf", "markdown_to_pdf"}
csv_tools = {"csv_to_pdf"}
email_tools = {"email_to_pdf"}
svg_tools = {"svg_to_pdf"}
xml_tools = {"xml_to_pdf"}
epub_tools = {"epub_to_pdf"}
invoice_tools = {"invoice_to_pdf"}
form_source_tools = {"create_form"}
form_pdf_tools = {"extract_form_fields"}
office_tools = {"openoffice_to_pdf", "rtf_to_pdf"}
multi_tools = {
    "merge_pdf", "rotate_pdf", "add_page_number", "watermark", "protect_pdf",
    "compare_pdf", "insert_pages", "mix_pdf", "bates",
}
external_tools = {
    "ocr_pdf", "word_to_pdf", "powerpoint_to_pdf", "excel_to_pdf",
    "pdf_forms", "openoffice_to_pdf", "rtf_to_pdf",
}


def minimal_epub():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml",
                         '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                         '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                         '</rootfiles></container>')
        archive.writestr("OEBPS/content.opf",
                         '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                         '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">test</dc:identifier>'
                         '<dc:title>Test book</dc:title><dc:language>en</dc:language></metadata>'
                         '<manifest><item id="p1" href="p1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                         '<spine><itemref idref="p1"/></spine></package>')
        archive.writestr("OEBPS/p1.xhtml",
                         '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Hello from an EPUB chapter.</p></body></html>')
    return buf.getvalue()


def attached_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_attachment("note.txt", b"Attached note text")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def form_pdf():
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.acroForm.textfield(name="Name", tooltip="Name", x=72, y=700,
                         width=180, height=20, forceBorder=True)
    c.acroForm.textfield(name="Email", tooltip="Email", x=72, y=660,
                         width=180, height=20, forceBorder=True)
    c.showPage()
    c.save()
    return buf.getvalue()


def sample_files(slug):
    if slug in image_tools:
        return [("files", ("photo.jpg", image(), "image/jpeg"))]
    if slug in text_tools:
        ext = "md" if slug == "markdown_to_pdf" else "txt"
        body = b"# FastPDF\n\nHello from a text document.\n" if ext == "md" else b"Hello from a text document.\n"
        return [("files", (f"note.{ext}", body, "text/plain"))]
    if slug in csv_tools:
        return [("files", ("data.csv", b"Name,Role\nAda,Engineer\nGrace,Admiral\n", "text/csv"))]
    if slug in email_tools:
        mail = b"From: ada@example.com\nTo: grace@example.com\nSubject: Hello\n\nFastPDF email body.\n"
        return [("files", ("message.eml", mail, "message/rfc822"))]
    if slug in svg_tools:
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"><rect width="120" height="80" fill="#e33"/></svg>'
        return [("files", ("art.svg", svg, "image/svg+xml"))]
    if slug in xml_tools:
        document = b'<?xml version="1.0"?><doc><title>FastPDF</title><p>Hello from XML.</p></doc>'
        return [("files", ("data.xml", document, "application/xml"))]
    if slug in epub_tools:
        return [("files", ("book.epub", minimal_epub(), "application/epub+zip"))]
    if slug in invoice_tools:
        invoice = b"description,quantity,price\nDesign work,2,150\nConsulting,1,200\n"
        return [("files", ("invoice.csv", invoice, "text/csv"))]
    if slug in form_source_tools:
        return [("files", ("fields.txt", b"Name\nEmail\nMessage\n", "text/plain"))]
    if slug in form_pdf_tools:
        return [("files", ("form.pdf", form_pdf(), "application/pdf"))]
    if slug == "extract_attachments":
        return [("files", ("doc.pdf", attached_pdf(), "application/pdf"))]
    if slug == "attach_files":
        return [("files", ("doc.pdf", pdf(), "application/pdf")),
                ("files", ("note.txt", b"Supporting note", "text/plain"))]
    if slug in office_tools:
        ext = "odt" if slug == "openoffice_to_pdf" else "rtf"
        return [("files", (f"doc.{ext}", b"document", "application/octet-stream"))]
    if slug == "sign_pdf":
        return [("files", ("doc.pdf", pdf(), "application/pdf")),
                ("files", ("sig.png", image(), "image/png"))]
    if slug in multi_tools:
        return [("files", ("a.pdf", pdf(2), "application/pdf")),
                ("files", ("b.pdf", pdf(1), "application/pdf"))]
    return [("files", ("doc.pdf", pdf(), "application/pdf"))]


def main():
    with httpx.Client(base_url=BASE, timeout=90, trust_env=False) as client:
        tools = client.get("/api/tools").json()["tools"]
        failures = []
        for tool in tools:
            slug = tool["slug"]
            response = client.post(
                "/api/process",
                data={"tool": slug, "options": json.dumps(defaults.get(slug, {}))},
                files=sample_files(slug),
            )
            body = response.json()
            status = "OK" if body.get("ok") else "EXPECTED-DEPENDENCY" if slug in external_tools else "FAIL"
            print(f"{slug:22} {response.status_code:3} {status:20} {'' if body.get('ok') else body.get('error','')[:70]}")
            if status == "FAIL":
                failures.append((slug, body))
        print("\nTools checked:", len(tools))
        print("Failures:", len(failures))
        assert not failures, failures


if __name__ == "__main__":
    main()
