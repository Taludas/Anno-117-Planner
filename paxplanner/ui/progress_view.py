"""Calculator view "In game": the plan's production buildings against what the game reports (statistics feed)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QHeaderView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from paxplanner.live.protocol import ProductionEntry
from paxplanner.model.engine import IslandResult
from paxplanner.model.game_island import ALL_AREAS, AREA, AUTO, area_key, link_mode, set_link_mode, split_key
from paxplanner.model.project import IslandPlan
from paxplanner.ui import theme
from paxplanner.ui.widgets import fmt, label

if TYPE_CHECKING:
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons

(COL_GOOD, COL_PLANNED, COL_BUILT, COL_PROGRESS, COL_PLANNED_AMOUNT, COL_PRODUCED, COL_PRODUCTIVITY, COL_MISSING) = range(8)


class ProgressView(QWidget):
    """Planned buildings and t/min of an island next to the game's statistics of the linked game island(s)."""

    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.island: IslandPlan | None = None
        self.result: IslandResult | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.link_label = label("")
        self.link = QComboBox()
        self.link.setMinimumWidth(260)
        self.link.currentIndexChanged.connect(self._link_changed)
        row.addWidget(self.link_label)
        row.addWidget(self.link)
        row.addStretch(1)
        layout.addLayout(row)
        self.hint = label("", "dim", wrap=True)
        layout.addWidget(self.hint)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(8)
        self.tree.setRootIsDecorated(False)
        self.tree.setIconSize(QSize(28, 28))
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSortingEnabled(False)
        header = self.tree.header()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tree.setColumnWidth(COL_GOOD, 280)
        for column in range(1, 8):
            self.tree.setColumnWidth(column, 165)
        header.setStretchLastSection(True)
        header.moveSection(header.visualIndex(COL_MISSING), header.visualIndex(COL_PROGRESS) + 1)
        layout.addWidget(self.tree, 1)
        self.retranslate()

    # ------------------------------------------------------------------ texts

    def retranslate(self) -> None:
        t = self.ctx.t
        self.link_label.setText(t("progress.link"))
        self.link.setToolTip(t("progress.linkTip"))
        self.tree.setHeaderLabels(
            [
                t("game.goods"),
                t("progress.planned"),
                t("progress.built"),
                t("progress.progress"),
                t("progress.plannedAmount"),
                t("progress.produced"),
                t("game.productivity"),
                t("calc.missing"),
            ]
        )

    # ------------------------------------------------------------------ linking plan islands to game islands

    def _areas(self) -> list[Any]:
        store = self.ctx.live_store
        return list(store.areas.values()) if store is not None else []

    def linked_keys(self, island: IslandPlan | None) -> list[tuple[int, int, int]]:
        """Game islands (areas) shown for a plan island: chosen by the player, else the one with the island's name."""
        areas = self._areas()
        if island is None:
            return [a.key for a in areas]
        same_session = [a for a in areas if a.session_guid == island.session]
        if link_mode(island) == ALL_AREAS:
            return [a.key for a in same_session]
        if island.game_key is not None:
            island_id, area_index, _ = split_key(island.game_key)
            found = [a.key for a in same_session if (a.island_id, a.area_index) == (island_id, area_index)]
            if found:
                return found
        name = (island.game_name or island.name).strip().casefold()
        return [a.key for a in areas if a.name.strip().casefold() == name]

    def _fill_links(self) -> None:
        t = self.ctx.t
        self.link.blockSignals(True)
        self.link.clear()
        if self.island is None:
            self.link.addItem(t("progress.allGameIslands"), ALL_AREAS)
            self.link.setEnabled(False)
        else:
            self.link.setEnabled(True)
            self.link.addItem(t("progress.byName", island=self.island.game_name or self.island.name), AUTO)
            self.link.addItem(t("progress.wholeSession"), ALL_AREAS)
            current = link_mode(self.island)
            key = self.island.game_key
            for area in sorted(self._areas(), key=lambda a: (a.name.casefold(), a.key)):
                if not area.name:
                    continue
                data = f"{AREA}{area.session_guid}:{area.island_id}:{area.area_index}:{area.name}"
                self.link.addItem(area.name, data)
                region = self.ctx.data.session_region(area.session_guid)
                if current == AUTO and key is not None and key == area_key(region, area.island_id, area.area_index):
                    current = data  # the game island the plan island is linked to
            self.link.setCurrentIndex(max(0, self.link.findData(current)))
        self.link.blockSignals(False)

    def _link_changed(self) -> None:
        if self.island is None:
            return
        value = str(self.link.currentData() or "")
        if value.startswith(AREA):
            session, island_id, area_index, name = value[len(AREA) :].split(":", 3)
            region = self.ctx.data.session_region(int(session))
            self.island.game_key = area_key(region, int(island_id), int(area_index))
            self.island.game_name = name
            set_link_mode(self.island, AUTO)
        else:
            set_link_mode(self.island, value)
        self.ctx.plan_touched()
        self.fill(self.island, self.result)

    # ------------------------------------------------------------------ table

    def fill(self, island: IslandPlan | None, result: IslandResult | None) -> None:
        t = self.ctx.t
        self.island = island
        self.result = result
        self._fill_links()
        self.tree.clear()
        enabled = bool(self.ctx.settings.get("live_to_calculator"))
        store = self.ctx.live_store
        keys = self.linked_keys(island) if enabled else []
        if not enabled:
            self.hint.setText(t("progress.disabled"))
        elif store is None or not store.areas:
            self.hint.setText(t("progress.noData"))
        elif not keys:
            self.hint.setText(t("progress.noLink"))
        else:
            self.hint.setText(t("progress.explain"))
        live: dict[int, ProductionEntry] = store.combined(keys) if store is not None and keys else {}
        if result is None:
            return
        data = self.ctx.data
        products = {p for p, line in result.lines.items() if not line.imported and line.factory is not None}
        products |= {p for p, e in live.items() if e.buildings > 0 and p in data.products}
        for product in sorted(products, key=data.product_order):
            line = result.lines.get(product)
            factory = line.factory if line is not None and not line.imported else None
            entry = live.get(product)
            planned = math.ceil(line.buildings - 1e-6) if factory is not None and line is not None and line.buildings > 1e-6 else 0
            if entry is None:
                built = 0
            elif factory is not None and entry.buildings_by_guid:
                built = entry.buildings_by_guid.get(factory.guid, 0) or entry.buildings
            else:
                built = entry.buildings
            item = QTreeWidgetItem()
            item.setIcon(COL_GOOD, self.icons.icon(product, 28))
            item.setText(COL_GOOD, self.ctx.name(product))
            if factory is not None:
                item.setToolTip(COL_GOOD, self.ctx.name(factory.guid))
            item.setText(COL_PLANNED, str(planned) if planned else "–")
            item.setText(COL_BUILT, str(built) if entry is not None else "–")
            if planned:
                share = built / planned
                item.setText(COL_PROGRESS, f"{fmt(min(share, 9.99) * 100, 0)}%")
                color = theme.GREEN if share >= 1 else theme.GOLD if share >= 0.5 else theme.RED
                item.setForeground(COL_PROGRESS, QColor(color))
                missing = planned - built
                item.setText(COL_MISSING, str(missing) if missing > 0 else "✓")
                item.setForeground(COL_MISSING, QColor(theme.RED if missing > 0 else theme.GREEN))
            elif built:
                item.setText(COL_PROGRESS, t("progress.notPlanned"))
                item.setForeground(COL_PROGRESS, QColor(theme.FG_DIM))
            item.setText(COL_PLANNED_AMOUNT, fmt(line.amount, 2) if line is not None and factory is not None else "–")
            if entry is not None:
                item.setText(COL_PRODUCED, f"{fmt(entry.generation, 2)} / {fmt(entry.perfect_generation, 2)}")
                item.setToolTip(COL_PRODUCED, t("progress.producedTip"))
                if line is not None and factory is not None:
                    item.setForeground(COL_PRODUCED, QColor(theme.GREEN if entry.generation + 1e-6 >= line.amount else theme.RED))
                item.setText(COL_PRODUCTIVITY, f"{fmt(entry.average_productivity, 0)}%" if entry.buildings else "–")
            for column in range(1, 8):
                item.setTextAlignment(column, Qt.AlignmentFlag.AlignCenter)
            self.tree.addTopLevelItem(item)
