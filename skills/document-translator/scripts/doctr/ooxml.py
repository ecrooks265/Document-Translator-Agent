"""Run grouping shared by the DOCX and PPTX handlers."""
from __future__ import annotations

import copy
from typing import Callable, Iterable, List, Optional, Set

from lxml import etree


def localname(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def normalized_rpr(rpr, drop_children: Set[str], drop_attrs: Set[str]) -> bytes:
    """Serialize run properties without attributes that don't affect appearance."""
    if rpr is None:
        return b""
    c = copy.deepcopy(rpr)
    for child in list(c):
        if localname(child) in drop_children:
            c.remove(child)
    for attr in list(c.attrib):
        if etree.QName(attr).localname in drop_attrs:
            del c.attrib[attr]
    return etree.tostring(c, method="c14n")


def group_runs(runs: List, get_text: Callable, get_rpr: Callable,
               ignorable_between: Set[str], drop_children: Set[str] = frozenset(),
               drop_attrs: Set[str] = frozenset()) -> List[List]:
    """Group consecutive sibling runs that share formatting.

    A run with no text (e.g. a picture) ends the current group, and so does
    any sibling element between two runs that is not in ``ignorable_between``
    (a line break, a field, a footnote reference…).
    """
    groups: List[List] = []
    cur: List = []
    cur_key: Optional[tuple] = None
    for r in runs:
        text = get_text(r)
        if not text:
            cur, cur_key = [], None
            continue
        key = (id(r.getparent()), normalized_rpr(get_rpr(r), drop_children, drop_attrs))
        adjacent = False
        if cur and key == cur_key:
            prev = cur[-1]
            sib = prev.getnext()
            while sib is not None and sib is not r and localname(sib) in ignorable_between:
                sib = sib.getnext()
            adjacent = sib is r
        if adjacent:
            cur.append(r)
        else:
            cur = [r]
            groups.append(cur)
            cur_key = key
    return groups


def reorder_groups(groups: List[List], order: List[int]) -> None:
    """Physically reorder run groups to follow ``order`` when they share a parent."""
    if order == sorted(order) or len(groups) < 2:
        return
    parents = {id(r.getparent()) for g in groups for r in g}
    if len(parents) != 1:
        return  # spans hyperlinks etc.; leave runs in place
    parent = groups[0][0].getparent()
    all_runs = [r for g in groups for r in g]
    anchor = all_runs[0].getprevious()
    first_index = parent.index(all_runs[0])
    for r in all_runs:
        parent.remove(r)
    seq = [r for gid in order for r in groups[gid]]
    if anchor is None:
        for i, r in enumerate(seq):
            parent.insert(first_index + i, r)
    else:
        for r in seq:
            anchor.addnext(r)
            anchor = r


def insert_in_order(parent, child, successors: Iterable[str]) -> None:
    """Insert ``child`` before the first existing child whose localname is in ``successors``."""
    succ = set(successors)
    for i, existing in enumerate(parent):
        if localname(existing) in succ:
            parent.insert(i, child)
            return
    parent.append(child)


def apply_pieces(groups: List[List], pieces: List[tuple], set_text: Callable) -> None:
    """Write translated ``(group_id, text)`` pieces into run groups.

    The first run of each group carries its text; extra runs of the group
    are removed. When the pieces change the order of groups or reuse a
    group, runs are cloned/reordered (only possible when all runs share
    one parent; otherwise each group gets its pieces concatenated in place).
    """
    by_gid: dict = {}
    for gid, text in pieces:
        by_gid.setdefault(gid, []).append(text)
    natural = [gid for gid, _ in pieces] == sorted(set(gid for gid, _ in pieces)) and \
        all(len(v) == 1 for v in by_gid.values())
    same_parent = len({id(r.getparent()) for g in groups for r in g}) == 1

    if natural or not same_parent:
        for gid, g in enumerate(groups):
            set_text(g[0], "".join(by_gid.get(gid, [])))
            for r in g[1:]:
                r.getparent().remove(r)
        return

    parent = groups[0][0].getparent()
    all_runs = [r for g in groups for r in g]
    anchor = all_runs[0].getprevious()
    index = parent.index(all_runs[0])
    used = set()
    seq = []
    for gid, text in pieces:
        src = groups[gid][0]
        run = src if gid not in used else copy.deepcopy(src)
        used.add(gid)
        set_text(run, text)
        seq.append(run)
    for r in all_runs:
        if r.getparent() is parent:
            parent.remove(r)
    for i, r in enumerate(seq):
        if anchor is None:
            parent.insert(index + i, r)
        else:
            anchor.addnext(r)
            anchor = r
