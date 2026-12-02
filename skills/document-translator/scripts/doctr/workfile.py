"""The JSON work file shared by extract / segtool / check / rebuild / mt."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from typing import Any, Dict, Iterable, List, Optional

from .tokens import needs_translation

VERSION = 1


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class SegmentBuilder:
    """Collects segments in document order and assigns ids."""

    def __init__(self) -> None:
        self.segments: List[Dict[str, Any]] = []

    def add(self, text: str, kind: str = "paragraph", *, level: Optional[int] = None,
            protected: Optional[Dict[str, str]] = None, loc: Any = None,
            groups: int = 1, **meta: Any) -> str:
        sid = f"s{len(self.segments) + 1:05d}"
        seg: Dict[str, Any] = {"id": sid, "kind": kind, "text": text, "translation": None}
        if level is not None:
            seg["level"] = level
        if protected:
            seg["protected"] = protected
        if loc is not None:
            seg["loc"] = loc
        if groups > 1:
            seg["groups"] = groups
        if meta:
            seg["meta"] = meta
        if not needs_translation(text):
            seg["translate"] = False
            seg["translation"] = text
        self.segments.append(seg)
        return sid


def new_work(source_path: str, fmt: str, segments: List[Dict[str, Any]],
             skeleton: Optional[List[Any]] = None, **extra: Any) -> Dict[str, Any]:
    work: Dict[str, Any] = {
        "version": VERSION,
        "source": {
            "path": os.path.abspath(source_path),
            "name": os.path.basename(source_path),
            "format": fmt,
            "sha256": sha256_file(source_path),
        },
        "source_lang": None,
        "target_lang": None,
        "glossary": {},
        "do_not_translate": [],
        "notes": "",
        "segments": segments,
    }
    if skeleton is not None:
        work["skeleton"] = skeleton
    work.update(extra)
    return work


def load(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        work = json.load(f)
    if work.get("version") != VERSION:
        raise SystemExit(f"{path}: unsupported work-file version {work.get('version')}")
    return work


def save(work: Dict[str, Any], path: str) -> None:
    """Atomic write so an interrupted save never corrupts the work file."""
    d = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".work-", suffix=".json", dir=d)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(work, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def translatable(work: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    return (s for s in work["segments"] if s.get("translate", True))


def pending(work: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [s for s in translatable(work) if not s.get("translation")]


def by_id(work: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {s["id"]: s for s in work["segments"]}


def final_text(seg: Dict[str, Any], fallback_to_source: bool = True, use_source: bool = False) -> str:
    """Translation (or source) with placeholder tokens restored; group tags kept."""
    from .tokens import restore
    t = None if use_source else seg.get("translation")
    if not t:
        t = seg["text"] if (fallback_to_source or use_source) else ""
    return restore(t, seg.get("protected"))
