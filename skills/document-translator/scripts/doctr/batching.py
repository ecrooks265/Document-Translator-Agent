"""Batching, validation and storing of translations (shared by the CLI tools and apps)."""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

from . import workfile
from .glossary import dnt_in, terms_in
from .langs import LANGUAGES
from .tokens import ANY_GROUP_TAG_RE, GROUP_RE, tokens_in

RULES = [
    "Translate each segment's text into the target language; return JSON {id: translation}.",
    "Keep every ⟦n⟧ token exactly once; you may move it to fit the target word order.",
    "<gN>…</gN> pairs mark differently formatted text (bold, link…). Use every pair at least once and wrap the "
    "translated words that should carry that formatting; reorder pairs, reuse a pair to split text around it, "
    "or leave a pair empty if needed.",
    "Keep Markdown/inline markup (**bold**, _italic_, [link text]) and line breaks (\\n) where they make sense.",
    "Use the glossary terms given; leave do_not_translate terms, numbers, units and code unchanged.",
    "Translate meaning, not word-for-word; keep the register of the source unless notes say otherwise.",
    "Never add explanations, notes or quotes around the translation.",
]
NAME_BY_CODE = {v: k for k, v in LANGUAGES.items()}


def validate(seg: dict, translation: str) -> List[str]:
    errs = []
    if not isinstance(translation, str) or not translation.strip():
        return ["empty translation"]
    src_tok, tr_tok = Counter(tokens_in(seg["text"])), Counter(tokens_in(translation))
    if src_tok != tr_tok:
        missing = sorted((src_tok - tr_tok).elements())
        extra = sorted((tr_tok - src_tok).elements())
        errs.append(f"tokens differ (missing {missing}, unexpected {extra})")
    n = seg.get("groups", 1)
    if n > 1:
        opened = Counter(int(x) for x in re.findall(r"<g(\d+)>", translation))
        closed = Counter(int(x) for x in re.findall(r"</g(\d+)>", translation))
        paired = Counter(int(m.group(1)) for m in GROUP_RE.finditer(translation))
        missing = [i for i in range(n) if not paired[i]]
        unknown = sorted(i for i in opened | closed if i >= n)
        if missing or unknown or opened != closed or opened != paired:
            errs.append(f"group tags: every <g0>…</g{n-1}> pair must appear (repeats allowed); "
                        f"missing {missing}, unknown {unknown}" + ("" if opened == closed == paired
                                                                     else ", unbalanced/nested tags"))
    elif ANY_GROUP_TAG_RE.search(translation):
        errs.append("unexpected <gN> tags")
    return errs


def apply_translations(work: dict, items: Dict[str, str], force: bool = False) -> Tuple[int, int, List[str]]:
    segs = workfile.by_id(work)
    applied, propagated, problems = 0, 0, []
    for sid, tr in items.items():
        seg = segs.get(sid)
        if seg is None:
            problems.append(f"{sid}: unknown id")
            continue
        if not seg.get("translate", True):
            continue
        errs = validate(seg, tr)
        if errs and not force:
            problems.append(f"{sid}: REJECTED – {'; '.join(errs)}")
            continue
        if errs:
            problems.append(f"{sid}: accepted with --force despite: {'; '.join(errs)}")
        seg["translation"] = tr
        applied += 1
        # identical source text elsewhere gets the same translation
        for other in work["segments"]:
            if other is not seg and other.get("translate", True) and not other.get("translation") \
                    and other["text"] == seg["text"] and other.get("protected") == seg.get("protected"):
                other["translation"] = tr
                propagated += 1
    return applied, propagated, problems


def next_batch(work: dict, n: int = 40, max_chars: int = 6000, context: int = 2,
               exclude: Optional[set] = None) -> Optional[dict]:
    """The next batch of unique pending segments with everything a translator needs, or None when done.

    ``exclude`` holds segment ids to skip (e.g. ones an automatic translator already failed on).
    """
    if not work.get("target_lang"):
        raise ValueError("No target language set")
    pend = [s for s in workfile.pending(work) if not exclude or s["id"] not in exclude]
    batch, seen, chars = [], set(), 0
    for s in pend:
        key = (s["text"], json.dumps(s.get("protected"), sort_keys=True))
        if key in seen:
            continue
        if batch and (len(batch) >= n or chars + len(s["text"]) > max_chars):
            break
        seen.add(key)
        batch.append(s)
        chars += len(s["text"])
    if not batch:
        return None
    order = {s["id"]: i for i, s in enumerate(work["segments"])}
    first = order[batch[0]["id"]]
    ctx = [{"text": s["text"], "translation": s.get("translation")}
           for s in work["segments"][max(0, first - context):first]
           if s.get("translate", True)]
    text_all = "\n".join(s["text"] for s in batch)
    return {
        "target_lang": work["target_lang"],
        "target_name": NAME_BY_CODE.get(work["target_lang"], work["target_lang"]),
        "source_lang": work.get("source_lang"),
        "document": work["source"]["name"],
        "notes": work.get("notes") or "",
        "rules": RULES,
        "glossary": terms_in(text_all, work.get("glossary") or {}),
        "do_not_translate": dnt_in(text_all, work.get("do_not_translate") or []),
        "context_before": ctx,
        "segments": [{"id": s["id"], "kind": s["kind"], **({"level": s["level"]} if s.get("level") else {}),
                      **({"groups": s["groups"]} if s.get("groups", 1) > 1 else {}),
                      "text": s["text"]} for s in batch],
        "remaining_after_this_batch": len({s["text"] for s in pend}) - len(batch),
    }
