#!/usr/bin/env python3
"""Quality checks on a translated work file (run before rebuild.py).

Errors (exit code 1): missing translations, lost/extra ⟦n⟧ tokens, broken <gN> tags.
Warnings: numbers changed, glossary/do-not-translate terms not respected, text left
untranslated, suspicious length, subtitle lines too long, source file changed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doctr import workfile  # noqa: E402
from doctr.glossary import contains  # noqa: E402
from doctr.langs import is_cjk  # noqa: E402
from doctr.tokens import strip_markup  # noqa: E402
from doctr.batching import validate  # noqa: E402

NUM_RE = re.compile(r"\d+(?:[.,   ]\d+)*")


def _numbers(text: str) -> Counter:
    # 1,000.5 / 1.000,5 / 1 000,5 all normalise to their digit string
    return Counter(re.sub(r"\D", "", m) for m in NUM_RE.findall(strip_markup(text)))


def check(work: dict, max_ratio: float = 2.5, min_ratio: float = 0.33):
    errors, warnings = [], []
    tgt = work.get("target_lang") or ""
    src_lang = work.get("source_lang") or ""
    glossary = work.get("glossary") or {}
    dnt = work.get("do_not_translate") or []

    path = work["source"]["path"]
    if not os.path.exists(path):
        errors.append(f"source file missing: {path}")
    elif work["source"]["format"] not in ("markdown", "txt", "srt", "vtt", "pdf") and \
            workfile.sha256_file(path) != work["source"]["sha256"]:
        errors.append("source file changed since extraction; re-run extract.py (locations may be wrong)")

    for s in workfile.translatable(work):
        sid, src, tr = s["id"], s["text"], s.get("translation")
        if not tr:
            errors.append(f"{sid}: not translated")
            continue
        for e in validate(s, tr):
            errors.append(f"{sid}: {e}")
        if _numbers(src) != _numbers(tr):
            warnings.append(f"{sid}: numbers differ {sorted(_numbers(src).elements())} -> "
                            f"{sorted(_numbers(tr).elements())}")
        for term, want in glossary.items():
            if contains(src, term) and not contains(tr, want):
                warnings.append(f"{sid}: glossary '{term}' should be '{want}'")
        for term in dnt:
            if contains(src, term) and not contains(tr, term):
                warnings.append(f"{sid}: do-not-translate term '{term}' missing")
        plain_src, plain_tr = strip_markup(src).strip(), strip_markup(tr).strip()
        if plain_src == plain_tr and len(plain_src.split()) >= 3 and src_lang != tgt:
            warnings.append(f"{sid}: identical to source (untranslated?)")
        if len(plain_src) >= 25 and not (is_cjk(tgt) or is_cjk(src_lang)):
            ratio = len(plain_tr) / max(1, len(plain_src))
            if ratio > max_ratio or ratio < min_ratio:
                warnings.append(f"{sid}: length ratio {ratio:.2f} (possible omission or addition)")
        if s["kind"] == "cue":
            lines = tr.split("\n")
            if len(lines) > 2 or any(len(strip_markup(ln)) > 42 for ln in lines):
                warnings.append(f"{sid}: subtitle exceeds 2 lines × 42 chars")
    return errors, warnings


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--max-warnings", type=int, default=60)
    args = ap.parse_args()
    work = workfile.load(args.work)
    errors, warnings = check(work)
    if args.json:
        print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False, indent=1))
    else:
        total = sum(1 for _ in workfile.translatable(work))
        print(f"{total} translatable segments: {len(errors)} error(s), {len(warnings)} warning(s)")
        for e in errors[: args.max_warnings]:
            print("ERROR   " + e)
        for w in warnings[: args.max_warnings]:
            print("warning " + w)
        hidden = max(0, len(errors) + len(warnings) - 2 * args.max_warnings)
        if hidden:
            print(f"... {hidden} more (use --json)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
