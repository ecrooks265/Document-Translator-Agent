"""Placeholder tokens and run-group tags.

Two kinds of markup appear in segment text handed to a translator:

* ``⟦n⟧`` placeholder tokens stand in for things that must not change:
  inline code, URLs, e-mail addresses, template variables, HTML tags,
  Markdown link targets. They must appear in the translation exactly once
  each; they may move.
* ``<gN>…</gN>`` group tags wrap runs of text that share one formatting
  (e.g. a bold word inside a DOCX paragraph). Every group must appear at
  least once; groups may be reordered, repeated (to wrap a formatted word
  in the middle of a sentence) or left empty.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

TOKEN_RE = re.compile(r"⟦(\d+)⟧")
GROUP_RE = re.compile(r"<g(\d+)>(.*?)</g\1>", re.S)
ANY_GROUP_TAG_RE = re.compile(r"</?g\d+>")
LETTER_RE = re.compile(r"[^\W\d_]", re.U)

# Patterns protected in every format
URL_RE = r"(?:https?|ftp)://[^\s<>\"'⟦⟧]+[^\s<>\"'⟦⟧.,;:!?)\]}]"
EMAIL_RE = r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"
TEMPLATE_RES = [
    r"\{\{[^{}\n]{1,80}\}\}",           # {{ var }}
    r"\$\{[A-Za-z_][\w.]*\}",           # ${var}
    r"\{[A-Za-z_][\w.]*\}",             # {var}
    r"%\([A-Za-z_]\w*\)[sdif]",         # %(name)s
    r"%[sd]",                           # %s %d
]
COMMON_PATTERNS: List[str] = [URL_RE, EMAIL_RE, *TEMPLATE_RES]


class Protector:
    """Replace protected spans with ⟦n⟧ tokens and remember the originals."""

    def __init__(self, start: int = 0):
        self.mapping: Dict[str, str] = {}
        self._next = start

    def token_for(self, original: str) -> str:
        tok = f"⟦{self._next}⟧"
        self._next += 1
        self.mapping[tok] = original
        return tok

    def protect(self, text: str, patterns: Sequence[str]) -> str:
        for pat in patterns:
            text = re.sub(pat, lambda m: self.token_for(m.group(0)), text)
        return text


def protect(text: str, patterns: Sequence[str] = COMMON_PATTERNS) -> Tuple[str, Dict[str, str]]:
    p = Protector()
    out = p.protect(text, patterns)
    return out, p.mapping


def restore(text: str, mapping: Optional[Dict[str, str]]) -> str:
    if not mapping:
        return text
    return TOKEN_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)


def tokens_in(text: str) -> List[str]:
    return [m.group(0) for m in TOKEN_RE.finditer(text or "")]


def strip_markup(text: str) -> str:
    """Text with group tags removed (content kept) and tokens removed."""
    return TOKEN_RE.sub("", ANY_GROUP_TAG_RE.sub("", text or ""))


def needs_translation(text: str) -> bool:
    """True when the text contains at least one letter outside markup."""
    return bool(LETTER_RE.search(strip_markup(text)))


def join_groups(parts: Sequence[str]) -> str:
    """Encode per-group texts; a single group is left untagged."""
    if len(parts) == 1:
        return parts[0]
    return "".join(f"<g{i}>{t}</g{i}>" for i, t in enumerate(parts))


def split_groups(text: str, n: int) -> Tuple[List[str], List[int]]:
    """Decode a translation into ``n`` group texts.

    Returns ``(texts_by_group_id, order_of_group_ids_as_written)``. Text found
    outside any tag is attached to the preceding group (or the first one).
    Missing groups come back as empty strings.
    """
    if n <= 1:
        return [ANY_GROUP_TAG_RE.sub("", text)], [0]
    texts = [""] * n
    order: List[int] = []
    last_gid: Optional[int] = None
    pos = 0
    pending_prefix = ""
    for m in GROUP_RE.finditer(text):
        outside = ANY_GROUP_TAG_RE.sub("", text[pos:m.start()])
        gid = int(m.group(1))
        if gid >= n:
            # unknown group: treat its content as outside text
            outside += m.group(2)
            gid = None  # type: ignore[assignment]
        if outside:
            if last_gid is None:
                pending_prefix += outside
            else:
                texts[last_gid] += outside
        if gid is not None:
            content = ANY_GROUP_TAG_RE.sub("", m.group(2))
            if pending_prefix:
                content, pending_prefix = pending_prefix + content, ""
            texts[gid] += content
            if gid not in order:
                order.append(gid)
            last_gid = gid
        pos = m.end()
    tail = ANY_GROUP_TAG_RE.sub("", text[pos:])
    if tail or pending_prefix:
        target = last_gid if last_gid is not None else 0
        texts[target] += pending_prefix + tail
        if target not in order:
            order.append(target)
    for gid in range(n):
        if gid not in order:
            order.append(gid)
    return texts, order


def split_pieces(text: str, n: int) -> List[Tuple[int, str]]:
    """Decode a translation into ordered ``(group_id, text)`` pieces.

    Unlike :func:`split_groups`, a group may occur several times, so
    ``<g0>Die Latenz hat sich um </g0><g1>35 %</g1><g0> verbessert</g0>``
    keeps "verbessert" in the plain run after the bold one. Text outside
    any tag joins the preceding piece (or the first piece).
    """
    if n <= 1:
        return [(0, ANY_GROUP_TAG_RE.sub("", text))]
    pieces: List[Tuple[int, str]] = []
    pending, pos = "", 0
    for m in GROUP_RE.finditer(text):
        outside = ANY_GROUP_TAG_RE.sub("", text[pos:m.start()])
        gid = int(m.group(1))
        content = ANY_GROUP_TAG_RE.sub("", m.group(2))
        if gid >= n:
            outside, content, gid = outside + content, "", None  # unknown tag: keep its text
        if outside:
            if pieces:
                pieces[-1] = (pieces[-1][0], pieces[-1][1] + outside)
            else:
                pending += outside
        if gid is not None:
            pieces.append((gid, pending + content))
            pending = ""
        pos = m.end()
    tail = pending + ANY_GROUP_TAG_RE.sub("", text[pos:])
    if tail:
        if pieces:
            pieces[-1] = (pieces[-1][0], pieces[-1][1] + tail)
        else:
            pieces.append((0, tail))
    return pieces


def group_tags_in(text: str) -> List[str]:
    return ANY_GROUP_TAG_RE.findall(text or "")
