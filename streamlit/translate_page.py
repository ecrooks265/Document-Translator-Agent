"""'Translate a document' page: whole-file translation using the document-translator skill.

The skill's Python package (skills/document-translator/scripts/doctr) does the
format handling. Translation itself is done by either
  * Gemini (needs GOOGLE_API_KEY), following the skill's translation rules, or
  * the repo's translator MCP service (needs TRANSLATOR_URL).
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import streamlit as st

SKILL_SCRIPTS = Path(os.getenv(
    "DOCTR_SCRIPTS",
    Path(__file__).resolve().parent.parent / "skills" / "document-translator" / "scripts"))
if str(SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS))

from doctr import formats, pipeline  # noqa: E402
from doctr.batching import NAME_BY_CODE  # noqa: E402
from doctr.glossary import load_glossary  # noqa: E402
from doctr.langs import LANGUAGES  # noqa: E402
from doctr.tokens import ANY_GROUP_TAG_RE  # noqa: E402
from doctr.workfile import final_text, pending, translatable  # noqa: E402

# gemini-2.5-* is limited to projects that already used it; new keys need a current model
GEMINI_MODEL = os.getenv("TRANSLATE_MODEL", "gemini-3.8-flash")
MAX_WORDS = int(os.getenv("TRANSLATE_MAX_WORDS", "60000"))
INPUT_TYPES = ["docx", "pptx", "xlsx", "pdf", "md", "txt", "html", "htm", "srt", "vtt"]
MIME = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf", ".html": "text/html", ".htm": "text/html", ".md": "text/markdown",
    ".txt": "text/plain", ".srt": "application/x-subrip", ".vtt": "text/vtt",
}
OUTPUT_LABELS = {"same": "Same format (keeps layout)", ".docx": "Word (.docx)", ".pdf": "PDF (.pdf)",
                 ".html": "Web page (.html)", ".md": "Markdown (.md)", ".txt": "Plain text (.txt)"}


# --------------------------------------------------------------------- engines

def available_engines() -> dict:
    engines = {}
    if os.getenv("GOOGLE_API_KEY"):
        engines["gemini"] = f"Gemini ({GEMINI_MODEL}) – best quality, keeps formatting tags"
    if os.getenv("TRANSLATOR_URL"):
        engines["mcp"] = "Translator service (MCP) – fast machine translation"
    return engines


def call_with_backoff(call, *, attempts: int = 4, sleep=time.sleep):
    """Retry a Gemini call on per-minute rate limits (free tier); fail clearly on daily quota."""
    for attempt in range(attempts):
        try:
            return call()
        except Exception as e:  # google.genai.errors.ClientError carries the HTTP status in str(e)
            msg = str(e)
            if "429" not in msg and "RESOURCE_EXHAUSTED" not in msg:
                raise
            if "PerDay" in msg or "per day" in msg.lower():
                raise RuntimeError(
                    f"The daily quota for {GEMINI_MODEL} is used up (free tier). Set TRANSLATE_MODEL="
                    "gemini-3.5-flash-lite or wait until the quota resets at midnight Pacific.") from e
            if attempt == attempts - 1:
                raise
            m = re.search(r"retry(?:Delay)?[^0-9]{0,20}(\d+(?:\.\d+)?)s", msg, re.I)
            sleep(min(float(m.group(1)) + 1 if m else 20.0 * (attempt + 1), 65.0))


def gemini_complete():
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    config = types.GenerateContentConfig(response_mime_type="application/json")

    def complete(prompt: str) -> str:
        return call_with_backoff(lambda: client.models.generate_content(
            model=GEMINI_MODEL, contents=prompt, config=config).text or "")

    return complete


def run_translation(work: dict, engine: str, progress) -> dict:
    if engine == "gemini":
        return pipeline.translate_work(work, pipeline.llm_translator(gemini_complete()), progress=progress)
    os.environ.setdefault("MCP_TRANSLATOR_URL", os.environ["TRANSLATOR_URL"])
    import mt  # skill script; importable because SKILL_SCRIPTS is on sys.path
    _, failed = mt.machine_translate(work, "mcp", progress=progress)
    return {"failed": failed, "problems": []}


# ------------------------------------------------------------------------- ui

def _plain(text: str) -> str:
    """Hide the <gN> formatting-group markers in the on-screen preview."""
    return ANY_GROUP_TAG_RE.sub("", text)


def _save_upload(upload) -> Path:
    digest = hashlib.sha256(upload.getvalue()).hexdigest()[:16]
    folder = Path(tempfile.gettempdir()) / "doc-translator" / digest
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / upload.name
    if not path.exists():
        path.write_bytes(upload.getvalue())
    return path


@st.cache_data(show_spinner=False, max_entries=8)
def _preview(path: str, mtime: float) -> dict:
    """Cheap first look at a document: size and what will be translated."""
    work = formats.extract(path)
    segs = list(translatable(work))
    return {
        "format": work["source"]["format"],
        "segments": len(segs),
        "words": sum(len(s["text"].split()) for s in segs),
        "references": work.get("references_skipped", 0),
        "pdf": work.get("pdf_info"),
    }


def translate_page() -> None:
    st.title("Translate a document")
    st.caption("Word, PowerPoint, Excel, PDF, Markdown, HTML, text and subtitle files. "
               "Formatting, tables, links and code are kept.")

    engines = available_engines()
    if not engines:
        st.error("No translation engine is configured. Set `GOOGLE_API_KEY` (Gemini) or "
                 "`TRANSLATOR_URL` (translator MCP service) for this app.")
        return

    upload = st.file_uploader("Document", type=INPUT_TYPES, key="tr_upload")
    if upload is None:
        st.session_state.pop("tr_result", None)
        return

    src = _save_upload(upload)
    try:
        info = _preview(str(src), src.stat().st_mtime)
    except SystemExit as e:  # unsupported/unknown format
        st.error(str(e))
        return
    except Exception as e:
        st.error(f"Could not read {upload.name}: {e}")
        return

    is_pdf = info["format"] == "pdf"
    cols = st.columns(3)
    cols[0].metric("Text segments", info["segments"])
    cols[1].metric("Words", f"{info['words']:,}")
    cols[2].metric("Format", info["format"].upper())
    if info["pdf"] and info["pdf"]["scanned_pages"]:
        st.warning(f"Pages {info['pdf']['scanned_pages']} are scanned images. Tick OCR below to include them.")

    names = sorted(LANGUAGES)
    with st.form("tr_options"):
        c1, c2 = st.columns(2)
        target = c1.selectbox("Translate into", names, index=names.index("Spanish"))
        out_choices = ([".docx", ".pdf", ".html", ".md"] if is_pdf
                       else ["same", ".pdf", ".docx", ".html", ".md"])
        out_fmt = c2.selectbox("Output", out_choices, format_func=OUTPUT_LABELS.get,
                               help="PDFs can't be edited in place, so they are re-typeset. "
                                    "Other formats keep their layout when you choose 'Same format'.")
        engine = st.radio("Engine", list(engines), format_func=engines.get, horizontal=True)
        bilingual = st.checkbox("Bilingual (original next to the translation)")
        with st.expander("Terminology and style"):
            notes = st.text_input("Style notes", placeholder="e.g. formal register, audience: clinicians")
            dnt = st.text_input("Keep unchanged (comma-separated)", placeholder="e.g. Acme, Kubernetes")
            glossary_file = st.file_uploader("Glossary (CSV/TSV with source,target columns, or JSON)",
                                             type=["csv", "tsv", "json"], key="tr_glossary")
            translate_refs = st.checkbox(
                f"Also translate reference lists ({info['references']} entries kept as-is by default)",
                disabled=not info["references"])
            ocr = st.checkbox("OCR scanned PDF pages (slower)", disabled=not is_pdf)
        too_big = info["words"] > MAX_WORDS
        confirm = True
        if too_big:
            confirm = st.checkbox(f"This document has {info['words']:,} words (limit {MAX_WORDS:,}). "
                                  "Translate anyway?")
        submitted = st.form_submit_button("Translate", type="primary")

    if submitted and confirm:
        _translate(src, upload.name, target, out_fmt, engine, bilingual, notes, dnt,
                   glossary_file, translate_refs, ocr)

    result = st.session_state.get("tr_result")
    if result and result["source"] == upload.name:
        _show_result(result)


def _translate(src: Path, name: str, target: str, out_fmt: str, engine: str, bilingual: bool,
               notes: str, dnt: str, glossary_file, translate_refs: bool, ocr: bool) -> None:
    from check import check  # skill script

    bar = st.progress(0.0, text="Reading the document…")
    try:
        work = formats.extract(str(src), ocr=ocr, translate_references=translate_refs)
    except Exception as e:
        st.error(f"Could not read the document: {e}")
        return
    work["target_lang"] = LANGUAGES[target]
    work["notes"] = notes.strip()
    work["do_not_translate"] = [t.strip() for t in dnt.split(",") if t.strip()]
    if glossary_file is not None:
        gpath = src.parent / glossary_file.name
        gpath.write_bytes(glossary_file.getvalue())
        try:
            work["glossary"] = load_glossary(str(gpath))
        except Exception as e:
            st.warning(f"Glossary ignored: {e}")

    def progress(done: int, total: int) -> None:
        frac = min(done / max(total, 1), 1.0)
        bar.progress(frac, text=f"Translating into {target}… {frac:.0%}")

    try:
        outcome = run_translation(work, engine, progress)
    except Exception as e:
        bar.empty()
        st.error(f"Translation failed: {type(e).__name__}: {e}")
        return

    bar.progress(1.0, text="Building the translated file…")
    stem, ext = os.path.splitext(name)
    out_ext = ext.lower() if out_fmt == "same" else out_fmt
    out_path = src.parent / f"{stem}.{work['target_lang']}{'.bilingual' if bilingual else ''}{out_ext}"
    try:
        notes_out = formats.rebuild(work, str(out_path), bilingual=bilingual)
    except SystemExit as e:
        st.error(str(e))
        return
    errors, warnings = check(work)
    bar.empty()
    st.session_state["tr_result"] = {
        "source": name,
        "file_name": out_path.name,
        "data": out_path.read_bytes(),
        "mime": MIME.get(out_ext, "application/octet-stream"),
        "target": target,
        "translated": sum(1 for s in translatable(work) if s.get("translation")),
        "total": sum(1 for _ in translatable(work)),
        "failed": outcome["failed"],
        "notes": notes_out,
        "warnings": [w for w in errors if "not translated" not in w] + warnings,
        "preview": [(s["kind"], _plain(final_text(s, use_source=True)), _plain(final_text(s)))
                    for s in translatable(work)][:60],
        "pending": len(pending(work)),
        "target_name": NAME_BY_CODE.get(work["target_lang"], target),
    }


def _show_result(r: dict) -> None:
    st.success(f"Translated {r['translated']} of {r['total']} segments into {r['target']}.")
    st.download_button(f"Download {r['file_name']}", r["data"], file_name=r["file_name"],
                       mime=r["mime"], type="primary")
    if r["failed"]:
        st.warning(f"{len(r['failed'])} segment(s) could not be translated cleanly and were left "
                   "in the original language.")
    for n in r["notes"]:
        st.info(n)
    if r["warnings"]:
        with st.expander(f"Quality check: {len(r['warnings'])} item(s) to review"):
            st.caption("Changed numbers, glossary terms not used, text left identical, unusual lengths. "
                       "Many are harmless (e.g. names); worth a quick look.")
            st.text("\n".join(r["warnings"][:200]))
    with st.expander("Preview (first segments)"):
        st.dataframe([{"Type": k, "Original": o, r["target_name"]: t} for k, o, t in r["preview"]],
                     width="stretch", hide_index=True)
