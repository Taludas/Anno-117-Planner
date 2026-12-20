"""Shared application state passed to all tabs."""

from __future__ import annotations

import json
import locale
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from paxplanner.i18n import LANGUAGE_NAMES, I18n
from paxplanner.model.engine import Engine, IslandResult
from paxplanner.model.exchange import ExchangeReport, parse_exchange
from paxplanner.model.exchange_export import plan_to_document
from paxplanner.model.exchange_import import import_plan
from paxplanner.model.game_island import migrate_live_links
from paxplanner.model.gamedata import DLCS, GameData
from paxplanner.model.project import Plan, PlanVersionError
from paxplanner.paths import user_dir

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": None,
    "plan_file": None,
    "live_source": "auto",  # auto | pipe | sse | replay
    "feed_url": "http://127.0.0.1:53117/statistics",
    "replay_file": None,
    "factories_per_warehouse": 6,
    "street_overhead": 15,
    "round_buildings": True,
    "starred_items": [],
    "offer_notices": True,  # any notice (bar, flash, Windows) when a starred item is newly on offer
    "offer_notifications": True,  # a Windows notification when a starred item is newly on offer
}


def _system_language() -> str:
    try:
        code = (locale.getlocale()[0] or "").lower()
    except ValueError:
        code = ""
    mapping = {
        "de": "german",
        "es": "spanish",
        "fr": "french",
        "it": "italian",
        "ja": "japanese",
        "ko": "korean",
        "pl": "polish",
        "pt": "brazilian",
        "ru": "russian",
        "zh_tw": "traditional_chinese",
        "zh_hk": "traditional_chinese",
        "zh": "simplified_chinese",
    }
    for prefix, language in mapping.items():
        if code.startswith(prefix):
            return language
    return "english"


class AppContext(QObject):
    languageChanged = Signal()
    planChanged = Signal()
    liveChanged = Signal()  # new game statistics for the calculator ("Send to calculator" in Statistics)
    openResearch = Signal()  # show the Research Planner (buttons wherever the plan's discoveries are used)
    openResearchTech = Signal(int)  # the same, centred on this discovery
    openQuest = Signal(int)  # the Quests page of the wiki with this quest line
    openTrader = Signal(int)  # the Trade page of the Workshop with this trader or governor
    openUnlock = Signal(str, int)  # the wiki with this asset: "item" (Item Inspector), "patron" (Religion), "tech"
    starredChanged = Signal()  # the starred items (Item Inspector, Item offers) changed

    def __init__(self, data: GameData | None = None):
        super().__init__()
        self.settings_path = user_dir() / "settings.json"
        self.settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        if self.settings_path.exists():
            try:
                self.settings.update(json.loads(self.settings_path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        # switched off DLCs are removed from the game data (applies on start)
        self.data = data or GameData(disabled_dlcs=self.disabled_dlcs)
        self.live_store: Any = None  # StatisticsStore of the Statistics tab
        self.savegame: Any = None  # SavegameImporter of the main window (menu entries, autosave watcher)
        language = self.settings.get("language") or _system_language()
        self.i18n = I18n(self.data, language if language in LANGUAGE_NAMES else "english")
        self.plan_path = Path(self.settings["plan_file"]) if self.settings.get("plan_file") else user_dir() / "plan.json"
        self.plan = self._load_plan(self.plan_path)
        self._migrate_links()
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(800)
        self._save_timer.timeout.connect(self.save_plan)
        # the last solve of the plan (engine with its surplus shares, results), shared by the views until the plan
        # changes: connected first, so it is dropped before any view reacts to the change
        self._solved: tuple[Plan, bool, Engine, dict[str, IslandResult]] | None = None
        self.planChanged.connect(self.drop_results)

    @property
    def disabled_dlcs(self) -> set[int]:
        owned = self.settings.get("dlcs") or {}
        return {dlc for dlc in DLCS if owned.get(str(dlc), True) is False}

    # ------------------------------------------------------------------ helpers

    def t(self, key: str, **kwargs: Any) -> str:
        return self.i18n.t(key, **kwargs)

    def name(self, guid: int | None) -> str:
        return self.i18n.name(guid)

    @property
    def language(self) -> str:
        return self.i18n.language

    def engine(self) -> Engine:
        return Engine(self.data, self.plan, bool(self.settings.get("round_buildings", True)))

    def solved(self) -> tuple[Engine, dict[str, IslandResult]]:
        """The plan solved (engine and results per island), computed once per change of the plan. The results are shared:
        read them, don't change them."""
        rounding = bool(self.settings.get("round_buildings", True))
        cached = self._solved
        if cached is None or cached[0] is not self.plan or cached[1] != rounding:
            engine = self.engine()
            cached = self._solved = (self.plan, rounding, engine, engine.solve())
        return cached[2], cached[3]

    def results(self) -> dict[str, IslandResult]:
        return self.solved()[1]

    def drop_results(self) -> None:
        """Forget the last solve (the plan changed)."""
        self._solved = None

    # ------------------------------------------------------------------ language / settings

    def set_language(self, language: str) -> None:
        if language == self.i18n.language:
            return
        self.i18n.set_language(language)
        self.settings["language"] = language
        self.save_settings()
        self.languageChanged.emit()

    def starred_items(self) -> set[int]:
        """The items the player starred: a notice comes when a trader newly offers one (Statistics, Item offers)."""
        return {int(g) for g in self.settings.get("starred_items") or []}

    def set_starred(self, item: int, starred: bool) -> None:
        items = self.starred_items()
        if (item in items) == starred:
            return
        (items.add if starred else items.discard)(item)
        self.settings["starred_items"] = sorted(items)
        self.save_settings()
        self.starredChanged.emit()

    def save_settings(self) -> None:
        try:
            self.settings_path.write_text(json.dumps(self.settings, indent=1), encoding="utf-8")
        except OSError:
            pass

    # ------------------------------------------------------------------ plan

    def _load_plan(self, path: Path) -> Plan:
        if path.exists():
            try:
                return Plan.load(path)
            except PlanVersionError:
                # a plan of a newer planner: keep it out of the autosave's way
                path.replace(path.with_suffix(".newer-version.json"))
            except (OSError, ValueError, KeyError, TypeError):
                backup = path.with_suffix(".broken.json")
                path.replace(backup)
        return Plan()

    def _migrate_links(self) -> None:
        """Live links of older versions move from the app settings into the plan."""
        if migrate_live_links(self.plan, self.settings):
            self.save_settings()
            self.save_plan()

    def plan_modified(self) -> None:
        """Call after changing the plan: notifies views and saves (debounced)."""
        self.planChanged.emit()
        self._save_timer.start()

    def plan_touched(self) -> None:
        """Call after a change no other view depends on: saves (debounced) without recalculating."""
        self._save_timer.start()

    def save_plan(self) -> None:
        try:
            self.plan.save(self.plan_path)
        except OSError:
            pass

    def open_plan(self, path: Path) -> None:
        self.plan = Plan.load(path)
        self._migrate_links()
        self.plan_path = path
        self.settings["plan_file"] = str(path)
        self.save_settings()
        self.planChanged.emit()

    # ------------------------------------------------------------------ exchange format

    def read_exchange(self, path: Path) -> tuple[Plan, ExchangeReport]:
        """The plan of an exchange file and its report, without touching the open plan (raises ExchangeError)."""
        document = parse_exchange(path.read_text(encoding="utf-8"))
        return import_plan(document, self.data, self.i18n.language)

    def apply_import(self, plan: Plan) -> None:
        """Replace the open plan with an imported one (the plan file stays the same)."""
        self.plan = plan
        self.plan_modified()

    def export_exchange(self, path: Path) -> ExchangeReport:
        owned = [dlc for dlc in DLCS if dlc not in self.disabled_dlcs]
        document, report = plan_to_document(self.plan, self.data, owned, self.i18n.language, self.live_store)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        return report

    def save_plan_as(self, path: Path) -> None:
        self.plan_path = path
        self.settings["plan_file"] = str(path)
        self.save_settings()
        self.save_plan()

    def new_plan(self) -> None:
        self.plan = Plan()
        self.plan_modified()
