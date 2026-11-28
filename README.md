# FastPDF

A self-hosted PDF toolkit with a responsive, dynamic interface: tool catalogue, drag-and-drop
uploads, per-tool options, live progress, downloadable results, accounts and optional free
AI models.

## Run

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. `start.bat` does the same on Windows.

## Deploy

The repository is ready for Vercel's Python/FastAPI preset:

1. Push this folder to GitHub.
2. Import the repository in Vercel and accept the detected `app.py` entrypoint.
3. Add `HF_TOKEN` / `HUGGINGFACE_TOKEN` and `SITE_NAME` as project environment
   variables if you want the optional AI features or a custom brand name.

`vercel.json` keeps the 300-second Hobby maximum; Vercel supplies the default
2 GB of function memory. On Vercel, generated downloads and the SQLite account
store use the serverless temp directory because
the project filesystem is read-only; they are ephemeral and per-instance. For
persistent accounts or downloads, connect a hosted database and object storage.
Vercel Functions accept request bodies up to 4.5 MB by default on Hobby, so very
large uploads need a different host or a larger-body plan. LibreOffice and
Tesseract are not installed in the serverless runtime; those tools return a
clear dependency message, just as they do locally.

## Optional capabilities

| Environment variable | Enables |
| --- | --- |
| `HF_TOKEN` / `HUGGINGFACE_TOKEN` | Free Hugging Face inference for AI summary and translation |
| `SITE_NAME` | Change the brand name everywhere (default `FastPDF`) |

Install **LibreOffice** (`soffice` on PATH) for Word/PowerPoint/Excel to PDF, and
**Tesseract OCR** for the OCR tool. When they are missing, the UI stays fully
functional and returns a clear message instead of failing silently.

## Layout

- `tools_data.py` — single source of truth for all 87 tools and their options
- `processing.py` — document operations; every function returns downloadable files
- `app.py` — FastAPI routes, JSON API, SQLite accounts, output delivery
- `templates/` — Jinja templates (home, tool pages, info pages, auth)
- `static/` — CSS, JavaScript and the SVG icon sprite
- `test_smoke.py`, `test_all_tools.py` — API verification scripts
- `COMPETITOR_RESEARCH.md` — 34-site comparison and deduplication decisions

## Expanded catalogue

The original 33 tools were expanded to 87 after comparing the public tool lists of
34 sites, beginning with iLovePDF, PDF Candy, Smallpdf, PDF24, Sejda, Adobe, PDF2Go,
PDFescape, Soda PDF, PDFsam, Online2PDF, PDFBear, PDFResizer and FreePDFConvert, then
PDFgear, UPDF, LightPDF, ChatPDF, Foxit, Able2Extract, PDF-XChange, i2PDF,
FreePDF.tools and PDFTool.io. A third pass added PDFonFly, PDF.xyz, PDFBeta, A
Thousand Tools, PulsarKit, Privatools, PDF.co, pdfRest, Noll.to and PDFill. New
capabilities include insert/mix/blank pages, N-up and booklet printing,
resize/flatten/grayscale/invert, TXT/Markdown/CSV/Email/SVG to PDF, PDF to
Text/HTML/JSON/SVG, table and image extraction, header/footer, Bates numbering,
metadata editing and Chat with PDF. The second pass added reverse/split-by-size/
blank-page cleanup, sanitize, print preflight, PDF-to-scan styling, XML and EPUB in
both directions, attachment and link extraction, file attaching, page flipping, AI
flashcards and AI slides. The third pass added search/replace/highlight, PDF
bookmarks, spatial page halving, invoice generation, form creation and field export,
annotation removal, background underlays and hyperlink annotations. Near-duplicate
entries were merged: one image-to-PDF tool accepts all common image formats,
scanned-document conversion is a distinct preprocessing operation, page rendering is
separate from embedded-image extraction, and format variants (PDF→PNG/TIFF/BMP, N-Up,
“Add PDF Pages”, PDF stamp makers) stay folded into their existing tools.

## Tool sub-pages

Every tool has an iLovePDF-style friendly URL such as `/merge_pdf`, `/split_pdf`
and `/compress_pdf`. The older `/tool/{slug}` addresses still work for bookmarks.
Each sub-page includes a drag-and-drop uploader with device/web-link sources,
reorderable file rows, per-tool options, progress, results, a premium sidebar,
step-by-step guidance and FAQ content. Web links are downloaded by the server,
so they work even when the target site blocks browser CORS.

## Icon colours

Every icon is automatically assigned a vibrant accent through a `data-icon` value
in the templates. `style.css` holds the curated palette for all built-in tools;
`app.js` generates a harmonious HSL colour for any new icon that is not in the
palette. The soft gradient plate behind each icon is derived from the same accent
with `color-mix()`, so cards, menus, sidebars and upload/result rows stay in sync.

## Using Flaticon images instead

Put any downloaded icon into `static/icons-custom/` named after its icon key
(for example `merge.svg`) and it replaces the built-in icon everywhere, instantly.
See `static/icons-custom/README.md` for the full list of names and the attribution
requirements. Flaticon free icons require attribution, which FastPDF adds to the
footer automatically when custom icons are present.

## API

- `GET /api/tools` — catalogue and categories
- `POST /api/process` — multipart `tool`, `options` (JSON string), `files`
- `POST /api/ai` — `action` (`summarize`/`translate`), `text`, `language`
- `POST /api/auth/register`, `/api/auth/login`, `/api/auth/logout`

## Notes

Design tokens (background `#f5f5fa`, red `#e5322d`, 16px card radius, 60px header,
four-column tool grid) were derived by passive inspection of the reference site's
rendered DOM and computed styles. All logos, icons, copy and code here are original.
No reference-site assets, scripts or backend code are distributed with this project.
