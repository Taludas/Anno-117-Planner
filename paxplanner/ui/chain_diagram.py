"""Production chain diagram: raw materials on the left, the end product on the right (like the in-game chain view).

Each production step shows the good's icon, the number of buildings ("3x") and an editable productivity.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDoubleSpinBox, QGraphicsScene, QGraphicsView, QSpinBox

from paxplanner.model.engine import ChainNode
from paxplanner.ui import theme
from paxplanner.ui.widgets import Icons, fmt

BOX = 64
LABEL = 64  # space left of each box for the building count ("3x"); connectors end there
COLUMN_WIDTH = 240
ROW_HEIGHT = 130


@dataclass
class _Step:
    key: tuple[int, int | None]  # (product, factory)
    product: int
    factory: int | None
    buildings: float = 0.0
    percent: float = 100.0
    depth: int = 0
    children: list[tuple[int, int | None]] = field(default_factory=list)
    fuel_children: list[tuple[int, int | None]] = field(default_factory=list)
    order: int = 0
    is_fuel: bool = False


class ChainDiagram(QGraphicsView):
    productivityChanged = Signal(int, float)  # factory GUID, total productivity in %
    endBuildingsChanged = Signal(int)
    factoryClicked = Signal(int)  # factory GUID of a clicked building box

    def __init__(self, icons: Icons, tooltip_name, parent=None, deposit_products: set[int] | None = None):
        super().__init__(parent)
        self.icons = icons
        self.tooltip_name = tooltip_name
        self.deposit_products = deposit_products or set()  # island deposits (obsidian): by-product, not imported
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor(theme.BG_MAIN))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setMinimumHeight(260)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_chain(self, root: ChainNode, end_buildings: int | None) -> None:
        # A fresh scene each time: QGraphicsScene.clear() with embedded widgets can crash PySide.
        old_scene = self.scene()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        if old_scene is not None:
            old_scene.deleteLater()
        steps: dict[tuple[int, int | None], _Step] = {}
        counter = [0]

        def visit(node: ChainNode, depth: int) -> tuple[int, int | None]:
            key = (node.product, node.factory.guid if node.factory else None)
            step = steps.get(key)
            if step is None:
                step = _Step(key, node.product, key[1], order=counter[0], is_fuel=node.is_fuel)
                counter[0] += 1
                steps[key] = step
            step.buildings += node.buildings
            step.percent = node.boost.percent if node.boost else 100.0
            if not node.is_fuel:
                step.depth = max(step.depth, depth)
            for child in node.children:
                child_key = visit(child, depth + 1)
                target = step.fuel_children if child.is_fuel else step.children
                if child_key not in target:
                    target.append(child_key)
            return key

        root_key = visit(root, 0)
        regular = [s for s in steps.values() if not s.is_fuel]
        max_depth = max(s.depth for s in regular)
        columns: dict[int, list[_Step]] = {}
        for step in sorted(regular, key=lambda s: s.order):
            columns.setdefault(step.depth, []).append(step)
        tallest = max(len(c) for c in columns.values())
        positions: dict[tuple[int, int | None], QPointF] = {}
        for depth, column in columns.items():
            x = (max_depth - depth) * COLUMN_WIDTH
            offset = (tallest - len(column)) * ROW_HEIGHT / 2
            for row, step in enumerate(column):
                positions[step.key] = QPointF(x, offset + row * ROW_HEIGHT)
        # fuel (coal) is drawn below the buildings that burn it
        fuel_row_y = tallest * ROW_HEIGHT + 20
        fuel_steps = [s for s in steps.values() if s.is_fuel]
        for index, step in enumerate(fuel_steps):
            consumers = [positions[s.key] for s in regular if step.key in s.fuel_children]
            x = sum(c.x() for c in consumers) / len(consumers) + COLUMN_WIDTH / 2 if consumers else index * COLUMN_WIDTH
            positions[step.key] = QPointF(x + index * 20, fuel_row_y)

        edge_pen = QPen(QColor(theme.GOLD_SOFT), 2)
        edge_pen.setColor(QColor(201, 178, 124, 150))
        for step in steps.values():
            parent = positions[step.key]
            for child_key in step.children:
                child = positions[child_key]
                start = QPointF(child.x() + BOX, child.y() + BOX / 2)
                end = QPointF(parent.x() - LABEL, parent.y() + BOX / 2)
                path = QPainterPath(start)
                mid = (start.x() + end.x()) / 2
                path.cubicTo(QPointF(mid, start.y()), QPointF(mid, end.y()), end)
                scene.addPath(path, edge_pen)
            for fuel_key in step.fuel_children:
                fuel = positions.get(fuel_key)
                if fuel is None:
                    continue
                start = QPointF(fuel.x() + BOX / 2, fuel.y())
                end = QPointF(parent.x() + BOX / 2, parent.y() + BOX + 50)
                path = QPainterPath(start)
                mid = (start.y() + end.y()) / 2
                path.cubicTo(QPointF(start.x(), mid), QPointF(end.x(), mid), end)
                scene.addPath(path, edge_pen)

        count_font = QFont(theme.TITLE_FONT, 16)
        for step in steps.values():
            pos = positions[step.key]
            deposit = step.factory is None and step.product in self.deposit_products
            imported = step.factory is None and not deposit
            if deposit:
                box = scene.addRect(
                    QRectF(pos.x(), pos.y(), BOX, BOX), QPen(QColor(theme.GOLD_SOFT), 2, Qt.PenStyle.DotLine), QBrush(QColor(theme.BG_ROW))
                )
                box.setToolTip(self.tooltip_name(step.product, step.factory))
                pix = scene.addPixmap(self.icons.pixmap(step.product, BOX - 12))
                pix.setPos(pos.x() + 6, pos.y() + 6)
                pix.setToolTip(box.toolTip())
                text = scene.addText("◆")
                text.setDefaultTextColor(QColor(theme.GOLD_SOFT))
                text.setPos(pos.x() - 30, pos.y() + 18)
                continue
            box_pen = QPen(
                QColor(theme.GOLD_SOFT if not imported else theme.RED), 2, Qt.PenStyle.SolidLine if not imported else Qt.PenStyle.DashLine
            )
            box = scene.addRect(QRectF(pos.x(), pos.y(), BOX, BOX), box_pen, QBrush(QColor(theme.BG_ROW)))
            box.setToolTip(self.tooltip_name(step.product, step.factory))
            pix = scene.addPixmap(self.icons.pixmap(step.product, BOX - 12))
            pix.setPos(pos.x() + 6, pos.y() + 6)
            pix.setToolTip(box.toolTip())
            if step.factory:
                box.setData(0, step.factory)
                pix.setData(0, step.factory)
                box.setCursor(Qt.CursorShape.PointingHandCursor)
                pix.setCursor(Qt.CursorShape.PointingHandCursor)
            if imported:
                text = scene.addText("⇄")
                text.setDefaultTextColor(QColor(theme.RED))
                text.setPos(pos.x() - 30, pos.y() + 18)
                continue
            built = math.ceil(step.buildings - 1e-6) if step.buildings > 1e-6 else 0
            if step.key == root_key and end_buildings is not None:
                spin = QSpinBox()
                spin.setRange(1, 999)
                spin.setValue(end_buildings)
                spin.setSuffix("x")
                spin.setFixedWidth(LABEL - 6)
                spin.valueChanged.connect(self.endBuildingsChanged.emit)
                proxy = scene.addWidget(spin)
                proxy.setPos(pos.x() - LABEL, pos.y() + BOX / 2 - 14)
            else:
                count = scene.addSimpleText(f"{built}x", count_font)
                count.setBrush(QColor(theme.FG_MAIN))
                width = count.boundingRect().width()
                count.setPos(pos.x() - width - 8, pos.y() + BOX / 2 - count.boundingRect().height() / 2)
                count.setToolTip(fmt(step.buildings, 2))
            exact = scene.addSimpleText(fmt(step.buildings, 2), QFont(theme.BODY_FONT, 9))
            exact.setBrush(QColor(theme.FG_DIM))
            exact.setPos(pos.x() + BOX / 2 - exact.boundingRect().width() / 2, pos.y() + BOX + 2)
            productivity = QDoubleSpinBox()
            productivity.setRange(1, 2000)
            productivity.setDecimals(0)
            productivity.setSingleStep(5)
            productivity.setSuffix(" %")
            productivity.setValue(step.percent)
            productivity.setFixedWidth(84)
            productivity.setKeyboardTracking(False)
            factory = step.factory
            productivity.valueChanged.connect(lambda value, f=factory: self.productivityChanged.emit(f, value))
            proxy = scene.addWidget(productivity)
            proxy.setPos(pos.x() + BOX / 2 - 42, pos.y() + BOX + 20)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -10, 20, 10))
        self._fit()

    def mousePressEvent(self, event) -> None:
        item = self.itemAt(event.position().toPoint())
        factory = item.data(0) if item is not None else None
        if event.button() == Qt.MouseButton.LeftButton and isinstance(factory, int):
            self.factoryClicked.emit(factory)
            event.accept()
            return
        super().mousePressEvent(event)

    def _fit(self) -> None:
        rect = self.scene().sceneRect()
        self.resetTransform()
        if rect.width() > self.viewport().width() or rect.height() > self.viewport().height():
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()
