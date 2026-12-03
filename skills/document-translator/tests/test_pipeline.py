import json
import re

from conftest import fake_translate
from doctr import formats, pipeline
from fixtures import make_docx


def _answer_from_prompt(prompt: str, fn=fake_translate) -> str:
    segs = json.loads(prompt.split("Segments (JSON):", 1)[1])
    return "```json\n" + json.dumps({s["id"]: fn(s["text"]) for s in segs}) + "\n```"


def test_llm_pipeline_translates_whole_document(tmp):
    src = tmp / "a.docx"
    make_docx(src)
    work = formats.extract(str(src))
    work["target_lang"] = "fr"
    work["notes"] = "formal"
    prompts, progress = [], []

    def complete(prompt):
        prompts.append(prompt)
        return _answer_from_prompt(prompt)

    res = pipeline.translate_work(work, pipeline.llm_translator(complete), batch_size=3,
                                  progress=lambda d, t: progress.append((d, t)))
    assert res["failed"] == []
    assert "French (fr)" in prompts[0] and "formal" in prompts[0]
    assert progress[-1][0] == progress[-1][1]
    formats.rebuild(work, str(tmp / "a.fr.docx"))


def test_llm_pipeline_retries_broken_tokens_then_gives_up(tmp):
    src = tmp / "a.docx"
    make_docx(src)
    work = formats.extract(str(src))
    work["target_lang"] = "fr"
    calls = {"n": 0}

    def complete(prompt):
        calls["n"] += 1
        if "Segments (JSON):" in prompt:  # first pass drops every token and tag
            return _answer_from_prompt(prompt, lambda t: re.sub(r"⟦\d+⟧|</?g\d+>", "", t).upper())
        # retry: fix only the paragraph with the URL by echoing the source upper-cased
        ids = re.findall(r"^id: (s\d+)\nsource: (.*)$", prompt, re.M)
        return json.dumps({sid: fake_translate(src) for sid, src in ids if "car costs" not in src})

    res = pipeline.translate_work(work, pipeline.llm_translator(complete, retries=1))
    bad = [s for s in work["segments"] if "car costs" in s["text"]][0]
    assert res["failed"] == [bad["id"]] and bad["translation"] is None
    assert calls["n"] >= 2


def test_parse_json_object_tolerates_noise():
    assert pipeline.parse_json_object('Sure!\n{"s1": "a"}\nDone') == {"s1": "a"}
    assert pipeline.parse_json_object('[{"id": "s1", "translation": "b"}]') == {"s1": "b"}
    assert pipeline.parse_json_object("not json") == {}
