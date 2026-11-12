"""Wiki tab: reference pages without links to the plan (city status, religion, items, fertilities, island atlas and
map templates, achievements, Hall of Fame, quests, festivals, rivals and emperors, goods overflow and rats). Pages are built when they are first
opened (the item catalogue and the quests are large); until then a loading note shows that the click was noticed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget

from paxplanner.context import AppContext
from paxplanner.model import quests as Q
from paxplanner.model.wiki import WikiData
from paxplanner.ui.widgets import Icons, TabStrip

LOADING_DELAY = 30  # ms: time to paint the loading note


class WikiTab(QWidget):
    PAGES = (
        "items",
        "atlas",
        "fertility",
        "religion",
        "cityStatus",
        "consumption",
        "festivals",
        "rivals",
        "seasons",
        "overflow",
        "quests",
        "achievements",
        "hallOfFame",
    )

    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data = WikiData(ctx.data.directory)
        self._quest_data: Q.QuestData | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        self.strip = TabStrip([""] * len(self.PAGES), "subTab")
        layout.addWidget(self.strip)
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.loading: list[QLabel] = []
        for _ in self.PAGES:
            note = QLabel()
            note.setObjectName("title")
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.loading.append(note)
            self.stack.addWidget(note)
        layout.addWidget(self.stack, 1)
        self.strip.currentChanged.connect(self._show)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def quest_data(self) -> Q.QuestData | None:
        """The quests, shared by the achievements (variables set by quests) and the quest explorer."""
        if self._quest_data is None and Q.QuestData.available(self.ctx.data.directory):
            self._quest_data = Q.QuestData(self.ctx.data.directory, self.ctx.data.disabled_dlcs)
        return self._quest_data

    def _factories(self) -> dict[str, Callable[[], QWidget]]:
        from paxplanner.ui.quest_view import QuestExplorer
        from paxplanner.ui.wiki_achievements import AchievementsView
        from paxplanner.ui.wiki_atlas import AtlasView
        from paxplanner.ui.wiki_city_status import CityStatusView
        from paxplanner.ui.wiki_consumption import ConsumptionView
        from paxplanner.ui.wiki_fertility import FertilityView
        from paxplanner.ui.wiki_festivals import FestivalsView
        from paxplanner.ui.wiki_hall_of_fame import HallOfFameView
        from paxplanner.ui.wiki_items import ItemInspector
        from paxplanner.ui.wiki_overflow import OverflowView
        from paxplanner.ui.wiki_religion import ReligionView
        from paxplanner.ui.wiki_rivals import RivalsView
        from paxplanner.ui.wiki_seasons import SeasonsView

        ctx, icons = self.ctx, self.icons
        return {
            "cityStatus": lambda: CityStatusView(ctx, icons),
            "consumption": lambda: ConsumptionView(ctx, icons, self),
            "religion": lambda: ReligionView(ctx, icons),
            "items": lambda: ItemInspector(ctx, icons, self.data, self.quest_data, self.open_quest, ctx.openResearchTech.emit),
            "fertility": lambda: FertilityView(ctx, icons, self.data),
            "atlas": lambda: AtlasView(ctx, icons, self.data.island_atlas),
            "achievements": lambda: AchievementsView(ctx, icons, self.data, self.quest_data, self.open_quest),
            "hallOfFame": lambda: HallOfFameView(ctx, icons, self.data, self.open_unlock),
            "quests": lambda: QuestExplorer(ctx, icons),
            "festivals": lambda: FestivalsView(ctx, icons, self.data, lambda guid: self.open_unlock({"kind": "item", "guid": guid})),
            "seasons": lambda: SeasonsView(ctx, icons, self.data, self.quest_data, self.open_quest),
            "overflow": lambda: OverflowView(ctx, icons, self.data.overflow),
            "rivals": lambda: RivalsView(ctx, icons, self.data, self.quest_data, self.open_quest, self.open_unlock),
        }

    def page(self, key: str) -> Any:
        """The page (built on first use)."""
        if key not in self.pages:
            index = self.PAGES.index(key)
            widget = self._factories()[key]()
            placeholder = self.stack.widget(index)
            if placeholder is not None:
                self.stack.removeWidget(placeholder)
                placeholder.deleteLater()
            self.stack.insertWidget(index, widget)
            self.pages[key] = widget
            if self.strip.current() == index:
                self.stack.setCurrentIndex(index)
        return self.pages[key]

    def open_unlock(self, unlocks: dict) -> None:
        """What a Hall of Fame card unlocks: a specialist in the Item Inspector, a deity in the Religion page, a
        discovery in the Research Planner."""
        kind, guid = unlocks.get("kind"), int(unlocks.get("guid") or 0)
        if kind == "item":
            self.strip.set_current(self.PAGES.index("items"))
            show_guid = getattr(self.page("items"), "show_guid", None)
            if show_guid is not None:
                show_guid(guid)
        elif kind == "patron":
            self.strip.set_current(self.PAGES.index("religion"))
            religion = self.page("religion")
            listing = getattr(religion, "list", None)
            if listing is not None:
                for row in range(listing.count()):
                    item = listing.item(row)
                    if item is not None and item.data(Qt.ItemDataRole.UserRole) == guid:
                        listing.setCurrentRow(row)
        elif kind == "tech":
            self.ctx.openResearchTech.emit(guid)

    def open_quest(self, guid: int) -> None:
        """Show a quest line in the Quests page (from an achievement)."""
        self.strip.set_current(self.PAGES.index("quests"))
        page = self.page("quests")
        open_quest = getattr(page, "open_quest", None)
        if callable(open_quest):
            open_quest(guid)

    def _show(self, index: int) -> None:
        """The page, or first its loading note (painted before the building blocks the window)."""
        self.stack.setCurrentIndex(index)
        if self.PAGES[index] not in self.pages:
            QTimer.singleShot(LOADING_DELAY, lambda: self._build(index))

    def _build(self, index: int) -> None:
        if self.strip.current() == index:  # not when the user has moved on
            self.page(self.PAGES[index])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._show(max(0, self.strip.current()))

    def retranslate(self) -> None:
        t = self.ctx.t
        self.strip.set_labels([t(f"wiki.{key}").replace("&", "&&") for key in self.PAGES])  # && : a plain "&" on a button
        for note in self.loading:
            note.setText(t("wiki.loading"))
