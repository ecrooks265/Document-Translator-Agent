"""Glossary loading and matching."""
from __future__ import annotations

import csv
import json
import os
import re
from typing import Dict, List


def load_glossary(path: str) -> Dict[str, str]:
    """Load ``source -> target`` terms from .json, .csv or .tsv (header row optional)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return {d["source"]: d["target"] for d in data}
        return {str(k): str(v) for k, v in data.items()}
    delim = "\t" if ext == ".tsv" else ","
    terms: Dict[str, str] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.reader(f, delimiter=delim)):
            if len(row) < 2 or not row[0].strip():
                continue
            if i == 0 and row[0].strip().lower() in ("source", "term", "src", "en"):
                continue
            terms[row[0].strip()] = row[1].strip()
    return terms


def _term_re(term: str) -> re.Pattern:
    # whole-word match where the term starts/ends with a word character
    pre = r"(?<!\w)" if re.match(r"\w", term) else ""
    post = r"(?!\w)" if re.search(r"\w$", term) else ""
    return re.compile(pre + re.escape(term) + post, re.I)


def terms_in(text: str, glossary: Dict[str, str]) -> Dict[str, str]:
    return {s: t for s, t in glossary.items() if _term_re(s).search(text)}


def dnt_in(text: str, dnt: List[str]) -> List[str]:
    return [d for d in dnt if _term_re(d).search(text)]


def contains(text: str, term: str) -> bool:
    return bool(_term_re(term).search(text))
