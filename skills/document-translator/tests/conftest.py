import os
import sys

import pytest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

from doctr.tokens import GROUP_RE, TOKEN_RE  # noqa: E402


def fake_translate(text: str) -> str:
    """Deterministic stand-in for a translator: upper-cases words, keeps tokens and tags."""
    out, pos = [], 0
    for m in __import__("re").finditer(r"⟦\d+⟧|</?g\d+>", text):
        out.append(text[pos:m.start()].upper())
        out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:].upper())
    return "".join(out)


def translate_all(work: dict, fn=fake_translate) -> None:
    for s in work["segments"]:
        if s.get("translate", True):
            s["translation"] = fn(s["text"])


@pytest.fixture
def tmp(tmp_path):
    return tmp_path
