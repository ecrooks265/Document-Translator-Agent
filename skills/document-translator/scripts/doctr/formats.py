"""Format registry: file extension -> extract / in-place rebuild."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

from . import fmt_docx, fmt_html, fmt_pptx, fmt_text, fmt_xlsx
from .refs import REF_HEADING_RE
from .render import RENDERERS
from .workfile import SegmentBuilder, new_work

FORMATS = {
    ".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".md": "markdown", ".markdown": "markdown",
    ".txt": "txt", ".srt": "srt", ".vtt": "vtt", ".html": "html", ".htm": "html", ".pdf": "pdf",
}
# Old binary Office formats are converted first (LibreOffice) – see SKILL.md
CONVERT_FIRST = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx", ".odt": ".docx",
                 ".odp": ".pptx", ".ods": ".xlsx", ".rtf": ".docx"}


def detect_format(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in CONVERT_FIRST:
        raise SystemExit(
            f"{ext} is not supported directly. Convert it first, e.g.\n"
            f"  soffice --headless --convert-to {CONVERT_FIRST[ext][1:]} \"{path}\"")
    if ext not in FORMATS:
        raise SystemExit(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(FORMATS))}")
    return FORMATS[ext]


# Segments outside the main text flow (extracted after the body) never belong to a reference list
OUT_OF_FLOW = {"header_footer", "note", "notes", "attr", "comment"}


def mark_references(segments: List[Dict[str, Any]]) -> int:
    """Leave bibliography entries untranslated (titles of cited works keep their language)."""
    in_refs, ref_level, n = False, None, 0
    for seg in segments:
        if seg["kind"] in OUT_OF_FLOW:
            continue
        is_heading = seg["kind"] in ("heading", "title")
        # PDFs often set "REFERENCES" at body size, so a bare matching line counts too
        if REF_HEADING_RE.match(seg["text"]) and (is_heading or len(seg["text"]) < 40):
            in_refs, ref_level = True, seg.get("level") or (1 if is_heading else 3)
            continue
        if in_refs and is_heading and (seg.get("level") or 1) <= ref_level:
            in_refs = False
        if in_refs and seg.get("translate", True):
            seg["translate"] = False
            seg["translation"] = seg["text"]
            seg.setdefault("meta", {})["reason"] = "references"
            n += 1
    return n


def extract(path: str, *, ocr: bool = False, ocr_lang: str = "eng",
            translate_references: bool = False) -> Dict[str, Any]:
    fmt = detect_format(path)
    b = SegmentBuilder()
    skeleton: Optional[list] = None
    extra: Dict[str, Any] = {}
    if fmt == "docx":
        fmt_docx.extract(path, b)
    elif fmt == "pptx":
        fmt_pptx.extract(path, b)
    elif fmt == "xlsx":
        fmt_xlsx.extract(path, b)
    elif fmt == "html":
        fmt_html.extract(path, b)
    elif fmt == "markdown":
        skeleton, extra["text_info"] = fmt_text.extract_markdown(path, b)
    elif fmt == "txt":
        skeleton, extra["text_info"] = fmt_text.extract_txt(path, b)
    elif fmt in ("srt", "vtt"):
        skeleton, extra["text_info"] = fmt_text.extract_subtitles(path, b, vtt=(fmt == "vtt"))
    elif fmt == "pdf":
        from . import fmt_pdf
        extra["pdf_info"] = fmt_pdf.extract(path, b, ocr=ocr, ocr_lang=ocr_lang)
    if not translate_references:
        extra["references_skipped"] = mark_references(b.segments)
    return new_work(path, fmt, b.segments, skeleton=skeleton, **extra)


def rebuild(work: Dict[str, Any], out_path: str, *, bilingual: bool = False,
            shrink_on_overflow: bool = True) -> List[str]:
    fmt = work["source"]["format"]
    out_ext = os.path.splitext(out_path)[1].lower()
    same_family = FORMATS.get(out_ext) == fmt

    if same_family and fmt != "pdf":
        if fmt in ("markdown", "txt") and bilingual:
            return RENDERERS[out_ext](work, out_path, bilingual=True)
        if fmt == "docx":
            return fmt_docx.rebuild(work, out_path, bilingual=bilingual)
        if fmt == "pptx":
            return fmt_pptx.rebuild(work, out_path, bilingual=bilingual, shrink_on_overflow=shrink_on_overflow)
        if fmt == "xlsx":
            return fmt_xlsx.rebuild(work, out_path, bilingual=bilingual)
        if fmt == "html":
            return fmt_html.rebuild(work, out_path, bilingual=bilingual)
        sep = "\n" if (bilingual and fmt in ("srt", "vtt")) else None
        text = fmt_text.render_skeleton(work, bilingual_sep=sep)
        fmt_text.write_text(out_path, text, work.get("text_info", {}))
        return []

    if out_ext not in RENDERERS:
        raise SystemExit(f"Can't write {fmt} as '{out_ext}'. Use the same format or one of "
                         f"{', '.join(sorted(RENDERERS))}.")
    notes = []
    if fmt != "pdf":
        notes.append(f"Converted {fmt} -> {out_ext}: text structure kept, original layout/styling not.")
    return notes + RENDERERS[out_ext](work, out_path, bilingual=bilingual)
