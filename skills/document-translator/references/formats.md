# Format support

| Format | Translated | Preserved | Not translated / limits |
|---|---|---|---|
| **DOCX** | Body paragraphs, headings, lists, tables, text boxes, headers/footers, footnotes/endnotes, hyperlink text | Styles, run formatting (bold/italic/colour/links via `<gN>` groups), images, tables, sections, fields | Comments, charts, SmartArt, text in images, tracked-change deletions. Fallback copies of text boxes (`mc:Fallback`) keep the original text (Word shows the translated `mc:Choice`). Target language is set on runs and as the document default; RTL targets get `w:bidi`/`w:rtl`. |
| **PPTX** | Slide text (placeholders, shapes, groups, tables), speaker notes | Layout, run formatting, images, animations | Slide masters/layouts, charts, SmartArt, text in images. Line breaks inside one run become spaces. Grown text boxes are set to shrink-on-overflow; check them visually. |
| **XLSX** | Text cells, cell comments | Formulas, numbers, formats, sheet names (renaming would break formulas) | Rich text inside a single cell is flattened to that cell's formatting. Charts and data-validation lists are not translated. |
| **PDF** | Reading-order headings, paragraphs, list items (one- and two-column layouts), OCR text for scanned pages with `--ocr` | Document structure (title/headings/paragraphs/lists) | Running headers/footers and page numbers are dropped; small chart labels are skipped; tables and equations come out as text; images are not carried over. Output is re-typeset (`.docx` recommended). RTL PDF output needs `arabic-reshaper` + `python-bidi`; Indic/Thai/Khmer scripts need `.docx`/`.html` output (no shaping in the PDF renderer). Set `DOCTR_FONT=/path/font.ttf` if glyphs are missing. |
| **Markdown** | Headings, paragraphs, lists, block quotes, table cells, footnotes, link text, image alt text | Code blocks, inline code, link/image URLs, math (`$…$`, `$$…$$`), HTML blocks, front matter, reference definitions, hard line breaks | Soft-wrapped paragraphs are re-joined onto one line (renders identically). Raw HTML blocks are kept as-is. |
| **HTML** | Block text with inline markup, `<title>`, `alt`/`title`/`placeholder`/`aria-label`, meta description/OG tags | All markup, scripts, styles, `<code>/<pre>`, anything with `translate="no"` or class `notranslate` | `<html lang>` is updated and `dir="rtl"` set for RTL targets. |
| **TXT** | Paragraphs (split on blank lines) | Line breaks within paragraphs, URLs | — |
| **SRT / VTT** | Cue text | Numbering, timings, cue settings, `<i>`/`{\an8}` tags, VTT header/NOTE/STYLE blocks | `check.py` warns when a cue exceeds 2 lines × 42 characters. |

## Protected spans (`⟦n⟧` tokens)

Every format protects URLs, e-mail addresses and template placeholders (`{name}`, `{{var}}`,
`${var}`, `%s`, `%(name)s`). Markdown also protects inline code, math, link targets, footnote
references, autolinks and inline HTML; HTML protects inline tags; subtitles protect styling tags.

## Encoding

Text formats are read as UTF-8 (BOM respected), falling back to cp1252/latin-1, and are
always written as UTF-8 with the original line endings.
