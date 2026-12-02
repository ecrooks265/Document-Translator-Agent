"""HTML: translate text and user-visible attributes in place; markup is preserved.

Each translatable *unit* is either a leaf block element (``<p>``, ``<li>``,
``<h2>``…) or a run of inline content sitting directly inside a container
that also holds blocks. Inline tags inside a unit become ⟦n⟧ tokens, so the
translator can move them (``<b>red</b> car`` → ``voiture <b>rouge</b>``).
"""
from __future__ import annotations

import html as htmllib
from typing import Dict, List, Optional, Tuple

from bs4 import BeautifulSoup, Comment, Doctype, NavigableString, Tag

from .langs import is_rtl
from .tokens import COMMON_PATTERNS, TOKEN_RE, Protector
from .workfile import SegmentBuilder

BLOCK = {
    "address", "article", "aside", "blockquote", "body", "caption", "dd", "details", "dialog",
    "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hgroup", "html", "legend", "li", "main", "nav", "ol", "option",
    "p", "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead", "title", "tr",
    "ul", "head", "button", "label", "center", "menu",
}
SKIP = {"script", "style", "code", "pre", "noscript", "template", "svg", "math", "kbd",
        "samp", "var", "textarea", "head"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr"}
ATTRS = ("alt", "title", "placeholder", "aria-label", "aria-description")
META_NAMES = {"description", "keywords", "og:title", "og:description", "twitter:title",
              "twitter:description"}


def _no_translate(el: Tag) -> bool:
    return (el.get("translate", "").lower() == "no"
            or "notranslate" in (el.get("class") or []))


def _has_block(el: Tag) -> bool:
    return any(isinstance(d, Tag) and d.name in BLOCK for d in el.descendants)


def _units(soup: BeautifulSoup) -> List[List]:
    """Translatable units in document order; each is a list of sibling nodes."""
    units: List[List] = []

    def visit(container: Tag) -> None:
        run: List = []

        def flush():
            if run:
                units.append(list(run))
                run.clear()

        for child in list(container.children):
            if isinstance(child, (Comment, Doctype)):
                run.append(child) if run else None
                continue
            if isinstance(child, Tag):
                if child.name in SKIP or _no_translate(child):
                    if child.name in SKIP and child.name not in ("head",):
                        run.append(child)  # e.g. inline <code> within text stays in the run
                    elif child.name == "head":
                        flush()
                        title = child.find("title")
                        if title is not None and not _no_translate(title):
                            units.append(list(title.children))
                    else:
                        run.append(child)
                    continue
                if child.name in BLOCK or _has_block(child):
                    flush()
                    if _has_block(child):
                        visit(child)
                    else:
                        units.append(list(child.children))
                    continue
            run.append(child)
        flush()

    root = soup.body or soup
    if soup.head is not None:
        title = soup.head.find("title")
        if title is not None and not _no_translate(title):
            units.append(list(title.children))
    visit(root)
    return [u for u in units if u]


def _elements(soup: BeautifulSoup) -> List[Tag]:
    return soup.find_all(True)


def _open_tag(el: Tag) -> str:
    parts = [el.name]
    for k, v in el.attrs.items():
        if isinstance(v, list):
            v = " ".join(v)
        parts.append(f'{k}="{htmllib.escape(str(v), quote=True)}"')
    return "<" + " ".join(parts) + ">"


def _serialize(nodes: List, prot: Protector, elem_index: Dict[int, int], tagrefs: Dict[str, int]) -> str:
    out = []
    for node in nodes:
        if isinstance(node, Comment):
            out.append(prot.token_for(f"<!--{node}-->"))
        elif isinstance(node, NavigableString):
            out.append(str(node))
        elif isinstance(node, Tag):
            if node.name in SKIP or _no_translate(node) or node.name in VOID:
                tok = prot.token_for(str(node))
                if node.name in VOID:
                    tagrefs[tok] = elem_index[id(node)]
                out.append(tok)
            else:
                tok = prot.token_for(_open_tag(node))
                tagrefs[tok] = elem_index[id(node)]
                out.append(tok)
                out.append(_serialize(list(node.children), prot, elem_index, tagrefs))
                out.append(prot.token_for(f"</{node.name}>"))
    return "".join(out)


def _kind(nodes: List) -> Tuple[str, Optional[int]]:
    parent = nodes[0].parent
    name = parent.name if parent is not None else ""
    if name and len(name) == 2 and name[0] == "h" and name[1].isdigit():
        return "heading", int(name[1])
    return {"title": ("title", None), "li": ("list_item", None), "td": ("table_cell", None),
            "th": ("table_cell", None), "caption": ("caption", None),
            "figcaption": ("caption", None), "blockquote": ("quote", None),
            "dt": ("heading", 4)}.get(name, ("paragraph", None))


def _parse(path: str) -> BeautifulSoup:
    with open(path, "rb") as f:
        return BeautifulSoup(f.read(), "html.parser")


def extract(path: str, builder: SegmentBuilder) -> None:
    soup = _parse(path)
    elements = _elements(soup)
    elem_index = {id(e): i for i, e in enumerate(elements)}

    for ui, unit in enumerate(_units(soup)):
        prot = Protector()
        tagrefs: Dict[str, int] = {}
        raw = _serialize(unit, prot, elem_index, tagrefs)
        core = raw.strip()
        if not core:
            continue
        text = prot.protect(core, COMMON_PATTERNS)
        kind, level = _kind(unit)
        builder.add(text, kind, level=level, protected=prot.mapping,
                    loc={"unit": ui, "lead": raw[: len(raw) - len(raw.lstrip())],
                         "trail": raw[len(raw.rstrip()):]},
                    tagrefs=tagrefs)

    for ei, el in enumerate(elements):
        if _no_translate(el) or any(isinstance(p, Tag) and _no_translate(p) for p in el.parents):
            continue
        if el.name == "meta":
            key = (el.get("name") or el.get("property") or "").lower()
            if key in META_NAMES and el.get("content", "").strip():
                builder.add(el["content"], "attr", loc={"element": ei, "attr": "content"})
            continue
        for attr in ATTRS:
            val = el.get(attr)
            if isinstance(val, str) and val.strip():
                builder.add(val, "attr", loc={"element": ei, "attr": attr})


def _fragment(text: str, mapping: Dict[str, str], tagrefs: Dict[str, int], elements: List[Tag]) -> str:
    out, pos = [], 0
    for m in TOKEN_RE.finditer(text):
        out.append(htmllib.escape(text[pos:m.start()], quote=False))
        tok = m.group(0)
        if tok in tagrefs:
            el = elements[tagrefs[tok]]
            out.append(str(el) if el.name in VOID else _open_tag(el))
        else:
            out.append(mapping.get(tok, ""))
        pos = m.end()
    out.append(htmllib.escape(text[pos:], quote=False))
    return "".join(out)


def rebuild(work: dict, out_path: str, *, bilingual: bool = False) -> List[str]:
    soup = _parse(work["source"]["path"])
    elements = _elements(soup)
    units = _units(soup)
    target = work.get("target_lang")
    warnings: List[str] = []
    todo = [s for s in work["segments"] if s.get("translate", True) and s.get("translation")]

    # 1) attributes first, so inline tags rebuilt below carry translated attributes
    for seg in todo:
        loc = seg["loc"]
        if "element" in loc:
            el = elements[loc["element"]]
            el[loc["attr"]] = seg["translation"] if not bilingual else f"{seg['text']} / {seg['translation']}"

    # 2) text units: build every fragment before touching the tree
    replacements = []
    for seg in todo:
        loc = seg["loc"]
        if "unit" not in loc:
            continue
        if loc["unit"] >= len(units):
            warnings.append(f"{seg['id']}: unit {loc['unit']} not found; skipped")
            continue
        tagrefs = (seg.get("meta") or {}).get("tagrefs", {})
        frag = _fragment(seg["translation"], seg.get("protected") or {}, tagrefs, elements)
        html_text = loc.get("lead", "") + frag + loc.get("trail", "")
        replacements.append((units[loc["unit"]], html_text))

    for nodes, html_text in replacements:
        new_nodes = list(BeautifulSoup(html_text, "html.parser").contents)
        anchor = nodes[-1]
        if bilingual:
            parent = anchor.parent
            if parent is not None and parent.name in BLOCK and parent.name not in ("body", "html", "div"):
                clone = soup.new_tag(parent.name, attrs={"class": "translation", "lang": target or ""})
                parent.insert_after(clone)
                for nn in new_nodes:
                    clone.append(nn)
                continue
            br = soup.new_tag("br")
            anchor.insert_after(br)
            anchor = br
            for nn in new_nodes:
                anchor.insert_after(nn)
                anchor = nn
            continue
        for nn in new_nodes:
            anchor.insert_after(nn)
            anchor = nn
        for old in nodes:
            old.extract()

    if target:
        root = soup.find("html")
        if root is not None:
            root["lang"] = target
            if is_rtl(target):
                root["dir"] = "rtl"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(str(soup))
    return warnings
