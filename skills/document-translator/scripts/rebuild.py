#!/usr/bin/env python3
"""Write the translated document.

    python rebuild.py work/report.json report.fr.docx            # same format, layout kept
    python rebuild.py work/paper.json paper.fr.pdf                # PDF -> re-typeset PDF
    python rebuild.py work/paper.json paper.fr.docx --bilingual   # side-by-side for reading

Same-format output (.docx/.pptx/.xlsx/.html/.md/.txt/.srt/.vtt) edits a copy of
the original so styles, images and layout are kept. Any other output
extension (.md .html .docx .pdf .txt) re-typesets from the text structure.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doctr import formats, workfile  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("output")
    ap.add_argument("--bilingual", action="store_true",
                    help="keep the original next to the translation")
    ap.add_argument("--allow-missing", action="store_true",
                    help="build even if some segments are untranslated (they stay in the source language)")
    ap.add_argument("--no-shrink", action="store_true",
                    help="PPTX: don't switch grown text boxes to shrink-on-overflow")
    args = ap.parse_args()

    work = workfile.load(args.work)
    pending = workfile.pending(work)
    if pending and not args.allow_missing:
        raise SystemExit(f"{len(pending)} segment(s) are still untranslated "
                         f"(first: {pending[0]['id']}). Finish them or pass --allow-missing.")
    if os.path.abspath(args.output) == work["source"]["path"]:
        raise SystemExit("Refusing to overwrite the source document; choose another output path.")
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    notes = formats.rebuild(work, args.output, bilingual=args.bilingual,
                            shrink_on_overflow=not args.no_shrink)
    for n in notes:
        print("note: " + n)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
