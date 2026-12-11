"""The pt-BR backend catalog is complete; other locales may be partial but not divergent."""

import re
from pathlib import Path

from app.i18n import catalog, negotiate_locale, translate

APP = Path(__file__).resolve().parents[2] / "app"
CODE_RE = re.compile(
    r"""ApiError\(\s*\d{3}\s*,\s*["']([\w.]+)["']|["']((?:errors|auth)\.[a-z_]+)["']"""
)


def _codes_in_source() -> set[str]:
    codes: set[str] = set()
    for path in APP.rglob("*.py"):
        for a, b in CODE_RE.findall(path.read_text(encoding="utf-8")):
            codes.add(a or b)
    return codes


def test_every_error_code_has_a_pt_br_message() -> None:
    missing = _codes_in_source() - catalog("pt-BR").keys()
    assert not missing, f"add to app/i18n/locales/pt-BR.json: {sorted(missing)}"


def test_other_locales_only_contain_pt_br_keys() -> None:
    assert catalog("en").keys() <= catalog("pt-BR").keys()


def test_negotiation_and_fallback() -> None:
    assert negotiate_locale(None) == "pt-BR"
    assert negotiate_locale("en-US,en;q=0.9") == "en"
    assert negotiate_locale("fr-FR") == "pt-BR"
    # en is partial: a key it lacks falls back to pt-BR.
    assert translate("auth.passkey_failed", "en") == translate("auth.passkey_failed", "pt-BR")
