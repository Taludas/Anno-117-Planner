"""Residents per public building, shrine and production building with a residents boost in an ideal block layout
(residences and streets only). How many residences such a building has to reach to pay for its footprint. A building
is counted in its best rotation; a building on a fixed slot (river, mountain) has no layout around it: only its
break-even point is shown."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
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
# the groups of the table, in this order (texts "public.group<Name>")
PUBLIC, WONDERS, SHRINES, PRODUCTION, ITEMS, OTHER = range(6)
GROUPS = ("Public", "Wonders", "Shrines", "Production", "Items", "Other")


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
    group: int = PUBLIC  # public building, wonder, shrine, production building, through an item or other
    item: int | None = None  # the item that gives the building this effect
    patron: int | None = None  # the deity that gives it (a button leads to its Religion page)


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
        self._rows: list[Row | None] = []  # per table row its building (None: a group's title)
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
            stats = "<br>".join(
                f"{html.escape(self.ctx.name(n))} {self._stats_html(data.needs.get(n, {}).get('attributes') or {})}" for n in needs
            )
            if splendour and needs:
                # the Amphitheatre and Hippodrome with splendour: their need's attributes and the rank's together
                total = dict(splendour)
                for need in needs:
                    for attribute, value in (data.needs.get(need, {}).get("attributes") or {}).items():
                        total[attribute] = total.get(attribute, 0.0) + value
                stats = f"{html.escape(', '.join(self.ctx.name(n) for n in needs))} {self._stats_html(total)}"
                splendour = {}
            wonder = service["guid"] in data.wonders or any(
                (data.needs.get(n) or {}).get("category") == "Wonders" for n in service["providedNeeds"]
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
                    "<br>".join(p for p in (stats or self._stats_html(own), self._stats_html(splendour)) if p),  # (summed above)
                    result,
                    group=WONDERS if wonder else PUBLIC,
                )
            )
        return [*rows, *self._effect_rows(region, residence, house_w, house_h)]

    def _item_carriers(self, item: int, effect: int) -> list[int]:
        """The buildings an item gives an area effect to: the targets of the item's effect (or its island-wide one)
        whose buff adds it (Iphitus of Iolia: the Clothiers)."""
        data = self.ctx.data
        entry = data.items.get(item) or {}
        own = entry.get("effect") or {}
        for part, targets in (
            (own, own),
            (entry.get("boost") or {}, own),
            (entry.get("heroicEffect") or {}, entry.get("heroicEffect") or {}),
        ):
            if any(((data.buffs.get(b) or {}).get("calc") or {}).get("functionalEffect") == effect for b in part.get("buffs") or []):
                return list(targets.get("targets") or [])
        return []

    def _effect_rows(self, region: str, residence: dict[str, Any], house_w: int, house_h: int) -> list[Row]:
        """Shrines and production buildings whose area effect adds residents to this tier (also effects research and
        deities give them, and items placed in them: one row per building and item). Shrines reach along the streets
        and profit from range bonuses; production buildings and granaries reach a circle around their centre, which
        nothing enlarges."""
        data = self.ctx.data
        block = self.block.value()
        rows: dict[str, Row] = {}
        shrines = {g for patron in data.patrons.values() for g in patron.get("shrineBuildings") or []}
        # the category a shrine has (also the shrines of a deity's wonder, as the Replica Sphinx Shrine)
        shrine_categories = [(data.buildings.get(g) or {}).get("category") for g in shrines]
        for area in data.residence_area_effects.values():
            effect = area["effect"]
            item = area.get("item")
            if not residence or residence["guid"] not in effect["targets"]:
                continue
            attributes: dict[str, float] = {}
            for buff in effect["buffs"]:
                for attribute, value in (((data.buffs.get(buff) or {}).get("calc") or {}).get("attributes") or {}).items():
                    attributes[attribute] = attributes.get(attribute, 0.0) + value
            residents = attributes.get("Population", 0.0)
            if residents <= 0:
                continue
            radius = effect.get("scope") == "Radius"
            granted = ""
            tech = patron = None
            if item:
                granted = self.ctx.name(item)
            elif area.get("grantedBy") is not None:
                sources = granters(self.ctx, area["grantedBy"])
                granted = ", ".join(dict.fromkeys(self.ctx.name(g) for g in sources if not self.ctx.name(g).isdigit()))
                tech = next((g for g in sources if g in data.techs), None)
                patron = next((g for g in sources if g in data.patrons), None)
            # the building of this region (a region's own version of a shrine comes first)
            emitters = area["emitters"] or (self._item_carriers(item, effect["guid"]) if item else [])
            emitters = sorted(emitters, key=lambda g: (data.buildings.get(g) or {}).get("regions") != [region])
            for guid in emitters:
                building = data.buildings.get(guid) or {}
                if region not in (building.get("regions") or []):
                    continue
                # an item spreads its effect like the building it sits in: a public building or shrine along the
                # streets, a production building in a circle
                circle = radius and not (item and guid not in data.factories)
                reach = float(building.get("effectRadius" if circle else "effectStreet") or 0.0)
                name = self.ctx.name(guid)
                key = f"{name}|{item or ''}"
                if reach <= 0 or (key in rows and rows[key].residents >= residents):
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
                if item:
                    group = ITEMS
                elif guid in shrines or (building.get("category") and building.get("category") in shrine_categories):
                    group = SHRINES
                else:
                    group = PRODUCTION if guid in data.factories else OTHER
                rows[key] = Row(
                    guid, name, width, height, distance, circle, bonus, residents, stats, result, granted, tech, slot, group, item, patron
                )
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
        rows.sort(key=lambda r: (r.group, r.residents <= 0, r.slot, -r.result.houses))
        self._rows = []
        groups: list[int] = []  # per title row its group
        for row in rows:
            if not groups or groups[-1] != row.group:
                groups.append(row.group)
                self._rows.append(None)
            self._rows.append(row)
        titles = iter(groups)
        self.table.clearSpans()
        self.table.clearContents()
        self.table.setRowCount(len(self._rows))
        t = self.ctx.t
        house_tiles = house_w * house_h
        for r, row in enumerate(self._rows):
            if row is None:
                self._group_title(r, next(titles))
                continue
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
        # names in full; the needs (one per line) take the rest
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table.resizeColumnsToContents()
        widgets = (self.table.cellWidget(r, self.STATS_COLUMN) for r in range(len(self._rows)))
        hints = [w.sizeHint().width() for w in widgets if w is not None]
        needed = max([self.table.columnWidth(self.STATS_COLUMN), *hints]) + 8
        others = sum(self.table.columnWidth(c) for c in range(self.COLUMNS) if c != self.STATS_COLUMN)
        # the needs fill the rest of the table; only longer ones widen it (and scroll)
        fits = needed <= self.table.viewport().width() - others
        header.setStretchLastSection(fits)
        if not fits:
            self.table.setColumnWidth(self.STATS_COLUMN, needed)
        first = next((r for r, row in enumerate(self._rows) if row is not None), None)
        if first is not None:
            self.table.setCurrentCell(first, 0)
        self._show_map()

    def _group_title(self, r: int, group: int) -> None:
        """A row naming the group of the buildings below it."""
        title = QTableWidgetItem(self.ctx.t(f"public.group{GROUPS[group]}"))
        font = QFont(self.table.font())
        font.setBold(True)
        title.setFont(font)
        title.setForeground(QColor(theme.GOLD_SOFT))
        title.setBackground(QColor(theme.BG_SECTION))
        title.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.table.setItem(r, 0, title)
        self.table.setSpan(r, 0, 1, self.COLUMNS)
        self.table.setRowHeight(r, PLAIN_ROW - 6)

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
        elif row.item is not None:
            # the item's name up to its title, a link to the Item Inspector
            icon = icon_html(self.ctx.data.icon_of(row.item), 18)
            short = html.escape(row.granted.split(",")[0])
            link = f"<a href='item:{row.item}' style='color:{theme.GOLD_SOFT}'>{short}</a>"
            remarks.append(t("public.grantedBy", source=f"{icon}&nbsp;{link}"))
        elif row.patron is not None:
            link = f"<a href='patron:{row.patron}' style='color:{theme.GOLD_SOFT}'>{html.escape(row.granted)}</a>"
            remarks.append(t("public.grantedBy", source=link))
        elif row.granted:
            remarks.append(t("public.grantedBy", source=row.granted))
        if remarks:
            line = QHBoxLayout()
            line.setSpacing(8)
            text = label(" · ".join(remarks), "dim")
            text.setTextFormat(Qt.TextFormat.RichText)
            text.linkActivated.connect(lambda link: self.ctx.openUnlock.emit(link.split(":")[0], int(link.split(":")[1])))
            tip = t("public.slotBuildingTip") if row.slot else ""
            if row.item is not None:
                tip = t("public.toItem") + ": " + row.granted
            elif row.patron is not None:
                tip = t("public.toPatron")
            text.setToolTip(tip)
            line.addWidget(text)
            if row.tech is not None:
                button = QPushButton(t("public.toResearch"))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(t("research.openTip"))
                button.clicked.connect(lambda _=False, tech=row.tech: self.ctx.openResearchTech.emit(tech))
                line.addWidget(button)
            line.addStretch(1)
            box.addLayout(line)
        self.table.setRowHeight(r, max(REMARK_ROW if remarks else PLAIN_ROW, holder.sizeHint().height() + 4))
        self.table.setCellWidget(r, self.STATS_COLUMN, holder)

    def _show_map(self) -> None:
        index = self.table.currentRow()
        entry = self._rows[index] if 0 <= index < len(self._rows) else None
        if entry is not None and entry.slot:
            self.map_title.setText(entry.name)
            self.map.set_result(None)
        elif entry is not None:
            self.map_title.setText(self.ctx.t("public.mapTitle", building=entry.name, houses=entry.result.houses))
            self.map.set_result(entry.result)
        else:
            self.map.set_result(None)
