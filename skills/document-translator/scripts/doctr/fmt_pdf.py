"""PDF: extract reading-order text blocks (headings, paragraphs) for translation.

PDF has no editable text flow, so a translated PDF is *re-typeset* from the
extracted structure (see render.py) rather than edited in place. Handles
one- and two-column layouts, de-hyphenation, running headers/footers and
page numbers; scanned pages can be OCR'd with Tesseract (``--ocr``).
"""
from __future__ import annotations

import collections
import os
import re
import shutil
import subprocess
import tempfile
from statistics import median
from typing import Dict, List, Optional

from .refs import REF_HEADING_RE
from .tokens import COMMON_PATTERNS, protect
from .workfile import SegmentBuilder

LINE_TOL = 2.5  # pt: words whose tops differ less than this are on one line
MARGIN = 0.12   # fraction of page height treated as header/footer zone


def _find_gutter(words: List[dict], width: float, height: float) -> Optional[float]:
    """x position of a two-column gutter, or None for single-column pages.

    Builds a coverage histogram of word extents; a gutter is a band in the
    middle 30-70 % of the page that body words almost never cross.
    """
    body = [w for w in words if height * MARGIN < w["top"] < height * (1 - MARGIN)]
    if len(body) < 40:
        return None
    bins = [0] * (int(width) + 2)
    for w in body:
        for x in range(max(0, int(w["x0"])), min(len(bins), int(w["x1"]) + 1)):
            bins[x] += 1
    lo, hi = int(width * 0.3), int(width * 0.7)
    inner = sorted(bins[int(width * 0.1): int(width * 0.9)])
    typical = inner[len(inner) // 2] or 1
    best, run_start = None, None
    for x in range(lo, hi + 1):
        if bins[x] <= 0.2 * typical:
            run_start = x if run_start is None else run_start
            if best is None or x - run_start > best[1] - best[0]:
                best = (run_start, x)
        else:
            run_start = None
    if best is None or best[1] - best[0] < 4:
        return None
    gutter = (best[0] + best[1]) / 2
    left = sum(1 for w in body if w["x1"] <= gutter)
    right = sum(1 for w in body if w["x0"] >= gutter)
    if left < 0.2 * len(body) or right < 0.2 * len(body):
        return None
    return gutter


def _lines_from_words(words: List[dict], gutter: Optional[float], width: float) -> List[dict]:
    words = sorted(words, key=lambda w: (round(w["top"]), w["x0"]))
    lines: List[List[dict]] = []
    for w in words:
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= LINE_TOL:
            lines[-1].append(w)
        else:
            lines.append([w])
    frags = []
    for ln in lines:
        ln.sort(key=lambda w: w["x0"])
        split_at = None
        if gutter is not None and not any(w["x0"] < gutter < w["x1"] for w in ln):
            split_at = gutter
        elif gutter is None and len(ln) > 1:
            # no page-level gutter (e.g. full-width abstract above two columns):
            # split a line at a wide gap near the middle of the page
            size = median(w.get("size", 10) for w in ln)
            for a, b in zip(ln, ln[1:]):
                mid = (a["x1"] + b["x0"]) / 2
                if b["x0"] - a["x1"] > max(size, 8) and 0.35 * width < mid < 0.65 * width:
                    split_at = mid
                    break
        if split_at is not None:
            left = [w for w in ln if w["x1"] <= split_at]
            right = [w for w in ln if w["x0"] >= split_at]
            frags += [(f, c) for f, c in ((left, 1), (right, 2)) if f]
        else:
            frags.append((ln, 0))
    out = []
    for f, col in frags:
        sizes = [w.get("size", 10) for w in f]
        # words split by a font/size change with no real gap (small caps "R EFERENCES") are rejoined
        text = f[0]["text"]
        for a, b in zip(f, f[1:]):
            split_by_font = a.get("size") != b.get("size") or a.get("fontname") != b.get("fontname")
            text += ("" if split_by_font and b["x0"] - a["x1"] < 1.0 else " ") + b["text"]
        out.append({
            "text": text,
            "x0": min(w["x0"] for w in f), "x1": max(w["x1"] for w in f),
            "top": min(w["top"] for w in f), "bottom": max(w["bottom"] for w in f),
            "size": round(median(sizes), 1), "col": col,
            "bold": sum("bold" in (w.get("fontname") or "").lower() for w in f) > len(f) / 2,
        })
    return out


def _reading_order(frags: List[dict]) -> List[dict]:
    """Column-aware reading order: full-width lines flush the columns above them."""
    frags = sorted(frags, key=lambda f: (f["top"], f["x0"]))
    out, lbuf, rbuf = [], [], []
    for f in frags:
        if f["col"] == 1:
            lbuf.append(f)
        elif f["col"] == 2:
            rbuf.append(f)
        else:
            out += lbuf + rbuf + [f]
            lbuf, rbuf = [], []
    return out + lbuf + rbuf


def _norm_repeat(text: str) -> str:
    return re.sub(r"\d+", "#", text.strip().lower())


def _join_lines(lines: List[str]) -> str:
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not out:
            out = ln
        elif out.endswith("-") and ln[:1].islower() and len(out) > 1 and out[-2].isalpha():
            out = out[:-1] + ln  # de-hyphenate "transla-\ntion"
        else:
            out += " " + ln
    return out


def _ocr_page(pdf_path: str, page_no: int, lang: str) -> str:
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        raise RuntimeError("OCR needs `pdftoppm` (poppler-utils) and `tesseract` on PATH")
    with tempfile.TemporaryDirectory() as d:
        base = os.path.join(d, "p")
        subprocess.run(["pdftoppm", "-r", "300", "-f", str(page_no + 1), "-l", str(page_no + 1),
                        "-png", pdf_path, base], check=True, capture_output=True)
        img = next(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".png"))
        res = subprocess.run(["tesseract", img, "-", "-l", lang, "--psm", "3"],
                             check=True, capture_output=True, text=True)
        return res.stdout


def extract(path: str, builder: SegmentBuilder, *, ocr: bool = False, ocr_lang: str = "eng") -> Dict:
    import pdfplumber

    info: Dict = {"pages": 0, "scanned_pages": [], "ocr_pages": [], "two_column_pages": 0,
                  "figure_labels_skipped": 0}
    pages: List[dict] = []
    with pdfplumber.open(path) as pdf:
        info["pages"] = len(pdf.pages)
        for pno, page in enumerate(pdf.pages):
            words = page.extract_words(extra_attrs=["size", "fontname"], keep_blank_chars=False)
            if len("".join(w["text"] for w in words)) < 20:
                pages.append({"no": pno, "frags": [], "scanned": True, "height": page.height})
                continue
            gutter = _find_gutter(words, page.width, page.height)
            if gutter is not None:
                info["two_column_pages"] += 1
            ordered = _reading_order(_lines_from_words(words, gutter, page.width))
            pages.append({"no": pno, "frags": ordered, "scanned": False, "height": page.height})

    # running headers/footers: short lines (digits ignored) that recur on many pages
    counts = collections.Counter()
    text_pages = [p for p in pages if not p["scanned"]]
    for p in text_pages:
        counts.update({_norm_repeat(f["text"]) for f in p["frags"] if len(f["text"]) < 120 and (
            f["top"] < p["height"] * MARGIN or f["bottom"] > p["height"] * (1 - MARGIN))})
    min_repeat = max(3, (len(text_pages) + 1) // 2)
    repeated = {k for k, c in counts.items() if c >= min_repeat}

    all_sizes = [f["size"] for p in text_pages for f in p["frags"] for _ in f["text"]]
    body = collections.Counter(all_sizes).most_common(1)[0][0] if all_sizes else 10
    heading_sizes = sorted({f["size"] for p in text_pages for f in p["frags"]
                            if f["size"] >= body * 1.2 and len(f["text"]) < 200}, reverse=True)

    def heading_level(size: float) -> int:
        return min(heading_sizes.index(size) + 1, 3) if size in heading_sizes else 3

    for p in pages:
        if p["scanned"]:
            info["scanned_pages"].append(p["no"] + 1)
            if ocr:
                text = _ocr_page(path, p["no"], ocr_lang)
                info["ocr_pages"].append(p["no"] + 1)
                for para in re.split(r"\n\s*\n", text):
                    para = _join_lines(para.splitlines())
                    if para.strip():
                        t, prot = protect(para, COMMON_PATTERNS)
                        builder.add(t, "paragraph", protected=prot, page=p["no"] + 1, ocr=True)
            continue

        block: List[dict] = []

        def flush():
            if not block:
                return
            text = _join_lines([b["text"] for b in block])
            size = median(b["size"] for b in block)
            one_line = len(block) == 1
            kind, level = "paragraph", None
            if one_line and REF_HEADING_RE.match(text):
                t, prot = protect(text, COMMON_PATTERNS)
                builder.add(t, "heading", level=1, protected=prot, page=p["no"] + 1)
                block.clear()
                return
            if size < body * 0.85 and len(text) < 60 and not text.rstrip().endswith("."):
                info["figure_labels_skipped"] += 1  # chart/diagram labels out of context
                block.clear()
                return
            if size >= body * 1.2 and len(text) < 200:
                kind, level = "heading", heading_level(block[0]["size"])
            elif (one_line and block[0]["bold"] and len(text) < 90 and text.count(",") < 2
                  and not text.endswith((".", ",", ";", ":")) and not text[:1].islower()):
                kind, level = "heading", 3
            elif re.match(r"^\s*([•▪◦●\-–]|\d{1,2}[.)])\s+", text):
                kind = "list_item"
            if p["no"] == 0 and not builder.segments and kind == "heading":
                kind, level = "title", None
            t, prot = protect(text, COMMON_PATTERNS)
            builder.add(t, kind, level=level, protected=prot, page=p["no"] + 1)
            block.clear()

        prev: Optional[dict] = None
        for f in p["frags"]:
            in_margin = f["top"] < p["height"] * MARGIN or f["bottom"] > p["height"] * (1 - MARGIN)
            if in_margin and (_norm_repeat(f["text"]) in repeated or re.fullmatch(r"[\divxlc\s\-–|/]+", f["text"].lower())):
                continue
            if prev is not None:
                gap = f["top"] - prev["bottom"]
                new_block = (
                    f.get("col") != prev.get("col")
                    or abs(f["size"] - prev["size"]) > 0.6
                    or gap > 0.9 * max(f["size"], prev["size"])
                    or gap < -2  # jumped back up (new column)
                    or (f["bold"] != prev["bold"] and (f["bold"] and len(f["text"]) < 90))
                    or re.match(r"^\s*([•▪◦●]|\d{1,2}[.)])\s+", f["text"]) is not None
                    or REF_HEADING_RE.match(f["text"]) is not None
                    or REF_HEADING_RE.match(prev["text"]) is not None
                )
                if new_block:
                    flush()
            block.append(f)
            prev = f
        flush()

    return info
