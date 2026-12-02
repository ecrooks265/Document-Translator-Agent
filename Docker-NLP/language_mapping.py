"""Language names, codes and lookup helpers.

COPY of skills/document-translator/scripts/doctr/langs.py. Edit that file and
re-copy it here (the Docker build context cannot reach ../skills);
skills/document-translator/tests/test_langs.py checks they match.

Codes are BCP-47 style (ISO 639-1 where one exists). Lookups are
case-insensitive and accept English names, common aliases, and codes.
"""
from __future__ import annotations

import difflib
import re
from typing import Dict, Tuple

# Canonical English name -> code
LANGUAGES: Dict[str, str] = {
    "Afrikaans": "af", "Albanian": "sq", "Amharic": "am", "Arabic": "ar",
    "Armenian": "hy", "Assamese": "as", "Azerbaijani": "az", "Basque": "eu",
    "Belarusian": "be", "Bengali": "bn", "Bosnian": "bs", "Bulgarian": "bg",
    "Catalan": "ca", "Cebuano": "ceb", "Chichewa": "ny",
    "Chinese (Simplified)": "zh-CN", "Chinese (Traditional)": "zh-TW",
    "Corsican": "co", "Croatian": "hr", "Czech": "cs", "Danish": "da",
    "Dutch": "nl", "English": "en", "Esperanto": "eo", "Estonian": "et",
    "Filipino": "tl", "Finnish": "fi", "French": "fr", "Frisian": "fy",
    "Galician": "gl", "Georgian": "ka", "German": "de", "Greek": "el",
    "Gujarati": "gu", "Haitian Creole": "ht", "Hausa": "ha", "Hawaiian": "haw",
    "Hebrew": "he", "Hindi": "hi", "Hmong": "hmn", "Hungarian": "hu",
    "Icelandic": "is", "Igbo": "ig", "Indonesian": "id", "Irish": "ga",
    "Italian": "it", "Japanese": "ja", "Javanese": "jv", "Kannada": "kn",
    "Kazakh": "kk", "Khmer": "km", "Kinyarwanda": "rw", "Korean": "ko",
    "Kurdish (Kurmanji)": "ku", "Kyrgyz": "ky", "Lao": "lo", "Latin": "la",
    "Latvian": "lv", "Lithuanian": "lt", "Luxembourgish": "lb",
    "Macedonian": "mk", "Malagasy": "mg", "Malay": "ms", "Malayalam": "ml",
    "Maltese": "mt", "Maori": "mi", "Marathi": "mr", "Mongolian": "mn",
    "Myanmar (Burmese)": "my", "Nepali": "ne", "Norwegian": "no", "Odia": "or",
    "Pashto": "ps", "Persian": "fa", "Polish": "pl", "Portuguese": "pt",
    "Portuguese (Brazil)": "pt-BR", "Portuguese (Portugal)": "pt-PT",
    "Punjabi": "pa", "Romanian": "ro", "Russian": "ru", "Samoan": "sm",
    "Scots Gaelic": "gd", "Serbian": "sr", "Sesotho": "st", "Shona": "sn",
    "Sindhi": "sd", "Sinhala": "si", "Slovak": "sk", "Slovenian": "sl",
    "Somali": "so", "Spanish": "es", "Sundanese": "su", "Swahili": "sw",
    "Swedish": "sv", "Tajik": "tg", "Tamil": "ta", "Tatar": "tt", "Telugu": "te",
    "Thai": "th", "Turkish": "tr", "Turkmen": "tk", "Ukrainian": "uk",
    "Urdu": "ur", "Uyghur": "ug", "Uzbek": "uz", "Vietnamese": "vi",
    "Welsh": "cy", "Xhosa": "xh", "Yiddish": "yi", "Yoruba": "yo", "Zulu": "zu",
}

# Extra names people commonly type
ALIASES: Dict[str, str] = {
    "chinese": "zh-CN", "mandarin": "zh-CN", "simplified chinese": "zh-CN",
    "traditional chinese": "zh-TW", "farsi": "fa", "kurdish": "ku",
    "burmese": "my", "myanmar": "my", "tagalog": "tl", "gaelic": "gd",
    "scottish gaelic": "gd", "haitian": "ht", "creole": "ht",
    "brazilian portuguese": "pt-BR", "european portuguese": "pt-PT",
    "bokmal": "no", "norwegian bokmal": "no", "oriya": "or", "sotho": "st",
    "nyanja": "ny", "castilian": "es", "flemish": "nl", "moldovan": "ro",
}

# Legacy / alternative codes -> canonical code
CODE_ALIASES: Dict[str, str] = {
    "iw": "he", "jw": "jv", "zh": "zh-CN", "zh-cn": "zh-CN", "zh-tw": "zh-TW",
    "zh-hans": "zh-CN", "zh-hant": "zh-TW", "zh-hk": "zh-TW", "nb": "no",
    "fil": "tl", "pt-br": "pt-BR", "pt-pt": "pt-PT",
}

RTL_CODES = {"ar", "he", "fa", "ur", "ps", "sd", "yi", "ug", "dv", "ku-arab"}
CJK_CODES = {"zh-CN", "zh-TW", "ja", "ko"}

_CODE_TO_NAME = {code: name for name, code in LANGUAGES.items()}
_NAME_LOOKUP = {name.lower(): code for name, code in LANGUAGES.items()}
_NAME_LOOKUP.update(ALIASES)
_CODES_LOWER = {code.lower(): code for code in _CODE_TO_NAME}

# Backwards-compatible name used by the original translator service
language_codes = LANGUAGES


def _norm(value: str) -> str:
    v = value.strip().lower().replace("_", "-")
    v = re.sub(r"\s+", " ", v)
    return v


def resolve_language(value: str) -> Tuple[str, str]:
    """Return ``(code, english_name)`` for a language name, alias or code.

    Raises ValueError with close-match suggestions when nothing matches.

    >>> resolve_language("haitian creole")
    ('ht', 'Haitian Creole')
    >>> resolve_language("zh_tw")
    ('zh-TW', 'Chinese (Traditional)')
    """
    if not value or not value.strip():
        raise ValueError("Empty language")
    v = _norm(value)

    if v in _NAME_LOOKUP:
        code = _NAME_LOOKUP[v]
        return code, _CODE_TO_NAME[code]

    code = CODE_ALIASES.get(v) or _CODES_LOWER.get(v)
    if code is None and "-" in v:
        # Region subtag we don't list explicitly: fr-CA -> fr, es-419 -> es
        base = v.split("-", 1)[0]
        code = CODE_ALIASES.get(base) or _CODES_LOWER.get(base)
    if code:
        return code, _CODE_TO_NAME[code]

    candidates = list(_NAME_LOOKUP) + list(_CODES_LOWER)
    close = difflib.get_close_matches(v, candidates, n=3, cutoff=0.75)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise ValueError(f"Unsupported language '{value}'.{hint}")


def is_rtl(code: str) -> bool:
    return code.split("-")[0].lower() in RTL_CODES or code.lower() in RTL_CODES


def is_cjk(code: str) -> bool:
    return code in CJK_CODES or code.split("-")[0] in {"zh", "ja", "ko"}


def googletrans_code(code: str) -> str:
    """Map a canonical code to what the unofficial googletrans client expects."""
    return {"he": "iw", "jv": "jw", "zh-CN": "zh-cn", "zh-TW": "zh-tw",
            "pt-BR": "pt", "pt-PT": "pt"}.get(code, code)
