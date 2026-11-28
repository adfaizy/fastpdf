# Custom icons (Flaticon drop-in folder)

Any image file placed here **automatically replaces** the built-in icon of the
same name across the whole site — home cards, menus, tool pages, sidebars,
upload lists and download results. No code changes or server restart needed;
just refresh the page.

## How to add an icon from Flaticon

1. Download an icon from <https://www.flaticon.com/>.
2. Save it in this folder as `<icon-name>.svg` (or `.png`, `.webp`, `.jpg`, `.jpeg`, `.gif`).
   The `i-` prefix is optional, so both `merge.svg` and `i-merge.svg` work.
3. Refresh FastPDF. The icon is applied everywhere that name is used.

SVG is recommended: it stays sharp at every size and is usually only a few KB.

## Icon names you can override

Tool icons: `merge`, `split`, `remove`, `extract`, `organize`, `scan`, `insert`,
`nup`, `booklet`, `mix`, `blank`, `reverse`, `splitby`, `removeblank`, `compress`,
`repair`, `ocr`, `resize`, `flatten`, `grayscale`, `invert`, `audit`, `sanitize`,
`preflight`, `toscan`, `jpgpdf`, `wordpdf`, `pptpdf`, `excelpdf`, `htmlpdf`,
`txtpdf`, `mdpdf`, `csvpdf`, `openofficepdf`, `rtfpdf`, `emailpdf`, `svgpdf`,
`xmlpdf`, `epubpdf`, `pdfjpg`, `pdfword`, `pdfppt`, `pdfexcel`, `pdfa`, `pdftext`,
`extractimages`, `pdfhtml`, `pdfjson`, `pdfsvg`, `tables`, `pdfxml`, `pdfepub`,
`extractatt`, `extractlink`, `rotate`, `pagenumber`, `watermark`, `crop`, `edit`,
`forms`, `headerfooter`, `bates`, `metadata`, `attach`, `flip`, `unlock`,
`protect`, `sign`, `redact`, `compare`, `summarize`, `translate`, `markdown`,
`chat`, `flashcards`, `slides`, `search`, `bookmark`, `splithalf`, `invoice`,
`createform`, `noannot`, `background`, `formfields`, `replace`, `highlight`,
`hyperlink`.

Interface icons: `globe`, `menu`, `chevron`, `upload`, `shield`, `lock`, `doc`,
`desktop`, `mobile`, `business`.

Uploaded-file icons: `pdf`, `word`, `excel`, `powerpoint`, `image`, `archive`, `text`.

## Licence and attribution

Flaticon's free icons are typically **free for personal and commercial use with
attribution** under the Freepik licence; premium icons need a paid licence. Check
the licence shown next to each icon you download.

When this folder contains any custom icon, FastPDF automatically adds a
"Custom icons from Flaticon" credit line to the footer. If you use a premium
licence that does not require attribution, remove or edit that line in
`templates/base.html` and keep proof of your licence with your project.

Do not copy icons from other sites into this folder unless you have the right to
use them.
