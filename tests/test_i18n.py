import json
import re
import string
from pathlib import Path

import pytest

from paxplanner.i18n import LANGUAGE_NAMES
from paxplanner.paths import I18N_DIR, PACKAGE_DIR

ENGLISH = json.loads((I18N_DIR / "english.json").read_text(encoding="utf-8"))


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("language", [lang for lang in LANGUAGE_NAMES if lang != "english"])
def test_language_complete(language: str) -> None:
    path = I18N_DIR / f"{language}.json"
    assert path.exists(), f"missing translation file {path.name}"
    texts = json.loads(path.read_text(encoding="utf-8"))
    assert set(texts) == set(ENGLISH), f"{language}: keys differ: {set(ENGLISH) ^ set(texts)}"
    for key, english in ENGLISH.items():
        assert _placeholders(texts[key]) == _placeholders(english), f"{language}:{key} placeholders differ"


def test_all_used_keys_exist() -> None:
    pattern = re.compile(r"""\bt\(\s*["']([a-zA-Z][a-zA-Z0-9_.]+)["']""")
    used: set[str] = set()
    for file in Path(PACKAGE_DIR).rglob("*.py"):
        used.update(pattern.findall(file.read_text(encoding="utf-8")))
    missing = {key for key in used if not key.startswith("game.") and key not in ENGLISH}
    assert not missing, f"keys used in code but missing in english.json: {sorted(missing)}"


def test_numbers_use_the_separators_of_the_language() -> None:
    from paxplanner.i18n import I18n
    from paxplanner.model.gamedata import GameData
    from paxplanner.ui.widgets import fmt

    i18n = I18n(GameData(), "german")
    try:
        assert fmt(4000, 0) == "4.000"
        assert fmt(1.5, 2) == "1,5"
        assert fmt(-12345.6, 1, sign=True) == "-12.346"
        i18n.set_language("english")
        assert fmt(4000, 0) == "4,000"
        assert fmt(1.5, 2) == "1.5"
    finally:
        i18n.set_language("english")
