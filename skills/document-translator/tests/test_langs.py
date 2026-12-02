import os

import pytest

from doctr.langs import is_rtl, resolve_language

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


@pytest.mark.parametrize("value,code", [
    ("French", "fr"), ("french", "fr"), ("Haitian Creole", "ht"), ("haitian creole", "ht"),
    ("Chinese (Simplified)", "zh-CN"), ("zh_tw", "zh-TW"), ("iw", "he"), ("Farsi", "fa"),
    ("pt-BR", "pt-BR"), ("fr-CA", "fr"), ("es-419", "es"),
])
def test_resolve(value, code):
    assert resolve_language(value)[0] == code


def test_unknown_language_suggests():
    with pytest.raises(ValueError, match="french"):
        resolve_language("Frnch")


def test_rtl():
    assert is_rtl("ar") and is_rtl("he") and not is_rtl("fr")


def test_translator_service_copy_in_sync():
    """Docker-NLP/language_mapping.py must match the skill's langs.py (below the docstring)."""
    svc = os.path.join(REPO, "Docker-NLP", "language_mapping.py")
    if not os.path.exists(svc):
        pytest.skip("translator service not present")
    skill = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "doctr", "langs.py")

    def body(p):
        text = open(p, encoding="utf-8").read()
        return text.split('"""', 2)[2]
    assert body(svc) == body(skill)
