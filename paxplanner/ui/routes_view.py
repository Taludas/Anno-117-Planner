"""Trade routes (Workshop): the routes the plan's imports need, the fleet of ship templates and the islands'
positions on the map templates.

The estimate per route: travel time with the route's ship template (speed, wind, load, transfer between the
provinces), loading at the piers and the ships needed so that the goods arrive as fast as they are consumed.
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Callable
from typing import Any, ClassVar

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QMouseEvent, QPainter, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.i18n import sort_key
from paxplanner.model.game_routes import has_game_routes
from paxplanner.model.navigation import Navigation, navigation
from paxplanner.model.project import GOVERNOR_PREFIX, GovernorSource, IslandPlan, ItemSlot, Plan, RouteSettings, ShipTemplate
from paxplanner.model.routes import (
    CAMPAIGN,
    REGION_MAP,
    SLOT_HALF,
    Route,
    ShipStats,
    automatic_effects,
    channel_options,
    harbour_bonus,
    harbour_capacity,
    harbour_demand,
    harbour_speed,
    island_harbour,
    island_piers,
    map_bounds,
    map_positions,
    map_specials,
    optional_ship_effects,
    plan_routes,
    ship_buff_sources,
    ship_stats,
    short_island,
    special_slots,
    supplier_island,
    template_upkeep,
    trading_pier,
    trading_posts,
    transfer_reference,
)
from paxplanner.ui import theme
from paxplanner.ui.item_card import ItemCard, item_pools
from paxplanner.ui.widgets import (
    Icons,
    NoWheelComboBox,
    NoWheelDoubleSpinBox,
    NoWheelSpinBox,
    TabStrip,
    fmt,
    icon_html,
    label,
    supplier_name,
    two_lines,
)

TEMPLATES = ["Archipelago", "Atoll", "Corners", "IslandChains", "Rift"]
SIZES = ["Small", "Medium", "Large"]
_ROUTE_COLUMNS = 12
FLEX_COLUMNS = (2, 11)  # goods and loads: they share the free width and wrap
FLEX_MIN = 120


def duration(seconds: float) -> str:
    """4:05 min / 1 h 12 min."""
    if seconds <= 0:
        return "–"
    minutes = seconds / 60.0
    if minutes >= 60:
        return f"{int(minutes // 60)} h {round(minutes % 60):02d} min"
    whole = int(seconds // 60)
    return f"{whole}:{round(seconds - whole * 60) % 60:02d} min"


def _item(text: str, icon: Any = None, sort: float | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if icon is not None:
        item.setIcon(icon)
    if sort is not None:
        item.setData(Qt.ItemDataRole.UserRole, sort)
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter if icon is None else Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
    return item


def _table(columns: int) -> QTableWidget:
    table = QTableWidget(0, columns)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
    table.setIconSize(QSize(24, 24))
    return table


# ---------------------------------------------------------------------- Aegyptus channels

_EGYPT_IMAGES: dict[int, QImage] = {}
CHANNEL_OUT_COLOR = theme.GREEN
CHANNEL_BACK_COLOR = "#e8862a"


def egypt_image(nav: Navigation) -> QImage:
    """Navigation grid as an image (one pixel per cell): land, river (the delta) and open sea."""
    if id(nav) not in _EGYPT_IMAGES:
        image = QImage(nav.size, nav.size, QImage.Format.Format_RGB32)
        land, river, sea = QColor("#5c5040").rgb(), QColor("#1f4a5c").rgb(), QColor("#173a66").rgb()
        for i in range(nav.size * nav.size):
            image.setPixel(i % nav.size, i // nav.size, (sea if nav.sea[i] else river) if nav.water[i] else land)
        _EGYPT_IMAGES[id(nav)] = image
    return _EGYPT_IMAGES[id(nav)]


class ChannelDialog(QDialog):
    """Aegyptus: which channel the ships of a route take on the way out and back - the fastest one or another one the
    player saw in game."""

    def __init__(self, ctx: AppContext, route: Route, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.route = route
        t = ctx.t
        self.setWindowTitle(t("routes.channelTitle", source=supplier_name(ctx, route.source.id), target=route.target.name))
        self.setMinimumSize(1060, 640)
        outer = QVBoxLayout(self)
        outer.addWidget(label(t("routes.channelHint"), "dim", wrap=True))
        columns = QHBoxLayout()
        outer.addLayout(columns, 1)
        layout = QVBoxLayout()
        columns.addLayout(layout)
        self.options: dict[bool, list[tuple[QRadioButton, Any]]] = {}
        settings = ctx.plan.routes.get(route.key)
        stats = route.stats
        capacity = stats.capacity if stats else 0.0
        load = sum(route.loads.values()) / capacity if capacity else 0.0
        self.choices: dict[bool, list[tuple[QRadioButton, int | None]]] = {}
        for back in (False, True):
            if stats is None:
                break
            options = channel_options(ctx.data, ctx.plan, route, back, stats)
            if not options:
                continue
            color = CHANNEL_BACK_COLOR if back else CHANNEL_OUT_COLOR
            title = t("routes.channelBack" if back else "routes.channelOut")
            heading = QHBoxLayout()
            swatch = QLabel()
            swatch.setFixedSize(26, 6)
            swatch.setStyleSheet(f"background: {color}; border-radius: 2px;")
            heading.addWidget(swatch)
            heading.addWidget(label(f"<b>{title}</b>"))
            heading.addStretch(1)
            layout.addLayout(heading)
            current = (settings.via_back if back else settings.via_out) if settings else None
            fastest = min(option.path.time for option in options)
            buttons: list[tuple[QRadioButton, int | None]] = []
            for option in options:
                seconds = stats.path_seconds(option.path, 0.0 if back else load)
                text = t(
                    "routes.channelOption",
                    islands=" / ".join(option.islands) or "?",
                    time=duration(seconds),
                    length=fmt(option.path.length, 0),
                )
                if option.path.time <= fastest + 1e-6:
                    text += f"  ({t('routes.channelFastest')})"
                button = QRadioButton(text)
                button.setChecked(option.via == current or (option.via is None and current is None))
                button.toggled.connect(self._draw)
                layout.addWidget(button)
                buttons.append((button, option.via))
                self.options.setdefault(back, []).append((button, option.path))
            # a channel chosen earlier that is no longer among the options (other ship): keep it selectable
            if current is not None and all(via != current for _, via in buttons):
                button = QRadioButton(t("routes.channelKept"))
                button.setChecked(True)
                layout.addWidget(button)
                buttons.append((button, current))
            group = QButtonGroup(self)
            for button, _ in buttons:
                group.addButton(button)
            self.choices[back] = buttons
        if not self.choices:
            layout.addWidget(label(t("routes.channelNeedsShip"), "dim", wrap=True))
        layout.addStretch(1)
        # the Aegyptus map with the options: chosen ones solid, the others dashed (out green, back orange)
        self.canvas = MapCanvas()
        self.canvas.setMinimumSize(520, 440)
        nav = navigation(ctx.data)
        region = ctx.data.session_region(route.source.session if route.voyage.paths_out else route.target.session)
        if nav is not None and region:
            assigned = {i.map_slot: i.name for i in ctx.plan.islands if i.map_slot and ctx.data.session_region(i.session) == region}
            self.canvas.set_map(
                # slot names as in the options: L07, S03
                [{**pos, "label": short_island(str(pos.get("slot", "")))} for pos in map_positions(ctx.data, ctx.plan, region)],
                map_specials(ctx.data, ctx.plan, region),
                map_bounds(ctx.data, ctx.plan, region),
                assigned,
                [],
                [],
                None,
                egypt_image(nav),
                nav.cell,
                [],
            )
        columns.addWidget(self.canvas, 1)
        buttons_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons_box.accepted.connect(self.accept)
        buttons_box.rejected.connect(self.reject)
        outer.addWidget(buttons_box)
        self._draw()

    def _draw(self, *_: Any) -> None:
        nav = navigation(self.ctx.data)
        if nav is None:
            return
        faint: list[tuple[list[tuple[float, float]], QColor, float, bool]] = []
        chosen: list[tuple[list[tuple[float, float]], QColor, float, bool]] = []
        for back, options in self.options.items():
            for button, path in options:
                color = QColor(CHANNEL_BACK_COLOR if back else CHANNEL_OUT_COLOR)
                points = path.points(nav.cell, nav.size)
                if button.isChecked():
                    # the way out wider underneath: both stay visible where they share a channel
                    chosen.append((points, color, 3.0 if back else 7.0, False))
                else:
                    color.setAlpha(150)
                    faint.append((points, color, 1.6, True))
        self.canvas.styled_paths = faint + sorted(chosen, key=lambda entry: -entry[2])
        self.canvas.update()

    def chosen(self, back: bool) -> int | None:
        for button, via in self.choices.get(back, []):
            if button.isChecked():
                return via
        return None


# ---------------------------------------------------------------------- wind rose


class WindRose(QWidget):
    """A ship (bow up) in a circle: the directions the wind can come from, coloured by the speed factor - green: faster
    (strongest from dead astern, fading out at the favourable wind angle), red: slower (strongest from dead ahead),
    grey: neutral. Dashed: the favourable wind angle without buffs."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.stats: ShipStats | None = None
        self.base_angle = 90.0
        self.setFixedSize(190, 190)

    def set_values(self, stats: ShipStats, base_angle: float) -> None:
        self.stats, self.base_angle = stats, base_angle
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height()) - 8
        rect = QRectF((self.width() - size) / 2, (self.height() - size) / 2, size, size)
        centre = rect.center()
        p.setPen(QPen(QColor(theme.GOLD_SOFT), 1))
        p.setBrush(QColor(theme.BG_ROW))
        p.drawEllipse(rect)
        stats = self.stats
        if stats is None:
            p.end()
            return
        # Qt pies: 0 degrees = 3 o'clock, counter-clockwise, in 1/16 degree; bow up = 90, stern = 270
        step = 3.0
        factors = [stats.wind_factor(i * step + step / 2) for i in range(int(180 / step))]
        best = max([f - 1.0 for f in factors] + [1e-6])
        worst = max([1.0 - f for f in factors] + [1e-6])
        p.setPen(Qt.PenStyle.NoPen)
        for i, factor in enumerate(factors):
            if abs(factor - 1.0) < 0.005:
                continue
            color = QColor(theme.GREEN if factor > 1.0 else theme.RED)
            share = (factor - 1.0) / best if factor > 1.0 else (1.0 - factor) / worst
            color.setAlpha(int(35 + 175 * share))
            p.setPen(QPen(color, 0.8))  # no seams between the slices
            p.setBrush(color)
            for side in (1, -1):
                angle = 270.0 + side * (i * step + (step if side > 0 else 0.0))
                p.drawPie(rect, int((angle - step) * 16), int((step + 0.6) * 16))
        if abs(self.base_angle - stats.tail_angle) > 0.5:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.FG_MAIN), 1.5, Qt.PenStyle.DashLine))
            p.drawPie(rect, int((270 - self.base_angle) * 16), int(2 * self.base_angle * 16))
        # the ship, bow up
        k = size / 190.0
        hull = QPolygonF(
            [
                QPointF(centre.x(), centre.y() - 34 * k),
                QPointF(centre.x() + 11 * k, centre.y() - 12 * k),
                QPointF(centre.x() + 10 * k, centre.y() + 26 * k),
                QPointF(centre.x() - 10 * k, centre.y() + 26 * k),
                QPointF(centre.x() - 11 * k, centre.y() - 12 * k),
            ]
        )
        p.setPen(QPen(QColor(theme.FG_MAIN), 1.5))
        p.setBrush(QColor("#8a6a44"))
        p.drawPolygon(hull)
        # factors in the cones
        font = QFont(self.font())
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(theme.FG_MAIN))
        radius = size / 2 * 0.72

        def text(degrees: float, value: str) -> None:
            x = centre.x() + radius * math.cos(math.radians(degrees))
            y = centre.y() - radius * math.sin(math.radians(degrees))
            p.drawText(QRectF(x - 30, y - 10, 60, 20), Qt.AlignmentFlag.AlignCenter, value)

        text(270, f"×{fmt(stats.wind_factor(0.0), 2)}")
        text(90, f"×{fmt(stats.wind_factor(180.0), 2)}")
        side = f"×{fmt(stats.wind_factor(90.0), 2)}"
        text(0, side)
        text(180, side)
        p.end()


class CurrentRose(QWidget):
    """A ship (bow up) on a river: the current from astern (downstream, lower half) and from ahead (upstream, upper
    half), coloured by the speed factor like the wind rose - green: faster, red: slower. Nile ships are built for the
    river (x1.4 downstream), sea ships are slow on it."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.stats: ShipStats | None = None
        self.setFixedSize(190, 190)

    def set_values(self, stats: ShipStats) -> None:
        self.stats = stats
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height()) - 8
        rect = QRectF((self.width() - size) / 2, (self.height() - size) / 2, size, size)
        centre = rect.center()
        p.setPen(QPen(QColor(theme.GOLD_SOFT), 1))
        p.setBrush(QColor(theme.BG_ROW))
        p.drawEllipse(rect)
        stats = self.stats
        if stats is None:
            p.end()
            return
        along, against = stats.along_factor, stats.against_factor
        strongest = max(abs(along - 1.0), abs(against - 1.0), 0.3)
        # Qt pies: 0 degrees = 3 o'clock, counter-clockwise; the lower half (180..360) is behind the ship
        for start, factor in ((180.0, along), (0.0, against)):
            if abs(factor - 1.0) < 0.005:
                continue
            color = QColor(theme.GREEN if factor > 1.0 else theme.RED)
            color.setAlpha(int(35 + 175 * min(1.0, abs(factor - 1.0) / strongest)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawPie(rect, int(start * 16), 180 * 16)
        k = size / 190.0
        # the flow of the river: arrows on both sides of the ship, pointing in the direction the water runs (towards
        # the bow = downstream for the ship)
        p.setPen(QPen(QColor(theme.FG_MAIN), 1.4))
        for dx in (-48 * k, 48 * k):
            x = centre.x() + dx
            p.drawLine(QPointF(x, centre.y() + 40 * k), QPointF(x, centre.y() - 40 * k))
            p.drawLine(QPointF(x, centre.y() - 40 * k), QPointF(x - 6 * k, centre.y() - 30 * k))
            p.drawLine(QPointF(x, centre.y() - 40 * k), QPointF(x + 6 * k, centre.y() - 30 * k))
        hull = QPolygonF(
            [
                QPointF(centre.x(), centre.y() - 34 * k),
                QPointF(centre.x() + 11 * k, centre.y() - 12 * k),
                QPointF(centre.x() + 10 * k, centre.y() + 26 * k),
                QPointF(centre.x() - 10 * k, centre.y() + 26 * k),
                QPointF(centre.x() - 11 * k, centre.y() - 12 * k),
            ]
        )
        p.setPen(QPen(QColor(theme.FG_MAIN), 1.5))
        p.setBrush(QColor("#8a6a44"))
        p.drawPolygon(hull)
        font = QFont(self.font())
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(theme.FG_MAIN))
        radius = size / 2 * 0.72
        for degrees, factor in ((270.0, along), (90.0, against)):
            x = centre.x() + radius * math.cos(math.radians(degrees))
            y = centre.y() - radius * math.sin(math.radians(degrees))
            p.drawText(QRectF(x - 30, y - 10, 60, 20), Qt.AlignmentFlag.AlignCenter, f"×{fmt(factor, 2)}")
        p.end()


# ---------------------------------------------------------------------- map canvas


class MapCanvas(QWidget):
    """A province's map as the game draws it (diamond, north-west = upper left edge): island slots, the plan's
    islands on them, traders / raiders and the routes within the province. Click a slot to place an island; the mouse
    wheel zooms (at the pointer), dragging moves the zoomed map, a double click shows the whole map again."""

    slotClicked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.positions: list[dict[str, Any]] = []
        self.specials: list[dict[str, Any]] = []
        self.bounds = (0.0, 2048.0)
        self.assigned: dict[str, str] = {}  # slot -> island name
        self.lines: list[tuple[str, str]] = []  # routes between slots
        self.exits: list[tuple[str, str]] = []  # (direction, text)
        self.highlight: str | None = None
        self.background: QImage | None = None  # Aegyptus: land / river / sea of the navigation grid
        self.background_cell = 8
        self.paths: list[list[tuple[float, float]]] = []  # Aegyptus: the routes along the channels
        # Aegyptus channel choice: (points, colour, width, dashed) drawn over everything else
        self.styled_paths: list[tuple[list[tuple[float, float]], QColor, float, bool]] = []
        self.edge_lines: list[tuple[str, str]] = []  # (slot, direction): a route leaving the province by that edge
        self.zoom = 1.0
        self.pan = QPointF(0.0, 0.0)  # screen offset of the zoomed map
        self._drag: QPointF | None = None  # where a press started (a click places, a drag moves the map)
        self._dragged = False
        self._view: Any = None

    MAX_ZOOM: ClassVar[float] = 8.0

    def set_map(
        self, positions, specials, bounds, assigned, lines, exits, highlight=None, background=None, cell=8, paths=None, view=None
    ) -> None:
        """``view``: what the map shows (the region); the zoom is kept while it stays the same."""
        self.positions, self.specials, self.bounds = positions, specials, bounds
        self.assigned, self.lines, self.exits, self.highlight = assigned, lines, exits, highlight
        self.background, self.background_cell, self.paths = background, cell, paths or []
        if view != self._view:  # another map: show all of it
            self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)
            self._view = view
        self.update()

    def _frame(self) -> tuple[float, float, float]:
        """Scale (screen pixels per map unit along a diamond axis) and the screen centre of the map."""
        low, high = self.bounds
        size = high - low
        margin = 46.0
        scale = min((self.width() - 2 * margin) / (2 * size), (self.height() - 2 * margin) / (2 * size)) * self.zoom
        return scale, self.width() / 2.0 + self.pan.x(), self.height() / 2.0 + self.pan.y()

    def _projection(self):
        low, high = self.bounds
        size = high - low
        scale, cx, cy = self._frame()

        def project(x: float, y: float) -> QPointF:
            u, v = x - low - size / 2.0, y - low - size / 2.0
            return QPointF(cx + (u - v) * scale, cy - (u + v) * scale)

        return project, scale

    # half the side of an island slot in map units (the slot squares of the templates), drawn a bit smaller so that
    # neighbouring islands do not touch
    HALF: ClassVar[dict[str, int]] = SLOT_HALF

    def _diamond(self, pos: dict[str, Any], project) -> QPolygonF:
        """The island's square in map units - a diamond on screen, like the map itself. Over the real land (Aegyptus)
        a small marker: the slot squares there are much larger than the islands and overlap."""
        half = self.HALF.get(pos["size"], 160) * (0.3 if self.background is not None else 0.8)
        x, y = pos["x"], pos["y"]
        return QPolygonF(
            [project(x - half, y - half), project(x + half, y - half), project(x + half, y + half), project(x - half, y + half)]
        )

    def paintEvent(self, event) -> None:
        if not self.positions:
            return
        project, _ = self._projection()
        low, high = self.bounds
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        diamond = QPolygonF([project(low, low), project(high, low), project(high, high), project(low, high)])
        p.setPen(QPen(QColor(theme.GOLD_SOFT), 1.5))
        p.setBrush(QColor("#10253f"))
        p.drawPolygon(diamond)
        if self.background is not None:
            # the grid image in map units through the same (linear) projection: X = cx + s(x - y), Y = cy - s(x + y) + 2 s c0
            size = high - low
            scale, cx, cy = self._frame()
            c0, k = low + size / 2.0, scale * self.background_cell
            p.save()
            p.setTransform(QTransform(k, -k, -k, -k, cx, cy + 2 * scale * c0))
            p.drawImage(0, 0, self.background)
            p.restore()
        # exits towards the other provinces
        edge = high
        edges = {
            "NorthWest": (project(edge, edge), project(low, edge)),
            "NorthEast": (project(edge, edge), project(edge, low)),
            "SouthEast": (project(edge, low), project(low, low)),
            "SouthWest": (project(low, low), project(low, edge)),
        }
        p.setFont(QFont(theme.BODY_FONT, 9))
        labels: list[tuple[QPointF, QPointF, str]] = []
        for direction, text in self.exits:
            if direction not in edges:
                continue
            a, b = edges[direction]
            p.setPen(QPen(QColor(theme.GOLD), 3))
            p.drawLine(a + (b - a) * 0.35, a + (b - a) * 0.65)
            mid = (a + b) / 2.0
            centre = QPointF(self.width() / 2.0, self.height() / 2.0)
            labels.append((mid, mid - centre, text))
        # routes inside the province
        centres = {pos["slot"]: project(pos["x"], pos["y"]) for pos in self.positions}
        p.setPen(QPen(QColor(theme.GREEN), 2, Qt.PenStyle.DashLine))
        for a, b in self.lines:
            if a in centres and b in centres:
                p.drawLine(centres[a], centres[b])
        # routes leaving the province: from the island straight to the edge they leave by
        p.setPen(QPen(QColor(theme.GREEN), 2, Qt.PenStyle.DashLine))
        for slot, direction in self.edge_lines:
            if slot in centres and direction in edges:
                pos = next(x for x in self.positions if x["slot"] == slot)
                x, y = float(pos["x"]), float(pos["y"])
                target = {
                    "NorthWest": (x, high),
                    "NorthEast": (high, y),
                    "SouthEast": (x, low),
                    "SouthWest": (low, y),
                }.get(direction)
                if target is not None:
                    p.drawLine(centres[slot], project(*target))
        p.setPen(QPen(QColor(theme.GREEN), 2.5))
        for path in self.paths:
            if len(path) > 1:
                p.drawPolyline(QPolygonF([project(x, y) for x, y in path]))
        for points, color, width, dashed in self.styled_paths:
            if len(points) > 1:
                pen = QPen(color, width, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.drawPolyline(QPolygonF([project(x, y) for x, y in points]))
        for special in self.specials:
            point = project(special["x"], special["y"])
            colour = QColor(theme.RED if special["kind"] == "Raider" else theme.GOLD_SOFT)
            p.setPen(QPen(colour, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(point.x() - 5, point.y() - 5, 10, 10))
        for pos in self.positions:
            point = centres[pos["slot"]]
            island = self.assigned.get(pos["slot"])
            fill = QColor(theme.BURGUNDY_LIGHT if island else theme.BG_ROW)
            if pos["slot"] == self.highlight:
                fill = QColor(theme.BG_HOVER)
            if self.background is not None:
                fill.setAlpha(150 if island or pos["slot"] == self.highlight else 70)  # let the land show through
            if pos.get("special"):  # a third party's or raider's island: for the harbours of governors and traders
                colour = QColor(theme.RED if pos["special"] == "Raider" else theme.GOLD_SOFT)
                p.setPen(QPen(colour, 2 if island else 1, Qt.PenStyle.DashLine))
            else:
                p.setPen(QPen(QColor(theme.GOLD if pos.get("starter") else theme.GOLD_SOFT), 2 if island else 1))
            p.setBrush(QBrush(fill))
            p.drawPolygon(self._diamond(pos, project))
            p.setPen(QColor(theme.FG_MAIN if island else theme.FG_DIM))
            p.setFont(QFont(theme.BODY_FONT, 9, QFont.Weight.Bold if island else QFont.Weight.Normal))
            text = island or pos["label"]
            p.drawText(QRectF(point.x() - 80, point.y() - 9, 160, 18), Qt.AlignmentFlag.AlignCenter, text)
        # exit labels last, outside the map edge in a box, so neither the border nor islands cover them
        p.setFont(QFont(theme.BODY_FONT, 10))
        metrics = p.fontMetrics()
        for mid, outward, text in labels:
            width, height = metrics.horizontalAdvance(text) + 16, metrics.height() + 8
            length = math.hypot(outward.x(), outward.y()) or 1.0
            normal = QPointF(outward.x() / length, outward.y() / length)
            # far enough out that the box's nearest corner clears the edge
            offset = abs(normal.x()) * width / 2 + abs(normal.y()) * height / 2 + 10
            box_centre = mid + normal * offset
            x = min(max(4.0, box_centre.x() - width / 2), self.width() - width - 4)
            y = min(max(4.0, box_centre.y() - height / 2), self.height() - height - 4)
            box = QRectF(x, y, width, height)
            p.setPen(QPen(QColor(theme.GOLD), 1))
            p.setBrush(QColor(theme.BG_DEEP))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor(theme.GOLD))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def _slot_at(self, position: QPointF) -> str | None:
        project, _ = self._projection()
        best, best_distance = None, 1e9
        for pos in self.positions:
            if not self._diamond(pos, project).containsPoint(position, Qt.FillRule.OddEvenFill):
                continue
            point = project(pos["x"], pos["y"])
            distance = math.hypot(position.x() - point.x(), position.y() - point.y())
            if distance < best_distance:  # overlapping diamonds: the nearest centre
                best, best_distance = pos["slot"], distance
        return best

    def wheelEvent(self, event) -> None:
        """Zoom at the pointer: the point under it stays where it is."""
        steps = event.angleDelta().y() / 120.0
        if not steps:
            event.ignore()
            return
        zoom = min(self.MAX_ZOOM, max(1.0, self.zoom * 1.25**steps))
        if zoom == self.zoom:
            event.accept()
            return
        at = event.position()
        centre = QPointF(self.width() / 2.0, self.height() / 2.0) + self.pan
        self.pan += (at - centre) * (1.0 - zoom / self.zoom)
        self.zoom = zoom
        if zoom == 1.0:
            self.pan = QPointF(0.0, 0.0)
        self.update()
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag is not None and not self._dragged:
            slot = self._slot_at(event.position())
            if slot:
                self.slotClicked.emit(slot)
        self._drag, self._dragged = None, False
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton and self.zoom > 1.0:
            moved = event.position() - self._drag
            if self._dragged or abs(moved.x()) + abs(moved.y()) > 4:
                self._dragged = True
                self.pan += moved
                self._drag = event.position()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                QToolTip.hideText()
                self.update()
                return
        slot = self._slot_at(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if slot else Qt.CursorShape.ArrowCursor)
        pos = next((p for p in self.positions if p["slot"] == slot), None)
        if pos:
            text = f"{pos['label']} · {pos['size']}" + (f"\n{self.assigned[slot]}" if slot in self.assigned else "")
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag, self._dragged = event.position(), False


# ---------------------------------------------------------------------- ship template dialog


def buff_text(ctx: AppContext, key: str, value: float) -> str:
    """One summed ship buff as the game words it: "Speed +15%", "Headwind penalty −70%"."""
    if key in ("headwind", "current", "cargoImpact"):
        text = fmt(value, 0)  # "−70%" of the penalty
    elif key == "tailwind":
        text = fmt(-value, 0, sign=True)  # -75 = the favourable wind works 75 % stronger
    else:
        text = fmt(value, 0, sign=True)
    return ctx.t(f"routes.buff.{key}", value=text)


class ShipTemplateDialog(QDialog):
    """Ship type, modules (up to the ship's module count) and captain of a ship template, with the resulting stats."""

    def __init__(self, ctx: AppContext, icons: Icons, template: ShipTemplate, parent: QWidget | None = None, plan: Plan | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.plan = plan or ctx.plan
        self.icons = icons
        self.template = template
        t = ctx.t
        self.setWindowTitle(t("routes.templateTitle"))
        self.setMinimumWidth(1200)  # the values, the wind rose and the river current rose side by side
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(template.name)
        form.addRow(t("routes.templateName"), self.name)
        self.ship = QComboBox()
        self.ship.setIconSize(QSize(28, 28))
        for ship in ctx.data.ships.get("ships", []):
            region = (
                "Egyptian" if "Egyptian" in ship["name"] else "Celtic" if "Celtic" in ship["name"] or "Albion" in ship["name"] else "Roman"
            )
            region_name = ctx.i18n.loca(ctx.data.region_by_id.get(region)) if region in ctx.data.region_by_id else region
            text = f"{ctx.i18n.loca(ship)} ({region_name})"
            if ship.get("captured"):  # a pirate's ship (several share a name): what tells them apart
                text += " · " + t("routes.captured", slots=ship.get("slots", 0))
            self.ship.addItem(icons.icon(ship.get("icon"), 28), text, ship["guid"])
        self.ship.setCurrentIndex(max(0, self.ship.findData(template.ship)))
        self.ship.currentIndexChanged.connect(self._ship_changed)
        form.addRow(t("routes.ship"), self.ship)
        layout.addLayout(form)
        self.modules_title = label("", "section")
        layout.addWidget(self.modules_title)
        self.modules_grid = QGridLayout()
        self.modules_grid.setColumnStretch(3, 1)
        layout.addLayout(self.modules_grid)
        self.module_spins: dict[int, QSpinBox] = {}
        self.module_limits: dict[int, int] = {}  # module -> how many of its kind the ship takes
        # the captains as cards like in the Item Inspector, A to Z in the language of the app: their effects are seen
        # before one is chosen; the tick in front of the icon picks one (none: no captain), the boost tick says whether
        # the boost condition is met
        self.boosted_value = template.boosted
        self.pools = item_pools(ctx, self)
        captain_head = QHBoxLayout()
        captain_head.addWidget(label(f"<b>{t('routes.captain')}</b>"))
        self.captain_chosen = label("", "dim")
        captain_head.addWidget(self.captain_chosen, 1)
        self.captain_search = QLineEdit()
        self.captain_search.setPlaceholderText(t("boost.searchItems"))
        self.captain_search.setClearButtonEnabled(True)
        self.captain_search.textChanged.connect(self._filter_captains)
        captain_head.addWidget(self.captain_search)
        layout.addLayout(captain_head)
        collate = sort_key(ctx.i18n.language)
        captains = sorted(ctx.data.ships.get("captains", []), key=lambda c: collate(ctx.i18n.loca(c)))
        body = QWidget()
        body.setObjectName("clear")
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        self.captain_cards: dict[int, ItemCard] = {}
        for captain in captains:
            chosen = captain["guid"] == template.captain
            card = ItemCard(
                ctx,
                captain["guid"],
                self.pools,
                use=chosen,
                boosted=(template.boosted if chosen else False) if captain["boostBuffs"] else None,
            )
            card.changed.connect(lambda c=card: self._captain_changed(c))
            column.addWidget(card)
            self.captain_cards[captain["guid"]] = card
        column.addStretch(1)
        self.captain_scroll = QScrollArea()
        self.captain_scroll.setWidgetResizable(True)
        self.captain_scroll.setWidget(body)
        self.captain_scroll.setMinimumHeight(300)
        layout.addWidget(self.captain_scroll, 1)
        self._show_chosen_captain()
        chosen_card = self.captain_card
        if chosen_card is not None:
            # the chosen captain at the top of the list
            QTimer.singleShot(0, lambda: self.captain_scroll.verticalScrollBar().setValue(chosen_card.y()))
        compare_row = QHBoxLayout()
        compare_row.addWidget(label(f"<b>{t('routes.statsTitle')}</b>"))
        compare_row.addStretch(1)
        compare_row.addWidget(label(t("routes.compareWith")))
        # what the values are compared with: the game values, this template as saved or another template of the fleet
        self.compare = QComboBox()
        self.compare.addItem(t("routes.statBase"), None)
        if any(x.id == template.id for x in self.plan.ship_templates):
            self.compare.addItem(t("routes.compareSaved"), SAVED)
        for other in self.plan.ship_templates:
            if other.id != template.id:
                self.compare.addItem(other.name, other.id)
        self.compare.currentIndexChanged.connect(self._update)
        compare_row.addWidget(self.compare)
        layout.addLayout(compare_row)
        values_row = QHBoxLayout()
        self.stats_grid = QGridLayout()
        self.stats_grid.setHorizontalSpacing(24)
        self.stats_grid.setVerticalSpacing(3)
        values_row.addLayout(self.stats_grid, 1)
        rose_column = QVBoxLayout()
        rose_column.addWidget(label(f"<b>{t('routes.windRose')}</b>"), 0, Qt.AlignmentFlag.AlignHCenter)
        self.wind_rose = WindRose()
        rose_column.addWidget(self.wind_rose, 0, Qt.AlignmentFlag.AlignHCenter)
        rose_column.addStretch(1)
        values_row.addLayout(rose_column)
        # the river current (Aegyptus): where the Nile ships are fast
        current_column = QVBoxLayout()
        current_column.addWidget(label(f"<b>{t('routes.currentRose')}</b>"), 0, Qt.AlignmentFlag.AlignHCenter)
        self.current_rose = CurrentRose()
        current_column.addWidget(self.current_rose, 0, Qt.AlignmentFlag.AlignHCenter)
        current_column.addStretch(1)
        values_row.addLayout(current_column)
        layout.addLayout(values_row)
        self.wind_rose_text = label("", "dim", wrap=True)
        layout.addWidget(self.wind_rose_text)
        self.current_rose_text = label("", "dim", wrap=True)
        layout.addWidget(self.current_rose_text)
        layout.addWidget(label(t("routes.statsHint"), "dim", wrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._initial_modules = list(template.modules)
        self._ship_changed()

    def _ship(self) -> dict[str, Any] | None:
        guid = self.ship.currentData()
        return next((s for s in self.ctx.data.ships.get("ships", []) if s["guid"] == guid), None)

    def _buff_text(self, buffs: list[int]) -> str:
        return self._format_buffs(self.ctx, buffs)

    @staticmethod
    def _format_buffs(ctx: AppContext, buffs: list[int]) -> str:
        total: dict[str, float] = {}
        for buff in buffs:
            for key, value in (ctx.data.ships.get("buffs", {}).get(str(buff)) or {}).items():
                total[key] = total.get(key, 0.0) + value
        return ", ".join(buff_text(ctx, key, value) for key, value in total.items())

    def _ship_changed(self) -> None:
        while self.modules_grid.count():
            item = self.modules_grid.takeAt(0)
            widget = item.widget() if item else None
            if widget:
                widget.setParent(None)
        self.module_spins = {}
        self.module_limits = {}
        ship = self._ship()
        if ship is None:
            return
        self.modules_title.setText(self.ctx.t("routes.modules", count=ship["maxModules"]))
        modules = self.ctx.data.ships.get("modules", {})
        row = 0
        for entry in ship["modules"].values():
            module = modules.get(str(entry["module"]))
            if not module:
                continue
            icon = QLabel()
            icon.setPixmap(self.icons.pixmap(module.get("icon"), 28))
            effects = self._buff_text(module["buffs"]) or self.ctx.t("routes.noTradeEffect")
            spin = QSpinBox()
            spin.setRange(0, int(entry["max"]))
            spin.setValue(min(int(entry["max"]), self._initial_modules.count(module["guid"])))
            spin.valueChanged.connect(self._update)
            self.modules_grid.addWidget(icon, row, 0)
            self.modules_grid.addWidget(label(self.ctx.i18n.loca(module)), row, 1)
            self.modules_grid.addWidget(spin, row, 2)
            self.modules_grid.addWidget(label(effects, "dim"), row, 3)
            self.module_spins[module["guid"]] = spin
            self.module_limits[module["guid"]] = int(entry["max"])
            row += 1
        if not row:
            self.modules_grid.addWidget(label(self.ctx.t("routes.noModules"), "dim"), 0, 0)
        if not self.name.text().strip():
            self.name.setText(self.ctx.i18n.loca(ship))
        self._update()

    def result_template(self) -> ShipTemplate:
        modules = [guid for guid, spin in self.module_spins.items() for _ in range(spin.value())]
        return ShipTemplate(
            name=self.name.text().strip() or self.ship.currentText(),
            ship=int(self.ship.currentData()),
            id=self.template.id,
            modules=modules,
            captain=self.captain_card.item if self.captain_card is not None else None,
            boosted=self.boosted_value,
        )

    def _update(self) -> None:
        ship = self._ship()
        if ship is None:
            return
        # no more modules than the ship's module count
        used = sum(spin.value() for spin in self.module_spins.values())
        for guid, spin in self.module_spins.items():
            spin.blockSignals(True)
            spin.setMaximum(min(self.module_limits[guid], spin.value() + max(0, ship["maxModules"] - used)))
            spin.blockSignals(False)
        self._fill_stats(ship)

    @property
    def captain_card(self) -> ItemCard | None:
        """The ticked captain's card, None for no captain."""
        return next((card for card in self.captain_cards.values() if card.used), None)

    def _captain_changed(self, card: ItemCard) -> None:
        """One captain per ship: ticking one unticks the others; its boost tick decides the boost."""
        if card.used:
            for other in self.captain_cards.values():
                if other is not card and other.used:
                    other.set_state(use=False, boosted=False)
        chosen = self.captain_card
        self.boosted_value = chosen.boosted if chosen is not None else False
        self._show_chosen_captain()
        ship = self._ship()
        if ship is not None:
            self._fill_stats(ship)

    def _show_chosen_captain(self) -> None:
        chosen = self.captain_card
        self.captain_chosen.setText(chosen.name if chosen is not None else self.ctx.t("routes.noCaptain"))

    def _filter_captains(self, text: str) -> None:
        for card in self.captain_cards.values():
            card.setHidden(not card.matches(text.strip()))

    def _reference(self, ship: dict[str, Any]) -> tuple[ShipTemplate, Plan | None, str]:
        """What the template is compared with: the bare ship (game values), the template as saved or another one."""
        t = self.ctx.t
        choice = self.compare.currentData()
        if choice == SAVED:
            return self.template, self.plan, t("routes.compareSaved")
        other = next((x for x in self.plan.ship_templates if x.id == choice), None)
        if other is not None:
            return other, self.plan, other.name
        return ShipTemplate("", ship["guid"]), None, t("routes.statBase")

    def _fill_stats(self, ship: dict[str, Any]) -> None:
        """The reference (game values, the saved template or another template) next to the template with its modules,
        captain and the plan's effects; better values green, worse red."""
        t = self.ctx.t
        template = self.result_template()
        reference, reference_plan, title = self._reference(ship)
        found = stat_rows(self.ctx, reference, reference_plan, template, self.plan)
        if found is None:
            return
        rows, base, stats = found
        self.wind_rose.set_values(stats, base.tail_angle)
        self.current_rose.set_values(stats)
        self.current_rose_text.setText(
            t(
                "routes.currentRoseTip",
                along=fmt(stats.along_factor, 2),
                against=fmt(stats.against_factor, 2),
                baseAgainst=fmt(base.against_factor, 2),
            )
        )
        self.wind_rose_text.setText(
            t(
                "routes.windRoseTip",
                angle=fmt(stats.tail_angle, 0),
                good=fmt(stats.good_factor, 2),
                bad=fmt(stats.bad_factor, 2),
                head=fmt(stats.headwind_angle, 0),
                average=fmt(stats.average_wind_factor, 2),
            )
        )
        show_stat_rows(self.stats_grid, rows, title, t("routes.statTemplate"))


SAVED = "\0saved"  # the compare choice "this template as saved"


def transfer_pairs(ctx: AppContext) -> list[tuple[str, str, float]]:
    """The transfers between the provinces of the game, each pair once: names and the game's duration (seconds at the
    reference speed)."""
    return [(a, b, seconds) for _, _, a, b, seconds in transfer_regions(ctx)]


def transfer_regions(ctx: AppContext) -> list[tuple[str, str, str, str, float]]:
    """``transfer_pairs`` with the region ids in front: (region a, region b, name a, name b, seconds)."""
    data = ctx.data
    transfers = data.ships.get("transfers") or {}
    sessions = data.playable_sessions()
    pairs = []
    for i, a in enumerate(sessions):
        for b in sessions[i + 1 :]:
            entry = (transfers.get(str(a["guid"])) or {}).get(str(b["guid"]))
            if not entry or a.get("regionId") == b.get("regionId"):
                continue
            names = [ctx.i18n.loca(data.region_by_id.get(x.get("regionId") or ""), x.get("regionId") or "?") for x in (a, b)]
            pairs.append((a.get("regionId") or "", b.get("regionId") or "", names[0], names[1], float(entry["seconds"])))
    return pairs


class PictureHeader(QHeaderView):
    """A horizontal header whose sections can show pictures instead of text: a province transfer column shows the
    icons of its two regions with a dash between them (the full title is the tooltip)."""

    PICTURE = 22  # icon size
    GAP = 16  # room for the dash between two icons

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.pictures: dict[int, list[QPixmap]] = {}

    def _width(self, pictures: list[QPixmap]) -> int:
        return len(pictures) * self.PICTURE + (len(pictures) - 1) * self.GAP

    def sectionSizeFromContents(self, logicalIndex: int) -> QSize:
        size = super().sectionSizeFromContents(logicalIndex)
        pictures = self.pictures.get(logicalIndex)
        if pictures:
            size.setWidth(max(size.width(), self._width(pictures) + 16))
        return size

    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        painter.save()
        super().paintSection(painter, rect, logicalIndex)
        painter.restore()
        pictures = self.pictures.get(logicalIndex)
        if not pictures:
            return
        x = rect.center().x() - self._width(pictures) // 2
        y = rect.center().y() - self.PICTURE // 2
        painter.save()
        painter.setPen(QColor(theme.GOLD_SOFT))
        for index, picture in enumerate(pictures):
            painter.drawPixmap(QRect(x, y, self.PICTURE, self.PICTURE), picture)
            x += self.PICTURE
            if index < len(pictures) - 1:
                painter.drawText(QRect(x, y, self.GAP, self.PICTURE), Qt.AlignmentFlag.AlignCenter, "–")
                x += self.GAP
        painter.restore()


StatRow = tuple[str, str, str, float, str, str]  # name, reference value, value, > 0 better / < 0 worse, their calculations


def _plus(value: float, decimals: int) -> str:
    """A summand of a formula: always with its sign (+0 when there is no buff)."""
    text = fmt(value, decimals, sign=True)
    return text if text[:1] in "+-−" else "+" + text


# per tooltip the ship buffs that go into its value
TIP_BUFFS = {
    "speed": ("speed",),
    "full": ("speed", "tailwind", "headwind", "windAngle", "cargoImpact"),
    "cargo": ("slots",),
    "wind": ("speed", "tailwind", "headwind", "windAngle"),
    "side": ("speed", "windAngle"),
    "river": ("speed", "current"),
    "angle": ("windAngle",),
    "loading": ("loading",),
    "transfer": ("transfer",),
    "transfer:": ("speed", "transfer"),
}


def buff_source_lines(ctx: AppContext, plan: Plan | None, template: ShipTemplate, keys: tuple[str, ...]) -> str:
    """The buffs among ``keys`` per source - module, captain (★ boosted), discovery, patron, island or empire effect, or
    one switched on - as tooltip lines; "" without such a buff."""
    data = ctx.data
    t = ctx.t
    table = data.ships.get("buffs") or {}
    modules = data.ships.get("modules") or {}
    effects = data.ships.get("effects") or {}
    lines: list[str] = []
    for kind, guid, buffs in ship_buff_sources(data, plan or Plan(), template):
        total: dict[str, float] = {}
        for buff in buffs:
            for key, value in (table.get(str(buff)) or {}).items():
                if key in keys:
                    total[key] = total.get(key, 0.0) + value
        if not any(total.values()):
            continue
        if kind == "module":
            name = ctx.i18n.loca(modules.get(str(guid)), str(guid))
        elif kind == "captain":
            captain = next((c for c in data.ships.get("captains", []) if c["guid"] == guid), None)
            name = ctx.i18n.loca(captain, str(guid)) + (" ★" if template.boosted else "")
        elif kind == "tech":
            name = f"{ctx.i18n.loca(data.techs.get(guid), str(guid))} ({t('routes.source.tech')})"
        else:
            effect = effects.get(str(guid)) or {}
            effect_name = ctx.i18n.loca(effect["loca"]) if effect.get("loca") else str(effect.get("name") or guid)
            name = f"{effect_name.replace(chr(10), ' ')} ({t(f'routes.source.{kind}')})"
        values = ", ".join(buff_text(ctx, key, value) for key, value in total.items() if value)
        lines.append(f"• {html.escape(name)}: {values}")
    return (f"<br><i>{t('routes.calcBuffs')}</i><br>" + "<br>".join(lines)) if lines else ""


def calculation_tips(ctx: AppContext, stats: ShipStats, template: ShipTemplate, plan: Plan | None = None) -> dict[str, str]:
    """How each value of a ship template comes about, with its numbers (tooltips): "base", "speed", "full", "cargo",
    "wind", "side", "river", "angle", "loading", "transfer" and per province transfer "transfer:<a>|<b>". Below the
    calculation: the buffs in the value and where they come from (``plan``: its discoveries and effects)."""
    t = ctx.t
    ship = stats.ship
    base, bonus = stats.base_speed, stats.bonus
    speed_buffs = _plus(bonus * 100, 0) + "%"
    astern, ahead = stats.speed_at(stats.good_factor), stats.speed_at(stats.bad_factor)
    down, up = base * stats.along_speed, base * stats.against_speed
    side = stats.wind_factor(90.0)
    transfer_buffs = stats.buffs.get("transfer", 0.0)
    loading = float(ship.get("loadingFactor", 1.0))
    full = stats.average_speed * stats.cargo_full
    tips = {
        "base": t("routes.calcBase", ship=ctx.i18n.loca(ship), value=fmt(base, 2)),
        "speed": t("routes.calcSpeed", base=fmt(base, 2), buffs=speed_buffs, value=fmt(stats.speed, 2)),
        "full": t("routes.calcFull", average=fmt(stats.average_speed, 2), factor=fmt(stats.cargo_full, 2), value=fmt(full, 2)),
        "cargo": t(
            "routes.calcCargo",
            slots=int(ship["slots"]),
            extra=f"{int(stats.buffs.get('slots', 0.0)):+d}",
            modules=len(template.modules),
            free=stats.slots,
            stack=fmt(stats.stack, 0),
            value=fmt(stats.capacity, 0),
        ),
        "wind": t(
            "routes.calcWind",
            base=fmt(base, 2),
            good=fmt(stats.good_factor, 2),
            bad=fmt(stats.bad_factor, 2),
            buffs=_plus(bonus, 2),
            astern=fmt(astern, 2),
            ahead=fmt(ahead, 2),
            time=fmt(stats.sea_time_factor, 3),
            average=fmt(stats.average_speed, 2),
        ),
        "side": t("routes.calcSide", base=fmt(base, 2), factor=fmt(side, 2), buffs=_plus(bonus, 2), value=fmt(stats.speed_at(side), 2)),
        "river": t(
            "routes.calcRiver",
            base=fmt(base, 2),
            along=fmt(stats.along_factor, 2),
            against=fmt(stats.against_factor, 2),
            buffs=_plus(bonus, 2),
            down=fmt(down, 2),
            up=fmt(up, 2),
        ),
        "angle": t(
            "routes.calcWindAngle",
            ship=fmt(float(ship["wind"].get("angle", 90.0)), 0),
            buffs=_plus(stats.buffs.get("windAngle", 0.0), 0),
            value=fmt(stats.wind_angle, 0),
        ),
        "loading": t(
            "routes.calcLoading",
            factor=fmt(loading * 100, 0),
            buffs=_plus(stats.buffs.get("loading", 0.0), 0),
            value=fmt(stats.loading * 100, 0),
        ),
        "transfer": t("routes.calcTransfer", buffs=_plus(transfer_buffs, 0), value=fmt(stats.transfer * 100, 0)),
    }
    reference = transfer_reference(ctx.data)
    favourable = float(ship["wind"]["favorable"])
    for a, b, seconds in transfer_pairs(ctx):
        tips[f"transfer:{a}|{b}"] = t(
            "routes.calcTransferTime",
            a=a,
            b=b,
            game=duration(seconds),
            reference=fmt(reference, 3),
            base=fmt(base, 2),
            favourable=fmt(favourable, 2),
            buffs=_plus(bonus, 2),
            transfer=_plus(transfer_buffs / 100, 2),
            world=fmt(stats.world_speed, 3),
            value=duration(stats.transfer_seconds(seconds, reference)),
        )
    for key in tips:
        buff_keys = TIP_BUFFS.get("transfer:" if key.startswith("transfer:") else key)
        if buff_keys:
            tips[key] += buff_source_lines(ctx, plan, template, buff_keys)
    return tips


def stat_rows(
    ctx: AppContext, reference: ShipTemplate, reference_plan: Plan | None, template: ShipTemplate, plan: Plan
) -> tuple[list[StatRow], ShipStats, ShipStats] | None:
    """The values of a ship template against a reference template (the bare ship: ``reference_plan`` None, the game
    values without any effect): speeds, wind, cargo, loading, transfer times, upkeep and build costs."""
    t = ctx.t
    data = ctx.data
    stats = ship_stats(data, plan, template)
    base = ship_stats(data, reference_plan or Plan(), reference)
    ship = next((s for s in data.ships.get("ships", []) if s["guid"] == template.ship), None)
    other = next((s for s in data.ships.get("ships", []) if s["guid"] == reference.ship), None)
    if stats is None or base is None or ship is None or other is None:
        return None
    rows: list[StatRow] = []
    base_tips, tips = calculation_tips(ctx, base, reference, reference_plan), calculation_tips(ctx, stats, template, plan)

    def add(name: str, a: float, b: float, text=lambda v: fmt(v, 2), higher_better: bool = True, tip: str = "") -> None:
        diff = 0.0 if abs(a - b) < 1e-6 else (b - a) * (1 if higher_better else -1)
        rows.append((name, text(a), text(b), diff, base_tips.get(tip, ""), tips.get(tip, "")))

    add(t("routes.statSpeed"), base.speed, stats.speed, tip="speed")
    add(t("routes.statTailwind"), base.speed_at(base.good_factor), stats.speed_at(stats.good_factor), tip="wind")
    add(t("routes.statSidewind"), base.speed_at(base.wind_factor(90.0)), stats.speed_at(stats.wind_factor(90.0)), tip="side")
    add(t("routes.statHeadwind"), base.speed_at(base.bad_factor), stats.speed_at(stats.bad_factor), tip="wind")
    add(t("routes.statAverage"), base.average_speed, stats.average_speed, tip="wind")
    add(t("routes.statFull"), base.average_speed * base.cargo_full, stats.average_speed * stats.cargo_full, tip="full")
    if "Egyptian" in data.region_by_id and (ship["current"]["affected"] or other["current"]["affected"]):
        add(t("routes.statDownstream"), base.speed_at(base.along_factor), stats.speed_at(stats.along_factor), tip="river")
        add(t("routes.statUpstream"), base.speed_at(base.against_factor), stats.speed_at(stats.against_factor), tip="river")
    add(t("routes.statWindAngle"), base.wind_angle, stats.wind_angle, lambda v: f"{fmt(v, 0)}°", tip="angle")
    add(t("routes.statCargo"), base.capacity, stats.capacity, lambda v: f"{fmt(v, 0)} t", tip="cargo")
    add(t("routes.statLoading"), base.loading * 100, stats.loading * 100, lambda v: f"{fmt(v, 0)}%", tip="loading")
    # transfer times between the provinces of the game (each pair once)
    reference_speed = transfer_reference(data)
    for a, b, seconds in transfer_pairs(ctx):
        add(
            t("routes.statTransfer", a=a, b=b),
            base.transfer_seconds(seconds, reference_speed),
            stats.transfer_seconds(seconds, reference_speed),
            duration,
            higher_better=False,
            tip=f"transfer:{a}|{b}",
        )
    # running costs
    own, own_costs = template_upkeep(data, reference, reference_plan)
    total, costs = template_upkeep(data, template, plan)
    for product in sorted(set(own) | set(total), key=lambda g: (not data.is_workforce(g), g)):
        name = ctx.i18n.loca(data.asset(product), str(product))
        add(t("routes.statUpkeep", name=name), own.get(product, 0.0), total.get(product, 0.0), lambda v: fmt(v, 0), higher_better=False)

    def cost_text(values: dict[int, float]) -> str:
        return "&nbsp; ".join(f"{icon_html(data.icon_of(g), 16)}&nbsp;{fmt(v, 0)}" for g, v in values.items()) or "–"

    rows.append((t("routes.statCost"), cost_text(own_costs), cost_text(costs), 0.0, "", ""))
    return rows, base, stats


def show_stat_rows(grid: QGridLayout, rows: list[StatRow], reference: str, current: str) -> None:
    """The rows of ``stat_rows`` in a grid: name, reference value, value (better green, worse red)."""
    while grid.count():
        item = grid.takeAt(0)
        widget = item.widget() if item else None
        if widget:
            widget.setParent(None)
    for column, title in enumerate(("", reference, current)):
        grid.addWidget(label(f"<b>{html.escape(title)}</b>" if title else ""), 0, column)
    for row, (name, a, b, diff, tip_a, tip_b) in enumerate(rows, start=1):
        value = label(b)
        if diff:
            value.setStyleSheet(f"color: {theme.GREEN if diff > 0 else theme.RED};")
        value.setToolTip(tip_b)  # the calculation behind the value
        name_label = label(name, "dim")
        name_label.setMinimumWidth(name_label.sizeHint().width())
        reference_value = label(a)
        reference_value.setToolTip(tip_a)
        grid.addWidget(name_label, row, 0)
        grid.addWidget(reference_value, row, 1)
        grid.addWidget(value, row, 2)
    grid.setColumnStretch(3, 1)


class ShipCompareDialog(QDialog):
    """Two ship templates of the fleet side by side, each with its modules, captain and the plan's effects."""

    def __init__(self, ctx: AppContext, plan: Plan, first: ShipTemplate | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.plan = plan
        t = ctx.t
        self.setWindowTitle(t("routes.compareTitle"))
        self.setMinimumWidth(720)
        layout = QVBoxLayout(self)
        self.grid = QGridLayout()  # before the choices, whose signals fill it
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(3)
        choose = QHBoxLayout()
        self.left, self.right = QComboBox(), QComboBox()
        for combo in (self.left, self.right):
            for template in plan.ship_templates:
                combo.addItem(template.name, template.id)
            combo.currentIndexChanged.connect(self._fill)
        start = plan.ship_templates.index(first) if first in plan.ship_templates else 0
        self.left.setCurrentIndex(start)
        self.right.setCurrentIndex((start + 1) % max(1, len(plan.ship_templates)))
        choose.addWidget(self.left, 1)
        choose.addWidget(label("↔"))
        choose.addWidget(self.right, 1)
        layout.addLayout(choose)
        layout.addLayout(self.grid)
        layout.addWidget(label(t("routes.compareHint"), "dim", wrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._fill()

    def _template(self, combo: QComboBox) -> ShipTemplate | None:
        return next((x for x in self.plan.ship_templates if x.id == combo.currentData()), None)

    def _fill(self) -> None:
        left, right = self._template(self.left), self._template(self.right)
        if left is None or right is None:
            return
        found = stat_rows(self.ctx, left, self.plan, right, self.plan)
        if found is not None:
            show_stat_rows(self.grid, found[0], left.name, right.name)


# ---------------------------------------------------------------------- fleet page


def upkeep_text(ctx: AppContext, upkeep: dict[int, float]) -> str:
    """Upkeep as text: "50 Denarii, 7 Libertus Workforce"."""
    return ", ".join(f"{fmt(v, 0)} {ctx.i18n.loca(ctx.data.asset(g), str(g))}" for g, v in upkeep.items())


NAME_WIDTH = 150  # the widest template name column of the fleet overview; longer names wrap


class FleetPage(QWidget):
    """Ship templates (ship, modules, captain) with their values, and the effects reaching all ships. Works on the
    plan ``plan()`` returns and reports changes through ``changed()`` - the trade routes use the plan's fleet, the
    Workshop a sandbox that does not touch the calculator. Every calculated value shows its calculation as tooltip."""

    # name, ship, modules, captain, base speed, speed, fully loaded, cargo, wind, river, transfer speed; then one column
    # per province transfer and the upkeep last
    FIXED_COLUMNS = 11

    def __init__(self, ctx: AppContext, icons: Icons, plan: Callable[[], Plan], changed: Callable[[], None]):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.plan = plan
        self.changed = changed
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        buttons = QHBoxLayout()
        self.new_button, self.edit_button, self.copy_button, self.delete_button = (QPushButton() for _ in range(4))
        self.compare_button = QPushButton()
        self.new_button.clicked.connect(self._new_template)
        self.edit_button.clicked.connect(self._edit_template)
        self.copy_button.clicked.connect(self._copy_template)
        self.delete_button.clicked.connect(self._delete_template)
        self.compare_button.clicked.connect(self._compare_templates)
        for button in (self.new_button, self.edit_button, self.copy_button, self.delete_button, self.compare_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        buttons.addStretch(1)
        root.addLayout(buttons)
        self.pairs = transfer_pairs(ctx)  # one column per province transfer
        self.fleet = _table(self.FIXED_COLUMNS + len(self.pairs) + 1)
        # the transfer columns show the regions' icons
        self.header = PictureHeader()
        self.fleet.setHorizontalHeader(self.header)
        self.header.setHighlightSections(False)
        self.header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fleet.cellDoubleClicked.connect(lambda *_: self._edit_template())
        root.addWidget(self.fleet, 1)
        self.fleet_hint = label("", "dim", wrap=True)
        root.addWidget(self.fleet_hint)
        # effects on every ship: the plan's own (discoveries, dominant patron, ...) and switchable ones
        self.effects_title = label("", "section")
        root.addWidget(self.effects_title)
        self.auto_effects = label("", wrap=True)
        root.addWidget(self.auto_effects)
        self.optional_title = label("", "dim", wrap=True)
        root.addWidget(self.optional_title)
        self.optional_grid = QGridLayout()
        root.addLayout(self.optional_grid)
        self.optional_boxes: dict[int, QCheckBox] = {}

    def retranslate(self) -> None:
        t = self.ctx.t
        self.effects_title.setText(t("routes.shipEffects"))
        self.optional_title.setText(t("routes.shipEffectsOptional"))
        self.new_button.setText(t("routes.newTemplate"))
        self.edit_button.setText(t("routes.editTemplate"))
        self.copy_button.setText(t("routes.copyTemplate"))
        self.delete_button.setText(t("routes.deleteTemplate"))
        self.compare_button.setText(t("routes.compareTemplates"))
        self.compare_button.setToolTip(t("routes.compareTemplatesTip"))
        self.pairs = transfer_pairs(self.ctx)
        labels = [
            t("routes.templateName"),
            t("routes.ship"),
            t("routes.modulesShort"),
            t("routes.captain"),
            t("routes.baseSpeed"),
            t("routes.speed"),
            t("routes.fullSpeed"),
            t("routes.capacity"),
            t("routes.windSpeed"),
            t("routes.riverSpeed"),
            t("routes.transferSpeed"),
            *(t("routes.statTransfer", a=a, b=b) for a, b, _ in self.pairs),
            t("routes.upkeep"),
        ]
        self.fleet.setColumnCount(len(labels))
        titles = [two_lines(text) for text in labels]  # narrower columns
        # the river's title: what it is, then "downstream – upstream" on a line of its own
        titles[9] = re.sub(r"([:：])\s*", r"\1\n", labels[9], count=1)
        self.header.pictures = {}
        for index, (region_a, region_b, _, _, _) in enumerate(transfer_regions(self.ctx)):
            column = self.FIXED_COLUMNS + index
            titles[column] = ""
            regions = (self.ctx.data.region_by_id.get(region_a) or {}, self.ctx.data.region_by_id.get(region_b) or {})
            self.header.pictures[column] = [self.icons.pixmap(r.get("icon"), PictureHeader.PICTURE) for r in regions]
        self.fleet.setHorizontalHeaderLabels(titles)
        for column, text in enumerate(labels):
            header = self.fleet.horizontalHeaderItem(column)
            if header is not None and not titles[column]:
                header.setToolTip(text)  # the transfer's regions by name
        self.fleet_hint.setText(t("routes.fleetHint"))
        river = self.fleet.horizontalHeaderItem(9)
        if river is not None:
            river.setToolTip(t("routes.riverSpeedTip"))

    def fill(self) -> None:
        t = self.ctx.t
        table = self.fleet
        templates = self.plan().ship_templates
        table.setRowCount(len(templates))
        modules = self.ctx.data.ships.get("modules", {})
        captains = {c["guid"]: c for c in self.ctx.data.ships.get("captains", [])}
        for row, template in enumerate(templates):
            ship = next((s for s in self.ctx.data.ships.get("ships", []) if s["guid"] == template.ship), None)
            stats = ship_stats(self.ctx.data, self.plan(), template)
            name = _item(template.name)
            name.setData(Qt.ItemDataRole.UserRole, template.id)
            table.setItem(row, 0, name)
            # the ship as its icon, its name in the tooltip (the template's name usually says it)
            ship_cell = _item("" if ship else "?", self.icons.icon(ship.get("icon") if ship else None, 28))
            ship_cell.setToolTip(self.ctx.i18n.loca(ship) if ship else "")
            table.setItem(row, 1, ship_cell)
            # modules as their icons with the count (names in the tooltip): narrow enough for the window
            counts: dict[int, int] = {}
            for guid in template.modules:
                counts[guid] = counts.get(guid, 0) + 1
            parts, names = [], []
            for guid, count in counts.items():
                module = modules.get(str(guid)) or {}
                parts.append(f"{count}×{icon_html(self.ctx.data.icon_path(module.get('icon')), 20)}")
                names.append(f"{count}× {self.ctx.i18n.loca(module, str(guid))}")
            cell = label("&nbsp;".join(parts) or "–")
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.setToolTip("<br>".join(names))
            table.setCellWidget(row, 2, cell)
            captain = captains.get(template.captain or -1)
            # the captain's name up to its title ("Shuemsaf"), a gold star when boosted; all of it in the tooltip
            captain_text = self.ctx.i18n.loca(captain).split(",")[0] if captain else "–"
            # (the game's font has no star; Segoe UI Symbol has)
            star = f" <span style='color:{theme.GOLD}; font-family: \"Segoe UI Symbol\"'>★</span>" if captain and template.boosted else ""
            cell = label(
                f"{icon_html(self.ctx.data.icon_path(captain.get('icon')), 20)}&nbsp;{html.escape(captain_text)}{star}" if captain else "–"
            )
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if captain:
                buffs = captain["boostBuffs"] if template.boosted and captain["boostBuffs"] else captain["buffs"]
                boosted = f" ({t('routes.boosted')})" if template.boosted else ""
                cell.setToolTip(
                    f"{html.escape(self.ctx.i18n.loca(captain))}{boosted}<br>{ShipTemplateDialog._format_buffs(self.ctx, buffs)}"
                )
            table.setCellWidget(row, 3, cell)
            if stats and ship:
                for column, (text, tip) in enumerate(self.values(ship, stats, template), start=4):
                    cell = _item(text)
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    cell.setToolTip(tip)
                    table.setItem(row, column, cell)
                upkeep, _ = template_upkeep(self.ctx.data, template, self.plan())
                data = self.ctx.data
                cell = label("&nbsp; ".join(f"{icon_html(data.icon_of(g), 18)}&nbsp;{fmt(v, 0)}" for g, v in upkeep.items()) or "–")
                cell.setToolTip(upkeep_text(self.ctx, upkeep))
                table.setCellWidget(row, table.columnCount() - 1, cell)
        table.resizeColumnsToContents()
        for column in (2, 3, table.columnCount() - 1):  # rich text cells: as wide as their contents
            widths = [w.sizeHint().width() for r in range(table.rowCount()) if (w := table.cellWidget(r, column)) is not None]
            if widths:
                table.setColumnWidth(column, max(table.columnWidth(column), max(widths) + 12))
        # long template names wrap onto a second line, so the table fits the window without scrolling sideways
        table.setWordWrap(True)
        table.setColumnWidth(0, min(table.columnWidth(0), NAME_WIDTH))
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        for button in (self.edit_button, self.copy_button, self.delete_button):
            button.setEnabled(bool(templates))
        self._fill_effects()

    def values(self, ship: dict[str, Any], stats: ShipStats, template: ShipTemplate) -> list[tuple[str, str]]:
        """The calculated values of a template, each with its calculation: base speed, speed, fully loaded, cargo,
        wind, river, transfer speed and the time of every province transfer."""
        tips = calculation_tips(self.ctx, stats, template, self.plan())
        base = stats.base_speed
        astern, ahead = stats.speed_at(stats.good_factor), stats.speed_at(stats.bad_factor)
        values = [
            (fmt(base, 2), tips["base"]),
            (fmt(stats.speed, 2), tips["speed"]),
            (fmt(stats.average_speed * stats.cargo_full, 2), tips["full"]),
            (f"{stats.slots} × {fmt(stats.stack, 0)} t", tips["cargo"]),
            (f"{fmt(stats.average_speed, 2)}\n({fmt(astern, 2)} – {fmt(ahead, 2)})", tips["wind"]),  # two lines: narrower
            # the Nile channels of Aegyptus: the current instead of the wind (Nile ships are fast there)
            (f"{fmt(base * stats.along_speed, 2)} – {fmt(base * stats.against_speed, 2)}", tips["river"]),
            (fmt(stats.transfer * 100, 0) + "%", tips["transfer"]),
        ]
        reference = transfer_reference(self.ctx.data)
        for a, b, seconds in self.pairs:
            values.append((duration(stats.transfer_seconds(seconds, reference)), tips[f"transfer:{a}|{b}"]))
        return values

    def _effect_text(self, effect: dict[str, Any]) -> str:
        """Name and trade values of a ship effect."""
        buffs = self.ctx.data.ships.get("buffs") or {}
        values = ShipTemplateDialog._format_buffs(self.ctx, [b for b in effect["buffs"] if str(b) in buffs])
        name = self.ctx.i18n.loca(effect["loca"]).replace("\n", " ") if effect.get("loca") else effect["name"]
        return f"<b>{name}</b>: {values}" if values else f"<b>{name}</b>"

    def _fill_effects(self) -> None:
        t = self.ctx.t
        plan = self.plan()
        effects = self.ctx.data.ships.get("effects") or {}
        lines: list[str] = []
        for effect, source in automatic_effects(self.ctx.data, plan).items():
            entry = effects.get(str(effect))
            if entry and entry["targets"]:
                lines.append(f"{self._effect_text(entry)} <i>({t(f'routes.source.{source}')})</i>")
        self.auto_effects.setText("<br>".join(lines) or t("routes.noShipEffects"))
        while self.optional_grid.count():
            item = self.optional_grid.takeAt(0)
            widget = item.widget() if item else None
            if widget:
                widget.setParent(None)
        self.optional_boxes = {}
        for index, effect in enumerate(optional_ship_effects(self.ctx.data)):
            # plain text: a check box cannot show rich text
            box = QCheckBox(re.sub(r"<[^>]+>", "", self._effect_text(effect)))
            box.setChecked(effect["guid"] in plan.ship_effects)
            box.toggled.connect(lambda on, g=effect["guid"]: self._toggle_effect(g, on))
            if effect.get("description"):
                box.setToolTip(self.ctx.i18n.loca(effect["description"]))
            self.optional_grid.addWidget(box, index // 2, index % 2)
            self.optional_boxes[effect["guid"]] = box

    def _toggle_effect(self, effect: int, on: bool) -> None:
        effects = self.plan().ship_effects
        if on and effect not in effects:
            effects.append(effect)
        elif not on and effect in effects:
            effects.remove(effect)
        self.changed()

    def _selected_template(self) -> ShipTemplate | None:
        row = self.fleet.currentRow()
        if row < 0 or row >= len(self.plan().ship_templates):
            return None
        return self.plan().ship_templates[row]

    def _new_template(self) -> None:
        ships = self.ctx.data.ships.get("ships", [])
        if not ships:
            return
        default = next((s for s in ships if s["name"] == "Roman ModularShip Trireme"), ships[0])
        template = ShipTemplate(name="", ship=default["guid"])
        dialog = ShipTemplateDialog(self.ctx, self.icons, template, self, self.plan())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.plan().ship_templates.append(dialog.result_template())
            self.changed()

    def _edit_template(self) -> None:
        template = self._selected_template()
        if template is None:
            return
        dialog = ShipTemplateDialog(self.ctx, self.icons, template, self, self.plan())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            index = self.plan().ship_templates.index(template)
            self.plan().ship_templates[index] = dialog.result_template()
            self.changed()

    def _copy_template(self) -> None:
        template = self._selected_template()
        if template is None:
            return
        copy = ShipTemplate(
            name=f"{template.name} (2)",
            ship=template.ship,
            modules=list(template.modules),
            captain=template.captain,
            boosted=template.boosted,
        )
        self.plan().ship_templates.append(copy)
        self.changed()

    def _compare_templates(self) -> None:
        plan = self.plan()
        if len(plan.ship_templates) < 2:
            QMessageBox.information(self, self.ctx.t("routes.compareTitle"), self.ctx.t("routes.compareNeedsTwo"))
            return
        ShipCompareDialog(self.ctx, plan, self._selected_template(), self).exec()

    def _delete_template(self) -> None:
        template = self._selected_template()
        if template is None:
            return
        self.plan().ship_templates.remove(template)
        for settings in self.plan().routes.values():
            if settings.template == template.id:
                settings.template = None
        self.changed()


# ---------------------------------------------------------------------- the view


LARGE_MAP_SHARE = 0.9  # of the screen


class TradeRoutesView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self._filling = False
        self._dirty = True
        self.island_filter: str | None = None  # calculator: only the routes of the selected island
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.strip = TabStrip(["", "", "", ""], "subTab", stretch=False)
        layout.addWidget(self.strip)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.stack.addWidget(self._routes_page())
        self.fleet_page = FleetPage(ctx, icons, lambda: self.ctx.plan, self.ctx.plan_modified)
        self.stack.addWidget(self.fleet_page)
        self.stack.addWidget(self._harbours_page())
        self.stack.addWidget(self._map_page())
        self.strip.currentChanged.connect(self._page_changed)
        # plan changes come in bursts (a spin box, an import): one fill after they settle, like the calculator's
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(120)
        self._refresh_timer.timeout.connect(self._refresh_if_dirty)
        ctx.planChanged.connect(self._plan_changed)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ pages

    def _routes_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        controls = QHBoxLayout()
        # Planned: the routes the plan's suppliers need, per island pair; In game: the savegame's routes as they are
        self.view_strip = TabStrip(["", ""], "subTab", stretch=False)
        self.view_strip.set_current(1 if self.ctx.settings.get("routes_view") == "game" else 0)
        self.view_strip.currentChanged.connect(self._view_changed)
        controls.addWidget(self.view_strip)
        controls.addSpacing(16)
        self.detour = QDoubleSpinBox()
        self.detour.setRange(100, 300)
        self.detour.setSuffix(" %")
        self.detour.setDecimals(0)
        self.detour_label = label("")
        controls.addWidget(self.detour_label)
        controls.addWidget(self.detour)
        controls.addStretch(1)
        self.hopping = QPushButton()
        self.hopping.clicked.connect(self._island_hopping)
        controls.addWidget(self.hopping)
        self.detour.valueChanged.connect(self._settings_changed)
        outer.addLayout(controls)
        self.view_stack = QStackedWidget()
        outer.addWidget(self.view_stack, 1)
        planned = QWidget()
        root = QVBoxLayout(planned)
        root.setContentsMargins(0, 0, 0, 0)
        self.view_stack.addWidget(planned)
        from paxplanner.ui.game_routes_view import GameRoutesView

        self.game_view = GameRoutesView(self.ctx, self.icons)
        self.view_stack.addWidget(self.game_view)
        self.summary = label("", "subtitle", wrap=True)
        root.addWidget(self.summary)
        self.routes = _table(_ROUTE_COLUMNS)
        self.routes.setIconSize(QSize(22, 22))
        self.routes.viewport().installEventFilter(self)
        root.addWidget(self.routes, 1)
        self.notes = label("", "dim", wrap=True)
        root.addWidget(self.notes)
        # what the ships of all routes cost: per ship template and in total
        # one line with the totals; the table per ship template only on demand (the routes keep the room)
        costs_row = QHBoxLayout()
        self.costs_title = label("")
        costs_row.addWidget(self.costs_title)
        self.costs_total = label("")
        costs_row.addWidget(self.costs_total, 1)
        self.costs_toggle = QCheckBox()
        self.costs_toggle.setChecked(bool(self.ctx.settings.get("route_costs_open")))
        self.costs_toggle.toggled.connect(self._costs_toggled)
        costs_row.addWidget(self.costs_toggle)
        root.addLayout(costs_row)
        self.costs = _table(6)
        root.addWidget(self.costs)
        self.view_stack.setCurrentIndex(self.view_strip.current())
        return page

    def _game_view_shown(self) -> bool:
        return self.view_stack.currentIndex() == 1

    def _view_changed(self, index: int) -> None:
        self.ctx.settings["routes_view"] = "game" if index == 1 else "planned"
        self.ctx.save_settings()
        self.view_stack.setCurrentIndex(index)
        for widget in (self.hopping, self.detour_label, self.detour):  # planning tools: not in the In game view
            widget.setVisible(index == 0)
        self.refresh()

    def _island_hopping(self) -> None:
        from paxplanner.ui.island_hopping import IslandHoppingDialog

        dialog = IslandHoppingDialog(self.ctx, self.icons, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.apply()

    def _relayed(self, route: Route, product: int) -> list[str]:
        """The islands the route's start gets this good from: it only passes it on (island hopping)."""
        return [supplier_name(self.ctx, s) for s in route.source.supplied_by.get(product) or {} if self.ctx.plan.island(s)]

    def _harbours_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        self.harbours_hint = label("", "dim", wrap=True)
        root.addWidget(self.harbours_hint)
        self.harbours = _table(8)
        root.addWidget(self.harbours, 1)
        return page

    def _map_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        controls = QHBoxLayout()
        self.map_template = QComboBox()
        for name in (*TEMPLATES, CAMPAIGN):
            self.map_template.addItem(name, name)
        self.map_size = QComboBox()
        for name in SIZES:
            self.map_size.addItem(name, name)
        self.map_dlc = QCheckBox()
        self.map_labels = [label(""), label("")]
        controls.addWidget(self.map_labels[0])
        controls.addWidget(self.map_template)
        controls.addWidget(self.map_labels[1])
        controls.addWidget(self.map_size)
        controls.addWidget(self.map_dlc)
        controls.addStretch(1)
        for widget in (self.map_template, self.map_size):
            widget.currentIndexChanged.connect(self._map_settings_changed)
        self.map_dlc.toggled.connect(self._map_settings_changed)
        # the calculator leaves the map little height: the list and the map in a window of the screen's size
        self.map_large = QPushButton()
        self.map_large.clicked.connect(self._open_large_map)
        controls.addWidget(self.map_large)
        root.addLayout(controls)
        self.map_hint = label("", "dim", wrap=True)
        root.addWidget(self.map_hint)
        self.map_area = QWidget()
        area = QVBoxLayout(self.map_area)
        area.setContentsMargins(0, 0, 0, 0)
        self.region_strip = TabStrip(["", "", ""], "subTab", stretch=False)
        self.region_strip.currentChanged.connect(lambda _: self._fill_map())
        area.addWidget(self.region_strip)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.island_list = QListWidget()
        self.island_list.currentItemChanged.connect(lambda *_: self._fill_map(keep_list=True))
        ll.addWidget(self.island_list, 1)
        self.clear_slot = QPushButton()
        self.clear_slot.clicked.connect(self._clear_slot)
        ll.addWidget(self.clear_slot)
        splitter.addWidget(left)
        self.canvas = MapCanvas()
        self.canvas.slotClicked.connect(self._slot_clicked)
        # the calculator leaves little height below its residents panel: the map keeps a readable size and scrolls
        self.canvas.setMinimumHeight(600)
        map_scroll = QScrollArea()
        map_scroll.setWidgetResizable(True)
        map_scroll.setWidget(self.canvas)
        splitter.addWidget(map_scroll)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([260, 900])
        self.map_splitter = splitter
        area.addWidget(splitter, 1)
        self.map_root = root
        root.addWidget(self.map_area, 1)
        return page

    def _open_large_map(self) -> None:
        """The provinces, the island list and the map in a window almost as large as the screen; they return here when
        it closes."""
        t = self.ctx.t
        dialog = QDialog(self)
        dialog.setWindowTitle(t("routes.tabMap"))
        layout = QVBoxLayout(dialog)
        index = self.map_root.indexOf(self.map_area)
        layout.addWidget(self.map_area, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(t("research.close"))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        screen = self.screen().availableGeometry()
        dialog.resize(int(screen.width() * LARGE_MAP_SHARE), int(screen.height() * LARGE_MAP_SHARE))
        self.map_splitter.setSizes([260, dialog.width() - 260])
        self.large_map = dialog
        try:
            dialog.exec()
        finally:
            self.large_map = None
            self.map_root.insertWidget(index, self.map_area, 1)

    # ------------------------------------------------------------------ helpers

    def regions(self) -> list[str]:
        """Provinces with a map: Latium, Albion and (with DLC03) Aegyptus."""
        present = {s.get("regionId") for s in self.ctx.data.playable_sessions()}
        return [r for r in ("Roman", "Celtic", "Egyptian") if r in present]

    def region_name(self, region: str) -> str:
        entry = self.ctx.data.region_by_id.get(region)
        return self.ctx.i18n.loca(entry) if entry else region

    def island_region(self, island: IslandPlan) -> str | None:
        return self.ctx.data.session_region(island.session)

    def _region_icon(self, island: IslandPlan) -> str | None:
        entry = self.ctx.data.region_by_id.get(self.island_region(island) or "")
        return entry.get("icon") if entry else None

    def retranslate(self) -> None:
        t = self.ctx.t
        self.strip.set_labels([t("routes.tabRoutes"), t("routes.tabFleet"), t("routes.tabHarbours"), t("routes.tabMap")])
        self.view_strip.set_labels([t("gameRoutes.planned"), t("gameRoutes.inGame")])
        self.view_strip.buttons[0].setToolTip(t("gameRoutes.plannedTip"))
        self.game_view.retranslate()
        self.detour_label.setText(t("routes.detour"))
        self.hopping.setText(t("hopping.button"))
        self.hopping.setToolTip(t("hopping.tip"))
        self.detour.setToolTip(t("routes.detourTip"))
        self.harbours_hint.setText(t("routes.harbourHint"))
        self.harbours.setHorizontalHeaderLabels(
            [
                t("routes.island"),
                t("routes.harbour"),
                t("routes.piers"),
                t("routes.harbourItem"),
                t("routes.boosted"),
                t("routes.loadingSpeed"),
                t("routes.harbourCapacity"),
                t("routes.harbourDemand"),
            ]
        )
        self.routes.setHorizontalHeaderLabels(
            [
                t("routes.from"),
                t("routes.to"),
                t("routes.goods"),
                t("calc.tonsPerMinute"),
                t("routes.distance"),
                t("routes.detour"),
                t("routes.transfer"),
                t("routes.oneWay"),
                t("routes.roundTrip"),
                t("routes.shipTemplate"),
                t("routes.ships"),
                t("routes.load"),
            ]
        )
        self.fleet_page.retranslate()
        self.costs_title.setText(f"<b>{t('routes.costsTitle')}:</b>")
        self.costs_toggle.setText(t("routes.costsDetails"))
        self.costs.setHorizontalHeaderLabels(
            [
                t("routes.templateName"),
                t("routes.ships"),
                t("routes.costRoutes"),
                t("routes.upkeep"),
                t("routes.workforce"),
                t("routes.statCost"),
            ]
        )
        self.map_labels[0].setText(t("routes.mapTemplate"))
        self.map_template.setItemText(self.map_template.findData(CAMPAIGN), t("routes.mapCampaign"))
        self.map_labels[1].setText(t("routes.mapSize"))
        self.map_dlc.setText(t("routes.mapDlc01"))
        self.map_hint.setText(t("routes.mapHint"))
        self.map_large.setText(t("routes.mapLarge"))
        self.clear_slot.setText(t("routes.clearSlot"))
        regions = self.regions()
        self.region_strip.set_labels([self.region_name(r) for r in regions] + [""] * (3 - len(regions)))
        for index, button in enumerate(self.region_strip.buttons):
            button.setVisible(index < len(regions))
        self._dirty = True
        if self.isVisible():  # hidden: filled when shown (showEvent)
            self.refresh()

    def _page_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.refresh()

    def _plan_changed(self) -> None:
        self._dirty = True
        if self.isVisible():
            self._refresh_timer.start()

    def _refresh_if_dirty(self) -> None:
        if self._dirty and self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        self._filling = True
        plan = self.ctx.plan
        self.detour.setValue(plan.map.detour)
        self.map_template.setCurrentIndex(max(0, self.map_template.findData(plan.map.template)))
        self.map_size.setCurrentIndex(max(0, self.map_size.findData(plan.map.size)))
        # the campaign's maps are fixed: no island size option
        self.map_size.setEnabled(plan.map.template != CAMPAIGN)
        self.map_dlc.setChecked(plan.map.dlc01)
        self.map_dlc.setVisible(1 not in self.ctx.disabled_dlcs)
        self._filling = False
        self._dirty = False
        page = self.stack.currentIndex()
        # In game only with the routes of a savegame (or an exchange file)
        available = has_game_routes(plan)
        self.view_strip.buttons[1].setEnabled(available)
        self.view_strip.buttons[1].setToolTip(self.ctx.t("gameRoutes.inGameTip" if available else "gameRoutes.inGameNone"))
        if not available and self.view_strip.current() == 1:
            self.view_strip.blockSignals(True)
            self.view_strip.set_current(0)
            self.view_strip.blockSignals(False)
            self.view_stack.setCurrentIndex(0)
        for widget in (self.hopping, self.detour_label, self.detour):
            widget.setVisible(self.view_stack.currentIndex() == 0)
        if page == 0 and self._game_view_shown():
            self.game_view.refresh()
        elif page == 0:
            self._fill_routes()
        elif page == 1:
            self.fleet_page.fill()
        elif page == 2:
            self._fill_harbours()
        else:
            self._fill_map()

    def set_island(self, island_id: str | None) -> None:
        """Show only the routes from / to this island (None = all)."""
        if island_id != self.island_filter:
            self.island_filter = island_id
            self._dirty = True
        if self.isVisible() and self._dirty:
            self.refresh()

    def _settings_changed(self) -> None:
        if self._filling:
            return
        plan = self.ctx.plan
        plan.map.detour = self.detour.value()
        self.ctx.plan_modified()

    def _map_settings_changed(self) -> None:
        if self._filling:
            return
        plan = self.ctx.plan
        plan.map.template = self.map_template.currentData()
        plan.map.size = self.map_size.currentData()
        plan.map.dlc01 = self.map_dlc.isChecked()
        self.ctx.plan_modified()

    # ------------------------------------------------------------------ routes

    def compute(self) -> list[Route]:
        engine, results = self.ctx.solved()
        return plan_routes(engine, results)

    def _fill_routes(self) -> None:
        t = self.ctx.t
        plan = self.ctx.plan
        routes = self.compute()
        if self.island_filter:
            routes = [r for r in routes if self.island_filter in (r.source.id, r.target.id)]
        table = self.routes
        table.setRowCount(len(routes))
        missing: set[str] = set()
        total_ships = 0
        for row, route in enumerate(routes):
            missing.update(route.voyage.missing)
            total_ships += route.ships
            table.setItem(row, 0, _item(supplier_name(self.ctx, route.source.id), self.icons.icon(self._region_icon(route.source), 20)))
            table.setItem(row, 1, _item(route.target.name, self.icons.icon(self._region_icon(route.target), 20)))
            goods = "&nbsp; ".join(
                f"<span style='white-space:nowrap'>{icon_html(self.ctx.data.icon_of(p), 20)}&nbsp;{'↪' if self._relayed(route, p) else ''}{fmt(v, 2)}</span>"
                for p, v in sorted(route.goods.items(), key=lambda kv: -kv[1])
            )
            goods_label = QLabel(goods)
            tips = []
            for p, v in route.goods.items():
                relayed = self._relayed(route, p)
                via = f" ({t('routes.relayed', islands=', '.join(relayed))})" if relayed else ""
                tips.append(f"{self.ctx.name(p)}: {fmt(v, 2)} t/min{via}")
            goods_label.setToolTip("\n".join(tips))
            table.setCellWidget(row, 2, goods_label)
            table.setItem(row, 3, _item(fmt(route.rate, 2)))
            distance = route.distance
            table.setItem(row, 4, _item(fmt(distance, 0) if not route.voyage.missing else "?"))
            table.setCellWidget(row, 5, self._way_cell(route))
            transfer = (
                route.stats.transfer_seconds(route.voyage.transfer, transfer_reference(self.ctx.data))
                if route.stats
                else route.voyage.transfer
            )
            table.setItem(row, 6, _item(duration(transfer) if route.voyage.transfer else "–"))
            if route.stats and not route.voyage.missing:
                table.setItem(row, 7, _item(duration(route.outbound)))
            else:
                table.setItem(row, 7, _item("?"))
            table.setCellWidget(row, 8, self._round_trip_spin(route))
            table.setCellWidget(row, 9, self._template_combo(route))
            table.setCellWidget(row, 10, self._ships_spin(route))
            if route.stats and route.loads:
                load = "&nbsp; ".join(
                    f"<span style='white-space:nowrap'>{icon_html(self.ctx.data.icon_of(p), 20)}&nbsp;{fmt(v, 0)}&nbsp;t</span>"
                    for p, v in route.loads.items()
                )
                load += f"&nbsp; ({fmt(route.utilization * 100, 0)}%)"
                load_label = QLabel(load)
                fine = route.enough and not route.stock_limited
                load_label.setStyleSheet(f"color: {theme.FG_MAIN if fine else theme.RED};")
                tip = t("routes.loadTip", slots=route.slots_used, total=route.stats.slots, stack=fmt(route.stats.stack, 0))
                if not route.enough:
                    tip += "\n" + t("routes.notEnough", ships=route.suggested)
                if route.stock_limited:
                    goods = ", ".join(self.ctx.name(p) for p in route.stock_limited)
                    tip += "\n" + t("routes.stockLimited", goods=goods)
                load_label.setToolTip(tip)
                table.setCellWidget(row, 11, load_label)
            else:
                table.setItem(row, 11, _item("–"))
        table.resizeColumnsToContents()
        # cell widgets do not count for the automatic width: goods labels and ship combos set it themselves
        for column in (2, 5, 8, 9, 10):
            widths = [w.sizeHint().width() for r in range(table.rowCount()) if (w := table.cellWidget(r, column)) is not None]
            if widths:
                table.setColumnWidth(column, max(table.columnWidth(column), max(widths) + 12))
        # the goods and the loads share the width the other columns leave: their lines wrap where it is short
        self._route_natural = {}
        for column in FLEX_COLUMNS:
            labels = [w for r in range(table.rowCount()) if isinstance(w := table.cellWidget(r, column), QLabel)]
            self._route_natural[column] = max((w.sizeHint().width() for w in labels), default=table.columnWidth(column)) + 12
            for widget in labels:
                widget.setWordWrap(True)
        self._fit_route_columns()
        if not routes:
            self.summary.setText(t("routes.none"))
        else:
            self.summary.setText(t("routes.summary", routes=len(routes), ships=total_ships))
        self._fill_costs(routes)
        notes: list[str] = []
        if missing:
            names = ", ".join(supplier_name(self.ctx, supplier) for supplier in missing)
            notes.append(t("routes.missingPosition", islands=names))
        if routes and not plan.ship_templates:
            notes.append(t("routes.noTemplates"))
        notes.append(t("routes.estimateNote"))
        self.notes.setText("<br>".join(notes))

    def _fit_route_columns(self) -> None:
        """Goods and loads in the width the other columns leave, in proportion to what they need; rows grow where their
        lines wrap. Called after filling and whenever the table's width changes."""
        table = self.routes
        if getattr(self, "_fitting", False) or not getattr(self, "_route_natural", None):
            return
        self._fitting = True
        try:
            header = table.horizontalHeader()
            for column in FLEX_COLUMNS:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            fixed = sum(table.columnWidth(c) for c in range(table.columnCount()) if c not in FLEX_COLUMNS)
            free = max(0, table.viewport().width() - fixed)
            goods, loads = (self._route_natural[c] for c in FLEX_COLUMNS)
            if goods + loads <= free:
                widths = (goods, free - goods)
            else:
                share = max(FLEX_MIN, int(free * goods / max(1, goods + loads)))
                widths = (share, max(FLEX_MIN, free - share))
            for column, width in zip(FLEX_COLUMNS, widths, strict=True):
                table.setColumnWidth(column, width)
            table.resizeRowsToContents()
            for row in range(table.rowCount()):
                heights = [
                    widget.heightForWidth(table.columnWidth(c) - 12) + 8
                    for c in FLEX_COLUMNS
                    if isinstance(widget := table.cellWidget(row, c), QLabel)
                ]
                if heights and max(heights) > table.rowHeight(row):
                    table.setRowHeight(row, max(heights))
        finally:
            self._fitting = False

    def eventFilter(self, watched: Any, event: Any) -> bool:
        if watched is self.routes.viewport() and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._fit_route_columns)
        return super().eventFilter(watched, event)

    def _costs_toggled(self, on: bool) -> None:
        self.ctx.settings["route_costs_open"] = on
        self.ctx.save_settings()
        self._dirty = True
        self.refresh()

    def _fill_costs(self, routes: list[Route]) -> None:
        """Ships, upkeep (denarii, workforce) and build costs of the routes' ships: per ship template and in total."""
        data = self.ctx.data
        per_template: dict[str, tuple[ShipTemplate, int, int]] = {}  # id -> template, ships, routes
        for route in routes:
            if route.template is not None and route.ships:
                template, ships, count = per_template.get(route.template.id, (route.template, 0, 0))
                per_template[route.template.id] = (template, ships + route.ships, count + 1)
        rows: list[tuple[str, Any, int, int, dict[int, float], dict[int, float]]] = []
        for template, ships, count in per_template.values():
            upkeep, costs = template_upkeep(data, template, self.ctx.plan)
            ship = next((x for x in data.ships.get("ships", []) if x["guid"] == template.ship), None)
            rows.append(
                (
                    template.name,
                    ship,
                    ships,
                    count,
                    {g: v * ships for g, v in upkeep.items()},
                    {g: v * ships for g, v in costs.items()},
                )
            )
        if len(rows) > 1:
            upkeep_total: dict[int, float] = {}
            costs_total: dict[int, float] = {}
            for *_, upkeep, costs in rows:
                for g, v in upkeep.items():
                    upkeep_total[g] = upkeep_total.get(g, 0.0) + v
                for g, v in costs.items():
                    costs_total[g] = costs_total.get(g, 0.0) + v
            rows.append((self.ctx.t("routes.costTotal"), None, sum(r[2] for r in rows), sum(r[3] for r in rows), upkeep_total, costs_total))
        for widget in (self.costs_title, self.costs_total, self.costs_toggle):
            widget.setVisible(bool(rows))
        self.costs.setVisible(bool(rows) and self.costs_toggle.isChecked())
        if rows:
            _, _, ships, _, upkeep, costs = rows[-1]

            def inline(values: dict[int, float]) -> str:
                return "&nbsp; ".join(f"{icon_html(data.icon_of(g), 18)}&nbsp;{fmt(v, 0)}" for g, v in values.items()) or "–"

            self.costs_total.setText(self.ctx.t("routes.costsLine", ships=ships, upkeep=inline(upkeep), costs=inline(costs)))
            self.costs_total.setToolTip(upkeep_text(self.ctx, upkeep))
        table = self.costs
        table.setRowCount(len(rows))

        def amounts(values: dict[int, float]) -> QLabel:
            cell = label("&nbsp; ".join(f"{icon_html(data.icon_of(g), 18)}&nbsp;{fmt(v, 0)}" for g, v in values.items()) or "–")
            cell.setToolTip(upkeep_text(self.ctx, values))
            return cell

        for row, (name, ship, ships, count, upkeep, costs) in enumerate(rows):
            total = ship is None
            item = _item(name, self.icons.icon(ship.get("icon"), 22) if ship else None)
            if total:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            table.setItem(row, 0, item)
            table.setItem(row, 1, _item(str(ships)))
            table.setItem(row, 2, _item(str(count)))
            table.setCellWidget(row, 3, amounts({g: v for g, v in upkeep.items() if not data.is_workforce(g)}))
            table.setCellWidget(row, 4, amounts({g: v for g, v in upkeep.items() if data.is_workforce(g)}))
            table.setCellWidget(row, 5, amounts(costs))
        table.resizeColumnsToContents()
        for column in (3, 4, 5):
            widths = [w.sizeHint().width() for r in range(table.rowCount()) if (w := table.cellWidget(r, column)) is not None]
            if widths:
                table.setColumnWidth(column, max(table.columnWidth(column), max(widths) + 16))
        table.horizontalHeader().setStretchLastSection(True)
        # only as high as its rows: the routes above get the room
        table.resizeRowsToContents()
        rows_height = sum(table.rowHeight(r) for r in range(min(table.rowCount(), 4)))
        table.setFixedHeight(table.horizontalHeader().height() + rows_height + 2 * table.frameWidth() + 2)

    def _detour_spin(self, route: Route) -> QSpinBox:
        """The route's detour (% of the straight line); 0 = the plan's default."""
        spin = NoWheelSpinBox()
        spin.setRange(0, 300)
        spin.setSuffix(" %")
        spin.setSpecialValueText(self.ctx.t("routes.detourDefault", value=fmt(self.ctx.plan.map.detour, 0)))
        settings = self.ctx.plan.routes.get(route.key)
        spin.setValue(int(settings.detour) if settings and settings.detour else 0)
        spin.setToolTip(self.ctx.t("routes.detourRouteTip"))
        spin.setKeyboardTracking(False)
        key = route.key
        spin.valueChanged.connect(lambda value, k=key: self._route_detour(k, value))
        return spin

    def _way_cell(self, route: Route) -> QWidget:
        """Detour for the straight legs (Latium, Albion) and / or the channels of the Aegyptus legs."""
        egypt = bool(route.voyage.paths_out or route.voyage.paths_back)
        straight = route.voyage.sea_out > 0 or route.voyage.sea_in > 0
        if egypt and route.source.session != route.target.session:
            # between provinces the Aegyptus legs only add the distance beyond the border point (no detour)
            leave = float((self.ctx.data.ships.get("transferBalancing") or {}).get("maxLeaveDistance") or 0.0)
            straight = route.voyage.sea_out + route.voyage.sea_in > leave + 1.0
        if not egypt:
            return self._detour_spin(route)
        cell = QWidget()
        row = QHBoxLayout(cell)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        if straight:
            row.addWidget(self._detour_spin(route))
        settings = self.ctx.plan.routes.get(route.key)
        chosen = settings is not None and (settings.via_out is not None or settings.via_back is not None)
        t = self.ctx.t
        button = QPushButton(t("routes.channelsChosen" if chosen else "routes.channelsFastest"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(t("routes.channelsTip"))
        button.setEnabled(route.stats is not None)
        button.clicked.connect(lambda _=False, r=route: self._choose_channels(r))
        row.addWidget(button)
        return cell

    def _choose_channels(self, route: Route) -> None:
        dialog = ChannelDialog(self.ctx, route, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = self._route_settings(route.key)
            settings.via_out = dialog.chosen(False)
            settings.via_back = dialog.chosen(True)
            self.ctx.plan_modified()

    def _route_detour(self, key: str, value: int) -> None:
        # values below 100 % make no sense: treat them as "default" except 0 itself
        self._route_settings(key).detour = float(max(100, value)) if value else None
        self.ctx.plan_modified()

    def _template_combo(self, route: Route) -> QComboBox:
        combo = NoWheelComboBox()
        combo.setIconSize(QSize(20, 20))
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        if not self.ctx.plan.ship_templates:
            combo.addItem(self.ctx.t("routes.noTemplate"), None)
            combo.setEnabled(False)
            return combo
        for template in self.ctx.plan.ship_templates:
            ship = next((s for s in self.ctx.data.ships.get("ships", []) if s["guid"] == template.ship), None)
            combo.addItem(self.icons.icon(ship.get("icon") if ship else None, 20), template.name, template.id)
        combo.setCurrentIndex(max(0, combo.findData(route.template.id if route.template else None)))
        key = route.key
        combo.currentIndexChanged.connect(lambda _=0, c=combo: self._route_template(key, c.currentData()))
        return combo

    def _round_trip_spin(self, route: Route) -> QDoubleSpinBox:
        """The round trip: calculated, or the time between trades the game's statistics show (0 = calculated)."""
        t = self.ctx.t
        spin = NoWheelDoubleSpinBox()
        spin.setRange(0.0, 999.0)
        spin.setDecimals(1)
        spin.setSuffix(" min")
        known = route.stats is not None and not route.voyage.missing
        spin.setSpecialValueText(duration(route.computed_round_trip) if known else "?")
        settings = self.ctx.plan.routes.get(route.key)
        spin.setValue(settings.manual_minutes if settings and settings.manual_minutes else 0.0)
        tip = t("routes.roundTripManualTip")
        if known:
            tip = (
                t("routes.roundTripTip", out=duration(route.outbound), back=duration(route.back), handling=duration(route.handling))
                + "\n\n"
                + tip
            )
        spin.setToolTip(tip)
        spin.setKeyboardTracking(False)
        key = route.key
        spin.valueChanged.connect(lambda value, k=key: self._route_round_trip(k, value))
        return spin

    def _route_round_trip(self, key: str, minutes: float) -> None:
        self._route_settings(key).manual_minutes = minutes or None
        self.ctx.plan_modified()

    def _ships_spin(self, route: Route) -> QSpinBox:
        spin = NoWheelSpinBox()
        spin.setRange(0, 999)
        spin.setSpecialValueText(self.ctx.t("routes.auto", ships=route.suggested))
        settings = self.ctx.plan.routes.get(route.key)
        spin.setValue(settings.ships if settings and settings.ships else 0)
        spin.setToolTip(self.ctx.t("routes.shipsTip", ships=route.suggested))
        if not route.enough:
            spin.setStyleSheet(f"color: {theme.RED};")
        key = route.key
        spin.setKeyboardTracking(False)
        spin.valueChanged.connect(lambda value, k=key: self._route_ships(k, value))
        return spin

    def _route_settings(self, key: str) -> RouteSettings:
        if key not in self.ctx.plan.routes:
            self.ctx.plan.routes[key] = RouteSettings()
        return self.ctx.plan.routes[key]

    def _route_template(self, key: str, template: str | None) -> None:
        self._route_settings(key).template = template
        self.ctx.plan_modified()

    def _route_ships(self, key: str, ships: int) -> None:
        self._route_settings(key).ships = ships or None
        self.ctx.plan_modified()

    # ------------------------------------------------------------------ fleet

    def _fill_harbours(self) -> None:
        t = self.ctx.t
        plan = self.ctx.plan
        data = self.ctx.data
        islands = [i for i in plan.islands if not self.island_filter or i.id == self.island_filter]
        routes = self.compute()
        table = self.harbours
        table.setRowCount(len(islands))
        items = data.ships.get("harbourItems", [])
        for row, island in enumerate(islands):
            region = self.island_region(island)
            table.setItem(row, 0, _item(island.name, self.icons.icon(self._region_icon(island), 20)))
            combo = NoWheelComboBox()
            combo.setIconSize(QSize(22, 22))
            for harbour in trading_posts(data, region):
                label_text = f"{self.ctx.i18n.loca(harbour)} ({fmt(harbour['loadingSpeed'], 0)} t/s)"
                combo.addItem(self.icons.icon(harbour.get("icon"), 22), label_text, harbour["guid"])
            chosen = island_harbour(data, island)
            combo.setCurrentIndex(max(0, combo.findData(chosen["guid"] if chosen else None)))
            combo.setToolTip(t("routes.harbourTip"))
            combo.currentIndexChanged.connect(lambda _=0, c=combo, i=island: self._set_harbour(i, c.currentData()))
            table.setCellWidget(row, 1, combo)
            pier = trading_pier(data, region)
            piers = NoWheelSpinBox()
            piers.setRange(0, 20)
            piers.setValue(island_piers(data, island))
            piers.setEnabled(pier is not None)
            if pier is not None:
                piers.setToolTip(t("routes.piersTip", pier=self.ctx.i18n.loca(pier), speed=fmt(pier["loadingSpeed"], 0)))
            piers.setKeyboardTracking(False)
            piers.valueChanged.connect(lambda value, i=island: self._set_piers(i, value))
            table.setCellWidget(row, 2, piers)
            item_combo = NoWheelComboBox()
            item_combo.setIconSize(QSize(22, 22))
            item_combo.addItem(t("routes.noItem"), None)
            for entry in items:
                item_combo.addItem(self.icons.icon(entry.get("icon"), 22), self.ctx.i18n.loca(entry), entry["guid"])
            current = island.harbour_item.item if island.harbour_item else None
            item_combo.setCurrentIndex(max(0, item_combo.findData(current)))
            item_combo.currentIndexChanged.connect(lambda _=0, c=item_combo, i=island: self._set_harbour_item(i, c.currentData()))
            table.setCellWidget(row, 3, item_combo)
            boosted = QCheckBox()
            boosted.setChecked(bool(island.harbour_item and island.harbour_item.boosted))
            boosted.setEnabled(island.harbour_item is not None)
            boosted.toggled.connect(lambda on, i=island: self._set_harbour_boost(i, on))
            table.setCellWidget(row, 4, boosted)
            bonus = harbour_bonus(data, plan, island)
            speed = _item(f"{fmt(harbour_speed(data, plan, island), 2)} t/s" + (f"  ({fmt(bonus, 0, sign=True)}%)" if bonus else ""))
            speed.setToolTip(t("routes.loadingSpeedTip"))
            table.setItem(row, 5, speed)
            capacity = harbour_capacity(data, plan, island)
            demand = harbour_demand(routes, island)
            capacity_item = _item(f"{fmt(capacity, 0)} t/min")
            capacity_item.setToolTip(t("routes.harbourCapacityTip"))
            table.setItem(row, 6, capacity_item)
            share = demand / capacity * 100.0 if capacity > 0 else 0.0
            demand_item = _item(f"{fmt(demand, 1)} t/min ({fmt(share, 0)}%)" if demand > 0 else "–")
            demand_item.setToolTip(t("routes.harbourDemandTip"))
            if demand > capacity:
                demand_item.setForeground(QColor(theme.RED))
            table.setItem(row, 7, demand_item)
        table.resizeColumnsToContents()
        for column in (1, 3):
            widths = [w.sizeHint().width() for r in range(table.rowCount()) if (w := table.cellWidget(r, column)) is not None]
            if widths:
                table.setColumnWidth(column, max(widths) + 12)
        table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)

    def _set_harbour(self, island: IslandPlan, harbour: int | None) -> None:
        island.harbour = harbour
        self.ctx.plan_modified()

    def _set_piers(self, island: IslandPlan, piers: int) -> None:
        island.piers = piers
        pier = trading_pier(self.ctx.data, self.island_region(island))
        if pier is not None and island.harbour == pier["guid"]:
            island.harbour = None  # an old plan that chose the trading pier as its harbour
        self.ctx.plan_modified()

    def _set_harbour_item(self, island: IslandPlan, item: int | None) -> None:
        island.harbour_item = ItemSlot(item) if item else None
        self.ctx.plan_modified()

    def _set_harbour_boost(self, island: IslandPlan, on: bool) -> None:
        if island.harbour_item is not None:
            island.harbour_item.boosted = on
            self.ctx.plan_modified()

    # ------------------------------------------------------------------ map

    def _current_region(self) -> str | None:
        regions = self.regions()
        index = self.region_strip.current()
        return regions[index] if 0 <= index < len(regions) else (regions[0] if regions else None)

    def _fill_map(self, keep_list: bool = False) -> None:
        region = self._current_region()
        plan = self.ctx.plan
        keys = [f"{GOVERNOR_PREFIX}{guid}" for guid in plan.governor_sources] + list(plan.harbours)
        harbours = [supplier_island(plan, key) for key in keys]
        islands = [i for i in (*plan.islands, *harbours) if i is not None and self.island_region(i) == region]
        # the islands a player settles, and the third parties' and raiders' islands (for their harbours)
        positions = map_positions(self.ctx.data, plan, region) + [
            {**s, "label": self.ctx.t(f"routes.slot{s['special']}", n=s["label"].rsplit(" ", 1)[-1])}
            for s in special_slots(self.ctx.data, plan, region)
        ]
        labels = {p["slot"]: p["label"] for p in positions}
        if not keep_list:
            selected = self.island_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.island_list.currentItem() else None
            self.island_list.blockSignals(True)
            self.island_list.clear()
            for island in islands:
                slot = labels.get(island.map_slot or "", "–")
                item = QListWidgetItem(f"{supplier_name(self.ctx, island.id)}  ·  {slot}")
                item.setData(Qt.ItemDataRole.UserRole, island.id)
                if island.map_slot is None:
                    item.setForeground(QColor(theme.RED))
                self.island_list.addItem(item)
                if island.id == selected:
                    self.island_list.setCurrentItem(item)
            if self.island_list.currentItem() is None and self.island_list.count():
                self.island_list.setCurrentRow(0)
            self.island_list.blockSignals(False)
        assigned = {i.map_slot: supplier_name(self.ctx, i.id) for i in islands if i.map_slot}
        current = self._place(self.island_list.currentItem().data(Qt.ItemDataRole.UserRole)) if self.island_list.currentItem() else None
        lines: list[tuple[str, str]] = []
        for key in self._route_pairs():
            a, b = self._place(key[0]), self._place(key[1])
            if a and b and a.map_slot and b.map_slot and self._place_region(a) == region == self._place_region(b):
                lines.append((a.map_slot, b.map_slot))
        # exits towards the other provinces (several provinces can share an edge: Albion -> Latium and Aegyptus)
        by_edge: dict[str, list[str]] = {}
        session = next((s["guid"] for s in self.ctx.data.playable_sessions() if s.get("regionId") == region), None)
        transfers = (self.ctx.data.ships.get("transfers") or {}).get(str(session), {})
        for other in self.ctx.data.playable_sessions():
            entry = transfers.get(str(other["guid"]))
            if entry and other.get("regionId") != region:
                by_edge.setdefault(entry.get("direction") or "", []).append(
                    f"→ {self.region_name(other['regionId'])} · {duration(entry['seconds'])}"
                )
        exits = [(direction, "  |  ".join(texts)) for direction, texts in by_edge.items()]
        # Aegyptus: the real water and land, and the routes along the channels instead of straight lines
        nav = navigation(self.ctx.data) if REGION_MAP.get(region or "") == "egypt" else None
        paths: list[list[tuple[float, float]]] = []
        if nav is not None:
            paths = [path.points(nav.cell, nav.size) for route in self.compute() for path in route.paths + route.paths_back]
            if paths:
                lines = []
        self.canvas.set_map(
            positions,
            map_specials(self.ctx.data, plan, region),
            map_bounds(self.ctx.data, plan, region),
            assigned,
            lines,
            exits,
            current.map_slot if current else None,
            self._egypt_image(nav) if nav is not None else None,
            nav.cell if nav is not None else 8,
            paths,
            view=region,
        )

    def _egypt_image(self, nav: Navigation) -> QImage:
        return egypt_image(nav)

    def _place(self, supplier: str) -> IslandPlan | GovernorSource | None:
        """What holds a map position: an island of the plan or a governor's harbour."""
        return self.ctx.plan.island(supplier) or self.ctx.plan.governor_source(supplier)

    def _place_region(self, place: IslandPlan | GovernorSource) -> str | None:
        return self.ctx.data.session_region(place.session)

    def _route_pairs(self) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for island in self.ctx.plan.islands:
            for suppliers in island.supplied_by.values():
                for supplier in suppliers:
                    if supplier != "trade" and (supplier, island.id) not in pairs:
                        pairs.append((supplier, island.id))
        return pairs

    def _slot_clicked(self, slot: str | None) -> None:
        item = self.island_list.currentItem()
        if item is None or not slot:
            return
        island = self._place(item.data(Qt.ItemDataRole.UserRole))
        if island is None:
            return
        region = self._current_region()
        if isinstance(island, IslandPlan) and any(s["slot"] == slot for s in special_slots(self.ctx.data, self.ctx.plan, region)):
            return  # a third party's or raider's island: no place for an island of the player
        # one island per slot: whoever was there before loses it
        plan = self.ctx.plan
        for other in (*plan.islands, *plan.governor_sources.values(), *plan.harbours.values()):
            if other is not island and other.session == island.session and other.map_slot == slot:
                other.map_slot = None
        island.map_slot = slot
        self.ctx.plan_modified()
        # continue with the next island without a position
        for row in range(self.island_list.count()):
            candidate = self._place(self.island_list.item(row).data(Qt.ItemDataRole.UserRole))
            if candidate is not None and candidate.map_slot is None:
                self.island_list.setCurrentRow(row)
                break

    def _clear_slot(self) -> None:
        item = self.island_list.currentItem()
        island = self._place(item.data(Qt.ItemDataRole.UserRole)) if item else None
        if island is not None:
            island.map_slot = None
            self.ctx.plan_modified()
