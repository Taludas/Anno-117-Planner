"""Residents per public building, shrine and production building with a residents boost in an ideal block layout
(residences and streets only). How many residences such a building has to reach to pay for its footprint. A building
is counted in its best rotation; a building on a fixed slot (river, mountain) has no layout around it: only its
break-even point is shown."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.coverage import Coverage, best_coverage
from paxplanner.model.sandbox import public_building_attributes
from paxplanner.ui import theme
from paxplanner.ui.residence_options import granters
from paxplanner.ui.widgets import FlowLayout, Icons, RefreshWhenShown, fmt, icon_html, label, remember_splitter, two_lines

PAVED_RANGE = 1.5  # paved roads carry the range of public buildings this much further than dirt roads


@dataclass
class Row:
    """One building of the table."""

    guid: int
    name: str
    width: int
    height: int
    distance: float  # street range, or the radius of ``circle`` buildings
    circle: bool
    bonus: float  # range bonus in %
    residents: float  # residents per residence it reaches
    stats: str  # rich text: the need's name and the attributes it adds, with icons
    result: Coverage
    granted: str = ""  # research / deity that gives the building this effect
    tech: int | None = None  # the research among them (a button leads there)
    slot: bool = False  # stands on a fixed slot: no residences around it


PLAIN_ROW, REMARK_ROW = 36, 66  # height of a row, with a remark below its stats


class CoverageMap(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.result: Coverage | None = None
        self.setMinimumSize(360, 300)

    def set_result(self, result: Coverage | None) -> None:
        self.result = result
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG_DEEP))
        result = self.result
        if not result:
            p.end()
            return
        min_x, min_y, max_x, max_y = result.bounds
        margin = 4
        min_x, min_y, max_x, max_y = min_x - margin, min_y - margin, max_x + margin, max_y + margin
        scale = min(self.width() / (max_x - min_x + 1), self.height() / (max_y - min_y + 1))
        ox = (self.width() - (max_x - min_x + 1) * scale) / 2
        oy = (self.height() - (max_y - min_y + 1) * scale) / 2

        def rect(x: float, y: float, w: float, h: float) -> QRectF:
            return QRectF(ox + (x - min_x) * scale, oy + (y - min_y) * scale, w * scale, h * scale)

        p.setPen(Qt.PenStyle.NoPen)
        for x, y in result.streets:
            if min_x <= x <= max_x and min_y <= y <= max_y:
                p.fillRect(rect(x, y, 1, 1), QColor("#c9a227"))
        border = QPen(QColor("#1d3354"), max(1.0, scale * 0.15))
        for x, y, w, h, supplied in result.house_rects:
            if x + w < min_x or x > max_x or y + h < min_y or y > max_y:
                continue
            p.setPen(border)
            p.setBrush(QColor("#7fe0c9") if supplied else QColor("#3b4b63"))
            p.drawRect(rect(x, y, w, h))
        bx, by, bw, bh = result.building
        p.setPen(QPen(QColor(theme.BURGUNDY), 2))
        p.setBrush(QColor("#f5c99a"))
        p.drawRect(rect(bx, by, bw, bh))
        if result.radius is not None:
            p.setPen(QPen(QColor(theme.GOLD), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = result.radius
            p.drawEllipse(rect(bx + bw / 2 - r, by + bh / 2 - r, 2 * r, 2 * r))
        p.end()


class PublicBuildingsView(QWidget):
    COLUMNS = 10
    STATS_COLUMN = 9
    REACH_COLUMNS = (1, 2, 3, 5, 7)  # range, residences, residents, residents per tile, net gain

    def __init__(self, ctx: AppContext, icons: Icons, region_combo_factory):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        root = QVBoxLayout(self)
        controls = FlowLayout(h_spacing=10, centered=True)  # wraps on narrow windows
        self.region = region_combo_factory()
        self.region.currentIndexChanged.connect(self._region_changed)
        self.tier = QComboBox()
        self.tier.setIconSize(QSize(22, 22))
        self.tier.currentIndexChanged.connect(self.refresh)
        self.block = QSpinBox()
        self.block.setRange(1, 30)
        self.block.setValue(int(ctx.settings.get("block_length", 7)))
        self.block.valueChanged.connect(self._settings_changed)
        self.range_bonus = QSpinBox()
        self.range_bonus.setRange(0, 300)
        self.range_bonus.setSuffix(" %")
        self.range_bonus.setValue(int(ctx.settings.get("range_bonus", 0)))
        self.range_bonus.valueChanged.connect(self._settings_changed)
        self.roads = QComboBox()
        self.roads.addItems(["", ""])
        self.roads.setCurrentIndex(1 if ctx.settings.get("public_paved") else 0)
        self.roads.currentIndexChanged.connect(self._settings_changed)
        self.use_techs = QCheckBox()
        self.use_techs.setChecked(True)
        self.use_techs.toggled.connect(self.refresh)
        self.labels = [label(""), label(""), label(""), label("")]
        # the splendour rank of the Amphitheatre and the Hippodrome adds attributes to everything in their range
        self.splendour: dict[int, QSpinBox] = {}
        self.splendour_labels: dict[int, QLabel] = {}
        self.splendour_groups: dict[int, QWidget] = {}
        ranks = ctx.settings.get("public_splendour") or {}
        for widgets in (
            (self.region,),
            (self.labels[0], self.tier),
            (self.labels[1], self.block),
            (self.labels[2], self.range_bonus),
            (self.labels[3], self.roads),
            (self.use_techs,),
        ):
            group = QWidget()
            row = QHBoxLayout(group)
            row.setContentsMargins(0, 0, 0, 0)
            for widget in widgets:
                row.addWidget(widget)
            controls.addWidget(group)
        root.addLayout(controls)
        splendour_row = FlowLayout(h_spacing=10, centered=True)
        for guid, wonder in ctx.data.wonders.items():
            spin = QSpinBox()
            spin.setRange(0, len(wonder["ranks"]))
            spin.setValue(int(ranks.get(str(guid), 0)))
            spin.valueChanged.connect(self._settings_changed)
            self.splendour[guid] = spin
            self.splendour_labels[guid] = label("")
            group = QWidget()
            row = QHBoxLayout(group)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(self.splendour_labels[guid])
            row.addWidget(spin)
            self.splendour_groups[guid] = group
            splendour_row.addWidget(group)
        root.addLayout(splendour_row)
        self.explain = label("", "dim", wrap=True)
        root.addWidget(self.explain)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.table = QTableWidget(0, self.COLUMNS)
        self.table.setIconSize(QSize(28, 28))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.currentCellChanged.connect(lambda *_: self._show_map())
        splitter.addWidget(self.table)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.map_title = label("", "subtitle")
        rl.addWidget(self.map_title)
        self.map = CoverageMap()
        rl.addWidget(self.map, 1)
        splitter.addWidget(right)
        remember_splitter(self.ctx, splitter, "public", [1100, 380])
        root.addWidget(splitter, 1)
        self._rows: list[Row] = []
        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(RefreshWhenShown(self, self.refresh).changed)
        self.retranslate()

    def _settings_changed(self) -> None:
        self.ctx.settings["block_length"] = self.block.value()
        self.ctx.settings["range_bonus"] = self.range_bonus.value()
        self.ctx.settings["public_paved"] = self.roads.currentIndex() == 1
        self.ctx.settings["public_splendour"] = {str(guid): spin.value() for guid, spin in self.splendour.items()}
        self.ctx.save_settings()
        self.refresh()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.labels[0].setText(t("hub.tier"))
        self.labels[1].setText(t("public.blockLength"))
        self.labels[2].setText(t("public.rangeBonus"))
        self.labels[3].setText(t("public.roads"))
        self.roads.setItemText(0, t("public.roadDirt"))
        self.roads.setItemText(1, t("public.roadPaved", factor=fmt(PAVED_RANGE, 1)))
        self.roads.setToolTip(t("public.roadsTip"))
        for guid, title in self.splendour_labels.items():
            title.setText(t("public.splendour", building=self.ctx.name(guid)))
            self.splendour[guid].setToolTip(t("public.splendourTip"))
            self.splendour[guid].setSpecialValueText(t("public.splendourNone"))
        self.use_techs.setText(t("public.useTechs"))
        self.explain.setText(t("public.explain"))
        titles = [
            t("game.buildings"),
            t("public.range"),
            t("public.residences"),
            t("public.needResidents"),
            t("public.buildingTiles"),
            t("public.perBuildingTile"),
            t("public.housesInstead"),
            t("public.netGain"),
            t("public.breakEven"),
            t("game.needs"),
        ]
        self.table.setHorizontalHeaderLabels([two_lines(title) for title in titles])
        for column, title in enumerate(titles):
            header = self.table.horizontalHeaderItem(column)
            if header is not None:
                header.setToolTip(t("public.breakEvenHeaderTip") if column == 8 else title)
        self._region_changed()

    def _fit_tier(self) -> None:
        """As wide as the longest tier of all regions: no name is cut off and the controls keep their places."""
        self.tier.ensurePolished()
        metrics = self.tier.fontMetrics()
        longest = max((metrics.horizontalAdvance(self.ctx.i18n.loca(level)) for level in self.ctx.data.levels.values()), default=0)
        self.tier.setMinimumWidth(int(longest * 1.1) + self.tier.iconSize().width() + 64)

    def _update_splendour_visibility(self, region: str) -> None:
        for guid, group in self.splendour_groups.items():
            group.setVisible(region in (self.ctx.data.wonders[guid].get("regions") or []))

    def _region_changed(self) -> None:
        self._fit_tier()
        region = self.region.currentData() or "Roman"
        current = self.tier.currentData()
        self.tier.blockSignals(True)
        self.tier.clear()
        for level in sorted(self.ctx.data.levels_for_region(region), key=lambda lvl: (lvl.get("group") or 0, lvl.get("tier", 0))):
            self.tier.addItem(self.icons.icon(level.get("icon"), 22), self.ctx.i18n.loca(level), level["guid"])
        index = self.tier.findData(current)
        self.tier.setCurrentIndex(index if index >= 0 else max(0, self.tier.count() - 1))
        self.tier.blockSignals(False)
        self.refresh()

    def _residents_per_house(self, level_guid: int) -> float:
        residence = self.ctx.data.residence_by_level.get(level_guid)
        if not residence:
            return 0.0
        total = 0.0
        for entry in residence["needs"]:
            need = self.ctx.data.needs.get(entry["need"])
            if need and not entry["onlyThroughBuff"]:
                total += need.get("residents", 0.0)
        return total

    def _range_bonus(self, building: int) -> float:
        """Discoveries, the bonus entered and the road type together, in %."""
        bonus = 1.0 + (self._tech_bonus(building) + self.range_bonus.value()) / 100.0
        if self.roads.currentIndex() == 1:
            bonus *= PAVED_RANGE
        return (bonus - 1.0) * 100.0

    def _splendour_attributes(self, guid: int, residence: int, needs: list[int]) -> dict[str, float]:
        """What the splendour rank entered adds to a residence in the wonder's range: the rank's own effects replace the
        lower ones, the extra rewards of every reached rank stay; attributes of supplied residences need its service."""
        data = self.ctx.data
        wonder = data.wonders.get(guid)
        spin = self.splendour.get(guid)
        if not wonder or spin is None or spin.value() <= 0:
            return {}
        reached = wonder["ranks"][: spin.value()]
        products = {data.needs.get(n, {}).get("product") for n in needs}
        result: dict[str, float] = {}
        for effect_guid in [*reached[-1]["effects"], *(r.get("additionalEffect") for r in reached)]:
            effect = data.effects.get(effect_guid) if effect_guid else None
            for buff in (effect or {}).get("buffs", []):
                calc = (data.buffs.get(buff) or {}).get("calc") or {}
                if effect and residence in effect.get("targets", []):
                    for attribute, value in (calc.get("attributes") or {}).items():
                        result[attribute] = result.get(attribute, 0.0) + value
                supplied = calc.get("needAttributes") or {}
                if products & set(supplied.get("products") or []):
                    for attribute, value in (supplied.get("attributes") or {}).items():
                        result[attribute] = result.get(attribute, 0.0) + value
        return result

    def _tech_bonus(self, building: int) -> float:
        if not self.use_techs.isChecked():
            return 0.0
        bonus = 0.0
        for tech in self.ctx.plan.techs:
            for effect_guid in (self.ctx.data.techs.get(tech) or {}).get("effects", []):
                effect = self.ctx.data.effects.get(effect_guid)
                for buff_guid in (effect or {}).get("allBuffs", []):
                    calc = (self.ctx.data.buffs.get(buff_guid) or {}).get("calc", {})
                    if building in calc.get("rangeTargets", []):
                        bonus += calc.get("rangeUpgrade", 0.0)
        return bonus

    def _stats_html(self, attributes: dict[str, float]) -> str:
        """The attributes a residence gains, with the game's icons."""
        parts = []
        for attribute, value in attributes.items():
            if value:
                icon = self.ctx.data.icon_path((self.ctx.data.need_attributes.get(attribute) or {}).get("icon"))
                parts.append(f"{icon_html(icon, 18)}&nbsp;{fmt(value, 1, sign=True)}")
        return " &nbsp;".join(parts)

    def _rows_for(self, region: str, level: int, residence: dict[str, Any], house_w: int, house_h: int) -> list[Row]:
        data = self.ctx.data
        level_needs = {e["need"] for e in residence.get("needs", [])}
        block = self.block.value()
        rows: list[Row] = []
        for service in data.infrastructure["publicServices"]:
            if region not in (service.get("regions") or []) or not service.get("streetDistance"):
                continue
            needs = [n for n in service["providedNeeds"] if n in level_needs]
            # its needs' residents; a building the tier has no need for may still add residents in its range (a temple)
            residents = sum(data.needs.get(n, {}).get("residents", 0.0) for n in needs)
            own = public_building_attributes(service, residence["guid"]) if not needs and residence else {}
            if own:
                residents = own.get("Population", 0.0)
            splendour = self._splendour_attributes(service["guid"], residence["guid"], needs)
            residents += splendour.get("Population", 0.0)
            bonus = self._range_bonus(service["guid"])
            distance = service["streetDistance"] * (1.0 + bonus / 100.0)
            width, height = service.get("width") or 4, service.get("height") or 4
            result = best_coverage(distance, house_w, house_h, block, width, height)
            stats = " · ".join(
                f"{html.escape(self.ctx.name(n))} {self._stats_html(data.needs.get(n, {}).get('attributes') or {})}" for n in needs
            )
            rows.append(
                Row(
                    service["guid"],
                    self.ctx.i18n.loca(service.get("loca")),
                    width,
                    height,
                    distance,
                    False,
                    bonus,
                    residents,
                    " · ".join(p for p in (stats or self._stats_html(own), self._stats_html(splendour)) if p),
                    result,
                )
            )
        return [*rows, *self._effect_rows(region, residence, house_w, house_h)]

    def _effect_rows(self, region: str, residence: dict[str, Any], house_w: int, house_h: int) -> list[Row]:
        """Shrines and production buildings whose area effect adds residents to this tier (also effects research and
        deities give them). Shrines reach along the streets and profit from range bonuses; production buildings and
        granaries reach a circle around their centre, which nothing enlarges."""
        data = self.ctx.data
        block = self.block.value()
        rows: dict[str, Row] = {}
        for area in data.residence_area_effects.values():
            effect = area["effect"]
            if not residence or residence["guid"] not in effect["targets"] or area.get("item"):
                continue
            attributes: dict[str, float] = {}
            for buff in effect["buffs"]:
                for attribute, value in (((data.buffs.get(buff) or {}).get("calc") or {}).get("attributes") or {}).items():
                    attributes[attribute] = attributes.get(attribute, 0.0) + value
            residents = attributes.get("Population", 0.0)
            if residents <= 0:
                continue
            circle = effect.get("scope") == "Radius"
            granted = ""
            tech = None
            if area.get("grantedBy") is not None:
                sources = granters(self.ctx, area["grantedBy"])
                granted = ", ".join(dict.fromkeys(self.ctx.name(g) for g in sources if not self.ctx.name(g).isdigit()))
                tech = next((g for g in sources if g in data.techs), None)
            # the building of this region (a region's own version of a shrine comes first)
            emitters = sorted(area["emitters"], key=lambda g: (data.buildings.get(g) or {}).get("regions") != [region])
            for guid in emitters:
                building = data.buildings.get(guid) or {}
                if region not in (building.get("regions") or []):
                    continue
                reach = float(building.get("effectRadius" if circle else "effectStreet") or 0.0)
                name = self.ctx.name(guid)
                if reach <= 0 or name in rows:
                    continue
                bonus = 0.0 if circle else self._range_bonus(guid)
                distance = reach * (1.0 + bonus / 100.0)
                width, height = building.get("width") or 3, building.get("height") or 3
                result = (
                    best_coverage(0, house_w, house_h, block, width, height, distance)
                    if circle
                    else best_coverage(distance, house_w, house_h, block, width, height)
                )
                slot = bool(building.get("riverBuilding") or building.get("mountainBuilding") or building.get("waterBuilding"))
                stats = self._stats_html(attributes)
                rows[name] = Row(guid, name, width, height, distance, circle, bonus, residents, stats, result, granted, tech, slot)
        return list(rows.values())

    def refresh(self) -> None:
        region = self.region.currentData() or "Roman"
        self._update_splendour_visibility(region)
        level = self.tier.currentData()
        if level is None:
            return
        residence = self.ctx.data.residence_by_level.get(level) or {}
        footprint = self.ctx.data.buildings.get(residence.get("guid", -1), {})
        house_w, house_h = footprint.get("width") or 3, footprint.get("height") or 3
        per_house = self._residents_per_house(level)
        rows = self._rows_for(region, level, residence, house_w, house_h)
        rows.sort(key=lambda r: (r.residents <= 0, r.slot, -r.result.houses))
        self._rows = rows
        self.table.clearContents()
        self.table.setRowCount(len(rows))
        t = self.ctx.t
        house_tiles = house_w * house_h
        for r, row in enumerate(rows):
            result = row.result
            # residents this building adds: per residence it reaches (not the whole house)
            gained = result.houses * row.residents
            building_tiles = row.width * row.height
            # fully supplied residences on the building's footprint instead (streets not counted)
            instead = building_tiles / house_tiles * per_house if house_tiles else 0.0
            name = QTableWidgetItem(self.icons.icon(row.guid, 28), row.name)
            if row.residents <= 0:
                name.setForeground(QColor(theme.FG_DIM))
                name.setToolTip(t("public.notNeeded"))
            elif row.granted:
                name.setToolTip(t("public.grantedBy", source=row.granted))
            self.table.setItem(r, 0, name)
            self._add_widgets(r, row)
            if row.circle:
                range_item = QTableWidgetItem(t("public.radiusValue", value=fmt(row.distance, 0)))
                range_item.setToolTip(t("public.radiusTip"))
            else:
                range_item = QTableWidgetItem(fmt(row.distance, 0) + (f" (+{fmt(row.bonus, 0)}%)" if row.bonus else ""))
            net = QTableWidgetItem(fmt(gained - instead, 0, sign=True))
            net.setForeground(QColor(theme.GREEN if gained >= instead else theme.RED))
            net.setToolTip(t("public.netGainTip", gained=fmt(gained, 0), instead=fmt(instead, 0)))
            # residences it has to reach so that it adds more residents than houses on its footprint would hold
            needed = int(instead / row.residents) + 1 if row.residents > 0 else None
            even = QTableWidgetItem(str(needed) if needed is not None else "–")
            if needed is not None:
                if not row.slot:
                    even.setForeground(QColor(theme.GREEN if result.houses >= needed else theme.RED))
                even.setToolTip(t("public.breakEvenTip", instead=fmt(instead, 0), residents=fmt(row.residents, 0), needed=needed))
            values = [
                range_item,
                QTableWidgetItem(str(result.houses)),
                QTableWidgetItem(fmt(gained, 0)),
                QTableWidgetItem(str(building_tiles)),
                QTableWidgetItem(fmt(gained / building_tiles if building_tiles else 0, 2)),
                QTableWidgetItem(fmt(instead, 0)),
                net,
                even,
            ]
            values[2].setToolTip(t("public.needResidentsTip", houses=result.houses, residents=fmt(row.residents, 1)))
            values[5].setToolTip(
                t("public.housesInsteadTip", houses=fmt(building_tiles / house_tiles if house_tiles else 0, 1), residents=fmt(per_house, 0))
            )
            for column, item in enumerate(values, start=1):
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if row.slot and column in self.REACH_COLUMNS:
                    # no residences around a fixed slot
                    item.setText("–")
                    item.setToolTip(t("public.slotBuildingTip"))
                    item.setForeground(QColor(theme.FG_DIM))
                self.table.setItem(r, column, item)
        self.table.resizeColumnsToContents()
        widgets = (self.table.cellWidget(r, self.STATS_COLUMN) for r in range(len(rows)))
        hints = [w.sizeHint().width() for w in widgets if w is not None]
        self.table.setColumnWidth(self.STATS_COLUMN, max([self.table.columnWidth(self.STATS_COLUMN), *hints]) + 8)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        if rows:
            self.table.setCurrentCell(0, 0)
        self._show_map()

    def _add_widgets(self, r: int, row: Row) -> None:
        """The gained attributes of a row and, below them, its remarks (with the way to the research)."""
        t = self.ctx.t
        holder = QWidget()
        holder.setObjectName("clear")
        box = QVBoxLayout(holder)
        box.setContentsMargins(6, 2, 6, 2)
        box.setSpacing(2)
        stats = QLabel(row.stats)
        stats.setTextFormat(Qt.TextFormat.RichText)
        stats.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        box.addWidget(stats)
        remarks = []
        if row.slot:
            remarks.append(t("public.slotBuilding"))
        if row.tech is not None:
            remarks.append(t("public.researchOnly", source=row.granted))
        elif row.granted:
            remarks.append(t("public.grantedBy", source=row.granted))
        if remarks:
            line = QHBoxLayout()
            line.setSpacing(8)
            text = label(" · ".join(remarks), "dim")
            text.setToolTip(t("public.slotBuildingTip") if row.slot else "")
            line.addWidget(text)
            if row.tech is not None:
                button = QPushButton(t("public.toResearch"))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(t("research.openTip"))
                button.clicked.connect(lambda _=False, tech=row.tech: self.ctx.openResearchTech.emit(tech))
                line.addWidget(button)
            line.addStretch(1)
            box.addLayout(line)
            self.table.setRowHeight(r, REMARK_ROW)
        else:
            self.table.setRowHeight(r, PLAIN_ROW)
        self.table.setCellWidget(r, self.STATS_COLUMN, holder)

    def _show_map(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows) and self._rows[row].slot:
            self.map_title.setText(self._rows[row].name)
            self.map.set_result(None)
        elif 0 <= row < len(self._rows):
            entry = self._rows[row]
            self.map_title.setText(self.ctx.t("public.mapTitle", building=entry.name, houses=entry.result.houses))
            self.map.set_result(entry.result)
        else:
            self.map.set_result(None)
