"""Run a whole translation automatically (for apps and batch jobs).

    from doctr import formats, pipeline
    work = formats.extract("paper.pdf")
    work["target_lang"] = "es"
    pipeline.translate_work(work, pipeline.llm_translator(my_complete_fn))
    formats.rebuild(work, "paper.es.docx")

``my_complete_fn(prompt: str) -> str`` is any LLM call that returns text; the
prompt asks for a JSON object ``{segment_id: translation}``. Translations that
break placeholder tokens or formatting tags are retried once with the
validator's error message, then left pending (they stay in the source
language if you rebuild with untranslated segments allowed).
"""
from __future__ import annotations

import json
import re
from typing import Callable, Dict, List, Optional

from .batching import apply_translations, next_batch, validate
from .workfile import by_id, pending

Progress = Callable[[int, int], None]

PROMPT = """You are a professional translator. Translate the numbered segments of the document \
"{document}" into {target_name} ({target_lang}).{notes}

Rules:
{rules}
{glossary}{dnt}{context}
Return ONLY a JSON object that maps every segment id to its translation, for example \
{{"s00001": "..."}}. No markdown fences, no comments.

Segments (JSON):
{segments}
"""

RETRY = """Some of your translations were rejected by the validator. Translate these segments again \
into {target_name}, fixing the problems listed. Keep every ⟦n⟧ token exactly once and use every \
<gN>…</gN> pair (pairs may repeat or be empty). Return ONLY a JSON object {{id: translation}}.

{items}
"""


def build_prompt(batch: dict) -> str:
    glossary = ""
    if batch.get("glossary"):
        glossary = "\nGlossary (use these translations):\n" + "\n".join(
            f"- {k} → {v}" for k, v in batch["glossary"].items()) + "\n"
    dnt = ""
    if batch.get("do_not_translate"):
        dnt = "\nKeep unchanged: " + ", ".join(batch["do_not_translate"]) + "\n"
    ctx = ""
    if any(c.get("translation") for c in batch.get("context_before", [])):
        ctx = "\nPreceding text and how it was translated (for consistency; do not output it):\n" + "\n".join(
            f"- {c['text']} → {c['translation']}" for c in batch["context_before"] if c.get("translation")) + "\n"
    notes = f"\nStyle notes from the user: {batch['notes']}" if batch.get("notes") else ""
    segs = [{"id": s["id"], "kind": s["kind"], "text": s["text"]} for s in batch["segments"]]
    return PROMPT.format(document=batch["document"], target_name=batch["target_name"],
                         target_lang=batch["target_lang"], notes=notes,
                         rules="\n".join(f"- {r}" for r in batch["rules"]),
                         glossary=glossary, dnt=dnt, context=ctx,
                         segments=json.dumps(segs, ensure_ascii=False, indent=1))


def parse_json_object(text: str) -> Dict[str, str]:
    """Parse a model's JSON answer, tolerating code fences or surrounding prose."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        data = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            return {}
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return {}
    if isinstance(data, dict) and isinstance(data.get("translations"), (dict, list)):
        data = data["translations"]
    if isinstance(data, list):
        return {d.get("id"): d.get("translation") for d in data if isinstance(d, dict)}
    return {str(k): v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def llm_translator(complete: Callable[[str], str], retries: int = 1) -> Callable[[dict], Dict[str, str]]:
    """Wrap a text-completion function into a batch translator with validation-driven retries."""

    def translate(batch: dict) -> Dict[str, str]:
        segs = {s["id"]: s for s in batch["segments"]}
        result = {k: v for k, v in parse_json_object(complete(build_prompt(batch))).items() if k in segs}
        for _ in range(retries):
            bad = {}
            for sid, seg in segs.items():
                tr = result.get(sid)
                errs = ["missing"] if tr is None else validate(seg, tr)
                if errs:
                    bad[sid] = (seg, tr, errs)
            if not bad:
                break
            items = "\n\n".join(
                f"id: {sid}\nsource: {seg['text']}\nyour translation: {tr!r}\nproblems: {'; '.join(errs)}"
                for sid, (seg, tr, errs) in bad.items())
            fixed = parse_json_object(complete(RETRY.format(target_name=batch["target_name"], items=items)))
            result.update({k: v for k, v in fixed.items() if k in bad})
        return result

    return translate


def translate_work(work: dict, translate_batch: Callable[[dict], Dict[str, str]], *,
                   batch_size: int = 40, max_chars: int = 6000,
                   progress: Optional[Progress] = None) -> Dict[str, List[str]]:
    """Translate every pending segment in ``work`` (in place).

    Returns ``{"failed": [ids], "problems": [messages]}``; failed segments stay pending.
    """
    total = sum(len(s["text"]) for s in pending(work)) or 1
    segs = by_id(work)
    failed, problems = set(), []
    while True:
        batch = next_batch(work, n=batch_size, max_chars=max_chars, exclude=failed)
        if batch is None:
            break
        answer = translate_batch(batch)
        _, _, probs = apply_translations(work, answer)
        problems += probs
        failed.update(s["id"] for s in batch["segments"] if not segs[s["id"]].get("translation"))
        if progress:
            remaining = sum(len(s["text"]) for s in pending(work) if s["id"] not in failed)
            progress(total - remaining, total)
    return {"failed": sorted(failed), "problems": problems}
