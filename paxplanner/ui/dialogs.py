"""Dialogs of the calculator: islands, needs, boosts, island effects and game settings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.gamedata import DLCS, Factory
from paxplanner.model.project import FactorySettings, IslandPlan, ItemSlot
from paxplanner.model.sandbox import BuildingSetups, Setup, is_real_item
from paxplanner.ui import theme
from paxplanner.ui.describe import TECH_KEYS, effect_lines, target_summary
from paxplanner.ui.patron_view import PatronOverview
from paxplanner.ui.season_view import SeasonPanel
from paxplanner.ui.volcano_view import VolcanoPanel
from paxplanner.ui.widgets import Icons, NoWheelSpinBox, centered, child_items, fmt, label, research_button, top_items
from paxplanner.ui.wonder_view import WonderPanel

RELEVANT_DIFFICULTY = [
    "NeedConsumption",
    "ResearchSpeed",
    "Maintenance",
    "Taxes",
    "TraderRefillRate",
    "TraderPassiveTradeStock",
    "TraderPassiveTradeBudget",
    "TraderTradePrices",
    "Fertilities",
    "RawMaterials",
]

MATERIAL_MAX = 999  # end buildings of a building material


def _buttons(dialog: QDialog, ctx: AppContext) -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
    box.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class FertilityPanel(QWidget):
    """Fertilities and deposits of a region: ticked = the island has it. Buildings needing a missing one only produce
    with the fertility granted by discoveries or items (productivity x granted %), else the good is imported."""

    def __init__(self, ctx: AppContext, icons: Icons, region: str | None, missing: set[int]):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.boxes: dict[int, QCheckBox] = {}
        self._missing = set(missing)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label(ctx.t("islandEffects.fertilitiesHint"), "dim", wrap=True))
        buttons = QHBoxLayout()
        all_button = QPushButton(ctx.t("islandEffects.fertilitiesAll"))
        none_button = QPushButton(ctx.t("islandEffects.fertilitiesNone"))
        all_button.clicked.connect(lambda: [b.setChecked(True) for b in self.boxes.values()])
        none_button.clicked.connect(lambda: [b.setChecked(False) for b in self.boxes.values()])
        buttons.addWidget(all_button)
        buttons.addWidget(none_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.grid_holder = QWidget()
        self.grid = QGridLayout(self.grid_holder)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_holder)
        layout.addWidget(scroll, 1)
        self.set_region(region)

    def set_region(self, region: str | None) -> None:
        if self.boxes:  # keep the choice when the region changes
            self._missing = set(self.missing())
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setParent(None)
        self.boxes = {}
        ctx = self.ctx
        data = ctx.data
        needed: dict[int, list[str]] = {}
        for factory in data.factories.values():
            fertility = factory.raw.get("neededFertility")
            if fertility and (not region or region in factory.regions):
                needed.setdefault(fertility, []).append(ctx.name(factory.guid))
        # fertilities the region never has (grapes in Albion) come last, fixed to "missing"
        ordered = sorted(needed, key=lambda g: (not data.natural_fertility(g, region), data.loca(data.fertilities.get(g), ctx.language)))
        for index, guid in enumerate(ordered):
            fertility = data.fertilities.get(guid) or {}
            natural = data.natural_fertility(guid, region)
            box = QCheckBox(ctx.i18n.loca(fertility) if fertility else str(guid))
            box.setIcon(self.icons.icon(fertility.get("icon"), 24))
            box.setChecked(natural and guid not in self._missing)
            tip = ctx.t("islandEffects.fertilityUsedBy", buildings=", ".join(sorted(set(needed[guid]))))
            if not natural:
                box.setEnabled(False)
                tip = ctx.t("islandEffects.fertilityNeverInRegion") + "\n\n" + tip
            box.setToolTip(tip)
            self.grid.addWidget(box, index // 3, index % 3)
            self.boxes[guid] = box

    def missing(self) -> list[int]:
        # the region's impossible fertilities are missing anyway (the engine knows), only the choice is stored
        return sorted(guid for guid, box in self.boxes.items() if box.isEnabled() and not box.isChecked())


class FertilityDialog(QDialog):
    def __init__(self, ctx: AppContext, icons: Icons, island: IslandPlan, parent: QWidget | None = None):
        super().__init__(parent)
        self.island = island
        self.setWindowTitle(ctx.t("islandEffects.fertilitiesOf", island=island.name))
        self.resize(820, 520)
        layout = QVBoxLayout(self)
        self.panel = FertilityPanel(ctx, icons, ctx.data.session_region(island.session), set(island.missing_fertilities))
        layout.addWidget(self.panel, 1)
        layout.addWidget(_buttons(self, ctx))

    def apply(self) -> None:
        self.island.missing_fertilities = self.panel.missing()


class MaterialsDialog(QDialog):
    """The building materials an island produces: the wanted number of end buildings per material. No resident needs
    them, so the calculator adds their chains on top; the t/min follow from the productivity set for the buildings."""

    def __init__(self, ctx: AppContext, icons: Icons, island: IslandPlan, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.island = island
        self.engine = ctx.engine()
        self.region = ctx.data.session_region(island.session)
        self.setWindowTitle(ctx.t("materials.title", island=island.name))
        layout = QVBoxLayout(self)
        layout.addWidget(label(ctx.t("materials.note"), "dim", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(label(ctx.t("game.goods"), "subtitle"), 0, 0, 1, 2)
        grid.addWidget(label(ctx.t("materials.buildings"), "subtitle"), 0, 2)
        grid.addWidget(label(ctx.t("calc.tonsPerMinute"), "subtitle"), 0, 3)
        self.spins: dict[int, QSpinBox] = {}
        self.rates: dict[int, QLabel] = {}
        products = sorted(ctx.data.construction_materials, key=ctx.data.product_order)
        row = 1
        for product in products:
            if self.engine.material_factory(island, product, self.region) is None:
                continue
            picture = QLabel()
            picture.setPixmap(icons.pixmap(product, 28))
            grid.addWidget(picture, row, 0)
            grid.addWidget(label(ctx.name(product)), row, 1)
            spin = QSpinBox()
            spin.setRange(0, MATERIAL_MAX)
            spin.setValue(island.materials.get(product, 0))
            spin.valueChanged.connect(lambda _=0, p=product: self._update(p))
            grid.addWidget(spin, row, 2)
            rate = label("")
            grid.addWidget(rate, row, 3)
            self.spins[product] = spin
            self.rates[product] = rate
            self._update(product)
            row += 1
        layout.addLayout(grid)
        layout.addWidget(_buttons(self, ctx))

    def _update(self, product: int) -> None:
        rate = self.engine.material_rate(self.island, product, self.region)
        self.rates[product].setText(fmt(self.spins[product].value() * rate, 2))

    def apply(self) -> None:
        self.island.materials = {product: spin.value() for product, spin in self.spins.items() if spin.value() > 0}


class AddIslandDialog(QDialog):
    def __init__(self, ctx: AppContext, icons: Icons, parent: QWidget | None = None, island: IslandPlan | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(ctx.t("calc.addIsland") if island is None else ctx.t("game.rename"))
        layout = QFormLayout(self)
        self.name = QLineEdit(island.name if island else ctx.t("calc.newIslandName", n=len(ctx.plan.islands) + 1))
        self.session = QComboBox()
        self.session.setIconSize(QSize(20, 20))
        for session in ctx.data.playable_sessions():
            region = ctx.data.regions.get(session["region"])
            self.session.addItem(icons.icon(region.get("icon") if region else None, 20), ctx.i18n.loca(session), session["guid"])
        if island:
            self.session.setCurrentIndex(max(0, self.session.findData(island.session)))
            self.session.setEnabled(False)
        layout.addRow(ctx.t("calc.islandName"), self.name)
        layout.addRow(ctx.t("calc.session"), self.session)
        self.fertilities: FertilityPanel | None = None
        if island is None:
            # which fertilities / deposits the new island has (also later: "⋯" next to the island name)
            self.resize(820, 600)
            layout.addRow(label(f"<b>{ctx.t('islandEffects.fertilities')}</b>"))
            self.fertilities = FertilityPanel(ctx, icons, self._region(), set())
            layout.addRow(self.fertilities)
            self.session.currentIndexChanged.connect(lambda: self.fertilities.set_region(self._region()) if self.fertilities else None)
        layout.addRow(_buttons(self, ctx))

    def _region(self) -> str | None:
        guid = self.session.currentData()
        return self.ctx.data.session_region(int(guid)) if guid is not None else None

    def values(self) -> tuple[str, int]:
        return self.name.text().strip() or "?", int(self.session.currentData())

    def missing_fertilities(self) -> list[int]:
        return self.fertilities.missing() if self.fertilities is not None else []


def _rarity_color(rarity: str | None) -> QColor:
    return QColor(theme.RARITY_COLORS.get(rarity or "", theme.FG_MAIN))


def workshop_setups(ctx: AppContext, factory: int) -> BuildingSetups | None:
    """The Workshop's building sandbox setups of a production building (stored in the app's settings)."""
    raw = ((ctx.settings.get("hub_production") or {}).get("factories") or {}).get(str(factory))
    return BuildingSetups.from_json(raw) if isinstance(raw, dict) else None


def workshop_presets(ctx: AppContext, factory: int) -> list[tuple[str, Setup]]:
    """The building's saved item setups as presets: the favourite first (with a star), then the others; empty ones left out."""
    setups = workshop_setups(ctx, factory)
    if setups is None:
        return []
    presets: list[tuple[str, Setup]] = []
    for index, setup in enumerate(setups.setups):
        if not setup.items:
            continue
        names = ", ".join(ctx.name(slot.item) + (" ★" if slot.boosted else "") for slot in setup.items)
        favourite = index == setups.favourite
        title = ctx.t("boost.presetFavourite" if favourite else "boost.preset", n=index + 1, items=names)
        presets.insert(0, (title, setup)) if favourite else presets.append((title, setup))
    return presets


class FactoryBoostDialog(QDialog):
    """Items, aqueduct, silo and manual productivity for one factory on one island (with live preview)."""

    def __init__(self, ctx: AppContext, icons: Icons, island: IslandPlan, factory: Factory, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.island = island
        self.factory = factory
        original = island.factories.get(factory.guid) or FactorySettings()
        self.settings = FactorySettings(
            items=[ItemSlot(s.item, s.boosted) for s in original.items],
            aqueduct=original.aqueduct,
            silo=original.silo,
            manual_productivity=original.manual_productivity,
            effects=list(original.effects),
            building_effects=list(original.building_effects),
            shares=dict(original.shares),
        )
        # share (%) of the factory's buildings each item / effect reaches (a savegame import measures it)
        self.share_spins: dict[str, QDoubleSpinBox] = {}
        self.setWindowTitle(ctx.t("boost.title", factory=ctx.name(factory.guid)))
        self.resize(900, 700)
        layout = QVBoxLayout(self)

        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(icons.pixmap(factory.guid, 48))
        head.addWidget(icon)
        head.addWidget(label(ctx.name(factory.guid), "title"))
        head.addStretch(1)
        self.preview = label("", "subtitle")
        head.addWidget(self.preview)
        layout.addLayout(head)

        options = QHBoxLayout()
        raw = factory.raw
        self.aqueduct = QCheckBox(ctx.t("boost.aqueduct"))
        self.aqueduct.setChecked(self.settings.aqueduct)
        self.aqueduct.setVisible(bool(raw.get("aqueduct")))
        self.aqueduct.toggled.connect(self._changed)
        if raw.get("aqueduct"):
            self.aqueduct.setToolTip("\n".join(effect_lines(ctx, raw["aqueduct"]["buffs"])))
            buff_icons = [(ctx.data.buffs.get(b) or {}).get("icon") for b in raw["aqueduct"]["buffs"]]
            self.aqueduct.setIcon(icons.icon(_real_icon(ctx, *buff_icons), 24))
        options.addWidget(self.aqueduct)
        self._share_spin("aqueduct").setVisible(bool(raw.get("aqueduct")))
        options.addWidget(self.share_spins["aqueduct"])
        engine = ctx.engine()
        silo = engine.silo_for(factory)
        self.silo = QCheckBox(ctx.t("boost.silo", module=ctx.i18n.loca(silo) if silo else ""))
        self.silo.setChecked(self.settings.silo)
        self.silo.setVisible(silo is not None)
        if silo:
            tip = effect_lines(ctx, silo["functionalBuffs"])
            if not engine.unlocked(silo["guid"]):
                # kept in the plan, but without effect until an island reaches the patron's wonder
                self.silo.setEnabled(False)
                devotion = fmt(ctx.data.religion_balancing.get("wonderThreshold", 4000), 0)
                tip.append(ctx.t("boost.moduleLocked", patron=ctx.name(ctx.data.wonder_unlocks.get(silo["guid"])), devotion=devotion))
            self.silo.setToolTip("\n".join(tip))
            buff_icons = [(ctx.data.buffs.get(b) or {}).get("icon") for b in silo["functionalBuffs"]]
            self.silo.setIcon(icons.icon(_real_icon(ctx, silo.get("icon"), *buff_icons), 24))
        self.silo.toggled.connect(self._changed)
        options.addWidget(self.silo)
        self._share_spin("silo").setVisible(silo is not None)
        options.addWidget(self.share_spins["silo"])
        options.addSpacing(20)
        options.addWidget(label(ctx.t("boost.manual")))
        self.manual = QDoubleSpinBox()
        self.manual.setRange(-100, 1000)
        self.manual.setSuffix(" %")
        self.manual.setValue(self.settings.manual_productivity)
        self.manual.valueChanged.connect(self._changed)
        options.addWidget(self.manual)
        options.addStretch(1)
        layout.addLayout(options)

        # area effects of other buildings (Stables at Hippodrome splendour X, Libraries with Thoth's wonder, ...)
        self.area: dict[int, QCheckBox] = {}
        available = engine.available_area_boosts(island)
        area_row = QHBoxLayout()
        for guid, area in ctx.data.area_boosts.items():
            if factory.guid not in area["effect"]["targets"] or (guid not in available and guid not in self.settings.effects):
                continue
            holders = ", ".join(dict.fromkeys(ctx.name(h) for h in area["holders"][:3]))
            box = QCheckBox(ctx.t("boost.inRange", building=holders, effect="; ".join(effect_lines(ctx, area["effect"]["buffs"]))))
            box.setChecked(guid in self.settings.effects)
            box.setEnabled(guid in available)
            if area["holders"]:
                box.setIcon(icons.icon(area["holders"][0], 24))
            box.setToolTip(ctx.t("boost.inRangeTip", source=ctx.i18n.loca(ctx.data.buffs.get(area["grantedBy"]))))
            box.toggled.connect(self._changed)
            area_row.addWidget(box)
            area_row.addWidget(self._share_spin(f"effect:{guid}"))
            self.area[guid] = box
        if self.area:
            area_row.addStretch(1)
            layout.addLayout(area_row)

        # buildings with a radius effect on this one (granaries: farms +15 / +25 / +35 %)
        self.buildings: dict[int, QCheckBox] = {}
        building_row = QHBoxLayout()
        for guid, boost in ctx.data.building_boosts.items():
            if factory.guid not in boost["effect"]["targets"]:
                continue
            emitter = boost["emitters"][0]
            radius = ((ctx.data.buildings.get(emitter) or {}).get("radius") or {}).get("value") or 0
            check = QCheckBox(
                ctx.t("boost.inRange", building=ctx.name(emitter), effect="; ".join(effect_lines(ctx, boost["effect"]["buffs"])))
            )
            check.setIcon(icons.icon(emitter, 24))
            check.setChecked(guid in self.settings.building_effects)
            check.setToolTip(ctx.t("boost.buildingTip", building=ctx.name(emitter), radius=fmt(radius, 0)))
            check.toggled.connect(self._changed)
            building_row.addWidget(check)
            building_row.addWidget(self._share_spin(f"building:{guid}"))
            self.buildings[guid] = check
        if self.buildings:
            building_row.addStretch(1)
            layout.addLayout(building_row)

        # the item setups saved in the Workshop's building sandbox for this building, its favourite first
        self.presets = QComboBox()
        self.presets.setIconSize(QSize(20, 20))
        self._preset_setups = workshop_presets(ctx, factory.guid)
        preset_row = QHBoxLayout()
        preset_row.addWidget(label(ctx.t("boost.presets")))
        self.presets.addItem(ctx.t("boost.presetChoose") if self._preset_setups else ctx.t("boost.presetNone"))
        for title, _setup in self._preset_setups:
            self.presets.addItem(title)
        self.presets.setEnabled(bool(self._preset_setups))
        self.presets.setToolTip(ctx.t("boost.presetsTip"))
        self.presets.activated.connect(self._apply_preset)
        preset_row.addWidget(self.presets, 1)
        layout.addLayout(preset_row)

        self.search = QLineEdit()
        self.search.setPlaceholderText(ctx.t("boost.searchItems"))
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)

        self.items = QTreeWidget()
        self.items.setHeaderLabels([ctx.t("game.items"), ctx.t("boost.boosted"), ctx.t("boost.share"), ctx.t("game.effects")])
        self.items.setIconSize(QSize(36, 36))
        self.items.setColumnWidth(0, 300)
        self.items.setColumnWidth(1, 90)
        self.items.setColumnWidth(2, 110)
        header_item = self.items.headerItem()
        header_item.setToolTip(2, ctx.t("boost.shareTip"))
        self.items.setRootIsDecorated(False)
        self.items.setWordWrap(True)
        selected = {s.item: s for s in self.settings.items}
        # only items whose effect changes production (productivity, extra goods, inputs, workforce, maintenance)
        self._item_lines: dict[int, tuple[list[str], list[str], list[str]]] = {}
        candidates = []
        for i in ctx.data.items.values():
            if factory.guid not in i["effect"]["targets"] or not is_real_item(i):
                continue
            normal = effect_lines(ctx, i["effect"]["buffs"], production_only=True)
            boosted = effect_lines(ctx, (i.get("boost") or {}).get("buffs") or [], production_only=True)
            heroic = i.get("heroicEffect") or {}
            heroic_lines = effect_lines(ctx, heroic.get("buffs") or [], production_only=True)
            if heroic_lines:
                heroic_lines = [
                    "★ " + ctx.t("boost.heroic") + ": " + "; ".join(heroic_lines) + f" ({target_summary(ctx, heroic['targets'], 3)})"
                ]
            if normal or boosted or i["guid"] in selected:
                candidates.append(i)
                self._item_lines[i["guid"]] = (normal, boosted, heroic_lines)
        candidates.sort(key=lambda i: (i["guid"] not in selected, ctx.i18n.loca(i)))
        self._item_rows: dict[int, tuple[QTreeWidgetItem, QCheckBox]] = {}
        for item in candidates:
            row = QTreeWidgetItem([ctx.i18n.loca(item), "", "", ""])
            row.setIcon(0, icons.icon(item.get("icon"), 36))
            row.setForeground(0, _rarity_color(item.get("rarity")))
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(0, Qt.CheckState.Checked if item["guid"] in selected else Qt.CheckState.Unchecked)
            row.setData(0, Qt.ItemDataRole.UserRole, item["guid"])
            boost = item.get("boost") or {}
            if boost.get("hint"):
                # the game's hint and the condition it checks
                from paxplanner.ui.wiki_items import boost_condition  # (the Item Inspector imports the Workshop, which imports this)

                checked = boost_condition(ctx, item["guid"])
                hint = ctx.i18n.loca(boost["hint"])
                row.setToolTip(1, ctx.t("boost.hint", hint=f"{hint} ({checked})" if checked else hint))
            self.items.addTopLevelItem(row)
            boosted = QCheckBox()
            boosted.setEnabled(bool(boost.get("buffs")))
            boosted.setChecked(bool(selected.get(item["guid"]) and selected[item["guid"]].boosted))
            boosted.toggled.connect(lambda _=False, g=item["guid"]: (self._update_item_text(g), self._changed()))
            self.items.setItemWidget(row, 1, boosted)
            self.items.setItemWidget(row, 2, self._share_spin(f"item:{item['guid']}"))
            self._item_rows[item["guid"]] = (row, boosted)
            self._update_item_text(item["guid"])
        self.items.itemChanged.connect(lambda *_: self._changed())
        layout.addWidget(self.items, 1)

        # heroic (island-wide) effects of items that reach this building - also those whose regular effect does not
        self.heroic: dict[int, QCheckBox] = {}
        placed = self._placed_heroic_effects()
        heroic_rows: list[tuple[str, QCheckBox]] = []
        for item in ctx.data.items.values():
            heroic = item.get("heroicEffect") or {}
            if not heroic.get("buffs") or factory.guid not in heroic.get("targets", []) or not is_real_item(item):
                continue
            lines = effect_lines(ctx, heroic["buffs"], production_only=True)
            if not lines or heroic["guid"] in self.heroic:
                continue
            box = QCheckBox(f"{ctx.i18n.loca(item)}: {'; '.join(lines)} ({target_summary(ctx, heroic['targets'], 3)})")
            box.setIcon(icons.icon(item.get("icon"), 24))
            if heroic["guid"] in placed:
                # the item already sits in another building of the island: its heroic effect counts anyway
                box.setChecked(True)
                box.setEnabled(False)
                box.setToolTip(ctx.t("boost.heroicPlaced", building=ctx.name(placed[heroic["guid"]])))
            else:
                box.setChecked(heroic["guid"] in island.island_effects)
                box.setToolTip(ctx.t("boost.heroicTip"))
                box.toggled.connect(self._changed)
            self.heroic[heroic["guid"]] = box
            heroic_rows.append((ctx.i18n.loca(item), box))
        if heroic_rows:
            layout.addWidget(label(ctx.t("boost.heroicReaching"), "section"))
            holder = QWidget()
            column = QVBoxLayout(holder)
            column.setContentsMargins(0, 0, 0, 0)
            for _, box in sorted(heroic_rows, key=lambda r: r[0]):
                column.addWidget(box)
            heroic_scroll = QScrollArea()
            heroic_scroll.setWidgetResizable(True)
            heroic_scroll.setWidget(holder)
            heroic_scroll.setMaximumHeight(140)
            layout.addWidget(heroic_scroll)

        layout.addWidget(label(ctx.t("boost.active"), "section"))
        self.active = label("", wrap=True)
        self.active.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.active)
        scroll.setMaximumHeight(150)
        layout.addWidget(scroll)
        layout.addWidget(_buttons(self, ctx))
        self._changed()

    def _share_spin(self, key: str) -> QDoubleSpinBox:
        """The share (%) of the factory's buildings an item / effect reaches."""
        spin = QDoubleSpinBox()
        spin.setRange(0, 100)
        spin.setDecimals(1)
        spin.setSuffix(" %")
        spin.setMinimumWidth(96)
        spin.setValue(self.settings.shares.get(key, 100.0))
        spin.setToolTip(self.ctx.t("boost.shareTip"))
        spin.valueChanged.connect(self._changed)
        self.share_spins[key] = spin
        return spin

    def _placed_heroic_effects(self) -> dict[int, int]:
        """Heroic effect -> building whose item already brings it to the island (items placed for other buildings)."""
        result: dict[int, int] = {}
        for guid, settings in self.island.factories.items():
            if guid == self.factory.guid:
                continue
            for slot in settings.items:
                heroic = (self.ctx.data.items.get(slot.item) or {}).get("heroicEffect") or {}
                if heroic.get("guid"):
                    result.setdefault(heroic["guid"], guid)
        return result

    def _island_effects(self) -> list[int]:
        """The island's effects with the heroic effects as chosen in this dialog."""
        chosen = [g for g, box in self.heroic.items() if box.isEnabled() and box.isChecked()]
        return [e for e in self.island.island_effects if e not in self.heroic] + chosen

    def _update_item_text(self, guid: int) -> None:
        """Show the regular or the boosted effect, depending on the "boosted" checkbox."""
        row, boosted = self._item_rows[guid]
        normal, boosted_lines, heroic = self._item_lines.get(guid, ([], [], []))
        lines = (boosted_lines if boosted.isChecked() and boosted_lines else normal) + heroic
        row.setText(3, "\n".join(lines))
        row.setToolTip(3, "\n".join(lines))

    def _apply_preset(self, index: int) -> None:
        """A Workshop setup: its items (and nothing else ticked), its aqueduct, module and buildings in range."""
        if index <= 0 or index > len(self._preset_setups):
            return
        setup, setups = self._preset_setups[index - 1][1], workshop_setups(self.ctx, self.factory.guid)
        wanted = {slot.item: slot.boosted for slot in setup.items}
        self.items.blockSignals(True)
        for guid, (row, boosted) in self._item_rows.items():
            row.setCheckState(0, Qt.CheckState.Checked if guid in wanted else Qt.CheckState.Unchecked)
            boosted.blockSignals(True)
            boosted.setChecked(bool(wanted.get(guid)) and boosted.isEnabled())
            boosted.blockSignals(False)
            self._update_item_text(guid)
        self.items.blockSignals(False)
        if setups is not None:
            for box, value in ((self.aqueduct, setups.aqueduct), (self.silo, setups.silo)):
                if not box.isHidden() and box.isEnabled():
                    box.blockSignals(True)
                    box.setChecked(value)
                    box.blockSignals(False)
            for guid, check in self.buildings.items():
                check.blockSignals(True)
                check.setChecked(guid in setups.building_effects)
                check.blockSignals(False)
            for guid, box in self.area.items():
                if box.isEnabled():
                    box.blockSignals(True)
                    box.setChecked(guid in setups.effects)
                    box.blockSignals(False)
        self._changed()

    def _filter(self, text: str) -> None:
        text = text.lower()
        for row, _ in self._item_rows.values():
            row.setHidden(bool(text) and text not in row.text(0).lower() and text not in row.text(3).lower())

    def _collect(self) -> None:
        self.settings.aqueduct = self.aqueduct.isChecked()
        self.settings.silo = self.silo.isChecked()
        self.settings.manual_productivity = self.manual.value()
        others = [e for e in self.settings.effects if e not in self.area]
        self.settings.effects = others + [guid for guid, box in self.area.items() if box.isChecked()]
        self.settings.building_effects = [guid for guid, check in self.buildings.items() if check.isChecked()]
        self.settings.items = [
            ItemSlot(guid, boosted.isChecked())
            for guid, (row, boosted) in self._item_rows.items()
            if row.checkState(0) == Qt.CheckState.Checked
        ]
        others = {k: v for k, v in self.settings.shares.items() if k not in self.share_spins}
        self.settings.shares = others | {k: spin.value() for k, spin in self.share_spins.items() if spin.value() < 100.0}

    def _changed(self, *_: Any) -> None:
        self._collect()
        # a share only matters while its item / effect is ticked
        ticked = {"aqueduct": self.settings.aqueduct, "silo": self.settings.silo}
        ticked.update({f"item:{slot.item}": True for slot in self.settings.items})
        ticked.update({f"effect:{guid}": True for guid in self.settings.effects})
        ticked.update({f"building:{guid}": True for guid in self.settings.building_effects})
        for key, spin in self.share_spins.items():
            spin.setEnabled(bool(ticked.get(key)))
        engine = self.ctx.engine()
        # preview with the heroic effects as ticked here (written to the island only on OK)
        saved = self.island.island_effects
        self.island.island_effects = self._island_effects() if hasattr(self, "heroic") else saved
        try:
            boost = engine.boost(self.island, self.factory, self.settings)
        finally:
            self.island.island_effects = saved
        workforce, per_building = engine.workforce_per_building(self.factory, boost)
        rate = self.factory.per_minute * boost.factor * (1.0 + boost.extra_same)
        self.preview.setText(
            self.ctx.t(
                "boost.preview",
                productivity=fmt(boost.percent, 0),
                rate=fmt(rate, 2),
                workforce=fmt(per_building, 1),
                wfname=self.ctx.name(workforce),
            )
        )
        lines: list[str] = []
        for applied in boost.applied:
            if applied.source == "manual":
                continue
            source = self.ctx.t(f"source.{applied.source}")
            origin = f" – {self.ctx.name(applied.source_guid)}" if applied.source_guid else ""
            scale = f" ×{fmt(applied.scale, 2)}" if applied.scale != 1.0 else ""
            text = "; ".join(effect_lines(self.ctx, [applied.buff], applied.scale, production_only=True))
            if not text:
                continue
            lines.append(f"<b>{source}</b>{origin}{scale}: {text}")
        self.active.setText("<br>".join(lines) if lines else self.ctx.t("boost.none"))

    def apply(self) -> None:
        self._collect()
        self.island.island_effects = self._island_effects()
        s = self.settings
        if not (s.items or s.aqueduct or s.silo or s.manual_productivity or s.effects or s.building_effects):
            self.island.factories.pop(self.factory.guid, None)
        else:
            self.island.factories[self.factory.guid] = s


class IslandEffectsDialog(QDialog):
    """Patron + devotion, heroic island-wide effects and festivals for one island."""

    def __init__(self, ctx: AppContext, icons: Icons, island: IslandPlan, parent: QWidget | None = None, show_patron: bool = True):
        super().__init__(parent)
        self.ctx = ctx
        self.island = island
        self.show_patron = show_patron  # the production sandbox sets patrons per building instead
        self.setWindowTitle(ctx.t("islandEffects.title", island=island.name))
        self.resize(900, 720)
        layout = QVBoxLayout(self)

        patron_box = QGroupBox(ctx.t("islandEffects.patron"))
        pl = QGridLayout(patron_box)
        self.patron = QComboBox()
        self.patron.setIconSize(QSize(22, 22))
        self.patron.addItem(ctx.t("islandEffects.noPatron"), None)
        for patron in sorted(ctx.data.patrons.values(), key=lambda p: p["order"]):
            if patron["localEffects"]:
                self.patron.addItem(icons.icon(patron.get("icon"), 22), ctx.i18n.loca(patron), patron["guid"])
        self.patron.setCurrentIndex(max(0, self.patron.findData(island.patron)))
        self.devotion = QDoubleSpinBox()
        self.devotion.setRange(0, 1_000_000)
        self.devotion.setDecimals(0)
        self.devotion.setSingleStep(100)
        self.devotion.setValue(island.devotion)
        self.patron_info = PatronOverview(ctx)
        pl.addWidget(label(ctx.t("islandEffects.patron")), 0, 0)
        pl.addWidget(self.patron, 0, 1)
        pl.addWidget(label(ctx.t("islandEffects.devotion")), 0, 2)
        pl.addWidget(self.devotion, 0, 3)
        pl.addWidget(self.patron_info, 1, 0, 1, 4)
        # island size decides the maximum of the volcano's deposit (obsidian) on islands of the volcano's region
        self.island_size = QComboBox()
        lode_configs = [c for c in ctx.data.volcanoes if c.get("lode") and c["region"] == ctx.data.session_region(island.session)]
        if lode_configs:
            maximum = lode_configs[0]["lode"]["maximum"]
            for size, capacity in maximum.items():
                self.island_size.addItem(ctx.t(f"island.size.{size}", capacity=fmt(capacity, 0)), size)
            self.island_size.setCurrentIndex(max(0, self.island_size.findData(island.island_size)))
            self.island_size.setToolTip(ctx.t("island.sizeTip", good=ctx.name(lode_configs[0]["lode"]["product"])))
            pl.addWidget(label(ctx.t("island.size")), 2, 0)
            pl.addWidget(self.island_size, 2, 1)
        # Albion, Aegyptus: the romanization blends the city status values (as the game shows it, or estimated)
        self.romanization = QSpinBox()
        self.romanization.setRange(0, 100)
        self.romanization.setSuffix(" %")
        self.own_romanization = QCheckBox(ctx.t("islandEffects.romanization"))
        if show_patron and ctx.data.session_region(island.session) not in (None, "Roman"):
            # the estimate from the island's residences and patron (without the entered value)
            estimate = round(ctx.engine().solve_island(replace(island, romanization=None)).romanization * 100)
            self.own_romanization.setChecked(island.romanization is not None)
            self.romanization.setValue(round(island.romanization) if island.romanization is not None else estimate)
            self.romanization.setEnabled(island.romanization is not None)
            self.own_romanization.toggled.connect(self.romanization.setEnabled)
            tip = ctx.t("islandEffects.romanizationTip", estimate=estimate)
            self.own_romanization.setToolTip(tip)
            self.romanization.setToolTip(tip)
            pl.addWidget(self.own_romanization, 3, 0, 1, 2)
            pl.addWidget(self.romanization, 3, 2)
        else:
            self.own_romanization.setVisible(False)
            self.romanization.setVisible(False)
        self.patron.currentIndexChanged.connect(self._patron_info)
        self.devotion.valueChanged.connect(self._patron_info)
        layout.addWidget(patron_box)
        patron_box.setVisible(show_patron)

        self.search = QLineEdit()
        self.search.setPlaceholderText(ctx.t("boost.searchItems"))
        layout.addWidget(self.search)
        tabs = QTabWidget()
        self.heroic = self._effect_tree(icons, self._heroic_effects(), set(island.island_effects))
        self.festivals = self._effect_tree(icons, self._festival_effects(), set(island.island_effects))
        self.villa = self._effect_tree(icons, self._villa_items(), {slot.item for slot in island.residence_items})
        tabs.addTab(self.heroic, ctx.t("islandEffects.heroic"))
        tabs.addTab(self.festivals, ctx.t("islandEffects.festivals"))
        villa_page = QWidget()
        vl = QVBoxLayout(villa_page)
        vl.setContentsMargins(0, 4, 0, 0)
        vl.addWidget(label(ctx.t("islandEffects.villaHint"), "dim", wrap=True))
        vl.addWidget(self.villa, 1)
        tabs.addTab(villa_page, ctx.t("islandEffects.villa"))
        self.wonders = WonderPanel(ctx, icons, island)
        wonder_scroll = QScrollArea()
        wonder_scroll.setWidgetResizable(True)
        wonder_scroll.setWidget(self.wonders)
        tabs.addTab(wonder_scroll, ctx.t("islandEffects.splendour"))
        self.search.textChanged.connect(self._filter)
        layout.addWidget(tabs, 1)
        layout.addWidget(label(ctx.t("islandEffects.hint"), "dim", wrap=True))
        layout.addWidget(_buttons(self, ctx))
        self._patron_info()

    def _heroic_effects(self) -> list[tuple[int, str, Any, list[str], str]]:
        result = []
        for item in self.ctx.data.items.values():
            if not is_real_item(item):
                continue
            heroic = item.get("heroicEffect")
            if not heroic or not heroic.get("buffs"):
                continue
            lines = effect_lines(self.ctx, heroic["buffs"])
            result.append((heroic["guid"], self.ctx.i18n.loca(item), item.get("icon"), lines, target_summary(self.ctx, heroic["targets"])))
        return sorted(result, key=lambda r: r[1])

    def _villa_items(self) -> list[tuple[int, str, Any, list[str], str]]:
        """Items placed in a villa / officium whose radius effect reaches residences."""
        residences = {r["guid"] for r in self.ctx.data.residences.values()}
        result = []
        for item in self.ctx.data.items.values():
            if not is_real_item(item) or item.get("allocation") != "Villa":
                continue
            effect = item["effect"]
            if not effect.get("buffs") or not residences & set(effect["targets"]):
                continue
            lines = effect_lines(self.ctx, effect["buffs"])
            result.append((item["guid"], self.ctx.i18n.loca(item), item.get("icon"), lines, target_summary(self.ctx, effect["targets"])))
        return sorted(result, key=lambda r: r[1])

    def _festival_effects(self) -> list[tuple[int, str, Any, list[str], str]]:
        result = []
        for effect in self.ctx.data.festivals:
            title = self.ctx.i18n.loca(effect)
            result.append(
                (
                    effect["guid"],
                    title,
                    effect.get("icon"),
                    effect_lines(self.ctx, effect["buffs"]),
                    target_summary(self.ctx, effect["targets"]),
                )
            )
        return sorted(result, key=lambda r: r[1])

    def _effect_tree(self, icons: Icons, rows: list[tuple[int, str, Any, list[str], str]], selected: set[int]) -> QTreeWidget:
        tree = QTreeWidget()
        tree.setHeaderLabels([self.ctx.t("islandEffects.effect"), self.ctx.t("game.effects"), self.ctx.t("game.buildings")])
        tree.setRootIsDecorated(False)
        tree.setIconSize(QSize(32, 32))
        tree.setColumnWidth(0, 280)
        tree.setColumnWidth(1, 330)
        for guid, title, icon, lines, targets in rows:
            row = QTreeWidgetItem([title, "\n".join(lines), targets])
            row.setIcon(0, icons.icon(icon, 32))
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(0, Qt.CheckState.Checked if guid in selected else Qt.CheckState.Unchecked)
            row.setData(0, Qt.ItemDataRole.UserRole, guid)
            row.setToolTip(1, "\n".join(lines))
            row.setToolTip(2, targets)
            tree.addTopLevelItem(row)
        return tree

    def _filter(self, text: str) -> None:
        text = text.lower()
        for tree in (self.heroic, self.festivals, self.villa):
            for row in top_items(tree):
                row.setHidden(bool(text) and all(text not in row.text(c).lower() for c in range(3)))

    def _patron_info(self) -> None:
        guid = self.patron.currentData()
        self.patron_info.show_patron(self.ctx.data.patrons.get(guid) if guid else None, self.devotion.value(), self.island)

    def apply(self) -> None:
        if self.show_patron:
            self.island.patron = self.patron.currentData()
            self.island.devotion = self.devotion.value()
        if self.island_size.count():
            self.island.island_size = self.island_size.currentData()
        if self.romanization.isVisibleTo(self):
            self.island.romanization = float(self.romanization.value()) if self.own_romanization.isChecked() else None
        effects: list[int] = []
        for tree in (self.heroic, self.festivals):
            for row in top_items(tree):
                if row.checkState(0) == Qt.CheckState.Checked:
                    effects.append(int(row.data(0, Qt.ItemDataRole.UserRole)))
        self.island.island_effects = effects
        boosted = {slot.item: slot.boosted for slot in self.island.residence_items}
        self.island.residence_items = [
            ItemSlot(int(row.data(0, Qt.ItemDataRole.UserRole)), boosted.get(int(row.data(0, Qt.ItemDataRole.UserRole)), False))
            for row in top_items(self.villa)
            if row.checkState(0) == Qt.CheckState.Checked
        ]
        self.wonders.apply(self.island)


class GameSettingsDialog(QDialog):
    """Difficulty settings, researched techs and the dominant patron (apply to the whole empire)."""

    def __init__(self, ctx: AppContext, icons: Icons, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(ctx.t("game.settings"))
        self.resize(980, 760)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        # difficulty
        difficulty = QWidget()
        form = QFormLayout(difficulty)
        presets = QHBoxLayout()
        for preset in ctx.data.difficulty["presets"]:
            button = QPushButton(ctx.i18n.loca(preset.get("loca")) or preset["level"])
            button.clicked.connect(lambda _=False, p=preset: self._apply_preset(p))
            presets.addWidget(button)
        presets.addStretch(1)
        form.addRow(ctx.t("settings.presets"), presets)
        engine = ctx.engine()
        self.difficulty: dict[str, QComboBox] = {}
        for category_id in RELEVANT_DIFFICULTY:
            category = ctx.data.difficulty_category(category_id)
            if not category:
                continue
            combo = QComboBox()
            for option in category["options"]:
                combo.addItem(self._option_text(category_id, option), option["id"])
            combo.setCurrentIndex(max(0, combo.findData(engine.difficulty_choice(category_id))))
            title = ctx.i18n.loca(category.get("loca")) if category.get("loca") else ctx.t(f"difficulty.{category_id}")
            form.addRow(title, combo)
            self.difficulty[category_id] = combo
        tabs.addTab(difficulty, ctx.t("settings.difficulty"))

        # techs
        techs_page = QWidget()
        tl = QVBoxLayout(techs_page)
        row = QHBoxLayout()
        self.tech_search = QLineEdit()
        self.tech_search.setPlaceholderText(ctx.t("settings.searchTechs"))
        self.tech_search.textChanged.connect(self._filter_techs)
        all_button = QPushButton(ctx.t("settings.allTechs"))
        none_button = QPushButton(ctx.t("settings.noTechs"))
        all_button.clicked.connect(lambda: self._set_all_techs(True))
        none_button.clicked.connect(lambda: self._set_all_techs(False))
        row.addWidget(self.tech_search, 1)
        row.addWidget(all_button)
        row.addWidget(none_button)
        # the Research Planner: the discovery tree with the research queue (applies this dialog first)
        research = research_button(ctx)
        research.clicked.connect(self.accept)
        row.addWidget(research)
        tl.addLayout(row)
        self.techs = QTreeWidget()
        self.techs.setHeaderLabels([ctx.t("game.discovery"), ctx.t("settings.countColumn"), ctx.t("game.effects")])
        self.techs.setColumnWidth(0, 330)
        self.techs.setColumnWidth(1, 170)
        self.tech_counts: dict[int, QSpinBox] = {}
        self.techs.setIconSize(QSize(28, 28))
        researched = set(ctx.plan.techs)
        categories: dict[Any, QTreeWidgetItem] = {}
        for tech in sorted(ctx.data.techs.values(), key=lambda t: (t.get("category") or 0, ctx.i18n.loca(t))):
            lines = []
            for effect_guid in tech["relevantEffects"]:
                effect = ctx.data.effects.get(effect_guid)
                effect_text = "; ".join(effect_lines(ctx, effect["buffs"], keys=TECH_KEYS)) if effect else ""
                if effect and effect_text:
                    targets = target_summary(ctx, effect["targets"], 4)
                    lines.append(effect_text + (f" → {targets}" if targets else ""))
            if not lines:
                continue  # discoveries without effect on production or residents are not listed
            category = tech.get("category")
            if category not in categories:
                group = QTreeWidgetItem(
                    [ctx.i18n.loca(ctx.data.tech_categories.get(category)) if category in ctx.data.tech_categories else "–"]
                )
                group.setIcon(0, icons.icon((ctx.data.tech_categories.get(category) or {}).get("icon"), 24))
                group.setFlags(group.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                self.techs.addTopLevelItem(group)
                group.setExpanded(True)
                categories[category] = group
            item = QTreeWidgetItem([ctx.i18n.loca(tech), "", "\n".join(lines)])
            item.setSizeHint(2, QSize(0, self._row_height(len(lines))))
            item.setIcon(0, icons.icon(tech.get("icon"), 28))
            item.setToolTip(2, "\n".join(lines))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked if tech["guid"] in researched else Qt.CheckState.Unchecked)
            item.setData(0, Qt.ItemDataRole.UserRole, tech["guid"])
            categories[category].addChild(item)
            if tech.get("repeatable"):
                count = NoWheelSpinBox()
                count.setRange(1, 999)
                count.setValue(max(1, ctx.plan.tech_counts.get(tech["guid"], 1)))
                count.setSuffix("×")
                count.setToolTip(ctx.t("settings.timesResearchedTip"))
                count.valueChanged.connect(lambda _=0, i=item: i.setCheckState(0, Qt.CheckState.Checked))
                self.techs.setItemWidget(item, 1, centered(count))
                self.tech_counts[tech["guid"]] = count
        tl.addWidget(self.techs, 1)
        tabs.addTab(techs_page, ctx.t("settings.techs"))

        # religion
        religion = QWidget()
        rl = QFormLayout(religion)
        self.dominant = QComboBox()
        self.dominant.setIconSize(QSize(22, 22))
        self.dominant.addItem(ctx.t("islandEffects.noPatron"), None)
        for patron in sorted(ctx.data.patrons.values(), key=lambda p: p["order"]):
            self.dominant.addItem(icons.icon(patron.get("icon"), 22), ctx.i18n.loca(patron), patron["guid"])
        self.dominant.setCurrentIndex(max(0, self.dominant.findData(ctx.plan.dominant_patron)))
        self.dominant_info = label("", wrap=True)
        self.dominant.currentIndexChanged.connect(self._dominant_info)
        rl.addRow(ctx.t("settings.dominantPatron"), self.dominant)
        rl.addRow(self.dominant_info)
        threshold = ctx.data.religion_balancing.get("dominantPatronThreshold")
        rl.addRow(label(ctx.t("settings.dominantHint", threshold=fmt(threshold or 0, 0)), "dim", wrap=True))
        tabs.addTab(religion, ctx.t("settings.religion"))

        self.volcano = VolcanoPanel(ctx, icons)
        self.seasons = SeasonPanel(ctx, icons)

        # owned DLCs: content of the others is removed from the game data (applies on the next start); the DLC
        # mechanics (volcano: Prophecies of Ash, seasons: Dawn of the Delta) unfold below their DLC
        dlc_page = QWidget()
        dl = QVBoxLayout(dlc_page)
        self.dlc_boxes: dict[int, QCheckBox] = {}
        owned = ctx.settings.get("dlcs") or {}
        panels = {1: (self.volcano, "settings.volcano"), 3: (self.seasons, "settings.seasons")}
        for dlc in DLCS:
            box = QCheckBox(ctx.t(f"settings.dlc{dlc}"))
            box.setChecked(owned.get(str(dlc), True) is not False)
            box.setToolTip(ctx.t(f"settings.dlc{dlc}Tip"))
            dl.addWidget(box)
            dl.addWidget(label(ctx.t(f"settings.dlc{dlc}Tip"), "dim", wrap=True))
            if dlc in panels:
                panel, title = panels[dlc]
                toggle = QToolButton()
                toggle.setText(ctx.t(title))
                toggle.setCheckable(True)
                toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                toggle.setArrowType(Qt.ArrowType.RightArrow)
                # a framed, golden button: the DLC settings must not be overlooked
                toggle.setStyleSheet(
                    f"QToolButton {{ color: {theme.GOLD}; font-weight: bold; padding: 5px 14px; border: 1px solid {theme.GOLD};"
                    f" border-radius: 4px; background: {theme.BG_SECTION}; }}"
                    f" QToolButton:hover {{ background: {theme.BG_HOVER}; }}"
                    f" QToolButton:checked {{ background: {theme.BURGUNDY}; }}"
                )
                toggle.setMinimumWidth(320)
                toggle.setCursor(Qt.CursorShape.PointingHandCursor)
                panel.setVisible(False)
                toggle.toggled.connect(
                    lambda checked, p=panel, b=toggle: (
                        p.setVisible(checked),
                        b.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow),
                    )
                )
                dl.addWidget(toggle)
                dl.addWidget(panel)
            dl.addSpacing(10)
            self.dlc_boxes[dlc] = box
        dl.addWidget(label(ctx.t("settings.dlcRestart"), "dim", wrap=True))
        dl.addStretch(1)
        dlc_scroll = QScrollArea()
        dlc_scroll.setWidgetResizable(True)
        dlc_scroll.setWidget(dlc_page)
        tabs.addTab(dlc_scroll, ctx.t("settings.dlcs"))

        # the savegame import: tools, protected mode, autosaves
        from paxplanner.ui.savegame_import import SavegameSettingsPanel  # (it imports the context's dialogs indirectly)

        self.savegame = SavegameSettingsPanel(ctx)
        tabs.addTab(self.savegame, ctx.t("savegame.tab"))

        layout.addWidget(_buttons(self, ctx))
        self._dominant_info()

    def _row_height(self, lines: int) -> int:
        return max(36, self.techs.fontMetrics().lineSpacing() * lines + 10)

    def _option_text(self, category: str, option: dict[str, Any]) -> str:
        text = self.ctx.i18n.loca(option.get("loca")) if option.get("loca") else option["id"]
        values = option.get("values", {})
        if "ConsumptionFactor" in values:
            text += f" ({fmt(values['ConsumptionFactor'] * 100, 0)}%)"
        elif "RefillRatePercent" in values:
            text += f" ({fmt(values['RefillRatePercent'], 0)}%)"
        elif values.get("Products"):
            text += f" ({fmt(values['Products'][0].get('MaintenancePercentage', 100), 0)}%)"
        return text

    def _apply_preset(self, preset: dict[str, Any]) -> None:
        for category, combo in self.difficulty.items():
            choice = preset["choices"].get(category)
            if choice is not None:
                combo.setCurrentIndex(max(0, combo.findData(choice)))

    def _filter_techs(self, text: str) -> None:
        text = text.lower()
        for group in top_items(self.techs):
            for child in child_items(group):
                child.setHidden(bool(text) and text not in child.text(0).lower() and text not in child.text(2).lower())

    def _set_all_techs(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for group in top_items(self.techs):
            group.setCheckState(0, state)

    def _dominant_info(self) -> None:
        guid = self.dominant.currentData()
        patron = self.ctx.data.patrons.get(guid) if guid else None
        if not patron:
            self.dominant_info.setText("")
            return
        lines = []
        for entry in patron["dominantEffects"]:
            effect = self.ctx.data.effects.get(entry["effect"])
            title = self.ctx.i18n.loca(entry.get("title")) if entry.get("title") else self.ctx.name(entry["effect"])
            text = f"<b>{title}</b>"
            if entry.get("description"):
                text += f": {self.ctx.i18n.loca(entry['description'])}"
            details = "; ".join(effect_lines(self.ctx, effect["buffs"])) if effect else ""
            text += f"<br>{details}" if details else f" <i>({self.ctx.t('settings.noProductionEffect')})</i>"
            lines.append(text)
        self.dominant_info.setText("<br><br>".join(lines) or self.ctx.t("settings.noProductionEffect"))

    def apply(self) -> None:
        self.savegame.apply()
        plan = self.ctx.plan
        plan.difficulty = {category: combo.currentData() for category, combo in self.difficulty.items()}
        listed: set[int] = set()
        for group in top_items(self.techs):
            for child in child_items(group):
                guid = child.data(0, Qt.ItemDataRole.UserRole)
                if guid is not None:
                    listed.add(int(guid))
        # discoveries this list does not show (research planner, no production effect) stay researched
        techs: list[int] = [t for t in plan.techs if t not in listed]
        for group in top_items(self.techs):
            for child in child_items(group):
                guid = child.data(0, Qt.ItemDataRole.UserRole)
                if guid is not None and child.checkState(0) == Qt.CheckState.Checked:
                    techs.append(int(guid))
        plan.volcano = self.volcano.settings()
        plan.seasons = self.seasons.settings()
        plan.techs = techs
        counts = {guid: spin.value() for guid, spin in self.tech_counts.items() if guid in techs and spin.value() > 1}
        plan.tech_counts = {g: c for g, c in plan.tech_counts.items() if g not in self.tech_counts and g in techs} | counts
        self.volcano.apply_lode_tech(plan)
        plan.dominant_patron = self.dominant.currentData()
        owned = {str(dlc): box.isChecked() for dlc, box in self.dlc_boxes.items()}
        if owned != {str(d): (self.ctx.settings.get("dlcs") or {}).get(str(d), True) is not False for d in DLCS}:
            self.ctx.settings["dlcs"] = owned
            self.ctx.save_settings()
            QMessageBox.information(self, self.ctx.t("settings.dlcs"), self.ctx.t("settings.dlcRestart"))


def _real_icon(ctx: AppContext, *candidates: Any) -> Any:
    """First icon that is not a placeholder (the Dovecote has none in the game data: productivity symbol)."""
    for icon in candidates:
        if icon and "placeholder" not in str(icon):
            return icon
    return ctx.data.ui_icons.get("productivity")


def run_dialog(dialog: QDialog, on_accept: Callable[[], object]) -> bool:
    if dialog.exec() == QDialog.DialogCode.Accepted:
        on_accept()
        return True
    return False
