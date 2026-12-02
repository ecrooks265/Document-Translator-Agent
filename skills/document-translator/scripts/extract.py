#!/usr/bin/env python3
"""Extract translatable segments from a document into a JSON work file.

    python extract.py report.docx -o work/report.json --target French

Supported: .docx .pptx .xlsx .md .txt .html .srt .vtt .pdf
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doctr import formats, workfile  # noqa: E402
from doctr.glossary import load_glossary  # noqa: E402
from doctr.langs import resolve_language  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--out", help="work file to write (default: <input>.segments.json)")
    ap.add_argument("--target", help="target language name or code, e.g. French, fr, zh-CN")
    ap.add_argument("--source", help="source language (optional; informational)")
    ap.add_argument("--glossary", help="term list (.csv/.tsv/.json): source,target")
    ap.add_argument("--dnt", nargs="*", default=[], help="terms that must stay as-is (brands, product names)")
    ap.add_argument("--notes", default="", help="style notes for the translator (register, audience...)")
    ap.add_argument("--ocr", action="store_true", help="OCR scanned PDF pages with tesseract")
    ap.add_argument("--ocr-lang", default="eng", help="tesseract language(s), e.g. eng, deu, eng+fra")
    ap.add_argument("--translate-references", action="store_true",
                    help="also translate bibliography/reference lists (kept as-is by default)")
    args = ap.parse_args()

    work = formats.extract(args.input, ocr=args.ocr, ocr_lang=args.ocr_lang,
                           translate_references=args.translate_references)
    if args.target:
        work["target_lang"] = resolve_language(args.target)[0]
    if args.source:
        work["source_lang"] = resolve_language(args.source)[0]
    if args.glossary:
        work["glossary"] = load_glossary(args.glossary)
    work["do_not_translate"] = args.dnt
    work["notes"] = args.notes

    out = args.out or args.input + ".segments.json"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    workfile.save(work, out)

    segs = work["segments"]
    todo = list(workfile.translatable(work))
    chars = sum(len(s["text"]) for s in todo)
    words = sum(len(s["text"].split()) for s in todo)
    unique = len({s["text"] for s in todo})
    print(f"format: {work['source']['format']}  segments: {len(segs)}  to translate: {len(todo)} "
          f"({unique} unique, ~{words} words, {chars} chars)")
    print(f"work file: {out}")
    if work.get("references_skipped"):
        print(f"note: {work['references_skipped']} reference-list entries left untranslated "
              f"(use --translate-references to include them)")
    info = work.get("pdf_info")
    if info:
        print(f"pdf: {info['pages']} pages, {info['two_column_pages']} two-column")
        if info["scanned_pages"] and not info["ocr_pages"]:
            print(f"WARNING: pages {info['scanned_pages']} have no text layer (scanned). Re-run with --ocr.")
    if not todo:
        print("WARNING: nothing to translate was found.")


if __name__ == "__main__":
    main()
