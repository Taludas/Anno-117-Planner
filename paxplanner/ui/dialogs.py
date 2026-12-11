"""Dialogs of the calculator: islands, needs, boosts, island effects and game settings."""

from __future__ import annotations

import html
from collections.abc import Callable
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
    QSplitter,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.i18n import sort_key
from paxplanner.model.gamedata import DLCS, Factory
from paxplanner.model.project import FactorySettings, IslandPlan, ItemSlot
from paxplanner.model.sandbox import BuildingSetups, Setup, is_real_item
from paxplanner.ui import theme
from paxplanner.ui.describe import TECH_KEYS, effect_lines, target_summary
from paxplanner.ui.island_items import IslandItemsPanel
from paxplanner.ui.item_card import ItemCard, item_pools
from paxplanner.ui.patron_view import PatronOverview
from paxplanner.ui.residence_options import AreaEffectsPanel, AreaGroup, area_groups, attribute_name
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
            residents=dict(original.residents),
        )
        # share (%) of the factory's buildings each item / effect reaches (a savegame import measures it)
        self.share_spins: dict[str, QDoubleSpinBox] = {}
        self.setWindowTitle(ctx.t("boost.title", factory=ctx.name(factory.guid)))
        self.resize(900, 760)
        outer = QVBoxLayout(self)

        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(icons.pixmap(factory.guid, 48))
        head.addWidget(icon)
        head.addWidget(label(ctx.name(factory.guid), "title"))
        head.addStretch(1)
        self.preview = label("", "subtitle")
        head.addWidget(self.preview)
        outer.addLayout(head)
        # productivity (items, modules, buildings in range) and the residents of the factory's buildings
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.tabs.addTab(page, ctx.t("boost.tabProductivity"))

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

        # the items whose effect changes production (productivity, extra goods, inputs, workforce, maintenance), as in
        # the Item Inspector; the ticked ones first
        selected = {s.item: s for s in self.settings.items}
        pools = item_pools(ctx, self)
        candidates = []
        for i in ctx.data.items.values():
            if factory.guid not in i["effect"]["targets"] or not is_real_item(i):
                continue
            normal = effect_lines(ctx, i["effect"]["buffs"], production_only=True)
            boosted = effect_lines(ctx, (i.get("boost") or {}).get("buffs") or [], production_only=True)
            if normal or boosted or i["guid"] in selected:
                candidates.append(i)
        collate = sort_key(ctx.i18n.language)
        candidates.sort(key=lambda i: (i["guid"] not in selected, collate(ctx.i18n.loca(i))))
        body = QWidget()
        body.setObjectName("clear")
        cards = QVBoxLayout(body)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(6)
        self._item_cards: dict[int, ItemCard] = {}
        for item in candidates:
            guid = item["guid"]
            slot = selected.get(guid)
            card = ItemCard(
                ctx,
                guid,
                pools,
                use=slot is not None,
                boosted=bool(slot and slot.boosted) if (item.get("boost") or {}).get("buffs") else None,
                controls=[label(ctx.t("boost.share")), self._share_spin(f"item:{guid}")],
                parts=("effect", "boost"),
            )
            card.changed.connect(self._changed)
            cards.addWidget(card)
            self._item_cards[guid] = card
        cards.addStretch(1)
        self.items = QScrollArea()
        self.items.setWidgetResizable(True)
        self.items.setWidget(body)
        self.items.setMinimumHeight(240)  # at least one and a half item cards
        # the item list, the heroic effects and the active effects share the height; the list gets most of it, the
        # handles between them move
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.items)
        layout.addWidget(splitter, 1)

        # heroic (island-wide) effects of items that reach this building - also those whose regular effect does not
        self.heroic: dict[int, ItemCard] = {}
        placed = self._placed_heroic_effects()
        heroic_cards: list[tuple[str, ItemCard]] = []
        for item in ctx.data.items.values():
            heroic = item.get("heroicEffect") or {}
            if not heroic.get("buffs") or factory.guid not in heroic.get("targets", []) or not is_real_item(item):
                continue
            lines = effect_lines(ctx, heroic["buffs"], production_only=True)
            if not lines or heroic["guid"] in self.heroic:
                continue
            if heroic["guid"] in placed:
                # the item already sits in another building of the island: its heroic effect counts anyway
                note = html.escape(ctx.t("boost.heroicPlaced", building=ctx.name(placed[heroic["guid"]])))
                card = ItemCard(ctx, item["guid"], pools, use=True, parts=("heroic",), note=note)
                if card.use_box is not None:
                    card.use_box.setEnabled(False)
            else:
                card = ItemCard(ctx, item["guid"], pools, use=heroic["guid"] in island.island_effects, parts=("heroic",))
                if card.use_box is not None:
                    card.use_box.setToolTip(ctx.t("boost.heroicTip"))
                card.changed.connect(self._changed)
            self.heroic[heroic["guid"]] = card
            heroic_cards.append((ctx.i18n.loca(item), card))
        sizes = [560]
        if heroic_cards:
            section = QWidget()
            section_column = QVBoxLayout(section)
            section_column.setContentsMargins(0, 4, 0, 0)
            section_column.addWidget(label(ctx.t("boost.heroicReaching"), "section"))
            holder = QWidget()
            holder.setObjectName("clear")
            column = QVBoxLayout(holder)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(6)
            for _, card in sorted(heroic_cards, key=lambda r: collate(r[0])):
                column.addWidget(card)
            column.addStretch(1)
            heroic_scroll = QScrollArea()
            heroic_scroll.setWidgetResizable(True)
            heroic_scroll.setWidget(holder)
            heroic_scroll.setMinimumHeight(60)
            section_column.addWidget(heroic_scroll, 1)
            splitter.addWidget(section)
            sizes.append(130)

        section = QWidget()
        section_column = QVBoxLayout(section)
        section_column.setContentsMargins(0, 4, 0, 0)
        section_column.addWidget(label(ctx.t("boost.active"), "section"))
        self.active = label("", wrap=True)
        self.active.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.active)
        scroll.setMinimumHeight(60)
        section_column.addWidget(scroll, 1)
        splitter.addWidget(section)
        sizes.append(120)
        splitter.setSizes(sizes)
        for index in range(len(sizes)):
            splitter.setStretchFactor(index, 4 if index == 0 else 1)
        self.residents: AreaEffectsPanel | None = None
        self._residents_tab(icons)
        outer.addWidget(_buttons(self, ctx))
        self._changed()

    def _residents_tab(self, icons: Icons) -> None:
        """What reaches the factory's buildings with attributes (residents of its tier, happiness, health, prestige,
        ...): public buildings and area effects, each with the share of the buildings in its range, as for a tier's
        residences."""
        ctx, factory, island = self.ctx, self.factory, self.island
        tier = factory.raw.get("populationLevel")
        engine = ctx.engine()
        sources = {guid: (attributes, available) for guid, attributes, available in engine.area_sources(island, factory.guid)}
        if not sources:
            return
        region = ctx.data.session_region(island.session) or ""
        chosen = self.settings.residents
        services = {s["guid"] for s in ctx.data.infrastructure.get("publicServices", [])}
        groups: list[AreaGroup] = []
        for group in area_groups(
            ctx, {"guid": factory.guid, "needs": []}, region, set(engine.available_residence_effects(island)), set(chosen), items=True
        ):
            effects = [e for e in group.effects if e in sources]
            if not effects:
                continue
            group.effects = effects
            group.available = any(sources[e][1] or e in chosen for e in effects)
            groups.append(group)
        for service in ctx.data.infrastructure.get("publicServices", []):
            if service["guid"] in sources:
                lines: list[tuple[str, bool | None]] = [
                    (f"{ctx.t('game.residents') if a == 'Population' else attribute_name(ctx, a)} {fmt(v, 1, sign=True)}", v > 0)
                    for a, v in sources[service["guid"]][0].items()
                ]
                groups.append(AreaGroup(ctx.i18n.loca(service), service["guid"], [], lines, True, "public", [service["guid"]]))
        groups.sort(key=lambda g: g.name)
        page = QWidget()
        column = QVBoxLayout(page)
        self.residents_summary = label("", "subtitle", wrap=True)
        column.addWidget(self.residents_summary)
        measured = island.building_inhabitants.get(factory.guid)
        if measured is not None and tier is not None:
            note = ctx.t("boost.residentsMeasured", residents=fmt(measured, 1), tier=ctx.name(tier))
            column.addWidget(label(note, "positive", wrap=True))
        self.residents = AreaEffectsPanel(
            ctx,
            icons,
            groups,
            [g for g in chosen if g not in services],
            [g for g in chosen if g in services],
            shares=chosen,
            hint=ctx.t("boost.residentsHint", tier=ctx.name(tier) if tier is not None else "–"),
        )
        self.residents.changed.connect(self._residents_changed)
        column.addWidget(self.residents, 1)
        self.tabs.addTab(page, icons.icon(tier if tier is not None else factory.guid, 20), ctx.t("boost.tabResidents"))
        self._residents_changed()

    def _residents_changed(self) -> None:
        if self.residents is None:
            return
        self.settings.residents = self.residents.shares()
        if self.factory.raw.get("populationLevel") is None:
            self.residents_summary.setVisible(False)
            return
        engine = self.ctx.engine()
        saved = self.island.factories.get(self.factory.guid)
        self.island.factories[self.factory.guid] = self.settings
        try:
            per_building = sum(value * share for _, value, share in engine.factory_residents(self.island, self.factory.guid))
        finally:
            if saved is None:
                self.island.factories.pop(self.factory.guid, None)
            else:
                self.island.factories[self.factory.guid] = saved
        own = (self.factory.raw.get("attributes") or {}).get("Population", 0.0)
        tier = self.factory.raw.get("populationLevel")
        self.residents_summary.setText(
            self.ctx.t("boost.residentsPerBuilding", residents=fmt(own + per_building, 2), tier=self.ctx.name(tier))
        )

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
        """The island's effects with the heroic effects as chosen in this dialog (those placed elsewhere count anyway)."""
        chosen = [g for g, card in self.heroic.items() if card.use_box is not None and card.use_box.isEnabled() and card.used]
        return [e for e in self.island.island_effects if e not in self.heroic] + chosen

    def _apply_preset(self, index: int) -> None:
        """A Workshop setup: its items (and nothing else ticked), its aqueduct, module and buildings in range."""
        if index <= 0 or index > len(self._preset_setups):
            return
        setup, setups = self._preset_setups[index - 1][1], workshop_setups(self.ctx, self.factory.guid)
        wanted = {slot.item: slot.boosted for slot in setup.items}
        for guid, card in self._item_cards.items():
            card.blockSignals(True)
            card.set_state(use=guid in wanted, boosted=bool(wanted.get(guid)))
            card.blockSignals(False)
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
        for card in self._item_cards.values():
            card.setHidden(not card.matches(text.strip()))

    def _collect(self) -> None:
        self.settings.aqueduct = self.aqueduct.isChecked()
        self.settings.silo = self.silo.isChecked()
        self.settings.manual_productivity = self.manual.value()
        others = [e for e in self.settings.effects if e not in self.area]
        self.settings.effects = others + [guid for guid, box in self.area.items() if box.isChecked()]
        self.settings.building_effects = [guid for guid, check in self.buildings.items() if check.isChecked()]
        self.settings.items = [ItemSlot(guid, card.boosted) for guid, card in self._item_cards.items() if card.used]
        others = {k: v for k, v in self.settings.shares.items() if k not in self.share_spins}
        self.settings.shares = others | {k: spin.value() for k, spin in self.share_spins.items() if spin.value() < 100.0}
        if getattr(self, "residents", None) is not None:
            self.settings.residents = self.residents.shares()  # type: ignore[union-attr]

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
        if not (s.items or s.aqueduct or s.silo or s.manual_productivity or s.effects or s.building_effects or s.residents):
            self.island.factories.pop(self.factory.guid, None)
        else:
            self.island.factories[self.factory.guid] = s


class IslandEffectsDialog(QDialog):
    """Patron + devotion, heroic island-wide effects and festivals for one island."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        island: IslandPlan,
        parent: QWidget | None = None,
        show_patron: bool = True,
        items: bool = True,
    ):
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
        # the island's Belief as the plan computes it: the devotion rises to it over time (game text), so it shows which
        # milestones the island reaches, the restored Pyramid's island-wide Belief included
        self.belief: float | None = None
        self.belief_note = ""
        result = ctx.results().get(island.id) if show_patron and island in ctx.plan.islands else None
        if result is not None:
            self.belief = result.attributes.get("Belief", 0.0)
            self.belief_note = ", ".join(
                ctx.t("patron.beliefFrom", source=ctx.name(effect), value=fmt(values["Belief"], 0, sign=True))
                for effect, values in result.area_attributes.items()
                if values.get("Belief")
            )
        self.use_belief = QPushButton(ctx.t("patron.useBelief"))
        self.use_belief.setToolTip(ctx.t("patron.useBeliefTip"))
        self.use_belief.setVisible(self.belief is not None)
        self.use_belief.clicked.connect(lambda: self.devotion.setValue(max(0.0, round(self.belief or 0.0))))
        self.patron_info = PatronOverview(ctx)
        pl.addWidget(label(ctx.t("islandEffects.patron")), 0, 0)
        pl.addWidget(self.patron, 0, 1)
        pl.addWidget(label(ctx.t("islandEffects.devotion")), 0, 2)
        pl.addWidget(self.devotion, 0, 3)
        pl.addWidget(self.use_belief, 0, 4)
        pl.addWidget(self.patron_info, 1, 0, 1, 5)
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
        self.patron.currentIndexChanged.connect(self._patron_info)
        self.devotion.valueChanged.connect(self._patron_info)
        layout.addWidget(patron_box)
        patron_box.setVisible(show_patron)

        self.search = QLineEdit()
        self.search.setPlaceholderText(ctx.t("islandEffects.searchFestivals"))
        tabs = QTabWidget()
        self.festivals = self._effect_tree(icons, self._festival_effects(), set(island.island_effects))
        festival_page = QWidget()
        fl = QVBoxLayout(festival_page)
        fl.setContentsMargins(0, 4, 0, 0)
        fl.addWidget(self.search)
        fl.addWidget(self.festivals, 1)
        tabs.addTab(festival_page, ctx.t("islandEffects.festivals"))
        # the island's items (villa / officium, heroic effects) as cards; the calculator has them in their own window
        self.items_panel: IslandItemsPanel | None = None
        if items:
            self.items_panel = IslandItemsPanel(ctx, icons, island)
            tabs.addTab(self.items_panel, ctx.t("islandEffects.items"))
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
        for row in top_items(self.festivals):
            row.setHidden(bool(text) and all(text not in row.text(c).lower() for c in range(3)))

    def _patron_info(self) -> None:
        guid = self.patron.currentData()
        self.patron_info.show_patron(
            self.ctx.data.patrons.get(guid) if guid else None, self.devotion.value(), self.island, self.belief, self.belief_note
        )

    def apply(self) -> None:
        if self.show_patron:
            self.island.patron = self.patron.currentData()
            self.island.devotion = self.devotion.value()
        if self.island_size.count():
            self.island.island_size = self.island_size.currentData()
        # the festivals ticked here; the other island effects (heroic) stay or come from the items tab
        festivals = {int(row.data(0, Qt.ItemDataRole.UserRole)) for row in top_items(self.festivals)}
        effects = [e for e in self.island.island_effects if e not in festivals]
        effects += [
            int(row.data(0, Qt.ItemDataRole.UserRole)) for row in top_items(self.festivals) if row.checkState(0) == Qt.CheckState.Checked
        ]
        self.island.island_effects = effects
        if self.items_panel is not None:
            self.items_panel.apply()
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
        # finished sector projects (restored Pyramid): island-wide Belief in every region, kept as empire effects
        self.projects: dict[int, tuple[QCheckBox, list[int]]] = {}
        for project in ctx.data.sector_projects:
            effects = [e for e, entry in ctx.data.project_area_effects.items() if entry["project"] == project["guid"]]
            if not effects:
                continue
            name = ctx.i18n.loca(project.get("project")) if project.get("project") else ctx.i18n.loca(project)
            box = QCheckBox(ctx.t("settings.projectFinished", project=name))
            box.setChecked(any(e in ctx.plan.global_effects for e in effects))
            rl.addRow(box)
            rl.addRow(label(project_effects_text(ctx, effects), "dim", wrap=True))
            self.projects[project["guid"]] = (box, effects)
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
        for box, effects in self.projects.values():
            plan.global_effects = [e for e in plan.global_effects if e not in effects] + (effects if box.isChecked() else [])
        owned = {str(dlc): box.isChecked() for dlc, box in self.dlc_boxes.items()}
        if owned != {str(d): (self.ctx.settings.get("dlcs") or {}).get(str(d), True) is not False for d in DLCS}:
            self.ctx.settings["dlcs"] = owned
            self.ctx.save_settings()
            QMessageBox.information(self, self.ctx.t("settings.dlcs"), self.ctx.t("settings.dlcRestart"))


def region_name(ctx: AppContext, region: str) -> str:
    """The province's name of a region id ("Egyptian" -> Aegyptus)."""
    session = next((s for s in ctx.data.sessions.values() if s.get("regionId") == region and not s.get("isMeta")), None)
    return ctx.i18n.loca(session) if session else region


def project_effects_text(ctx: AppContext, effects: list[int]) -> str:
    """What a finished sector project gives each region: "Restored Pyramid: Belief +1,500 on every island in Aegyptus,
    ..." and that the devotion of an island rises to its Belief."""
    parts = []
    for effect in effects:
        entry = ctx.data.project_area_effects[effect]
        values = ", ".join(f"{attribute_name(ctx, a)} {fmt(v, 0, sign=True)}" for a, v in entry["attributes"].items())
        parts.append(ctx.t("settings.projectRegion", values=values, region=region_name(ctx, entry["region"])))
    title = ctx.name(effects[0]) if effects else ""
    return f"<b>{title}</b>: " + "; ".join(parts) + "<br>" + ctx.t("settings.projectHint")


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
