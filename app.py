"""FastPDF - a fast, self-hosted document toolkit."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from processing import OPERATIONS, ProcessingError, local_summary
from tools_data import BY_SLUG, CATEGORIES, TOOLS

BASE = Path(__file__).resolve().parent

# Vercel Functions have a read-only project filesystem, so generated files and
# the small SQLite account store live in the temp directory there. Local runs
# stay unchanged.
ON_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
if ON_VERCEL:
    DEFAULT_OUTPUT = Path(tempfile.gettempdir()) / "fastpdf-output"
    DEFAULT_DATA = Path(tempfile.gettempdir()) / "fastpdf-data"
else:
    DEFAULT_OUTPUT = BASE / "output"
    DEFAULT_DATA = BASE / "data"
OUTPUT = Path(os.getenv("FASTPDF_OUTPUT_DIR", str(DEFAULT_OUTPUT)))
DATA = Path(os.getenv("FASTPDF_DATA_DIR", str(DEFAULT_DATA)))
OUTPUT.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="FastPDF", description="Every tool you need for PDFs, in one place.")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount("/files", StaticFiles(directory=OUTPUT), name="files")
templates = Jinja2Templates(directory=BASE / "templates")

SITE_NAME = os.getenv("SITE_NAME", "FastPDF")
SITE_TAGLINE = "Every tool you need to work with PDFs, in one place."

CUSTOM_ICONS_DIR = BASE / "static" / "icons-custom"
CUSTOM_ICONS_DIR.mkdir(exist_ok=True)
CUSTOM_EXTENSIONS = {".svg", ".png", ".webp", ".jpg", ".jpeg", ".gif"}


def custom_icons() -> dict[str, str]:
    """Map icon names to files dropped into static/icons-custom/.

    A file named `merge.svg` or `i-merge.png` overrides the built-in merge
    icon everywhere. Names are restricted so only safe, local files resolve.
    """
    found = {}
    for path in CUSTOM_ICONS_DIR.iterdir():
        if not path.is_file() or path.suffix.lower() not in CUSTOM_EXTENSIONS:
            continue
        name = re.sub(r"^i-", "", path.stem)
        if re.fullmatch(r"[A-Za-z0-9_-]+", name):
            found[name] = f"/static/icons-custom/{path.name}"
    return found


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DATA / "users.db")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT, password TEXT, token TEXT)")
    return conn


def ctx(request: Request, **extra):
    icons = custom_icons()
    base = dict(request=request, site=SITE_NAME, tagline=SITE_TAGLINE,
                categories=CATEGORIES, tools=TOOLS, user=None,
                custom_icons=icons, has_custom_icons=bool(icons))
    token = request.cookies.get("fastpdf_session", "")
    if token:
        with db() as conn:
            row = conn.execute("SELECT email, name FROM users WHERE token=?", (token,)).fetchone()
            if row:
                base["user"] = dict(row)
    base.update(extra)
    return base


H1_OVERRIDES = {
    "merge_pdf": "Merge PDF files", "split_pdf": "Split PDF files",
    "compress_pdf": "Compress PDF files", "rotate_pdf": "Rotate PDF files",
    "protect_pdf": "Protect PDF files", "unlock_pdf": "Unlock PDF files",
    "sign_pdf": "Sign PDF files", "compare_pdf": "Compare PDF files",
    "pdf_summarize": "Summarize PDF files", "translate_pdf": "Translate PDF files",
}


def tool_guide(tool: dict) -> dict:
    """SEO and page copy shared by every tool sub-page."""
    name = tool["name"]
    extensions = [e.strip().lower() for e in tool["accept"].split(",") if e.strip()]
    if not extensions:
        noun = "a webpage URL"
        formats = "a webpage URL"
    elif all(e in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp") for e in extensions):
        noun = "images"
        formats = ", ".join(e.lstrip(".").upper() for e in extensions)
    elif all(e in (".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".csv") for e in extensions):
        noun = "documents"
        formats = ", ".join(e.lstrip(".").upper() for e in extensions)
    elif extensions == [".pdf"]:
        noun = "PDF files"
        formats = "PDF"
    else:
        noun = "files"
        formats = ", ".join(e.lstrip(".").upper() for e in extensions)

    action = name if not name.endswith("PDF") or name == "PDF Forms" else name
    if tool["slug"] == "merge_pdf":
        action = "Merge PDF"
    return {
        "h1": H1_OVERRIDES.get(tool["slug"], f"{name} online"),
        "action": action,
        "input_noun": noun,
        "formats": formats,
        "meta_description": f"{name} online. {tool['description']} Free, fast and private with {SITE_NAME}.",
        "steps": [
            ("Add your files", f"Drag and drop {noun} into the uploader or choose them from your device or a web link."
             + (" You can add several files at once." if tool["multiple"] else "")),
            ("Set your options" if tool["options"] else ("Arrange your files" if tool["multiple"] else "Review your file"),
             "Adjust the settings below, or drag your files into the order you want before processing."),
            ("Download the result", f"Press {action} and save your new file instantly. No account needed for basic tools."),
        ],
        "faqs": [
            (f"Is {name} really free?", f"Yes. You can use {name} free of charge without an account. Premium plans add larger limits and advanced features."),
            ("Are my files stored on your servers?", "Files are processed per request and removed when you clear the page. We never use your documents for advertising."),
            ("What formats can I use?", f"This tool accepts {formats}. Files up to 100 MB are supported."),
            ("Does it work on my phone?", "Yes. The uploader, options and download flow are fully responsive on phones and tablets."),
        ],
    }


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "home.html", ctx(request))


@app.get("/tool/{slug}", response_class=HTMLResponse)
def tool_page(slug: str, request: Request):
    tool = BY_SLUG.get(slug)
    if not tool:
        return templates.TemplateResponse(request, "not_found.html", ctx(request), status_code=404)
    return templates.TemplateResponse(request, "tool.html", ctx(request, tool=tool, tools=TOOLS,
                                                               guide=tool_guide(tool)))


INFO_PAGES = {
    "pricing": ("Pricing", "Simple plans for every kind of document work."),
    "features": ("Features", "Everything FastPDF can do for your documents."),
    "security": ("Security", "Your files stay private and protected."),
    "business": ("Business", "Document workflows that scale with your team."),
    "desktop": ("Desktop app", "Work offline with the FastPDF desktop app."),
    "mobile": ("Mobile app", "Your PDF tools, right in your pocket."),
    "about": ("About us", "The story behind FastPDF."),
    "faq": ("Frequently asked questions", "Answers to the questions we hear most."),
    "contact": ("Contact", "We would love to hear from you."),
    "education": ("Education", "FastPDF for students and educators."),
    "help": ("Help center", "Guides and documentation for every tool."),
}


@app.get("/{page}", response_class=HTMLResponse)
def info_page(page: str, request: Request):
    if page in BY_SLUG and page not in INFO_PAGES:
        return tool_page(page, request)
    if page in INFO_PAGES:
        title, subtitle = INFO_PAGES[page]
        return templates.TemplateResponse(request, "info.html", ctx(request, title=title, subtitle=subtitle, page=page))
    if page in ("login", "register"):
        return templates.TemplateResponse(request, "auth.html", ctx(request, mode=page))
    return templates.TemplateResponse(request, "not_found.html", ctx(request), status_code=404)


@app.get("/user/{section}", response_class=HTMLResponse)
def user_section(section: str, request: Request):
    titles = {
        "workflows": ("My workflows", "Chain your favorite tools into reusable automated workflows."),
        "premium": ("FastPDF Premium", "Unlock every tool, larger files and advanced features."),
    }
    title, subtitle = titles.get(section, ("Account", "Manage your FastPDF account."))
    return templates.TemplateResponse(request, "info.html", ctx(request, title=title, subtitle=subtitle, page=section))


@app.get("/api/tools")
def api_tools():
    return {"site": SITE_NAME, "tools": TOOLS, "categories": CATEGORIES}


@app.get("/api/health")
def health():
    return {"status": "ok", "site": SITE_NAME, "tools": len(TOOLS)}


@app.post("/api/process")
async def process(
    tool: str = Form(...),
    options: str = Form("{}"),
    files: list[UploadFile] = File(default=[]),
):
    definition = BY_SLUG.get(tool)
    if not definition:
        return JSONResponse({"error": "Unknown tool."}, status_code=400)
    try:
        opts = json.loads(options or "{}")
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid options."}, status_code=400)
    if not definition["multiple"] and len(files) > 1 and definition["op"] not in ("compare", "sign"):
        return JSONResponse({"error": "This tool accepts one file at a time."}, status_code=400)

    uploaded = []
    url = (opts.get("url") or "").strip()
    # A web link can stand in for an uploaded file on every file-based tool.
    if url and definition["op"] != "html_to_pdf":
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        try:
            local_host = urlparse(url).hostname in ("localhost", "127.0.0.1", "::1")
            async with httpx.AsyncClient(timeout=30, follow_redirects=True, trust_env=not local_host,
                                         headers={"User-Agent": "Mozilla/5.0 FastPDF"}) as client:
                response = await client.get(url)
            response.raise_for_status()
            content = response.content
            if len(content) > 100 * 1024 * 1024:
                return JSONResponse({"error": "The linked file is larger than the 100 MB limit."}, status_code=400)
            filename = Path(urlparse(url).path).name or "download.pdf"
            if "." not in Path(filename).name:
                filename += ".pdf"
            uploaded.append({"filename": filename, "bytes": content})
        except Exception as exc:
            return JSONResponse({"error": f"Could not download the web link: {exc}"}, status_code=400)

    for f in files:
        content = await f.read()
        if len(content) > 100 * 1024 * 1024:
            return JSONResponse({"error": "A file is larger than the 100 MB limit."}, status_code=400)
        uploaded.append({"filename": f.filename or "file", "bytes": content})

    if not uploaded and not (definition["op"] == "html_to_pdf" and url):
        message = "Enter a webpage URL." if definition["op"] == "html_to_pdf" else "Please add at least one file or a web link."
        return JSONResponse({"error": message}, status_code=400)

    operation = OPERATIONS.get(definition["op"])
    if not operation:
        return JSONResponse({"error": "This tool is not implemented yet."}, status_code=501)

    try:
        results = await run_in_threadpool(operation, uploaded, opts)
    except ProcessingError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": f"Could not complete the operation: {exc}"}, status_code=500)

    served = []
    for name, content, mime in results:
        token = uuid.uuid4().hex
        safe = "".join(c for c in name if c.isalnum() or c in "._- ").strip().replace(" ", "_")
        path = OUTPUT / f"{token}_{safe}"
        path.write_bytes(content)
        served.append({"name": name, "url": f"/files/{path.name}", "size": len(content), "mime": mime})
    return {"ok": True, "files": served, "message": "Done! Your files are ready."}


@app.post("/api/ai")
async def ai(request: Request):
    body = await request.json()
    action = body.get("action", "summarize")
    text = (body.get("text") or "")[:20000]
    language = body.get("language", "Spanish")
    if not text.strip():
        return JSONResponse({"error": "No text to process."}, status_code=400)

    token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN", "")
    if token and action == "summarize":
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    "https://router.huggingface.co/hf-inference/models/facebook/bart-large-cnn",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"inputs": text[:4000]},
                )
                if response.status_code == 200:
                    result = response.json()
                    if isinstance(result, list) and result and "summary_text" in result[0]:
                        return {"ok": True, "text": result[0]["summary_text"], "engine": "Hugging Face free inference"}
        except Exception:
            pass
    if token and action == "translate":
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    "https://router.huggingface.co/hf-inference/models/Helsinki-NLP/opus-mt-en-ROMANCE",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"inputs": text[:2000]},
                )
                if response.status_code == 200:
                    result = response.json()
                    if isinstance(result, list) and result and "translation_text" in result[0]:
                        return {"ok": True, "text": result[0]["translation_text"], "engine": "Hugging Face free inference"}
        except Exception:
            pass

    if action == "summarize":
        return {"ok": True, "text": local_summary(text, body.get("length", "Medium")),
                "engine": "built-in extractive summarizer",
                "notice": "Set HF_TOKEN to enable free neural models for better summaries."}
    return {"ok": True, "text": text, "engine": "layout-preserving fallback",
            "notice": f"Set HF_TOKEN to translate with a free AI model. Requested language: {language}."}


@app.post("/api/auth/register")
async def register(request: Request):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    name = (body.get("name") or email.split("@")[0]).strip()
    if "@" not in email or len(password) < 6:
        return JSONResponse({"error": "Enter a valid email and a password of at least 6 characters."}, status_code=400)
    salt = secrets.token_hex(16)
    hashed = hashlib.sha256((salt + password).encode()).hexdigest()
    token = secrets.token_urlsafe(32)
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            return JSONResponse({"error": "An account with that email already exists."}, status_code=400)
        conn.execute("INSERT INTO users VALUES (?,?,?,?)", (email, name, salt + ":" + hashed, token))
    response = JSONResponse({"ok": True, "name": name, "email": email})
    response.set_cookie("fastpdf_session", token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
    return response


@app.post("/api/auth/login")
async def login(request: Request):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row:
        return JSONResponse({"error": "No account found for that email."}, status_code=400)
    salt, hashed = (row["password"] or ":").split(":", 1)
    if hashlib.sha256((salt + password).encode()).hexdigest() != hashed:
        return JSONResponse({"error": "Incorrect password."}, status_code=400)
    token = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute("UPDATE users SET token=? WHERE email=?", (token, email))
    response = JSONResponse({"ok": True, "name": row["name"], "email": email})
    response.set_cookie("fastpdf_session", token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
    return response


@app.post("/api/auth/logout")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie("fastpdf_session")
    return response
