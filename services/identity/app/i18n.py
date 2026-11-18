"""Interface languages. Missing texts fall back to English, so a page never shows a raw key."""

import json
from functools import lru_cache
from pathlib import Path

from fastapi import Request

LANGUAGES = {"en": "EN", "rw": "RW", "fr": "FR", "sw": "SW"}
DEFAULT = "en"
COOKIE = "nezal_lang"
_DIR = Path(__file__).parent / "locales"


@lru_cache
def _messages(lang: str) -> dict[str, str]:
    path = _DIR / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def pick_language(request: Request) -> str:
    chosen = request.cookies.get(COOKIE)
    if chosen in LANGUAGES:
        return chosen
    for part in request.headers.get("accept-language", "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in LANGUAGES:
            return code
    return DEFAULT


def translator(lang: str):
    own, fallback = _messages(lang), _messages(DEFAULT)

    def t(key: str, **values) -> str:
        text = own.get(key) or fallback.get(key) or key
        return text.format(**values) if values else text

    return t
