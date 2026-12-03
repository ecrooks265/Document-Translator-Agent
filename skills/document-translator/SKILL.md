---
name: document-translator
description: Translate documents (DOCX, PPTX, XLSX, PDF, Markdown, HTML, TXT, SRT/VTT) into another language while keeping formatting. Use when asked to translate a file.
---

# Document Translator

Use this for files, including requests like "translate this PDF into Spanish", "make a French
version of this deck", "bilingual version of this paper" or "translate these subtitles", with or
without a glossary. For a few sentences pasted in chat, just translate them directly.

Translate a document segment by segment and write it back in the **same format**
with styles, tables, images, links, code and layout preserved. You (Claude) do the
translating; the scripts handle extraction, protection of things that must not
change, validation and reassembly.

Scripts are in `scripts/` next to this file. Run them with `python3 <skill-dir>/scripts/<name>.py`.
Install dependencies once if imports fail: `pip install -r <skill-dir>/requirements.txt`.

**If this skill reached you as text rather than as a folder on disk** (some marketplaces load skills
into the conversation), first write every file under `scripts/` and `requirements.txt` to a local
folder with the same relative paths (`scripts/doctr/*.py` included), then run the commands from there.
The scripts import each other, so they only work together.

## Workflow

### 1. Extract

```bash
python3 scripts/extract.py INPUT -o work/NAME.json --target "<language>" \
    [--source <lang>] [--glossary terms.csv] [--dnt "Acme" "Kubernetes"] [--notes "formal, for clinicians"]
```

- `--target` accepts names or codes: `Spanish`, `es`, `pt-BR`, `Chinese (Traditional)`, `zh-TW`.
- Supported: `.docx .pptx .xlsx .pdf .md .html .txt .srt .vtt`. For `.doc .ppt .xls .odt .rtf`,
  convert first: `soffice --headless --convert-to docx FILE` (or pptx/xlsx).
- PDFs: scanned pages are reported; re-run with `--ocr [--ocr-lang deu]` if they matter.
- Reference lists / bibliographies are **left untranslated** by default (cited titles keep their
  original language). Pass `--translate-references` if the user wants them translated.
- Ask the user only if the target language is unclear. If they gave terminology, register or
  audience, pass it via `--glossary`, `--dnt`, `--notes`.

The summary line shows how much text there is. Tell the user the size if it is large
(> ~20k words) before spending a long time on it.

### 2. Translate in batches

Loop until `next` reports `"done": true`:

```bash
python3 scripts/segtool.py next work/NAME.json --n 40        # prints a JSON batch
# translate every segment in the batch, write {"s00012": "…", "s00013": "…"} to a file
python3 scripts/segtool.py apply work/NAME.json work/batch.json
```

Each batch includes the target language, the user's notes, matching glossary and
do-not-translate terms, and a little preceding context. Follow its `rules`, in short:

- **`⟦n⟧` tokens** stand for code, URLs, placeholders, inline tags or line breaks. Keep each one
  exactly once; move it if word order requires.
- **`<g0>…</g0><g1>…</g1>`** mark differently formatted runs (bold, italic, a link). Keep all pairs
  in order; move words between them so the formatting lands on the right words. A pair may be empty.
- Keep Markdown markers (`**`, `_`, `[text]`), numbers, units, product names and code unchanged.
- Translate the meaning in natural, idiomatic target-language prose at the source's register.
  Keep terminology consistent across batches (reuse your earlier choices; see `context_before`).
- Return only the translation strings: no notes, quotes or alternatives.

`apply` rejects segments with lost tokens/tags and says why; fix those and apply them again.
Identical segments are translated once and copied automatically. Re-applying an id overwrites it.

See `references/translation-quality.md` for language-specific conventions (quotes, number and
date formats, formality, CJK/RTL). Read it when translating into a language you'd want a refresher on.

### 3. Check

```bash
python3 scripts/check.py work/NAME.json
```

Fix every ERROR (re-`apply` corrected segments). Review warnings: changed numbers, glossary
misses, untranslated text, suspicious lengths, subtitle lines > 42 chars. Many are fine
(e.g. a name that is identical in both languages); fix the real ones.

### 4. Rebuild

```bash
python3 scripts/rebuild.py work/NAME.json OUTPUT.<ext> [--bilingual]
```

- **Same extension as the source** edits a copy of the original: formatting, images, tables,
  slide layout, formulas and code are kept. Name it like `report.fr.docx`.
- **PDF sources** can't be edited in place; choose `.docx` (best for editing), `.pdf`, `.html`
  or `.md`. The output is re-typeset from headings/paragraphs/lists, not a facsimile of the page.
- `--bilingual` keeps the original next to the translation (paragraph pairs in DOCX/PPTX,
  two-column table for PDF/DOCX/HTML renders, both lines in subtitles). Good for study and review.
- Never overwrite the source; the script refuses.

### 5. Verify and deliver

Open the output to check it. For DOCX/PPTX/XLSX, render it
(`soffice --headless --convert-to pdf OUTPUT`) and look at a few pages, especially slides whose
text grew (PPTX text boxes that grew are set to shrink-on-overflow; the script says how many).
Tell the user anything that was not translated (references, scanned pages without OCR,
images containing text, charts/SmartArt) and offer the bilingual version if useful.

## Other tools

| Need | Command |
|---|---|
| Progress | `segtool.py status WORK` |
| Change target / glossary / notes later | `segtool.py config WORK --target it --glossary g.csv` |
| Very large document, user has an MT key | `mt.py WORK --engine deepl\|google\|libre\|argos\|mcp` (see docstring), then review a sample and run `check.py` |
| Human translator / CAT tool hand-off | `segtool.py export WORK --out file.xlf` (or `.csv`), later `segtool.py import WORK file.xlf` |
| Reuse past translations | `segtool.py apply … --tm tm.json` to save, `segtool.py fill-tm WORK --tm tm.json` to reuse |
| Quality score vs a reference | `score.py --work WORK --ref-work REF.json` (chrF; BLEU with sacrebleu) |
| Start over on some segments | `segtool.py reset WORK --ids s00010 s00011` |

Glossary files: CSV/TSV with `source,target` columns (header optional) or JSON `{"term": "translation"}`.

## Format notes

See `references/formats.md` for what each format keeps and its limits (e.g. text inside images
is not translated; XLSX sheet names stay unchanged so formulas keep working; PDF output is reflowed).
