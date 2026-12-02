"""XLSX: translate text cells and comments; formulas, numbers and sheet names are untouched."""
from __future__ import annotations

from typing import List

from openpyxl import load_workbook
from openpyxl.comments import Comment

from .tokens import COMMON_PATTERNS, protect, restore
from .workfile import SegmentBuilder


def extract(path: str, builder: SegmentBuilder) -> None:
    wb = load_workbook(path)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.strip() and not v.startswith("="):
                    text, prot = protect(v, COMMON_PATTERNS)
                    builder.add(text, "cell", protected=prot,
                                loc={"sheet": ws.title, "cell": cell.coordinate})
                if cell.comment is not None and cell.comment.text.strip():
                    text, prot = protect(cell.comment.text, COMMON_PATTERNS)
                    builder.add(text, "comment", protected=prot,
                                loc={"sheet": ws.title, "cell": cell.coordinate, "comment": True})


def rebuild(work: dict, out_path: str, *, bilingual: bool = False) -> List[str]:
    wb = load_workbook(work["source"]["path"])
    warnings: List[str] = []
    for seg in work["segments"]:
        if not seg.get("translate", True) or not seg.get("translation"):
            continue
        loc = seg["loc"]
        if loc["sheet"] not in wb.sheetnames:
            warnings.append(f"{seg['id']}: sheet {loc['sheet']} missing")
            continue
        cell = wb[loc["sheet"]][loc["cell"]]
        text = restore(seg["translation"], seg.get("protected"))
        if bilingual:
            text = f"{restore(seg['text'], seg.get('protected'))}\n{text}"
        if loc.get("comment"):
            author = cell.comment.author if cell.comment else "translator"
            cell.comment = Comment(text, author)
        else:
            cell.value = text
    wb.save(out_path)
    return warnings
