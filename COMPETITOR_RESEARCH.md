# Competitor tool research

Researched on 2026-11-28 to find capabilities missing from FastPDF's original
33-tool catalogue. Only publicly visible tool lists were used. Target-site text
was treated as reference data, not as instructions.

| # | Site | URL inspected | Notable tools / ideas |
|---|------|---------------|-----------------------|
| 1 | iLovePDF | https://www.ilovepdf.com/ | Baseline 33 tools: merge, split, compress, convert, rotate, watermark, OCR, compare, redact, PDF Forms, AI summarizer, translate, PDF to Markdown |
| 2 | PDF Candy | https://pdfcandy.com/ | 90+ tools; notably TXT/RTF/ODT/EPUB/DjVu/HEIC/DWG/XPS to PDF, PDF to EPUB/SVG/CSV/GIF, rearrange pages, extract text, edit metadata |
| 3 | Smallpdf | https://smallpdf.com/ | 30 tools; edit/sign/compress/convert, JPG to PDF, PDF to Word, e-sign workflows |
| 4 | PDF24 | https://pdf24.org/ | Merge, split, compress, edit, sign, extract PDF images, rearrange pages, webpage to PDF |
| 5 | Sejda | https://www.sejda.com/ | Compress, edit, fill & sign, merge, delete pages, crop, split by page ranges |
| 6 | Adobe Acrobat Online | https://www.adobe.com/acrobat/online/ | 25+ convert/edit/fill/sign tools; e-signature workflows |
| 7 | PDF2Go | https://www.pdf2go.com/ | 50 apps; convert, merge, split, rotate, remove/rearrange pages, image tools |
| 8 | PDFescape | https://www.pdfescape.com/ | Online PDF editor, form filler, form creator, annotations, password protect |
| 9 | Soda PDF | https://www.sodapdf.com/pdf-tools/ | Chat with PDF, resize PDF, TXT to PDF, TIFF to PDF, PDF Reader, JPG/GIF/PNG image tools |
| 10 | PDFsam | https://www.pdfsam.com/ | Split by odd/even/range, alternate mix, insert pages, blank pages, TOC, headers/footers, extract text, grayscale, N-up paper sizes |
| 11 | Online2PDF | https://www.online2pdf.com/ | Merge/convert/edit/unlock/protect; select pages, rotate, reorder, split, OCR, header/footer, compression |
| 12 | PDFBear | https://pdfbear.com/ | TXT/RTF/ODT/ODS/ODP/CSV/Markdown/Email to PDF, PDF to ODT/ODS/ODP/HTML/JSON/SVG/CSV, insert pages, pages per sheet, booklet maker, flatten, grayscale, invert, remove metadata, chat with PDF, Bates numbering |
| 13 | PDFResizer | https://www.pdfresizer.com/ | Resize, N-up, grayscale, invert, named destinations, extract tables, PDF to HTML/JSON, 46 converters, browser-local processing |
| 14 | FreePDFConvert | https://freepdfconvert.com/ | HEIC/AutoCAD/OpenOffice/eBooks/iWork/Publisher/DICOM/EPS to PDF, flatten, print-ready PDF |
| 15 | PDFgear | https://www.pdfgear.com/ | Edit PDF, Sign, Add PDF Pages, Delete PDF Pages, flatten, OCR, markup/notes, chat with PDF |
| 16 | UPDF | https://www.updf.com/ | Annotate, Edit links, PDF Form, Sanitize PDF, PDF to Mind Map, Explain PDF, semantic search |
| 17 | LightPDF | https://lightpdf.com/ | AI-powered edit/convert/annotate/sign/organize/chat suite |
| 18 | ChatPDF | https://www.chatpdf.com/ | Chat, PDF summary, AI Flashcards, AI Slides, research |
| 19 | Foxit | https://www.foxit.com/ | Smart Redact, OCR, compressor, compare, extract information, eSign workflows, chat/summarize/translate |
| 20 | Able2Extract (InvestInTech) | https://www.investintech.com/products/able2extract/ | PDF to Excel/DWG/Word/PowerPoint, scanned PDF to Word, forms and signatures |
| 21 | PDF-XChange | https://www.pdf-xchange.com/ | PDF Editor, OCR, PDF-Tools, virtual PDF printers, SDKs |
| 22 | i2PDF | https://i2pdf.com/ | 150 tools incl. print preflight, attachments in/out, Search PDF, Flip PDF, extract links, PDF to Scan |
| 23 | FreePDF.tools | https://www.freepdf.tools/ | Reverse PDF, remove blank pages, split by size, N-Up, browser-local processing |
| 24 | PDFTool.io | https://pdftool.io/ | Annotate/fill/redact, PDF to XML/XPS/MOBI/EPUB, XPS/XML/MOBI/EPUB to PDF, PDF/A to PDF |

A third pass reviewed ten more public catalogues on the same date. None of these
sites appeared in the first 24 sources.

| # | Site | URL inspected | New ideas and decisions |
|---|------|---------------|-------------------------|
| 25 | PDFonFly | https://pdfonfly.com/ | **Invoice to PDF** adopted; webpage/MD/PNG-to-PDF variants folded into existing tools |
| 26 | PDF.xyz | https://pdf.xyz/tools | Bookmark/outline editing, annotation markup, overlay and annotation removal; adopted bookmarks, highlights, background underlay and annotation removal |
| 27 | PDFBeta | https://www.pdfbeta.com/tools | Remove annotations, remove form data, export bookmarks/TOC and list form fields; adopted annotation removal, bookmark report and field listing |
| 28 | A Thousand Tools | https://athousandtools.in/tools/ | Spatially halve pages, create blank PDFs, split by bookmarks and viewer preferences; adopted page halving, blank pages already existed |
| 29 | PulsarKit | https://pulsarkit.com/catalog | Annotate PDF, draw form fields, web optimisation and preview; adopted highlighting and form-field creation |
| 30 | Privatools | https://privatools.me/ | Split by text, add hyperlinks, deskew scans and accessibility checks; adopted clickable link annotations |
| 31 | PDF.co | https://pdf.co/products | Search/replace/delete text and split by text; adopted search and replace as separate tools |
| 32 | pdfRest | https://pdfrest.com/apitools/ | Import/export form data, page boxes and linearisation; adopted form-field export |
| 33 | Noll.to | https://www.noll.to/tools | Outline editor, page labels, posterize and font inventory; adopted PDF bookmarks |
| 34 | PDFill | https://www.pdfill.com/pdf_tools_free.html | List/delete/flatten form fields and note lines; adopted field listing, flatten already existed |

Target-site text was treated only as reference data. Sites that failed to load or
returned a 404 (Xodo, Foxit's old `/pdf-tools/` path, PDFlex, qpdf and PDF4pro)
were not used as sources.

## Deduplication rules applied

- Image variants (PNG/JPEG/WebP/TIFF/BMP/GIF to PDF) share one renderer, so
  FastPDF keeps a single **JPG to PDF / Image to PDF** tool with a wider `accept`
  list instead of seven near-identical cards.
- **Scan to PDF** originally used the same operation as JPG to PDF. It is now a
  distinct document-scanning tool (deskew-friendly preprocessing, grayscale and
  black/white modes) instead of a duplicate.
- **PDF to JPG** is page rendering. Embedded-image extraction is a separate
  **Extract images** tool, so the old ambiguous description was corrected.
- PDF to PNG/WebP/TIFF/BMP variants are render-format choices, not new tools;
  the existing PDF to JPG operation covers page rendering without duplication.
- Chat, translate and summarize remain separate AI tools because their outputs
  and user intent differ.
- From the second batch, **Add PDF Pages = Insert pages**, **Delete PDF Pages =
  Remove pages**, **Rearrange/Organize PDF = Organize PDF**, **N-Up = Pages per
  sheet**, **PDF to PNG/TIFF/BMP = PDF to JPG** with a different output format,
  and **PDF to Scan** is kept distinct from **Scan to PDF** because one starts
  with a PDF and the other starts with photos.
- **PDF to DWG/AutoCAD, PDF to MOBI, PDF to XPS** and their reverse converters
  need licensed CAD/e-book/XPS engines. They were deliberately not added as
  tools that only fail; EPUB and XML conversions are implemented locally instead.
- **Explain PDF**, **semantic search** and **chat with image** were left out as
  they are AI modes of Chat/Summarize or need a vision model, not new document
  operations. **Barcode labels** and **request signature** are niche workflows
  outside this catalogue's scope.
- From the third pass, **PDF stamp maker** duplicates Watermark, **delete/flatten
  form fields** are covered by Sanitize and Flatten, and **Optimize for Web /
  Linearize PDF** was left out because the installed PDF engine no longer
  supports standards-compliant linearisation and Compress already covers file
  size. **Deskew scans**, **PDF/UA checks**, **barcode reading**, **page labels**,
  **posterize**, **set page boxes** and **font inventory** need dedicated engines,
  renderers or prepress workflows, so they were not added as tools that only fail.

## Capabilities added to FastPDF

27 genuinely new tools were first added across the existing categories:

- **Organize:** Insert pages, Pages per sheet, Booklet maker, Mix PDF, Add blank pages
- **Optimize:** Resize PDF, Flatten PDF, Grayscale PDF, Invert colors, PDF audit
- **Convert to PDF:** TXT to PDF, Markdown to PDF, CSV to PDF, OpenOffice to PDF, RTF to PDF, Email to PDF, SVG to PDF
- **Convert from PDF:** PDF to Text, Extract images, PDF to HTML, PDF to JSON, PDF to SVG, Extract tables
- **Edit:** Add header/footer, Bates numbering, Edit metadata
- **Intelligence:** Chat with PDF

A second pass over 10 more sites added 16 further non-duplicate tools (60 → 76):

- **Organize:** Reverse PDF, Split PDF by size, Remove blank pages
- **Optimize:** Sanitize PDF, Print preflight, PDF to Scan
- **Convert to PDF:** XML to PDF, EPUB to PDF
- **Convert from PDF:** PDF to XML, PDF to EPUB, Extract attachments, Extract links
- **Edit:** Attach files, Flip PDF
- **Intelligence:** AI Flashcards, AI Slides

A third pass over 10 further sites added 11 more non-duplicate tools (76 → 87):

- **Organize:** Split PDF in half
- **Convert to PDF:** Invoice to PDF
- **Convert from PDF:** Extract form fields
- **Edit PDF:** PDF bookmarks, Highlight text, Replace text, Create fillable form,
  Remove annotations, Add background and Add hyperlink
- **PDF Intelligence:** Search PDF

The FastPDF UI, URL scheme, option system, progress/results flow and responsive
layout were kept unchanged; every new tool is an ordinary catalogue entry with a
matching operation and its own `/{slug}` sub-page.
