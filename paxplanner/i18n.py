"""Localization.

Three sources, in this order:
1. game data names (products, buildings, residents, ...) - always in all in-game languages,
2. generic UI words from the game itself (``game.<key>``, see data/game/ui_texts.json),
3. app texts in ``data/i18n/<language>.json`` (English is the fallback for missing keys).
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable
from typing import Any

from paxplanner.model.gamedata import GameData
from paxplanner.paths import I18N_DIR

LANGUAGE_NAMES = {
    "english": "English",
    "german": "Deutsch",
    "spanish": "Español",
    "french": "Français",
    "italian": "Italiano",
    "japanese": "日本語",
    "korean": "한국어",
    "polish": "Polski",
    "brazilian": "Português (Brasil)",
    "russian": "Русский",
    "simplified_chinese": "简体中文",
    "traditional_chinese": "繁體中文",
}

# (thousands, decimal) separator per language; the others write 1,440.5
NUMBER_SEPARATORS = {
    "german": (".", ","),
    "spanish": (".", ","),
    "italian": (".", ","),
    "brazilian": (".", ","),
    "french": ("\u00a0", ","),
    "polish": ("\u00a0", ","),
    "russian": ("\u00a0", ","),
}
_separators = (",", ".")


def fold(text: str) -> str:
    """Search form: lower case without accents, so "e" also finds "é" and "Muhle" finds "Mühle"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


# the game's languages as locales (for sorting names the way the language sorts them)
LOCALES = {
    "english": "en_US",
    "german": "de_DE",
    "french": "fr_FR",
    "spanish": "es_ES",
    "italian": "it_IT",
    "polish": "pl_PL",
    "russian": "ru_RU",
    "brazilian": "pt_BR",
    "japanese": "ja_JP",
    "korean": "ko_KR",
    "simplified_chinese": "zh_CN",
    "traditional_chinese": "zh_TW",
}


def sort_key(language: str) -> Callable[[str], Any]:
    """A key that sorts texts A to Z as the language does (Ä with A in German, Ł after L in Polish, ...)."""
    from PySide6.QtCore import QCollator, QLocale, Qt

    collator = QCollator(QLocale(LOCALES.get(language, "en_US")))
    collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    collator.setNumericMode(True)
    return lambda text: collator.sortKey(text.replace("\u200b", "").strip())


def number_separators() -> tuple[str, str]:
    """(thousands, decimal) separator of the current language."""
    return _separators


def _load(language: str) -> dict[str, str]:
    path = I18N_DIR / f"{language}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


class I18n:
    def __init__(self, data: GameData, language: str = "english"):
        self.data = data
        self._english = _load("english")
        self.language = "english"
        self._texts: dict[str, str] = self._english
        self.set_language(language)

    def set_language(self, language: str) -> None:
        if language not in LANGUAGE_NAMES:
            language = "english"
        self.language = language
        global _separators
        _separators = NUMBER_SEPARATORS.get(language, (",", "."))
        self._texts = {**self._english, **_load(language)} if language != "english" else self._english

    def t(self, key: str, **kwargs: Any) -> str:
        if key.startswith("game."):
            entry = self.data.ui_texts.get(key[5:])
            text = (entry or {}).get(self.language) or (entry or {}).get("english") or key
            return text.replace("\u200b", "")
        text = self._texts.get(key) or self._english.get(key) or key
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError, ValueError):
                return text
        return text

    def name(self, guid: int | None) -> str:
        name = self.data.name(guid, self.language)
        if guid in self.data.floodplain_factories:
            name += f" ({self.t('calc.floodplain')})"
        return name

    def loca(self, entry: Any, fallback: str = "?") -> str:
        """Name of a data entry ({"loca": {...}}) or a bare loca dict ({"english": ..., ...})."""
        if isinstance(entry, dict) and "loca" not in entry and "english" in entry:
            text = entry.get(self.language) or entry.get("english") or fallback
            return str(text).replace("\u200b", "")
        return self.data.loca(entry, self.language, fallback)
