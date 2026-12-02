"""Plain-text-like formats: Markdown, TXT, SRT and WebVTT.

These are rebuilt from a *skeleton*: a list whose items are literal strings
(markup, code, timestamps, blank lines) or ``{"seg": id}`` references.
Concatenating the skeleton with every reference replaced by its translation
reproduces the document byte-for-byte except for the translated text.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .tokens import COMMON_PATTERNS, Protector
from .workfile import SegmentBuilder, final_text

# --------------------------------------------------------------------------- io


def read_text(path: str) -> Tuple[str, Dict[str, Any]]:
    raw = open(path, "rb").read()
    info: Dict[str, Any] = {"bom": raw.startswith(b"\xef\xbb\xbf")}
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            info["encoding"] = "utf-8" if enc == "utf-8-sig" else enc
            break
        except UnicodeDecodeError:
            continue
    info["newline"] = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n").replace("\r", "\n"), info


def write_text(path: str, text: str, info: Dict[str, Any]) -> None:
    text = text.replace("\n", info.get("newline", "\n"))
    # Always write UTF-8: the target language may not fit the source code page.
    with open(path, "w", encoding="utf-8-sig" if info.get("bom") else "utf-8", newline="") as f:
        f.write(text)


class Skeleton:
    def __init__(self, builder: SegmentBuilder):
        self.items: List[Any] = []
        self.builder = builder

    def lit(self, s: str) -> None:
        if not s:
            return
        if self.items and isinstance(self.items[-1], str):
            self.items[-1] += s
        else:
            self.items.append(s)

    def seg(self, text: str, kind: str, prot: Protector, level: Optional[int] = None, **meta) -> None:
        if not text.strip():
            self.lit(text)
            return
        # keep surrounding whitespace literal so translators never have to
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        core = text.strip()
        used = {t: v for t, v in prot.mapping.items() if t in core}
        self.lit(lead)
        sid = self.builder.add(core, kind, level=level, protected=used, **meta)
        self.items.append({"seg": sid})
        self.lit(trail)


def render_skeleton(work: Dict[str, Any], bilingual_sep: Optional[str] = None) -> str:
    segs = {s["id"]: s for s in work["segments"]}
    out = []
    for item in work["skeleton"]:
        if isinstance(item, str):
            out.append(item)
            continue
        seg = segs[item["seg"]]
        text = final_text(seg)
        if bilingual_sep is not None and seg.get("translate", True) and seg.get("translation"):
            text = final_text(seg, use_source=True) + bilingual_sep + text
        out.append(text)
    return "".join(out)


# --------------------------------------------------------------------- markdown

FENCE_RE = re.compile(r"^(\s{0,3})(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^(\s{0,3}#{1,6}[ \t]+)(.*?)([ \t]+#+[ \t]*)?$")
HR_RE = re.compile(r"^\s{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
SETEXT_RE = re.compile(r"^\s{0,3}(=+|-+)[ \t]*$")
LIST_RE = re.compile(r"^(\s*(?:[-*+]|\d{1,9}[.)])[ \t]+(?:\[[ xX]\][ \t]+)?)(.*)$")
QUOTE_RE = re.compile(r"^(\s{0,3}(?:>[ \t]?)+)(.*)$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)+\|?\s*$")
LINKDEF_RE = re.compile(r"^\s{0,3}\[[^\]^][^\]]*\]:\s*\S+")
FOOTNOTE_DEF_RE = re.compile(r"^(\s{0,3}\[\^[^\]]+\]:[ \t]*)(.*)$")
HTML_BLOCK_RE = re.compile(
    r"^\s{0,3}<(?:!--|/?(?:address|article|aside|blockquote|br|center|details|dialog|div|dl|"
    r"fieldset|figcaption|figure|footer|form|h[1-6]|header|hr|iframe|img|li|main|nav|ol|p|"
    r"picture|pre|script|section|source|style|summary|table|tbody|td|tfoot|th|thead|tr|ul|video)"
    r"\b)", re.I)

MD_INLINE_PATTERNS = [
    r"(`+)(?:(?!\1)[^\n])+?\1",                         # inline code
    r"\$\$[^$\n]+\$\$",                                  # display math on one line
    r"(?<![\\$\w])\$(?=\S)[^$\n]+?(?<=\S)\$(?![\w$])",   # inline math (not currency)
    r"(?<=\])\((?:[^()\s]|\([^()\s]*\))+(?:\s+\"[^\"]*\")?\)",  # link/image target
    r"(?<=\])\[[^\]\n]*\]",                              # [text][ref]
    r"\[\^[^\]\n]+\]",                                   # footnote reference
    r"<(?:https?|mailto|ftp):[^>\s]+>",                  # autolink
    r"</?[A-Za-z][\w-]*(?:\s[^<>\n]*)?/?>",              # inline HTML tag
    r"<!--.*?-->",
    *COMMON_PATTERNS,
]
HARD_BREAK = "  \n"


def _block_start(line: str) -> bool:
    return bool(HEADING_RE.match(line) or FENCE_RE.match(line) or HR_RE.match(line)
                or LIST_RE.match(line) or QUOTE_RE.match(line) or HTML_BLOCK_RE.match(line)
                or line.strip().startswith("$$") or FOOTNOTE_DEF_RE.match(line))


def _split_row(line: str) -> List[str]:
    """Split a table row into literal/cell pieces, alternating (lit, cell, lit, cell, ..., lit)."""
    pieces, buf, in_code = [], "", False
    for i, ch in enumerate(line):
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code and (i == 0 or line[i - 1] != "\\"):
            pieces.append(buf)
            pieces.append("|")
            buf = ""
        else:
            buf += ch
    pieces.append(buf)
    return pieces


def extract_markdown(path: str, builder: SegmentBuilder) -> Tuple[List[Any], Dict[str, Any]]:
    text, info = read_text(path)
    lines = text.split("\n")
    sk = Skeleton(builder)
    i, n = 0, len(lines)

    def nl(idx: int) -> str:
        return "\n" if idx < n - 1 else ""

    def emit_text(prefix: str, body_lines: List[str], kind: str, level: Optional[int], end: str) -> None:
        """Join a block's lines into one segment; hard line breaks become tokens."""
        prot = Protector()
        first = body_lines[0]
        parts = [first[: len(first) - len(first.lstrip())]]
        for k, ln in enumerate(body_lines):
            is_last = k == len(body_lines) - 1
            s = ln.strip()
            brk = ""
            if not is_last:
                if ln.endswith("\\"):
                    s, brk = s[:-1].rstrip(), prot.token_for("\\\n")
                elif ln.endswith("  "):
                    brk = prot.token_for(HARD_BREAK)
                else:
                    brk = " "
            parts.append(prot.protect(s, MD_INLINE_PATTERNS) + brk)
        sk.lit(prefix)
        sk.seg("".join(parts), kind, prot, level=level)
        sk.lit(end)

    # front matter
    if n and lines[0].strip() == "---":
        for j in range(1, n):
            if lines[j].strip() in ("---", "..."):
                sk.lit("\n".join(lines[: j + 1]) + nl(j))
                i = j + 1
                break

    last_kind = None
    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            sk.lit(line + nl(i))
            i += 1
            continue

        m = FENCE_RE.match(line)
        if m:
            fence = m.group(2)
            j = i + 1
            while j < n and not re.match(r"^\s{0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*$", lines[j]):
                j += 1
            j = min(j, n - 1)
            sk.lit("\n".join(lines[i: j + 1]) + nl(j))
            i, last_kind = j + 1, "code"
            continue

        if stripped.startswith("$$"):
            j = i
            if not (stripped.endswith("$$") and len(stripped) > 2):
                j = i + 1
                while j < n and not lines[j].strip().endswith("$$"):
                    j += 1
                j = min(j, n - 1)
            sk.lit("\n".join(lines[i: j + 1]) + nl(j))
            i, last_kind = j + 1, "math"
            continue

        if (line.startswith("    ") or line.startswith("\t")) and last_kind != "list" \
                and (i == 0 or not lines[i - 1].strip()):
            j = i
            while j + 1 < n and (not lines[j + 1].strip() or lines[j + 1].startswith(("    ", "\t"))):
                j += 1
            while j > i and not lines[j].strip():
                j -= 1
            sk.lit("\n".join(lines[i: j + 1]) + nl(j))
            i, last_kind = j + 1, "code"
            continue

        if HTML_BLOCK_RE.match(line) or LINKDEF_RE.match(line):
            j = i
            if HTML_BLOCK_RE.match(line):
                while j + 1 < n and lines[j + 1].strip():
                    j += 1
            sk.lit("\n".join(lines[i: j + 1]) + nl(j))
            i, last_kind = j + 1, "html"
            continue

        m = HEADING_RE.match(line)
        if m:
            level = m.group(1).count("#")
            prot = Protector()
            sk.lit(m.group(1))
            sk.seg(prot.protect(m.group(2), MD_INLINE_PATTERNS), "heading", prot, level=level)
            sk.lit((m.group(3) or "") + nl(i))
            i, last_kind = i + 1, "heading"
            continue

        if HR_RE.match(line):
            sk.lit(line + nl(i))
            i, last_kind = i + 1, "hr"
            continue

        # tables
        if "|" in line and i + 1 < n and TABLE_SEP_RE.match(lines[i + 1]):
            j = i
            while j < n and lines[j].strip() and "|" in lines[j]:
                row = lines[j]
                if TABLE_SEP_RE.match(row):
                    sk.lit(row)
                else:
                    for k, piece in enumerate(_split_row(row)):
                        if k % 2 == 1:  # the pipe
                            sk.lit(piece)
                        else:
                            prot = Protector()
                            sk.seg(prot.protect(piece, MD_INLINE_PATTERNS), "table_cell", prot)
                sk.lit(nl(j))
                j += 1
            i, last_kind = j, "table"
            continue

        m = FOOTNOTE_DEF_RE.match(line) or QUOTE_RE.match(line) or LIST_RE.match(line)
        if m:
            kind = "note" if line.lstrip().startswith("[^") else (
                "quote" if QUOTE_RE.match(line) else "list_item")
            prefix, body = m.group(1), [m.group(2)]
            j = i + 1
            while j < n and lines[j].strip() and not _block_start(lines[j]) \
                    and not ("|" in lines[j] and j + 1 < n and TABLE_SEP_RE.match(lines[j + 1])):
                if kind == "quote":
                    break
                body.append(lines[j])
                j += 1
            # merge consecutive quote lines that share the same prefix
            if kind == "quote":
                while j < n:
                    mq = QUOTE_RE.match(lines[j])
                    if not mq or mq.group(1) != prefix or not mq.group(2).strip() \
                            or LIST_RE.match(mq.group(2)) or HEADING_RE.match(mq.group(2)):
                        break
                    body.append(mq.group(2))
                    j += 1
            if not body[0].strip() and len(body) == 1:
                sk.lit(line + nl(i))
            else:
                emit_text(prefix, body, kind, None, nl(j - 1))
            i, last_kind = j, ("list" if kind == "list_item" else kind)
            continue

        # paragraph (possibly a setext heading)
        body = [line]
        j = i + 1
        level = None
        while j < n and lines[j].strip():
            if SETEXT_RE.match(lines[j]):
                level = 1 if lines[j].strip().startswith("=") else 2
                break
            if _block_start(lines[j]):
                break
            body.append(lines[j])
            j += 1
        if level:
            emit_text("", body, "heading", level, "\n")
            sk.lit(lines[j] + nl(j))
            i, last_kind = j + 1, "heading"
            continue
        emit_text("", body, "paragraph", None, nl(j - 1))
        i, last_kind = j, "para"

    return sk.items, info


# -------------------------------------------------------------------------- txt


def extract_txt(path: str, builder: SegmentBuilder) -> Tuple[List[Any], Dict[str, Any]]:
    text, info = read_text(path)
    sk = Skeleton(builder)
    for piece in re.split(r"(\n[ \t]*\n+)", text):
        if not piece.strip() or re.fullmatch(r"\n[ \t]*\n+", piece):
            sk.lit(piece)
            continue
        prot = Protector()
        sk.seg(prot.protect(piece, COMMON_PATTERNS), "paragraph", prot)
    return sk.items, info


# -------------------------------------------------------------------- subtitles

SUB_TAG_PATTERNS = [r"</?[a-zA-Z][^>\n]*>", r"\{\\[^}\n]*\}", *COMMON_PATTERNS]
TIMING_RE = re.compile(r"-->")


def extract_subtitles(path: str, builder: SegmentBuilder, vtt: bool) -> Tuple[List[Any], Dict[str, Any]]:
    text, info = read_text(path)
    sk = Skeleton(builder)
    blocks = re.split(r"(\n{2,})", text)
    first = True
    for block in blocks:
        if not block.strip() or re.fullmatch(r"\n{2,}", block):
            sk.lit(block)
            continue
        lines = block.split("\n")
        if vtt and (first and lines[0].startswith("WEBVTT") or lines[0].startswith(("NOTE", "STYLE", "REGION"))):
            sk.lit(block)
            first = False
            continue
        first = False
        t = next((k for k, ln in enumerate(lines) if TIMING_RE.search(ln)), None)
        if t is None:
            sk.lit(block)
            continue
        sk.lit("\n".join(lines[: t + 1]) + "\n")
        body = "\n".join(lines[t + 1:])
        prot = Protector()
        sk.seg(prot.protect(body, SUB_TAG_PATTERNS), "cue", prot, cue=lines[t].strip(),
               lines=len(lines) - t - 1)
    return sk.items, info
