#!/usr/bin/env python3
"""Fill pending segments with a machine-translation engine (optional).

Use this for very large documents or when an approved MT vendor is required.
Claude can translate the segments itself with segtool.py instead.

  python mt.py WORK --engine deepl     # DEEPL_API_KEY
  python mt.py WORK --engine google    # GOOGLE_TRANSLATE_API_KEY (Cloud Translation v2)
  python mt.py WORK --engine libre     # LIBRETRANSLATE_URL [+ LIBRETRANSLATE_API_KEY]
  python mt.py WORK --engine argos     # offline, `pip install argostranslate` (+ language pack)
  python mt.py WORK --engine mcp       # MCP_TRANSLATOR_URL, e.g. this repo's translator service

Segments whose ⟦n⟧ tokens or <gN> tags don't survive are left pending and
listed, so they can be finished by hand (segtool.py next).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doctr import workfile  # noqa: E402
from doctr.glossary import dnt_in  # noqa: E402
from doctr.batching import apply_translations, validate  # noqa: E402
from doctr.tokens import join_groups, split_groups  # noqa: E402

DNT_BASE = 9000  # temporary token numbers for do-not-translate terms


def _post(url: str, body: dict, headers: Optional[dict] = None) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{url}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}")


# ----------------------------------------------------------- markup round-trip

def to_xml(text: str) -> str:
    out, pos = [], 0
    for m in re.finditer(r"⟦\d+⟧|</?g\d+>", text):
        out.append(html.escape(text[pos:m.start()], quote=False))
        tok = m.group(0)
        if tok.startswith("⟦"):
            out.append(f'<x i="{tok[1:-1]}"/>')
        elif tok.startswith("</"):
            out.append("</g>")
        else:
            out.append(f'<g n="{tok[2:-1]}">')
        pos = m.end()
    out.append(html.escape(text[pos:], quote=False))
    return "".join(out)


def from_xml(text: str) -> str:
    text = re.sub(r'<x i="(\d+)"\s*/>', r"⟦\1⟧", text)
    text = re.sub(r'<x i="(\d+)"\s*>\s*</x>', r"⟦\1⟧", text)
    # rebuild <gN>…</gN> from <g n="N">…</g>
    out, stack, pos = [], [], 0
    for m in re.finditer(r'<g n="(\d+)">|</g>', text):
        out.append(text[pos:m.start()])
        if m.group(1) is not None:
            stack.append(m.group(1))
            out.append(f"<g{m.group(1)}>")
        elif stack:
            out.append(f"</g{stack.pop()}>")
        pos = m.end()
    out.append(text[pos:])
    return html.unescape("".join(out))


def to_html(text: str) -> str:
    out, pos = [], 0
    for m in re.finditer(r"⟦\d+⟧|</?g\d+>", text):
        out.append(html.escape(text[pos:m.start()], quote=False))
        tok = m.group(0)
        if tok.startswith("⟦"):
            out.append(f'<span translate="no">{tok}</span>')
        elif tok.startswith("</"):
            out.append("</span>")
        else:
            out.append(f'<span class="g{tok[2:-1]}">')
        pos = m.end()
    out.append(html.escape(text[pos:], quote=False))
    return "".join(out)


def from_html(text: str) -> str:
    text = re.sub(r'<span translate="no">\s*(⟦\d+⟧)\s*</span>', r"\1", text)
    out, stack, pos = [], [], 0
    for m in re.finditer(r'<span class="g(\d+)">|</span>', text):
        out.append(text[pos:m.start()])
        if m.group(1) is not None:
            stack.append(m.group(1))
            out.append(f"<g{m.group(1)}>")
        elif stack:
            out.append(f"</g{stack.pop()}>")
        pos = m.end()
    out.append(text[pos:])
    return html.unescape("".join(out))


# --------------------------------------------------------------------- engines

def deepl_code(code: str) -> str:
    return {"en": "EN-US", "pt": "PT-PT", "pt-BR": "PT-BR", "pt-PT": "PT-PT",
            "zh-CN": "ZH-HANS", "zh-TW": "ZH-HANT", "no": "NB"}.get(code, code.upper())


def engine_deepl(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    key = os.environ.get("DEEPL_API_KEY") or sys.exit("Set DEEPL_API_KEY")
    url = "https://api-free.deepl.com/v2/translate" if key.endswith(":fx") else "https://api.deepl.com/v2/translate"
    out = []
    for i in range(0, len(texts), 50):
        body = {"text": [to_xml(t) for t in texts[i:i + 50]], "target_lang": deepl_code(target),
                "tag_handling": "xml", "ignore_tags": ["x"], "preserve_formatting": True}
        if source:
            body["source_lang"] = source.split("-")[0].upper()
        res = _post(url, body, {"Authorization": f"DeepL-Auth-Key {key}"})
        out += [from_xml(t["text"]) for t in res["translations"]]
    return out


def engine_google(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    key = os.environ.get("GOOGLE_TRANSLATE_API_KEY") or sys.exit("Set GOOGLE_TRANSLATE_API_KEY")
    out = []
    for i in range(0, len(texts), 100):
        body = {"q": [to_html(t) for t in texts[i:i + 100]], "target": target, "format": "html"}
        if source:
            body["source"] = source
        res = _post(f"https://translation.googleapis.com/language/translate/v2?key={key}", body)
        out += [from_html(t["translatedText"]) for t in res["data"]["translations"]]
    return out


def engine_libre(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    url = (os.environ.get("LIBRETRANSLATE_URL") or sys.exit("Set LIBRETRANSLATE_URL")).rstrip("/")
    out = []
    for i in range(0, len(texts), 50):
        body = {"q": [to_html(t) for t in texts[i:i + 50]], "source": (source or "auto").split("-")[0],
                "target": target.split("-")[0].lower() if target not in ("zh-CN", "zh-TW") else "zh",
                "format": "html"}
        if os.environ.get("LIBRETRANSLATE_API_KEY"):
            body["api_key"] = os.environ["LIBRETRANSLATE_API_KEY"]
        res = _post(f"{url}/translate", body)
        tt = res["translatedText"]
        out += [from_html(t) for t in (tt if isinstance(tt, list) else [tt])]
    return out


def engine_argos(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    try:
        import argostranslate.translate as at
    except ImportError:
        sys.exit("pip install argostranslate, then install the language pack (see SKILL.md)")
    if not source:
        sys.exit("argos needs the source language: segtool.py config WORK --source <lang>")
    return [at.translate(t, source.split("-")[0], target.split("-")[0]) if t.strip() else t for t in texts]


def _batch_result(res) -> List[str]:
    """Read a list[str] tool result across MCP SDK versions."""
    if getattr(res, "isError", False) or getattr(res, "is_error", False):
        raise SystemExit(f"translator service error: {res.content[0].text if res.content else res}")
    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    if isinstance(sc, dict) and isinstance(sc.get("result"), list):
        return sc["result"]
    texts = [c.text for c in res.content]
    if len(texts) == 1:
        try:
            val = json.loads(texts[0])
            if isinstance(val, list):
                return val
        except ValueError:
            pass
    return texts


def engine_mcp(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    import asyncio

    url = os.environ.get("MCP_TRANSLATOR_URL") or sys.exit("Set MCP_TRANSLATOR_URL (…/mcp or …/sse)")

    async def run() -> List[str]:
        from mcp import ClientSession
        if url.rstrip("/").endswith("/sse"):
            from mcp.client.sse import sse_client
            transport = sse_client(url)
        else:
            try:  # name changed in mcp 2.x
                from mcp.client.streamable_http import streamable_http_client as http_client
            except ImportError:
                from mcp.client.streamable_http import streamablehttp_client as http_client
            transport = http_client(url)
        async with transport as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                out: List[str] = []
                for i in range(0, len(texts), 50):
                    res = await session.call_tool("translate_batch", arguments={
                        "texts": texts[i:i + 50], "target_language": target,
                        "source_language": source or "auto"})
                    out += _batch_result(res)
                return out

    return asyncio.run(run())


ENGINES = {"deepl": (engine_deepl, True), "google": (engine_google, True), "libre": (engine_libre, True),
           "argos": (engine_argos, False), "mcp": (engine_mcp, False)}


# ------------------------------------------------------------------------ main

def protect_dnt(text: str, terms: List[str]) -> (str, Dict[str, str]):
    mapping = {}
    for k, term in enumerate(sorted(terms, key=len, reverse=True)):
        tok = f"⟦{DNT_BASE + k}⟧"
        new = re.sub(r"(?<!\w)" + re.escape(term) + r"(?!\w)", tok, text)
        if new != text:
            mapping[tok] = term
            text = new
    return text, mapping


def machine_translate(work: dict, engine: str, limit: int = 0,
                      progress: Optional[Callable[[int, int], None]] = None) -> Tuple[int, List[str]]:
    """Translate pending segments with ``engine``; returns (applied, ids_left_pending)."""
    target = work.get("target_lang")
    if not target:
        raise ValueError("Set the target language first")
    pend, seen = [], set()
    for s in workfile.pending(work):
        if s["text"] not in seen:
            seen.add(s["text"])
            pend.append(s)
    if limit:
        pend = pend[:limit]
    if not pend:
        return 0, []

    fn, markup = ENGINES[engine]
    dnt = work.get("do_not_translate") or []
    # Engines without markup support get each <gN> group as a separate string.
    requests, plan = [], []
    for s in pend:
        text, dmap = protect_dnt(s["text"], dnt_in(s["text"], dnt))
        n = s.get("groups", 1)
        if markup or n == 1:
            plan.append((s, dmap, [len(requests)]))
            requests.append(text)
        else:
            parts, _ = split_groups(text, n)
            plan.append((s, dmap, list(range(len(requests), len(requests) + n))))
            requests += parts

    results: List[str] = []
    step = 50
    for i in range(0, len(requests), step):
        results += fn(requests[i:i + step], target, work.get("source_lang"))
        if progress:
            progress(min(i + step, len(requests)), len(requests))

    items, failed = {}, []
    for s, dmap, idxs in plan:
        if markup or len(idxs) == 1:
            tr = results[idxs[0]]
            if not markup and s.get("groups", 1) > 1:
                tr = join_groups([tr])
        else:
            tr = join_groups([results[i] for i in idxs])
        for tok, term in dmap.items():
            tr = tr.replace(tok, term)
        if validate(s, tr):
            failed.append(s["id"])
        else:
            items[s["id"]] = tr
    applied, _, _ = apply_translations(work, items)
    return applied, failed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--engine", required=True, choices=sorted(ENGINES))
    ap.add_argument("--limit", type=int, default=0, help="only translate this many segments")
    ap.add_argument("--dry-run", action="store_true", help="show volume, translate nothing")
    args = ap.parse_args()

    work = workfile.load(args.work)
    if not work.get("target_lang"):
        sys.exit("Set the target first: segtool.py config WORK --target …")
    pend = {s["text"] for s in workfile.pending(work)}
    print(f"{len(pend)} unique pending segments, {sum(map(len, pend))} characters -> "
          f"{work['target_lang']} via {args.engine}")
    if args.dry_run or not pend:
        return
    applied, failed = machine_translate(work, args.engine, args.limit)
    workfile.save(work, args.work)
    print(f"applied {applied} (+ duplicates); {len(failed)} left pending because tokens/tags were "
          f"damaged{': ' + ', '.join(failed[:20]) if failed else ''}")

if __name__ == "__main__":
    main()
