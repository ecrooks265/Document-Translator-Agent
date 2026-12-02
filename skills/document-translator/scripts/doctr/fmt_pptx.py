"""PPTX: translate slides and speaker notes in place, keeping layout and run formatting."""
from __future__ import annotations

import copy
from typing import Dict, List, Optional, Tuple

from lxml import etree
from pptx import Presentation

from .langs import is_rtl
from .ooxml import apply_pieces, group_runs, localname
from .tokens import COMMON_PATTERNS, Protector, join_groups, restore, split_pieces
from .workfile import SegmentBuilder

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS = {"a": A, "p": P}
DROP_ATTRS = {"lang", "altLang", "dirty", "err", "smtClean", "noProof"}


def _xpath(el, expr):
    return etree._Element.xpath(el, expr, namespaces=NS)


def _run_text(r) -> str:
    t = r.find(f"{{{A}}}t")
    return (t.text or "") if t is not None else ""


def _groups(p) -> List[List]:
    runs = _xpath(p, "./a:r")
    return group_runs(runs, _run_text, lambda r: r.find(f"{{{A}}}rPr"), set(),
                      drop_attrs=DROP_ATTRS)


def _containers(prs) -> List[Tuple[str, object]]:
    out = []
    for si, slide in enumerate(prs.slides):
        out.append((f"slide:{si}", slide._element))
        if slide.has_notes_slide:
            out.append((f"notes:{si}", slide.notes_slide._element))
    return out


def _kind(p, key: str) -> Tuple[str, Optional[int]]:
    if key.startswith("notes:"):
        return "notes", None
    if _xpath(p, "boolean(ancestor::a:tc)"):
        return "table_cell", None
    ph = _xpath(p, "string(ancestor::p:sp/p:nvSpPr/p:nvPr/p:ph/@type)")
    if ph in ("title", "ctrTitle"):
        return "title", None
    if ph == "subTitle":
        return "heading", 2
    return "list_item" if _xpath(p, "boolean(./a:pPr[@lvl])") else "paragraph", None


def extract(path: str, builder: SegmentBuilder) -> None:
    prs = Presentation(path)
    for key, root in _containers(prs):
        for pi, p in enumerate(_xpath(root, ".//a:p")):
            groups = _groups(p)
            texts = ["".join(_run_text(r) for r in g) for g in groups]
            if not "".join(texts).strip():
                continue
            prot = Protector()
            texts = [prot.protect(t, COMMON_PATTERNS) for t in texts]
            kind, level = _kind(p, key)
            builder.add(join_groups(texts), kind, level=level, protected=prot.mapping,
                        loc={"part": key, "p": pi}, groups=len(groups),
                        slide=int(key.split(":")[1]) + 1)


def _set_text(r, text: str) -> None:
    t = r.find(f"{{{A}}}t")
    t.text = text.replace("\n", " ")


def rebuild(work: dict, out_path: str, *, bilingual: bool = False,
            shrink_on_overflow: bool = True) -> List[str]:
    prs = Presentation(work["source"]["path"])
    target = work.get("target_lang")
    warnings: List[str] = []
    paras: Dict[str, List] = {k: _xpath(root, ".//a:p") for k, root in _containers(prs)}
    grown_bodies = set()

    for seg in work["segments"]:
        if not seg.get("translate", True) or not seg.get("translation"):
            continue
        loc = seg["loc"]
        plist = paras.get(loc["part"], [])
        if loc["p"] >= len(plist):
            warnings.append(f"{seg['id']}: location {loc} not found; skipped")
            continue
        p = plist[loc["p"]]
        if bilingual:
            clone = copy.deepcopy(p)
            p.addnext(clone)
            p = clone
        text = restore(seg["translation"], seg.get("protected"))
        groups = _groups(p)
        apply_pieces(groups, split_pieces(text, len(groups)), _set_text)
        if target:
            for r in _xpath(p, "./a:r"):
                rpr = r.find(f"{{{A}}}rPr")
                if rpr is None:
                    rpr = etree.SubElement(r, f"{{{A}}}rPr")
                    r.remove(rpr)
                    r.insert(0, rpr)
                rpr.set("lang", target)
        if target and is_rtl(target):
            ppr = p.find(f"{{{A}}}pPr")
            if ppr is None:
                ppr = etree.Element(f"{{{A}}}pPr")
                p.insert(0, ppr)
            ppr.set("rtl", "1")
            ppr.set("algn", "r")
        src_len = len(seg["text"])
        if bilingual or (src_len > 15 and len(text) > src_len * 1.15):
            body = p.getparent()
            if localname(body) == "txBody":
                grown_bodies.add(body)

    if shrink_on_overflow:
        # Ask PowerPoint/LibreOffice to shrink text that no longer fits.
        for body in grown_bodies:
            bpr = body.find(f"{{{A}}}bodyPr")
            if bpr is None:
                continue
            for child in list(bpr):
                if localname(child) in ("noAutofit", "spAutoFit", "normAutofit"):
                    bpr.remove(child)
            etree.SubElement(bpr, f"{{{A}}}normAutofit")
        if grown_bodies:
            warnings.append(f"{len(grown_bodies)} text box(es) grew noticeably; set to shrink-on-overflow. "
                            "Open the deck and check those slides.")
    prs.save(out_path)
    return warnings
