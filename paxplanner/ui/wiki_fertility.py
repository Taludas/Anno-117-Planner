"""Wiki: fertility sets of the map generator. Per region and island (starting island, 2nd, 3rd, continental) a table
with one column per draw: a fixed fertility / deposit, or the list of a pool of which the island gets one at random.
The game setting "Fertilities" (Abundant / Regular / Sparse) and the island difficulty are chosen above.

Notes below the tables: a fertility listed several times in a draw is that much more likely (its chance per cell as
tooltip), and fertilities that only islands of the "Normal" difficulty get (Aegyptus: gold), which the game does not
show for an island."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.wiki import WikiData
from paxplanner.ui import theme
from paxplanner.ui.hub_tab import setup_table
from paxplanner.ui.widgets import Icons, TabStrip, clear_layout, fmt, label

SLOTS = ("1", "2", "3", "continental")
AMOUNTS = ("High", "Medium", "Low")
DIFFICULTIES = ("Normal", "Hard")
ROW_HEIGHT = 34


class FertilityView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: WikiData):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data = data.fertility_sets
        self.sets: list[dict[str, Any]] = self.data.get("sets", [])
        found = {r for s in self.sets for r in s.get("regions", [])}
        self.regions = [r for r in ctx.data.regions.values() if r.get("id") in found]
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        self.region_tabs = TabStrip([""] * len(self.regions), "subTab", stretch=False)
        for button, region in zip(self.region_tabs.buttons, self.regions):
            button.setIcon(icons.icon(region.get("icon"), 22))
            button.setIconSize(QSize(22, 22))
        self.region_tabs.currentChanged.connect(lambda _: self.refresh())
        top.addWidget(self.region_tabs)
        top.addStretch(1)
        self.amount_label = label("")
        top.addWidget(self.amount_label)
        self.amount = QComboBox()
        self.amount.currentIndexChanged.connect(lambda _: self.refresh())
        top.addWidget(self.amount)
        self.difficulty_label = label("")
        top.addWidget(self.difficulty_label)
        self.difficulty = QComboBox()
        self.difficulty.currentIndexChanged.connect(lambda _: self.refresh())
        top.addWidget(self.difficulty)
        root.addLayout(top)
        self.explain = label("", "dim", wrap=True)
        self.explain.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(self.explain)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.tables = QVBoxLayout(body)
        self.tables.setSpacing(12)
        self.tables.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ texts

    def option_name(self, category: str, option: str) -> str:
        entry = self.ctx.data.option(category, option) or {}
        text = self.ctx.i18n.loca(entry.get("loca"), "") if entry.get("loca") else ""
        return text or self.ctx.t(f"wiki.option.{option}")

    def fertility_name(self, guid: int) -> str:
        entry = self.data.get("fertilities", {}).get(str(guid))
        if entry is None:
            return self.ctx.name(guid)
        return self.ctx.i18n.loca(entry, entry.get("name") or str(guid))

    def fertility_icon(self, guid: int) -> Any:
        return (self.data.get("fertilities", {}).get(str(guid)) or {}).get("icon")

    def draw_members(self, guid: int) -> list[tuple[int, int]]:
        """(fertility, weight): a pool's members (a member listed several times is that much more likely)."""
        pool = self.data.get("pools", {}).get(str(guid))
        if pool is None:
            return [(guid, 1)]
        weights = Counter(pool.get("members", []))
        return list(weights.items())

    # ------------------------------------------------------------------ tables

    def matching(self, region: str, amount: str, difficulty: str, slot: str) -> list[dict[str, Any]]:
        return [
            s
            for s in self.sets
            if region in s.get("regions", [])
            and amount in s.get("resourceAmounts", [])
            and (not s.get("islandDifficulties") or difficulty in s["islandDifficulties"])
            and s.get("slot") == slot
        ]

    def _table(self, title: str, fertility_set: dict[str, Any], columns: int) -> QTableWidget:
        t = self.ctx.t
        draws = [self.draw_members(guid) for guid in fertility_set.get("entries", [])]
        rows = max((len(d) for d in draws), default=1)
        table = QTableWidget(rows, columns + 1)
        setup_table(table, sortable=False)
        table.setHorizontalHeaderLabels([t("wiki.fertilitySet"), *[t("wiki.draw", number=i + 1) for i in range(columns)]])
        table.setIconSize(QSize(24, 24))
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        name = QTableWidgetItem(title)
        name.setFont(QFont(theme.TITLE_FONT, 11))
        name.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        name.setToolTip(
            t("wiki.fertilitySetTip", name=fertility_set.get("name", ""), sizes=", ".join(fertility_set.get("islandSizes") or []) or "–")
        )
        table.setItem(0, 0, name)
        if rows > 1:
            table.setSpan(0, 0, rows, 1)
        for column, members in enumerate(draws, start=1):
            total = sum(weight for _, weight in members)
            for row, (guid, weight) in enumerate(members):
                text = self.fertility_name(guid) + (f" ({weight}×)" if weight > 1 else "")
                cell = QTableWidgetItem(self.icons.icon(self.fertility_icon(guid), 24), text)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if len(members) > 1:
                    chance = t("wiki.drawChance", weight=weight, total=total, percent=fmt(weight / total * 100, 0))
                    cell.setToolTip(f"{t('wiki.oneOfDraw')}<br>{chance}")
                table.setItem(row, column, cell)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(0, 170)
        for row in range(rows):
            table.setRowHeight(row, ROW_HEIGHT)
        table.setFixedHeight(header.height() + rows * ROW_HEIGHT + 4)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return table

    def refresh(self) -> None:
        if not self.regions:
            return
        t = self.ctx.t
        clear_layout(self.tables)
        region = self.regions[max(0, self.region_tabs.current())]["id"]
        amount = self.amount.currentData() or "High"
        difficulty = self.difficulty.currentData() or "Normal"
        found = [(slot, s) for slot in SLOTS for s in self.matching(region, amount, difficulty, slot)]
        columns = max((len(s.get("entries", [])) for _, s in found), default=1)
        for slot, fertility_set in found:
            self.tables.addWidget(self._table(t(f"wiki.slot.{slot}"), fertility_set, columns))
        if not found:
            self.tables.addWidget(label("–", "dim"))
        # all the text above the tables: the introduction, how repeated entries change the chances, fertilities
        # only islands of the "Normal" difficulty get
        notes = [t("wiki.fertilityWeights")]
        normal_only = self.normal_only(region)
        if normal_only:
            names = ", ".join(self.fertility_name(g) for g in normal_only)
            notes.append(
                t("wiki.fertilityNormalOnly", fertilities=names, normal=self.option_name("StartSessionIslandDifficulty", "Normal"))
            )
        paragraphs = "".join(f"<p style='margin:0 0 4px 0'>{html.escape(note)}</p>" for note in notes)
        self.explain.setText(f"<p style='margin:0 0 4px 0'>{html.escape(t('wiki.fertilityExplain'))}</p>{paragraphs}")

    def normal_only(self, region: str) -> list[int]:
        """Fertilities that only islands of the "Normal" difficulty can get in this region (none if the region has no
        sets for hard islands)."""
        found: dict[str, set[int]] = {difficulty: set() for difficulty in DIFFICULTIES}
        for fertility_set in self.sets:
            if region not in fertility_set.get("regions", []):
                continue
            members = {g for guid in fertility_set.get("entries", []) for g, _ in self.draw_members(guid)}
            for difficulty in fertility_set.get("islandDifficulties") or DIFFICULTIES:
                if difficulty in found:
                    found[difficulty] |= members
        if not found["Hard"]:
            return []
        return sorted(found["Normal"] - found["Hard"], key=self.fertility_name)

    def retranslate(self) -> None:
        t = self.ctx.t
        self.region_tabs.set_labels([self.ctx.i18n.loca(r) for r in self.regions])
        amounts = self.ctx.data.difficulty_category("Fertilities") or {}
        game = self.ctx.i18n.loca(amounts.get("loca"), "")
        self.amount_label.setText(f"{game}:" if game else t("wiki.fertilitiesSetting"))
        category = self.ctx.data.difficulty_category("StartSessionIslandDifficulty") or {}
        game = self.ctx.i18n.loca(category.get("loca"), "")
        self.difficulty_label.setText(f"{game}:" if game else t("wiki.islandDifficulty"))
        for combo, options, setting in (
            (self.amount, AMOUNTS, "Fertilities"),
            (self.difficulty, DIFFICULTIES, "StartSessionIslandDifficulty"),
        ):
            current = combo.currentData() or options[0]
            combo.blockSignals(True)
            combo.clear()
            for option in options:
                combo.addItem(self.option_name(setting, option), option)
            combo.setCurrentIndex(max(0, combo.findData(current)))
            combo.blockSignals(False)
        self.refresh()
