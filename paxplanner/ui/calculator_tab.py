"""Calculator tab: plan islands, residences and the production chains they require."""

from __future__ import annotations

import copy
import dataclasses
import math
import uuid
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.engine import IslandResult, ProductionLine
from paxplanner.model.project import EVERYTHING, GOVERNOR_PREFIX, SURPLUS, IslandPlan
from paxplanner.ui import theme
from paxplanner.ui.dialogs import (
    AddIslandDialog,
    FactoryBoostDialog,
    FertilityDialog,
    GameSettingsDialog,
    IslandEffectsDialog,
    MaterialsDialog,
    run_dialog,
)
from paxplanner.ui.island_items import IslandItemsPanel, items_reaching
from paxplanner.ui.needs_tiles import NeedTilesView
from paxplanner.ui.progress_view import ProgressView
from paxplanner.ui.residence_options import AreaEffectsDialog, AreaGroup, NeedsPickDialog, area_groups, group_icon_path
from paxplanner.ui.routes_view import TradeRoutesView
from paxplanner.ui.widgets import (
    Flow,
    FlowLayout,
    Icons,
    NoWheelComboBox,
    NoWheelSpinBox,
    Panel,
    RefreshWhenShown,
    TabStrip,
    child_items,
    clear_layout,
    fmt,
    icon_html,
    label,
    participant_name,
    remember_splitter,
    supplier_name,
    supply_text,
    top_items,
)

ALL = "__all__"
TILE_BUTTON = "QPushButton { padding: 2px 2px; }"  # needs / in range buttons of the narrow resident tiles
ATTRIBUTE_ORDER = ["Population", "Money", "Happiness", "Health", "FireSafety", "Belief", "Knowledge", "Prestige"]

# tree columns
COL_GOOD, COL_AMOUNT, COL_SOURCE, COL_BUILDINGS, COL_PRODUCTIVITY, COL_WORKFORCE, COL_USED_BY = range(7)
ROLE_PRODUCT = Qt.ItemDataRole.UserRole
ROLE_NEED_ROW = Qt.ItemDataRole.UserRole + 1
ROLE_NAME = Qt.ItemDataRole.UserRole + 2
COL_EXISTING, COL_MISSING, COL_ATTRIBUTES = 7, 8, 9


class IslandNameDelegate(QStyledItemDelegate):
    """Edit only the island's name; the resident count in the second column is not editable."""

    def paint(self, painter, option, index) -> None:  # type: ignore[override]
        # "All islands" (a top-level row without children) starts at the column's left edge, above the expand arrows
        if index.column() == 0 and not index.parent().isValid() and not index.model().hasChildren(index):
            tree = self.parent()
            if isinstance(tree, QTreeWidget):
                option.rect.setLeft(option.rect.left() - tree.indentation())
        super().paint(painter, option, index)

    def createEditor(self, parent: QWidget, option, index) -> QWidget:  # type: ignore[override]
        # no editor for the residents column (Qt accepts None: nothing to edit)
        return super().createEditor(parent, option, index) if index.column() == 0 else None  # type: ignore[return-value]

    def setEditorData(self, editor: QWidget, index) -> None:
        if isinstance(editor, QLineEdit):
            editor.setText(index.data(ROLE_NAME) or "")

    def setModelData(self, editor: QWidget, model, index) -> None:
        if isinstance(editor, QLineEdit) and editor.text().strip():
            model.setData(index, editor.text().strip(), ROLE_NAME)


class ImportSplitDialog(QDialog):
    """Split an imported good between other islands of the plan and governors' harbours, in the order they supply:
    each gives a fixed t/min, up to its surplus (what its built buildings make beyond its own needs) or the rest; what
    is left is traded."""

    MODES = ("off", "amount", "surplus", "rest")

    def __init__(self, ctx: AppContext, island: IslandPlan, product: int, amount: float, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.amount = amount
        self.setWindowTitle(ctx.t("calc.splitTitle", good=ctx.name(product)))
        layout = QVBoxLayout(self)
        layout.addWidget(label(ctx.t("calc.splitInfo", amount=fmt(amount, 2)), wrap=True))
        self.grid = QGridLayout()
        self.grid.setColumnStretch(0, 1)
        current = island.supplied_by.get(product) or {}
        candidates: dict[str, tuple[str, float]] = {}  # supplier -> (row title, most it can give)
        for other in ctx.plan.islands:
            if other.id != island.id:
                candidates[other.id] = (other.name, 100000.0)
        harbours = {f"{GOVERNOR_PREFIX}{guid}": source for guid, source in ctx.plan.governor_sources.items()}
        for key, source in {**harbours, **ctx.plan.harbours}.items():
            if product in source.goods:
                rate = source.goods[product]
                candidates[key] = (ctx.t("calc.fromGovernor", name=supplier_name(ctx, key), rate=fmt(rate, 2)), rate)
        # the current suppliers first, in their order of supply; ▲ / ▼ change the order
        self.order = [s for s in current if s in candidates] + [s for s in candidates if s not in current]
        self.rows: dict[str, tuple[QComboBox, QDoubleSpinBox]] = {}
        self.titles: dict[str, QLabel] = {}
        self.moves: dict[str, tuple[QToolButton, QToolButton]] = {}
        for key in self.order:
            title, most = candidates[key]
            mode = QComboBox()
            for name in self.MODES:
                mode.addItem(ctx.t(f"calc.splitMode.{name}"), name)
            spin = QDoubleSpinBox()
            spin.setRange(0, most)
            spin.setDecimals(2)
            spin.setSuffix(" t/min")
            value = current.get(key)
            if value == SURPLUS:
                mode.setCurrentIndex(self.MODES.index("surplus"))
            elif value == EVERYTHING:
                mode.setCurrentIndex(self.MODES.index("rest"))
            elif value:
                mode.setCurrentIndex(self.MODES.index("amount"))
                spin.setValue(value)
            mode.setToolTip(ctx.t("calc.splitModeTip"))
            mode.currentIndexChanged.connect(self._update)
            spin.valueChanged.connect(self._update)
            up, down = QToolButton(), QToolButton()
            up.setText("▲")
            down.setText("▼")
            up.setToolTip(ctx.t("calc.splitUp"))
            down.setToolTip(ctx.t("calc.splitDown"))
            up.clicked.connect(lambda _=False, k=key: self.move_supplier(k, -1))
            down.clicked.connect(lambda _=False, k=key: self.move_supplier(k, 1))
            self.titles[key] = QLabel(title)
            self.rows[key] = (mode, spin)
            self.moves[key] = (up, down)
        self._place()
        layout.addLayout(self.grid)
        self.trade = label("", "subtitle")
        layout.addWidget(self.trade)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()

    def _place(self) -> None:
        """Lay the rows out in the current order of supply."""
        for index, key in enumerate(self.order):
            mode, spin = self.rows[key]
            up, down = self.moves[key]
            for column, widget in enumerate((self.titles[key], mode, spin, up, down)):
                self.grid.addWidget(widget, index, column)
            up.setEnabled(index > 0)
            down.setEnabled(index < len(self.order) - 1)

    def move_supplier(self, key: str, step: int) -> None:
        """Move a supplier up (-1) or down (+1) in the order of supply."""
        index = self.order.index(key)
        target = index + step
        if 0 <= target < len(self.order):
            self.order[index], self.order[target] = self.order[target], self.order[index]
            self._place()
            self._update()

    def _update(self) -> None:
        modes = {key: mode.currentData() for key, (mode, _) in self.rows.items()}
        for key, (_, spin) in self.rows.items():
            spin.setEnabled(modes[key] == "amount")
        if "rest" in modes.values():
            self.trade.setText(self.ctx.t("calc.splitTrade", amount=fmt(0.0, 2)))
            return
        fixed = sum(spin.value() for key, (_, spin) in self.rows.items() if modes[key] == "amount")
        text = self.ctx.t("calc.splitTrade", amount=fmt(max(0.0, self.amount - fixed), 2))
        if "surplus" in modes.values():
            text += " " + self.ctx.t("calc.splitSurplusNote")
        self.trade.setText(text)

    def split(self) -> dict[str, float]:
        """The suppliers in the dialog's order: t/min, SURPLUS or EVERYTHING."""
        result: dict[str, float] = {}
        for key in self.order:
            mode, spin = self.rows[key]
            choice = mode.currentData()
            if choice == "amount" and spin.value() > 0:
                result[key] = spin.value()
            elif choice == "surplus":
                result[key] = SURPLUS
            elif choice == "rest":
                result[key] = EVERYTHING
        return result


class FixedProducersDialog(QDialog):
    """A fixed number of buildings per producer type of a good: they run at full output and supply first; the
    producer chosen in the Production column (or the island's suppliers) covers the rest."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        island: IslandPlan,
        product: int,
        region: str | None,
        demand: float,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.ctx = ctx
        self.island = island
        self.demand = demand
        good = ctx.name(product)
        self.setWindowTitle(ctx.t("calc.fixedTitle", good=good))
        layout = QVBoxLayout(self)
        layout.addWidget(label(ctx.t("calc.fixedInfo", good=good), wrap=True))
        engine = ctx.engine()
        grid = QGridLayout()
        self.spins: dict[int, tuple[QSpinBox, float]] = {}
        self.types = [
            f
            for f in ctx.data.producers_for(product, region)
            if (region is None or region in f.regions) and (f.in_build_menu or f.guid in ctx.data.floodplain_factories)
        ]
        for row, factory in enumerate(self.types):
            boost = engine.boost(island, factory)
            rate = factory.per_minute * boost.factor * (1.0 + boost.extra_same) if boost.fertility > 0 else 0.0
            icon = QLabel()
            icon.setPixmap(icons.icon(factory.guid, 22).pixmap(22, 22))
            grid.addWidget(icon, row, 0)
            grid.addWidget(QLabel(ctx.name(factory.guid)), row, 1)
            built = island.existing.get(factory.guid, 0)
            grid.addWidget(label(ctx.t("calc.fixedRow", rate=fmt(rate, 2), built=built), "subtitle"), row, 2)
            spin = QSpinBox()
            spin.setRange(0, 9999)
            spin.setValue(island.fixed_producers.get(factory.guid, 0))
            spin.valueChanged.connect(self._update)
            grid.addWidget(spin, row, 3)
            self.spins[factory.guid] = (spin, rate)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)
        self.total = label("", "subtitle")
        layout.addWidget(self.total)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()

    def _update(self) -> None:
        fixed = sum(spin.value() * rate for spin, rate in self.spins.values())
        self.total.setText(self.ctx.t("calc.fixedTotal", fixed=fmt(fixed, 2), demand=fmt(self.demand, 2)))

    def apply(self) -> None:
        for guid, (spin, _) in self.spins.items():
            if spin.value() > 0:
                self.island.fixed_producers[guid] = spin.value()
            else:
                self.island.fixed_producers.pop(guid, None)


class ResidentTile(QFrame):
    def __init__(
        self,
        tab: CalculatorTab,
        level: dict[str, Any],
        houses: int,
        residents: float,
        workforce: float,
        editable: bool,
        building_residents: float = 0.0,
        per_house: dict[str, float] | None = None,
        attributes: dict[str, float] | None = None,
        extra_workforce: dict[int, float] | None = None,
    ):
        super().__init__()
        self.setObjectName("panel")
        self.setFixedWidth(176)  # room for the three chips (needs 29/30, radius effects, items)
        ctx = tab.ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        layout.setSpacing(3)
        top = QHBoxLayout()
        portrait = QLabel()
        portrait.setPixmap(tab.icons.pixmap(level.get("icon"), 52))
        portrait.setToolTip(ctx.i18n.loca(level))
        top.addStretch(1)
        top.addWidget(portrait)
        top.addStretch(1)
        layout.addLayout(top)
        name = label(ctx.i18n.loca(level))
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(name)
        if editable:
            # the needs and the buildings in range: the same dialogs as in the Building sandbox of the Workshop
            island = tab.island()
            residence = ctx.data.residence_by_level.get(level["guid"]) or {}
            total = len(residence.get("needs") or [])
            disabled = len((island.disabled_needs.get(level["guid"]) or []) if island else [])
            # compact: the symbol and the count, the full text as tooltip
            buttons = QHBoxLayout()
            buttons.setSpacing(3)
            needs = QPushButton(f"{total - disabled}/{total}")
            needs.setIcon(tab.icons.icon(ctx.data.ui_icons.get("consumption"), 18))
            needs.setToolTip(ctx.t("sandbox.needs", n=total - disabled, total=total).rstrip(" …") + "<br>" + ctx.t("sandbox.needsTip"))
            needs.setCursor(Qt.CursorShape.PointingHandCursor)
            needs.clicked.connect(lambda: tab.edit_needs(level["guid"]))
            needs.setStyleSheet(TILE_BUTTON)
            buttons.addWidget(needs)
            groups = tab.area_groups(level["guid"])
            chosen = (island.residence_effects.get(level["guid"]) or {}) if island else {}
            active = [g for g in groups if g.active(chosen)]
            area = QPushButton(str(len(active)))
            area.setIcon(tab.icons.icon(ctx.data.ui_icons.get("scopeRadius"), 18))
            area.setCursor(Qt.CursorShape.PointingHandCursor)
            area.setEnabled(bool(groups))
            tip = f"<b>{ctx.t('sandbox.areaEffects', n=len(active))}</b><br>{ctx.t('calc.areaEffectsTip')}"
            if active:
                tip += "<br><br>" + "<br>".join(f"{icon_html(group_icon_path(ctx, g), 18)} {g.name}" for g in active)
            area.setToolTip(tip)
            area.clicked.connect(lambda: tab.edit_area(level["guid"]))
            area.setStyleSheet(TILE_BUTTON)
            buttons.addWidget(area)
            # the island's items reaching the tier: villa / officium items and heroic effects
            reaching = items_reaching(ctx, island, level["guid"]) if island else []
            items = QPushButton(str(len(reaching)))
            items.setIcon(tab.icons.icon(GOVERNORS_VILLA, 18))
            items.setCursor(Qt.CursorShape.PointingHandCursor)
            tip = f"<b>{ctx.t('calc.itemsChip', n=len(reaching))}</b><br>{ctx.t('calc.itemsChipTip')}"
            if reaching:
                tip += "<br><br>" + "<br>".join(
                    f"{icon_html(ctx.data.icon_path((ctx.data.items.get(g) or {}).get('icon')), 18)} {ctx.name(g)}" for g in reaching
                )
            items.setToolTip(tip)
            items.clicked.connect(lambda: tab.edit_items(level["guid"]))
            items.setStyleSheet(TILE_BUTTON)
            buttons.addWidget(items)
            for button in (needs, area, items):
                # each chip as wide as its count needs: no cut-off text
                button.setIconSize(QSize(16, 16))
                button.setMinimumWidth(button.sizeHint().width())
            layout.addLayout(buttons)
        house_row = QHBoxLayout()
        house_row.addStretch(1)
        house_icon = QLabel()
        house_icon.setPixmap(tab.icons.pixmap(level.get("residence"), 22))
        house_icon.setToolTip(ctx.t("game.residences"))
        house_row.addWidget(house_icon)
        if editable:
            spin = QSpinBox()
            spin.setRange(0, 1_000_000)
            spin.setValue(houses)
            spin.setAccelerated(True)
            spin.setKeyboardTracking(False)
            spin.setToolTip(ctx.t("game.residences"))
            spin.valueChanged.connect(lambda value: tab.set_houses(level["guid"], value))
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setFixedWidth(96)
            house_row.addWidget(spin)
        else:
            house_row.addWidget(label(fmt(houses, 0)))
        house_row.addStretch(1)
        layout.addLayout(house_row)
        residents_row = QHBoxLayout()
        population_icon = QLabel()
        population_icon.setPixmap(tab.icons.pixmap(tab.attribute_icon("Population"), 18))
        residents_row.addStretch(1)
        residents_row.addWidget(population_icon)
        residents_label = label(fmt(residents, 0))
        residents_label.setToolTip(ctx.t("game.residents"))
        if building_residents > 0.5:
            # inhabitants of production / public buildings of this tier: residents and workforce, no consumption
            residents_label.setText(f"{fmt(residents, 0)} <span style='color:gray'>(+{fmt(building_residents, 0)})</span>")
            residents_label.setToolTip(
                ctx.t("calc.buildingResidents", houses=fmt(residents - building_residents, 0), buildings=fmt(building_residents, 0))
            )
        residents_row.addWidget(residents_label)
        residents_row.addStretch(1)
        layout.addLayout(residents_row)
        if per_house and houses > 0:
            # residents per residence with the supplied needs, public coverage and effects of this island
            total = sum(per_house.values())
            per_house_label = label(ctx.t("calc.perHouse", residents=fmt(total, 1)), "dim")
            per_house_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            per_house_label.setToolTip(
                ctx.t(
                    "calc.perHouseTip",
                    goods=fmt(per_house.get("goods", 0.0), 1),
                    public=fmt(per_house.get("public", 0.0), 1),
                    effects=fmt(per_house.get("effects", 0.0), 1, sign=True),
                )
                + (f"\n\n{ctx.t('calc.tierAttributes')}\n{tab._attribute_text(attributes)}" if attributes else "")
            )
            layout.addWidget(per_house_label)
        wf_row = QHBoxLayout()
        wf_icon = QLabel()
        wf_icon.setPixmap(tab.icons.pixmap(level.get("workforce"), 18))
        wf_row.addStretch(1)
        wf_row.addWidget(wf_icon)
        wf_label = label(fmt(workforce, 0), "dim")
        wf_label.setToolTip(ctx.name(level.get("workforce")))
        wf_row.addWidget(wf_label)
        wf_row.addStretch(1)
        layout.addLayout(wf_row)
        for guid, amount in (extra_workforce or {}).items():
            # residents also working as another workforce type (villa specialists such as Euphrosyne)
            extra_row = QHBoxLayout()
            extra_icon = QLabel()
            extra_icon.setPixmap(tab.icons.pixmap(guid, 18))
            extra_label = label(f"+{fmt(amount, 0)}", "dim")
            extra_label.setToolTip(ctx.t("calc.extraWorkforce", workforce=ctx.name(guid)))
            extra_row.addStretch(1)
            extra_row.addWidget(extra_icon)
            extra_row.addWidget(extra_label)
            extra_row.addStretch(1)
            layout.addLayout(extra_row)


class AttributePanel(Panel):
    """City status and island attributes (sum over all supplied residences)."""

    def __init__(self, tab: CalculatorTab):
        super().__init__()
        self.tab = tab
        self.setMinimumWidth(320)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(10, 8, 10, 8)

    def fill(self, result: IslandResult, single_island: bool) -> None:
        clear_layout(self.layout_)
        ctx = self.tab.ctx
        t = ctx.t
        if single_island and result.city_status:
            row = QHBoxLayout()
            icon = QLabel()
            icon.setPixmap(self.tab.icons.pixmap(result.city_status.get("icon"), 44))
            row.addWidget(icon)
            text = f"<b>{ctx.i18n.loca(result.city_status.get('loca'))}</b>"
            nxt = result.next_city_status
            if nxt:
                needed = max((r["population"] for r in nxt["required"]), default=0)
                text += "<br>" + t(
                    "calc.nextStatus",
                    population=fmt(result.status_population, 0),
                    needed=fmt(needed, 0),
                    status=ctx.i18n.loca(nxt.get("loca")),
                )
            row.addWidget(label(text, wrap=True), 1)
            self.layout_.addLayout(row)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setColumnMinimumWidth(2, 24)  # gap between the two attribute columns
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(4, 1)
        self.setToolTip(t("calc.attributesTooltip"))
        attributes = [a for a in ATTRIBUTE_ORDER if a in ctx.data.need_attributes] or ATTRIBUTE_ORDER
        for index, attribute in enumerate(attributes):
            value = result.attributes.get(attribute, 0.0)
            icon = QLabel()
            icon.setPixmap(self.tab.icons.pixmap(self.tab.attribute_icon(attribute), 22))
            name = ctx.i18n.loca(ctx.data.need_attributes.get(attribute)) if attribute in ctx.data.need_attributes else attribute
            icon.setToolTip(name)
            number = label(fmt(value, 0), "positive" if value > 0.5 else "negative" if value < -0.5 else "dim")
            # island-wide bonuses in the total (restored Pyramid: Belief)
            area = [
                t("patron.beliefFrom", source=ctx.name(effect), value=fmt(values[attribute], 0, sign=True))
                for effect, values in result.area_attributes.items()
                if values.get(attribute)
            ]
            number.setToolTip(name + ("<br>" + "<br>".join(area) if area else ""))
            number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            column = (index % 2) * 3
            grid.addWidget(icon, index // 2, column)
            grid.addWidget(number, index // 2, column + 1)
        self.layout_.addLayout(grid)
        self.layout_.addSpacing(6)
        # income - maintenance = balance, written like a subtraction on paper
        balance = result.income - result.money - result.trade_cost
        money = QGridLayout()
        money.setHorizontalSpacing(12)
        money.setColumnStretch(0, 1)
        rows = [
            (t("calc.income"), fmt(result.income, 0), "positive"),
            (t("calc.maintenance"), fmt(-result.money, 0), "negative"),
        ]
        if result.trade_cost > 0:
            rows.append((t("calc.tradeCost"), fmt(-result.trade_cost, 0), "negative"))
        for row, (name, value, style) in enumerate(rows):
            money.addWidget(label(name), row, 0)
            amount = label(value, style)
            amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            money.addWidget(amount, row, 1)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color: {theme.FG_DIM}; background: {theme.FG_DIM}; max-height: 1px;")
        money.addWidget(line, len(rows), 0, 1, 2)
        money.addWidget(label(f"<b>{t('calc.balance')}</b>"), len(rows) + 1, 0)
        total = label(f"<b>{fmt(balance, 0, sign=True)}</b>", "positive" if balance >= 0 else "negative")
        total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        money.addWidget(total, len(rows) + 1, 1)
        holder = QWidget()
        holder.setLayout(money)
        holder.setToolTip(t("calc.moneyTooltip") + (" " + t("calc.tradeCostTip") if result.trade_cost > 0 else ""))
        self.layout_.addWidget(holder)
        island = self.tab.island()
        if island is not None and single_island:
            self._island_inputs(island, result)
        self.layout_.addStretch(1)

    def _island_inputs(self, island: IslandPlan, result: IslandResult) -> None:
        """Under the city status: the romanization (Albion, Aegyptus)."""
        ctx = self.tab.ctx
        t = ctx.t
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        row = 0
        if ctx.data.session_region(island.session) not in (None, "Roman"):
            # the romanization blends the city status values (as the game shows it, or estimated)
            estimate = round(ctx.engine().solve_island(dataclasses.replace(island, romanization=None)).romanization * 100)
            own = QCheckBox(t("islandEffects.romanization"))
            own.setChecked(island.romanization is not None)
            value = NoWheelSpinBox()
            value.setRange(0, 100)
            value.setSuffix(" %")
            value.setValue(round(island.romanization) if island.romanization is not None else estimate)
            value.setEnabled(island.romanization is not None)
            value.setKeyboardTracking(False)
            tip = t("islandEffects.romanizationTip", estimate=estimate)
            own.setToolTip(tip)
            value.setToolTip(tip)

            def romanization_changed(*_: Any) -> None:
                value.setEnabled(own.isChecked())
                island.romanization = float(value.value()) if own.isChecked() else None
                self.tab._changed()

            own.toggled.connect(romanization_changed)
            value.valueChanged.connect(romanization_changed)
            grid.addWidget(own, row, 0)
            grid.addWidget(value, row, 1)
            row += 1
        grid.setColumnStretch(3, 1)
        self.layout_.addLayout(grid)


GOVERNORS_VILLA = 31032  # the items chip's symbol

# calculator views per tab: needs (0), all buildings (1), imports (2), trade routes (4), in game (3)
VIEW_ORDER = (0, 1, 2, 4, 3)


class CalculatorTab(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.current: str = ALL
        self.results: dict[str, IslandResult] = {}
        self.view_mode = 0
        self._workforce_labels: dict[int, tuple[QLabel, dict[int, float], dict[int, float]]] = {}
        self._filling = False

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)

        # left: islands
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        self.islands_title = label("", "section")
        ll.addWidget(self.islands_title)
        self.add_button = QPushButton()
        self.add_button.setObjectName("accent")
        self.add_button.clicked.connect(self.add_island)
        ll.addWidget(self.add_button)
        self.island_tree = QTreeWidget()
        # the island's name, its residents (population icon) in a second column
        self.island_tree.setColumnCount(2)
        self.island_tree.setHeaderHidden(True)
        self.island_tree.header().setStretchLastSection(False)
        self.island_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.island_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.island_tree.setIconSize(QSize(20, 20))
        self.island_tree.setItemDelegate(IslandNameDelegate(self.island_tree))
        self.island_tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.island_tree.currentItemChanged.connect(self._island_selected)
        self.island_tree.itemChanged.connect(self._island_renamed)
        self.island_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.island_tree.customContextMenuRequested.connect(self._island_menu)
        ll.addWidget(self.island_tree, 1)
        self.settings_summary = label("", "dim", wrap=True)
        ll.addWidget(self.settings_summary)
        left.setMinimumWidth(230)  # island names with "(population)" stay readable
        splitter.addWidget(left)

        # right
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        head = QHBoxLayout()
        self.title = label("", "title")
        self.session_icon = QLabel()
        self.session_name = label("", "subtitle")
        # island menu in front of the name: fertilities, rename, duplicate, delete
        self.island_menu_button = QToolButton()
        self.island_menu_button.setText("…")  # (the game font has no "⋯")
        self.island_menu_button.setStyleSheet(
            f"QToolButton {{ font-size: 14pt; font-weight: bold; padding: 0 10px 6px 10px; color: {theme.GOLD};"
            f" border: 1px solid {theme.GOLD}; border-radius: 4px; background: {theme.BG_SECTION}; }}"
            f" QToolButton:hover {{ background: {theme.BG_HOVER}; }}"
        )
        self.island_menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.island_menu_button.clicked.connect(self._island_header_menu)
        head.addWidget(self.island_menu_button)
        head.addWidget(self.title)
        head.addSpacing(10)
        head.addWidget(self.session_icon)
        head.addWidget(self.session_name)
        head.addStretch(1)
        self.materials_box = QCheckBox()
        self.materials_box.toggled.connect(self._materials_toggled)
        head.addWidget(self.materials_box)
        self.materials_button = QPushButton()
        self.materials_button.clicked.connect(self.edit_materials)
        head.addWidget(self.materials_button)
        head.addSpacing(10)
        self.effects_button = QPushButton()
        self.effects_button.clicked.connect(self.edit_island_effects)
        head.addWidget(self.effects_button)
        rl.addLayout(head)

        self.residents_title = label("", "section")
        rl.addWidget(self.residents_title)
        residents_row = QHBoxLayout()
        self.residents_flow = Flow(columns=7)
        residents_row.addWidget(self.residents_flow, 1)
        self.attribute_panel = AttributePanel(self)
        residents_row.addWidget(self.attribute_panel, 0)
        rl.addLayout(residents_row)

        # wraps into more rows instead of widening the window (many workforce types when all regions are planned)
        self.summary = FlowLayout(h_spacing=16)
        summary_panel = Panel()
        summary_panel.setLayout(self.summary)
        rl.addWidget(summary_panel)

        view_row = QHBoxLayout()
        self.view_strip = TabStrip(["", "", "", "", ""], "subTab", stretch=False)
        self.view_strip.currentChanged.connect(self._view_changed)
        view_row.addWidget(self.view_strip)
        view_row.addSpacing(12)
        # Needs as table or as tiles
        self.tiles_box = QCheckBox()
        self.tiles_box.setChecked(bool(ctx.settings.get("needs_tiles")))
        self.tiles_box.toggled.connect(self._tiles_changed)
        view_row.addWidget(self.tiles_box)
        view_row.addStretch(1)
        self.round_box = QCheckBox()
        self.round_box.setChecked(bool(ctx.settings.get("round_buildings", True)))
        self.round_box.toggled.connect(self._round_changed)
        view_row.addWidget(self.round_box)
        self.expand_button = QPushButton()
        self.expand_button.clicked.connect(lambda: self.tree.expandAll())
        self.collapse_button = QPushButton()
        self.collapse_button.clicked.connect(lambda: self.tree.collapseAll())
        view_row.addWidget(self.expand_button)
        view_row.addWidget(self.collapse_button)
        rl.addLayout(view_row)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(10)
        self.tree.setIconSize(QSize(28, 28))
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        header = self.tree.header()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setStretchLastSection(True)
        for col, width in (
            (COL_GOOD, 230),
            (COL_AMOUNT, 90),
            (COL_SOURCE, 230),
            (COL_BUILDINGS, 100),
            (COL_PRODUCTIVITY, 130),
            (COL_WORKFORCE, 150),
            (COL_ATTRIBUTES, 250),
        ):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(col, width)
        # Goods, Buildings, Built, Missing (production view), Production, t/min, Productivity, Workforce, Attributes,
        # Used by (long texts) last
        order = [
            COL_GOOD,
            COL_BUILDINGS,
            COL_EXISTING,
            COL_MISSING,
            COL_SOURCE,
            COL_AMOUNT,
            COL_PRODUCTIVITY,
            COL_WORKFORCE,
            COL_ATTRIBUTES,
            COL_USED_BY,
        ]
        for visual, logical in enumerate(order):
            header.moveSection(header.visualIndex(logical), visual)
        self.tree.itemExpanded.connect(self._item_expanded)
        self.tree.itemCollapsed.connect(self._item_collapsed)
        self.tree.itemChanged.connect(self._item_changed)
        # the production tree, or the in-game progress (4th view)
        self.tree_stack = QStackedWidget()
        self.tree_stack.addWidget(self.tree)
        self.progress = ProgressView(ctx, icons)
        self.tree_stack.addWidget(self.progress)
        self.need_tiles = NeedTilesView(self)
        self.tree_stack.addWidget(self.need_tiles)
        # 5th view: trade routes of the imports between the plan's islands (fleet, harbours, island positions)
        self.trade_routes = TradeRoutesView(ctx, icons)
        self.tree_stack.addWidget(self.trade_routes)
        rl.addWidget(self.tree_stack, 1)
        self.empty_hint = label("", "dim", wrap=True)
        rl.addWidget(self.empty_hint)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        remember_splitter(self.ctx, splitter, "calculator", [300, 1300])

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(120)
        self._refresh_timer.timeout.connect(self.refresh)
        self._when_shown = RefreshWhenShown(self, self.refresh)
        ctx.planChanged.connect(self._schedule_refresh)
        ctx.liveChanged.connect(self._live_changed)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()
        self._update_in_game_tab()

    def attribute_icon(self, attribute: str) -> str | None:
        return (self.ctx.data.need_attributes.get(attribute) or {}).get("icon")

    # ------------------------------------------------------------------ texts

    def retranslate(self) -> None:
        t = self.ctx.t
        self.islands_title.setText(t("calc.islands"))
        self.add_button.setText("+ " + t("calc.addIsland"))
        self.effects_button.setText(t("calc.islandEffects"))
        self.materials_box.setText(t("calc.materials"))
        self.materials_box.setToolTip(t("calc.materialsTip"))
        self.materials_button.setToolTip(t("calc.materialsTip"))
        self.residents_title.setText(t("game.residents"))
        # tab order: needs, all buildings, imports, trade routes, in game (VIEW_ORDER maps a tab to its view mode)
        self.view_strip.set_labels([t("game.needs"), t("calc.allBuildings"), t("calc.imports"), t("routes.tab"), t("progress.tab")])
        self.view_strip.buttons[4].setToolTip(t("progress.tabTip"))
        self.progress.retranslate()
        self.round_box.setText(t("calc.roundBuildings"))
        self.tiles_box.setText(t("tiles.toggle"))
        self.tiles_box.setToolTip(t("tiles.toggleTip"))
        self.expand_button.setText(t("calc.expandAll"))
        self.collapse_button.setText(t("calc.collapseAll"))
        self.tree.setHeaderLabels(
            [
                t("game.goods"),
                t("calc.tonsPerMinute"),
                t("calc.producer"),
                t("game.buildings"),
                t("game.productivity"),
                t("game.workforce"),
                t("calc.usedBy"),
                t("calc.existing"),
                t("calc.missing"),
                t("calc.needAttributes"),
            ]
        )
        self.tree.headerItem().setToolTip(COL_ATTRIBUTES, t("calc.needAttributesTip"))
        self.empty_hint.setText(t("calc.emptyHint"))
        self.refresh()

    # ------------------------------------------------------------------ plan changes

    def _schedule_refresh(self) -> None:
        if self.isVisible():
            self._refresh_timer.start()
        else:
            self._when_shown.dirty = True  # recalculated when the tab is shown again

    def _changed(self) -> None:
        self.ctx.plan_modified()

    def _round_changed(self, checked: bool) -> None:
        self.ctx.settings["round_buildings"] = checked
        self.ctx.save_settings()
        self.refresh()

    def island(self) -> IslandPlan | None:
        return None if self.current == ALL else self.ctx.plan.island(self.current)

    def add_island(self) -> None:
        dialog = AddIslandDialog(self.ctx, self.icons, self)

        def accept() -> None:
            name, session = dialog.values()
            island = IslandPlan(name=name, session=session, missing_fertilities=dialog.missing_fertilities())
            self.ctx.plan.islands.append(island)
            self.current = island.id
            self._changed()

        run_dialog(dialog, accept)

    def _island_header_menu(self) -> None:
        island = self.island()
        if island is None:
            return
        t = self.ctx.t
        menu = QMenu(self)
        menu.addAction(t("islandEffects.fertilities") + " …", lambda: self.edit_fertilities(island))
        menu.addAction(t("game.rename") + " …", lambda: self._rename_island(island))
        menu.addAction(t("calc.duplicate"), lambda: self._duplicate_island(island))
        menu.addAction(t("game.delete"), lambda: self._delete_island(island))
        menu.exec(self.island_menu_button.mapToGlobal(self.island_menu_button.rect().bottomLeft()))

    def edit_fertilities(self, island: IslandPlan) -> None:
        dialog = FertilityDialog(self.ctx, self.icons, island, self)
        run_dialog(dialog, lambda: (dialog.apply(), self._changed()))

    def _rename_island(self, island: IslandPlan) -> None:
        name, ok = QInputDialog.getText(self, self.ctx.t("game.rename"), self.ctx.t("calc.islandName"), text=island.name)
        if ok and name.strip():
            island.name = name.strip()
            self._changed()

    def _duplicate_island(self, island: IslandPlan) -> None:
        clone = copy.deepcopy(island)
        clone.id = uuid.uuid4().hex[:10]
        clone.name = island.name + " (2)"
        # the copy is no game island yet (its preserved exchange data stays: notes and the like)
        clone.game_key = clone.game_name = None
        clone.ext.get("planner", {}).pop("liveLink", None)
        clone.ext.get("planner", {}).pop("exchangeId", None)
        self.ctx.plan.islands.append(clone)
        self.current = clone.id
        self._changed()

    def _delete_island(self, island: IslandPlan) -> None:
        t = self.ctx.t
        if QMessageBox.question(self, t("game.delete"), t("calc.deleteConfirm", island=island.name)) != QMessageBox.StandardButton.Yes:
            return
        self.ctx.plan.remove_island(island)
        self.current = ALL
        self._changed()

    def _island_menu(self, pos) -> None:
        item = self.island_tree.itemAt(pos)
        if not item or item.data(0, Qt.ItemDataRole.UserRole) in (None, ALL):
            return
        island = self.ctx.plan.island(item.data(0, Qt.ItemDataRole.UserRole))
        if not island:
            return
        t = self.ctx.t
        menu = QMenu(self)
        fertilities = menu.addAction(t("islandEffects.fertilities") + " …")
        rename = menu.addAction(t("game.rename"))
        duplicate = menu.addAction(t("calc.duplicate"))
        delete = menu.addAction(t("game.delete"))
        chosen = menu.exec(self.island_tree.viewport().mapToGlobal(pos))
        if chosen == fertilities:
            self.edit_fertilities(island)
        elif chosen == rename:
            self.island_tree.editItem(item, 0)
        elif chosen == duplicate:
            self._duplicate_island(island)
        elif chosen == delete:
            self._delete_island(island)

    def _island_renamed(self, item: QTreeWidgetItem, column: int) -> None:
        island = self.ctx.plan.island(item.data(0, Qt.ItemDataRole.UserRole) or "")
        name = (item.data(0, ROLE_NAME) or "").strip()
        if island and column == 0 and name and name != island.name:
            island.name = name
            self._changed()

    def _island_selected(self, item: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None = None) -> None:
        if item is None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key is None:
            return
        if key != self.current:
            self.current = key
            self.refresh(rebuild_islands=False)

    def set_houses(self, level: int, value: int) -> None:
        island = self.island()
        if island is None:
            return
        if value:
            island.residences[level] = value
        else:
            island.residences.pop(level, None)
        self._changed()

    def edit_needs(self, level: int) -> None:
        """The needs supplied on the island for a tier (by category, with the sums of the ticked needs)."""
        island = self.island()
        residence = self.ctx.data.residence_by_level.get(level)
        if island is None or residence is None:
            return
        disabled_needs = set(island.disabled_needs.get(level, []))
        coverage = self.ctx.engine().tier_public_coverage(island, level)
        dialog = NeedsPickDialog(self.ctx, self.icons, self.ctx.name(level), residence, disabled_needs, self, coverage)

        def apply() -> None:
            disabled = dialog.disabled()
            if disabled:
                island.disabled_needs[level] = disabled
            else:
                island.disabled_needs.pop(level, None)
            changed = dialog.coverage_changes()
            if changed:
                island.public_coverages.setdefault(level, {}).update(changed)
            self._changed()

        run_dialog(dialog, apply)

    def area_groups(self, level: int) -> list[AreaGroup]:
        """What can reach the tier's residences on the island: buildings of the region, effects granted by research,
        festivals and deities, and effects of the island's active items."""
        island = self.island()
        residence = self.ctx.data.residence_by_level.get(level)
        if island is None or residence is None:
            return []
        region = self.ctx.data.session_region(island.session) or ""
        available = self.ctx.engine().available_residence_effects(island)
        chosen = set(island.residence_effects.get(level) or {})
        return area_groups(self.ctx, residence, region, available, chosen, items=True)

    def edit_area(self, level: int) -> None:
        """The buildings the tier's residences are in range of, with the share of the residences in range."""
        island = self.island()
        if island is None:
            return
        chosen = island.residence_effects.get(level) or {}
        dialog = AreaEffectsDialog(
            self.ctx, self.icons, self.ctx.name(level), self.area_groups(level), set(chosen), shares=chosen, parent=self
        )

        def apply() -> None:
            shares = dialog.shares()
            if shares:
                island.residence_effects[level] = shares
            else:
                island.residence_effects.pop(level, None)
            self._changed()

        run_dialog(dialog, apply)

    def edit_island_effects(self) -> None:
        island = self.island()
        if island:
            dialog = IslandEffectsDialog(self.ctx, self.icons, island, self, items=False)
            run_dialog(dialog, lambda: (dialog.apply(), self._changed()))

    def edit_items(self, level: int | None = None) -> None:
        """The island's villa / officium items and heroic effects (the tier's first)."""
        island = self.island()
        if island is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ctx.t("calc.itemsTitle", island=island.name))
        dialog.resize(1000, 800)
        layout = QVBoxLayout(dialog)
        panel = IslandItemsPanel(self.ctx, self.icons, island, level)
        layout.addWidget(panel, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.ctx.t("game.cancel"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        run_dialog(dialog, lambda: (panel.apply(), self._changed()))

    def edit_game_settings(self) -> None:
        dialog = GameSettingsDialog(self.ctx, self.icons, self)
        run_dialog(dialog, lambda: (dialog.apply(), self._changed()))

    def edit_boost(self, factory_guid: int, anchor: QWidget | None = None) -> bool:
        """Items and effects of a production building. In the all islands view: of the island building it
        (a menu chooses when several islands do)."""
        factory = self.ctx.data.factories.get(factory_guid)
        if factory is None:
            return False
        island = self.island()
        if island is None:
            producing = [i for i in self.ctx.plan.islands if factory_guid in self._island_factories(i)]
            if not producing:
                producing = list(self.ctx.plan.islands)
            if len(producing) == 1:
                island = producing[0]
            elif producing:
                menu = QMenu(anchor or self)
                for candidate in producing:
                    menu.addAction(candidate.name).setData(candidate.id)
                chosen = menu.exec(QCursor.pos())
                island = self.ctx.plan.island(chosen.data()) if chosen is not None else None
        if island is None:
            return False
        dialog = FactoryBoostDialog(self.ctx, self.icons, island, factory, anchor.window() if anchor is not None else self)
        return run_dialog(dialog, lambda: (dialog.apply(), self._changed()))

    def _island_factories(self, island: IslandPlan) -> set[int]:
        result = self.results.get(island.id)
        return {line.factory.guid for line in result.lines.values() if line.factory is not None and not line.imported} if result else set()

    def set_source(self, product: int, source: Any) -> None:
        """Source of a good on the current island: None (automatic), factory GUID, "trade" or "island:<id>"."""
        island = self.island()
        if island is None:
            return
        if source == "fixed":
            line = self.result().lines.get(product)
            region = self.ctx.data.session_region(island.session)
            demand = max(0.0, line.amount - line.byproduct - line.passive) if line else 0.0
            dialog = FixedProducersDialog(self.ctx, self.icons, island, product, region, demand, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._schedule_refresh()  # restore the previous selection in the combo box
                return
            dialog.apply()
            self._changed()
            return
        if source == "split":
            line = self.result().lines.get(product)
            dialog = ImportSplitDialog(self.ctx, island, product, line.net_amount if line else 0.0, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._schedule_refresh()  # restore the previous selection in the combo box
                return
            island.producers[product] = 0
            if dialog.split():
                island.supplied_by[product] = dialog.split()
            else:
                island.supplied_by.pop(product, None)
            self._changed()
            return
        island.supplied_by.pop(product, None)
        if source is None:
            island.producers.pop(product, None)
        elif source == "trade":
            island.producers[product] = 0
        elif isinstance(source, str) and source.startswith("island:"):
            island.producers[product] = 0
            island.supplied_by[product] = {source.split(":", 1)[1]: -1.0}
        else:
            island.producers[product] = int(source)
        self._changed()

    def set_need_supplied(self, product: int, supplied: bool) -> None:
        """Supply (or not) every need of the island's residents that consumes ``product``."""
        island = self.island()
        if island is None:
            return
        for level_guid in island.residences:
            residence = self.ctx.data.residence_by_level.get(level_guid)
            if not residence:
                continue
            disabled = set(island.disabled_needs.get(level_guid, []))
            for entry in residence["needs"]:
                need = self.ctx.data.needs.get(entry["need"])
                if need and need.get("product") == product:
                    if supplied:
                        disabled.discard(need["guid"])
                    else:
                        disabled.add(need["guid"])
            if disabled:
                island.disabled_needs[level_guid] = sorted(disabled)
            else:
                island.disabled_needs.pop(level_guid, None)
        self._changed()

    def _tiles_changed(self, checked: bool) -> None:
        self.ctx.settings["needs_tiles"] = checked
        self.ctx.save_settings()
        self._fill_tree()

    def _view_changed(self, index: int) -> None:
        self.view_mode = VIEW_ORDER[index] if 0 <= index < len(VIEW_ORDER) else 0
        self._fill_tree()

    def _update_in_game_tab(self) -> None:
        """The "In game" check against the game pipe only shows with "Send to calculator" on the Statistics page."""
        enabled = bool(self.ctx.settings.get("live_to_calculator"))
        self.view_strip.buttons[VIEW_ORDER.index(3)].setVisible(enabled)
        if not enabled and self.view_mode == 3:
            self.view_strip.set_current(0)

    def _live_changed(self) -> None:
        self._update_in_game_tab()
        if self.view_mode == 3:
            self._fill_tree()

    # ------------------------------------------------------------------ refresh

    def refresh(self, rebuild_islands: bool = True) -> None:
        # solved once per change of the plan (shared with the other views): switching islands only redraws
        engine, self.results = self.ctx.solved()
        if self.current != ALL and self.current not in self.results:
            self.current = ALL
        if rebuild_islands:
            self._rebuild_islands()
        self._update_settings_summary(engine)
        self._fill_header()
        self._fill_residents()
        self._fill_summary()
        self._fill_tree()

    def result(self) -> IslandResult:
        if self.current == ALL:
            # combined once per solve: tooltips ask for it row by row
            cached = getattr(self, "_combined", None)
            if cached is None or cached[0] is not self.results:
                cached = self._combined = (self.results, self.ctx.engine().combine(self.results.values()))
            return cached[1]
        return self.results[self.current]

    def _rebuild_islands(self) -> None:
        tree = self.island_tree
        tree.blockSignals(True)
        tree.clear()
        total = sum(r.residents for r in self.results.values())
        population = self.icons.icon(self.attribute_icon("Population"), 16)

        def residents(item: QTreeWidgetItem, value: float) -> None:
            item.setText(1, fmt(value, 0))
            item.setIcon(1, population)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(1, self.ctx.t("game.residents"))

        all_item = QTreeWidgetItem([self.ctx.t("game.allIslands")])
        residents(all_item, total)
        all_item.setData(0, Qt.ItemDataRole.UserRole, ALL)
        all_item.setIcon(0, self.icons.icon(self.ctx.data.regions.get(37136, {}).get("icon"), 20))
        tree.addTopLevelItem(all_item)
        selected = all_item
        sessions: dict[int, list[IslandPlan]] = {}
        for island in self.ctx.plan.islands:
            sessions.setdefault(island.session, []).append(island)
        for session_guid, islands in sessions.items():
            session = self.ctx.data.sessions.get(session_guid)
            session_total = sum(self.results[i.id].residents for i in islands if i.id in self.results)
            parent = QTreeWidgetItem([f"{self.ctx.i18n.loca(session) if session else session_guid}"])
            residents(parent, session_total)
            parent.setForeground(1, QColor(theme.GOLD_SOFT))
            region = self.ctx.data.regions.get(session["region"]) if session else None
            parent.setIcon(0, self.icons.icon(region.get("icon") if region else None, 20))
            parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
            parent.setForeground(0, QColor(theme.GOLD_SOFT))
            tree.addTopLevelItem(parent)
            for island in islands:
                child = QTreeWidgetItem([island.name])
                residents(child, self.results[island.id].residents if island.id in self.results else 0)
                child.setData(0, Qt.ItemDataRole.UserRole, island.id)
                child.setData(0, ROLE_NAME, island.name)
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsEditable)
                child.setToolTip(0, self.ctx.t("calc.renameHint"))
                parent.addChild(child)
                if island.id == self.current:
                    selected = child
            parent.setExpanded(True)
        tree.setCurrentItem(selected)
        tree.blockSignals(False)

    def _update_settings_summary(self, engine) -> None:
        t = self.ctx.t
        plan = self.ctx.plan
        patron = self.ctx.name(plan.dominant_patron) if plan.dominant_patron else "–"
        self.settings_summary.setText(
            t("calc.settingsSummary", consumption=fmt(engine.consumption_factor * 100, 0), techs=len(plan.techs), patron=patron)
        )

    def _materials_toggled(self, checked: bool) -> None:
        island = self.island()
        if island is None:
            return
        island.materials_on = checked
        if checked and not any(island.materials.values()) and not self._ask_materials(island):
            island.materials_on = False
        self.ctx.plan_modified()

    def _ask_materials(self, island: IslandPlan) -> bool:
        dialog = MaterialsDialog(self.ctx, self.icons, island, self)
        return run_dialog(dialog, dialog.apply)

    def edit_materials(self) -> None:
        island = self.island()
        if island is not None and self._ask_materials(island):
            self.ctx.plan_modified()

    def _fill_header(self) -> None:
        island = self.island()
        for widget in (self.effects_button, self.island_menu_button, self.materials_box, self.materials_button):
            widget.setVisible(island is not None)
        if island is None:
            self.title.setText(self.ctx.t("game.allIslands"))
            self.session_icon.clear()
            self.session_name.setText(self.ctx.t("calc.islandCount", count=len(self.ctx.plan.islands)))
            return
        self.title.setText(island.name)
        session = self.ctx.data.sessions.get(island.session)
        region = self.ctx.data.regions.get(session["region"]) if session else None
        self.session_icon.setPixmap(self.icons.pixmap(region.get("icon") if region else None, 26))
        self.session_name.setText(self.ctx.i18n.loca(session) if session else "")
        extras = []
        if island.patron:
            extras.append(self.ctx.name(island.patron))
        if island.island_effects:
            extras.append(str(len(island.island_effects)))
        self.effects_button.setText(self.ctx.t("calc.islandEffects") + (f" ({', '.join(extras)})" if extras else ""))
        self.materials_box.blockSignals(True)
        self.materials_box.setChecked(island.materials_on)
        self.materials_box.blockSignals(False)
        count = sum(island.materials.values())
        self.materials_button.setText(self.ctx.t("calc.materialsEdit") + (f" ({count})" if count else ""))
        self.materials_button.setEnabled(island.materials_on)

    def _fill_residents(self) -> None:
        self.residents_flow.clear()
        island = self.island()
        result = self.result()
        by_level = {lvl.level: lvl for lvl in result.levels}
        if island is not None:
            region = self.ctx.data.session_region(island.session) or ""
            levels = sorted(self.ctx.data.levels_for_region(region), key=lambda lvl: (lvl.get("group") or 0, lvl.get("tier", 0)))
        else:
            levels = [self.ctx.data.levels[lvl.level] for lvl in result.levels]
        for level in levels:
            lr = by_level.get(level["guid"])
            houses = island.residences.get(level["guid"], 0) if island else (lr.houses if lr else 0)
            tile = ResidentTile(
                self,
                level,
                houses,
                lr.residents if lr else 0.0,
                lr.workforce_supply if lr else 0.0,
                island is not None,
                lr.building_residents if lr else 0.0,
                lr.per_house if lr and island is not None else None,
                lr.attributes if lr else None,
                {w: self.ctx.engine().house_workforce(lr) * share for w, share in lr.additional_workforces.items()} if lr else None,
            )
            self.residents_flow.add(tile)
        self.attribute_panel.fill(result, island is not None)

    def _fill_summary(self) -> None:
        clear_layout(self.summary)
        result = self.result()
        t = self.ctx.t
        population = self._chip(self.attribute_icon("Population"), f"{t('game.population')}: <b>{fmt(result.residents, 0)}</b>")
        self.summary.addWidget(population)
        workforce = sorted(set(result.workforce_demand) | set(result.workforce_supply), key=lambda g: self.ctx.name(g))
        for guid in workforce:
            demand = result.workforce_demand.get(guid, 0.0)
            supply = result.workforce_supply.get(guid, 0.0)
            chip = self._chip(guid, f"{fmt(demand, 0)} / {fmt(supply, 0)}", "positive" if supply + 1e-6 >= demand else "negative")
            chip.setToolTip(t("calc.workforceTooltip", name=self.ctx.name(guid), demand=fmt(demand, 0), supply=fmt(supply, 0)))
            self.summary.addWidget(chip)
        if result.imports:
            total = sum(result.imports.values())
            unit = t("calc.tonsPerMinute")
            imports = label(t("calc.importsSummary", count=len(result.imports), amount=fmt(total, 2), unit=unit), "negative")
            imports.setToolTip(
                "\n".join(
                    f"{self.ctx.name(product)}: {fmt(amount, 2)} {unit}"
                    for product, amount in sorted(result.imports.items(), key=lambda kv: -kv[1])
                )
            )
            self.summary.addWidget(imports)

    def _chip(self, icon: Any, text: str, style: str | None = None) -> QWidget:
        chip = QWidget()
        row = QHBoxLayout(chip)
        row.setContentsMargins(0, 0, 0, 0)
        picture = QLabel()
        picture.setPixmap(self.icons.pixmap(icon, 22))
        row.addWidget(picture)
        row.addWidget(label(text, style))
        return chip

    # ------------------------------------------------------------------ production tree

    def _consumer_text(self, line: ProductionLine) -> str:
        local: list[str] = []
        exports: list[str] = []
        for key, amount in sorted(line.consumers.items(), key=lambda kv: -kv[1]):
            kind, _, ref = key.partition(":")
            if kind in ("need", "factory", "silo", "fixed"):
                local.append(f"{self.ctx.name(int(ref))} {fmt(amount, 2)}")
            elif kind == "island":
                other = self.ctx.plan.island(ref)
                exports.append(f"→ {other.name if other else '?'} {fmt(amount, 2)}")
            elif kind == "export":
                exports.append(f"→ {participant_name(self.ctx, int(ref))} {fmt(amount, 2)}")
            elif kind == "material":
                local.append(f"{self.ctx.t('calc.materials')} {fmt(amount, 2)}")
            else:
                local.append(f"{self.ctx.t('calc.extraDemand')} {fmt(amount, 2)}")
        text = ", ".join(local)
        if exports:
            text = (text + " | " if text else "") + self.ctx.t("calc.export") + ": " + ", ".join(exports)
        return text

    def _byproduct_cause(self, factory_guid: int, product: int) -> str:
        """Name of the effect giving ``factory_guid`` the extra output ``product`` (e.g. a patron's wonder)."""
        line = next((x for x in self.result().lines.values() if x.factory and x.factory.guid == factory_guid), None)
        names: list[str] = []
        for applied in line.boost.applied if line and line.boost else []:
            calc = (self.ctx.data.buffs.get(applied.buff) or {}).get("calc") or {}
            if not any(extra.get("product") == product for extra in calc.get("additionalOutputs", [])):
                continue
            patron = (
                self.ctx.data.patrons.get(applied.source_guid) if applied.source == "patron" and applied.source_guid is not None else None
            )
            name = self.ctx.i18n.loca(patron["wonderName"]) if patron and patron.get("wonderName") else self.ctx.name(applied.buff)
            if name not in names:
                names.append(name)
        return ", ".join(names)

    def _byproduct_tip(self, line: ProductionLine, share: float = 1.0) -> str:
        t = self.ctx.t
        lines = [t("calc.byproductNeeded", needed=fmt(line.amount * share, 2))]
        for guid, value in sorted(line.byproduct_from.items(), key=lambda kv: -kv[1]):
            if value * share < 0.005:
                continue
            cause = self._byproduct_cause(guid, line.product)
            source = self.ctx.name(guid) + (f" ({cause})" if cause else "")
            lines.append(t("calc.byproductFrom", source=source, amount=fmt(value * share, 2)))
        rest = line.net_amount * share
        if rest > 1e-6:
            lines.append(t("calc.byproductRest", rest=fmt(rest, 2)))
        else:
            lines.append(t("calc.byproductCovered", surplus=fmt((line.byproduct - line.amount) * share, 2)))
        return "\n".join(lines)

    def _fixed_text(self, line: ProductionLine, scale: float = 1.0) -> str:
        return self.ctx.t("calc.fixedSuffix", count=fmt(sum(f.buildings for f in line.fixed) * scale, 0))

    def _fixed_tip(self, line: ProductionLine, scale: float = 1.0) -> str:
        t = self.ctx.t
        lines = [
            t("calc.fixedTip", count=fmt(f.buildings * scale, 0), name=self.ctx.name(f.factory.guid), rate=fmt(f.output * scale, 2))
            for f in line.fixed
        ]
        if line.surplus > 1e-6:
            lines.append(t("calc.fixedSurplus", amount=fmt(line.surplus * scale, 2)))
        return "\n".join(lines)

    def _deposit_tip(self, line: ProductionLine, share: float = 1.0) -> str:
        t = self.ctx.t
        lines = [t("calc.depositByproductTip", produced=fmt(line.byproduct * share, 2), needed=fmt(line.amount * share, 2))]
        if line.deposit_rate < 1e9:
            lines.append(t("calc.depositRateTip", rate=fmt(line.deposit_rate * share, 2)))
        if line.shortfall > 1e-6:
            lines.append(t("calc.depositShortfall", missing=fmt(line.shortfall * share, 2)))
        return "\n".join(lines)

    def _source_combo(self, product: int, region: str | None, line: ProductionLine | None = None) -> NoWheelComboBox | None:
        island = self.island()
        if island is None:
            return None
        combo = NoWheelComboBox()
        combo.setIconSize(QSize(18, 18))
        if line is not None and line.deposit:
            # own deposit; the options below import only what the deposit cannot cover
            produced = min(line.byproduct, line.deposit_rate)
            combo.addItem(self.ctx.t("calc.depositSource", produced=fmt(produced, 2)), None)
            combo.setToolTip(self._deposit_tip(line))
        else:
            combo.addItem(self.ctx.t("calc.producerAuto"), None)
        for factory in self.ctx.data.producers_for(product, region):
            if region and region not in factory.regions:
                continue  # buildings of other regions cannot be built here: import from an island of that region
            regions = ", ".join(
                self.ctx.i18n.loca(self.ctx.data.region_by_id.get(r)) for r in factory.regions if r in self.ctx.data.region_by_id
            )
            combo.addItem(self.icons.icon(factory.guid, 18), f"{self.ctx.name(factory.guid)} ({regions})", factory.guid)
        combo.addItem("⇄ " + self.ctx.t("calc.importTrade"), "trade")
        others = [other for other in self.ctx.plan.islands if other.id != island.id]
        for other in others:
            combo.addItem("⇄ " + self.ctx.t("calc.importFrom", island=other.name), f"island:{other.id}")
        harbours = {
            key: s
            for key, s in {
                **{f"{GOVERNOR_PREFIX}{guid}": s for guid, s in self.ctx.plan.governor_sources.items()},
                **self.ctx.plan.harbours,
            }.items()
            if product in s.goods
        }
        for key, source in harbours.items():
            text = self.ctx.t("calc.fromGovernor", name=supplier_name(self.ctx, key), rate=fmt(source.goods[product], 2))
            combo.addItem("⇄ " + text, f"island:{key}")
        if others or harbours:
            combo.addItem("⇄ " + self.ctx.t("calc.importSplit"), "split")
        combo.addItem("✚ " + self.ctx.t("calc.fixedProducers"), "fixed")
        split = island.supplied_by.get(product) or {}
        if len(split) == 1 and next(iter(split.values())) == EVERYTHING:
            current: Any = f"island:{next(iter(split))}"
        elif split:
            current = "split"
            combo.setToolTip(", ".join(f"{supplier_name(self.ctx, i)}: {supply_text(self.ctx, a)}" for i, a in split.items()))
        elif island.producers.get(product) == 0:
            current = "trade"
        else:
            current = island.producers.get(product)
        combo.setCurrentIndex(max(0, combo.findData(current)) if current is not None else 0)
        combo.currentIndexChanged.connect(lambda _=0, p=product, c=combo: self.set_source(p, c.currentData()))
        return combo

    def _boost_button(self, line: ProductionLine) -> QPushButton | None:
        if line.factory is None or line.boost is None:
            return None
        button = QPushButton(f"{fmt(line.boost.percent, 0)}%")
        sources = {a.source for a in line.boost.applied}
        tips = [", ".join(self.ctx.t(f"source.{s}") for s in sorted(sources))] if sources else []
        if line.boost.fertility < 1.0:
            tips.append(self.ctx.t("calc.fertilityShare", percent=fmt(line.boost.fertility * 100, 0)))
        if tips:
            button.setToolTip("\n".join(tips))
        if line.boost.percent > 100.5:
            button.setStyleSheet(f"color: {theme.GREEN};")
        elif line.boost.percent < 99.5:
            button.setStyleSheet(f"color: {theme.RED};")
        guid = line.factory.guid
        button.clicked.connect(lambda: self.edit_boost(guid, button))
        return button

    def _workforce_html(self, workforce: dict[int, float]) -> str:
        parts = [
            f"{icon_html(self.ctx.data.icon_of(guid), 16)}&nbsp;{fmt(amount, 0)}" for guid, amount in workforce.items() if amount > 0.05
        ]
        return "&nbsp;&nbsp;".join(parts)

    def _buildings_text(self, buildings: float) -> str:
        if self.round_box.isChecked():
            return str(math.ceil(buildings - 1e-6)) if buildings > 1e-6 else "0"
        return fmt(buildings, 2)

    def _supply_tip(self, root: tuple[int, float], buildings: float, region: str | None) -> str:
        """Residences of each tier one building of a chain step supplies with the end good ``root`` (product, t/min)."""
        product, amount = root
        if buildings <= 1e-9 or amount <= 1e-9:
            return ""
        if product not in self._house_rates:
            self._house_rates[product] = self.ctx.engine().house_consumption(self.island(), product, region)
        per_building = amount / buildings
        lines = [
            self.ctx.t("hub.supplyHouses", level=self.ctx.name(level), houses=fmt(per_building / rate, 1))
            for level, rate, _ in self._house_rates[product]
        ]
        if not lines:
            return ""
        return self.ctx.t("calc.supplyPerBuilding", product=self.ctx.name(product)) + "\n" + "\n".join(lines)

    def _row(
        self,
        parent: QTreeWidget | QTreeWidgetItem,
        line: ProductionLine,
        amount: float,
        scale: float,
        region: str | None,
        top_level: bool,
        root: tuple[int, float] | None = None,
    ) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        if isinstance(parent, QTreeWidget):
            parent.addTopLevelItem(item)
        else:
            parent.addChild(item)
        item.setIcon(COL_GOOD, self.icons.icon(line.product, 28))
        item.setText(COL_GOOD, self.ctx.name(line.product))
        item.setText(COL_AMOUNT, fmt(amount, 2))
        item.setData(COL_GOOD, ROLE_PRODUCT, line.product)
        if line.passive > 1e-6:
            item.setForeground(COL_AMOUNT, QColor(theme.GREEN))
            item.setToolTip(COL_AMOUNT, self.ctx.t("calc.passiveTip", tons=fmt(line.passive, 2), coins=fmt(line.passive_cost, 0)))
        for column in (COL_AMOUNT, COL_BUILDINGS, COL_PRODUCTIVITY, COL_WORKFORCE):
            item.setTextAlignment(column, Qt.AlignmentFlag.AlignCenter)
        if line.deposit:
            # island deposit (obsidian): the quarries' / mines' by-product, capped by the deposit, in the Production column
            item.setText(COL_BUILDINGS, self.ctx.t("calc.deposit"))
            item.setForeground(COL_BUILDINGS, QColor(theme.GOLD_SOFT))
            item.setToolTip(COL_BUILDINGS, self.ctx.t("calc.depositTip"))
            share = amount / line.amount if line.amount > 1e-9 else 1.0
            produced = min(line.byproduct, line.deposit_rate) * share
            balance = produced - amount
            item.setText(COL_SOURCE, self.ctx.t("calc.depositByproduct", produced=fmt(produced, 2), balance=fmt(balance, 2, sign=True)))
            item.setForeground(COL_SOURCE, QColor(theme.GREEN if balance >= -1e-6 else theme.RED))
            item.setToolTip(COL_SOURCE, self._deposit_tip(line, share))
        elif line.factory is None and not line.imported and line.fixed:
            # the fixed buildings cover the demand
            item.setText(COL_BUILDINGS, self._fixed_text(line, scale))
            item.setToolTip(COL_BUILDINGS, self._fixed_tip(line, scale))
        elif line.imported and line.net_amount <= 1e-6 and not line.fixed:
            # all of it comes with a trade budget
            item.setText(COL_BUILDINGS, "⇄ " + self.ctx.t("calc.passive"))
            item.setForeground(COL_BUILDINGS, QColor(theme.GREEN))
        elif line.imported:
            text = "⇄ " + self.ctx.t("calc.noFertility" if line.no_fertility else "calc.import")
            item.setText(COL_BUILDINGS, text + (f"  {self._fixed_text(line, scale)}" if line.fixed else ""))
            if line.fixed:
                item.setToolTip(COL_BUILDINGS, self._fixed_tip(line, scale))
            if line.no_fertility:
                item.setToolTip(COL_BUILDINGS, self.ctx.t("calc.noFertilityTip"))
            item.setForeground(COL_BUILDINGS, QColor(theme.RED))
            item.setForeground(COL_GOOD, QColor(theme.RED))
        elif line.factory:
            share = amount / line.amount if line.amount > 1e-9 else 1.0
            covered_tip = self._byproduct_tip(line, share) if line.covered > 1e-6 else ""
            if covered_tip and line.buildings * scale <= 1e-6:
                # fully covered by by-products of other buildings (e.g. resin from charcoal burners with a wonder)
                item.setText(COL_BUILDINGS, self.ctx.t("calc.byproduct"))
                item.setForeground(COL_BUILDINGS, QColor(theme.GOLD_SOFT))
                item.setToolTip(COL_BUILDINGS, covered_tip)
            else:
                fixed = f"  {self._fixed_text(line, scale)}" if line.fixed else ""
                item.setText(COL_BUILDINGS, self._buildings_text(line.buildings * scale) + fixed)
                tip = self._supply_tip(root, line.buildings * scale, region) if root else ""
                tips = [fmt(line.buildings * scale, 2), self._fixed_tip(line, scale) if line.fixed else "", covered_tip, tip]
                item.setToolTip(COL_BUILDINGS, "\n\n".join(t for t in tips if t))
            if covered_tip:
                item.setToolTip(COL_AMOUNT, covered_tip)
        item.setText(COL_USED_BY, self._consumer_text(line))
        item.setToolTip(COL_USED_BY, self._consumer_text(line))
        if top_level or self.island() is not None:
            # every good of the chain can come from another producer (e.g. gold from the mine instead of the
            # washer, or the Egyptian mineral mine) - the choice applies to the good on this island
            combo = self._source_combo(line.product, region, line) if top_level or (line.factory or line.imported) else None
            if combo:
                self.tree.setItemWidget(item, COL_SOURCE, combo)
            elif line.factory and not line.imported:
                item.setText(COL_SOURCE, self.ctx.name(line.factory.guid))
            button = self._boost_button(line)
            if button:
                self.tree.setItemWidget(item, COL_PRODUCTIVITY, button)
        else:
            if line.factory and not line.imported:
                item.setText(COL_SOURCE, self.ctx.name(line.factory.guid))
            if line.boost:
                item.setText(COL_PRODUCTIVITY, f"{fmt(line.boost.percent, 0)}%")
        return item

    def _set_workforce(self, item: QTreeWidgetItem, own: dict[int, float], chain: dict[int, float]) -> None:
        workforce_label = QLabel()
        workforce_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tree.setItemWidget(item, COL_WORKFORCE, workforce_label)
        self._workforce_labels[id(item)] = (workforce_label, own, chain)
        self._update_workforce(item)

    def _update_workforce(self, item: QTreeWidgetItem) -> None:
        entry = self._workforce_labels.get(id(item))
        if not entry:
            return
        workforce_label, own, chain = entry
        show_chain = item.childCount() > 0 and not item.isExpanded()
        workforce_label.setText(self._workforce_html(chain if show_chain else own))
        workforce_label.setToolTip(self.ctx.t("calc.workforceChain") if show_chain else self.ctx.t("calc.workforceOwn"))

    def _path(self, item: QTreeWidgetItem) -> tuple[Any, ...]:
        """A row by the goods from its top row down (the same row after the tree is rebuilt)."""
        path: list[Any] = []
        current: QTreeWidgetItem | None = item
        while current is not None:
            path.append(current.data(COL_GOOD, ROLE_PRODUCT))
            current = current.parent()
        return tuple(reversed(path))

    def _expanded_paths(self) -> tuple[Any, set[tuple[Any, ...]]] | None:
        """The open rows of the tree as shown now (island, view and the rows' paths)."""
        if self.tree.topLevelItemCount() == 0:
            return None
        found: set[tuple[Any, ...]] = set()
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.isExpanded():
                found.add(self._path(item))
            stack.extend(item.child(i) for i in range(item.childCount()))
        return (self.current, self.view_mode), found

    def _restore_expanded(self, expanded: tuple[Any, set[tuple[Any, ...]]] | None, scroll: int) -> None:
        """Open the rows that were open before the tree was rebuilt (same island and view), as they were."""
        if expanded is None or expanded[0] != (self.current, self.view_mode) or not expanded[1]:
            return
        self.tree.blockSignals(True)  # expanding a row would otherwise open its whole chain
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        changed: list[QTreeWidgetItem] = []
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if self._path(item) in expanded[1]:
                item.setExpanded(True)
                changed.append(item)
            stack.extend(item.child(i) for i in range(item.childCount()))
        self.tree.blockSignals(False)
        for item in changed:
            self._update_workforce(item)
        QTimer.singleShot(0, lambda: self.tree.verticalScrollBar().setValue(scroll))

    def _item_expanded(self, item: QTreeWidgetItem) -> None:
        # expanding a good opens its complete chain
        for child in child_items(item):
            if child.childCount() and not child.isExpanded():
                child.setExpanded(True)
        self._update_workforce(item)

    def _item_collapsed(self, item: QTreeWidgetItem) -> None:
        self._update_workforce(item)

    def _item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._filling or column != COL_GOOD or not item.data(COL_GOOD, ROLE_NEED_ROW):
            return
        product = item.data(COL_GOOD, ROLE_PRODUCT)
        self.set_need_supplied(product, item.checkState(COL_GOOD) == Qt.CheckState.Checked)

    def _add_children(
        self,
        item: QTreeWidgetItem,
        result: IslandResult,
        line: ProductionLine,
        scale: float,
        region: str | None,
        depth: int,
        seen: frozenset[int],
        root: tuple[int, float] | None = None,
    ) -> dict[int, float]:
        """Add the chain below ``item``; returns the workforce of the whole sub chain."""
        chain: dict[int, float] = {}
        if line.workforce is not None:
            chain[line.workforce] = line.workforce_amount * scale
        if depth > 10:
            return chain
        for product, amount in line.inputs.items():
            child_line = result.lines.get(product)
            if child_line is None or product in seen:
                continue
            child_amount = amount * scale
            child_scale = child_amount / child_line.amount if child_line.amount > 1e-12 else 0.0
            child = self._row(item, child_line, child_amount, child_scale, region, top_level=False, root=root)
            child_chain = self._add_children(child, result, child_line, child_scale, region, depth + 1, seen | {product}, root)
            own = {child_line.workforce: child_line.workforce_amount * child_scale} if child_line.workforce is not None else {}
            self._set_workforce(child, own, child_chain)
            for guid, value in child_chain.items():
                chain[guid] = chain.get(guid, 0.0) + value
        return chain

    def _need_rows(self, result: IslandResult) -> list[tuple[int, float, bool]]:
        """(product, t/min, supplied) for every consumed good of the residents, incl. switched off needs."""
        island = self.island()
        direct: dict[int, float] = {}
        for product, line in result.lines.items():
            value = sum(v for k, v in line.consumers.items() if k.startswith(("need:", "extra", "island:", "export:", "material")))
            if value > 1e-9:
                direct[product] = value
        rows = [(p, v, True) for p, v in direct.items()]
        if island is not None:
            seen = set(direct)
            for level_guid, houses in island.residences.items():
                residence = self.ctx.data.residence_by_level.get(level_guid)
                if not residence or houses <= 0:
                    continue
                disabled = set(island.disabled_needs.get(level_guid, []))
                for entry in residence["needs"]:
                    need = self.ctx.data.needs.get(entry["need"])
                    if not need or need["isPublicService"] or not entry["consumptionRate"] or entry["onlyThroughBuff"]:
                        continue
                    if need["guid"] in disabled and need["product"] not in seen:
                        rows.append((need["product"], 0.0, False))
                        seen.add(need["product"])
        order = self._need_order(result)
        rows.sort(key=lambda r: (order.get(r[0], (99, 9999)), self.ctx.data.product_order(r[0])))
        return rows

    def _fill_tree(self) -> None:
        in_game = self.view_mode == 3
        routes = self.view_mode == 4
        tiles = self.view_mode == 0 and self.tiles_box.isChecked()
        if routes:
            # the island filter first: the view fills once, when it is shown (or now, when it is already visible)
            island = self.island()
            self.trade_routes.set_island(island.id if island is not None else None)
        self.tree_stack.setCurrentIndex(3 if routes else 1 if in_game else 2 if tiles else 0)
        self.tiles_box.setVisible(self.view_mode == 0)
        for widget in (self.expand_button, self.collapse_button):
            widget.setVisible(not in_game and not tiles and not routes)
        self.round_box.setVisible(not in_game and not routes)
        if routes:
            return
        if in_game:
            self.progress.fill(self.island(), self.result())
            return
        if tiles:
            self.need_tiles.fill(self.result())
            return
        expanded = self._expanded_paths()
        scroll = self.tree.verticalScrollBar().value()
        self._filling = True
        for column in (COL_EXISTING, COL_MISSING):
            self.tree.setColumnHidden(column, self.view_mode not in (0, 1) or self.island() is None)
        self.tree.setColumnHidden(COL_ATTRIBUTES, self.view_mode != 0)
        self.tree.clear()
        self._workforce_labels.clear()
        self._house_rates: dict[int, list[tuple[int, float, bool]]] = {}
        self._attribute_width = 0
        result = self.result()
        region = result.region
        island = self.island()
        self.empty_hint.setVisible(not self.ctx.plan.islands)
        if self.view_mode == 0:
            for product, amount, supplied in self._need_rows(result):
                line = result.lines.get(product)
                if line is None or not supplied:
                    item = QTreeWidgetItem([self.ctx.name(product)])
                    item.setIcon(COL_GOOD, self.icons.icon(product, 28))
                    item.setForeground(COL_GOOD, QColor(theme.FG_DIM))
                    item.setText(COL_SOURCE, self.ctx.t("calc.notSuppliedNeed"))
                    item.setForeground(COL_SOURCE, QColor(theme.FG_DIM))
                    self.tree.addTopLevelItem(item)
                else:
                    scale = amount / line.amount if line.amount else 0.0
                    item = self._row(self.tree, line, amount, scale, region, top_level=True, root=(product, amount))
                    if not line.imported:
                        chain = self._add_children(item, result, line, scale, region, 0, frozenset({product}), (product, amount))
                        own = {line.workforce: line.workforce_amount * scale} if line.workforce is not None else {}
                        self._set_workforce(item, own, chain)
                self._set_need_attributes(item, result, product)
                if island is not None:
                    item.setData(COL_GOOD, ROLE_PRODUCT, product)
                    item.setData(COL_GOOD, ROLE_NEED_ROW, True)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(COL_GOOD, Qt.CheckState.Checked if supplied else Qt.CheckState.Unchecked)
                    item.setToolTip(COL_GOOD, self.ctx.t("calc.needCheckbox"))
            if self._attribute_width:
                # every attribute visible: the column grows with its widest entry ("Used by" takes the rest)
                self.tree.setColumnWidth(COL_ATTRIBUTES, max(120, self._attribute_width))
            if island is not None:
                # built and missing buildings on every production row (for the whole island, as in "All buildings")
                pending = list(top_items(self.tree))
                while pending:
                    row = pending.pop()
                    pending.extend(child_items(row))
                    line = result.lines.get(row.data(COL_GOOD, ROLE_PRODUCT))
                    if line is not None and line.factory is not None and not line.imported:
                        self._existing_widgets(row, island, line)
        elif self.view_mode == 1:
            for product, line in sorted(result.lines.items(), key=lambda kv: self.ctx.data.product_order(kv[0])):
                if not line.imported:
                    root = (product, line.amount) if product in self.ctx.data.need_products else None
                    item = self._row(self.tree, line, line.amount, 1.0, region, top_level=True, root=root)
                    if line.workforce is not None:
                        self._set_workforce(item, {line.workforce: line.workforce_amount}, {line.workforce: line.workforce_amount})
                    if island is not None and line.factory is not None:
                        self._existing_widgets(item, island, line)
        else:
            for product, amount in sorted(result.imports.items(), key=lambda kv: self.ctx.data.product_order(kv[0])):
                line = result.lines.get(product) or ProductionLine(product, None, amount, imported=True)
                self._row(self.tree, line, amount, 1.0, region, top_level=True)
            # what the trade budgets sent from the Trade page bring
            for product, line in sorted(result.lines.items(), key=lambda kv: self.ctx.data.product_order(kv[0])):
                if line.passive > 1e-6:
                    item = self._row(
                        self.tree, line, line.passive, line.passive / line.amount if line.amount else 0.0, region, top_level=False
                    )
                    item.setText(COL_SOURCE, "⇄ " + self.ctx.t("calc.passive"))
                    item.setForeground(COL_SOURCE, QColor(theme.GREEN))
            # exports to other islands
            for product, line in sorted(result.lines.items(), key=lambda kv: self.ctx.data.product_order(kv[0])):
                exported = sum(v for k, v in line.consumers.items() if k.startswith(("island:", "export:")))
                if exported > 1e-9:
                    item = self._row(self.tree, line, exported, exported / line.amount if line.amount else 0, region, top_level=False)
                    item.setText(COL_SOURCE, "→ " + self.ctx.t("calc.export"))
        self._fit_columns()
        self._filling = False
        self._restore_expanded(expanded, scroll)

    def _fit_columns(self) -> None:
        """Producer and workforce columns exactly as wide as their widest entry (combos: their selected text)."""
        header = self.tree.header()
        metrics = self.tree.fontMetrics()
        widths = {COL_SOURCE: header.sectionSizeHint(COL_SOURCE), COL_WORKFORCE: header.sectionSizeHint(COL_WORKFORCE)}

        def visit(item: QTreeWidgetItem) -> None:
            for column, current in list(widths.items()):
                widget = self.tree.itemWidget(item, column)
                if isinstance(widget, QComboBox):
                    needed = widget.fontMetrics().horizontalAdvance(widget.currentText()) + widget.iconSize().width() + 48
                elif widget is not None:
                    needed = widget.sizeHint().width() + 12
                elif item.text(column):
                    needed = metrics.horizontalAdvance(item.text(column)) + 24
                else:
                    needed = 0
                # child rows are indented in the first column only, so no extra space is needed here
                widths[column] = max(current, needed)
            for child in child_items(item):
                visit(child)

        for row in top_items(self.tree):
            visit(row)
        for column, width in widths.items():
            self.tree.setColumnWidth(column, width)

    def _attribute_html(self, attributes: dict[str, float]) -> str:
        order = [a for a in ATTRIBUTE_ORDER if a in attributes] + sorted(a for a in attributes if a not in ATTRIBUTE_ORDER)
        return "&nbsp;&nbsp;".join(
            f"{icon_html(self.ctx.data.icon_path(self.attribute_icon(a)), 16)}&nbsp;{fmt(attributes[a], 0, sign=attributes[a] < 0)}"
            for a in order
            if abs(attributes[a]) > 0.05
        )

    def _attribute_text(self, attributes: dict[str, float]) -> str:
        names = self.ctx.data.need_attributes
        order = [a for a in ATTRIBUTE_ORDER if a in attributes] + sorted(a for a in attributes if a not in ATTRIBUTE_ORDER)
        return ", ".join(
            f"{self.ctx.i18n.loca(names.get(a)) if a in names else a} {fmt(attributes[a], 0)}" for a in order if abs(attributes[a]) > 0.05
        )

    def _set_need_attributes(self, item: QTreeWidgetItem, result: IslandResult, product: int) -> None:
        """Attributes the residents gain from a supplied need: total over the tiers, per tier in the tooltip."""
        total: dict[str, float] = {}
        lines: list[str] = []
        for lvl in result.levels:
            attributes = lvl.need_attributes.get(product)
            if not attributes:
                continue
            for attribute, value in attributes.items():
                total[attribute] = total.get(attribute, 0.0) + value
            houses = fmt(lvl.houses, 0)
            lines.append(f"{self.ctx.name(lvl.level)} ({houses} {self.ctx.t('game.residences')}): {self._attribute_text(attributes)}")
        if not total:
            return
        widget = QLabel(self._attribute_html(total))
        widget.setToolTip("\n".join(lines))
        self.tree.setItemWidget(item, COL_ATTRIBUTES, widget)
        self._attribute_width = max(self._attribute_width, widget.sizeHint().width() + 16)

    def _existing_widgets(self, item: QTreeWidgetItem, island: IslandPlan, line: ProductionLine) -> None:
        factory = line.factory.guid if line.factory else 0
        spin = NoWheelSpinBox()
        spin.setRange(0, 100000)
        spin.setValue(island.existing.get(factory, 0))
        spin.setKeyboardTracking(False)
        spin.setToolTip(self.ctx.t("calc.existingTip"))
        spin.valueChanged.connect(lambda value, f=factory: self._set_existing(f, value))
        self.tree.setItemWidget(item, COL_EXISTING, spin)
        needed = math.ceil(line.buildings - 1e-6) if line.buildings > 1e-6 else 0
        missing = needed - island.existing.get(factory, 0)
        item.setText(COL_MISSING, fmt(missing, 0, sign=True) if missing else "✓")
        item.setToolTip(COL_MISSING, self.ctx.t("calc.missingTip", needed=fmt(needed, 0), built=fmt(island.existing.get(factory, 0), 0)))
        item.setTextAlignment(COL_MISSING, Qt.AlignmentFlag.AlignCenter)
        item.setForeground(COL_MISSING, QColor(theme.RED if missing > 0 else theme.GREEN))

    def _set_existing(self, factory: int, value: int) -> None:
        island = self.island()
        if island is None:
            return
        if value:
            island.existing[factory] = value
        else:
            island.existing.pop(factory, None)
        self._changed()

    def _need_order(self, result: IslandResult) -> dict[int, tuple[int, int]]:
        """Fixed order of the consumed goods: need category (in-game order: food, fashion, ...), then the order
        in which the residents' need lists name them (lower tiers first). Independent of the amounts."""
        categories = {cid: index for index, cid in enumerate(self.ctx.data.need_categories)}
        island = self.island()
        level_guids = list(island.residences) if island is not None else [lvl.level for lvl in result.levels]
        levels = sorted(
            (self.ctx.data.levels[g] for g in level_guids if g in self.ctx.data.levels),
            key=lambda lvl: (lvl.get("group") or 0, lvl.get("tier", 0)),
        )
        order: dict[int, tuple[int, int]] = {}
        position = 0
        for level in levels:
            residence = self.ctx.data.residence_by_level.get(level["guid"]) or {}
            for entry in residence.get("needs", []):
                need = self.ctx.data.needs.get(entry["need"])
                if need and need.get("product") not in order:
                    order[need["product"]] = (categories.get(need.get("category") or "", 99), position)
                    position += 1
        return order
