"""Reusable widgets in the game's look."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.i18n import number_separators
from paxplanner.model.gamedata import GameData
from paxplanner.ui import theme


class Icons:
    """Pixmap cache for game icons (by GUID or icon identifier)."""

    def __init__(self, data: GameData):
        self.data = data
        self._cache: dict[tuple[object, int], QPixmap] = {}

    def _placeholder(self, size: int) -> QPixmap:
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.GOLD_SOFT), 1))
        p.setBrush(QColor(theme.BG_ROW))
        p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 4, 4)
        p.end()
        return pix

    def pixmap(self, key: int | str | None, size: int = 32) -> QPixmap:
        cache_key = (key, size)
        if cache_key in self._cache:
            return self._cache[cache_key]
        path = self.data.icon_path(key) if isinstance(key, str) else self.data.icon_of(key)
        pix = QPixmap(str(path)) if path else QPixmap()
        if pix.isNull():
            pix = self._placeholder(size)
        else:
            pix = pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._cache[cache_key] = pix
        return pix

    def icon(self, key: int | str | None, size: int = 32) -> QIcon:
        return QIcon(self.pixmap(key, size))

    def lazy_icon(self, key: int | str | None) -> QIcon:
        """An icon read from its file when it is first painted (long lists: only the visible rows load theirs)."""
        path = self.data.icon_path(key) if isinstance(key, str) else self.data.icon_of(key)
        return QIcon(str(path)) if path else QIcon()


def fmt(value: float, decimals: int = 1, sign: bool = False) -> str:
    """Compact number formatting: 1,440 / 2.5 / 0.25 (separators of the current language, e.g. 1.440 / 2,5)."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    if abs(value) >= 1000:
        text = f"{value:,.0f}"
    elif decimals == 0 or float(value).is_integer() and abs(value) >= 10:
        text = f"{value:.0f}"
    else:
        text = f"{value:.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:.0f}"
        if text in ("-0", ""):
            text = "0"
    if sign and value > 0:
        text = "+" + text
    thousands, decimal = number_separators()
    if (thousands, decimal) != (",", "."):
        text = text.replace(",", "\0").replace(".", decimal).replace("\0", thousands)
    return text


def fmt_percent(value: float, sign: bool = False) -> str:
    return f"{fmt(value, 0, sign)}%"


class Panel(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("panel")


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def icon_label(pixmap: QPixmap, tooltip: str = "") -> QLabel:
    lbl = QLabel()
    lbl.setPixmap(pixmap)
    lbl.setToolTip(tooltip)
    lbl.setFixedSize(pixmap.size())
    return lbl


class TabStrip(QWidget):
    """A row of exclusive buttons styled as in-game tabs."""

    currentChanged = Signal(int)

    def __init__(self, labels: Sequence[str], style: str = "subTab", parent: QWidget | None = None, stretch: bool = True):
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.buttons: list[QPushButton] = []
        for index, text in enumerate(labels):
            button = QPushButton(text)
            button.setObjectName(style)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if stretch:
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._group.addButton(button, index)
            layout.addWidget(button)
            self.buttons.append(button)
        if self.buttons:
            self.buttons[0].setChecked(True)
        self._group.idClicked.connect(self.currentChanged.emit)

    def set_labels(self, labels: Sequence[str]) -> None:
        for button, text in zip(self.buttons, labels):
            button.setText(text)

    def current(self) -> int:
        return self._group.checkedId()

    def set_current(self, index: int) -> None:
        if 0 <= index < len(self.buttons):
            self.buttons[index].setChecked(True)
            self.currentChanged.emit(index)


def paint_ratio_bar(
    painter: QPainter, rect: QRectF, value: float, maximum: float, color: str, text: str | None = None, text_width: float = 60
) -> None:
    painter.save()
    painter.setPen(QPen(QColor("#4b6488"), 1))
    painter.setBrush(QColor("#0f2038"))
    painter.drawRect(rect)
    if maximum > 0 and value > 0:
        fill = QRectF(rect)
        fill.setWidth(rect.width() * min(1.0, value / maximum))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRect(fill.adjusted(1, 1, 0, 0))
    if text is not None:
        painter.setPen(QColor(theme.FG_MAIN))
        painter.drawText(
            QRectF(rect.right() + 6, rect.top() - 3, text_width, rect.height() + 6),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )
    painter.restore()


class LineChart(QWidget):
    """Small line chart in the style of the in-game "Production over time" view."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.series: list[tuple[str, str, bool, list[float]]] = []  # (label, color, dashed, values)
        self.visible: dict[str, bool] = {}
        self.unit = ""
        self.x_label = ""
        self.setMinimumHeight(240)

    def set_series(self, series: list[tuple[str, str, bool, list[float]]], unit: str, x_label: str = "") -> None:
        self.series = series
        self.unit = unit
        self.x_label = x_label
        self.update()

    def set_visible(self, name: str, visible: bool) -> None:
        self.visible[name] = visible
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(46, 28, -16, -30)
        p.fillRect(self.rect(), QColor(theme.BG_MAIN))
        p.fillRect(rect, QColor("#11233d"))
        shown = [s for s in self.series if self.visible.get(s[0], True) and s[3]]
        values = [v for s in shown for v in s[3]]
        top = max(values) if values else 1.0
        top = max(top, 1e-6)
        magnitude = 10 ** math.floor(math.log10(top)) if top > 0 else 1
        step = magnitude if top / magnitude > 3 else magnitude / 2
        if top / step > 6:
            step *= 2
        top = math.ceil(top / step) * step if top > 0 else 1.0

        p.setFont(theme.body_font(9))
        p.setPen(QColor(theme.FG_MAIN))
        p.drawText(QRectF(rect.left(), 2, rect.width(), 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.unit)
        grid = QPen(QColor("#5c7090"), 1, Qt.PenStyle.DashLine)
        tick = 0.0
        while tick <= top + 1e-9:
            y = rect.bottom() - rect.height() * tick / top
            p.setPen(grid)
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            p.setPen(QColor(theme.FG_MAIN))
            p.drawText(QRectF(0, y - 8, rect.left() - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, fmt(tick, 1))
            tick += step
        p.setPen(QPen(QColor("#8a9bb5"), 1))
        p.drawLine(rect.bottomLeft(), rect.bottomRight())
        p.drawLine(rect.bottomLeft(), rect.topLeft())
        p.setPen(QColor(theme.FG_MAIN))
        p.drawText(QRectF(rect.left(), rect.bottom() + 4, rect.width(), 20), Qt.AlignmentFlag.AlignRight, self.x_label)

        for name, color, dashed, series in shown:
            n = len(series)
            if n == 0:
                continue
            pen = QPen(QColor(color), 2.2, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
            p.setPen(pen)
            path = QPainterPath()
            points: list[QPointF] = []
            for i, v in enumerate(series):
                x = rect.left() + (rect.width() * i / (n - 1) if n > 1 else rect.width())
                y = rect.bottom() - rect.height() * (v / top)
                points.append(QPointF(x, y))
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setBrush(QBrush(QColor(color)))
            p.setPen(Qt.PenStyle.NoPen)
            stride = max(1, n // 12)
            for i, pt in enumerate(points):
                if i % stride == 0 or i == n - 1:
                    p.drawEllipse(pt, 3, 3)
        p.end()


class Flow(QWidget):
    """Widgets in rows that wrap to the available width (``columns`` is kept for compatibility, no longer a limit)."""

    def __init__(self, columns: int = 9, parent: QWidget | None = None):
        super().__init__(parent)
        self.columns = columns
        self._layout = FlowLayout(self, h_spacing=6, v_spacing=6)
        self._layout.setContentsMargins(0, 0, 0, 0)

    def clear(self) -> None:
        clear_layout(self._layout)

    def add(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def research_button(ctx: Any) -> QPushButton:
    """Button to the Research Planner, where the plan's discoveries are set (they apply wherever this is shown)."""
    button = QPushButton()
    button.setCursor(Qt.CursorShape.PointingHandCursor)

    def texts() -> None:
        button.setText(ctx.t("research.open"))
        button.setToolTip(ctx.t("research.openTip"))

    texts()
    ctx.languageChanged.connect(texts)
    button.clicked.connect(ctx.openResearch.emit)
    return button


class RefreshWhenShown(QObject):
    """Plan changes refresh ``widget`` right away while it is visible, otherwise once it is shown again: hidden
    pages do not recalculate on every click elsewhere (queuing discoveries in the Research Planner)."""

    def __init__(self, widget: QWidget, refresh: Callable[[], None]):
        super().__init__(widget)
        self.widget = widget
        self.refresh = refresh
        self.dirty = False
        widget.installEventFilter(self)

    def changed(self) -> None:
        if self.widget.isVisible():
            self.dirty = False
            self.refresh()
        else:
            self.dirty = True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.widget and event.type() == QEvent.Type.Show and self.dirty:
            self.dirty = False
            self.refresh()
        return False


def run_later(callback: Callable[[], None]) -> None:
    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, callback)


ICON_SIZE = QSize(28, 28)


class NoWheelComboBox(QComboBox):
    """Combo box that ignores the mouse wheel (avoids changing values by accident while scrolling a list)."""

    def wheelEvent(self, event) -> None:
        event.ignore()


def icon_html(path: object, size: int = 16) -> str:
    """Inline <img> for rich text labels (empty if no icon)."""
    if not path:
        return ""
    return f'<img src="{str(path).replace(chr(92), "/")}" width="{size}" height="{size}" style="vertical-align: middle">'


class NoWheelSpinBox(QSpinBox):
    """Spin box that ignores the mouse wheel unless it has keyboard focus."""

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class NoWheelDoubleSpinBox(QDoubleSpinBox):
    """Spin box that ignores the mouse wheel unless it has keyboard focus."""

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


def supplier_name(ctx: Any, supplier: str) -> str:
    """The name of a supplier of ``IslandPlan.supplied_by``: an island of the plan or a governor's harbour."""
    island = ctx.plan.island(supplier)
    if island is not None:
        return island.name
    harbour = ctx.plan.harbours.get(supplier)
    if harbour is not None and harbour.name:
        return harbour.name  # an island of a governor or a trader's island, from a savegame
    guid = supplier.rsplit(":", 1)[-1]
    governor = next((g for g in ctx.data.governors if str(g["guid"]) == guid), None)
    return ctx.i18n.loca(governor) if governor else "?"


def participant_name(ctx: Any, guid: int) -> str:
    """The name of a non-player participant an island exports to: a sector project ("Pyramid Restoration Project
    (Epistrategos Heron)"), a governor or a trader, else its GUID."""
    project = next((p for p in ctx.data.sector_projects if p.get("guid") == guid), None)
    if project is not None and project.get("project"):
        return f"{ctx.i18n.loca(project['project'])} ({ctx.i18n.loca(project)})"
    known = [*ctx.data.governors, *ctx.data.trade.get("traders", []), *ctx.data.sector_projects]
    entry = next((g for g in known if g.get("guid") == guid), None)
    return ctx.i18n.loca(entry) if entry else ctx.t("calc.participant", guid=guid)


def supply_text(ctx: Any, amount: float) -> str:
    """An amount of ``IslandPlan.supplied_by`` as text: t/min, "up to its surplus" or "the rest"."""
    from paxplanner.model.project import EVERYTHING, SURPLUS

    if amount == SURPLUS:
        return ctx.t("calc.splitSurplus")
    if amount == EVERYTHING:
        return ctx.t("calc.splitRest")
    return f"{fmt(amount, 2)} t/min"


def top_items(tree: QTreeWidget) -> list[QTreeWidgetItem]:
    """The top level rows of a tree."""
    rows = (tree.topLevelItem(index) for index in range(tree.topLevelItemCount()))
    return [row for row in rows if row is not None]


def child_items(item: QTreeWidgetItem) -> list[QTreeWidgetItem]:
    """The direct children of a tree row."""
    rows = (item.child(index) for index in range(item.childCount()))
    return [row for row in rows if row is not None]


def centered(widget: QWidget, max_width: int = 150) -> QWidget:
    """Cell widget that keeps its natural height, vertically centred in a taller tree/table row."""
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    widget.setMaximumWidth(max_width)
    return holder


def two_lines(text: str, minimum: int = 12) -> str:
    """Break a long column title at the space closest to its middle (narrower columns)."""
    if len(text) < minimum or " " not in text:
        return text
    middle = len(text) / 2
    index = min((i for i, c in enumerate(text) if c == " "), key=lambda i: abs(i - middle))
    return text[:index] + "\n" + text[index + 1 :]


def remember_splitter(ctx: Any, splitter: QSplitter, key: str, default: list[int]) -> None:
    """Restore the splitter sizes saved in the settings (or ``default``) and save them when the user drags."""
    saved = (ctx.settings.get("splitters") or {}).get(key)
    splitter.setSizes(saved if isinstance(saved, list) and len(saved) == len(default) else default)
    for index in range(splitter.count()):
        splitter.setCollapsible(index, False)

    def store(*_: Any) -> None:
        ctx.settings.setdefault("splitters", {})[key] = splitter.sizes()
        ctx.save_settings()

    splitter.splitterMoved.connect(store)


class AutoRowsTable(QTableWidget):
    """Table whose rows grow with wrapped text when the window gets narrower (``fit``: no inner scrolling)."""

    def __init__(self, rows: int, columns: int, fit: bool = False):
        super().__init__(rows, columns)
        self.fit = fit
        self.setWordWrap(True)
        self.horizontalHeader().sectionResized.connect(lambda *_: self.adjust_rows())

    def adjust_rows(self) -> None:
        self.resizeRowsToContents()
        for row in range(self.rowCount()):
            self.setRowHeight(row, max(36, self.rowHeight(row) + 6))
        if self.fit:
            height = self.horizontalHeader().height() + sum(self.rowHeight(r) for r in range(self.rowCount())) + 2 * self.frameWidth() + 2
            self.setFixedHeight(height)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self.adjust_rows()


class FlowLayout(QLayout):
    """Lays its widgets out in rows and wraps to the next row when the width runs out (never forces a wide window).
    ``centered``: lower widgets sit in the vertical middle of their row, not at its top."""

    def __init__(self, parent: QWidget | None = None, h_spacing: int = 12, v_spacing: int = 6, centered: bool = False):
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h, self._v = h_spacing, v_spacing
        self._centered = centered

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _arrange(self, rect: QRect, apply: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, row_height = area.x(), area.y(), 0
        row: list[tuple[QLayoutItem, int, QSize]] = []

        def place_row() -> None:
            for item, left, hint in row:
                offset = (row_height - hint.height()) // 2 if self._centered else 0
                item.setGeometry(QRect(QPoint(left, y + offset), hint))
            row.clear()

        for item in self._items:
            if item.isEmpty():  # hidden: takes no space
                continue
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and row_height > 0:
                if apply:
                    place_row()
                x, y = area.x(), y + row_height + self._v
                row_height = 0
            row.append((item, x, hint))
            x += hint.width() + self._h
            row_height = max(row_height, hint.height())
        if apply:
            place_row()
        return y + row_height - rect.y() + margins.bottom()


# ---------------------------------------------------------------------- tooltips that stay

TIP_OFFSET = QPoint(14, 14)  # the tip keeps off the cursor (as the Item Inspector's pool popup): it never flickers
TIP_MAX = (720, 600)  # largest size of a tip (it scrolls beyond)


class StickyTip(QFrame):
    """A cell's tooltip in its own window (the Item Inspector's pool popup): shown next to the cursor while the cell
    is hovered, pinned by a click on the cell - then a popup that stays (scrollable, its text selectable) until a click
    elsewhere or Esc."""

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.ToolTip)
        self.setObjectName("panel")
        self.setStyleSheet(f"QFrame#panel {{ background: {theme.BG_SECTION}; border: 1px solid {theme.GOLD_SOFT}; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(10, 8, 10, 8)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(TIP_MAX[0] - 40)
        self.area.setWidget(self.text)
        box.addWidget(self.area, 1)
        self.hint = QLabel()
        self.hint.setObjectName("dim")
        box.addWidget(self.hint)
        self.pinned = False

    def fill(self, text: str, hint: str = "") -> None:
        self.text.setText(text)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        content = self.text.sizeHint()
        chrome = (self.hint.sizeHint().height() + 6 if hint else 0) + 24
        width = min(TIP_MAX[0], max(content.width() + 28, self.hint.sizeHint().width() + 24 if hint else 0))
        height = content.height() + chrome
        if height > TIP_MAX[1]:
            width = min(TIP_MAX[0], width + self.area.verticalScrollBar().sizeHint().width())
        self.resize(width, min(TIP_MAX[1], height))

    def show_at(self, pos: QPoint, pinned: bool) -> None:
        # pinned: a popup window that keeps its place until a click elsewhere (and can be scrolled); changing the
        # window type hides the window, so the state is set afterwards
        flags = Qt.WindowType.Popup if pinned else Qt.WindowType.ToolTip
        if self.windowFlags() & Qt.WindowType.WindowType_Mask != flags:
            self.setWindowFlags(flags)
        self.pinned = pinned
        self.text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse if pinned else Qt.TextInteractionFlag.NoTextInteraction
        )
        screen = self.screen().availableGeometry() if self.screen() else None
        x, y = pos.x(), pos.y()
        if screen is not None:
            # flip to the other side of the cursor where it would leave the screen
            if x + self.width() > screen.right():
                x = max(screen.left(), pos.x() - 2 * TIP_OFFSET.x() - self.width())
            if y + self.height() > screen.bottom():
                y = max(screen.top(), pos.y() - 2 * TIP_OFFSET.y() - self.height())
        self.move(x, y)
        self.show()

    def hideEvent(self, event) -> None:
        self.pinned = False
        super().hideEvent(event)


class StickyToolTips(QObject):
    """A table's cell tooltips in a ``StickyTip``: hover a cell to see its tip next to the cursor (moving to another cell
    updates it at once), click a cell to keep its tip open. ``pin_columns``: the columns a click pins (None: all)."""

    def __init__(self, table: QTableWidget, hint: str = "", pin_columns: Callable[[int], bool] | None = None):
        super().__init__(table)
        self.table = table
        self.hint = hint
        self.pin_columns = pin_columns
        self.tip = StickyTip(table)
        self.cell: tuple[int, int] | None = None
        table.viewport().installEventFilter(self)
        table.viewport().setMouseTracking(True)

    def _text(self, pos: QPoint) -> tuple[tuple[int, int] | None, str]:
        item = self.table.itemAt(pos)
        if item is None:
            return None, ""
        return (item.row(), item.column()), item.toolTip()

    def _show(self, cell: tuple[int, int], text: str, pinned: bool) -> None:
        from PySide6.QtGui import QCursor

        self.cell = cell
        self.tip.fill(text, "" if pinned else self.hint)
        self.tip.show_at(QCursor.pos() + TIP_OFFSET, pinned)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if self.tip.pinned and self.tip.isVisible():
            return kind == QEvent.Type.ToolTip
        if kind == QEvent.Type.ToolTip:
            cell, text = self._text(event.pos())  # type: ignore[attr-defined]
            if cell is not None and text:
                self._show(cell, text, pinned=False)
            else:
                self.tip.hide()
            return True
        if kind == QEvent.Type.MouseMove and self.tip.isVisible():
            cell, text = self._text(event.position().toPoint())  # type: ignore[attr-defined]
            if cell != self.cell:
                if cell is not None and text:
                    self._show(cell, text, pinned=False)  # the next cell's tip at once, as in the Item Inspector
                else:
                    self.tip.hide()
        elif kind == QEvent.Type.Leave:
            self.tip.hide()
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:  # type: ignore[attr-defined]
            cell, text = self._text(event.position().toPoint())  # type: ignore[attr-defined]
            if cell is not None and text and (self.pin_columns is None or self.pin_columns(cell[1])):
                self._show(cell, text, pinned=True)
        return False
