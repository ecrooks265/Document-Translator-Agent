"""Re-typeset a work file as Markdown, HTML, DOCX, PDF or TXT.

Used for PDF sources (which can't be edited in place), for converting to
another format, and for bilingual side-by-side output from any source.
"""
from __future__ import annotations

import glob
import html as htmllib
import os
from typing import List, Optional, Tuple

from .langs import is_cjk, is_rtl
from .tokens import ANY_GROUP_TAG_RE
from .workfile import final_text

COMPLEX_SCRIPTS = {"hi", "bn", "ta", "te", "ml", "kn", "gu", "pa", "mr", "ne", "si", "th",
                   "km", "lo", "my", "or", "as"}


def _blocks(work: dict, bilingual: bool) -> List[Tuple[str, Optional[int], str, Optional[str]]]:
    """(kind, level, translated_text, original_text_or_None) in document order."""
    out = []
    for seg in work["segments"]:
        if seg["kind"] == "attr":
            continue
        trans = ANY_GROUP_TAG_RE.sub("", final_text(seg))
        orig = ANY_GROUP_TAG_RE.sub("", final_text(seg, use_source=True)) if bilingual else None
        out.append((seg["kind"], seg.get("level"), trans, orig))
    return out


# ------------------------------------------------------------------- markdown

def to_markdown(work: dict, out_path: str, bilingual: bool = False) -> List[str]:
    lines = []
    for kind, level, text, orig in _blocks(work, bilingual):
        if kind == "title":
            prefix = "# "
        elif kind == "heading":
            prefix = "#" * min((level or 2) + (1 if level else 0), 6) + " "
        elif kind in ("list_item",):
            prefix = "- "
        elif kind == "quote":
            prefix = "> "
        else:
            prefix = ""
        if orig is not None and orig != text:
            if prefix.startswith("#"):
                lines.append(f"{prefix}{text}\n\n*{orig}*\n")
            else:
                lines.append(f"{prefix}{orig}\n\n> {text}\n")
        else:
            lines.append(f"{prefix}{text}\n")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return []


def to_txt(work: dict, out_path: str, bilingual: bool = False) -> List[str]:
    parts = []
    for _, _, text, orig in _blocks(work, bilingual):
        parts.append(f"{orig}\n{text}" if orig is not None and orig != text else text)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(parts) + "\n")
    return []


# ----------------------------------------------------------------------- html

def to_html(work: dict, out_path: str, bilingual: bool = False) -> List[str]:
    lang = work.get("target_lang") or ""
    d = ' dir="rtl"' if lang and is_rtl(lang) else ""
    title = os.path.splitext(work["source"]["name"])[0]
    body = []
    for kind, level, text, orig in _blocks(work, bilingual):
        tag = {"title": "h1", "heading": f"h{min((level or 1) + 1, 6)}", "list_item": "li",
               "quote": "blockquote", "caption": "figcaption"}.get(kind, "p")
        t = htmllib.escape(text).replace("\n", "<br>")
        if orig is not None:
            o = htmllib.escape(orig).replace("\n", "<br>")
            body.append(f'<div class="row"><{tag} class="src">{o}</{tag}>'
                        f'<{tag} class="tgt" lang="{lang}"{d}>{t}</{tag}></div>')
        else:
            body.append(f"<{tag}>{t}</{tag}>")
    css = """body{font-family:system-ui,-apple-system,'Segoe UI','Noto Sans',sans-serif;max-width:
    %s;margin:2rem auto;padding:0 1rem;line-height:1.55;color:#222}li{display:list-item;margin-left:1.2rem}
    .row{display:grid;grid-template-columns:1fr 1fr;gap:1.5rem;border-bottom:1px solid #eee}
    .src{color:#666}blockquote{border-left:3px solid #ccc;margin-left:0;padding-left:1rem}""" % (
        "72rem" if bilingual else "46rem")
    doc = (f'<!DOCTYPE html>\n<html lang="{lang}"{"" if bilingual else d}>\n<head><meta charset="utf-8">'
           f"<title>{htmllib.escape(title)}</title><style>{css}</style></head>\n<body>\n"
           + "\n".join(body) + "\n</body></html>\n")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return []


# ----------------------------------------------------------------------- docx

def to_docx(work: dict, out_path: str, bilingual: bool = False) -> List[str]:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    lang = work.get("target_lang") or ""
    rtl = bool(lang) and is_rtl(lang)
    doc = Document()
    table = None
    if bilingual:
        table = doc.add_table(rows=0, cols=2)
        table.style = "Table Grid"

    def add(container, kind, level, text, grey=False):
        if kind == "title":
            p = container.add_paragraph(text, style="Title")
        elif kind == "heading":
            p = container.add_paragraph(text, style=f"Heading {min(level or 1, 9)}")
        elif kind == "list_item":
            p = container.add_paragraph(text, style="List Bullet")
        elif kind == "quote":
            p = container.add_paragraph(text, style="Quote")
        else:
            p = container.add_paragraph(text)
        if grey:
            for r in p.runs:
                r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
                r.font.size = Pt(9.5)
        return p

    for kind, level, text, orig in _blocks(work, bilingual):
        if table is not None:
            row = table.add_row().cells
            row[0].paragraphs[0].text = ""
            add(row[0], kind, level, orig or "", grey=True)
            p = add(row[1], kind, level, text)
            for c in row:  # drop the empty first paragraph each new cell starts with
                first = c.paragraphs[0]
                if not first.text and len(c.paragraphs) > 1:
                    first._p.getparent().remove(first._p)
        else:
            p = add(doc, kind, level, text)
        if rtl:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            from .fmt_docx import _set_bidi, _set_lang
            _set_bidi(p._p)
            for r in p.runs:
                _set_lang(r._r, lang)
    doc.save(out_path)
    return []


# ------------------------------------------------------------------------ pdf

FONT_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"), "/Library/Fonts", "/System/Library/Fonts",
    os.path.expanduser("~/Library/Fonts"), r"C:\Windows\Fonts",
]
FONT_CANDIDATES = {
    "default": ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "LiberationSans-Regular.ttf",
                "Arial.ttf", "arial.ttf", "Arial Unicode.ttf"],
    "ar": ["NotoNaskhArabic-Regular.ttf", "NotoSansArabic-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    "fa": ["NotoNaskhArabic-Regular.ttf", "NotoSansArabic-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    "ur": ["NotoNastaliqUrdu-Regular.ttf", "NotoNaskhArabic-Regular.ttf", "DejaVuSans.ttf"],
    "he": ["NotoSansHebrew-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    "el": ["NotoSans-Regular.ttf", "DejaVuSans.ttf"],
    "ru": ["NotoSans-Regular.ttf", "DejaVuSans.ttf"],
}
CJK_CID = {"zh-CN": "STSong-Light", "zh-TW": "MSung-Light", "ja": "HeiseiMin-W3", "ko": "HYSMyeongJo-Medium"}


def _find_font(names: List[str]) -> Optional[str]:
    override = os.getenv("DOCTR_FONT")
    if override and os.path.exists(override):
        return override
    for name in names:
        for d in FONT_DIRS:
            if not os.path.isdir(d):
                continue
            hits = glob.glob(os.path.join(d, "**", name), recursive=True)
            if hits:
                return hits[0]
    return None


def _register_font(lang: str, warnings: List[str]) -> Tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    if lang in CJK_CID or (lang and is_cjk(lang)):
        cid = CJK_CID.get(lang, "STSong-Light")
        pdfmetrics.registerFont(UnicodeCIDFont(cid))
        return cid, cid
    base = lang.split("-")[0] if lang else ""
    path = _find_font(FONT_CANDIDATES.get(base, []) + FONT_CANDIDATES["default"])
    if not path:
        warnings.append("No Unicode TTF font found; non-Latin-1 characters may be missing. "
                        "Set DOCTR_FONT=/path/to/font.ttf")
        return "Helvetica", "Helvetica-Bold"
    pdfmetrics.registerFont(TTFont("DocFont", path))
    bold_path = None
    for cand in (path.replace("-Regular", "-Bold"), path.replace(".ttf", "-Bold.ttf"),
                 path.replace("arial.ttf", "arialbd.ttf")):
        if cand != path and os.path.exists(cand):
            bold_path = cand
            break
    if bold_path:
        pdfmetrics.registerFont(TTFont("DocFont-Bold", bold_path))
        return "DocFont", "DocFont-Bold"
    return "DocFont", "DocFont"


def _shape_rtl(text: str, warnings: List[str]) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except ImportError:
        msg = ("Right-to-left PDF output needs `pip install arabic-reshaper python-bidi`; "
               "prefer .docx or .html output for RTL languages.")
        if msg not in warnings:
            warnings.append(msg)
        return text


def to_pdf(work: dict, out_path: str, bilingual: bool = False) -> List[str]:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

    warnings: List[str] = []
    lang = work.get("target_lang") or ""
    base = lang.split("-")[0] if lang else ""
    if base in COMPLEX_SCRIPTS:
        warnings.append(f"PDF output can't shape {lang} script correctly; use .docx or .html output.")
    regular, bold = _register_font(lang, warnings)
    rtl = bool(lang) and is_rtl(lang)
    align = {"alignment": TA_RIGHT} if rtl else {}
    wrap = {"wordWrap": "CJK"} if lang and is_cjk(lang) else {}
    st = {
        "body": ParagraphStyle("body", fontName=regular, fontSize=10.5, leading=14.5, spaceAfter=6, **align, **wrap),
        "title": ParagraphStyle("title", fontName=bold, fontSize=18, leading=23, spaceAfter=12, **align, **wrap),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=14.5, leading=19, spaceBefore=8, spaceAfter=6, **align, **wrap),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=12.5, leading=16, spaceBefore=6, spaceAfter=4, **align, **wrap),
        "h3": ParagraphStyle("h3", fontName=bold, fontSize=11, leading=14.5, spaceBefore=4, spaceAfter=3, **align, **wrap),
        "src": ParagraphStyle("src", fontName=_register_font("", [])[0], fontSize=9, leading=12,
                              textColor=colors.HexColor("#666666")),
    }

    def para(kind: str, level: Optional[int], text: str, style_override: Optional[str] = None):
        if rtl and style_override is None:
            text = _shape_rtl(text, warnings)
        esc = htmllib.escape(text).replace("\n", "<br/>")
        if style_override:
            return Paragraph(esc, st[style_override])
        if kind == "title":
            return Paragraph(esc, st["title"])
        if kind == "heading":
            return Paragraph(esc, st[f"h{min(level or 1, 3)}"])
        if kind == "list_item":
            return Paragraph(("" if rtl else "• ") + esc + (" •" if rtl else ""), st["body"])
        return Paragraph(esc, st["body"])

    story = []
    if bilingual:
        rows = [[para(k, l, o or "", "src"), para(k, l, t)] for k, l, t, o in _blocks(work, True)]
        tbl = Table(rows, colWidths=[8.4 * cm, 8.4 * cm], repeatRows=0)
        tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd"))]))
        story.append(tbl)
    else:
        for k, l, t, _ in _blocks(work, False):
            story.append(para(k, l, t))
    doc = SimpleDocTemplate(out_path, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm,
                            title=os.path.splitext(work["source"]["name"])[0], lang=lang or None)
    doc.build(story)
    return warnings


RENDERERS = {".md": to_markdown, ".markdown": to_markdown, ".txt": to_txt, ".html": to_html,
             ".htm": to_html, ".docx": to_docx, ".pdf": to_pdf}
