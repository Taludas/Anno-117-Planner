"""Questline Explorer (Wiki): every quest of the game as a table of its components and as a diagram.

Left the quests by quest giver (residents per province, traders, pirates, rivals, emperor, governor decisions, ...),
in the middle the selected quest: its components nested by quest line, below the flow diagram of one container
level (double-click a quest line to open it), on the right the details of the selected component (texts, options,
costs, conditions, rewards) or, without a selection, the overview of the quest (how it starts, outcomes, rewards).
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QModelIndex, QPointF, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFileDialog,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionGraphicsItem,
    QStyleOptionViewItem,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model import quests as Q
from paxplanner.model.gamedata import MONEY
from paxplanner.model.quests import Json
from paxplanner.model.wiki import decision_cost, goods_amount
from paxplanner.ui import theme
from paxplanner.ui.widgets import Icons, fmt, label, remember_splitter

NODE_W = 196.0
NODE_H = 66.0
ICON = 40

# colours of the component classes in the diagram (fill, border)
CLASS_COLORS = {
    "container": ("#2b4d7a", "#7fa7d9"),
    "starter": ("#1d5b8c", "#6db3ea"),
    "decision": ("#6b5a12", "#e3c443"),
    "objective": ("#2c4a3a", "#8cc59a"),
    "message": ("#42365e", "#a593d6"),
    "check": ("#4a2e55", "#c58ad6"),
    "sequence": ("#2a3647", "#7d8ba0"),
    "end": ("#5a1f1f", "#e07a6f"),
    "success": ("#2f5a18", "#8fd05a"),
    "loop": ("#2a3647", "#7d8ba0"),
    "option": ("#3a3212", "#e3c443"),
    "finish": ("#1b2c44", "#7fa7d9"),
    "gain": ("#14402f", "#f0c75e"),  # an object (a ship) handed over to the player
    "yes": ("#24381c", "#8fd05a"),
    "no": ("#3e1f1f", "#e07a6f"),
    "outside": ("#13233a", "#5d6f88"),
}
EDGE_COLORS = {"good": theme.GREEN, "bad": "#e0685a", "option": theme.GOLD, "other": "#8fa0b8", "ref": "#5d6f88"}


def _edge_color(edge: Q.Edge) -> str:
    if edge.dashed:
        return EDGE_COLORS["ref"]
    if edge.kind in Q.GOOD_EDGES or edge.kind == "resultYes":
        return EDGE_COLORS["good"]
    if edge.kind in Q.BAD_EDGES or edge.kind == "resultNo":
        return EDGE_COLORS["bad"]
    if edge.kind in ("option", "choice", "outcome"):
        return EDGE_COLORS["option"]
    return EDGE_COLORS["other"]


# ---------------------------------------------------------------------- diagram


class NodeItem(QGraphicsItem):
    """One component: coloured box with the class, the text and the portrait / icon of the component."""

    def __init__(
        self, guid: int, css_class: str, kind_text: str, title: str, icon: QPixmap | None, badges: list[QPixmap], container: bool = False
    ):
        super().__init__()
        self.guid = guid
        self.css_class = css_class
        self.kind_text = kind_text
        self.title = title
        self.icon = icon
        self.badges = badges
        self.container = container
        self.dead_end = False  # the branch ends here while a parallel branch goes on: a small end mark below
        self.selected = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(title)

    def boundingRect(self) -> QRectF:
        return QRectF(-3, -3, NODE_W + 6, NODE_H + (20 if self.dead_end else 6))

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        fill, border = CLASS_COLORS.get(self.css_class, CLASS_COLORS["sequence"])
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, NODE_W, NODE_H)
        pen = QPen(QColor(theme.GOLD if self.selected else border), 3 if self.selected else 1.4)
        if self.css_class == "outside":
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(rect, 7, 7)
        if self.container:
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 5, 5)
        left = 8.0
        if self.icon is not None and not self.icon.isNull():
            painter.drawPixmap(int(left), int((NODE_H - ICON) / 2), ICON, ICON, self.icon)
            left += ICON + 6
        width = NODE_W - left - 6
        small = QFont(painter.font())
        small.setPointSizeF(7.5)
        painter.setFont(small)
        painter.setPen(QColor(theme.FG_DIM))
        painter.drawText(QRectF(left, 4, width, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.kind_text)
        text_font = QFont(painter.font())
        text_font.setPointSizeF(9.0)
        painter.setFont(text_font)
        painter.setPen(QColor(theme.FG_MAIN))
        metrics = QFontMetrics(text_font)
        lines = _wrap(self.title, metrics, width, 3)
        painter.drawText(QRectF(left, 19, width, NODE_H - 21), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, "\n".join(lines))
        if self.dead_end:  # a short stub ending in a bar
            painter.setPen(QPen(QColor(EDGE_COLORS["other"]), 1.6))
            painter.drawLine(QPointF(NODE_W / 2, NODE_H), QPointF(NODE_W / 2, NODE_H + 11))
            painter.setPen(QPen(QColor(EDGE_COLORS["other"]), 2.4))
            painter.drawLine(QPointF(NODE_W / 2 - 8, NODE_H + 12), QPointF(NODE_W / 2 + 8, NODE_H + 12))
        x = NODE_W - 4
        for badge in self.badges[:4]:
            x -= 17
            painter.drawPixmap(int(x), int(NODE_H - 19), 16, 16, badge)


def _wrap(text: str, metrics: QFontMetrics, width: float, max_lines: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if metrics.horizontalAdvance(candidate) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
        if len(lines) == max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        lines[-1] = metrics.elidedText(lines[-1] + " ...", Qt.TextElideMode.ElideRight, int(width))
    return [metrics.elidedText(line, Qt.TextElideMode.ElideRight, int(width)) for line in lines]


class QuestDiagram(QGraphicsView):
    """One container level of a quest: pans with the mouse, zooms with the wheel."""

    nodeClicked = Signal(object)  # component guid, or a negative id for a decision option
    nodeActivated = Signal(object)  # double-click: open a quest line / jump to an outside component
    resetRequested = Signal()  # right click: back to the whole tree

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(theme.BG_DEEP))
        self.items_by_guid: dict[int, NodeItem] = {}
        self._keep: list[QGraphicsItem] = []  # the lines and labels (see show_level)
        self._edge_items: list[tuple[Q.Edge, list[QGraphicsItem]]] = []  # each edge with its line, head and label
        self.top_guid: int | None = None
        self.setMinimumHeight(220)

    def wheelEvent(self, event: Any) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)

    def fit(self) -> None:
        """Whole level if it fits at a readable size, else readable from the top (around the container)."""
        rect = self.scene().itemsBoundingRect().adjusted(-30, -30, 30, 30)
        viewport = self.viewport().rect()
        if rect.isEmpty() or viewport.isEmpty():
            return
        scale = min(viewport.width() / rect.width(), viewport.height() / rect.height(), 1.0)
        scale = max(scale, 0.8)
        self.resetTransform()
        self.scale(scale, scale)
        top = self.items_by_guid.get(self.top_guid) if self.top_guid is not None else None
        x = rect.center().x() if rect.width() * scale <= viewport.width() or top is None else top.sceneBoundingRect().center().x()
        self.centerOn(x, rect.top() + viewport.height() / (2 * scale))

    def _item_at(self, event: Any) -> NodeItem | None:
        item = self.itemAt(event.position().toPoint())
        while item is not None and not isinstance(item, NodeItem):
            item = item.parentItem()
        return item

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.resetRequested.emit()
            return
        item = self._item_at(event)
        if item is not None and event.button() == Qt.MouseButton.LeftButton:
            self.nodeClicked.emit(item.guid)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:
        item = self._item_at(event)
        if item is not None:
            self.nodeActivated.emit(item.guid)
            return
        super().mouseDoubleClickEvent(event)

    def select(self, guid: int | None, center: bool = True) -> None:
        for item_guid, item in self.items_by_guid.items():
            selected = item_guid == guid
            if item.selected != selected:
                item.selected = selected
                item.update()
        self._highlight_path(guid if guid in self.items_by_guid else None)
        if guid in self.items_by_guid and center:
            self.ensureVisible(self.items_by_guid[guid], 80, 60)

    def _highlight_path(self, guid: int | None) -> None:
        """The ways from the start to ``guid``: every step and connection on them stays bright, the rest fades."""
        if guid is None:
            for item in self.items_by_guid.values():
                item.setOpacity(1.0)
            for _, parts in self._edge_items:
                for part in parts:
                    part.setOpacity(1.0)
            return
        before: dict[int, list[int]] = {}
        for edge, _ in self._edge_items:
            if not edge.dashed and edge.kind != "loop":
                before.setdefault(edge.target, []).append(edge.source)
        on_path = {guid}
        queue = [guid]
        while queue:
            for source in before.get(queue.pop(), []):
                if source not in on_path:
                    on_path.add(source)
                    queue.append(source)
        for item_guid, item in self.items_by_guid.items():
            item.setOpacity(1.0 if item_guid in on_path else 0.3)
        for edge, parts in self._edge_items:
            bright = not edge.dashed and edge.kind != "loop" and edge.source in on_path and edge.target in on_path
            for part in parts:
                part.setOpacity(1.0 if bright else 0.15)

    def image(self) -> QImage:
        """The whole diagram as an image (twice the size, at most 16000 pixels high or wide)."""
        rect = self.scene().itemsBoundingRect().adjusted(-24, -24, 24, 24)
        scale = min(2.0, 16000 / max(rect.width(), rect.height(), 1))
        image = QImage(int(rect.width() * scale), int(rect.height() * scale), QImage.Format.Format_ARGB32)
        image.fill(QColor(theme.BG_DEEP))
        painter = QPainter(image)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.scene().render(painter, QRectF(0, 0, image.width(), image.height()), rect)
        painter.end()
        return image

    def show_level(
        self, items: list[NodeItem], placed: dict[int, Q.Placed], edges: list[tuple[Q.Edge, str]], top: int | None = None
    ) -> None:
        # a fresh scene each time: QGraphicsScene.clear() with many items is slow and can crash PySide
        old = self.scene()
        scene = QGraphicsScene(self)
        # without index: the BSP index lost long edges and labels when panning (they vanished)
        scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.setScene(scene)
        old.deleteLater()
        self.items_by_guid = {}
        self._keep = []
        self._edge_items = []
        self.top_guid = top
        # parallel edges (failure and time out to the same step): one line with both labels
        merged: dict[tuple[int, int, bool], tuple[Q.Edge, list[str]]] = {}
        for edge, text in edges:
            key = (edge.source, edge.target, edge.dashed)
            if key in merged:
                if text and text not in merged[key][1]:
                    merged[key][1].append(text)
            else:
                merged[key] = (edge, [text] if text else [])
        edges = [(edge, " / ".join(texts)) for edge, texts in merged.values()]
        # labels sit near the target, unless several labelled edges end there: then near their sources
        labelled_in: dict[int, int] = {}
        for edge, text in edges:
            if text:
                labelled_in[edge.target] = labelled_in.get(edge.target, 0) + 1
        # long edges into a 'finished' node (an exit near the top) run down beside the diagram and come in from
        # the side, instead of crossing everything below them
        # exits (and other long edges) into a 'finished' node run down beside the diagram, on the side nearer to
        # their start, and come in from that side, instead of crossing everything below them
        finish = {item.guid for item in items if item.css_class == "finish"}
        left = min((p.x for p in placed.values()), default=0.0) - 36
        right = max((p.x for p in placed.values()), default=0.0) + NODE_W + 36
        centre = (left + right) / 2
        lanes = {-1: 0, 1: 0}
        # boxes per row, for edges that skip rows: they pass the rows in between through a free gap
        rows: dict[int, list[float]] = {}
        for position in placed.values():
            rows.setdefault(position.layer, []).append(position.x)

        def free_x(first: int, last: int, want: float, other: float) -> float:
            """An x between the boxes of the rows first..last, near ``want`` / ``other``."""
            blocked = [(x - 6, x + NODE_W + 6) for layer in range(first, last + 1) for x in rows.get(layer, [])]
            candidates = {want, other}
            for low, high in blocked:
                candidates.update((low - 11, high + 11))
            for x in sorted(candidates, key=lambda c: (abs(c - want) + abs(c - other), c)):
                if not any(low < x < high for low, high in blocked):
                    return x
            return want

        label_font = QFont(self.font())
        label_font.setPointSizeF(max(6.5, label_font.pointSizeF() * 0.8))
        metrics = QFontMetrics(label_font)
        for edge, text in edges:
            if edge.source not in placed or edge.target not in placed:
                continue
            first = len(self._keep)
            a, b = placed[edge.source], placed[edge.target]
            color = QColor(_edge_color(edge))
            dotted = edge.kind in ("done", "join")
            style = Qt.PenStyle.DashLine if edge.dashed else Qt.PenStyle.DotLine if dotted else Qt.PenStyle.SolidLine
            pen = QPen(color, 1.6, style)
            path = QPainterPath()
            if edge.target in finish and (b.layer - a.layer >= 3 or (edge.kind == "exit" and b.layer - a.layer >= 2)):
                side = -1 if a.x + NODE_W / 2 < centre else 1
                lane = (left if side < 0 else right) + side * 10 * lanes[side]
                lanes[side] += 1
                # out of the bottom, through the gap below the row (no boxes there) to the lane, down, in from the side
                start = QPointF(a.x + NODE_W / 2, a.y + NODE_H)
                gap = start.y() + 18 + 3 * (lanes[side] % 4)
                end = QPointF(b.x if side < 0 else b.x + NODE_W, b.y + NODE_H / 2)
                path.moveTo(start)
                path.lineTo(QPointF(start.x(), gap - 8))
                path.quadTo(QPointF(start.x(), gap), QPointF(start.x() + side * 8, gap))
                path.lineTo(QPointF(lane - side * 8, gap))
                path.quadTo(QPointF(lane, gap), QPointF(lane, gap + 8))
                path.lineTo(QPointF(lane, end.y() - 8))
                path.quadTo(QPointF(lane, end.y()), QPointF(lane - side * 8, end.y()))
                path.lineTo(end)
            elif b.layer > a.layer + 1:  # skips rows: down a free gap between their boxes
                start = QPointF(a.x + NODE_W / 2, a.y + NODE_H)
                end = QPointF(b.x + NODE_W / 2, b.y)
                x = free_x(a.layer + 1, b.layer - 1, start.x(), end.x())
                below, above = start.y() + 28, end.y() - 28  # the middle of the gaps below the source / above the target
                path.moveTo(start)
                path.cubicTo(QPointF(start.x(), below), QPointF(x, below), QPointF(x, below + 14))
                path.lineTo(QPointF(x, above - 14))
                path.cubicTo(QPointF(x, above), QPointF(end.x(), above), end)
            elif b.layer > a.layer:
                start = QPointF(a.x + NODE_W / 2, a.y + NODE_H)
                end = QPointF(b.x + NODE_W / 2, b.y)
                middle = (start.y() + end.y()) / 2
                path.moveTo(start)
                path.cubicTo(QPointF(start.x(), middle), QPointF(end.x(), middle), end)
            elif a.layer > b.layer:  # back up to an earlier step (loops): along the nearer side, in from the top
                side = -1 if a.x + NODE_W / 2 < centre else 1
                lane = (left if side < 0 else right) + side * 10 * lanes[side]
                lanes[side] += 1
                start = QPointF(a.x + NODE_W / 2, a.y + NODE_H)
                below = start.y() + 18 + 3 * (lanes[side] % 4)
                end = QPointF(b.x + NODE_W / 2, b.y)
                above = end.y() - 18 - 3 * (lanes[side] % 4)
                path.moveTo(start)
                path.lineTo(QPointF(start.x(), below - 8))
                path.quadTo(QPointF(start.x(), below), QPointF(start.x() + side * 8, below))
                path.lineTo(QPointF(lane - side * 8, below))
                path.quadTo(QPointF(lane, below), QPointF(lane, below - 8))
                path.lineTo(QPointF(lane, above + 8))
                path.quadTo(QPointF(lane, above), QPointF(lane - side * 8, above))
                path.lineTo(QPointF(end.x() + side * 8, above))
                path.quadTo(QPointF(end.x(), above), QPointF(end.x(), above + 8))
                path.lineTo(end)
            else:  # to a step in the same row: an arc through the gap below the row, into the bottom of the step
                toward = 1 if b.x > a.x else -1
                start = QPointF(a.x + NODE_W / 2 + toward * NODE_W / 4, a.y + NODE_H)
                end = QPointF(b.x + NODE_W / 2 - toward * NODE_W / 4, b.y + NODE_H)
                dip = start.y() + 30
                path.moveTo(start)
                path.cubicTo(QPointF(start.x(), dip), QPointF(end.x(), dip), end)
            # lines and labels: owned by the scene (addItem) and referenced here; without the reference PySide
            # deleted them after a click had looked them up (itemAt), so they vanished while clicking around
            line = QGraphicsPathItem(path)
            line.setPen(pen)
            line.setZValue(0)
            scene.addItem(line)
            self._keep.append(line)
            # arrow head
            tip = path.pointAtPercent(1.0)
            before = path.pointAtPercent(0.96)
            direction = QPointF(tip.x() - before.x(), tip.y() - before.y())
            length = max(1e-6, (direction.x() ** 2 + direction.y() ** 2) ** 0.5)
            ux, uy = direction.x() / length, direction.y() / length
            head = QPainterPath()
            head.moveTo(tip)
            head.lineTo(QPointF(tip.x() - 9 * ux + 4.5 * uy, tip.y() - 9 * uy - 4.5 * ux))
            head.lineTo(QPointF(tip.x() - 9 * ux - 4.5 * uy, tip.y() - 9 * uy + 4.5 * ux))
            head.closeSubpath()
            arrow = QGraphicsPathItem(head)
            arrow.setPen(QPen(color, 1))
            arrow.setBrush(QBrush(color))
            arrow.setZValue(0)
            scene.addItem(arrow)
            self._keep.append(arrow)
            if text:
                shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, 150)
                share = 0.5 if b.layer <= a.layer else 0.3 if labelled_in.get(edge.target, 0) > 1 else 0.78
                point = path.pointAtPercent(share)
                width = metrics.horizontalAdvance(shown) + 8
                box = QRectF(point.x() - width / 2, point.y() - 9, width, 17)
                background = QGraphicsRectItem(box)
                background.setPen(QPen(color, 0.8))
                background.setBrush(QBrush(QColor(theme.BG_MAIN)))
                background.setZValue(2)
                background.setToolTip(text)
                scene.addItem(background)
                self._keep.append(background)
                caption = QGraphicsSimpleTextItem(shown)
                caption.setFont(label_font)
                caption.setBrush(QBrush(color))
                caption.setPos(box.left() + 4, box.top() + (17 - metrics.height()) / 2)
                caption.setZValue(3)
                scene.addItem(caption)
                self._keep.append(caption)
            self._edge_items.append((edge, self._keep[first:]))
        for item in items:
            position = placed.get(item.guid)
            if position is None:
                continue
            item.setPos(position.x, position.y)
            item.setZValue(5)
            scene.addItem(item)
            self.items_by_guid[item.guid] = item
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-60, -40, 120, 60))


# ---------------------------------------------------------------------- explorer


class _QuestListDelegate(QStyledItemDelegate):
    """Quest titles a little lower than the row centre: next to the bottom-heavy portraits they look centred."""

    OFFSET = 3

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Any) -> None:
        if index.data(Qt.ItemDataRole.UserRole) is None:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text  # pyright: ignore[reportAttributeAccessIssue]
        opt.text = ""  # pyright: ignore[reportAttributeAccessIssue]
        widget = opt.widget  # pyright: ignore[reportAttributeAccessIssue]
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, widget).translated(3, self.OFFSET)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)  # pyright: ignore[reportAttributeAccessIssue]
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        if selected:
            color = opt.palette.color(QPalette.ColorRole.HighlightedText)  # pyright: ignore[reportAttributeAccessIssue]
        elif foreground is not None:
            color = QBrush(foreground).color()
        else:
            color = opt.palette.color(QPalette.ColorRole.Text)  # pyright: ignore[reportAttributeAccessIssue]
        painter.save()
        painter.setFont(opt.font)  # pyright: ignore[reportAttributeAccessIssue]
        painter.setPen(color)
        shown = QFontMetrics(opt.font).elidedText(text, Qt.TextElideMode.ElideRight, rect.width())  # pyright: ignore[reportAttributeAccessIssue]
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)
        painter.restore()


class QuestExplorer(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data: Q.QuestData | None = None
        self.quest: Json | None = None
        self.nodes: dict[int, Json] = {}
        self.container: int | None = None
        self.selected: int | None = None
        self._syncing = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 0)
        outer = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(outer)

        # quest list
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_list)
        ll.addWidget(self.search)
        self.show_unused = QCheckBox()
        self.show_unused.toggled.connect(self._fill_list)
        ll.addWidget(self.show_unused)
        self.list = QTreeWidget()
        self.list.setHeaderHidden(True)
        self.list.setIconSize(QSize(28, 28))
        self.list.setItemDelegate(_QuestListDelegate(self.list))
        self.list.currentItemChanged.connect(self._quest_selected)
        ll.addWidget(self.list, 1)
        self.count = label("", "dim")
        ll.addWidget(self.count)
        outer.addWidget(left)

        # quest: header, components, diagram
        middle = QWidget()
        ml = QVBoxLayout(middle)
        ml.setContentsMargins(6, 0, 6, 0)
        header = QHBoxLayout()
        self.portrait = QLabel()
        self.portrait.setFixedSize(64, 64)
        header.addWidget(self.portrait)
        titles = QVBoxLayout()
        self.title = label("", "subtitle", wrap=True)
        self.subtitle = label("", "dim", wrap=True)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle.setTextFormat(Qt.TextFormat.PlainText)
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        header.addLayout(titles, 1)
        self.overview_button = QPushButton()
        self.overview_button.clicked.connect(self._show_overview)
        header.addWidget(self.overview_button, 0, Qt.AlignmentFlag.AlignTop)
        ml.addLayout(header)
        split = QSplitter(Qt.Orientation.Vertical)
        self.table = QTreeWidget()
        self.table.setColumnCount(4)
        self.table.setIconSize(QSize(20, 20))
        self.table.setIndentation(14)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.currentItemChanged.connect(self._row_selected)
        self.table.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        split.addWidget(self.table)
        diagram_box = QWidget()
        dl = QVBoxLayout(diagram_box)
        dl.setContentsMargins(0, 4, 0, 0)
        bar = QHBoxLayout()
        self.up_button = QPushButton()
        self.up_button.clicked.connect(self._level_up)
        bar.addWidget(self.up_button)
        self.up_button.hide()  # one diagram for the whole storyline
        self.path_label = label("", "dim")
        self.path_label.setTextFormat(Qt.TextFormat.RichText)
        self.path_label.linkActivated.connect(lambda link: self._show_level(int(link.split(":")[1])))
        bar.addWidget(self.path_label, 1)
        self.simplify = QCheckBox()
        self.simplify.setChecked(bool(ctx.settings.get("quests_simplify", True)))
        self.simplify.toggled.connect(self._simplify_changed)
        bar.addWidget(self.simplify)
        self.fit_button = QPushButton()
        bar.addWidget(self.fit_button)
        self.png_button = QPushButton()
        self.png_button.clicked.connect(self._save_png)
        bar.addWidget(self.png_button)
        dl.addLayout(bar)
        self.diagram = QuestDiagram()
        self.diagram.nodeClicked.connect(self._diagram_clicked)
        self.diagram.nodeActivated.connect(self._diagram_activated)
        self.diagram.resetRequested.connect(self._show_overview)
        self.fit_button.clicked.connect(self.diagram.fit)
        dl.addWidget(self.diagram, 1)
        split.addWidget(diagram_box)
        remember_splitter(ctx, split, "quests_middle", [260, 520])
        ml.addWidget(split, 1)
        outer.addWidget(middle)

        # details
        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        self.details.anchorClicked.connect(self._link_clicked)
        outer.addWidget(self.details)
        outer.setStretchFactor(1, 1)
        remember_splitter(ctx, outer, "quests", [300, 900, 420])

        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ data

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if self.data is None:
            self._load()

    def _load(self) -> None:
        directory = self.ctx.data.directory
        if not Q.QuestData.available(directory):
            self.details.setHtml(f"<p>{html.escape(self.ctx.t('quests.noData'))}</p>")
            return
        self.data = Q.QuestData(directory, self.ctx.data.disabled_dlcs)
        self._fill_list()

    @property
    def language(self) -> str:
        return self.ctx.language

    def _text(self, text_id: Any) -> str:
        return self.data.text(text_id, self.language) if self.data else ""

    def _name(self, guid: int | None) -> str:
        return self.data.asset_name(guid, self.language) if self.data and guid else ""

    def _pixmap(self, guid: int | None, size: int) -> QPixmap | None:
        if not self.data or not guid:
            return None
        icon = (self.data.assets.get(guid) or {}).get("icon")
        if not icon or not self.ctx.data.icon_path(icon):
            return None
        return self.icons.pixmap(icon, size)

    def _icon_html(self, guid: int | None, size: int = 20) -> str:
        if not self.data or not guid:
            return ""
        path = self.ctx.data.icon_path((self.data.assets.get(guid) or {}).get("icon"))
        if not path:
            return ""
        return f'<img src="{QUrl.fromLocalFile(str(path)).toString()}" width="{size}" height="{size}" style="vertical-align: middle"> '

    # ------------------------------------------------------------------ texts

    def retranslate(self) -> None:
        t = self.ctx.t
        self.search.setPlaceholderText(t("quests.search"))
        self.show_unused.setText(t("quests.showUnused"))
        self.show_unused.setToolTip(t("quests.showUnusedTip"))
        self.simplify.setText(t("quests.simplify"))
        self.simplify.setToolTip(t("quests.simplifyTip"))
        self.fit_button.setText(t("quests.fit"))
        self.png_button.setText(t("quests.exportPng"))
        self.png_button.setToolTip(t("quests.exportPngTip"))
        self.up_button.setText(t("quests.up"))
        self.overview_button.setText(t("quests.overview"))
        self.table.setHeaderLabels([t("quests.colComponent"), t("quests.colType"), t("quests.colText"), t("quests.colRewards")])
        if self.data is not None:
            selected = self.quest["guid"] if self.quest else None
            self._fill_list()
            if selected:
                self._open_quest(selected)

    # ------------------------------------------------------------------ quest list

    def _group_label(self, group: str) -> str:
        return self.ctx.t(f"quests.group.{group}")

    def _region_label(self, region: str | None) -> str:
        entry = self.ctx.data.region_by_id.get(region or "")
        return self.ctx.i18n.loca(entry) if entry else self.ctx.t("quests.noRegion")

    def _fill_list(self, *_: Any) -> None:
        if self.data is None:
            return
        current = self.quest["guid"] if self.quest else None
        self.list.blockSignals(True)
        self.list.clear()
        needle = self.search.text().strip().lower()
        show_unused = self.show_unused.isChecked()
        shown = 0
        by_group: dict[str, list[Json]] = {}
        for quest in self.data.quests:
            if quest.get("unused") and not show_unused:
                continue
            if needle:
                haystack = " ".join(
                    [self.data.title(quest, self.language), quest["name"], self._name(quest.get("giver")), str(quest["guid"])]
                ).lower()
                if needle not in haystack:
                    continue
            by_group.setdefault(quest.get("group") or "other", []).append(quest)
        select_item: QTreeWidgetItem | None = None
        bold = QFont(self.list.font())
        bold.setBold(True)
        for group in Q.GROUPS:
            quests = by_group.get(group)
            if not quests:
                continue
            quests.sort(key=lambda q: self.data.title(q, self.language).lower() if self.data else "")
            top = QTreeWidgetItem([f"{self._group_label(group)} ({len(quests)})"])
            top.setFont(0, bold)
            first_giver = next((q.get("giver") for q in quests if q.get("giver")), None)
            pixmap = self._pixmap(first_giver, 28)
            if pixmap is not None:
                top.setIcon(0, pixmap)
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.list.addTopLevelItem(top)
            sections: list[tuple[str, Any, list[Json]]] = []
            if group in Q.REGIONAL_GROUPS:
                for region in (*Q.REGIONS, None):
                    members = [q for q in quests if q.get("region") == region]
                    if members:
                        entry = self.ctx.data.region_by_id.get(region or "")
                        sections.append((self._region_label(region), (entry or {}).get("icon"), members))
            elif group == "decisions":
                for family in Q.FAMILIES:
                    members = [q for q in quests if (q.get("family") or "other") == family]
                    if members:
                        giver = next((q.get("giver") for q in members if q.get("giver")), None)
                        sections.append((self.ctx.t(f"quests.family.{family}"), giver, members))
            else:
                sections.append(("", None, quests))
            for title, icon, members in sections:
                parent = top
                if title:
                    parent = QTreeWidgetItem([f"{title} ({len(members)})"])
                    parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    if isinstance(icon, str) and self.ctx.data.icon_path(icon):
                        parent.setIcon(0, self.icons.icon(icon, 28))
                    elif isinstance(icon, int) and (pix := self._pixmap(icon, 28)) is not None:
                        parent.setIcon(0, pix)
                    top.addChild(parent)
                for quest in members:
                    item = QTreeWidgetItem([self.data.title(quest, self.language)])
                    item.setData(0, Qt.ItemDataRole.UserRole, quest["guid"])
                    pix = self._pixmap(quest.get("giver"), 28)
                    if pix is not None:
                        item.setIcon(0, pix)
                    tip = [quest["name"], f"GUID {quest['guid']}"]
                    if quest.get("repeatable"):
                        tip.append(self.ctx.t("quests.repeatable"))
                    if quest.get("unused"):
                        tip.append(self.ctx.t("quests.unused"))
                        font = QFont(item.font(0))
                        font.setItalic(True)
                        item.setFont(0, font)
                        item.setForeground(0, QColor(theme.FG_DIM))
                    item.setToolTip(0, "\n".join(tip))
                    parent.addChild(item)
                    shown += 1
                    if quest["guid"] == current:
                        select_item = item
            top.setExpanded(bool(needle) or group in ("residents",))
            for index in range(top.childCount()):
                child = top.child(index)
                if child is not None:
                    child.setExpanded(bool(needle))
        self.list.blockSignals(False)
        self.count.setText(self.ctx.t("quests.count", n=shown))
        if select_item is not None:
            parent_item = select_item.parent()
            while parent_item is not None:
                parent_item.setExpanded(True)
                parent_item = parent_item.parent()
            self.list.setCurrentItem(select_item)

    def _quest_selected(self, item: QTreeWidgetItem | None, _previous: Any = None) -> None:
        guid = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if guid:
            self._open_quest(int(guid))

    # ------------------------------------------------------------------ quest

    def _open_quest(self, guid: int, node: int | None = None) -> None:
        if self.data is None or guid not in self.data.by_guid:
            return
        self.quest = self.data.by_guid[guid]
        self.nodes = self.data.nodes(self.quest)
        quest = self.quest
        self.title.setText(self.data.title(quest, self.language))  # plain text: '&' and quotes as they are
        parts = [self._group_label(quest.get("group") or "other")]
        if quest.get("region"):
            parts.append(self._region_label(quest["region"]))
        if quest.get("giver"):
            parts.append(self._name(quest["giver"]))
        if quest.get("repeatable"):
            parts.append(self.ctx.t("quests.repeatable"))
        parts.append(quest["name"])
        self.subtitle.setText(" · ".join(parts))
        pixmap = self._pixmap(quest.get("giver"), 64)
        self.portrait.setPixmap(pixmap if pixmap is not None else QPixmap())
        self._fill_table()
        self.selected = None
        self._show_level(quest["guid"])
        if node is not None and node in self.nodes:
            self._select_node(node)
        else:
            self._show_overview()

    def _fill_table(self) -> None:
        """The components as an outline of the flow (the same graph as the diagram, without hiding steps): chains
        on one level, branches (options, accept / decline, success / failure) nested under the step they leave
        from, quest lines with their inside, 'finished' rows where the flow goes on after a quest line or state."""
        quest = self.quest
        assert quest is not None and self.data is not None
        self._syncing = True
        self.table.clear()
        self.rows: dict[int, QTreeWidgetItem] = {}
        level = Q.build_tree(quest, self.nodes)
        lines = {g for g, n in self.nodes.items() if n["kind"] == "QuestLine"}
        rows = Q.outline(level, Q.layout(level), lines)
        branches: dict[int, int] = {}
        for _, _, edge in rows:
            if edge is not None:
                branches[edge.source] = branches.get(edge.source, 0) + 1
        root = self._row(self.nodes[quest["guid"]])
        self.table.addTopLevelItem(root)
        self.rows[quest["guid"]] = root
        for guid, under, edge in rows:
            if guid in level.options:
                item = self._option_row(*level.options[guid], guid)
            elif guid in level.results:
                _, yes = level.results[guid]
                answer = self.ctx.t("quests.edge.true" if yes else "quests.edge.false")
                item = QTreeWidgetItem([answer, self.ctx.t("quests.kind.result"), "", ""])
                item.setData(0, Qt.ItemDataRole.UserRole, guid)
                item.setForeground(0, QColor(CLASS_COLORS["yes" if yes else "no"][1]))
                item.setForeground(1, QColor(CLASS_COLORS["yes" if yes else "no"][1]))
            elif guid in level.ends:
                item = self._end_row(guid, *level.ends[guid])
            else:
                item = self._row(self.nodes[guid])
                via = self._edge_text(edge) if edge is not None and branches.get(edge.source, 0) > 1 else ""
                if via:
                    item.setText(0, f"[{via}] {item.text(0)}")
            (self.rows[under] if under is not None else root).addChild(item)
            self.rows[guid] = item
        self.table.expandAll()
        self.table.scrollToTop()
        for column, width in enumerate((360, 130, 400)):
            self.table.setColumnWidth(column, width)
        self._syncing = False

    def _end_texts(self, owner: int, state: int | None) -> tuple[str, str, str]:
        """Kind, name and tooltip of a 'finished' node: of the quest, of a quest line or of a state."""
        assert self.data is not None and self.quest is not None
        t = self.ctx.t
        if owner == self.quest["guid"]:
            return t("quests.kind.questEnd"), self.data.title(self.quest, self.language), t("quests.questEndTip")
        name = self.data.node_title(self.nodes[owner], self.language, self.quest)
        if state is None:
            return t("quests.kind.lineEnd"), name, t("quests.lineEndTip")
        return t("quests.kind.stateEnd"), f"{name} - {t('quests.state')} {state + 1}", t("quests.stateEndTip")

    def _end_row(self, guid: int, owner: int, state: int | None) -> QTreeWidgetItem:
        kind, name, tip = self._end_texts(owner, state)
        item = QTreeWidgetItem([name, kind, "", ""])
        item.setData(0, Qt.ItemDataRole.UserRole, guid)
        item.setForeground(1, QColor(CLASS_COLORS["finish"][1]))
        item.setToolTip(1, tip)
        return item

    def _option_text(self, screen: int, index: int) -> str:
        options = Q.decision_options(self.nodes.get(screen))
        text = Q.plain(self._text(options[index].get("text"))) if index < len(options) else ""
        return text or f"#{index + 1}"

    def _option_row(self, screen: int, index: int, node_id: int) -> QTreeWidgetItem:
        options = Q.decision_options(self.nodes.get(screen))
        option = options[index] if index < len(options) else {}
        outcome = Q.plain(self._text(option.get("outcome"))) if option.get("outcome") else ""
        costs = "; ".join(f"-{self._name(c.get('asset'))} x{self._cost_text(option, c)}" for c in option.get("costs", []))
        item = QTreeWidgetItem([self._option_text(screen, index), self.ctx.t("quests.kind.option"), outcome, costs])
        item.setData(0, Qt.ItemDataRole.UserRole, node_id)
        item.setForeground(0, QColor(theme.GOLD_SOFT))
        item.setForeground(1, QColor(CLASS_COLORS["option"][1]))
        item.setToolTip(2, outcome)
        return item

    def _row(self, node: Json) -> QTreeWidgetItem:
        assert self.data is not None
        title = self.data.node_title(node, self.language, self.quest)
        kind = self._kind_text(node)
        rewards = self._rewards_short(node)
        item = QTreeWidgetItem([node["name"], kind, title if title != node["name"] else "", rewards])
        item.setData(0, Qt.ItemDataRole.UserRole, node["id"])
        pixmap = self._pixmap(self._node_character(node), 20)
        if pixmap is not None:
            item.setIcon(0, pixmap)
        color = CLASS_COLORS.get(Q.kind_class(node["kind"]), CLASS_COLORS["sequence"])[1]
        item.setForeground(1, QColor(color))
        item.setToolTip(2, title)
        item.setToolTip(3, rewards)
        return item

    def _kind_text(self, node: Json) -> str:
        if node["kind"] == "StoryLine":
            return self.ctx.t("quests.kind.storyline")
        if any(r.get("kind") == "ownership" for r in node.get("rewards", [])):
            return self.ctx.t("quests.reward.ownership")
        css_class = Q.kind_class(node["kind"])
        text = self.ctx.t(f"quests.kind.{css_class}")
        objective = node.get("objective") or {}
        if objective.get("type"):
            text = f"{text}: {Q.type_label(str(objective['type']).replace('Objective', ''))}"
        return text

    def _node_character(self, node: Json) -> int | None:
        for key in ("starter", "decision", "request"):
            character = (node.get(key) or {}).get("character")
            if character:
                return int(character)
        for notification in node.get("notifications", []):
            if notification.get("character"):
                return int(notification["character"])
        for line in node.get("dialogue", []):
            if line.get("speaker"):
                return int(line["speaker"])
        if node["kind"] == "StoryLine" and self.quest:
            return self.quest.get("giver")
        return None

    def _node_icon(self, node: Json) -> int | None:
        character = self._node_character(node)
        if character:
            return character
        objective = node.get("objective") or {}
        context = (objective.get("vars") or {}).get("AssetData(Conditions:QuestCondition.Context).Text")
        if isinstance(context, dict) and context.get("$ref"):
            return int(context["$ref"])
        delivery = (objective.get("vars") or {}).get("AssetData(Conditions:QuestCondition:GetDeliveryObject(ObjectiveIndex)).Text")
        if isinstance(delivery, dict) and delivery.get("$ref"):
            return int(delivery["$ref"])
        return None

    # ------------------------------------------------------------------ levels

    def _show_level(self, container: int | None = None, center: int | None = None) -> None:
        """The whole storyline as one diagram (quest lines opened in place)."""
        quest = self.quest
        if quest is None or self.data is None:
            return
        t = self.ctx.t
        self.container = quest["guid"]
        level = Q.build_tree(quest, self.nodes, self.simplify.isChecked())
        placed = Q.layout(level, NODE_W, NODE_H)
        items: list[NodeItem] = []
        with_options = {screen for screen, _ in level.options.values()}
        for guid in [quest["guid"], *level.nodes]:
            if guid in level.options:
                screen, index = level.options[guid]
                option = Q.decision_options(self.nodes.get(screen))
                costs = (option[index] if index < len(option) else {}).get("costs", [])
                badges = [p for c in costs if (p := self._pixmap(c.get("asset"), 16)) is not None]
                items.append(NodeItem(guid, "option", t("quests.kind.option"), self._option_text(screen, index), None, badges))
                continue
            if guid in level.results:
                check, yes = level.results[guid]
                answer = t("quests.edge.true" if yes else "quests.edge.false")
                item = NodeItem(guid, "yes" if yes else "no", t("quests.kind.result"), answer, None, [])
                item.setToolTip(f"{self.data.node_title(self.nodes[check], self.language, quest)}: {answer}")
                items.append(item)
                continue
            if guid in level.ends:
                kind_text, name, tip = self._end_texts(*level.ends[guid])
                item = NodeItem(guid, "finish", kind_text, name, None, [])
                item.setToolTip(f"{name}\n{tip}")
                items.append(item)
                continue
            node = self.nodes[guid]
            title = (
                self.data.title(quest, self.language) if node["kind"] == "StoryLine" else self.data.node_title(node, self.language, quest)
            )
            # an unlock of trade goods shows the goods (the unlock itself has no icon)
            shown = [
                g
                for r in Q.rewards_of(node)
                for g in ([g for o in self._opens(r) for g in [*o.get("offered", []), *o.get("preferred", [])]] or [r.asset])
            ]
            badges = [p for g in dict.fromkeys(shown) if g and (p := self._pixmap(g, 16)) is not None]
            for _, cost in Q.costs_of(node) if guid not in with_options else []:
                pix = self._pixmap(cost.get("asset"), 16)
                if pix is not None:
                    badges.append(pix)
            item = NodeItem(
                guid,
                "gain" if any(r.get("kind") == "ownership" for r in node.get("rewards", [])) else Q.kind_class(node["kind"]),
                self._kind_text(node),
                title,
                self._pixmap(self._node_icon(node), ICON),
                badges,
                container=node["kind"] in ("StoryLine", "QuestLine"),
            )
            if guid in level.dead_ends:
                item.dead_end = True
                item.setToolTip(title + "\n" + t("quests.deadEndTip"))
            items.append(item)
        # 'success' / 'true' / 'accept' only where the step has other outputs as well
        kinds: dict[int, set[str]] = {}
        for edge in level.edges:
            if not edge.dashed and edge.kind not in ("done", "join"):
                kinds.setdefault(edge.source, set()).add(edge.kind)
        edges = [
            (edge, "" if edge.kind in Q.GOOD_EDGES and kinds.get(edge.source) == {edge.kind} else self._edge_text(edge))
            for edge in level.edges
        ]
        self.diagram.show_level(items, placed, edges, top=quest["guid"])
        self.diagram.fit()
        info = f"<b>{html.escape(self.data.title(quest, self.language))}</b>"
        if level.hidden:
            info += f" &nbsp; <i>({html.escape(t('quests.hidden', n=level.hidden))})</i>"
        self.path_label.setText(info)
        if center is not None:
            self.diagram.select(center)
        elif self.selected is not None:
            self.diagram.select(self.selected, center=False)

    def _save_png(self) -> None:
        """The diagram of the quest as a PNG file (as shown: with or without the action steps)."""
        if self.quest is None or self.data is None:
            return
        name = re.sub(r'[\\/:*?"<>|]+', "", self.data.title(self.quest, self.language)).strip() or str(self.quest["guid"])
        start = str(Path(self.ctx.settings.get("quests_png_dir") or Path.home()) / f"{name}.png")
        path, _ = QFileDialog.getSaveFileName(self, self.ctx.t("quests.exportPng"), start, "PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        self.ctx.settings["quests_png_dir"] = str(Path(path).parent)
        self.ctx.save_settings()
        selected = self.selected
        self.diagram.select(None, center=False)  # the whole diagram bright
        self.diagram.image().save(path)  # the format from the file name
        if selected is not None:
            self.diagram.select(selected, center=False)

    def _container_name(self, guid: int) -> str:
        if self.quest is None or self.data is None:
            return ""
        if guid == self.quest["guid"]:
            return self.data.title(self.quest, self.language)
        node = self.nodes.get(guid)
        return node["name"] if node else str(guid)

    def _edge_text(self, edge: Q.Edge) -> str:
        if edge.dashed:
            return self.ctx.t("quests.edge.ends") if edge.kind == "ends" else ""
        if edge.kind in ("next", "start", "choice", "outcome", "exit", "done", "join", "resultYes", "resultNo"):
            return ""
        if Q.option_of(edge.source) is not None:  # from an option node: the option is the node
            return self.ctx.t("quests.edge.optionFailed") if edge.kind == "optionFailed" else ""
        if edge.kind in ("option", "optionFailed"):
            text = Q.edge_label(edge, self.nodes, self._text)
            if edge.kind == "optionFailed":
                text = f"{text} ({self.ctx.t('quests.edge.optionFailed')})"
            return text
        suffix = f" {edge.index + 1}" if edge.index is not None and edge.kind.startswith(("state", "endState")) else ""
        return self.ctx.t(f"quests.edge.{edge.kind}") + suffix

    def _simplify_changed(self, checked: bool) -> None:
        self.ctx.settings["quests_simplify"] = checked
        self.ctx.save_settings()
        if self.container is not None:
            self._show_level(self.container)

    def _level_up(self) -> None:
        if self.quest is None or self.container is None:
            return
        parent = (self.nodes.get(self.container) or {}).get("parent")
        self._show_level(int(parent) if parent else self.quest["guid"], center=self.container)

    # ------------------------------------------------------------------ selection

    def _select_node(self, guid: int, from_table: bool = False) -> None:
        """Select a component (or a decision option: its screen with the option marked)."""
        option = Q.option_of(guid)
        component = option[0] if option else guid
        if self.quest is None or component not in self.nodes:
            return
        self.selected = guid
        node = self.nodes[component]
        if self.container != self.quest["guid"]:
            self._show_level(center=guid)
        else:
            self.diagram.select(guid)
        if not from_table and guid in getattr(self, "rows", {}):
            self._syncing = True
            self.table.setCurrentItem(self.rows[guid])
            self.table.scrollToItem(self.rows[guid])
            self._syncing = False
        self.details.setHtml(self._node_html(node, option[1] if option else None))

    def _row_selected(self, item: QTreeWidgetItem | None, _previous: Any = None) -> None:
        if self._syncing or item is None:
            return
        guid = item.data(0, Qt.ItemDataRole.UserRole)
        if guid:
            self._select_node(int(guid), from_table=True)

    def _diagram_clicked(self, guid: int) -> None:
        if guid in self.nodes or Q.option_of(guid) is not None:
            self._select_node(guid)

    def _diagram_activated(self, guid: int) -> None:
        node = self.nodes.get(guid)
        if node is None:
            self._diagram_clicked(guid)
            return
        if guid != self.container:
            self._select_node(guid)

    def _link_clicked(self, url: QUrl) -> None:
        text = url.toString()
        kind, _, value = text.partition(":")
        if not value.lstrip("-").isdigit():
            return
        guid = int(value)
        if kind == "node":
            self._select_node(guid)
        elif kind == "quest":
            self._select_quest_in_list(guid)
        elif kind == "level":
            self._show_level(guid)

    def open_quest(self, guid: int) -> None:
        """Select a quest line in the list and show it (from other pages)."""
        if self.data is None:
            self._load()
        self._select_quest_in_list(guid)

    def _select_quest_in_list(self, guid: int) -> None:
        if self.data is None or guid not in self.data.by_guid:
            return
        quest = self.data.by_guid[guid]
        if quest.get("unused") and not self.show_unused.isChecked():
            self.show_unused.setChecked(True)
        self.search.clear()
        iterator = [self.list.topLevelItem(i) for i in range(self.list.topLevelItemCount())]
        while iterator:
            item = iterator.pop()
            if item is None:
                continue
            if item.data(0, Qt.ItemDataRole.UserRole) == guid:
                parent = item.parent()
                while parent is not None:
                    parent.setExpanded(True)
                    parent = parent.parent()
                self.list.setCurrentItem(item)
                return
            iterator.extend(item.child(i) for i in range(item.childCount()))
        self._open_quest(guid)

    # ------------------------------------------------------------------ html

    def _h(self, text: str) -> str:
        return f'<h3 style="color:{theme.GOLD_SOFT}; margin-top:12px; margin-bottom:4px">{html.escape(text)}</h3>'

    def _para(self, text: str, dim: bool = False) -> str:
        escaped = html.escape(text).replace("\n", "<br>")
        color = theme.FG_DIM if dim else theme.FG_MAIN
        return f'<p style="color:{color}; margin:2px 0 6px 0">{escaped}</p>'

    def _game_text(self, text: str) -> str:
        """Game text with its own markup (<b>, <i>, line breaks)."""
        return f'<p style="margin:2px 0 6px 0">{Q.tidy(text).replace(chr(10), "<br>")}</p>'

    def _node_link(self, guid: int) -> str:
        node = self.nodes.get(guid)
        if node is None or self.data is None:
            return str(guid)
        title = self.data.node_title(node, self.language, self.quest)
        if title == node["name"]:
            text = node["name"]
        else:
            text = f"{title} ({node['name']})"
        return f'<a href="node:{guid}" style="color:{theme.GOLD_SOFT}">{html.escape(text)}</a>'

    def _asset_html(self, guid: int | None, amount: Any = None) -> str:
        if not guid:
            return ""
        name = html.escape(self._name(guid))
        shown = ""
        if amount not in (None, "", 1):
            shown = f" x{html.escape(self._amount_text(amount))}"
        members = (self.data.assets.get(guid) or {}).get("members") if self.data else None
        extra = ""
        if members:
            listed = ", ".join(f"{self._icon_html(m, 16)}{html.escape(self._name(m))}" for m in members[:12])
            extra = f" <span style='color:{theme.FG_DIM}'>({html.escape(self.ctx.t('quests.oneOf'))}: {listed}{', ...' if len(members) > 12 else ''})</span>"
        return f"{self._icon_html(guid)}{name}{shown}{extra}"

    def _cost_phases(self, option: Json, cost: Json) -> dict[str, str]:
        """What an option costs per game phase; empty for a fixed amount: an option without scaling, or an amount that
        is a variable of the quest."""
        amount = cost.get("amount")
        scaling = option.get("costScaling")
        if not self.data or not scaling or not isinstance(amount, (int, float)):
            return {}
        guid = cost.get("asset")
        money = guid == MONEY
        price = float(((self.ctx.data.products.get(guid) if guid is not None else None) or {}).get("basePrice") or 0.0)
        result: dict[str, str] = {}
        for phase, factors in self.data.cost_factors.items():
            value = decision_cost(float(amount), float(scaling), float(factors["money" if money else "goods"]))
            if option.get("costPerPrice") and not money and price > 0:
                result[phase] = fmt(goods_amount(value, price), 0)
            else:
                result[phase] = fmt(value, 0)
        return result

    def _cost_text(self, option: Json, cost: Json) -> str:
        """An option's cost: the fixed amount, or from the first to the last game phase."""
        phases = list(self._cost_phases(option, cost).values())
        if not phases:
            return self._amount_text(cost.get("amount"))
        return phases[0] if phases[0] == phases[-1] else f"{phases[0]}–{phases[-1]}"

    def _amount_text(self, amount: Any) -> str:
        if isinstance(amount, str) and amount.startswith("$") and self.quest:
            variable = (self.quest.get("variables") or {}).get(amount[1:])
            if variable is not None and isinstance(variable.get("start"), (int, float)):
                return (
                    f"{amount[1:]} (~{Q.value_text(variable['start'], self.data.namer(self.language, self.quest) if self.data else str)})"
                )
            return amount[1:]
        if isinstance(amount, float) and amount.is_integer():
            return str(int(amount))
        return str(amount)

    def _reward_html(self, reward: Q.Reward) -> str:
        t = self.ctx.t
        if reward.kind == "effect" and self.data is not None:
            effect = self.data.assets.get(reward.asset or 0) or {}
            parts = [self._asset_html(reward.asset)]
            if reward.stop:
                parts.append(f"<i>({html.escape(t('quests.effectStops'))})</i>")
            if effect.get("duration"):
                parts.append(html.escape(t("quests.duration", time=Q.seconds_text(effect["duration"]))))
            lines = []
            for line in effect.get("lines", []):
                text = self.ctx.i18n.loca(line.get("text") or {}, "")
                value = line.get("value")
                target = self.ctx.i18n.loca(line.get("target") or {}, "") if line.get("target") else ""
                lines.append(
                    f"{html.escape(text)} {html.escape(str(value)) if value else ''}"
                    + (f" <span style='color:{theme.FG_DIM}'>({html.escape(target)})</span>" if target else "")
                )
            description = self.ctx.i18n.loca(effect.get("description") or {}, "") if effect.get("description") else ""
            body = " ".join(parts)
            if lines:
                body += "<br>&nbsp;&nbsp;" + "<br>&nbsp;&nbsp;".join(lines)
            elif description:
                body += f"<br>&nbsp;&nbsp;<span style='color:{theme.FG_DIM}'>{html.escape(description)}</span>"
            return body
        if reward.kind == "ownership":
            name = self._text(reward.name) if reward.name else ""
            what = self._asset_html(reward.asset) if reward.asset else html.escape(f"[{reward.tag}]")
            shown = f"<b>{html.escape(name)}</b> ({what})" if name else what
            return f"{html.escape(t('quests.reward.ownership'))}: {shown}"
        if reward.kind == "reputation":
            trait = f" ({html.escape(reward.trait)})" if reward.trait else ""
            return f"{html.escape(t('quests.reward.reputation'))} {html.escape(self._amount_text(reward.amount))}{trait}"
        opens = self._opens(reward)
        if opens:
            return "<br>".join(self._opens_html(target, reward.kind == "lock") for target in opens)
        label_text = t(f"quests.reward.{reward.kind}")
        if reward.asset:
            return f"{html.escape(label_text)}: {self._asset_html(reward.asset, reward.amount)}"
        if reward.amount is not None:
            return f"{html.escape(label_text)}: {html.escape(self._amount_text(reward.amount))}"
        return html.escape(label_text)

    def _opens(self, reward: Q.Reward) -> list[Json]:
        """What an unlock reward opens: goods at a trader's harbour, diplomacy reasons (empty: show the asset)."""
        if reward.kind not in ("unlock", "lock") or not self.data or not reward.asset:
            return []
        return list((self.data.assets.get(reward.asset) or {}).get("opens") or [])

    def _opens_html(self, target: Json, lock: bool) -> str:
        t = self.ctx.t
        prefix = f"{html.escape(t('quests.reward.lock'))}: " if lock else ""
        if target.get("kind") == "diplomacy":
            return f"{prefix}{html.escape(t('quests.reward.diplomacyReason'))}: <i>{html.escape(self._text(target.get('headline')))}</i>"
        trader = html.escape(self._name(target.get("trader")))

        def goods(guids: list[int]) -> str:
            return ", ".join(f"{self._icon_html(g, 16)}{html.escape(self._name(g))}" for g in guids)

        lines = []
        if target.get("offered"):
            lines.append(f"{prefix}{html.escape(t('quests.reward.tradeGoods', trader=trader))}: {goods(target['offered'])}")
        if target.get("preferred"):
            lines.append(f"{prefix}{html.escape(t('quests.reward.preferredGoods', trader=trader))}: {goods(target['preferred'])}")
        return "<br>".join(lines)

    def _rewards_short(self, node: Json) -> str:
        parts: list[str] = []
        for reward in Q.rewards_of(node):
            opens = self._opens(reward)
            if opens:
                for target in opens:
                    if target.get("kind") == "diplomacy":
                        parts.append(f"{self.ctx.t('quests.reward.diplomacyReason')}: {self._text(target.get('headline'))}")
                    else:
                        names = ", ".join(self._name(g) for g in [*target.get("offered", []), *target.get("preferred", [])])
                        parts.append(f"{self.ctx.t('quests.reward.tradeGoods', trader=self._name(target.get('trader')))}: {names}")
                continue
            if reward.kind == "ownership":
                name = self._text(reward.name) if reward.name else self._name(reward.asset) or str(reward.tag)
                parts.append(f"{self.ctx.t('quests.reward.ownership')}: {name}")
            elif reward.kind == "reputation":
                parts.append(f"{self.ctx.t('quests.reward.reputation')} {self._amount_text(reward.amount)}")
            elif reward.asset:
                amount = f" x{self._amount_text(reward.amount)}" if reward.amount not in (None, "", 1) else ""
                prefix = "-" if reward.stop or reward.kind in ("lock", "incident") else ""
                parts.append(f"{prefix}{self._name(reward.asset)}{amount}")
        options = Q.decision_options(node)
        for index, cost in Q.costs_of(node):
            parts.append(f"#{index + 1}: -{self._name(cost.get('asset'))} x{self._cost_text(options[index], cost)}")
        return "; ".join(parts)

    def _condition_html(self, condition: Any) -> str:
        if not self.data:
            return ""
        lines = Q.condition_lines(condition, self.data.namer(self.language, self.quest))
        if not lines:
            return ""
        return "".join(f'<div style="margin-left:{12 * depth}px">- {html.escape(text)}</div>' for depth, text in lines)

    def _tree_html(self, value: Any, depth: int = 0) -> str:
        """All values of a component (reduced attribute tree) with names for references and texts."""
        if depth > 12:
            return ""
        if isinstance(value, dict):
            if "$ref" in value:
                return f"{self._icon_html(value['$ref'], 16)}{html.escape(self._name(value['$ref']))} <span style='color:{theme.FG_DIM}'>[{value['$ref']}]</span>"
            if "$text" in value:
                return f"<i>{html.escape(Q.plain(self._text(value['$text'])))}</i>"
            if "$time" in value:
                return html.escape(Q.seconds_text(value["$time"]))
            rows = []
            for key, inner in value.items():
                if key == "$type":
                    continue
                rows.append(f"<li><span style='color:{theme.FG_DIM}'>{html.escape(key)}</span>: {self._tree_html(inner, depth + 1)}</li>")
            kind = f"<b>{html.escape(str(value['$type']))}</b>" if value.get("$type") else ""
            return f"{kind}<ul style='margin:0 0 0 -24px'>{''.join(rows)}</ul>" if rows else kind
        if isinstance(value, list):
            return "".join(f"<div>[{i + 1}] {self._tree_html(v, depth + 1)}</div>" for i, v in enumerate(value))
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return html.escape(str(value))

    def _pool_members(self, value: Any) -> str:
        """The members of the asset pools referenced in ``value`` (the goods a request can ask for)."""
        refs: list[int] = []

        def scan(inner: Any) -> None:
            if isinstance(inner, dict):
                entries: Json = inner  # pyright: ignore[reportUnknownVariableType]
                if "$ref" in entries:
                    refs.append(int(entries["$ref"]))
                for child in entries.values():
                    scan(child)
            elif isinstance(inner, list):
                for child in inner:  # pyright: ignore[reportUnknownVariableType]
                    scan(child)

        scan(value)
        parts = []
        for guid in refs:
            members = (self.data.assets.get(guid) or {}).get("members") if self.data else None
            if members:
                listed = ", ".join(f"{self._icon_html(m, 16)}{html.escape(self._name(m))}" for m in members[:16])
                parts.append(
                    f"<br>&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{theme.FG_DIM}'>{html.escape(self.ctx.t('quests.oneOf'))}:</span> {listed}"
                )
        return "".join(parts)

    def _show_overview(self) -> None:
        if self.quest is None or self.data is None:
            return
        self.selected = None
        self.diagram.select(None, center=False)
        self._syncing = True
        try:
            self.table.clearSelection()
            self.table.setCurrentIndex(QModelIndex())
        finally:
            self._syncing = False
        self.details.setHtml(self._overview_html())

    def _overview_html(self) -> str:
        quest = self.quest
        assert quest is not None and self.data is not None
        t = self.ctx.t
        parts: list[str] = [f"<h2 style='color:{theme.GOLD}'>{html.escape(self.data.title(quest, self.language))}</h2>"]
        summary = self.data.summary(quest, self.language)
        if summary:
            parts.append(self._game_text(summary))
        info = [f"{html.escape(t('quests.internal'))}: {html.escape(quest['name'])} [{quest['guid']}]"]
        if quest.get("giver"):
            info.append(f"{html.escape(t('quests.giver'))}: {self._asset_html(quest['giver'])}")
        if quest.get("dlc"):
            info.append(f"DLC {quest['dlc']}")
        if quest.get("repeatable"):
            info.append(html.escape(t("quests.repeatable")))
        parts.append("<br>".join(info))
        # how it starts
        parts.append(self._h(t("quests.starts")))
        starts: list[str] = []
        for pool in quest.get("pools", []):
            data = self.data.pools.get(pool["guid"]) or {}
            total = sum(m.get("weight", 0) for m in data.get("storylines", [])) or 0
            share = f" ({pool['weight'] / total * 100:.0f} %)" if total and pool.get("weight") else ""
            starters = ", ".join(s["name"] for s in data.get("startedBy", [])[:4])
            line = t("quests.pool", name=pool["name"], weight=Q.value_text(pool.get("weight", 0), str), share=share)
            if data.get("topLevel"):
                line += " - " + t(
                    "quests.poolTop",
                    cooldown=Q.seconds_text(data.get("cooldown")) or "0",
                    limit=Q.value_text(data.get("questLimit") or 1, str),
                )
            if starters:
                line += f" - {t('quests.poolBy', names=starters)}"
            starts.append(html.escape(line))
        for source in quest.get("startedBy", []):
            if source["kind"] == "storyline":
                other = self.data.by_guid.get(source["guid"])
                name = self.data.title(other, self.language) if other else str(source["guid"])
                starts.append(
                    f"{html.escape(t('quests.byStoryline'))}: <a href='quest:{source['guid']}' style='color:{theme.GOLD_SOFT}'>{html.escape(name)}</a>"
                )
            else:
                starts.append(html.escape(f"{source.get('template')}: {source.get('name')} ({source.get('path')})"))
        if not starts:
            starts.append(f"<i>{html.escape(t('quests.noStarter'))}</i>")
        parts.append("<br>".join(starts))
        condition = self._condition_html(quest.get("condition"))
        if condition:
            parts.append(self._h(t("quests.conditions")))
            parts.append(condition)
        # story chains: the quests that have to be finished first / that this quest opens up
        for key, guids in (
            ("quests.requiresQuests", self.data.required_quests(quest)),
            ("quests.unlocksQuests", self.data.unlocked_quests(quest)),
        ):
            if guids:
                parts.append(self._h(t(key)))
                links = [
                    f"<a href='quest:{g}' style='color:{theme.GOLD_SOFT}'>{html.escape(self.data.title(self.data.by_guid[g], self.language))}</a>"
                    for g in guids
                ]
                parts.append("<br>".join(links))
        if quest.get("variables"):
            parts.append(self._h(t("quests.variables")))
            rows = []
            changed = self.data.set_variables(quest)
            namer = self.data.namer(self.language, self.quest)
            for name, variable in quest["variables"].items():
                start = variable.get("start")
                shown = self._tree_html(start) if start is not None else ""
                comment = (
                    f" <span style='color:{theme.FG_DIM}'>({html.escape(str(variable['comment']))})</span>"
                    if variable.get("comment")
                    else ""
                )
                rows.append(f"<b>{html.escape(name)}</b> = {shown}{comment}")
                for action in changed.get(name, []):
                    body: Json = (action.get("props") or {}).get(action["type"]) or {}
                    target = body.get("SetVariableTo")
                    pools = self._pool_members(target)
                    rows.append(f"&nbsp;&nbsp;{html.escape(Q.variable_change_text(action, namer))}{pools}")
            parts.append("<br>".join(rows))
        # all rewards and penalties
        rewarded = [n for n in self.nodes.values() if n.get("rewards")]
        if rewarded:
            parts.append(self._h(t("quests.rewards")))
            for node in rewarded:
                items = "".join(f"<li>{self._reward_html(r)}</li>" for r in Q.rewards_of(node))
                parts.append(f"<div style='margin-top:4px'>{self._node_link(node['id'])}</div><ul style='margin:0 0 0 -20px'>{items}</ul>")
        characters = quest.get("characters") or []
        if characters:
            parts.append(self._h(t("quests.characters")))
            parts.append("<p style='margin:2px 0 6px 0'>" + ", ".join(self._asset_html(c) for c in characters) + "</p>")
        # decisions and their outcomes
        decisions = [n for n in self.nodes.values() if n.get("decision") and len(n["decision"].get("options", [])) > 1]
        if decisions:
            parts.append(self._h(t("quests.decisions")))
            for node in decisions:
                parts.append(f"<p style='margin:6px 0 2px 0'><b>{self._node_link(node['id'])}</b></p>")
                parts.append(self._options_html(node))
        starts_other = sorted({s for n in self.nodes.values() for s in n.get("storylines", [])})
        if starts_other:
            parts.append(self._h(t("quests.startsOther")))
            links = []
            for guid in starts_other:
                other = self.data.by_guid.get(guid)
                name = self.data.title(other, self.language) if other else str(guid)
                links.append(f"<a href='quest:{guid}' style='color:{theme.GOLD_SOFT}'>{html.escape(name)}</a>")
            parts.append("<br>".join(links))
        parts.append(self._para(t("quests.hint"), dim=True))
        return self._page(parts)

    def _page(self, parts: list[str]) -> str:
        return f"<div style='color:{theme.FG_MAIN}'>{''.join(parts)}</div>"

    def _options_html(self, node: Json, marked: int | None = None) -> str:
        """Options of a decision screen with costs, requirements and the components they lead to: the screen's own
        outputs and, for an option that ends the decision, the decision root's output. ``marked``: the selected
        option."""
        t = self.ctx.t
        decision = node.get("decision") or {}
        targets: dict[int, list[Json]] = {}
        for edge in node.get("edges", []):
            if edge["kind"] in ("option", "optionFailed") and edge.get("index") is not None:
                targets.setdefault(int(edge["index"]), []).append(edge)
        for (screen, index), (root, output) in Q.decision_outputs(self.nodes).items():
            if screen == node["id"]:
                for edge in self.nodes[root].get("edges", []):
                    if edge["kind"] in ("option", "optionFailed") and edge.get("index") == output:
                        targets.setdefault(index, []).append(edge)
        rows = []
        for index, option in enumerate(decision.get("options", [])):
            text = Q.plain(self._text(option.get("text"))) or f"#{index + 1}"
            lines = [f"<b>{index + 1}. {html.escape(text)}</b>"]
            if option.get("outcome"):
                lines.append(f"<span style='color:{theme.FG_DIM}'>{html.escape(Q.plain(self._text(option['outcome'])))}</span>")
            for cost in option.get("costs", []):
                phases = self._cost_phases(option, cost)
                shown = None if phases else cost.get("amount")
                lines.append(f"{html.escape(t('quests.cost'))}: {self._asset_html(cost.get('asset'), shown)}")
                if phases:
                    per_phase = " · ".join(f"{html.escape(t(f'trade.governorPhase.{p}'))}: <b>{v}</b>" for p, v in phases.items())
                    lines.append(f"<span style='color:{theme.FG_DIM}'>{html.escape(t('quests.costPhases'))} {per_phase}</span>")
            if option.get("trait"):
                lines.append(f"{html.escape(t('quests.trait'))}: {html.escape(option['trait'])}")
            challenge = option.get("challenge")
            if challenge is not None:
                lines.append(html.escape(self._challenge_text(challenge)))
            if option.get("requires"):
                lines.append(f"{html.escape(t('quests.requires'))}:{self._condition_html(option['requires'])}")
            for edge in targets.get(index, []):
                prefix = f"{t('quests.edge.optionFailed')}: " if edge["kind"] == "optionFailed" else ""
                lines.append(
                    f"&nbsp;&nbsp;{html.escape(prefix)}{html.escape(t('quests.then'))} {self._node_link(edge['to'])}{self._outcome_preview(edge['to'])}"
                )
            style = f"margin:4px 0 6px 0; background:{theme.BG_HOVER}" if index == marked else "margin:4px 0 6px 0"
            rows.append(f"<div style='{style}'>" + "<br>".join(lines) + "</div>")
        return "".join(rows)

    def _challenge_text(self, challenge: Json) -> str:
        """A decision option with a dice roll: its success chance or the value it checks."""
        probability = challenge.get("StaticSuccessProbability")
        if isinstance(probability, (int, float)):
            return self.ctx.t("quests.challengeChance", chance=f"{probability * 100:.0f} %")
        details = Q.value_text(challenge, self.data.namer(self.language, self.quest)) if self.data else ""
        return self.ctx.t("quests.challengeCheck", check=details)

    def _outcome_preview(self, guid: int, depth: int = 0) -> str:
        """Rewards reached right after an option (the outcome screen and its direct successors)."""
        node = self.nodes.get(guid)
        if node is None or depth > 2:
            return ""
        rewards = Q.rewards_of(node)
        text = ""
        if rewards:
            text = (
                f"<br>&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{theme.FG_DIM}'>"
                + "; ".join(self._reward_html(r) for r in rewards)
                + "</span>"
            )
        if node["kind"] in ("Decision", "Sequence", "SequenceCharNotif") and depth < 2:
            for edge in node.get("edges", []):
                if edge["kind"] in ("next", "option") and len(node.get("edges", [])) <= 3:
                    text += self._outcome_preview(edge["to"], depth + 1)
        return text

    def _action_html(self, action: Json, namer: Q.Namer) -> str:
        bubbles = Q.speech_bubbles({"actions": [action]})
        if bubbles:
            text = Q.plain(self._text(bubbles[0]))
            return f"{html.escape(self.ctx.t('quests.speechBubble'))}: <i>&quot;{html.escape(text)}&quot;</i>"
        return html.escape(Q.action_text(action, namer))

    def _node_html(self, node: Json, option: int | None = None) -> str:
        assert self.data is not None and self.quest is not None
        t = self.ctx.t
        quest = self.quest
        title = self.data.title(quest, self.language) if node["kind"] == "StoryLine" else self.data.node_title(node, self.language, quest)
        parts = [
            f"<h2 style='color:{theme.GOLD}'>{html.escape(title)}</h2>",
            self._para(f"{self._kind_text(node)} · {node['kind']} · {node['name']} [{node['id']}]", dim=True),
        ]
        if node.get("input") == "Or":
            parts.append(self._para(t("quests.waitAny"), dim=True))
        starter = node.get("starter") or {}
        if starter:
            parts.append(self._h(t("quests.starter")))
            if starter.get("character"):
                parts.append(f"<p>{self._icon_html(starter['character'], 48)}<b>{html.escape(self._name(starter['character']))}</b></p>")
            window = starter.get("window") or {}
            if window.get("text"):
                parts.append(self._game_text(self._text(window["text"])))
            if starter.get("text"):
                parts.append(self._para(Q.plain(self._text(starter["text"]))))
            if starter.get("timeLimit"):
                parts.append(self._para(f"{t('quests.timeLimit')}: {Q.seconds_text(starter['timeLimit'])}"))
        request = node.get("request") or {}
        if request:
            parts.append(self._h(t("quests.request")))
            if request.get("character"):
                parts.append(f"<p>{self._icon_html(request['character'], 48)}<b>{html.escape(self._name(request['character']))}</b></p>")
            if request.get("description"):
                parts.append(self._para(Q.plain(self._text(request["description"]))))
            if request.get("timeout"):
                parts.append(self._para(f"{t('quests.timeout')}: {Q.seconds_text(request['timeout'])}"))
            if request.get("mandatory"):
                parts.append(self._para(t("quests.mandatory")))
        if node.get("timeLimit"):
            parts.append(self._para(f"{t('quests.timeLimit')}: {Q.seconds_text(node['timeLimit'])}"))
        decision = node.get("decision") or {}
        if decision:
            parts.append(self._h(t("quests.decision")))
            if decision.get("character"):
                parts.append(f"<p>{self._icon_html(decision['character'], 48)}<b>{html.escape(self._name(decision['character']))}</b></p>")
            if decision.get("headline"):
                parts.append(f"<p><b>{html.escape(Q.plain(self._text(decision['headline'])))}</b></p>")
            if decision.get("text"):
                parts.append(self._game_text(self._text(decision["text"])))
            parts.append(self._h(t("quests.options")))
            parts.append(self._options_html(node, option))
        objective = node.get("objective") or {}
        if objective:
            parts.append(self._h(t("quests.objective")))
            text = self.data.objective_text(objective, self.language, quest)
            if text:
                parts.append(self._game_text(text))
            if objective.get("timeLimit"):
                parts.append(self._para(f"{t('quests.timeLimit')}: {Q.seconds_text(objective['timeLimit'])}"))
            elif objective.get("timeLimitVariable"):
                parts.append(self._para(f"{t('quests.timeLimit')}: [{objective['timeLimitVariable']}]"))
        if node.get("condition"):
            parts.append(self._h(t("quests.condition")))
            parts.append(self._condition_html(node["condition"]))
        for index, state in enumerate(node.get("states", [])):
            if state.get("condition"):
                parts.append(self._h(f"{t('quests.state')} {index + 1}"))
                parts.append(self._condition_html(state["condition"]))
        if node.get("notifications"):
            parts.append(self._h(t("quests.messages")))
            for notification in node["notifications"]:
                who = notification.get("character")
                lines = []
                if who:
                    lines.append(f"{self._icon_html(who, 32)}<b>{html.escape(self._name(who))}</b>")
                if notification.get("text"):
                    lines.append(html.escape(Q.plain(self._text(notification["text"]))))
                if notification.get("subtitle"):
                    lines.append(f"<i>&quot;{html.escape(Q.plain(self._text(notification['subtitle'])))}&quot;</i>")
                if notification.get("message"):
                    lines.append(html.escape(str(notification["message"])))
                for shown in notification.get("shownRewards", []):
                    lines.append(self._asset_html(shown.get("asset"), shown.get("amount")))
                parts.append("<p style='margin:4px 0 8px 0'>" + "<br>".join(lines) + "</p>")
        if node.get("dialogue"):
            parts.append(self._h(t("quests.dialogue")))
            for line in node["dialogue"]:
                speaker = line.get("speaker")
                who = html.escape(self._name(speaker)) if speaker and speaker != 41 else html.escape(t("quests.you"))
                parts.append(f"<p style='margin:2px 0'><b>{who}:</b> {html.escape(Q.plain(self._text(line.get('text'))))}</p>")
        if node.get("journal"):
            parts.append(self._h(t("quests.journal")))
            for entry in node["journal"]:
                text = Q.plain(self._text(entry.get("summary"))) if entry.get("summary") else ""
                state = f" <i>({html.escape(t('quests.archived'))})</i>" if entry.get("archived") else ""
                parts.append(f"<p style='margin:2px 0 6px 0'>{html.escape(text)}{state}</p>")
        if node.get("rewards"):
            parts.append(self._h(t("quests.rewards")))
            parts.append(
                "<ul style='margin:0 0 0 -20px'>" + "".join(f"<li>{self._reward_html(r)}</li>" for r in Q.rewards_of(node)) + "</ul>"
            )
        if node.get("actions"):
            parts.append(self._h(t("quests.actions")))
            namer = self.data.namer(self.language, self.quest)
            parts.append("".join(f"<div>- {self._action_html(a, namer)}</div>" for a in node["actions"]))
        # flow
        outgoing = [e for e in node.get("edges", []) if not (node["kind"] in ("StoryLine", "QuestLine") and e["kind"] == "start")]
        inner = [e for e in node.get("edges", []) if node["kind"] in ("StoryLine", "QuestLine") and e["kind"] == "start"]
        if inner:
            parts.append(self._h(t("quests.startsWith")))
            parts.append("<br>".join(self._node_link(e["to"]) for e in inner))
        if outgoing:
            parts.append(self._h(t("quests.leadsTo")))
            rows = []
            for edge in outgoing:
                label_text = self._edge_text(Q.Edge(node["id"], edge["to"], edge["kind"], edge.get("index")))
                rows.append(f"{html.escape(label_text) + ': ' if label_text else ''}{self._node_link(edge['to'])}")
            parts.append("<br>".join(rows))
        incoming = [(n, e) for n in self.nodes.values() for e in n.get("edges", []) if e["to"] == node["id"]]
        if incoming:
            parts.append(self._h(t("quests.reachedFrom")))
            parts.append("<br>".join(self._node_link(n["id"]) for n, _ in incoming[:30]))
        if node.get("storylines"):
            parts.append(self._h(t("quests.startsOther")))
            for guid in node["storylines"]:
                other = self.data.by_guid.get(guid)
                name = self.data.title(other, self.language) if other else str(guid)
                parts.append(f"<a href='quest:{guid}' style='color:{theme.GOLD_SOFT}'>{html.escape(name)}</a><br>")
        if node.get("links"):
            parts.append(self._h(t("quests.links")))
            parts.append(
                "<br>".join(
                    f"{self._node_link(link['to'])} <span style='color:{theme.FG_DIM}'>({html.escape(link['path'])})</span>"
                    for link in node["links"]
                )
            )
        # all values
        raw = {k: v for k, v in node.items() if k in ("actions", "condition", "states")}
        if objective.get("props"):
            raw["objective"] = objective["props"]
        if starter.get("props"):
            raw["starter"] = starter["props"]
        if raw:
            parts.append(self._h(t("quests.raw")))
            parts.append(f"<div style='font-size:small'>{self._tree_html(raw)}</div>")
        return self._page(parts)
