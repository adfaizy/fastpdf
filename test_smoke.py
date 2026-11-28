"""Small smoke test for the FastPDF API. Run with the server on port 8765."""
import io

import httpx
from reportlab.pdfgen import canvas
from pypdf import PdfReader

BASE = "http://127.0.0.1:8765"


def sample_pdf(pages=3, text="FastPDF test document"):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i in range(pages):
        c.setFont("Helvetica", 18)
        c.drawString(72, 700, f"{text} - page {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


def main():
    with httpx.Client(base_url=BASE, timeout=60, trust_env=False) as client:
        pages = [
            "/", "/merge_pdf", "/split_pdf", "/insert_pages", "/pages_per_sheet",
            "/resize_pdf", "/pdf_to_text", "/chat_pdf", "/reverse_pdf", "/tool/merge_pdf",
            "/sanitize_pdf", "/pdf_to_epub", "/pdf_flashcards",
            "/search_pdf", "/bookmarks_pdf", "/split_half", "/invoice_to_pdf",
            "/add_hyperlinks", "/tool/pdf_summarize", "/pricing", "/login",
            "/api/tools", "/api/health",
        ]
        for path in pages:
            r = client.get(path)
            print(f"GET {path}: {r.status_code} ({len(r.content)} bytes)")
            assert r.status_code == 200, path

        catalog = client.get("/api/tools").json()["tools"]
        health = client.get("/api/health").json()
        assert health["tools"] == len(catalog), (health, len(catalog))

        checks = [
            ("merge_pdf", "merge", [sample_pdf(2), sample_pdf(1)], {}),
            ("split_pdf", "split", [sample_pdf(4)], {"mode": "Custom page ranges", "ranges": "1-2,4"}),
            ("compress_pdf", "compress", [sample_pdf(3)], {"level": "Recommended"}),
            ("rotate_pdf", "rotate", [sample_pdf(2)], {"degrees": "90° clockwise"}),
            ("protect_pdf", "protect", [sample_pdf(1)], {"password": "secret123"}),
            ("add_page_number", "page_numbers", [sample_pdf(2)], {"position": "Bottom center", "start": "1"}),
            ("watermark", "watermark", [sample_pdf(2)], {"text": "DRAFT", "opacity": "25", "position": "Diagonal"}),
            ("crop_pdf", "crop", [sample_pdf(2)], {"top": "10", "bottom": "10", "left": "10", "right": "10"}),
            ("insert_pages", "insert_pages", [sample_pdf(2), sample_pdf(1)], {"after": "1", "pages": "1"}),
            ("pages_per_sheet", "pages_per_sheet", [sample_pdf(4)], {"per_sheet": "4 pages"}),
            ("resize_pdf", "resize_pdf", [sample_pdf(2)], {"size": "A4", "fit": "Fit"}),
            ("flatten_pdf", "flatten", [sample_pdf(2)], {"mode": "Bake annotations"}),
            ("pdf_to_jpg", "pdf_to_images", [sample_pdf(2)], {"dpi": "150 dpi"}),
            ("pdf_to_word", "pdf_to_word", [sample_pdf(2)], {}),
            ("pdf_to_excel", "pdf_to_excel", [sample_pdf(2)], {}),
            ("pdf_to_markdown", "markdown", [sample_pdf(2)], {}),
            ("pdf_to_text", "pdf_to_text", [sample_pdf(2)], {}),
            ("pdf_to_json", "pdf_to_json", [sample_pdf(2)], {}),
            ("header_footer", "header_footer", [sample_pdf(2)], {"header": "FastPDF", "footer": "Confidential"}),
            ("bates_number", "bates", [sample_pdf(2)], {"prefix": "FP-", "start": "1"}),
            ("edit_metadata", "edit_metadata", [sample_pdf(2)], {"title": "Smoke", "author": "FastPDF"}),
            ("pdf_summarize", "summarize", [sample_pdf(2)], {"length": "Short"}),
            ("chat_pdf", "chat", [sample_pdf(2)], {"question": "What is this about?", "length": "Short"}),
            ("compare_pdf", "compare", [sample_pdf(1), sample_pdf(1, "Different text")], {}),
            ("redact_pdf", "redact", [sample_pdf(1, "Secret information here")], {"text": "Secret"}),
            ("reverse_pdf", "reverse_pdf", [sample_pdf(3)], {"scope": "All pages"}),
            ("sanitize_pdf", "sanitize", [sample_pdf(2)], {"metadata": True}),
            ("flip_pdf", "flip_pdf", [sample_pdf(2)], {"direction": "Both"}),
            ("pdf_to_epub", "pdf_to_epub", [sample_pdf(2)], {}),
            ("pdf_flashcards", "flashcards", [sample_pdf(2)], {"count": "3"}),
            ("search_pdf", "search_pdf", [sample_pdf(2, "Hello FastPDF")], {"query": "Hello"}),
            ("bookmarks_pdf", "bookmarks_pdf", [sample_pdf(2)], {"mode": "One per page"}),
            ("split_half", "split_half", [sample_pdf(2)], {"direction": "Down the middle"}),
            ("replace_text", "replace_text", [sample_pdf(1, "Hello FastPDF")],
             {"find": "Hello", "replace": "Hi"}),
            ("add_hyperlinks", "add_hyperlinks", [sample_pdf(1)],
             {"link_url": "https://example.com", "page": "1"}),
        ]
        for slug, op, pdfs, options in checks:
            files = [("files", (f"sample{i}.pdf", pdf, "application/pdf")) for i, pdf in enumerate(pdfs)]
            r = client.post("/api/process", data={"tool": slug, "options": __import__("json").dumps(options)}, files=files)
            ok = r.status_code == 200 and r.json().get("ok")
            print(f"POST {slug} ({op}): {r.status_code} {'OK' if ok else r.text[:200]}")
            assert ok, slug
            for out in r.json()["files"]:
                data = client.get(out["url"])
                assert data.status_code == 200
                if out["name"].endswith(".pdf"):
                    reader = PdfReader(io.BytesIO(data.content))
                    if reader.is_encrypted:
                        reader.decrypt("secret123")
                    assert len(reader.pages) > 0

        # protected PDF round-trip
        r = client.post("/api/process", data={"tool": "protect_pdf", "options": '{"password":"secret123"}'},
                        files=[("files", ("a.pdf", sample_pdf(1), "application/pdf"))])
        protected = client.get(r.json()["files"][0]["url"]).content
        r = client.post("/api/process", data={"tool": "unlock_pdf", "options": '{"password":"secret123"}'},
                        files=[("files", ("a.pdf", protected, "application/pdf"))])
        print("POST unlock_pdf:", r.status_code)
        assert r.json().get("ok"), r.text

        email = f"tester_{__import__('uuid').uuid4().hex[:8]}@example.com"
        r = client.post("/api/auth/register", json={"email": email, "name": "Tester", "password": "test123"})
        print("POST register:", r.status_code)
        assert r.status_code == 200, r.text
        r = client.post("/api/auth/login", json={"email": email, "password": "test123"})
        print("POST login:", r.status_code)
        assert r.status_code == 200, r.text
        r = client.post("/api/ai", json={"action": "summarize", "text": "First sentence here. Second sentence here. Third sentence here.", "length": "Short"})
        print("POST ai:", r.status_code, r.json().get("engine"))
        assert r.status_code == 200


if __name__ == "__main__":
    main()
