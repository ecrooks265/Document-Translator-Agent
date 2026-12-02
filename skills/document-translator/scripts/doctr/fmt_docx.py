"""DOCX: translate in place, keeping styles, run formatting, tables, headers/footers and footnotes."""
from __future__ import annotations

import copy
import re
from typing import Dict, Iterator, List, Optional, Tuple

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.text.run import Run
from lxml import etree

from .langs import is_cjk, is_rtl
from .ooxml import apply_pieces, group_runs, insert_in_order
from .tokens import COMMON_PATTERNS, Protector, join_groups, restore, split_pieces
from .workfile import SegmentBuilder

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W, "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006"}

RUN_XPATH = ("./w:r | ./w:hyperlink/w:r | ./w:ins/w:r | ./w:smartTag/w:r | ./w:fldSimple/w:r"
             " | ./w:sdt/w:sdtContent/w:r | ./w:customXml/w:r | ./w:hyperlink/w:ins/w:r")
IGNORABLE = {"proofErr", "bookmarkStart", "bookmarkEnd", "commentRangeStart",
             "commentRangeEnd", "permStart", "permEnd", "rPr"}
DROP_RPR_CHILDREN = {"lang", "noProof", "rtl", "cs"}
# Children of w:rPr that must come after w:lang (schema order)
RPR_AFTER_LANG = {"eastAsianLayout", "specVanish", "oMath"}
# Children of w:pPr that must come after w:bidi
PPR_AFTER_BIDI = {"adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing",
                  "mirrorIndents", "suppressOverlap", "jc", "textDirection", "textAlignment",
                  "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange"}
NOTE_PARTS = ("/word/footnotes.xml", "/word/endnotes.xml")


def _xpath(el, expr):
    return etree._Element.xpath(el, expr, namespaces=NS)


def _run_text(r) -> str:
    return Run(r, None).text


def _paragraph_groups(p) -> List[List]:
    runs = _xpath(p, RUN_XPATH)
    return group_runs(runs, _run_text, lambda r: r.find(qn("w:rPr")), IGNORABLE,
                      drop_children=DROP_RPR_CHILDREN)


def _iter_parts(doc) -> Iterator[Tuple[str, object, Optional[object]]]:
    """Yield (key, root_element, note_part_or_None) for every text-bearing part."""
    yield "body", doc.element.body, None
    seen = set()
    for si, section in enumerate(doc.sections):
        for attr in ("header", "first_page_header", "even_page_header",
                     "footer", "first_page_footer", "even_page_footer"):
            hf = getattr(section, attr)
            if not getattr(hf, "_has_definition", False):
                continue
            part = hf.part
            if part.partname in seen:
                continue
            seen.add(part.partname)
            yield f"{attr}:{si}", part.element, None
    for part in doc.part.package.iter_parts():
        if str(part.partname) in NOTE_PARTS:
            root = getattr(part, "_element", None)
            if root is None:
                root = parse_xml(part.blob)
            yield str(part.partname), root, part


def _paragraphs(root) -> List:
    return _xpath(root, ".//w:p[not(ancestor::mc:Fallback)]")


def _kind(p, part_key: str) -> Tuple[str, Optional[int]]:
    if part_key.startswith("/word/"):
        return "note", None
    if not part_key == "body":
        return "header_footer", None
    style = _xpath(p, "string(./w:pPr/w:pStyle/@w:val)") or ""
    s = style.lower()
    if s in ("title",):
        return "title", None
    if s == "subtitle":
        return "heading", 2
    m = re.match(r"heading\s*([1-9])", s)
    if m:
        return "heading", int(m.group(1))
    outline = _xpath(p, "string(./w:pPr/w:outlineLvl/@w:val)")
    if outline.isdigit() and int(outline) < 9:
        return "heading", int(outline) + 1
    if s == "caption":
        return "caption", None
    if _xpath(p, "boolean(ancestor::w:tc)"):
        return "table_cell", None
    if _xpath(p, "boolean(./w:pPr/w:numPr)") or s.startswith("list"):
        return "list_item", None
    if "quote" in s:
        return "quote", None
    return "paragraph", None


def extract(path: str, builder: SegmentBuilder) -> None:
    doc = Document(path)
    for key, root, _ in _iter_parts(doc):
        for pi, p in enumerate(_paragraphs(root)):
            groups = _paragraph_groups(p)
            if not groups:
                continue
            texts = ["".join(_run_text(r) for r in g) for g in groups]
            if not "".join(texts).strip():
                continue
            prot = Protector()
            texts = [prot.protect(t, COMMON_PATTERNS) for t in texts]
            kind, level = _kind(p, key)
            builder.add(join_groups(texts), kind, level=level, protected=prot.mapping,
                        loc={"part": key, "p": pi}, groups=len(groups))


def _set_lang(r, code: str) -> None:
    rpr = r.get_or_add_rPr()
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = parse_xml(f'<w:lang xmlns:w="{W}"/>')
        insert_in_order(rpr, lang, RPR_AFTER_LANG)
    attr = "w:bidi" if is_rtl(code) else ("w:eastAsia" if is_cjk(code) else "w:val")
    lang.set(qn(attr), code)
    if is_rtl(code):
        rpr.get_or_add_rtl()


def _set_bidi(p) -> None:
    ppr = p.get_or_add_pPr()
    if ppr.find(qn("w:bidi")) is None:
        insert_in_order(ppr, parse_xml(f'<w:bidi xmlns:w="{W}"/>'), PPR_AFTER_BIDI)


def _apply(p, translation: str, target: Optional[str]) -> List[str]:
    """Write a translation into paragraph ``p``. Returns warnings."""
    warnings: List[str] = []
    groups = _paragraph_groups(p)
    if not groups:
        return ["paragraph has no text runs any more"]
    apply_pieces(groups, split_pieces(translation, len(groups)),
                 lambda r, t: setattr(Run(r, None), "text", t))
    if target:
        for r in _xpath(p, RUN_XPATH):
            if _run_text(r):
                _set_lang(r, target)
    if target and is_rtl(target):
        _set_bidi(p)
    return warnings


def rebuild(work: dict, out_path: str, *, bilingual: bool = False) -> List[str]:
    doc = Document(work["source"]["path"])
    target = work.get("target_lang")
    warnings: List[str] = []
    paras: Dict[str, List] = {}
    note_parts = []
    for key, root, note_part in _iter_parts(doc):
        paras[key] = _paragraphs(root)
        if note_part is not None and getattr(note_part, "_element", None) is None:
            note_parts.append((note_part, root))

    for seg in work["segments"]:
        if not seg.get("translate", True) or not seg.get("translation"):
            continue
        loc = seg["loc"]
        plist = paras.get(loc["part"])
        if plist is None or loc["p"] >= len(plist):
            warnings.append(f"{seg['id']}: location {loc} not found in source; skipped")
            continue
        p = plist[loc["p"]]
        text = restore(seg["translation"], seg.get("protected"))
        if bilingual:
            clone = copy.deepcopy(p)
            p.addnext(clone)
            p = clone
        warnings += [f"{seg['id']}: {w}" for w in _apply(p, text, target)]

    for part, root in note_parts:
        part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    if target:  # document default language, used by spell-check and hyphenation
        for lang in _xpath(doc.styles.element, "./w:docDefaults/w:rPrDefault/w:rPr/w:lang"):
            attr = "w:bidi" if is_rtl(target) else ("w:eastAsia" if is_cjk(target) else "w:val")
            lang.set(qn(attr), target)
    doc.save(out_path)
    return warnings
