"""Calculator "Needs" as tiles: one tile per need good (icon, buildings built / needed, t/min); a click opens the
details (consumers, attributes, workforce) with the production chain, whose buildings open the productivity dialog."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from paxplanner.model.engine import IslandResult, ProductionLine
from paxplanner.ui import theme
from paxplanner.ui.chain_diagram import ChainDiagram
from paxplanner.ui.widgets import FlowLayout, fmt, icon_html, label, participant_name

if TYPE_CHECKING:
    from paxplanner.ui.calculator_tab import CalculatorTab

TILE_WIDTH = 190
TILE_HEIGHT = 178  # all tiles alike, also with a two line name


def _centered(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(4)
    row.addStretch(1)
    for widget in widgets:
        row.addWidget(widget)
    row.addStretch(1)
    return row


class NeedTile(QFrame):
    """Good of a need: icon + name, built / needed buildings (built editable on an island), t/min; click: details."""

    def __init__(self, tab: CalculatorTab, product: int, line: ProductionLine | None, supplied: bool):
        super().__init__()
        self.tab = tab
        self.product = product
        ctx = tab.ctx
        island = tab.island()
        self.setObjectName("panel")
        self.setFixedSize(TILE_WIDTH, TILE_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(ctx.t("tiles.clickTip"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(4)

        factory = line.factory if line is not None and not line.imported else None
        icon = QLabel()
        icon.setPixmap(tab.icons.pixmap(product, 44))
        layout.addLayout(_centered(icon))
        if factory is not None and line is not None and line.boost is not None:
            boost = QPushButton(f"{fmt(line.boost.percent, 0)}%", self)
            boost.setToolTip(ctx.t("tiles.boostTip"))
            boost.setStyleSheet("padding: 2px 6px;")
            boost.adjustSize()
            guid = factory.guid
            boost.clicked.connect(lambda: tab.edit_boost(guid, boost))
            if line.boost.percent > 100.5:
                boost.setStyleSheet(f"padding: 2px 6px; color: {theme.GREEN};")
            boost.move(TILE_WIDTH - boost.width() - 6, 6)  # in the corner: the icon stays centred
        name = label(ctx.name(product), wrap=True)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setStyleSheet("font-weight: bold;")
        layout.addWidget(name)
        layout.addStretch(1)

        house = QLabel()
        building_icon = ctx.data.ui_icon("buildings")  # a file path (not an icon id of the game data)
        if building_icon:
            house.setPixmap(
                QPixmap(str(building_icon)).scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        if not supplied:
            layout.addLayout(_centered(label(ctx.t("calc.notSuppliedNeed"), "dim")))
        elif factory is None or line is None:
            no_fertility = line is not None and line.no_fertility
            imported = label("⇄ " + ctx.t("calc.noFertility" if no_fertility else "calc.import"))
            imported.setStyleSheet(f"color: {theme.RED};")
            layout.addLayout(_centered(imported))
        else:
            needed = math.ceil(line.buildings - 1e-6) if tab.round_box.isChecked() else line.buildings
            needed_text = label(f"/ {fmt(needed, 0 if isinstance(needed, int) else 2)}")
            if island is not None:
                built = island.existing.get(factory.guid, 0)
                spin = QSpinBox()
                spin.setRange(0, 100_000)
                spin.setValue(built)
                spin.setFixedWidth(78)
                spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
                spin.setKeyboardTracking(False)
                spin.setToolTip(ctx.t("calc.existingTip"))
                spin.valueChanged.connect(lambda value, g=factory.guid: self._set_existing(g, value))
                layout.addLayout(_centered(house, spin, needed_text))
            else:
                # all islands: the buildings entered on the islands, summed (they are entered per island)
                built = sum(i.existing.get(factory.guid, 0) for i in ctx.plan.islands)
                count = label(str(built))
                count.setToolTip(ctx.t("tiles.builtAllTip"))
                layout.addLayout(_centered(house, count, needed_text))
            color = theme.GREEN if built + 1e-6 >= line.buildings else theme.RED
            self.setStyleSheet(f"QFrame#panel {{ border: 1px solid {color}; }}")
            # the difference to build (+) or built beyond the need (−), as the Missing column
            missing = (math.ceil(line.buildings - 1e-6) if line.buildings > 1e-6 else 0) - built
            difference = label(fmt(missing, 0, sign=True) if missing else "✓")
            difference.setStyleSheet(f"color: {theme.RED if missing > 0 else theme.GREEN};")
            difference.setToolTip(ctx.t("calc.missingTip", needed=fmt(missing + built, 0), built=fmt(built, 0)))
            layout.addLayout(_centered(difference))
        amount = line.amount if line is not None else 0.0
        per_minute = label(ctx.t("tiles.perMinute", amount=fmt(amount, 2)), "dim")
        per_minute.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(per_minute)

    def _set_existing(self, factory: int, value: int) -> None:
        island = self.tab.island()
        if island is None:
            return
        if value > 0:
            island.existing[factory] = value
        else:
            island.existing.pop(factory, None)
        self.tab.ctx.plan_modified()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            # parent: the window (the tiles are rebuilt while the dialog is open)
            NeedDetailDialog(self.tab, self.product, self.tab.window()).exec()
            return
        super().mousePressEvent(event)


class NeedTilesView(QScrollArea):
    def __init__(self, tab: CalculatorTab):
        super().__init__()
        self.tab = tab
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._holder = QWidget()
        self.flow = FlowLayout(self._holder, h_spacing=10, v_spacing=10)
        self.setWidget(self._holder)

    def fill(self, result: IslandResult) -> None:
        while self.flow.count():
            item = self.flow.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()  # deleteLater happens later: old tiles must not overlap the new ones
                widget.setParent(None)
                widget.deleteLater()
        for product, _amount, supplied in self.tab._need_rows(result):
            self.flow.addWidget(NeedTile(self.tab, product, result.lines.get(product), supplied))


class NeedDetailDialog(QDialog):
    """Who consumes the good and which attributes it gives (each with a sum), and its production chain with the
    workforce it needs (click a building: its items and effects)."""

    def __init__(self, tab: CalculatorTab, product: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.tab = tab
        self.product = product
        ctx = tab.ctx
        self.setWindowTitle(ctx.name(product))
        self.resize(1150, 780)
        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(tab.icons.pixmap(product, 52))
        head.addWidget(icon)
        head.addWidget(label(ctx.name(product), "title"))
        head.addStretch(1)
        layout.addLayout(head)
        columns = QHBoxLayout()
        self.consumers = label("", wrap=True)
        self.attributes = label("", wrap=True)
        for widget in (self.consumers, self.attributes):
            widget.setTextFormat(Qt.TextFormat.RichText)
            widget.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            columns.addWidget(widget, 1)
        layout.addLayout(columns)
        self.workforce = label("", wrap=True)
        self.workforce.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.workforce)
        layout.addWidget(label(ctx.t("tiles.chainHint"), "dim", wrap=True))
        self.diagram = ChainDiagram(tab.icons, self._step_name, deposit_products=ctx.data.deposit_products)
        self.diagram.productivityChanged.connect(self._productivity)
        self.diagram.factoryClicked.connect(self._edit_boost)
        layout.addWidget(self.diagram, 1)
        close = QPushButton(ctx.t("research.close"))
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        layout.addLayout(row)
        self.refresh()

    def _step_name(self, product: int, factory: int | None) -> str:
        ctx = self.tab.ctx
        if factory:
            return f"{ctx.name(product)} · {ctx.name(factory)}\n{ctx.t('tiles.clickBuilding')}"
        return f"{ctx.name(product)} · {ctx.t('calc.import')}"

    def refresh(self) -> None:
        tab = self.tab
        ctx = tab.ctx
        t = ctx.t
        result = tab.result()
        line = result.lines.get(self.product)
        consumers: list[str] = []
        total = 0.0
        if line is not None:
            for key, amount in sorted(line.consumers.items(), key=lambda kv: -kv[1]):
                kind, _, ref = key.partition(":")
                if kind in ("need", "factory", "silo", "fixed"):
                    name, icon = ctx.name(int(ref)), icon_html(ctx.data.icon_of(int(ref)), 18)
                elif kind == "island":
                    other = ctx.plan.island(ref)
                    name, icon = "→ " + (other.name if other else "?"), ""
                elif kind == "export":
                    name, icon = "→ " + participant_name(ctx, int(ref)), ""
                elif kind == "material":
                    name, icon = t("calc.materials"), ""
                else:
                    name, icon = t("calc.extraDemand"), ""
                consumers.append(f"{icon} {name}: <b>{fmt(amount, 2)}</b> t/min")
                total += amount
        if consumers:
            consumers.append(f"<br><b>{t('tiles.sum')}: {fmt(total, 2)} t/min</b>")
        self.consumers.setText(f"<b>{t('tiles.consumers')}</b><br>" + "<br>".join(consumers or ["–"]))
        attributes: list[str] = []
        summed: dict[str, float] = {}
        for lvl in result.levels:
            gained = lvl.need_attributes.get(self.product)
            if not gained:
                continue
            attributes.append(f"{icon_html(ctx.data.icon_of(lvl.level), 18)} {ctx.name(lvl.level)}: {tab._attribute_html(gained)}")
            for attribute, value in gained.items():
                summed[attribute] = summed.get(attribute, 0.0) + value
        if summed:
            attributes.append(f"<br><b>{t('tiles.sum')}:</b> {tab._attribute_html(summed)}")
        self.attributes.setText(f"<b>{t('calc.needAttributes')}</b><br>" + "<br>".join(attributes or ["–"]))

        island = tab.island()
        engine = ctx.engine()
        amount = line.amount if line is not None else 0.0
        chain = engine.chain(island, self.product, amount, result.region)
        workforce: dict[int, float] = {}
        for node in chain.walk():
            if node.factory is not None and node.workforce is not None and node.buildings > 1e-9:
                workforce[node.workforce] = workforce.get(node.workforce, 0.0) + node.workforce_amount
        parts = [f"{icon_html(ctx.data.icon_of(g), 18)} {fmt(v, 0)} {ctx.name(g)}" for g, v in workforce.items() if v > 0.05]
        self.workforce.setText(f"<b>{t('tiles.chainWorkforce')}</b> " + ("&nbsp;&nbsp;".join(parts) or "–"))
        self.diagram.set_chain(chain, None)

    def _productivity(self, factory_guid: int, percent: float) -> None:
        island = self.tab.island()
        factory = self.tab.ctx.data.factories.get(factory_guid)
        if island is None or factory is None:
            return
        island.factory(factory_guid).manual_productivity = self.tab.ctx.engine().manual_for_target(island, factory, percent)
        self.tab.ctx.plan_modified()
        self.tab.refresh()
        self.refresh()

    def _edit_boost(self, factory_guid: int) -> None:
        if self.tab.edit_boost(factory_guid, self):
            self.tab.refresh()
            self.refresh()
