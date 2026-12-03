"""Streamlit AppTest smoke tests (no backend or translation API needed)."""
import os
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "skills" / "document-translator" / "tests"))


def test_qa_page_renders():
    at = AppTest.from_file(str(HERE / "app.py")).run(timeout=30)
    assert not at.exception
    assert at.title[0].value == "Academic Document Assistant"


def test_translate_page_without_engine_explains_setup(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("TRANSLATOR_URL", raising=False)
    at = AppTest.from_file(str(HERE / "app.py")).run(timeout=30)
    at.sidebar.radio[0].set_value("Translate a document").run(timeout=30)
    assert not at.exception
    assert at.title[0].value == "Translate a document"
    assert "GOOGLE_API_KEY" in at.error[0].value


def _translate_script(src: str, out_fmt: str, bilingual: bool):
    """Runs inside AppTest: translate a file with a fake LLM, then show the result."""
    import json

    import streamlit as st
    import translate_page as tp
    from doctr import pipeline

    def fake_complete(prompt):
        segs = json.loads(prompt.split("Segments (JSON):", 1)[1])
        return json.dumps({s["id"]: "ES " + s["text"] for s in segs})

    tp.run_translation = lambda work, engine, progress: pipeline.translate_work(
        work, pipeline.llm_translator(fake_complete), progress=progress)
    from pathlib import Path
    tp._translate(Path(src), Path(src).name, "Spanish", out_fmt, "gemini", bilingual, "formal", "Acme", None,
                  False, False)
    tp._show_result(st.session_state["tr_result"])


@pytest.mark.parametrize("name,out_fmt,ext", [("r.docx", "same", ".docx"), ("p.pdf", ".docx", ".docx"),
                                               ("r.docx", ".pdf", ".pdf")])
def test_translate_flow_with_fake_engine(tmp_path, name, out_fmt, ext):
    from fixtures import make_docx, make_pdf
    src = tmp_path / name
    (make_pdf if name.endswith(".pdf") else make_docx)(src)
    at = AppTest.from_function(_translate_script, args=(str(src), out_fmt, False)).run(timeout=60)
    assert not at.exception, at.exception
    r = at.session_state["tr_result"]
    assert r["file_name"].endswith(".es" + ext) and r["translated"] == r["total"] and not r["failed"]
    assert at.success[0].value.startswith("Translated")
    assert len(r["data"]) > 1000


def test_backoff_retries_minute_limit_and_explains_daily_quota():
    import translate_page as tp
    calls, waits = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 7.5s. GenerateRequestsPerMinute")
        return "ok"
    assert tp.call_with_backoff(flaky, sleep=waits.append) == "ok"
    assert waits == [8.5, 8.5]

    def daily():
        raise RuntimeError("429 RESOURCE_EXHAUSTED quota GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    with pytest.raises(RuntimeError, match="daily quota"):
        tp.call_with_backoff(daily, sleep=waits.append)

    def other():
        raise ValueError("400 bad request")
    with pytest.raises(ValueError):
        tp.call_with_backoff(other, sleep=waits.append)
