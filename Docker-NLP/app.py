"""Translator MCP service.

Tools
-----
translate_text   translate one string
translate_batch  translate many strings in one call (much faster for documents)
detect_language  guess the language of a string
list_languages   supported language names and codes

Backends
--------
* Google Cloud Translation API (v2 REST) when GOOGLE_TRANSLATE_API_KEY is set.
  This is the official, supported API and is recommended for anything real.
* Otherwise the unofficial ``googletrans`` client. It needs no key but scrapes
  translate.google.com, so it can be rate-limited or break without notice.

Transport
---------
MCP_TRANSPORT=sse (default, matches the existing LangGraph client at /sse) or
MCP_TRANSPORT=http for streamable HTTP at /mcp (the current MCP standard).
"""
from __future__ import annotations

import html
import os
import re
from typing import List, Optional

import httpx
from fastmcp import FastMCP

from language_mapping import LANGUAGES, googletrans_code, resolve_language

GOOGLE_TRANSLATE_API_KEY = os.getenv("GOOGLE_TRANSLATE_API_KEY", "").strip()
CLOUD_URL = "https://translation.googleapis.com/language/translate/v2"
MAX_BATCH = 128  # Cloud Translation v2 accepts up to 128 segments per request

# Placeholder tokens such as ⟦0⟧ (used by the document-translator skill to
# protect code, URLs and formatting tags) must survive translation untouched.
TOKEN_RE = re.compile(r"⟦\d+⟧")

mcp = FastMCP("TranslatorService")
_googletrans = None


def _protect_html(text: str) -> str:
    out, last = [], 0
    for m in TOKEN_RE.finditer(text):
        out.append(html.escape(text[last:m.start()], quote=False))
        out.append(f'<span translate="no">{m.group(0)}</span>')
        last = m.end()
    out.append(html.escape(text[last:], quote=False))
    return "".join(out)


def _unprotect_html(text: str) -> str:
    text = re.sub(r'<span translate="no">\s*(⟦\d+⟧)\s*</span>', r"\1", text)
    return html.unescape(text)


def _cloud_translate(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    results: List[str] = []
    with httpx.Client(timeout=60) as client:
        for i in range(0, len(texts), MAX_BATCH):
            chunk = texts[i:i + MAX_BATCH]
            body = {"q": [_protect_html(t) for t in chunk], "target": target, "format": "html"}
            if source:
                body["source"] = source
            r = client.post(CLOUD_URL, params={"key": GOOGLE_TRANSLATE_API_KEY}, json=body)
            r.raise_for_status()
            results += [_unprotect_html(t["translatedText"]) for t in r.json()["data"]["translations"]]
    return results


def _googletrans_translate(texts: List[str], target: str, source: Optional[str]) -> List[str]:
    global _googletrans
    if _googletrans is None:
        from googletrans import Translator
        _googletrans = Translator()
    src = googletrans_code(source) if source else "auto"
    out = []
    for t in texts:
        if not t.strip():
            out.append(t)
            continue
        out.append(_googletrans.translate(t, dest=googletrans_code(target), src=src).text)
    return out


def _translate(texts: List[str], target_language: str, source_language: str = "auto") -> List[str]:
    target, _ = resolve_language(target_language)
    source = None
    if source_language and source_language.strip().lower() not in ("auto", ""):
        source, _ = resolve_language(source_language)
    if GOOGLE_TRANSLATE_API_KEY:
        return _cloud_translate(texts, target, source)
    return _googletrans_translate(texts, target, source)


@mcp.tool()
def translate_text(text: str, target_language: str, source_language: str = "auto") -> str:
    """Translate text into a target language.

    Args:
        text: The text to translate. Tokens like ⟦0⟧ are preserved as-is.
        target_language: English name ("French", "Haitian Creole") or code ("fr", "zh-CN").
        source_language: Name or code of the source language, or "auto" to detect.
    """
    try:
        return _translate([text], target_language, source_language)[0]
    except ValueError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Translation failed: {type(e).__name__}: {e}"


@mcp.tool()
def translate_batch(texts: List[str], target_language: str, source_language: str = "auto") -> List[str]:
    """Translate a list of strings in one call; output order matches input order.

    Args:
        texts: Strings to translate (e.g. the paragraphs of a document).
        target_language: English name or code of the target language.
        source_language: Name or code of the source language, or "auto".
    """
    return _translate(texts, target_language, source_language)


@mcp.tool()
def detect_language(text: str) -> dict:
    """Detect the language of a text. Returns {"code": ..., "name": ..., "confidence": ...}."""
    if GOOGLE_TRANSLATE_API_KEY:
        r = httpx.post(f"{CLOUD_URL}/detect", params={"key": GOOGLE_TRANSLATE_API_KEY},
                       json={"q": text[:2000]}, timeout=30)
        r.raise_for_status()
        d = r.json()["data"]["detections"][0][0]
        code, conf = d["language"], d.get("confidence")
    else:
        global _googletrans
        if _googletrans is None:
            from googletrans import Translator
            _googletrans = Translator()
        d = _googletrans.detect(text[:2000])
        code, conf = d.lang, getattr(d, "confidence", None)
    try:
        code, name = resolve_language(code)
    except ValueError:
        name = code
    return {"code": code, "name": name, "confidence": conf}


@mcp.tool()
def list_languages() -> dict:
    """Return the supported languages as {English name: code}."""
    return dict(LANGUAGES)


@mcp.custom_route("/health", methods=["GET"])
async def health(_request):
    from starlette.responses import JSONResponse
    backend = "google-cloud-translation" if GOOGLE_TRANSLATE_API_KEY else "googletrans"
    return JSONResponse({"status": "ok", "backend": backend})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    transport = os.environ.get("MCP_TRANSPORT", "sse").lower()
    if transport in ("http", "streamable-http"):
        mcp.run(transport="http", host="0.0.0.0", port=port)  # served at /mcp
    else:
        mcp.run(transport="sse", host="0.0.0.0", port=port)  # served at /sse
