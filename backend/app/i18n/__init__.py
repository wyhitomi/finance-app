"""Backend message catalog (mirrors the frontend's pt-BR/en catalogs).

Messages use Python format fields: "Bem-vindo, {name}". pt-BR is the default and must
contain every key; tests/unit/test_i18n.py enforces it.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

DEFAULT_LOCALE = "pt-BR"
SUPPORTED = ("pt-BR", "en")
_DIR = Path(__file__).parent / "locales"


@lru_cache
def catalog(locale: str) -> dict[str, str]:
    data: dict[str, str] = json.loads((_DIR / f"{locale}.json").read_text(encoding="utf-8"))
    return data


def negotiate_locale(accept_language: str | None) -> str:
    """Pick a supported locale from an Accept-Language header (pt-BR by default)."""
    if not accept_language:
        return DEFAULT_LOCALE
    for part in accept_language.split(","):
        tag = part.split(";")[0].strip().lower()
        for supported in SUPPORTED:
            if tag == supported.lower() or tag == supported.split("-")[0].lower():
                return supported
    return DEFAULT_LOCALE


def translate(key: str, locale: str = DEFAULT_LOCALE, **params: Any) -> str:
    message = catalog(locale).get(key) or catalog(DEFAULT_LOCALE).get(key) or key
    try:
        return message.format(**params)
    except (KeyError, IndexError):
        return message
