"""Workshop: production chain ratios, production sandbox, tiles per product / public building and NPC trade."""

from __future__ import annotations

import copy
import html
import math
import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from itertools import combinations, pairwise
from typing import Any, ClassVar

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.best_boosts import BestContext
from paxplanner.model.engine import Boost, ChainNode, Engine
from paxplanner.model.gamedata import MONEY, Factory
from paxplanner.model.land_value import (
    Balanced,
    CheapestChain,
    LandValue,
    Reference,
    ResidentItems,
    break_even,
    default_disabled,
    house_residents,
    input_swaps,
    on_slot,
    reference,
    resident_items,
)
from paxplanner.model.land_value import balanced as balanced_of
from paxplanner.model.passive_trade import GoodEstimate, estimate, round_minutes, visit_minutes
from paxplanner.model.project import EVERYTHING, GOVERNOR_PREFIX, GovernorSource, IslandPlan, PassiveTrade, Plan, ShipTemplate
from paxplanner.ui import theme
from paxplanner.ui.chain_diagram import ChainDiagram
from paxplanner.ui.describe import effect_lines
from paxplanner.ui.dialogs import FactoryBoostDialog, run_dialog
from paxplanner.ui.item_card import ItemCard, item_pools
from paxplanner.ui.public_view import PublicBuildingsView
from paxplanner.ui.research_view import ResearchView
from paxplanner.ui.residence_options import NeedsPickDialog
from paxplanner.ui.routes_view import FleetPage
from paxplanner.ui.sandbox_view import ProductionSandbox
from paxplanner.ui.widgets import (
    Icons,
    Panel,
    RefreshWhenShown,
    StickyToolTips,
    TabStrip,
    clear_layout,
    fmt,
    icon_html,
    label,
    remember_splitter,
    research_button,
)


class SortableItem(QTableWidgetItem):
    def __lt__(self, other: QTableWidgetItem) -> bool:  # type: ignore[override]
        a, b = self.data(Qt.ItemDataRole.UserRole), other.data(Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        # (calling QTableWidgetItem.__lt__ from a Python subclass can crash PySide; compare the texts ourselves)
        return self.text().lower() < other.text().lower()


def _sortable(value: float, decimals: int = 2, color: str | None = None) -> SortableItem:
    item = SortableItem(fmt(value, decimals))
    item.setData(Qt.ItemDataRole.UserRole, float(value))
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    if color:
        item.setForeground(QColor(color))
    return item


def _text_item(text: str, icon: Any = None, sort_key: float | None = None) -> SortableItem:
    item = SortableItem(text)
    if icon is not None:
        item.setIcon(icon)
    if sort_key is not None:
        item.setData(Qt.ItemDataRole.UserRole, float(sort_key))
    return item


def setup_table(table: QTableWidget, sortable: bool = True) -> None:
    """Plain read-only table: no bold header highlighting, click on a header sorts."""
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
    table.setSortingEnabled(sortable)


def fit_table_height(table: QTableWidget) -> None:
    """Show all rows without a scroll bar."""
    height = table.horizontalHeader().height() + 4
    for row in range(table.rowCount()):
        height += table.rowHeight(row)
    table.setFixedHeight(height)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


def session_for_region(ctx: AppContext, region: str) -> int:
    for session in ctx.data.playable_sessions():
        if session.get("regionId") == region:
            return session["guid"]
    return next(iter(ctx.data.sessions))


def region_combo(ctx: AppContext, icons: Icons) -> QComboBox:
    combo = QComboBox()
    combo.setIconSize(QSize(20, 20))
    for region in ctx.data.regions.values():
        if region.get("id") and ctx.data.levels_for_region(region["id"]):
            combo.addItem(icons.icon(region.get("icon"), 20), ctx.i18n.loca(region), region["id"])
    return combo


# ---------------------------------------------------------------------- tiles


@dataclass
class TileStats:
    tiles: float  # per t/min incl. modules, free area, warehouse share and streets
    building: float
    modules: float
    area: float
    warehouse: float
    production_buildings: float
    workforce: dict[int, float]
    money: float


def residence_tiles(ctx: AppContext, level: int) -> float:
    """Tiles of one residence of the tier with its street share: blocks of 2 rows of houses (the block length of the
    public building calculator)."""
    residence = ctx.data.residence_by_level.get(level) or {}
    footprint = ctx.data.buildings.get(residence.get("guid") or -1, {})
    w, h = footprint.get("width") or 3, footprint.get("height") or 3
    block = int(ctx.settings.get("block_length", 7))
    return (block * w + 1) * (2 * h + 1) / (2 * block)


def _tile_settings(ctx: AppContext) -> tuple[int, float, float]:
    """Production buildings per warehouse, the street factor and the tiles of one warehouse."""
    fpw = max(1, int(ctx.settings.get("factories_per_warehouse", 6)))
    overhead = 1.0 + float(ctx.settings.get("street_overhead", 15)) / 100.0
    warehouse = next((w for w in ctx.data.infrastructure["warehouses"] if w.get("width")), None)
    return fpw, overhead, float(warehouse["width"] * warehouse["height"]) if warehouse else 36.0


def _sum_tiles(ctx: AppContext, engine: Engine, nodes: Iterable[ChainNode], rounded: bool = False) -> TileStats:
    fpw, overhead, warehouse_tiles = _tile_settings(ctx)
    stats = TileStats(0, 0, 0, 0, 0, 0, {}, 0)
    for n in nodes:
        if n.factory is None or n.buildings <= 0:
            continue
        count = math.ceil(n.buildings - 1e-6) if rounded else n.buildings
        parts = engine.factory_tiles(n.factory, n.boost)
        stats.building += parts["building"] * count
        stats.modules += parts["modules"] * count
        stats.area += parts["area"] * count
        stats.production_buildings += count
        if n.workforce is not None:
            stats.workforce[n.workforce] = stats.workforce.get(n.workforce, 0.0) + n.workforce_amount
        if n.boost:
            stats.money += n.buildings * engine.money_per_building(n.factory, n.boost)
    stats.warehouse = stats.production_buildings * warehouse_tiles / fpw
    stats.tiles = (stats.building + stats.warehouse) * overhead + stats.modules + stats.area
    return stats


def chain_tiles(ctx: AppContext, engine: Engine, node: ChainNode, rounded: bool = False) -> TileStats:
    """Tiles of the whole chain; ``rounded``: whole buildings (as built) instead of the exact ratio."""
    return _sum_tiles(ctx, engine, node.walk(), rounded)


def tiles_by_region(
    ctx: AppContext, engine: Engine, node: ChainNode, region: str, rounded: bool = False, houses_land: bool = False
) -> dict[str, float]:
    """Tiles of the chain per region its buildings stand in (``region``: of buildings without their own);
    ``houses_land``: only buildings on land where houses could stand (no mines, no river slots)."""
    groups: dict[str, list[ChainNode]] = {}
    for n in node.walk():
        if n.factory is not None and n.buildings > 0 and not (houses_land and on_slot(ctx.data, n.factory.guid)):
            groups.setdefault(n.region or region, []).append(n)
    return {where: _sum_tiles(ctx, engine, nodes, rounded).tiles for where, nodes in groups.items()}


def building_tiles(ctx: AppContext, engine: Engine, factory: Factory, boost: Boost) -> float:
    """Tiles of one production building with its warehouse share and streets (as ``chain_tiles`` counts them)."""
    fpw, overhead, warehouse_tiles = _tile_settings(ctx)
    parts = engine.factory_tiles(factory, boost)
    return (parts["building"] + warehouse_tiles / fpw) * overhead + parts["modules"] + parts["area"]


# ---------------------------------------------------------------------- chain view


class ChainView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.product: int | None = None
        # per boost choice and region: the island of the chains, with what is changed here
        self.scratch: dict[tuple[str, str], IslandPlan] = {}
        self.sandbox: ProductionSandbox | None = None
        self._boosts: dict[int, Boost] | None = None  # sandbox favourites: replace the island's boosts
        self.limits: dict[int, int] = {}  # product -> chosen limiting building
        self._supply_chain: tuple[ChainNode, Engine] | None = None

        root = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        self.region = region_combo(ctx, icons)
        self.region.currentIndexChanged.connect(self._fill_products)
        ll.addWidget(self.region)
        self.search = QLineEdit()
        self.search.textChanged.connect(self._filter)
        ll.addWidget(self.search)
        self.show_all = QCheckBox()
        self.show_all.toggled.connect(self._fill_products)
        ll.addWidget(self.show_all)
        self.products = QListWidget()
        self.products.setIconSize(QSize(28, 28))
        self.products.currentItemChanged.connect(self._product_selected)
        ll.addWidget(self.products, 1)
        splitter.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        head = QHBoxLayout()
        self.icon = QLabel()
        self.title = label("", "title")
        head.addWidget(self.icon)
        head.addWidget(self.title)
        head.addStretch(1)
        rl.addLayout(head)

        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.amount = QDoubleSpinBox()
        self.amount.setRange(0.01, 10000)
        self.amount.setDecimals(2)
        self.amount.setValue(1)
        self.amount.valueChanged.connect(self.refresh)
        # which boosts the chains use: as in Tiles per product
        self.boosts_label = QLabel()
        self.boosts = QComboBox()
        self.boosts.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.boosts.currentIndexChanged.connect(self._boosts_changed)
        self.ratio_button = QPushButton()
        self.ratio_button.clicked.connect(self._apply_ideal_ratio)

        self.reset_button = QPushButton()
        self.reset_button.clicked.connect(self._reset_boosts)
        # third amount mode: number of buildings of the chosen step (the others are recalibrated to it)
        self.step_label = QLabel()
        self.limit_combo = QComboBox()
        self.limit_combo.setIconSize(QSize(20, 20))
        # building names like "Sandal Maker" in full
        self.limit_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.limit_combo.currentIndexChanged.connect(self._limit_changed)
        for w in (self.mode, self.amount, self.step_label, self.limit_combo, self.ratio_button, self.boosts_label, self.boosts):
            controls.addWidget(w)
        controls.addWidget(research_button(ctx))
        controls.addStretch(1)
        controls.addWidget(self.reset_button)
        rl.addLayout(controls)
        self.ratio_label = label("", "dim", wrap=True)
        rl.addWidget(self.ratio_label)

        vertical = QSplitter(Qt.Orientation.Vertical)
        self.diagram = ChainDiagram(icons, self._step_name, deposit_products=ctx.data.deposit_products)
        self.diagram.productivityChanged.connect(self._diagram_productivity)
        self.diagram.endBuildingsChanged.connect(self._diagram_end_buildings)
        # clicking a building tile opens its productivity dialog (like the button in the table)
        self.diagram.factoryClicked.connect(self._diagram_clicked)
        vertical.addWidget(self.diagram)
        table = QWidget()
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(9)
        self.tree.setIconSize(QSize(28, 28))
        self.tree.setAlternatingRowColors(True)
        header = self.tree.header()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 90), (2, 100), (3, 80), (4, 150), (5, 150), (6, 110), (7, 110)):
            self.tree.setColumnWidth(col, width)
        header.setStretchLastSection(False)
        self.tree.setColumnWidth(8, 250)
        header.moveSection(header.visualIndex(8), 1)
        tl.addWidget(self.tree, 1)
        # how many residences one building of the limiting step (e.g. a river slot) supplies
        self.limit_label = label("", "subtitle")
        supply_head = QHBoxLayout()
        supply_head.addWidget(self.limit_label)
        supply_head.addStretch(1)
        # the actual chain above (its buildings rounded up) instead of one building of the chosen step
        self.whole_chain = QPushButton()
        self.whole_chain.setCheckable(True)
        self.whole_chain.setCursor(Qt.CursorShape.PointingHandCursor)
        self.whole_chain.toggled.connect(lambda _=False: self._update_supply())
        supply_head.addWidget(self.whole_chain)
        tl.addLayout(supply_head)
        self.supply = label("", wrap=True)
        tl.addWidget(self.supply)
        # per tier consuming the good: raw / effective consumption, residences per building and per t/min
        self.needs_table = QTableWidget(0, 7)
        self.needs_table.setIconSize(QSize(22, 22))
        setup_table(self.needs_table, sortable=False)
        tl.addWidget(self.needs_table)
        self.others = label("", wrap=True)
        tl.addWidget(self.others)
        vertical.addWidget(table)
        vertical.setSizes([420, 320])
        rl.addWidget(vertical, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        remember_splitter(self.ctx, splitter, "hub", [300, 1200])

        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(RefreshWhenShown(self, self._plan_changed).changed)
        self.retranslate()

    def set_sandbox(self, sandbox: ProductionSandbox) -> None:
        self.sandbox = sandbox
        sandbox.changed_signal.connect(self._sandbox_changed)
        if self.boosts.currentData() == "sandbox":
            self.refresh()

    def _fill_boosts(self) -> None:
        t = self.ctx.t
        current = self.boosts.currentData() or self.ctx.settings.get("chains_boosts", "plan")
        self.boosts.blockSignals(True)
        self.boosts.clear()
        self.boosts.addItem(t("hub.tilesBoostsNone"), "none")
        self.boosts.addItem(t("hub.tilesBoostsPlan"), "plan")
        self.boosts.addItem(t("hub.tilesBoostsSandbox"), "sandbox")
        for island in self.ctx.plan.islands:
            self.boosts.addItem(t("hub.tilesBoostsIsland", island=island.name), f"island:{island.id}")
        self.boosts.setCurrentIndex(max(0, self.boosts.findData(current)))
        self.boosts.setToolTip(t("hub.tilesBoostsTip"))
        self.boosts.blockSignals(False)

    def _boosts_changed(self) -> None:
        self.ctx.settings["chains_boosts"] = self.boosts.currentData()
        self.ctx.save_settings()
        self.refresh()

    def _plan_changed(self) -> None:
        """The copies of the plan's islands are out of date (what was changed on them here starts over)."""
        self.scratch = {key: island for key, island in self.scratch.items() if not key[0].startswith("island:")}
        self._fill_boosts()
        self.refresh()

    def _sandbox_changed(self) -> None:
        self.scratch = {key: island for key, island in self.scratch.items() if key[0] != "sandbox"}
        if self.boosts.currentData() == "sandbox":
            self.refresh()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.search.setPlaceholderText(t("hub.searchProduct"))
        self.show_all.setText(t("hub.showIntermediate"))
        self.whole_chain.setText(t("hub.useWholeChain"))
        self.whole_chain.setToolTip(t("hub.useWholeChainTip"))
        mode = self.mode.currentIndex()
        self.mode.blockSignals(True)
        self.mode.clear()
        self.mode.addItems([t("hub.endBuildings"), t("calc.tonsPerMinute"), t("hub.stepBuildings")])
        self.mode.setCurrentIndex(max(0, mode))
        self.mode.blockSignals(False)
        self.boosts_label.setText(t("hub.tilesBoosts"))
        self._fill_boosts()
        self.ratio_button.setText(t("hub.idealRatio"))
        self.step_label.setText(t("hub.step"))
        self.limit_combo.setToolTip(t("hub.stepTip"))
        self.reset_button.setText(t("hub.resetBoosts"))

        self.tree.setHeaderLabels(
            [
                t("game.productionChain"),
                t("calc.tonsPerMinute"),
                t("game.buildings"),
                t("hub.built"),
                t("game.productivity"),
                t("game.workforce"),
                t("game.tiles"),
                t("calc.maintenance"),
                t("calc.producer"),
            ]
        )
        self._fill_products()

    @property
    def region_id(self) -> str:
        return self.region.currentData() or "Roman"

    def island(self) -> IslandPlan:
        region = self.region_id
        key = (self._boost_mode(), region)
        if key not in self.scratch:
            self.scratch[key] = self._new_island(key[0], region)
        return self.scratch[key]

    def _boost_mode(self) -> str:
        mode = self.boosts.currentData() or "plan"
        return "plan" if mode == "sandbox" and self.sandbox is None else mode

    def _new_island(self, mode: str, region: str) -> IslandPlan:
        """A copy of the chosen boosts' island: what is changed in the chains stays here."""
        if mode == "sandbox" and self.sandbox is not None:
            island = copy.deepcopy(self.sandbox.state.island(region))
            island.factories.clear()  # the favourites come on top of this island
            return island
        chosen = self.ctx.plan.island(mode.split(":", 1)[1]) if mode.startswith("island:") else None
        if chosen is not None and self.ctx.data.session_region(chosen.session) == region:
            # every good produced there (imports chosen in the calculator would drop steps)
            return copy.deepcopy(replace(chosen, producers={k: v for k, v in chosen.producers.items() if v}))
        return IslandPlan(name="hub", session=session_for_region(self.ctx, region))

    def engine(self) -> Engine:
        mode = self._boost_mode()
        self._boosts = None
        if mode == "sandbox" and self.sandbox is not None:
            state = self.sandbox.state
            engine = state.engine(self.ctx.plan)
            engine.foreign_producers = True
            edited = self.island().factories  # a building changed here keeps that
            favourites = state.favourite_boosts(engine, self.region_id, self.ctx.plan)
            self._boosts = {guid: boost for guid, boost in favourites.items() if guid not in edited}
            return engine
        plan = self.ctx.plan if mode != "none" else Plan(difficulty=dict(self.ctx.plan.difficulty))
        return Engine(self.ctx.data, plan, foreign_producers=True)  # compare producers of all regions

    def _boost_of(self, engine: Engine, factory: Factory) -> Boost:
        return (self._boosts or {}).get(factory.guid) or engine.boost(self.island(), factory)

    def _is_end_product(self, product: int) -> bool:
        data = self.ctx.data
        return product in data.need_products or product in data.construction_materials or product not in data.input_products

    def _has_inputs(self, product: int, region: str) -> bool:
        """Chains with more than one step (farms, mines, ... alone are not listed as intermediate goods)."""
        return any(f.inputs for f in self.ctx.data.producers.get(product, []) if region in f.regions)

    def _fill_products(self) -> None:
        region = self.region_id
        current = self.product
        self.products.blockSignals(True)
        self.products.clear()
        products = sorted(
            {
                p
                for p, factories in self.ctx.data.producers.items()
                if any(region in f.regions for f in factories)
                and p in self.ctx.data.products
                and (self._is_end_product(p) or (self.show_all.isChecked() and self._has_inputs(p, region)))
            },
            key=lambda p: self.ctx.data.product_order(p),
        )
        for product in products:
            item = QListWidgetItem(self.icons.icon(product, 28), self.ctx.name(product))
            item.setData(Qt.ItemDataRole.UserRole, product)
            self.products.addItem(item)
            if product == current:
                self.products.setCurrentItem(item)
        self.products.blockSignals(False)
        self._filter(self.search.text())
        if self.products.currentItem() is None and self.products.count():
            self.products.setCurrentRow(0)
        else:
            self.refresh()

    def _filter(self, text: str) -> None:
        text = text.lower()
        for i in range(self.products.count()):
            item = self.products.item(i)
            item.setHidden(bool(text) and text not in item.text().lower())

    def _product_selected(self, item: QListWidgetItem | None, _prev: Any = None) -> None:
        if item is None:
            return
        self.product = item.data(Qt.ItemDataRole.UserRole)
        self.refresh()

    def _step_name(self, product: int, factory: int | None) -> str:
        if factory:
            return f"{self.ctx.name(product)} · {self.ctx.name(factory)}"
        if product in self.ctx.data.deposit_products:  # obsidian: by-product of quarries and mines (volcano)
            return f"{self.ctx.name(product)} · {self.ctx.t('calc.deposit')}"
        return f"{self.ctx.name(product)} · {self.ctx.t('calc.import')}"

    def _mode_changed(self, index: int) -> None:
        if index == 2 and self._supply_chain is not None and self.limit_combo.currentData() is not None:
            current = self._supply_chain[0].buildings_of(self.limit_combo.currentData())
            self.amount.blockSignals(True)
            self.amount.setValue(max(1.0, round(current)))
            self.amount.blockSignals(False)
        self.refresh()

    def _default_step(self, chain: ChainNode) -> int | None:
        """The slot bound step (river, mine, ...) of a chain, else its end building."""
        factories = [n.factory for n in chain.walk() if n.factory is not None]
        return next((f.guid for f in factories if f.raw.get("slotType")), factories[0].guid if factories else None)

    def _target_amount(self, engine: Engine) -> float:
        if self.product is None:
            return 0.0
        if self.mode.currentIndex() == 1:
            return self.amount.value()
        if self.mode.currentIndex() == 2:
            # n buildings of the chosen step at their productivity: the end output they can feed
            probe = engine.chain(self.island(), self.product, 1.0, self.region_id, self._boosts)
            step = self.limits.get(self.product) or self._default_step(probe)
            per_building = probe.output_per_building(step) if step is not None else 0.0
            if per_building > 0:
                return self.amount.value() * per_building
        factory = engine.chosen_factory(self.island(), self.product, self.region_id)
        if factory is None:
            return self.amount.value()
        boost = self._boost_of(engine, factory)
        return self.amount.value() * factory.per_minute * boost.factor * (1.0 + boost.extra_same)

    def ideal_ratio(self, engine: Engine) -> tuple[int, float]:
        """Smallest number of end buildings (1..24) whose chain needs (almost) whole buildings everywhere."""
        if self.product is None:
            return 1, 1.0
        island = self.island()
        factory = engine.chosen_factory(island, self.product, self.region_id)
        if factory is None:
            return 1, 1.0
        boost = self._boost_of(engine, factory)
        per_building = factory.per_minute * boost.factor * (1.0 + boost.extra_same)
        best = (1, 0.0)
        for n in range(1, 25):
            chain = engine.chain(island, self.product, n * per_building, self.region_id, self._boosts)
            exact = [node.buildings for node in chain.walk() if node.factory and node.buildings > 0]
            built = sum(math.ceil(b - 1e-6) for b in exact)
            utilization = sum(exact) / built if built else 1.0
            if utilization > best[1] + 1e-6:
                best = (n, utilization)
            if utilization >= 0.985:
                break
        return best

    def _apply_ideal_ratio(self) -> None:
        n, _ = self.ideal_ratio(self.engine())
        self.mode.setCurrentIndex(0)
        self.amount.setValue(n)

    def _reset_boosts(self) -> None:
        self.scratch.pop((self._boost_mode(), self.region_id), None)
        self.refresh()

    def _edit_boost(self, factory: Factory) -> None:
        dialog = FactoryBoostDialog(self.ctx, self.icons, self.island(), factory, self)
        run_dialog(dialog, lambda: (dialog.apply(), self.refresh()))

    def _diagram_productivity(self, factory_guid: int, percent: float) -> None:
        factory = self.ctx.data.factories.get(factory_guid)
        if factory is None:
            return
        island = self.island()
        island.factory(factory_guid).manual_productivity = self.engine().manual_for_target(island, factory, percent)
        self.refresh()

    def _diagram_clicked(self, factory_guid: int) -> None:
        factory = self.ctx.data.factories.get(factory_guid)
        if factory is not None:
            self._edit_boost(factory)

    def _diagram_end_buildings(self, count: int) -> None:
        self.mode.setCurrentIndex(0)
        self.amount.setValue(count)

    def refresh(self, *_: Any) -> None:
        self.tree.clear()
        if self.product is None:
            return
        t = self.ctx.t
        engine = self.engine()
        island = self.island()
        self.icon.setPixmap(self.icons.pixmap(self.product, 44))
        self.title.setText(self.ctx.name(self.product))
        amount = self._target_amount(engine)
        chain = engine.chain(island, self.product, amount, self.region_id, self._boosts)
        self._add_node(self.tree, chain, engine)
        self.tree.expandAll()
        end_buildings = round(self.amount.value()) if self.mode.currentIndex() == 0 and float(self.amount.value()).is_integer() else None
        self.diagram.set_chain(chain, end_buildings)

        n, utilization = self.ideal_ratio(engine)
        self.ratio_label.setText(t("hub.ratioShort", n=n, utilization=fmt(utilization * 100, 0)))
        self._add_total_row(chain, engine)
        self._fill_limits(chain, engine)

    def _add_total_row(self, chain: ChainNode, engine: Engine) -> None:
        """Sum line under the chain: buildings, tiles (incl. warehouses and streets), workforce and maintenance."""
        t = self.ctx.t
        data = self.ctx.data
        stats = chain_tiles(self.ctx, engine, chain)
        exact = sum(n.buildings for n in chain.walk() if n.factory and n.buildings > 1e-6)
        built = sum(math.ceil(n.buildings - 1e-6) for n in chain.walk() if n.factory and n.buildings > 1e-6)
        item = QTreeWidgetItem()
        self.tree.addTopLevelItem(item)
        item.setText(0, "Σ " + t("hub.chainTotal"))
        item.setText(2, fmt(exact, 2))
        item.setText(3, str(built))
        item.setText(6, fmt(stats.tiles, 0))
        item.setToolTip(6, t("hub.chainTilesTip"))
        item.setText(7, fmt(stats.money, 0))
        item.setIcon(7, self.icons.icon(MONEY, 18))
        workforce = "&nbsp;&nbsp;".join(f"{icon_html(data.icon_of(k), 16)}&nbsp;{fmt(v, 0)}" for k, v in stats.workforce.items())
        workforce_label = QLabel(workforce)
        workforce_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tree.setItemWidget(item, 5, workforce_label)
        font = item.font(0)
        font.setBold(True)
        for column in range(self.tree.columnCount()):
            item.setFont(column, font)
            item.setBackground(column, QColor(theme.BG_SECTION))
            if column:
                item.setTextAlignment(column, Qt.AlignmentFlag.AlignCenter)

    def _fill_limits(self, chain: ChainNode, engine: Engine) -> None:
        factories: list[Factory] = []
        for node in chain.walk():
            if node.factory is not None and node.buildings > 1e-9 and node.factory not in factories:
                factories.append(node.factory)
        self._supply_chain = (chain, engine)
        self.limit_combo.blockSignals(True)
        self.limit_combo.clear()
        for factory in factories:
            self.limit_combo.addItem(self.icons.icon(factory.guid, 20), self.ctx.name(factory.guid), factory.guid)
        chosen = self.limits.get(self.product or 0, self._default_step(chain))
        self.limit_combo.setCurrentIndex(max(0, self.limit_combo.findData(chosen)))
        self.limit_combo.blockSignals(False)
        self._update_supply()

    def _limit_changed(self) -> None:
        if self.product is not None and self.limit_combo.currentData() is not None:
            self.limits[self.product] = self.limit_combo.currentData()
        if self.mode.currentIndex() == 2:
            self.refresh()  # the chosen step decides the output
        else:
            self._update_supply()

    def _update_supply(self) -> None:
        guid = self.limit_combo.currentData()
        if guid is None or self._supply_chain is None or self.product is None:
            self.supply.setText("")
            self.others.setText("")
            self.needs_table.setRowCount(0)
            return
        t = self.ctx.t
        chain, engine = self._supply_chain
        node = next(n for n in chain.walk() if n.factory is not None and n.factory.guid == guid)
        whole = self.whole_chain.isChecked()
        if whole:
            # the chain as built above: its output and the tiles of all its buildings (rounded up)
            amount = chain.amount
            tiles = chain_tiles(self.ctx, engine, chain, rounded=True).tiles
            self.limit_label.setText(t("hub.supplyOfChain"))
            lines = [t("hub.supplyChainOutput", amount=fmt(amount, 2), product=self.ctx.name(self.product), tiles=fmt(tiles, 0))]
        else:
            # one building of the chosen step and its share of the whole chain (all steps, warehouses, streets)
            amount = chain.output_per_building(guid)
            limiting = chain.buildings_of(guid)
            tiles = chain_tiles(self.ctx, engine, chain).tiles / limiting if limiting > 1e-9 else 0.0
            self.limit_label.setText(t("hub.supplyOfStep", building=self.ctx.name(guid)))
            lines = [
                t(
                    "hub.supplyOutput",
                    building=self.ctx.name(guid),
                    productivity=fmt(node.boost.percent if node.boost else 100, 0),
                    amount=fmt(amount, 2),
                    product=self.ctx.name(self.product),
                ),
                t("hub.supplyTiles", building=self.ctx.name(guid), tiles=fmt(tiles, 0)),
            ]
        tiers = engine.house_consumption(self.island(), self.product, self.region_id)
        if not tiers:
            lines.append(t("hub.supplyNone", product=self.ctx.name(self.product)))
        self.supply.setText("<br>".join(lines))
        self._fill_needs_table(tiers, amount, tiles, whole)
        limiting = chain.buildings_of(guid)
        others: list[tuple[int, float]] = []
        for n in chain.walk():
            if n.factory is None or n.factory.guid == guid or any(n.factory.guid == g for g, _ in others):
                continue
            others.append((n.factory.guid, chain.buildings_of(n.factory.guid) / limiting))
        parts = ", ".join(f"{icon_html(self.ctx.data.icon_of(g), 18)} {fmt(v, 2)} {self.ctx.name(g)}" for g, v in others)
        self.others.setText(t("hub.supplyOthers", buildings=parts) if others else "")

    def _raw_rate(self, level: int, product: int) -> float:
        """Consumption per residence as defined in the game (before difficulty and effects)."""
        data = self.ctx.data
        residence = data.residence_by_level.get(level) or {}
        return sum(
            e["consumptionRate"]
            for e in residence.get("needs", [])
            if e["consumptionRate"]
            and (need := data.needs.get(e["need"]))
            and need.get("product") == product
            and not need["isPublicService"]
        )

    def _fill_needs_table(self, tiers: list[tuple[int, float, bool]], amount: float, tiles: float, whole: bool) -> None:
        """Per tier: consumption, residences the output supplies, the chain's tiles and the residences fitting there."""
        t = self.ctx.t
        table = self.needs_table
        table.setHorizontalHeaderLabels(
            [
                t("hub.tier"),
                t("hub.rawConsumption"),
                t("hub.consumption"),
                t("hub.residencesOfChain") if whole else t("hub.residencesPerBuilding"),
                t("hub.residencesPerTon"),
                t("hub.chainTiles"),
                t("hub.residencesOnTiles"),
            ]
        )
        for column, key in (
            (1, "hub.rawConsumptionTip"),
            (2, "hub.consumptionTip"),
            (5, "hub.chainTilesColumnTip"),
            (6, "hub.residencesOnTilesTip"),
        ):
            header = table.horizontalHeaderItem(column)
            if header is not None:
                header.setToolTip(t(key))
        table.setRowCount(len(tiers))
        for row, (level, rate, buff_only) in enumerate(tiers):
            name = _text_item(self.ctx.name(level), self.icons.icon(level, 22))
            if buff_only:
                name.setText(f"{name.text()} *")
                name.setToolTip(t("hub.supplyBuffOnly"))
            table.setItem(row, 0, name)
            table.setItem(row, 1, _sortable(self._raw_rate(level, self.product or 0), 5))
            table.setItem(row, 2, _sortable(rate, 5))
            table.setItem(row, 3, _sortable(amount / rate, 1, theme.GOLD))
            table.setItem(row, 4, _sortable(1.0 / rate, 1, theme.GOLD))
            table.setItem(row, 5, _sortable(tiles, 0))
            house = residence_tiles(self.ctx, level)
            table.setItem(row, 6, _sortable(tiles / house if house else 0.0, 1, theme.GOLD))
        table.setVisible(bool(tiers))
        table.resizeColumnsToContents()
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        fit_table_height(table)

    def _producer_combo(self, node: ChainNode) -> QComboBox:
        """Where the good of this step comes from: any building producing it (also other regions, e.g. the
        Egyptian mineral mine or the floodplain farm) or trade."""
        combo = QComboBox()
        combo.setIconSize(QSize(18, 18))
        data = self.ctx.data
        for factory in data.producers_for(node.product, self.region_id):
            regions = ", ".join(data.loca(data.region_by_id.get(r), self.ctx.language) for r in factory.regions if r in data.region_by_id)
            combo.addItem(self.icons.icon(factory.guid, 18), f"{self.ctx.name(factory.guid)} ({regions})", factory.guid)
        combo.addItem("⇄ " + self.ctx.t("calc.importTrade"), 0)
        current = node.factory.guid if node.factory is not None else 0
        combo.setCurrentIndex(max(0, combo.findData(current)))
        product = node.product
        combo.currentIndexChanged.connect(lambda _=0, c=combo: self._set_producer(product, c.currentData()))
        return combo

    def _set_producer(self, product: int, factory: int | None) -> None:
        if factory is None:
            return
        self.island().producers[product] = factory
        self.refresh()

    def _add_node(self, parent: QTreeWidget | QTreeWidgetItem, node: ChainNode, engine: Engine) -> None:
        item = QTreeWidgetItem()
        if isinstance(parent, QTreeWidget):
            parent.addTopLevelItem(item)
        else:
            parent.addChild(item)
        item.setIcon(0, self.icons.icon(node.product, 28))
        item.setText(0, self.ctx.name(node.product))
        if node.factory is None:
            item.setText(0, self._step_name(node.product, None))
        if node.product not in self.ctx.data.deposit_products:
            self.tree.setItemWidget(item, 8, self._producer_combo(node))
        if node.factory is None and node.product in self.ctx.data.deposit_products:
            item.setForeground(0, QColor(theme.GOLD_SOFT))
            item.setToolTip(0, self.ctx.t("calc.depositTip"))
        item.setText(1, fmt(node.amount, 2))
        if node.factory:
            item.setText(2, fmt(node.buildings, 2))
            item.setText(3, str(math.ceil(node.buildings - 1e-6)) if node.buildings > 1e-6 else "0")
            item.setText(5, fmt(node.workforce_amount, 1))
            item.setIcon(5, self.icons.icon(node.workforce, 18))
            parts = engine.factory_tiles(node.factory, node.boost)
            item.setText(6, fmt(sum(parts.values()) * node.buildings, 0))
            if node.boost:
                item.setText(7, fmt(node.buildings * engine.money_per_building(node.factory, node.boost), 0))
            item.setToolTip(
                6,
                self.ctx.t(
                    "hub.tileParts", building=fmt(parts["building"], 0), modules=fmt(parts["modules"], 0), area=fmt(parts["area"], 0)
                ),
            )
            button = QPushButton(f"{fmt(node.boost.percent if node.boost else 100, 0)}% ✎")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            factory = node.factory
            button.clicked.connect(lambda: self._edit_boost(factory))
            if node.boost and node.boost.percent > 100.5:
                button.setStyleSheet(f"color: {theme.GREEN};")
            self.tree.setItemWidget(item, 4, button)
        for i in (1, 2, 3, 5, 6, 7):
            item.setTextAlignment(i, Qt.AlignmentFlag.AlignCenter)
        for child in node.children:
            self._add_node(item, child, engine)


# ---------------------------------------------------------------------- tiles view


class TilesView(QWidget):
    COLUMNS = 14
    # the comparison with houses on the chain's tiles; best possible without and with the heroic items for the good
    NET, BREAK_EVEN, BALANCED, BEST, BEST_HEROIC = 7, 8, 9, 10, 11

    def __init__(self, ctx: AppContext, icons: Icons, sandbox: ProductionSandbox):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.sandbox = sandbox
        self._dirty = True
        self._rows: list[dict[str, Any]] = []
        self._best: BestContext | None = None  # best possible boosts, worked out once per plan
        self._resident_items: ResidentItems | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.mode = TabStrip(["", ""], "subTab", stretch=False)
        outer.addWidget(self.mode)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        goods = QWidget()
        root = QVBoxLayout(goods)
        controls = QHBoxLayout()
        self.region = region_combo(ctx, icons)
        self.region.insertItem(0, "", None)
        self.region.setCurrentIndex(0)
        self.region.currentIndexChanged.connect(self.refresh)
        self.fpw = QSpinBox()
        self.fpw.setRange(1, 50)
        self.fpw.setValue(int(ctx.settings.get("factories_per_warehouse", 6)))
        self.fpw.valueChanged.connect(self._settings_changed)
        self.overhead = QSpinBox()
        self.overhead.setRange(0, 200)
        self.overhead.setSuffix(" %")
        self.overhead.setValue(int(ctx.settings.get("street_overhead", 15)))
        self.overhead.valueChanged.connect(self._settings_changed)
        # which boosts the chains use: none, the plan's discoveries, the sandbox favourites or one island of the plan
        self.boosts = QComboBox()
        self.boosts.currentIndexChanged.connect(self._boosts_changed)
        self.labels = [label(""), label(""), label(""), label("")]
        controls.addWidget(self.region)
        controls.addWidget(self.labels[0])
        controls.addWidget(self.fpw)
        controls.addWidget(self.labels[1])
        controls.addWidget(self.overhead)
        controls.addWidget(self.labels[2])
        controls.addWidget(self.boosts)
        controls.addWidget(research_button(ctx))
        controls.addStretch(1)
        root.addLayout(controls)
        # where the chains stand and what houses would hold on their tiles instead
        land = QHBoxLayout()
        self.placement = QComboBox()
        self.placement.currentIndexChanged.connect(self._placement_changed)
        self.houses = QPushButton()
        self.houses.setCursor(Qt.CursorShape.PointingHandCursor)
        self.houses_menu = QMenu(self.houses)
        self.houses.setMenu(self.houses_menu)
        # items swapping a building's inputs (Tiranna: Tyrian Purple -> Pigments in the Loom Weavery)
        self.swaps = QCheckBox()
        self.swaps.setChecked(bool(ctx.settings.get("tiles_swaps")))
        self.swaps.toggled.connect(self._swaps_changed)
        self.houses_summary = label("", "dim")
        self.houses_summary.setTextFormat(Qt.TextFormat.RichText)
        land.addWidget(self.labels[3])
        land.addWidget(self.placement)
        land.addWidget(self.swaps)
        land.addWidget(self.houses)
        # the items that add residents the player actually uses (best possible)
        self.items_button = QPushButton()
        self.items_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.items_button.clicked.connect(self.edit_items)
        land.addWidget(self.items_button)
        land.addWidget(self.houses_summary)
        land.addStretch(1)
        root.addLayout(land)
        self.explain = label("", "dim", wrap=True)
        root.addWidget(self.explain)
        self.table = QTableWidget(0, self.COLUMNS)
        self.table.setIconSize(QSize(28, 28))
        setup_table(self.table)
        self.table.cellDoubleClicked.connect(self._double_clicked)
        # a click on a value keeps its tooltip open; the good and the tier open their dialogs by double-click
        self.tips = StickyToolTips(self.table, pin_columns=lambda column: column >= 2)
        # the sorted column gets room for its arrow
        self.table.horizontalHeader().sortIndicatorChanged.connect(lambda *_: self.fit_columns())
        root.addWidget(self.table, 1)
        self.stack.addWidget(goods)
        self.public = PublicBuildingsView(ctx, icons, lambda: region_combo(ctx, icons))
        self.stack.addWidget(self.public)
        self.mode.currentChanged.connect(self.stack.setCurrentIndex)
        # splendour ranks and the block length are set on the public buildings page: back here, they count
        self.mode.currentChanged.connect(lambda index: self.refresh() if index == 0 else None)
        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(RefreshWhenShown(self, self._plan_changed).changed)
        sandbox.changed_signal.connect(self._sandbox_changed)
        self.retranslate()

    def _fill_boosts(self) -> None:
        t = self.ctx.t
        current = self.boosts.currentData() or self.ctx.settings.get("tiles_boosts", "plan")
        self.boosts.blockSignals(True)
        self.boosts.clear()
        self.boosts.addItem(t("hub.tilesBoostsNone"), "none")
        self.boosts.addItem(t("hub.tilesBoostsPlan"), "plan")
        self.boosts.addItem(t("hub.tilesBoostsSandbox"), "sandbox")
        self.boosts.addItem(t("hub.tilesBoostsBest"), "best")
        for island in self.ctx.plan.islands:
            self.boosts.addItem(t("hub.tilesBoostsIsland", island=island.name), f"island:{island.id}")
        self.boosts.setCurrentIndex(max(0, self.boosts.findData(current)))
        self.boosts.setToolTip(
            t("hub.tilesBoostsTip") + "\n" + t("hub.bestPossibleTip", chariot=self._chariot_name()) + " " + t("hub.bestResidentItems")
        )
        self.boosts.blockSignals(False)

    def _fill_placement(self) -> None:
        t = self.ctx.t
        current = self.placement.currentData() or self.ctx.settings.get("tiles_placement", "local")
        self.placement.blockSignals(True)
        self.placement.clear()
        self.placement.addItem(t("hub.placementLocal"), "local")
        self.placement.addItem(t("hub.placementCheapest"), "cheapest")
        self.placement.setCurrentIndex(max(0, self.placement.findData(current)))
        self.placement.setToolTip(t("hub.placementTip"))
        self.placement.blockSignals(False)

    def _boosts_changed(self) -> None:
        self.ctx.settings["tiles_boosts"] = self.boosts.currentData()
        self.ctx.save_settings()
        self.refresh()

    def _swap_example(self) -> str:
        """One swap of the game data in the current language: "item: old → new (building)"."""
        name = self.ctx.name
        for building, swaps in input_swaps(self.ctx.data).items():
            for item, replaced in swaps:
                for old, new in replaced.items():
                    if new:
                        return f"{name(item)}: {name(old)} → {name(new)} ({name(building)})"
        return "…"

    def _swaps_changed(self) -> None:
        self.ctx.settings["tiles_swaps"] = self.swaps.isChecked()
        self.ctx.save_settings()
        self.refresh()

    def _placement_changed(self) -> None:
        self.ctx.settings["tiles_placement"] = self.placement.currentData()
        self.ctx.save_settings()
        self.refresh()

    def _plan_changed(self) -> None:
        self._best = None
        self._fill_boosts()
        self._refresh_later()

    def _sandbox_changed(self) -> None:
        if self.boosts.currentData() == "sandbox":
            self._refresh_later()

    def _refresh_later(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self.refresh()
        self.fit_columns()

    def _settings_changed(self) -> None:
        self.ctx.settings["factories_per_warehouse"] = self.fpw.value()
        self.ctx.settings["street_overhead"] = self.overhead.value()
        self.ctx.save_settings()
        self._best = None  # the best setups weigh tiles
        self.refresh()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.mode.set_labels([t("game.goods"), t("public.title")])
        self.region.setItemText(0, t("hub.allRegions"))
        # wide enough for the longest entry ("Alle Regionen") plus icon, arrow and padding
        widest = max(self.region.fontMetrics().horizontalAdvance(self.region.itemText(i)) for i in range(self.region.count()))
        self.region.setMinimumWidth(widest + self.region.iconSize().width() + 56)
        self.labels[0].setText(t("hub.factoriesPerWarehouse"))
        self.labels[1].setText(t("hub.streetOverhead"))
        self.labels[2].setText(t("hub.tilesBoosts"))
        self.labels[3].setText(t("hub.placement"))
        self.swaps.setText(t("hub.inputSwaps"))
        self.swaps.setToolTip(t("hub.inputSwapsTip", example=self._swap_example()))
        self._fill_boosts()
        self._fill_placement()
        self.houses.setText(t("hub.housesInstead"))
        self.items_button.setText(t("hub.residentItems"))
        self.items_button.setToolTip(t("hub.residentItemsTip"))
        self.tips.hint = t("hub.tipPin")
        self.houses.setToolTip(t("hub.housesInsteadTip"))
        self.explain.setText(" ".join((t("hub.tilesExplain"), t("hub.landExplain"), t("hub.landProducers"), t("hub.balancedExplain"))))
        self._titles = [
            t("game.goods"),
            t("hub.tier"),
            t("hub.residentsPerTon"),
            t("hub.residencesPerTon"),
            t("hub.tilesPerTon"),
            t("hub.areaRatio"),
            t("hub.residentsPerTile"),
            t("hub.netGain"),
            t("public.breakEven"),
            t("hub.balanced"),
            t("hub.bestPossible"),
            t("hub.bestPossibleHeroic"),
            t("hub.workforcePerTon"),
            t("hub.incomePerTon"),
        ]
        self.table.setHorizontalHeaderLabels(self._titles)
        self.refresh()

    def _header_tips(self) -> None:
        """Formulas of the computed columns (the tiles formula shows the current warehouse / street settings)."""
        t = self.ctx.t
        warehouse = next((w for w in self.ctx.data.infrastructure["warehouses"] if w.get("width")), None)
        tips = {
            3: t("hub.residencesPerTonTip"),
            4: t(
                "hub.tilesPerTonTip",
                overhead=self.overhead.value(),
                warehouse=(warehouse["width"] * warehouse["height"]) if warehouse else 36,
                factories=self.fpw.value(),
            ),
            5: t("hub.areaRatioTip"),
            6: t("hub.residentsPerTileTip"),
            self.NET: t("hub.netGainHeaderTip"),
            self.BREAK_EVEN: t("hub.breakEvenHeaderTip"),
            self.BALANCED: t("hub.balancedHeaderTip"),
            self.BEST: t("hub.bestPossibleTip", chariot=self._chariot_name())
            + " "
            + t("hub.bestResidentItems")
            + " "
            + t("hub.bestWithoutHeroic", items=self._heroic_names()),
            self.BEST_HEROIC: t("hub.bestHeroicTip", items=self._heroic_names()),
        }
        for column, tip in tips.items():
            header = self.table.horizontalHeaderItem(column)
            if header is not None:
                header.setToolTip(tip)

    # ------------------------------------------------------------------ houses instead

    def land_regions(self) -> list[str]:
        """Regions with residences (without those of switched-off DLCs)."""
        data = self.ctx.data
        return [r["id"] for r in data.regions.values() if r.get("id") and data.levels_for_region(r["id"])]

    def region_name(self, region: str) -> str:
        entry = self.ctx.data.region_by_id.get(region)
        return self.ctx.i18n.loca(entry) if entry else region

    def references(self, best: bool | None = None) -> dict[str, Reference]:
        """Per region what one tile of houses holds instead of a chain; ``best`` (default: the Boosts choice): with
        the chosen items that add residents to every residence in range (as if the houses stood in range)."""
        if best is None:
            best = self.boosts.currentData() == "best"
        ranks = {int(k): int(v) for k, v in (self.ctx.settings.get("public_splendour") or {}).items()}
        stored = self.ctx.settings.get("land_reference") or {}
        chosen = self.chosen_items()
        result = {}
        for region in self.land_regions():
            found = reference(self.ctx.data, region, stored.get(region), ranks, lambda level: residence_tiles(self.ctx, level))
            if found is not None and best and chosen:
                house = (self.ctx.data.residence_by_level.get(found.level) or {}).get("guid", -1)
                flat = self.items_index().flat_bonus(house, chosen)
                percent = self.items_index().percent_bonus(house, chosen)
                residents = (found.residents + sum(flat.values())) * (1.0 + sum(percent.values()) / 100.0)
                found = replace(found, residents=residents, items=residents - found.residents, item_flat=flat, item_percent=percent)
            if found is not None:
                result[region] = found
        return result

    def chosen_items(self) -> dict[int, tuple[bool, bool]]:
        """The items adding residents the player uses: item -> (its boost condition met, its heroic effect active)."""
        stored = self.ctx.settings.get("tiles_items") or {}
        result: dict[int, tuple[bool, bool]] = {}
        for key, use in stored.items() if isinstance(stored, dict) else []:
            try:
                guid = int(key)
            except (TypeError, ValueError):
                continue
            if isinstance(use, dict):
                result[guid] = (bool(use.get("boosted")), bool(use.get("heroic")))
            else:
                result[guid] = (bool(use), False)
        return result

    def edit_items(self) -> None:
        dialog = ResidentItemsDialog(self, self.chosen_items())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.ctx.settings["tiles_items"] = {str(k): {"boosted": b, "heroic": h} for k, (b, h) in dialog.chosen().items()}
            self.ctx.save_settings()
            self.refresh()

    def _heroic_names(self) -> str:
        """The heroic items adding residents for a supplied good, with their goods ("Gabrias (Standing Lyres), ...")."""
        found: dict[int, set[int]] = {}
        for (_, product), items in self.items_index().supplied.items():
            for item, values in items.items():
                if values[2]:
                    found.setdefault(item, set()).add(product)
        name = self.ctx.name
        return ", ".join(
            sorted(f"{name(item).split(',')[0]} ({', '.join(sorted(name(p) for p in goods))})" for item, goods in found.items())
        )

    def items_index(self) -> ResidentItems:
        if self._resident_items is None:
            self._resident_items = resident_items(self.ctx.data)
        return self._resident_items

    def gain_items(
        self, level: int, product: int, mode: str | None, heroic: bool | None = None
    ) -> tuple[dict[int, float], dict[int, float]]:
        """Items adding residents to a supplied residence of the tier: (item -> residents for the good, item -> %
        more residents). Best possible: the chosen items (they stack); sandbox favourites: the items of the tier's
        favourite residence setup; else none.

        ``heroic`` (Best possible only): the heroic items adding residents for this good (Gabrias: Standing Lyres,
        Paldius: Cheese, ...) whatever is ticked - True: all of them, active; False: none; None: as ticked."""
        residence = (self.ctx.data.residence_by_level.get(level) or {}).get("guid", -1)
        chosen: dict[int, tuple[bool, bool]] = {}
        if mode == "best":
            chosen = self.chosen_items()
        elif mode == "sandbox":
            setups = self.sandbox.state.residences.get(level)
            if setups is not None and setups.favourite is not None:
                chosen = {slot.item: (slot.boosted, False) for slot in setups.setups[setups.favourite].items}
        index = self.items_index()
        for_good = chosen
        if mode == "best" and heroic is not None:
            heroic_items = {i for i, v in index.supplied.get((residence, product), {}).items() if v[2]}
            for_good = {i: use for i, use in chosen.items() if i not in heroic_items}
            if heroic:
                for_good |= {i: (True, True) for i in heroic_items}
        return index.supplied_bonus(residence, product, for_good), index.percent_bonus(residence, chosen)

    def _fill_houses(self, references: dict[str, Reference]) -> None:
        t = self.ctx.t
        self.houses_menu.clear()
        parts = []
        for region, ref in references.items():
            text = t("hub.housesInsteadEntry", region=self.region_name(region), tier=self.ctx.name(ref.level), value=fmt(ref.per_tile, 2))
            action = self.houses_menu.addAction(self.icons.icon(ref.level, 22), text)
            action.triggered.connect(lambda _=False, r=region: self.edit_reference(r))
            parts.append(f"{html.escape(self.region_name(region))} {fmt(ref.per_tile, 2)}")
        self.houses_summary.setText(t("hub.housesInsteadSummary", values=" · ".join(parts)))

    def edit_reference(self, region: str) -> None:
        current = self.references().get(region)
        if current is None:
            return
        dialog = ReferenceDialog(self.ctx, self.icons, region, current, self.region_name(region), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            stored = dict(self.ctx.settings.get("land_reference") or {})
            chosen = dialog.chosen()
            if chosen is None:
                stored.pop(region, None)
            else:
                stored[region] = chosen
            self.ctx.settings["land_reference"] = stored
            self.ctx.save_settings()
            self.refresh()

    # ------------------------------------------------------------------ chains

    def chain_context(self) -> tuple[Engine, Callable[[str], tuple[IslandPlan, dict[int, Boost] | None]]]:
        """Engine and, per region, the island the chains are built on and the boosts that replace its own."""
        mode = self.boosts.currentData() or "plan"
        if mode == "best":
            best = self.best_context()
            return best.engine, best
        if mode == "sandbox":
            state = self.sandbox.state
            engine = state.engine(self.ctx.plan)
            return engine, lambda region: (state.island(region), state.favourite_boosts(engine, region, self.ctx.plan))
        plan = self.ctx.plan if mode != "none" else Plan(difficulty=dict(self.ctx.plan.difficulty))
        engine = Engine(self.ctx.data, plan)
        chosen = self.ctx.plan.island(mode.split(":", 1)[1]) if mode.startswith("island:") else None

        def context(region: str) -> tuple[IslandPlan, dict[int, Boost] | None]:
            if chosen is not None and self.ctx.data.session_region(chosen.session) == region:
                # the island's boosts, but every good produced there (imports chosen in the calculator would drop rows)
                return replace(chosen, producers={k: v for k, v in chosen.producers.items() if v}), None
            return IslandPlan(name="tiles", session=session_for_region(self.ctx, region)), None

        return engine, context

    def _chariot_name(self) -> str:
        """The Hippodrome's rank X reward for Horse Breeders' neighbours ("Chariot and Crew") in the current language."""
        data = self.ctx.data
        for area in data.area_boosts.values():
            if "Hippodrome" in (area["effect"].get("name") or ""):
                return self.ctx.i18n.loca(data.buffs.get(area["grantedBy"]))
        return "–"

    def best_context(self) -> BestContext:
        """Every building with the best possible boosts (``model.best_boosts``)."""
        if self._best is None:
            best = BestContext(self.ctx.data, self.ctx.plan, lambda factory, boost: building_tiles(self.ctx, best.engine, factory, boost))
            self._best = best
        return self._best

    def best_tip(self, chain: ChainNode, region: str) -> str:
        """The best setup of every building of the chain."""
        best = self.best_context()
        t = self.ctx.t
        lines = []
        for node in chain.walk():
            if node.factory is None or node.buildings <= 0:
                continue
            where = node.region or region
            setup = best(where)[1].setup(node.factory.guid)
            if setup is None:
                continue
            details = []
            if setup.patron:
                details.append(self.ctx.name(setup.patron))
            if setup.settings.aqueduct:
                details.append(t("hub.bestAqueduct"))
            module = best.engine.silo_for(node.factory)
            if setup.settings.silo and module:
                details.append(self.ctx.i18n.loca(module))
            active = best.engine.available_area_boosts(best(where)[0])
            for effect in setup.settings.effects:
                if effect in active:  # its source is there: the Hippodrome at rank X, Thoth's wonder
                    granted = self.ctx.i18n.loca(self.ctx.data.buffs.get(self.ctx.data.area_boosts[effect]["grantedBy"]))
                    details.append(" ".join(granted.split()))  # the game's name has a line break (Boon of Thoth)
            for granary in setup.settings.building_effects:
                details.append(self.ctx.name(self.ctx.data.building_boosts[granary]["emitters"][0]))
            if setup.settings.items:
                details.append(t("hub.bestItems", n=len(setup.settings.items)))
            lines.append(
                t(
                    "hub.bestSetupLine",
                    building=self.ctx.name(node.factory.guid),
                    region=self.region_name(where),
                    factor=fmt(setup.boost.factor, 2),
                    details=", ".join(details) or "–",
                )
            )
        return "\n".join(dict.fromkeys(lines))

    def best_rows(
        self,
        placement: str | None,
        references: dict[str, Reference],
        heroic: bool = False,
        chains: dict[tuple[int, str], Any] | None = None,
    ) -> dict[tuple[int, int], dict[str, Any]]:
        """The rows with the best possible boosts, by (product, tier); ``heroic``: with every heroic item adding
        residents for the good (else none of them); ``chains``: chains already worked out with the same boosts."""
        best = self.best_context()
        rows = self.rows(best.engine, self.region.currentData(), best, references, placement, items="best", heroic=heroic, chains=chains)
        return {(row["product"], row["level"]): row for row in rows}

    def best_item(self, row: dict[str, Any] | None) -> SortableItem:
        if row is None:
            item = _text_item("–", sort_key=float("-inf"))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            return item
        land: LandValue = row["land"]
        item = _sortable(land.net, 0, theme.GREEN if land.net >= 0 else theme.RED)
        item.setText(fmt(land.net, 0, sign=True))
        tip = [self.net_tip(row)]
        if land.needed is not None:
            tip.append(self.ctx.t("hub.breakEvenTip", needed=fmt(land.needed, 0), tons=fmt(land.tons, 2)))
        houses = self.references(best=True)
        if any(ref.items for ref in houses.values()):
            values = ", ".join(f"{self.region_name(r)} {fmt(ref.per_tile, 2)} (+{fmt(ref.items, 1)})" for r, ref in houses.items())
            tip.append(self.ctx.t("hub.bestHousesItems", values=values))
        tip.append(self.best_tip(row["chain"], row["region"]))
        item.setToolTip("\n\n".join(tip))
        return item

    def cheapest(
        self,
        engine: Engine,
        context: Callable[[str], tuple[IslandPlan, dict[int, Boost] | None]],
        references: dict[str, Reference],
        regions: list[str] | None = None,
    ) -> CheapestChain:
        """Chains built where their tiles cost the fewest residents (only in ``regions``, if given), with the items
        that swap inputs if that option is on."""
        return CheapestChain(
            engine,
            regions or list(references),
            context,
            {r: ref.per_tile for r, ref in references.items()},
            lambda factory, boost: building_tiles(self.ctx, engine, factory, boost),
            input_swaps(self.ctx.data) if self.swaps.isChecked() else None,
        )

    def local_chain(
        self,
        engine: Engine,
        context: Callable[[str], tuple[IslandPlan, dict[int, Boost] | None]],
        references: dict[str, Reference],
        product: int,
        region: str,
    ) -> ChainNode:
        """The chain in one region: where several building types make a good (Coal Mine or Charcoal Burner, fuel
        included), the one whose tiles cost the fewest residents."""
        return self.cheapest(engine, context, references, [region]).chain(product, 1.0)

    def land_value(
        self,
        engine: Engine,
        chain: ChainNode,
        region: str,
        references: dict[str, Reference],
        need_residents: float,
        residences_per_ton: float,
    ) -> LandValue:
        """The chain (1 t/min) against houses on its tiles in the regions its buildings stand in (``region``: of
        buildings without their own); buildings on fixed slots (mines, river) cost no residents."""

        def per_tile(where: str | None) -> float:
            found = references.get(where or region)
            return found.per_tile if found is not None else 0.0

        tiles = tiles_by_region(self.ctx, engine, chain, region, houses_land=True)
        every = tiles_by_region(self.ctx, engine, chain, region)
        lost = sum(n * per_tile(r) for r, n in tiles.items())
        detail = [
            (
                n.factory.guid,
                n.region or region,
                n.buildings,
                building_tiles(self.ctx, engine, n.factory, n.boost or Boost()) * per_tile(n.region),
            )
            for n in chain.walk()
            if n.factory is not None and n.buildings > 0 and not on_slot(self.ctx.data, n.factory.guid)
        ]
        needed = break_even([(b, c) for _, _, b, c in detail], residences_per_ton, need_residents)
        return LandValue(
            residences_per_ton * need_residents,
            tiles,
            lost,
            needed,
            residences_per_ton,
            per_tile={r: per_tile(r) for r in every},
            free_tiles=max(0.0, sum(every.values()) - sum(tiles.values())),
            steps=detail,
        )

    def rows(
        self,
        engine: Engine,
        region_filter: str | None,
        context: Callable[[str], tuple[IslandPlan, dict[int, Boost] | None]],
        references: dict[str, Reference] | None = None,
        placement: str | None = None,
        items: str | None = "",
        heroic: bool | None = None,
        chains: dict[tuple[int, str], Any] | None = None,
    ) -> list[dict[str, Any]]:
        """One row per (population level, consumed need). ``items``: which items add residents to supplied
        residences ("best", "sandbox", None: none; default: as the Boosts choice); ``heroic``: see ``gain_items``;
        ``chains``: a cache of the chains, shared by calls with the same engine, boosts and placement."""
        if items == "":
            items = self.boosts.currentData() if self.boosts.currentData() in ("best", "sandbox") else None
        data = self.ctx.data
        cf = engine.consumption_factor
        references = self.references() if references is None else references
        placement = placement or self.placement.currentData() or "local"
        cheapest = self.cheapest(engine, context, references) if placement == "cheapest" else None
        rows: list[dict[str, Any]] = []
        chain_cache: dict[tuple[int, str], tuple[ChainNode, TileStats]] = {} if chains is None else chains
        for level in sorted(data.levels.values(), key=lambda lvl: (lvl.get("group") or 0, lvl.get("tier", 0))):
            residence = data.residence_by_level.get(level["guid"])
            if not residence:
                continue
            region = (level.get("regions") or [None])[0]
            if region_filter and region != region_filter:
                continue
            for entry in residence["needs"]:
                need = data.needs.get(entry["need"])
                if not need or need["isPublicService"] or not entry["consumptionRate"] or entry["onlyThroughBuff"]:
                    continue
                product = need["product"]
                key = (product, region or "")
                if key not in chain_cache:
                    if cheapest is not None:
                        chain = cheapest.chain(product, 1.0)
                    else:
                        chain = self.local_chain(engine, context, references, product, region or "Roman")
                    chain_cache[key] = (chain, chain_tiles(self.ctx, engine, chain))
                chain, stats = chain_cache[key]
                if not any(n.factory for n in chain.walk()):
                    continue
                bonus, percent = self.gain_items(level["guid"], product, items, heroic)
                per_house = (need.get("residents", 0.0) + sum(bonus.values())) * (1.0 + sum(percent.values()) / 100.0)
                residents_per_ton = per_house / (entry["consumptionRate"] * cf)
                money_per_ton = need.get("attributes", {}).get("Money", 0.0) / (entry["consumptionRate"] * cf)
                imported = any(n.factory is None and n.product not in self.ctx.data.deposit_products for n in chain.walk())
                # balancing sheet metric: houses one t/min supplies and the ratio of their area to the chain's tiles
                residences_per_ton = 1.0 / (entry["consumptionRate"] * cf)
                house = data.buildings.get(residence["guid"]) or {}
                house_tiles = (house.get("width") or 3) * (house.get("height") or 3)
                land = self.land_value(engine, chain, region or "Roman", references, per_house, residences_per_ton)
                rows.append(
                    {
                        "product": product,
                        "level": level["guid"],
                        "region": region or "Roman",
                        "residentsPerTon": residents_per_ton,
                        "residencesPerTon": residences_per_ton,
                        "areaRatio": residences_per_ton * house_tiles / stats.tiles if stats.tiles else 0.0,
                        "tilesPerTon": stats.tiles,
                        "residentsPerTile": residents_per_ton / stats.tiles if stats.tiles else 0.0,
                        "land": land,
                        "balanced": self.balanced_value(engine, chain, region or "Roman", references, per_house, residences_per_ton),
                        "workforce": stats.workforce,
                        "incomePerTon": money_per_ton - stats.money,  # residents' taxes minus the chain's maintenance
                        "chain": chain,
                        "imported": imported,
                        "needResidents": per_house,
                        "needOwn": need.get("residents", 0.0),
                        "itemResidents": bonus,
                        "itemPercent": percent,
                        "perHouseRate": entry["consumptionRate"] * cf,  # t/min one residence consumes
                        "engine": engine,
                        "providers": self.items_index().providers.get((residence["guid"], product), []),
                    }
                )
        return rows

    def refresh(self) -> None:
        self._dirty = False
        engine, context = self.chain_context()
        references = self.references()
        self._fill_houses(references)
        # with Best possible as the boosts, the best columns reuse the chains of the table
        chains: dict[tuple[int, str], Any] | None = {} if self.boosts.currentData() == "best" else None
        rows = self.rows(engine, self.region.currentData(), context, references, chains=chains)
        self._rows = rows
        best_references = self.references(best=True)
        if chains is None:
            chains = {}
        best = self.best_rows(None, best_references, heroic=False, chains=chains)
        best_heroic = self.best_rows(None, best_references, heroic=True, chains=chains)
        t = self.ctx.t
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            steps = [
                self.ctx.name(n.factory.guid) + (f" ({self.ctx.name(n.item)})" if n.item else "") for n in row["chain"].walk() if n.factory
            ]
            marks = (" ⇄" if row["imported"] else "") + (" ✦" if row["providers"] else "")
            name = _text_item(self.ctx.name(row["product"]) + marks, self.icons.icon(row["product"], 28))
            tip = " ← ".join(dict.fromkeys(steps)) + ("\n" + self.ctx.t("hub.importedInputs") if row["imported"] else "")
            if row["providers"]:
                tip += "\n" + t("hub.needProviders", items=", ".join(self.ctx.name(i) for i in row["providers"]))
            name.setToolTip(tip)
            name.setData(ROW_ROLE, r)
            self.table.setItem(r, 0, name)
            tier = _text_item(self.ctx.name(row["level"]), self.icons.icon(row["level"], 24))
            tier.setToolTip(t("hub.tierReferenceTip", region=self.region_name(row["region"])))
            self.table.setItem(r, 1, tier)
            gained = _sortable(row["residentsPerTon"], 0)
            gained.setToolTip(self.gain_tip(row))
            self.table.setItem(r, 2, gained)
            residences = _sortable(row["residencesPerTon"], 1)
            residences.setToolTip(self.gain_tip(row).split("\n")[0])
            self.table.setItem(r, 3, residences)
            tiles = _sortable(row["tilesPerTon"], 0)
            tiles.setToolTip(self.tiles_tip(row))
            self.table.setItem(r, 4, tiles)
            self.table.setItem(r, 5, _sortable(row["areaRatio"], 2, theme.GOLD))
            self.table.setItem(r, 6, _sortable(row["residentsPerTile"], 2, theme.GOLD))
            land: LandValue = row["land"]
            net = _sortable(land.net, 0, theme.GREEN if land.net >= 0 else theme.RED)
            net.setText(fmt(land.net, 0, sign=True))
            net.setToolTip(self.net_tip(row))
            self.table.setItem(r, self.NET, net)
            self.table.setItem(r, self.BREAK_EVEN, self.break_even_item(row))
            wf = _sortable(sum(row["workforce"].values()), 1)
            wf.setToolTip(", ".join(f"{fmt(v, 1)} {self.ctx.name(k)}" for k, v in row["workforce"].items()))
            self.table.setItem(r, self.BALANCED, self.balanced_item(row["balanced"], row))
            self.table.setItem(r, self.BEST, self.best_item(best.get((row["product"], row["level"]))))
            self.table.setItem(r, self.BEST_HEROIC, self.best_item(best_heroic.get((row["product"], row["level"]))))
            self.table.setItem(r, 12, wf)
            self.table.setItem(r, 13, _sortable(row["incomePerTon"], 0))
        self.table.setSortingEnabled(True)
        self.table.sortItems(6, Qt.SortOrder.DescendingOrder)
        self._header_tips()
        self.fit_columns()

    def fit_columns(self) -> None:
        """No horizontal scrolling and no cut titles: the titles in as few lines as fit (one, two or three), every
        column as wide as its title and its values, the space left shared by all columns; only the sorted column keeps
        room for its arrow. Too narrow even with three lines: the columns shrink alike."""
        table = self.table
        header = table.horizontalHeader()
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        titles = getattr(self, "_titles", [])
        available = table.viewport().width()
        count = table.columnCount()
        if available <= 0 or len(titles) != count:
            return
        values = [table.sizeHintForColumn(c) for c in range(count)]
        widths: list[int] = []
        for lines in (1, 2, 3):
            for column, title in enumerate(titles):
                item = table.horizontalHeaderItem(column)
                if item is not None:
                    item.setText(wrap_title(title, lines))
            widths = [max(w, v) for w, v in zip(self._title_widths(), values, strict=True)]
            if sum(widths) <= available:
                break
        if sum(widths) > available:
            scale = available / sum(widths)
            widths = [max(24, int(w * scale)) for w in widths]
        spare = max(0, available - sum(widths))
        widths = [w + spare // count for w in widths]
        widths[0] += available - sum(widths) if available > sum(widths) else 0
        for column, width in enumerate(widths):
            table.setColumnWidth(column, width)

    def _title_widths(self) -> list[int]:
        """Width of every column title as the header draws it; the sort arrow only for the sorted column."""
        header = self.table.horizontalHeader()
        count = self.table.columnCount()
        header.setSortIndicatorShown(False)
        widths = [header.sectionSizeFromContents(c).width() for c in range(count)]
        header.setSortIndicatorShown(True)
        sorted_column = header.sortIndicatorSection()
        if 0 <= sorted_column < count:
            widths[sorted_column] = header.sectionSizeFromContents(sorted_column).width()
        return widths

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit_columns()

    def gain_tip(self, row: dict[str, Any]) -> str:
        """How 1 t/min turns into residents: residences supplied, residents per residence (need, items), total."""
        t = self.ctx.t
        extra = "".join(t("hub.tipItem", value=fmt(value, 0), item=self.ctx.name(item)) for item, value in row["itemResidents"].items())
        percent = row.get("itemPercent") or {}
        if percent:
            factor = 1.0 + sum(percent.values()) / 100.0
            names = ", ".join(f"{self.ctx.name(item)} +{fmt(value, 0)} %" for item, value in percent.items())
            extra += t("hub.tipPercent", factor=fmt(factor, 2), items=names)
        return "\n".join(
            (
                t("hub.tipResidences", rate=fmt(row["perHouseRate"], 5), residences=fmt(row["residencesPerTon"], 1)),
                t("hub.tipPerHouse", need=fmt(row["needOwn"], 0), extra=extra, total=fmt(row["needResidents"], 2)),
                t(
                    "hub.tipGain",
                    residences=fmt(row["residencesPerTon"], 1),
                    per_house=fmt(row["needResidents"], 2),
                    gained=fmt(row["residentsPerTon"], 0),
                ),
            )
        )

    def tiles_tip(self, row: dict[str, Any]) -> str:
        """The chain's buildings for 1 t/min and their tiles."""
        t = self.ctx.t
        engine = row["engine"]
        lines = []
        for node in row["chain"].walk():
            if node.factory is None or node.buildings <= 0:
                continue
            each = building_tiles(self.ctx, engine, node.factory, node.boost or Boost())
            lines.append(
                t(
                    "hub.tipTilesLine",
                    count=fmt(node.buildings, 2),
                    building=self.ctx.name(node.factory.guid),
                    region=self.region_name(node.region or row["region"]),
                    each=fmt(each, 1),
                    tiles=fmt(each * node.buildings, 1),
                )
            )
        lines.append(t("hub.tipTilesTotal", tiles=fmt(row["tilesPerTon"], 0)))
        return "\n".join(lines)

    def tiles_text(self, tiles: dict[str, float]) -> str:
        return ", ".join(f"{fmt(n, 0)} {self.region_name(r)}" for r, n in sorted(tiles.items(), key=lambda i: -i[1]))

    def balanced_value(
        self,
        engine: Engine,
        chain: ChainNode,
        region: str,
        references: dict[str, Reference],
        need_residents: float,
        residences_per_ton: float,
    ) -> Balanced | None:
        """The smallest chain of whole buildings with at least 90 % of its land in use."""

        def per_tile(where: str) -> float:
            found = references.get(where)
            return found.per_tile if found is not None else 0.0

        return balanced_of(
            chain,
            region,
            lambda factory, boost: building_tiles(self.ctx, engine, factory, boost),
            per_tile,
            self.ctx.data,
            residences_per_ton,
            need_residents,
        )

    def balanced_summary(self, chain: Balanced) -> str:
        end = chain.counts[0][0].factory
        return self.ctx.t(
            "hub.balancedSummary",
            finals=chain.finals,
            building=self.ctx.name(end),
            residences=fmt(chain.residences, 0),
            tiles=fmt(sum(chain.tiles.values()), 0),
        )

    def balanced_tip(self, chain: Balanced, row: dict[str, Any] | None = None) -> str:
        """The balanced chain building by building: how full each runs, what its tiles cost, gain and net."""
        t = self.ctx.t
        lines = [
            t(
                "hub.balancedTip",
                finals=chain.finals,
                building=self.ctx.name(chain.counts[0][0].factory),
                tons=fmt(chain.tons, 2),
                residences=fmt(chain.residences, 0),
                gained=fmt(chain.gained, 0),
                tiles=self.tiles_text(chain.tiles),
                lost=fmt(chain.lost, 0),
                usage=fmt(chain.usage * 100, 0),
            ),
            "",
        ]
        for step, count in chain.counts:
            share = step.per_final * chain.finals / count if count else 0.0
            line = t(
                "hub.tipChainLine",
                count=count,
                building=self.ctx.name(step.factory),
                region=self.region_name(step.region),
                each=fmt(step.cost, 1),
                lost=fmt(step.cost * count, 0),
            )
            line += f" ({fmt(share * 100, 0)} %)"
            if step.item:
                line += " – " + t("hub.swappedBy", item=self.ctx.name(step.item))
            lines.append(line if step.on_land else line + " – " + t("hub.balancedSlot"))
        per_house = row["needResidents"] if row else (chain.gained / chain.residences if chain.residences else 0.0)
        lines += [
            "",
            t("hub.tipGain", residences=fmt(chain.residences, 1), per_house=fmt(per_house, 2), gained=fmt(chain.gained, 0)),
            t("hub.tipNet", gained=fmt(chain.gained, 0), lost=fmt(chain.lost, 0), net=fmt(chain.net, 0, sign=True)),
        ]
        return "\n".join(lines)

    def balanced_item(self, chain: Balanced | None, row: dict[str, Any] | None = None) -> SortableItem:
        if chain is None:
            item = _text_item("–", sort_key=float("-inf"))
        else:
            item = _sortable(chain.net, 0, theme.GREEN if chain.net >= 0 else theme.RED)
            item.setText(fmt(chain.net, 0, sign=True))
            item.setToolTip(self.balanced_tip(chain, row))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        return item

    def houses_lines(self, land: LandValue) -> list[str]:
        """Residents houses would hold on the chain's tiles, region by region."""
        t = self.ctx.t
        lines = [t("hub.tipHouses")]
        for region, tiles in sorted(land.tiles.items(), key=lambda i: -i[1]):
            per_tile = land.per_tile.get(region, 0.0)
            lines.append(
                t(
                    "hub.tipHousesLine",
                    tiles=fmt(tiles, 0),
                    region=self.region_name(region),
                    per_tile=fmt(per_tile, 2),
                    lost=fmt(tiles * per_tile, 0),
                )
            )
        if land.free_tiles > 0.5:
            lines.append(t("hub.tipFree", tiles=fmt(land.free_tiles, 0)))
        return lines

    def net_tip(self, row: dict[str, Any]) -> str:
        """Gain, houses instead and net gain, with every number."""
        land: LandValue = row["land"]
        net = self.ctx.t("hub.tipNet", gained=fmt(land.gained, 0), lost=fmt(land.lost, 0), net=fmt(land.net, 0, sign=True))
        return "\n".join([self.gain_tip(row), "", *self.houses_lines(land), "", net])

    def chain_lines(self, counts: list[tuple[int, str, int, float]]) -> list[str]:
        """(factory, region, buildings, residents one building's tiles cost) as lines, in whole buildings."""
        t = self.ctx.t
        return [
            t(
                "hub.tipChainLine",
                count=count,
                building=self.ctx.name(factory),
                region=self.region_name(region),
                each=fmt(cost, 1),
                lost=fmt(cost * count, 0),
            )
            for factory, region, count, cost in counts
        ]

    def break_even_tip(self, row: dict[str, Any]) -> str:
        land: LandValue = row["land"]
        t = self.ctx.t
        if land.needed is None:
            return t("hub.breakEvenNever") + "\n\n" + self.net_tip(row)
        tons = land.tons
        counts = [(f, r, math.ceil(b * tons - 1e-9), c) for f, r, b, c in land.steps]
        lost = sum(count * cost for _, _, count, cost in counts)
        gained = land.needed * row["needResidents"]
        lines = [t("hub.breakEvenTip", needed=fmt(land.needed, 0), tons=fmt(tons, 2)), "", t("hub.tipChainAt", tons=fmt(tons, 2))]
        lines += self.chain_lines(counts)
        lines.append(
            t(
                "hub.tipChainTotal",
                needed=fmt(land.needed, 0),
                per_house=fmt(row["needResidents"], 2),
                gained=fmt(gained, 0),
                lost=fmt(lost, 0),
            )
        )
        return "\n".join(lines)

    def break_even_item(self, row: dict[str, Any]) -> SortableItem:
        land: LandValue = row["land"]
        t = self.ctx.t
        if land.gained <= 0:
            item = _text_item("–", sort_key=float("inf"))
            item.setToolTip(t("hub.breakEvenNoResidents"))
        elif land.needed is None:
            item = _text_item(t("hub.breakEvenNeverShort"), sort_key=1e12)
            item.setForeground(QColor(theme.RED))
            item.setToolTip(self.break_even_tip(row))
        else:
            item = _text_item(fmt(land.needed, 0), sort_key=land.needed)
            item.setForeground(QColor(theme.GREEN))
            item.setToolTip(self.break_even_tip(row))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        return item

    def _double_clicked(self, table_row: int, column: int) -> None:
        item = self.table.item(table_row, 0)
        index = item.data(ROW_ROLE) if item is not None else None
        if not isinstance(index, int) or not 0 <= index < len(self._rows):
            return
        row = self._rows[index]
        if column == 1:
            self.edit_reference(row["region"])
        elif column == 0:
            CompareRegionsDialog(self, row, self).exec()

    def variants(self, row: dict[str, Any]) -> list[tuple[str, ChainNode, LandValue, Balanced | None]]:
        """The row's chain built in the tier's region, and with the final building in each region that can make the
        good (its inputs from the cheapest regions)."""
        engine, context = self.chain_context()
        references = self.references()  # with the items in range when the Boosts choice is "best possible"
        product, region = row["product"], row["region"]
        t = self.ctx.t

        def land(chain: ChainNode) -> LandValue:
            return self.land_value(engine, chain, region, references, row["needResidents"], row["residencesPerTon"])

        def whole(chain: ChainNode) -> Balanced | None:
            return self.balanced_value(engine, chain, region, references, row["needResidents"], row["residencesPerTon"])

        result = []
        chain = self.local_chain(engine, context, references, product, region)
        if chain.factory is not None:  # a good of another region: nothing to build here
            result.append((t("hub.variantLocal", region=self.region_name(region)), chain, land(chain), whole(chain)))
        cheapest = self.cheapest(engine, context, references)
        for where in references:
            if not cheapest.options(product, where):
                continue
            chain = cheapest.chain(product, 1.0, where)
            if chain.factory is None:
                continue
            text = t("hub.variantFinal", building=self.ctx.name(chain.factory.guid), region=self.region_name(where))
            result.append((text, chain, land(chain), whole(chain)))
        return result


def wrap_title(text: str, lines: int) -> str:
    """A column title in up to ``lines`` lines, broken at spaces so that the longest line is as short as possible."""
    words = text.split()
    lines = min(lines, len(words))
    if lines <= 1:
        return text
    best: tuple[int, list[str]] | None = None
    for cuts in combinations(range(1, len(words)), lines - 1):
        bounds = (0, *cuts, len(words))
        parts = [" ".join(words[a:b]) for a, b in pairwise(bounds)]
        longest = max(len(p) for p in parts)
        if best is None or longest < best[0]:
            best = (longest, parts)
    return "\n".join(best[1]) if best else text


def rows_by_key(rows: list[dict[str, Any]]) -> dict[tuple[int, int], dict[str, Any]]:
    return {(row["product"], row["level"]): row for row in rows}


ROW_ROLE = Qt.ItemDataRole.UserRole + 1  # the row's index in ``TilesView._rows`` (the sort key is UserRole)


class ReferenceDialog(QDialog):
    """Houses instead of a chain in one region: the tier and the needs its houses get (the needs dialog of the
    building sandbox's residences); the splendour ranks come from the public buildings page."""

    def __init__(self, ctx: AppContext, icons: Icons, region: str, current: Reference, region_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.icons = icons
        self.region = region
        self.disabled = list(current.disabled)
        self._reset = False
        t = ctx.t
        self.setWindowTitle(t("hub.referenceTitle", region=region_name))
        layout = QVBoxLayout(self)
        intro = label(t("hub.referenceIntro"), "dim", wrap=True)
        intro.setMinimumWidth(460)
        layout.addWidget(intro)
        form = QFormLayout()
        self.tier = QComboBox()
        self.tier.setIconSize(QSize(22, 22))
        for level in sorted(ctx.data.levels_for_region(region), key=lambda lvl: (lvl.get("group") or 0, lvl.get("tier", 0))):
            if level["guid"] in ctx.data.residence_by_level:
                self.tier.addItem(icons.icon(level.get("icon"), 22), ctx.i18n.loca(level), level["guid"])
        self.tier.setCurrentIndex(max(0, self.tier.findData(current.level)))
        self.tier.currentIndexChanged.connect(self._tier_changed)
        form.addRow(t("hub.tier"), self.tier)
        self.needs = QPushButton()
        self.needs.setCursor(Qt.CursorShape.PointingHandCursor)
        self.needs.clicked.connect(self._edit_needs)
        form.addRow(t("game.needs"), self.needs)
        layout.addLayout(form)
        self.info = label("", wrap=True)
        self.info.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.info)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("game.cancel"))
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).setText(t("hub.referenceDefault"))
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(self._default)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()

    def level(self) -> int:
        return int(self.tier.currentData())

    def _tier_changed(self) -> None:
        self.disabled = default_disabled(self.ctx.data, self.level())
        self._reset = False
        self._update()

    def _default(self) -> None:
        """The tier holding the most residents per tile with public buildings and wonders only."""
        ranks = {int(k): int(v) for k, v in (self.ctx.settings.get("public_splendour") or {}).items()}
        found = reference(self.ctx.data, self.region, None, ranks, lambda level: residence_tiles(self.ctx, level))
        if found is None:
            return
        self.tier.blockSignals(True)
        self.tier.setCurrentIndex(max(0, self.tier.findData(found.level)))
        self.tier.blockSignals(False)
        self.disabled = list(found.disabled)
        self._reset = True
        self._update()

    def _edit_needs(self) -> None:
        residence = self.ctx.data.residence_by_level[self.level()]
        dialog = NeedsPickDialog(self.ctx, self.icons, self.ctx.name(self.level()), residence, set(self.disabled), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.disabled = dialog.disabled()
            self._reset = False
            self._update()

    def _update(self) -> None:
        t = self.ctx.t
        data = self.ctx.data
        residence = data.residence_by_level[self.level()]
        total = len(residence["needs"])
        self.needs.setText(t("sandbox.needs", n=total - len(set(self.disabled)), total=total))
        ranks = {int(k): int(v) for k, v in (self.ctx.settings.get("public_splendour") or {}).items()}
        residents, splendour = house_residents(data, self.level(), self.disabled, ranks)
        tiles = residence_tiles(self.ctx, self.level())
        lines = [
            t("hub.referenceResidents", residents=fmt(residents, 1), tiles=fmt(tiles, 1), value=fmt(residents / tiles if tiles else 0.0, 2))
        ]
        if splendour:
            lines.append(t("hub.referenceSplendour", residents=fmt(splendour, 1)))
        elif any(self.region in (w.get("regions") or []) for w in data.wonders.values()):
            lines.append(t("hub.referenceNoSplendour"))
        self.info.setText("<br>".join(lines))

    def chosen(self) -> dict[str, Any] | None:
        """What to store for the region (None: the default)."""
        if self._reset:
            return None
        return {"level": self.level(), "disabled": sorted(set(self.disabled))}


class ResidentItemsDialog(QDialog):
    """The items adding residents that the player actually uses (most are unique or heroic: one per game, often only
    a small radius): one card per item with its effect as in the Item Inspector; tick it to count it in "Best
    possible", and whether its boost condition is met."""

    def __init__(self, view: TilesView, chosen: dict[int, tuple[bool, bool]]):
        super().__init__(view)
        ctx = view.ctx
        t = ctx.t
        self.setWindowTitle(t("hub.residentItemsTitle"))
        self.resize(900, 760)
        layout = QVBoxLayout(self)
        layout.addWidget(label(t("hub.residentItemsIntro") + " " + t("hub.residentItemsHeroic"), "dim", wrap=True))
        pools = item_pools(ctx, self)
        body = QWidget()
        body.setObjectName("clear")
        cards = QVBoxLayout(body)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(8)
        self.cards: dict[int, ItemCard] = {}
        heroic_items = view.items_index().heroic_items()
        for item in sorted(view.items_index().all_items(), key=lambda g: ctx.name(g)):
            boosted, heroic = chosen.get(item, (False, False))
            card = ItemCard(
                ctx,
                item,
                pools,
                use=item in chosen,
                boosted=boosted,
                # its residents come (also) from the heroic effect, which the player activates
                heroic=heroic if item in heroic_items else None,
            )
            cards.addWidget(card)
            self.cards[item] = card
        cards.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(body)
        layout.addWidget(area, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen(self) -> dict[int, tuple[bool, bool]]:
        """Ticked items -> (boost condition met, heroic effect active)."""
        return {item: (card.boosted, card.heroic) for item, card in self.cards.items() if card.used}


class CompareRegionsDialog(QDialog):
    """One good for one tier: the chain built in the tier's region against the chain with its final building in each
    region (the inputs from where their tiles cost the fewest residents)."""

    def __init__(self, view: TilesView, row: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        ctx = view.ctx
        t = ctx.t
        self.setWindowTitle(t("hub.compareTitle", good=ctx.name(row["product"]), tier=ctx.name(row["level"])))
        self.resize(980, 420)
        layout = QVBoxLayout(self)
        references = view.references()
        values = " · ".join(f"{html.escape(view.region_name(r))} {fmt(ref.per_tile, 2)}" for r, ref in references.items())
        head = label(
            t(
                "hub.compareIntro",
                gained=fmt(row["residentsPerTon"], 0),
                residences=fmt(row["residencesPerTon"], 1),
                residents=fmt(row["needResidents"], 0),
                values=values,
            ),
            wrap=True,
        )
        head.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(head)
        variants = view.variants(row)
        table = QTableWidget(len(variants), 7)
        setup_table(table, sortable=False)
        self.tips = StickyToolTips(table, t("hub.tipPin"))
        table.setHorizontalHeaderLabels(
            [
                t("hub.variant"),
                t("hub.variantTiles"),
                t("hub.variantLost"),
                t("hub.netGain"),
                t("public.breakEven"),
                t("hub.balanced"),
                t("hub.balancedNet"),
            ]
        )
        for column, tip in (
            (3, "hub.netGainHeaderTip"),
            (4, "hub.breakEvenHeaderTip"),
            (5, "hub.balancedHeaderTip"),
            (6, "hub.balancedHeaderTip"),
        ):
            header = table.horizontalHeaderItem(column)
            if header is not None:
                header.setToolTip(t(tip))
        best = max((v[2].net for v in variants), default=0.0)
        for r, (text, chain, land, whole) in enumerate(variants):
            name = QTableWidgetItem(text)
            name.setToolTip(self.steps(view, chain, row["region"]))
            if abs(land.net - best) < 1e-6:
                name.setForeground(QColor(theme.GOLD))
            table.setItem(r, 0, name)
            tiles = QTableWidgetItem(view.tiles_text(land.tiles).replace(", ", "\n"))  # a region per line
            tiles.setToolTip(self.steps(view, chain, row["region"]))
            table.setItem(r, 1, tiles)
            table.setItem(r, 2, _sortable(land.lost, 0))
            net = _sortable(land.net, 0, theme.GREEN if land.net >= 0 else theme.RED)
            net.setText(fmt(land.net, 0, sign=True))
            net.setToolTip(view.net_tip({**row, "land": land}))
            table.setItem(r, 3, net)
            table.setItem(r, 4, view.break_even_item({**row, "land": land}))
            summary = QTableWidgetItem(view.balanced_summary(whole).replace(" · ", "\n") if whole is not None else "–")
            if whole is not None:
                summary.setToolTip(view.balanced_tip(whole))
            table.setItem(r, 5, summary)
            table.setItem(r, 6, view.balanced_item(whole, row))
        layout.addWidget(table, 1)
        layout.addWidget(label(t("hub.compareNote") + " " + t("hub.landProducers"), "dim", wrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.table = table
        self._fit()

    WRAPPED: ClassVar[dict[int, int]] = {0: 300, 1: 140, 5: 220}  # text columns: the most they get before wrapping

    def _fit(self) -> None:
        """No horizontal scrolling: titles in two lines, the text columns wrapped, the window as wide as the table
        (at most 95 % of the screen; beyond, the chain names wrap more)."""
        table = self.table
        header = table.horizontalHeader()
        table.setWordWrap(True)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for column in range(table.columnCount()):
            item = table.horizontalHeaderItem(column)
            if item is not None:
                item.setText(wrap_title(item.text(), 2))
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.resizeColumnsToContents()
        for column, most in self.WRAPPED.items():
            table.setColumnWidth(column, min(table.columnWidth(column), most))
        layout = self.layout()
        margins = layout.contentsMargins() if layout is not None else None
        sides = margins.left() + margins.right() if margins is not None else 24
        chrome = 2 * table.frameWidth() + table.verticalScrollBar().sizeHint().width() + sides
        needed = sum(table.columnWidth(c) for c in range(table.columnCount())) + chrome
        screen = self.screen().availableGeometry() if self.screen() else None
        widest = int(screen.width() * 0.95) if screen is not None else needed
        if needed > widest:
            table.setColumnWidth(0, max(140, table.columnWidth(0) - (needed - widest)))
            needed = widest
        table.resizeRowsToContents()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)  # a wider window widens the chain names
        rows = header.height() + sum(table.rowHeight(r) for r in range(table.rowCount())) + 2 * table.frameWidth()
        tallest = int(screen.height() * 0.9) if screen is not None else 900
        height = min(tallest, self.sizeHint().height() - table.sizeHint().height() + rows + 8)
        self.resize(needed, max(height, 320))

    @staticmethod
    def steps(view: TilesView, chain: ChainNode, region: str | None = None) -> str:
        """The chain's buildings, indented, with their count and region."""
        lines = []

        def walk(node: ChainNode, depth: int) -> None:
            if node.factory is not None and node.buildings > 0:
                stands = node.region or region
                where = view.region_name(stands) if stands else ""
                lines.append(
                    "    " * depth
                    + f"{fmt(node.buildings, 2)} × {view.ctx.name(node.factory.guid)}"
                    + (f" – {where}" if where else "")
                    + (" – " + view.ctx.t("hub.swappedBy", item=view.ctx.name(node.item)) if node.item else "")
                )
            elif node.factory is None:
                lines.append("    " * depth + f"{view.ctx.name(node.product)} ⇄")
            for child in node.children:
                walk(child, depth + 1)

        walk(chain, 0)
        return "\n".join(lines)


# ---------------------------------------------------------------------- trade

_PHASE_RE = re.compile(r"^(Early|Mid|Late|End|Post) Game Phase")
# game phases of the traders: Latium / Albion ("Mid Game Phase Roman") and Aegyptus ("Egyptian Early Mid Game")
_PHASE_RANKS = {"Early": 1, "Mid": 2, "Late": 3, "End": 4, "Post": 5}
_EGYPT_PHASE_RE = re.compile(r"^Egyptian (Early Mid|Late Mid|Early|Mid|Late) Game")
_EGYPT_PHASE_RANKS = {"Early": 1, "Early Mid": 2, "Mid": 3, "Late Mid": 4, "Late": 5}
# the global progress levels (a pirate's fleet in Aegyptus): on the Aegyptus scale above
_PROGRESS_RE = re.compile(r"^(EarlyMid|LateMid|Early|Mid|Late|End)Game$")
_PROGRESS_RANKS = {"Early": 1, "EarlyMid": 2, "Mid": 3, "LateMid": 4, "Late": 5, "End": 6}
_COMPARISON = {"AtLeast": "≥", "MoreThan": ">", "AtMost": "≤", "LessThan": "<", "Equal": "="}
GOVERNOR_PHASES = ["EarlyGame", "EarlyMidGame", "MidGame", "LateMidGame", "LateGame", "EndGame"]


def product_price(ctx: AppContext, product: int, profile: str) -> float:
    """Price per ton when the NPC (``ThirdParty`` / ``SecondParty``) sells the good to you."""
    return ctx.engine().trade_price(product, profile)


@dataclass
class BundlePhase:
    """One game phase of a trader's sell budget: the budget a ship spends at a docking and the goods on offer (product ->
    the most the trader's stock holds; None: no limit)."""

    text: str
    budget: float  # per ship and docking
    goods: dict[int, float | None]
    ships: int = 1  # the trader's trade fleet in this phase
    refill: dict[int, float | None] = field(default_factory=dict)  # product -> t/min the stock refills (None: no limit)


class BundleDialog(QDialog):
    """Choose which goods a ship buys with its budget at a docking (tons) for a game phase, and see how many residences
    the tiles they save would hold (``minutes`` between two visits at an island)."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        title: str,
        profile: str,
        phases: list[BundlePhase],
        start: int,
        bundle: dict[int, float],
        residences: dict[int, float],
        minutes: float,
        tier: str,
        parent=None,
    ):
        super().__init__(parent)
        self.ctx = ctx
        self.icons = icons
        self.profile = profile
        self.phases = phases
        self.values = dict(bundle)  # tons per good, kept while switching phases
        self.residences = residences  # residences per t/min of the good (tiles its chain needs)
        self.minutes = minutes
        self.tier = tier
        self.setWindowTitle(title)
        self.resize(1040, 720)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(label(ctx.t("trade.bundlePhase")))
        self.phase = QComboBox()
        for phase in phases:
            self.phase.addItem(ctx.t("trade.bundlePhaseItem", phase=phase.text, budget=fmt(phase.budget, 0), ships=phase.ships))
        self.phase.setCurrentIndex(max(0, min(start, len(phases) - 1)))
        row.addWidget(self.phase, 1)
        layout.addLayout(row)
        self.info = label("", "subtitle", wrap=True)
        layout.addWidget(self.info)
        self.table = QTableWidget(0, 7)
        setup_table(self.table, sortable=False)
        self.table.setIconSize(QSize(24, 24))
        self.table.setHorizontalHeaderLabels(
            [
                ctx.t("game.goods"),
                ctx.t("trade.price"),
                ctx.t("trade.limit"),
                ctx.t("trade.tons"),
                ctx.t("trade.cost"),
                ctx.t("trade.residences", tier=tier),
                "",
            ]
        )
        stock_header = self.table.horizontalHeaderItem(2)
        if stock_header is not None:
            stock_header.setToolTip(ctx.t("trade.stockTip"))
        self.spins: dict[int, QDoubleSpinBox] = {}
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.phase.currentIndexChanged.connect(self._fill)
        self._fill()

    def _fill(self) -> None:
        """The goods of the chosen phase (capped at the trader's stock)."""
        goods = self.phases[self.phase.currentIndex()].goods if self.phases else {}
        products = sorted(goods, key=self.ctx.data.product_order)
        self.table.setRowCount(len(products))
        self.spins = {}
        for row, product in enumerate(products):
            limit = goods[product]
            self.table.setItem(row, 0, _text_item(self.ctx.name(product), self.icons.icon(product, 24)))
            self.table.setItem(row, 1, _sortable(product_price(self.ctx, product, self.profile), 0))
            self.table.setItem(row, 2, _sortable(limit, 1) if limit is not None else _text_item("∞"))
            spin = QDoubleSpinBox()
            spin.setRange(0, limit if limit is not None else 100000)
            spin.setDecimals(1)
            spin.setValue(self.values.get(product, 0.0))
            spin.valueChanged.connect(lambda value, p=product: (self.values.__setitem__(p, value), self._update()))
            self.table.setCellWidget(row, 3, spin)
            self.table.setItem(row, 4, _sortable(0, 0))
            self.table.setItem(row, 5, _sortable(0, 1))
            maximum = QPushButton(self.ctx.t("trade.max"))
            maximum.setToolTip(self.ctx.t("trade.maxTip"))
            maximum.setCursor(Qt.CursorShape.PointingHandCursor)
            maximum.clicked.connect(lambda _=False, p=product: self._max(p))
            maximum.setMinimumWidth(maximum.fontMetrics().horizontalAdvance(maximum.text()) + 28)
            self.table.setCellWidget(row, 6, maximum)
            self.spins[product] = spin
        header = self.table.horizontalHeader()
        # every column as wide as its content (goods names, costs of any length); the free space after the stock
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._update()

    def _max(self, product: int) -> None:
        """As many tons of the good as the budget left over (and the trader's stock) allows."""
        price = product_price(self.ctx, product, self.profile)
        spin = self.spins[product]
        if price <= 0:
            return
        budget = self.phases[self.phase.currentIndex()].budget if self.phases else 0.0
        others = sum(s.value() * product_price(self.ctx, p, self.profile) for p, s in self.spins.items() if p != product)
        spin.setValue(max(0.0, min(spin.maximum(), (budget - others) / price)))

    def _update(self) -> None:
        total = residences = 0.0
        for row, (product, spin) in enumerate(self.spins.items()):
            cost = spin.value() * product_price(self.ctx, product, self.profile)
            houses = spin.value() / self.minutes * self.residences.get(product, 0.0)
            total += cost
            residences += houses
            for column, text in ((4, fmt(cost, 0)), (5, fmt(houses, 1))):
                cell = self.table.item(row, column)
                if cell is not None:
                    cell.setText(text)
        phase = self.phases[self.phase.currentIndex()] if self.phases else BundlePhase("", 0.0, {})
        left = phase.budget - total
        self.info.setText(
            self.ctx.t("trade.bundleInfo", budget=fmt(phase.budget, 0), spent=fmt(total, 0), left=fmt(left, 0))
            + "<br>"
            + self.ctx.t("trade.bundleFleet", ships=phase.ships, minutes=fmt(self.minutes, 1))
            + "<br>"
            + self.ctx.t("trade.bundleResidences", residences=fmt(residences, 1), tier=self.tier)
        )
        self.info.setStyleSheet(f"color: {theme.RED};" if left < -0.5 else "")

    def bundle(self) -> dict[int, float]:
        """The goods of the chosen phase (others are not on offer there)."""
        return {product: spin.value() for product, spin in self.spins.items() if spin.value() > 0}


def _from_quest(unlock: dict[str, Any] | None) -> bool:
    """An unlock a quest gives (not a game phase)."""
    return bool(((unlock or {}).get("requirement") or {}).get("quest"))


class HarbourDialog(QDialog):
    """A governor's harbour of the plan: its name, and for a harbour besides the main one its region and what it
    gives per good (t/min; 0 = nothing). The main harbour's rates follow the Trade page's phase and region."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        source: GovernorSource,
        offered: dict[int, float],
        rates: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.ctx, self.source, self.rates = ctx, source, rates
        t = ctx.t
        self.setWindowTitle(t("trade.harbourDialogTitle"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(source.name)
        form.addRow(t("trade.harbourName"), self.name)
        self.region = region_combo(ctx, icons)
        self.region.setCurrentIndex(max(0, self.region.findData(ctx.data.session_region(source.session))))
        self.region.setEnabled(rates)
        form.addRow(t("calc.session"), self.region)
        layout.addLayout(form)
        self.spins: dict[int, QDoubleSpinBox] = {}
        if rates:
            layout.addWidget(label(t("trade.harbourRatesInfo"), "dim", wrap=True))
            goods = QFormLayout()
            for product in [*source.goods, *(p for p in offered if p not in source.goods)]:
                spin = QDoubleSpinBox()
                spin.setRange(0, 1000)
                spin.setDecimals(2)
                spin.setSuffix(" t/min")
                spin.setValue(source.goods.get(product, 0.0))
                spin.setToolTip(t("trade.harbourOffer", rate=fmt(offered.get(product, 0.0), 2)))
                goods.addRow(ctx.name(product), spin)
                self.spins[product] = spin
            layout.addLayout(goods)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self) -> None:
        source = self.source
        source.name = self.name.text().strip()
        if not self.rates:
            return
        session = session_for_region(self.ctx, self.region.currentData() or "Roman")
        if session != source.session:
            source.session, source.map_slot = session, None  # another province: place it again
        source.goods = {p: spin.value() for p, spin in self.spins.items() if spin.value() > 0}


class TradeView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, tiles: TilesView):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.tiles = tiles
        self.trader: dict[str, Any] | None = None
        self._harbour_key: str | None = None  # a harbour just added: chosen in the harbour list
        self._unlock_requirements: dict[int, dict[str, Any]] | None = None
        root = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)
        self.list = QListWidget()
        self.list.setIconSize(QSize(48, 48))
        self.list.currentItemChanged.connect(self._selected)
        splitter.addWidget(self.list)

        right = QWidget()
        rl = QVBoxLayout(right)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(right)
        head = QHBoxLayout()
        self.portrait = QLabel()
        self.title = label("", "title")
        self.region_label = label("", "subtitle")
        head.addWidget(self.portrait)
        head.addWidget(self.title)
        head.addWidget(self.region_label)
        head.addStretch(1)
        rl.addLayout(head)
        self.alliance = label("", wrap=True)
        rl.addWidget(self.alliance)

        controls = QFormLayout()
        self.phase = QComboBox()
        self.phase.currentIndexChanged.connect(self._phase_changed)
        self.refill = QComboBox()
        self.refill.currentIndexChanged.connect(lambda: self._difficulty_changed("TraderRefillRate", self.refill))
        self.budget = QComboBox()
        self.budget.currentIndexChanged.connect(lambda: self._difficulty_changed("TraderPassiveTradeBudget", self.budget))
        # does the trader sell only the goods in his stock (passive trade) or every good?
        self.stock = QComboBox()
        self.stock.currentIndexChanged.connect(lambda: self._difficulty_changed("TraderPassiveTradeStock", self.stock))
        self.governor_region = region_combo(ctx, icons)
        self.governor_region.currentIndexChanged.connect(lambda _=0: self._governor_region_changed())
        self.phase_label, self.refill_label, self.budget_label, self.stock_label = label(""), label(""), label(""), label("")
        self.region_row_label = label("")
        controls.addRow(self.phase_label, self.phase)
        controls.addRow(self.refill_label, self.refill)
        controls.addRow(self.budget_label, self.budget)
        controls.addRow(self.stock_label, self.stock)
        controls.addRow(self.region_row_label, self.governor_region)
        self.controls = controls
        rl.addLayout(controls)

        self.offered_title = label("", "section")
        rl.addWidget(self.offered_title)
        self.offered = QTableWidget(0, 6)
        self.offered.setIconSize(QSize(28, 28))
        setup_table(self.offered)
        self.offered.itemChanged.connect(self._buy_toggled)
        self._tier_name = "–"
        self._houses_per_tile = 0.0  # fully supplied residences of the top tier per tile
        rl.addWidget(self.offered)
        self.offered_total = label("", "dim", wrap=True)
        rl.addWidget(self.offered_total)
        self.quest_title = label("", "section")
        rl.addWidget(self.quest_title)
        self.quest_rows = QVBoxLayout()
        rl.addLayout(self.quest_rows)
        # a governor's main harbour: buy what the governor produces with an own trade route
        self.harbour_title = label("", "section")
        rl.addWidget(self.harbour_title)
        self.harbour_note = label("", "dim", wrap=True)
        rl.addWidget(self.harbour_note)
        # the governor's harbours in the plan (the main one and others, e.g. one per island) and what to do with one
        pick_row = QHBoxLayout()
        self.harbour_pick = QComboBox()
        self.harbour_pick.currentIndexChanged.connect(lambda _=0: self._update_harbour())
        self.harbour_button = QPushButton()
        self.harbour_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.harbour_button.clicked.connect(self._add_harbour)
        self.harbour_edit = QPushButton()
        self.harbour_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.harbour_edit.clicked.connect(self._edit_harbour)
        self.harbour_remove = QPushButton()
        self.harbour_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.harbour_remove.clicked.connect(self._remove_harbour)
        for widget in (self.harbour_pick, self.harbour_button, self.harbour_edit, self.harbour_remove):
            pick_row.addWidget(widget)
        pick_row.addStretch(1)
        rl.addLayout(pick_row)
        harbour_row = QHBoxLayout()
        self.harbour_deliver = QPushButton()
        self.harbour_deliver.setCursor(Qt.CursorShape.PointingHandCursor)
        self.harbour_deliver.clicked.connect(self._deliver_ticked)
        self.harbour_target = QComboBox()
        harbour_row.addWidget(self.harbour_deliver)
        harbour_row.addWidget(self.harbour_target)
        harbour_row.addStretch(1)
        rl.addLayout(harbour_row)
        self.harbour_status = label("", wrap=True)
        self.harbour_status.setTextFormat(Qt.TextFormat.RichText)
        rl.addWidget(self.harbour_status)

        lower = QHBoxLayout()
        pref_box = QVBoxLayout()
        self.preferred_title = label("", "section")
        pref_box.addWidget(self.preferred_title)
        self.preferred = QTableWidget(0, 3)
        self.preferred.setIconSize(QSize(24, 24))
        setup_table(self.preferred)
        pref_box.addWidget(self.preferred)
        pref_box.addStretch(1)
        lower.addLayout(pref_box, 1)
        budget_box = QVBoxLayout()
        self.budget_title = label("", "section")
        budget_box.addWidget(self.budget_title)
        self.budgets = QTableWidget(0, 4)
        setup_table(self.budgets, sortable=False)
        self.budgets.cellDoubleClicked.connect(lambda row, _column: self._edit_bundle(row))
        budget_box.addWidget(self.budgets)
        self.bundle_button = QPushButton()
        self.bundle_button.clicked.connect(lambda: self._edit_bundle(self._bundle_row()))
        budget_box.addWidget(self.bundle_button)
        self.bundle_label = label("", "dim", wrap=True)
        budget_box.addWidget(self.bundle_label)
        # the trader's round: what the budget brings each island on average, and sending it to the calculator
        self.round_title = label("", "section")
        budget_box.addWidget(self.round_title)
        round_row = QHBoxLayout()
        self.round_detour_label, self.round_islands_label, self.round_visit_label = label(""), label(""), label("")
        self.round_detour = QSpinBox()
        self.round_detour.setRange(50, 400)
        self.round_detour.setSuffix(" %")
        self.round_detour.setValue(int(ctx.plan.trade_detour))
        self.round_detour.valueChanged.connect(self._round_changed)
        self.round_islands = QSpinBox()
        self.round_islands.setRange(0, 60)
        self.round_islands.setValue(ctx.plan.trade_round_islands)
        self.round_islands.valueChanged.connect(self._round_changed)
        for widget in (self.round_detour_label, self.round_detour, self.round_islands_label, self.round_islands):
            round_row.addWidget(widget)
        round_row.addStretch(1)
        budget_box.addLayout(round_row)
        # the time the game's statistics show replaces the estimate
        visit_row = QHBoxLayout()
        self.round_visit = QDoubleSpinBox()
        self.round_visit.setRange(0.0, 999.0)
        self.round_visit.setDecimals(1)
        self.round_visit.setSuffix(" min")
        self.round_visit.setKeyboardTracking(False)
        self.round_visit.valueChanged.connect(self._visit_changed)
        visit_row.addWidget(self.round_visit_label)
        visit_row.addWidget(self.round_visit)
        visit_row.addStretch(1)
        budget_box.addLayout(visit_row)
        self.round_label = label("", wrap=True)
        self.round_label.setTextFormat(Qt.TextFormat.RichText)
        budget_box.addWidget(self.round_label)
        send_row = QHBoxLayout()
        self.send_button = QPushButton()
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.clicked.connect(self._send_budget)
        self.unsend_button = QPushButton()
        self.unsend_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.unsend_button.clicked.connect(self._unsend_budget)
        send_row.addWidget(self.send_button)
        send_row.addWidget(self.unsend_button)
        send_row.addStretch(1)
        budget_box.addLayout(send_row)
        budget_box.addStretch(1)
        lower.addLayout(budget_box, 1)
        rl.addLayout(lower)

        compare = Panel()
        cl = QVBoxLayout(compare)
        self.compare_title = label("", "section")
        cl.addWidget(self.compare_title)
        row = QHBoxLayout()
        self.island_tiles = QSpinBox()
        self.island_tiles.setRange(0, 1_000_000)
        self.island_tiles.setSingleStep(500)
        self.island_tiles.setValue(4000)
        self.island_tiles.valueChanged.connect(lambda _=0: self._update_totals())
        self.tiles_label = label("")
        row.addWidget(self.tiles_label)
        row.addWidget(self.island_tiles)
        row.addStretch(1)
        cl.addLayout(row)
        self.compare_result = label("", wrap=True)
        cl.addWidget(self.compare_result)
        self.compare = compare
        rl.addWidget(compare)
        rl.addStretch(1)
        splitter.addWidget(scroll)
        splitter.setSizes([260, 1200])

        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(RefreshWhenShown(self, self._plan_changed).changed)
        self.retranslate()

    # ------------------------------------------------------------------ helpers

    def _remembered_phase(self, guid: int, default: int) -> int:
        index = int(self.ctx.settings.get("trade_phases", {}).get(str(guid), default))
        return index if 0 <= index < self.phase.count() else default

    def _phase_changed(self) -> None:
        if self.trader:
            self.ctx.settings.setdefault("trade_phases", {})[str(self.trader["guid"])] = self.phase.currentIndex()
            self.ctx.save_settings()
        if self._sync_sent():
            self.ctx.plan_modified()
        self.refresh()

    def _production_region(self, product: int, preferred: str | None) -> str:
        """Region whose buildings can produce ``product`` (preferred region first)."""
        producers = self.ctx.data.producers.get(product, [])
        if preferred and any(preferred in f.regions for f in producers):
            return preferred
        for factory in producers:
            if factory.regions:
                return factory.regions[0]
        return preferred or "Roman"

    def _difficulty_changed(self, category: str, combo: QComboBox) -> None:
        value = combo.currentData()
        if value and self.ctx.plan.difficulty.get(category) != value:
            self.ctx.plan.difficulty[category] = value
            self._sync_sent()
            self.ctx.plan_modified()
        else:
            self.refresh()

    def _plan_changed(self) -> None:
        engine = self.ctx.engine()
        for combo, category in self._difficulty_combos():
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(engine.difficulty_choice(category))))
            combo.blockSignals(False)
        self.refresh()

    def _difficulty_combos(self) -> list[tuple[QComboBox, str]]:
        return [
            (self.refill, "TraderRefillRate"),
            (self.budget, "TraderPassiveTradeBudget"),
            (self.stock, "TraderPassiveTradeStock"),
        ]

    @property
    def is_governor(self) -> bool:
        return bool(self.trader) and self.trader.get("profileType") == "SecondParty"

    def _bundles(self) -> dict[str, dict[str, float]]:
        return self.ctx.settings.setdefault("trade_bundles", {})

    def _bundle(self) -> dict[int, float]:
        if not self.trader:
            return {}
        return {int(k): float(v) for k, v in self._bundles().get(str(self.trader["guid"]), {}).items()}

    def visit_minutes(self) -> float:
        """Minutes between two ships of the trader at an island: the time entered from the game's statistics, else the
        round divided by the fleet."""
        guid = (self.trader or {}).get("guid")
        manual = self.ctx.plan.trader_visits.get(guid) if guid is not None else None
        if manual:
            return manual
        return visit_minutes(self._fleet(), self._round_size(), self.ctx.plan.trade_detour)

    @property
    def _budget_factor(self) -> float:
        """Trader budgets are defined per balance period (30 min): x4 is the budget a ship spends at a docking, as the
        game shows it (500 x 4 = 2,000 in the post game at the highest setting)."""
        if self.is_governor:
            return 1.0
        passive = self.ctx.data.trade.get("passiveTrade", {})
        balance = passive.get("balanceCalculationSeconds") or 1800.0
        return (passive.get("historySeconds") or balance) / balance

    @staticmethod
    def _phase_rank(unlock: dict[str, Any] | None) -> int:
        """Order of a trader's game phase: start 0, then early 1 ... post 5 (Aegyptus: early 1 ... late 5)."""
        name = (unlock or {}).get("name") or ""
        if match := _PHASE_RE.match(name):
            return _PHASE_RANKS[match.group(1)]
        if match := _EGYPT_PHASE_RE.match(name):
            return _EGYPT_PHASE_RANKS[match.group(1)]
        if match := _PROGRESS_RE.match(name):
            return _PROGRESS_RANKS[match.group(1)]
        return 0

    def _budget_rank(self, row: int) -> int:
        """Game phase of a budget row. Rows without unlocks (Aegyptus) go with the trade ship slots in order: Heron's
        row i with his i-th ship (early, early mid, ...), Kandis' second row with his second ship (mid game) - an
        assumption, the files name no phase there; without slots they count in order."""
        budgets = self._budget_rows()
        if budgets and all(not b.get("unlock") for b in budgets):
            slots = (self.trader or {}).get("tradeShips") or []
            return self._phase_rank(slots[row].get("unlock")) if 0 <= row < len(slots) else row
        return self._phase_rank(budgets[row].get("unlock")) if 0 <= row < len(budgets) else 0

    def trader_phases(self) -> list[dict[str, Any]]:
        """A trader's game phases, from his stock, fleet and budgets together: the lists have phases the others lack
        (Diana's stock ends in the late game, her budget and fleet still grow until the post game; the budgets in Aegyptus
        name no phases, the fleet does)."""
        trader = self.trader or {}
        phases: dict[int, dict[str, Any] | None] = {}
        for phase in self._regular_stock():
            phases[self._phase_rank(phase.get("unlock"))] = phase.get("unlock")
        budgets = list(enumerate(self._budget_rows()))
        # the unlocks of stock and budgets name their requirements best, then those of the fleet
        for row, budget in budgets:
            if budget.get("unlock"):
                phases.setdefault(self._budget_rank(row), budget["unlock"])
        for slot in trader.get("tradeShips") or []:
            phases.setdefault(self._phase_rank(slot.get("unlock")), slot.get("unlock"))
        for row, budget in budgets:
            phases.setdefault(self._budget_rank(row), budget.get("unlock"))
        return [{"rank": rank, "unlock": unlock} for rank, unlock in sorted(phases.items())]

    def _regular_stock(self) -> list[dict[str, Any]]:
        """The stock per game phase, without what a quest adds."""
        return [phase for phase in (self.trader or {}).get("offeredGoods", []) if not _from_quest(phase.get("unlock"))]

    def _quest_stock(self) -> list[dict[str, Any]]:
        """The goods quests add to the trader's stock, whatever the game phase."""
        return [phase for phase in (self.trader or {}).get("offeredGoods", []) if _from_quest(phase.get("unlock"))]

    def _stock_goods(self, rank: int) -> list[dict[str, Any]]:
        """What the trader sells in a game phase: the latest stock reached, and the goods of quests."""
        regular = self._regular_stock()
        stock = [phase for phase in regular if self._phase_rank(phase.get("unlock")) <= rank] or regular[:1]
        goods = list(stock[-1]["goods"]) if stock else []
        listed = {g["product"] for g in goods}
        for phase in self._quest_stock():
            for good in phase["goods"]:
                if good["product"] not in listed:
                    listed.add(good["product"])
                    goods.append(good)
        return goods

    def _quest_products(self) -> set[int]:
        """Goods only a quest adds to the trader's stock."""
        regular = {g["product"] for phase in self._regular_stock() for g in phase["goods"]}
        return {g["product"] for phase in self._quest_stock() for g in phase["goods"]} - regular

    def _selected_rank(self) -> int:
        """The game phase chosen in the dropdown."""
        phases = self.trader_phases()
        index = self.phase.currentData()
        return phases[index]["rank"] if phases and index is not None and 0 <= index < len(phases) else 0

    def _fleet(self) -> int:
        """The trader's ships in the chosen phase (the start budget also covers the early game, when the first ship sails)."""
        if self.is_governor:
            return int(((self.trader or {}).get("fleet") or {}).get(GOVERNOR_PHASES[max(0, self.phase.currentIndex())], 1))
        return self._ships(max(self._selected_rank(), 1))

    def _ships(self, rank: int) -> int:
        """Trade ships of the trader in a game phase: each carries the passive trade budget."""
        slots = (self.trader or {}).get("tradeShips") or []
        return sum(1 for slot in slots if self._phase_rank(slot.get("unlock")) <= rank) if slots else 1

    def _default_budget_row(self) -> int:
        """The budget row of the phase chosen above (traders: the last budget phase reached by the chosen phase of
        the offered goods - the two lists have different phases)."""
        budgets = self._budget_rows()
        if not budgets:
            return 0
        if self.is_governor:
            return min(max(0, self.phase.currentIndex()), len(budgets) - 1)
        rank = self._selected_rank()
        reached = [r for r in range(len(budgets)) if self._budget_rank(r) <= rank]
        return reached[-1] if reached else 0

    def _bundle_row(self) -> int:
        """The entry of ``_bundle_phases`` for the phase chosen above: a governor's budget row, a trader's game phase."""
        if self.is_governor:
            return self._default_budget_row()
        index = self.phase.currentData()
        return index if isinstance(index, int) and 0 <= index < len(self.trader_phases()) else 0

    def _current_budget(self) -> float:
        budgets = self._budget_rows()
        return budgets[self._default_budget_row()]["sell"] if budgets else 0.0

    def _budget_rows(self) -> list[dict[str, Any]]:
        """Budget per game phase for the selected passive trade budget setting."""
        trader = self.trader or {}
        setting = self.budget.currentData() or ""
        if self.is_governor:
            rows = []
            for phase in GOVERNOR_PHASES:
                budget = (trader.get("activeTradeBudgets", {}).get(phase) or {}).get(setting)
                if budget:
                    rows.append({"phase": phase, "buy": budget["buy"], "sell": budget["sell"]})
            return rows
        factor = self._budget_factor
        return [
            {"unlock": b.get("unlock"), "buy": b["buy"] * factor, "sell": b["sell"] * factor}
            for b in trader.get("budgets", {}).get(setting, [])
        ]

    def _bundle_phases(self) -> list[BundlePhase]:
        """Per game phase (a governor: per budget phase): the sell budget and the goods the trader sells then. With the
        "Normal" passive trade stock only the goods of his stock, at most what it holds and refills; "Unlimited": every
        good. A trader's phases come from his stock, fleet and budgets together (the pirates' budgets change only once,
        their stock and fleet in later phases too)."""
        trader = self.trader or {}
        unsellable = set(self.ctx.data.trade.get("unsellableGoods", []))
        phases: list[BundlePhase] = []
        if self.is_governor:
            for budget in self._budget_rows():
                offers = (trader.get("passiveTrades", {}).get(budget["phase"]) or {}).get("offers", [])
                sold = [g for g in offers if g["product"] not in unsellable]
                goods: dict[int, float | None] = {g["product"]: g.get("limit") or None for g in sold}
                rates: dict[int, float | None] = {g["product"]: self._governor_rate(g) for g in sold}
                ships = int((trader.get("fleet") or {}).get(budget["phase"], 1))
                phases.append(BundlePhase(self.ctx.t(f"trade.governorPhase.{budget['phase']}"), budget["sell"], goods, ships, rates))
            return phases
        every = self.ctx.engine().difficulty_choice("TraderPassiveTradeStock") == "AllGoods"
        refill_option = self.ctx.data.option("TraderRefillRate", self.refill.currentData() or "")
        refill = (refill_option or {}).get("values", {}).get("RefillRatePercent", 100.0) / 100.0
        budgets = self._budget_rows()
        for entry in self.trader_phases():
            rank = entry["rank"]
            reached = [r for r in range(len(budgets)) if self._budget_rank(r) <= rank]
            budget = budgets[reached[-1] if reached else 0] if budgets else {"sell": 0.0}
            if every:
                goods = {p: None for p, d in self.ctx.data.products.items() if d.get("basePrice") and not d["isAbstract"]}
                rates = dict(goods)
            else:
                listed = self._stock_goods(rank)
                goods = {g["product"]: g.get("limit") for g in listed}
                rates = {g["product"]: g["perMinute"] * refill for g in listed}
            goods = {p: v for p, v in goods.items() if p and p not in unsellable}
            rates = {p: v for p, v in rates.items() if p in goods}
            # the start budget also covers the early game, when the first ship sails
            phases.append(BundlePhase(self.phase_name(entry["unlock"]), budget["sell"], goods, self._ships(max(rank, 1)), rates))
        return phases

    def allowed_regions(self) -> list[str]:
        """Where the trader's ships call: a trader's regions; the regions a governor may settle in."""
        trader = self.trader or {}
        if trader.get("regions"):
            return list(trader["regions"])
        forbidden = trader.get("forbiddenRegions") or []
        return [
            r["id"]
            for r in self.ctx.data.regions.values()
            if self.ctx.data.levels_for_region(r.get("id") or "") and r["id"] not in forbidden
        ]

    def _region_islands(self) -> int:
        """Islands of the plan the trader's ships call at."""
        regions = self.allowed_regions()
        return sum(1 for island in self.ctx.plan.islands if self.ctx.data.session_region(island.session) in regions)

    def _round_size(self) -> int:
        return self.ctx.plan.trade_round_islands or max(1, self._region_islands())

    def _current_trade(self) -> PassiveTrade:
        """The chosen game phase's fleet, stock and the goods of the budget screen."""
        phases = self._bundle_phases()
        row = self._bundle_row()
        phase = phases[row] if 0 <= row < len(phases) else BundlePhase("", 0.0, {})
        return PassiveTrade(
            regions=self.allowed_regions(),
            tons=self._docking_tons(phase.budget),
            refill=phase.refill,
            limits=phase.goods,
            ships=self._fleet(),
            profile="SecondParty" if self.is_governor else "ThirdParty",
        )

    def _round_estimate(self) -> list[GoodEstimate]:
        """What the goods of the budget screen bring each island of the round."""
        trade = self._current_trade()
        return estimate(trade.tons, trade.refill, trade.limits, self._round_size(), self.visit_minutes())

    def _docking_tons(self, budget: float) -> dict[int, float]:
        """The goods of the budget screen a ship can pay for at a docking: an amount over the phase's budget shrinks."""
        tons = self._bundle()
        profile = "SecondParty" if self.is_governor else "ThirdParty"
        cost = sum(amount * product_price(self.ctx, product, profile) for product, amount in tons.items())
        scale = budget / cost if budget > 0 and cost > budget else 1.0
        return {product: amount * scale for product, amount in tons.items()}

    def _sync_sent(self) -> bool:
        """A trade already sent to the calculator follows the page; True if there was one."""
        guid = (self.trader or {}).get("guid")
        synced = False
        if guid in self.ctx.plan.governor_sources:
            self.ctx.plan.governor_sources[guid] = self._harbour_source()
            synced = True
        if guid in self.ctx.plan.passive_trade:
            self.ctx.plan.passive_trade[guid] = self._current_trade()
            synced = True
        return synced

    def _governor_rate(self, offer: dict[str, Any]) -> float:
        """t/min a governor produces of a good: the fixed rate, or its producers at 100 % (in the region chosen above)."""
        if offer.get("balancing") == "ByDelta" and offer.get("deltaPerMinute"):
            return float(offer["deltaPerMinute"])
        engine, region = self._trade_engine()
        producers = self.ctx.data.producers.get(offer["product"], [])
        factory = engine.chosen_factory(None, offer["product"], region) or next(iter(producers), None)
        return float(offer.get("producers") or 0.0) * factory.per_minute if factory else 0.0

    def _harbour_source(self) -> GovernorSource:
        """The chosen game phase's production at this governor's main harbour; the map position stays within a region."""
        phases = self._bundle_phases()
        row = self._bundle_row()
        phase = phases[row] if 0 <= row < len(phases) else BundlePhase("", 0.0, {})
        guid = (self.trader or {})["guid"]
        session = session_for_region(self.ctx, self.governor_region.currentData() or "Roman")
        before = self.ctx.plan.governor_sources.get(guid)
        return GovernorSource(
            session=session,
            name=self.ctx.i18n.loca(self.trader),
            map_slot=before.map_slot if before is not None and before.session == session else None,
            goods={p: float(rate) for p, rate in phase.refill.items() if rate},
            limits=dict(phase.goods),
        )

    def _governor_region_changed(self) -> None:
        if self._sync_sent():
            self.ctx.plan_modified()
        self.refresh()

    def governor_harbours(self) -> list[tuple[str, GovernorSource]]:
        """The shown governor's harbours in the plan, by supplier id: the main harbour (synchronised with this page) and
        the others (added here or one per island from a savegame)."""
        guid = (self.trader or {}).get("guid")
        plan = self.ctx.plan
        result: list[tuple[str, GovernorSource]] = []
        if guid in plan.governor_sources:
            result.append((f"{GOVERNOR_PREFIX}{guid}", plan.governor_sources[guid]))
        result += [(key, h) for key, h in plan.harbours.items() if h.kind == "governor" and h.owner == guid]
        return result

    def _chosen_harbour(self) -> tuple[str, GovernorSource] | None:
        harbours = dict(self.governor_harbours())
        key = self.harbour_pick.currentData()
        return (key, harbours[key]) if key in harbours else None

    def _add_harbour(self) -> None:
        """The main harbour first (it follows the page's phase and region); then any number of others, starting with
        the same rates, whose name, region and rates are set with "Name and rates…"."""
        guid = (self.trader or {}).get("guid")
        if guid is None:
            return
        plan = self.ctx.plan
        source = self._harbour_source()
        if guid not in plan.governor_sources:
            plan.governor_sources[guid] = source
            key = f"{GOVERNOR_PREFIX}{guid}"
        else:
            number = 2
            while f"{GOVERNOR_PREFIX}{guid}@m{number}" in plan.harbours:
                number += 1
            key = f"{GOVERNOR_PREFIX}{guid}@m{number}"
            source.name = self.ctx.t("trade.harbourNumbered", name=self.ctx.i18n.loca(self.trader), number=number)
            source.owner = guid
            source.map_slot = None
            plan.harbours[key] = source
        self._harbour_key = key
        self.ctx.plan_modified()
        self.refresh()

    def _remove_harbour(self) -> None:
        chosen = self._chosen_harbour()
        if chosen is None:
            return
        key, _ = chosen
        if key in self.ctx.plan.harbours:
            self.ctx.plan.remove_harbour(key)
        else:
            self.ctx.plan.remove_governor_source(int(key[len(GOVERNOR_PREFIX) :]))
        self._harbour_key = None
        self.ctx.plan_modified()
        self.refresh()

    def _edit_harbour(self) -> None:
        """Name, region and t/min per good of the chosen harbour (the main harbour: its name only, its rates follow
        the page)."""
        chosen = self._chosen_harbour()
        if chosen is None:
            return
        key, source = chosen
        main = key not in self.ctx.plan.harbours
        offered = {p: r for p, r in self._harbour_source().goods.items()}
        dialog = HarbourDialog(self.ctx, self.icons, source, offered, rates=not main, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.apply()
            self.ctx.plan_modified()
            self.refresh()

    def _deliver_ticked(self) -> None:
        """The ticked goods of the list go from the chosen harbour to the chosen island, with a trade route."""
        island = self.ctx.plan.island(self.harbour_target.currentData() or "")
        chosen = self._chosen_harbour()
        if island is None or chosen is None:
            return
        key, source = chosen
        for row in range(self.offered.rowCount()):
            item = self.offered.item(row, 0)
            product = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
            if item is not None and item.checkState() == Qt.CheckState.Checked and product in source.goods:
                island.producers[product] = 0
                island.supplied_by[product] = {key: EVERYTHING}
        self.ctx.plan_modified()
        self.refresh()

    def _update_harbour(self) -> None:
        t = self.ctx.t
        widgets = (
            self.harbour_title,
            self.harbour_note,
            self.harbour_pick,
            self.harbour_button,
            self.harbour_edit,
            self.harbour_remove,
            self.harbour_target,
            self.harbour_deliver,
            self.harbour_status,
        )
        for widget in widgets:
            widget.setVisible(self.is_governor)
        if not self.is_governor or not self.trader:
            return
        plan = self.ctx.plan
        harbours = self.governor_harbours()
        # the harbour list: keep the choice (a harbour just added is chosen)
        wanted = getattr(self, "_harbour_key", None) or self.harbour_pick.currentData()
        self._harbour_key = None
        self.harbour_pick.blockSignals(True)
        self.harbour_pick.clear()
        for key, harbour in harbours:
            region = self.ctx.i18n.loca(self.ctx.data.region_by_id.get(self.ctx.data.session_region(harbour.session) or ""))
            main = key not in plan.harbours
            name = harbour.name or self.ctx.i18n.loca(self.trader)
            self.harbour_pick.addItem(f"{name} · {region}" + (f" ({t('trade.harbourMain')})" if main else ""), key)
        self.harbour_pick.setCurrentIndex(max(0, self.harbour_pick.findData(wanted)))
        self.harbour_pick.blockSignals(False)
        self.harbour_pick.setEnabled(bool(harbours))
        self.harbour_button.setText(t("trade.harbourAdd") if not harbours else t("trade.harbourAddMore"))
        self.harbour_edit.setText(t("trade.harbourEdit"))
        self.harbour_remove.setText(t("trade.harbourRemove"))
        chosen = self._chosen_harbour()
        self.harbour_edit.setEnabled(chosen is not None)
        self.harbour_remove.setEnabled(chosen is not None)
        source = chosen[1] if chosen is not None else None
        current = self.harbour_target.currentData()
        self.harbour_target.blockSignals(True)
        self.harbour_target.clear()
        for island in plan.islands:
            self.harbour_target.addItem(island.name, island.id)
        self.harbour_target.setCurrentIndex(max(0, self.harbour_target.findData(current)))
        self.harbour_target.blockSignals(False)
        self.harbour_target.setEnabled(source is not None and bool(plan.islands))
        self.harbour_deliver.setEnabled(source is not None and bool(plan.islands))
        if chosen is None or source is None:
            self.harbour_status.setText("")
            return
        key = chosen[0]
        engine = self.ctx.engine()
        results = engine.solve()
        used: dict[int, float] = {}
        for island in plan.islands:
            for product, suppliers in island.supplied_by.items():
                if key in suppliers and island.id in results:
                    split = engine.import_split(island, product, results[island.id].imports.get(product, 0.0))
                    used[product] = used.get(product, 0.0) + split.get(key, 0.0)
        lines = [t("trade.harbourPlaced") if source.map_slot else t("trade.harbourNotPlaced")]
        for product, tons in used.items():
            rate = source.goods.get(product, 0.0)
            text = t("trade.harbourUsed", good=html.escape(self.ctx.name(product)), used=fmt(tons, 2), rate=fmt(rate, 2))
            icon = icon_html(self.ctx.data.icon_of(product), 18)
            colour = theme.RED if tons > rate + 1e-6 else theme.FG_MAIN
            lines.append(f"{icon} <span style='color:{colour}'>{text}</span>")
        self.harbour_status.setText("<br>".join(lines))

    def _round_changed(self) -> None:
        self.ctx.plan.trade_detour = float(self.round_detour.value())
        self.ctx.plan.trade_round_islands = self.round_islands.value()
        self._after_round_change()

    def _visit_changed(self, value: float) -> None:
        guid = (self.trader or {}).get("guid")
        if guid is None:
            return
        if value > 0:
            self.ctx.plan.trader_visits[guid] = value
        else:
            self.ctx.plan.trader_visits.pop(guid, None)
        self._after_round_change()

    def _after_round_change(self) -> None:
        if self.ctx.plan.passive_trade:
            self.ctx.plan_modified()
        else:
            self.ctx.plan_touched()
        self.refresh()

    def _update_round(self) -> None:
        t = self.ctx.t
        guid = (self.trader or {}).get("guid")
        plan = self.ctx.plan
        self.round_islands.setSpecialValueText(t("trade.roundIslandsAuto", count=self._region_islands()))
        islands = self._round_size()
        ships = self._current_trade().ships
        estimated = visit_minutes(ships, islands, plan.trade_detour)
        self.round_visit.blockSignals(True)
        self.round_visit.setSpecialValueText(t("trade.roundVisitAuto", minutes=fmt(estimated, 1)))
        self.round_visit.setValue(plan.trader_visits.get(guid, 0.0) if guid is not None else 0.0)
        self.round_visit.blockSignals(False)
        minutes = self.visit_minutes()
        if guid in plan.trader_visits:
            lines = [t("trade.roundManual", minutes=fmt(minutes, 1), ships=ships)]
        else:
            lines = [
                t(
                    "trade.roundInfo",
                    round=fmt(round_minutes(islands, plan.trade_detour), 0),
                    islands=islands,
                    ships=ships,
                    minutes=fmt(minutes, 1),
                )
            ]
        goods = self._round_estimate()
        profile = self._current_trade().profile
        coins = sum(good.per_minute * self.ctx.engine().trade_price(good.product, profile) for good in goods)
        if coins > 0:
            lines.append(t("trade.roundCost", coins=fmt(coins, 0)))
        for good in goods:
            text = t(
                "trade.roundGood",
                good=html.escape(self.ctx.name(good.product)),
                visit=fmt(good.per_visit, 1),
                perMinute=fmt(good.per_minute, 2),
            )
            icon = icon_html(self.ctx.data.icon_of(good.product), 18)
            mark = f" <span style='color:{theme.RED}'>{html.escape(t('trade.roundLimited'))}</span>" if good.limited else ""
            lines.append(f"{icon} {text}{mark}")
        self.round_label.setText("<br>".join(lines))
        sent = guid in plan.passive_trade
        self.send_button.setText(t("trade.sendCalculator"))
        self.send_button.setVisible(not sent)
        self.send_button.setEnabled(bool(goods))
        self.unsend_button.setVisible(sent)

    def _send_budget(self) -> None:
        """The calculator covers demand with what each island gets (Calculator: Imports); it follows this page from now on."""
        if not self.trader:
            return
        self.ctx.plan.passive_trade[self.trader["guid"]] = self._current_trade()
        self.ctx.plan_modified()

    def _unsend_budget(self) -> None:
        if self.trader:
            self.ctx.plan.passive_trade.pop(self.trader["guid"], None)
            self.ctx.plan_modified()

    def select_trader(self, guid: int) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == guid:
                self.list.setCurrentRow(row)
                return

    def _residences_per_ton(self, products: set[int]) -> dict[int, float]:
        """Residences of the top tier fitting on the tiles a chain for 1 t/min of each good needs."""
        engine, region = self._trade_engine()
        return {p: self._chain_tiles(engine, region, p, 1.0) * self._houses_per_tile for p in products}

    def _edit_bundle(self, row: int) -> None:
        if not self.trader:
            return
        title = self.ctx.t("trade.bundleTitle", trader=self.ctx.i18n.loca(self.trader))
        profile = "SecondParty" if self.is_governor else "ThirdParty"
        phases = self._bundle_phases()
        residences = self._residences_per_ton({p for phase in phases for p in phase.goods})
        dialog = BundleDialog(
            self.ctx, self.icons, title, profile, phases, row, self._bundle(), residences, self.visit_minutes(), self._tier_name, self
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._bundles()[str(self.trader["guid"])] = {str(k): v for k, v in dialog.bundle().items()}
            self.ctx.save_settings()
            if self._sync_sent():
                self.ctx.plan_modified()
            self.refresh()

    # ------------------------------------------------------------------ ui

    def retranslate(self) -> None:
        t = self.ctx.t
        self.phase_label.setText(t("trade.phase"))
        self.refill_label.setText(t("difficulty.TraderRefillRate"))
        self.budget_label.setText(t("difficulty.TraderPassiveTradeBudget"))
        self.stock_label.setText(t("difficulty.TraderPassiveTradeStock"))
        self.stock.setToolTip(t("trade.stockTip"))
        self.region_row_label.setText(t("calc.session"))
        self.preferred_title.setText(t("trade.preferred"))
        self.quest_title.setText(t("trade.questTitle"))
        self.harbour_title.setText(t("trade.harbourTitle"))
        self.harbour_note.setText(t("trade.harbourNote"))
        self.harbour_deliver.setText(t("trade.harbourDeliver"))
        self.budget_title.setText(t("trade.budgets"))
        self.bundle_button.setText(t("trade.editBundle"))
        self.round_title.setText(t("trade.roundTitle"))
        self.round_detour_label.setText(t("trade.roundDetour"))
        self.round_detour.setToolTip(t("trade.roundDetourTip"))
        self.round_islands_label.setText(t("trade.roundIslands"))
        self.round_islands.setToolTip(t("trade.roundIslandsTip"))
        self.round_visit_label.setText(t("trade.roundVisit"))
        self.round_visit.setToolTip(t("trade.roundVisitTip"))
        self.send_button.setToolTip(t("trade.sendCalculatorTip"))
        self.unsend_button.setText(t("trade.removeCalculator"))
        self.compare_title.setText(t("trade.compareTitle"))
        self.tiles_label.setText(t("trade.islandTiles"))
        self.offered.setHorizontalHeaderLabels(
            [
                t("game.goods"),
                t("trade.perMinute"),
                t("trade.limit"),
                t("trade.ownBuildings"),
                t("trade.tilesSaved"),
                t("trade.residentsOnTiles"),
            ]
        )
        self.preferred.setHorizontalHeaderLabels([t("game.goods"), t("trade.priceMultiplier"), t("trade.phase")])
        self.budgets.setHorizontalHeaderLabels([t("trade.phase"), t("game.buy"), t("game.sell"), ""])
        for combo, category in self._difficulty_combos():
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for option in (self.ctx.data.difficulty_category(category) or {}).get("options", []):
                text = self.ctx.i18n.loca(option.get("loca")) if option.get("loca") else option["id"]
                if "RefillRatePercent" in option.get("values", {}):
                    text += f" ({fmt(option['values']['RefillRatePercent'], 0)}%)"
                combo.addItem(text, option["id"])
            choice = self.ctx.engine().difficulty_choice(category) or current
            combo.setCurrentIndex(max(0, combo.findData(choice)))
            combo.blockSignals(False)
        selected = self.trader["guid"] if self.trader else None
        self.list.blockSignals(True)
        self.list.clear()
        traders = self.ctx.data.trade["traders"]
        groups = (
            (t("trade.traders"), [x for x in traders if not x.get("pirate")]),
            (t("trade.pirates"), [x for x in traders if x.get("pirate")]),
            (t("trade.governors"), self.ctx.data.governors),
        )
        for heading, entries in groups:
            if not entries:
                continue
            header = QListWidgetItem(heading)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            header.setForeground(QColor(theme.GOLD_SOFT))
            self.list.addItem(header)
            for trader in entries:
                regions = ", ".join(self.ctx.i18n.loca(self.ctx.data.region_by_id.get(r)) for r in trader.get("regions", []))
                text = self.ctx.i18n.loca(trader) + (f"\n{regions}" if regions else "")
                item = QListWidgetItem(self.icons.icon(trader.get("icon"), 48), text)
                item.setData(Qt.ItemDataRole.UserRole, trader["guid"])
                self.list.addItem(item)
                if trader["guid"] == selected:
                    self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        if self.list.currentItem() is None and self.list.count() > 1:
            self.list.setCurrentRow(1)
        else:
            phase = self.phase.currentIndex()
            self._selected(self.list.currentItem())
            self.phase.setCurrentIndex(max(0, phase))

    def _known_unlocks(self) -> dict[int, dict[str, Any]]:
        """Requirement of every unlock the traders name (stock, budgets, preferred goods, fleet), by its GUID."""
        if self._unlock_requirements is None:
            found: dict[int, dict[str, Any]] = {}
            for trader in self.ctx.data.trade.get("traders", []):
                unlocks = [p.get("unlock") for p in trader.get("offeredGoods", [])]
                unlocks += [g.get("unlock") for g in trader.get("preferredGoods", [])]
                unlocks += [b.get("unlock") for rows in (trader.get("budgets") or {}).values() for b in rows]
                unlocks += [s.get("unlock") for s in trader.get("tradeShips") or []]
                for unlock in unlocks:
                    if unlock and unlock.get("guid") and unlock.get("requirement"):
                        found.setdefault(int(unlock["guid"]), unlock["requirement"])
            self._unlock_requirements = found
        return self._unlock_requirements

    def treaty_text(self) -> str:
        """Pirates trade only under a trade treaty: they start at war, the treaty can be asked for in peace or a
        defensive pact (the game's names of the treaty, the action and the states)."""
        t = self.ctx.t
        treaty = self.ctx.data.trade.get("tradeTreaty") or {}
        loca = self.ctx.i18n.loca
        name = loca(treaty["loca"]) if treaty.get("loca") else t("trade.treatyFallback")
        action = loca(treaty["action"]) if treaty.get("action") else name
        states = f" {t('trade.or')} ".join(loca(s["loca"]) if s.get("loca") else s["state"] for s in treaty.get("fromStates", []))
        icon = icon_html(self.ctx.data.icon_path(treaty.get("icon")), 20)
        return f"{icon} <b>{html.escape(name)}:</b> " + html.escape(t("trade.pirateTreaty", action=action, states=states or "?"))

    def requirement_text(self, requirement: dict[str, Any] | None) -> str:
        """What unlocks a game phase, e.g. "≥ 1 Plebeians", "> 1 × Plebeian Residence", "Population ≥ 7,500"."""
        t = self.ctx.t
        if not requirement:
            return ""
        if requirement.get("quest"):
            return t("trade.reqQuest")
        parts: list[str] = []
        for condition in requirement.get("conditions", []):
            counter = condition.get("counter")
            if counter == "Unlocked" and not condition.get("loca"):
                # another unlock: a game phase reads as its own requirement; feature switches without a name (the
                # trader fleets, on in every non-campaign game) are left out
                inner = self._known_unlocks().get(condition.get("context") or -1)
                text = self.requirement_text(inner) if inner and inner is not requirement else ""
                if text:
                    parts.append(text)
                continue
            name = self.ctx.i18n.loca(condition["loca"]) if condition.get("loca") else self.ctx.name(condition.get("context"))
            op = _COMPARISON.get(condition.get("op") or "AtLeast", "≥")
            amount = fmt(condition.get("amount") or 0, 0)
            if counter == "Unlocked":
                parts.append(t("trade.reqUnlocked", name=name))
            elif counter == "PopulationTotal":
                parts.append(f"{t('game.population')} {op} {amount}")
            elif counter == "PopulationByLevel":
                parts.append(f"{op} {amount} {name}")
            else:  # ObjectCount: buildings (residences, the Colosseum)
                parts.append(f"{op} {amount} × {name}")
        joiner = f" {t('trade.or')} " if requirement.get("mode") == "any" else " + "
        return joiner.join(parts)

    def governor_requirement(self, phase: str) -> str:
        """The player's progress level of the selected region (falls back to the global one)."""
        levels = self.ctx.data.trade.get("progressLevels", {})
        regional = levels.get(self.governor_region.currentData() or "") or levels.get("Meta") or {}
        return self.requirement_text(regional.get(phase))

    @staticmethod
    def with_requirement(text: str, requirement: str) -> str:
        return f"{text} – {requirement}" if requirement else text

    def _phase_texts(self) -> list[str]:
        """Dropdown entries: phase name and what unlocks it."""
        if self.is_governor:
            return [self.with_requirement(self.ctx.t(f"trade.governorPhase.{p}"), self.governor_requirement(p)) for p in GOVERNOR_PHASES]
        return [
            self.with_requirement(self.phase_name(phase["unlock"]), self.requirement_text((phase["unlock"] or {}).get("requirement")))
            for phase in self.trader_phases()
        ]

    def _update_phase_texts(self) -> None:
        texts = self._phase_texts()
        for index, text in enumerate(texts[: self.phase.count()]):
            self.phase.setItemText(index, text)
            self.phase.setItemData(index, text, Qt.ItemDataRole.ToolTipRole)
        self.phase.setToolTip(self.phase.currentText())
        # the popup shows the entries in full, the closed box may elide them
        widest = max((self.phase.fontMetrics().horizontalAdvance(text) for text in texts), default=0)
        self.phase.view().setMinimumWidth(widest + 40)

    def phase_name(self, unlock: dict[str, Any] | None) -> str:
        if not unlock:
            return self.ctx.t("trade.phaseStart")
        name = unlock.get("name") or ""
        match = _PHASE_RE.match(name)
        if match:
            return self.ctx.t(f"trade.phase{match.group(1)}")
        if _PROGRESS_RE.match(name):
            return self.ctx.t(f"trade.governorPhase.{name}")
        if unlock.get("loca"):
            return self.ctx.i18n.loca(unlock["loca"])
        return name

    def _selected(self, item: QListWidgetItem | None, _prev: Any = None) -> None:
        if item is None or item.data(Qt.ItemDataRole.UserRole) is None:
            return
        guid = item.data(Qt.ItemDataRole.UserRole)
        everyone = self.ctx.data.trade["traders"] + self.ctx.data.governors
        self.trader = next((t for t in everyone if t["guid"] == guid), None)
        self.phase.blockSignals(True)
        self.phase.clear()
        if self.is_governor:
            for phase in GOVERNOR_PHASES:
                self.phase.addItem(self.ctx.t(f"trade.governorPhase.{phase}"), phase)
            self.phase.setCurrentIndex(self._remembered_phase(guid, 2))
        else:
            for index, phase in enumerate(self.trader_phases()):
                self.phase.addItem(self.phase_name(phase["unlock"]), index)
            self.phase.setCurrentIndex(self._remembered_phase(guid, 0))
        self.phase.blockSignals(False)
        for widget in (self.refill, self.refill_label, self.stock, self.stock_label):
            widget.setVisible(not self.is_governor)
        for widget in (self.governor_region, self.region_row_label):
            widget.setVisible(self.is_governor)
        if self.is_governor:
            self._fill_governor_regions()
        self.refresh()

    def _fill_governor_regions(self) -> None:
        """Only the regions this governor may settle in (Dorian: not Albion)."""
        allowed = self.allowed_regions()
        current = self.governor_region.currentData()
        self.governor_region.blockSignals(True)
        self.governor_region.clear()
        for region in self.ctx.data.regions.values():
            if region.get("id") in allowed:
                self.governor_region.addItem(self.icons.icon(region.get("icon"), 20), self.ctx.i18n.loca(region), region["id"])
        self.governor_region.setCurrentIndex(max(0, self.governor_region.findData(current)))
        self.governor_region.blockSignals(False)

    def _offered_goods(self, engine: Engine) -> list[tuple[int, float, float | None, str]]:
        """(product, t/min, stock limit, note) of the selected trader / governor in the selected phase."""
        trader = self.trader or {}
        if self.is_governor:
            # passive trade offers of the governor's harbour: the AI keeps N producers of each good for you
            phase = GOVERNOR_PHASES[max(0, self.phase.currentIndex())]
            result = []
            for offer in (trader.get("passiveTrades", {}).get(phase) or {}).get("offers", []):
                by_delta = offer.get("balancing") == "ByDelta" and offer.get("deltaPerMinute")
                note = "" if by_delta else self.ctx.t("trade.producers", count=fmt(offer["producers"], 0))
                result.append((offer["product"], self._governor_rate(offer), offer.get("limit") or None, note))
            return result
        refill_option = self.ctx.data.option("TraderRefillRate", self.refill.currentData() or "")
        refill = (refill_option or {}).get("values", {}).get("RefillRatePercent", 100.0) / 100.0
        quest = self._quest_products()
        note = self.ctx.t("trade.fromQuest")
        return [
            (g["product"], g["perMinute"] * refill, g["limit"], note if g["product"] in quest else "")
            for g in self._stock_goods(self._selected_rank())
        ]

    def refresh(self) -> None:
        trader = self.trader
        if not trader:
            return
        t = self.ctx.t
        self._update_phase_texts()  # the rivals' requirements depend on the chosen region
        self.portrait.setPixmap(self.icons.pixmap(trader.get("icon"), 64))
        self.title.setText(self.ctx.i18n.loca(trader))
        self.region_label.setText(", ".join(self.ctx.i18n.loca(self.ctx.data.region_by_id.get(r)) for r in trader.get("regions", [])))
        alliance = self.ctx.data.effects.get(trader.get("allianceEffect") or -1)
        if alliance:
            self.alliance.setText(f"<b>{t('trade.alliance')}:</b> " + "; ".join(effect_lines(self.ctx, alliance["buffs"])))
        elif trader.get("pirate"):
            self.alliance.setText(self.treaty_text())
        else:
            self.alliance.setText("")
        self.alliance.setVisible(bool(alliance) or bool(trader.get("pirate")))
        self.offered_title.setText(t("trade.aiProduction") if self.is_governor else t("trade.offered"))

        engine, region = self._trade_engine()

        # goods from active trade (offers / AI production) + passive trade bundle bought with the budget
        supply: list[tuple[int, float, float | None, str]] = list(self._offered_goods(engine))
        rates = {good.product: good.per_minute for good in self._round_estimate()}
        for product, rate in rates.items():
            supply.append((product, rate, None, t("trade.fromBundle")))
        top_level, houses_per_tile = self._top_tier_houses(region)
        self._houses_per_tile = houses_per_tile
        self.offered.blockSignals(True)
        self.offered.setSortingEnabled(False)
        self.offered.setRowCount(len(supply))
        chosen = self._buy_choices()
        for r, (product, rate, limit, note) in enumerate(supply):
            name = _text_item(
                self.ctx.name(product) + (f"  ({note})" if note else ""), self.icons.icon(product, 28), self.ctx.data.product_order(product)
            )
            # tick the goods you would actually buy; building materials are torn down late game -> not ticked by default
            material = product in self.ctx.data.construction_materials
            name.setFlags(name.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            # a quest's good only counts once the player says it is unlocked
            default = not material and note != t("trade.fromQuest")
            name.setCheckState(Qt.CheckState.Checked if chosen.get(str(product), default) else Qt.CheckState.Unchecked)
            name.setData(Qt.ItemDataRole.UserRole, product)
            if material:
                name.setToolTip(t("trade.materialTip"))
            self.offered.setItem(r, 0, name)
            self.offered.setItem(r, 1, _sortable(rate, 2))
            self.offered.setItem(r, 2, _sortable(limit, 0) if limit is not None else _text_item("–"))
            stats = self._chain_stats(engine, region, product, rate)
            self.offered.setItem(r, 3, _sortable(stats.production_buildings, 2))
            self.offered.setItem(r, 4, _sortable(stats.tiles, 0))
            # the tiles you save by buying the good, filled with fully supplied residences of the top tier (residences,
            # not residents: their residents change quickly with buffs and effects)
            residences = stats.tiles * houses_per_tile
            name.setData(Qt.ItemDataRole.UserRole + 1, stats.tiles)
            name.setData(Qt.ItemDataRole.UserRole + 2, residences)
            self.offered.setItem(r, 5, _sortable(residences, 1, theme.GOLD) if residences else _text_item("–"))
        self.offered.setSortingEnabled(True)
        self.offered.blockSignals(False)
        self.offered.resizeColumnsToContents()
        self.offered.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        fit_table_height(self.offered)
        tier_name = self.ctx.i18n.loca(top_level) if top_level else "–"
        self._tier_name = tier_name
        goods_header = self.offered.horizontalHeaderItem(0)
        if goods_header is not None:
            goods_header.setToolTip(t("trade.buyTip"))
        residents_header = self.offered.horizontalHeaderItem(5)
        per_house = 1.0 / houses_per_tile if houses_per_tile else 0.0
        if residents_header is not None:
            residents_header.setText(t("trade.residentsOnTiles", tier=tier_name))
            residents_header.setToolTip(t("trade.residentsOnTilesTip", tier=tier_name, perTile=fmt(per_house, 1)))

        if self.is_governor:
            phase = GOVERNOR_PHASES[max(0, self.phase.currentIndex())]
            requests = (trader.get("passiveTrades", {}).get(phase) or {}).get("requests", [])
            preferred = [{"product": g["product"], "limit": g.get("limit")} for g in requests]
            self.preferred_title.setText(t("trade.requests"))
            self.preferred.setHorizontalHeaderLabels([t("game.goods"), t("trade.limit"), t("trade.phase")])
        else:
            preferred = trader.get("preferredGoods", [])
            self.preferred_title.setText(t("trade.preferred"))
            self.preferred.setHorizontalHeaderLabels([t("game.goods"), t("trade.priceMultiplier"), t("trade.phase")])
        self.preferred.setSortingEnabled(False)
        self.preferred.setRowCount(len(preferred))
        for r, good in enumerate(preferred):
            self.preferred.setItem(r, 0, _text_item(self.ctx.name(good["product"]), self.icons.icon(good["product"], 24)))
            if self.is_governor:
                self.preferred.setItem(r, 1, _sortable(good.get("limit") or 0, 0))
                self.preferred.setItem(r, 2, _text_item(self.phase.currentText()))
            else:
                self.preferred.setItem(r, 1, _sortable(good["priceMultiplier"], 2))
                unlock = good.get("unlock")
                self.preferred.setItem(r, 2, _text_item(t("trade.reqQuest") if _from_quest(unlock) else self.phase_name(unlock)))
        self.preferred.setSortingEnabled(True)
        self.preferred.setVisible(bool(preferred))
        self.preferred_title.setVisible(bool(preferred))

        budgets = self._budget_rows()
        self.budgets.setRowCount(len(budgets))
        for r, budget in enumerate(budgets):
            if "phase" in budget:
                phase_text = self.with_requirement(
                    self.ctx.t(f"trade.governorPhase.{budget['phase']}"), self.governor_requirement(budget["phase"])
                )
            else:
                unlock = budget.get("unlock")
                phase_text = self.with_requirement(self.phase_name(unlock), self.requirement_text((unlock or {}).get("requirement")))
            phase_item = _text_item(phase_text)
            phase_item.setToolTip(phase_text)
            self.budgets.setItem(r, 0, phase_item)
            self.budgets.setItem(r, 1, _sortable(budget["buy"], 0))
            self.budgets.setItem(r, 2, _sortable(budget["sell"], 0))
            self.budgets.setItem(r, 3, _text_item("…"))
        self.budgets.setToolTip(t("trade.budgetTip"))
        self.budgets.setVisible(bool(budgets))
        for table in (self.preferred, self.budgets):
            table.resizeColumnsToContents()
            table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            fit_table_height(table)
        bundle = self._bundle()
        cost = sum(tons * product_price(self.ctx, p, "SecondParty" if self.is_governor else "ThirdParty") for p, tons in bundle.items())
        residences = self._residences_per_ton(set(bundle))
        houses = sum(rates.get(p, 0.0) * residences[p] for p in bundle)
        self.bundle_label.setText(
            t(
                "trade.bundleSummary",
                count=len(bundle),
                cost=fmt(cost, 0),
                budget=fmt(self._current_budget(), 0),
                residences=fmt(houses, 1),
                tier=tier_name,
            )
        )
        if 0 <= self._default_budget_row() < self.budgets.rowCount():
            self.budgets.selectRow(self._default_budget_row())

        self.compare.setVisible(self.is_governor)
        self._fill_quest_unlocks()
        self._update_harbour()
        self._update_round()
        self._update_totals()

    def _fill_quest_unlocks(self) -> None:
        """Per quest the goods it unlocks at this trader, with a button to the quest."""
        t = self.ctx.t
        clear_layout(self.quest_rows)
        trader = self.trader or {}
        groups: dict[int, dict[str, Any]] = {}
        for phase in self._quest_stock():
            group = groups.setdefault(phase["unlock"]["guid"], {"unlock": phase["unlock"], "goods": [], "preferred": []})
            group["goods"] += [g["product"] for g in phase["goods"]]
        for good in trader.get("preferredGoods", []) if not self.is_governor else []:
            unlock = good.get("unlock")
            if _from_quest(unlock):
                group = groups.setdefault(unlock["guid"], {"unlock": unlock, "goods": [], "preferred": []})
                group["preferred"].append(good["product"])
        self.quest_title.setVisible(bool(groups))
        for group in groups.values():
            unlock = group["unlock"]
            parts = [f"{icon_html(self.ctx.data.icon_of(p), 22)} {html.escape(self.ctx.name(p))}" for p in group["goods"]]
            parts += [
                f"{icon_html(self.ctx.data.icon_of(p), 22)} {html.escape(self.ctx.name(p))} ({html.escape(t('trade.questPreferred'))})"
                for p in group["preferred"]
            ]
            quest = unlock.get("quest")
            name = self.ctx.i18n.loca(unlock["questLoca"], "") if unlock.get("questLoca") else ""
            holder = QWidget()
            holder.setObjectName("clear")
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            words = label(" &nbsp; ".join(parts))
            words.setTextFormat(Qt.TextFormat.RichText)
            row.addWidget(words)
            if quest:
                row.addWidget(label(f"– {name or t('trade.reqQuest')}", "dim"))
                button = QPushButton(t("rival.goTo"))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _=False, g=quest: self.ctx.openQuest.emit(g))
                row.addWidget(button)
            else:
                unknown = label(f"– {t('trade.questUnknown')}", "dim")
                unknown.setToolTip(t("trade.questUnknownTip"))
                row.addWidget(unknown)
            row.addStretch(1)
            self.quest_rows.addWidget(holder)

    def _buy_choices(self) -> dict[str, bool]:
        return (self.ctx.settings.get("trade_buy") or {}).get(str((self.trader or {}).get("guid")), {})

    def _buy_toggled(self, item: QTableWidgetItem) -> None:
        if item.column() != 0 or self.trader is None:
            return
        product = item.data(Qt.ItemDataRole.UserRole)
        choices = self.ctx.settings.setdefault("trade_buy", {}).setdefault(str(self.trader["guid"]), {})
        choices[str(product)] = item.checkState() == Qt.CheckState.Checked
        self.ctx.save_settings()
        self._update_totals()

    def _update_totals(self) -> None:
        """Tiles saved by the ticked goods, the residents fitting there and (governors) the island comparison."""
        t = self.ctx.t
        tiles = residences = 0.0
        for row in range(self.offered.rowCount()):
            item = self.offered.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                tiles += float(item.data(Qt.ItemDataRole.UserRole + 1) or 0.0)
                residences += float(item.data(Qt.ItemDataRole.UserRole + 2) or 0.0)
        tier = self._tier_name
        self.offered_total.setText(t("trade.offeredTotal", tiles=fmt(tiles, 0), residences=fmt(residences, 0), tier=tier))
        # governors need an island of their own: their supply against the residences that island could hold
        island_tiles = self.island_tiles.value()
        own = island_tiles * self._houses_per_tile
        verdict = t("trade.verdictNpc") if residences > own else t("trade.verdictOwn")
        self.compare_result.setText(
            t(
                "trade.compareText",
                npcTiles=fmt(tiles, 0),
                npc=fmt(residences, 0),
                tiles=fmt(island_tiles, 0),
                own=fmt(own, 0),
                tier=tier,
                verdict=verdict,
            )
        )

    def _trade_engine(self) -> tuple[Engine, str]:
        """Engine with the plan's difficulty, discoveries and dominant patron, and the trader's region."""
        trader = self.trader or {}
        plan = Plan(
            difficulty=dict(self.ctx.plan.difficulty), techs=list(self.ctx.plan.techs), dominant_patron=self.ctx.plan.dominant_patron
        )
        region = self.governor_region.currentData() if self.is_governor else (trader.get("regions") or ["Roman"])[0]
        return Engine(self.ctx.data, plan), region or "Roman"

    def _chain_stats(self, engine: Engine, region: str, product: int, rate: float) -> TileStats:
        """Tiles and buildings of the chain for ``rate`` t/min of the good, in a region that can produce it."""
        product_region = self._production_region(product, region)
        island = IslandPlan(name="trade", session=session_for_region(self.ctx, product_region))
        return chain_tiles(self.ctx, engine, engine.chain(island, product, rate, product_region))

    def _chain_tiles(self, engine: Engine, region: str, product: int, rate: float) -> float:
        return self._chain_stats(engine, region, product, rate).tiles

    def _top_tier_houses(self, region: str) -> tuple[dict[str, Any] | None, float]:
        """Highest tier of the region and its fully supplied residences per tile (blocks of 2 rows of houses with
        their street share, the block length of the public building calculator)."""
        data = self.ctx.data
        group = data.region_group.get(region)
        levels = [lvl for lvl in data.levels_for_region(region) if group is None or lvl.get("group") == group]
        top = max(levels, key=lambda lvl: lvl.get("tier", 0), default=None)
        residence = data.residence_by_level.get(top["guid"]) if top else None
        if not residence or top is None:
            return top, 0.0
        return top, 1.0 / residence_tiles(self.ctx, top["guid"])


class FleetSandbox(QWidget):
    """Ship templates to experiment with: a copy of the plan's fleet that never reaches the calculator. The plan's
    discoveries and patrons still count (automatic effects); templates and switched on effects are kept in the
    settings."""

    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self._dirty = True
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.hint = label("", "dim", wrap=True)
        top.addWidget(self.hint, 1)
        self.copy_button = QPushButton()
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.clicked.connect(self._copy_plan)
        top.addWidget(self.copy_button)
        layout.addLayout(top)
        stored = ctx.settings.get("hub_fleet")
        if isinstance(stored, dict):
            fields = set(ShipTemplate.__dataclass_fields__)
            self.templates = [ShipTemplate(**{k: v for k, v in t.items() if k in fields}) for t in stored.get("templates", [])]
            self.effects: list[int] = [int(e) for e in stored.get("effects", [])]
        else:
            self.templates = [replace(t, modules=list(t.modules)) for t in ctx.plan.ship_templates]
            self.effects = list(ctx.plan.ship_effects)
        self.page = FleetPage(ctx, icons, self.sandbox, self._changed)
        layout.addWidget(self.page, 1)
        ctx.planChanged.connect(self._plan_changed)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def sandbox(self) -> Plan:
        """The plan with the sandbox fleet instead of its own (no routes)."""
        return replace(self.ctx.plan, ship_templates=self.templates, ship_effects=self.effects, routes={})

    def _changed(self) -> None:
        self.ctx.settings["hub_fleet"] = {"templates": [asdict(t) for t in self.templates], "effects": list(self.effects)}
        self.ctx.save_settings()
        self.page.fill()

    def _copy_plan(self) -> None:
        self.templates[:] = [replace(t, id=uuid.uuid4().hex[:10], modules=list(t.modules)) for t in self.ctx.plan.ship_templates]
        self.effects[:] = list(self.ctx.plan.ship_effects)
        self._changed()

    def _plan_changed(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        self._dirty = False
        self.page.fill()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.hint.setText(t("hub.fleetHint"))
        self.copy_button.setText(t("hub.fleetCopy"))
        self.page.retranslate()
        self._dirty = True
        if self.isVisible():
            self.refresh()


class ResourceHubTab(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        self.strip = TabStrip(["", "", "", "", "", ""], "subTab")
        layout.addWidget(self.strip)
        self.stack = QStackedWidget()
        self.chains = ChainView(ctx, icons)
        self.production = ProductionSandbox(ctx, icons)
        self.chains.set_sandbox(self.production)
        self.tiles = TilesView(ctx, icons, self.production)
        self.trade = TradeView(ctx, icons, self.tiles)
        self.fleet = FleetSandbox(ctx, icons)
        self.research = ResearchView(ctx, icons)
        for page in (self.chains, self.production, self.tiles, self.trade, self.fleet, self.research):
            self.stack.addWidget(page)
        self.strip.currentChanged.connect(self.stack.setCurrentIndex)
        layout.addWidget(self.stack, 1)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def show_research(self) -> None:
        self.strip.set_current(self.stack.indexOf(self.research))

    def show_trader(self, guid: int) -> None:
        self.strip.set_current(self.stack.indexOf(self.trade))
        self.trade.select_trader(guid)

    def retranslate(self) -> None:
        t = self.ctx.t
        self.strip.set_labels(
            [
                t("hub.chains"),
                t("hub.production"),
                t("hub.tiles"),
                t("hub.trade"),
                t("hub.fleet"),
                t("research.tab"),
            ]
        )
