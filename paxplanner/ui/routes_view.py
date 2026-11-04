"""Trade routes (Workshop): the routes the plan's imports need, the fleet of ship templates and the islands'
positions on the map templates.

The estimate per route: travel time with the route's ship template (speed, wind, load, transfer between the
provinces), loading at the piers and the ships needed so that the goods arrive as fast as they are consumed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any, ClassVar

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QMouseEvent, QPainter, QPen, QPolygonF, QTransform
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
from paxplanner.model.navigation import Navigation, navigation
from paxplanner.model.project import GOVERNOR_PREFIX, GovernorSource, IslandPlan, ItemSlot, Plan, RouteSettings, ShipTemplate
from paxplanner.model.routes import (
    REGION_MAP,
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
    ship_stats,
    short_island,
    supplier_island,
    template_upkeep,
    trading_pier,
    trading_posts,
    transfer_reference,
)
from paxplanner.ui import theme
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
)

TEMPLATES = ["Archipelago", "Atoll", "Corners", "IslandChains", "Rift"]
SIZES = ["Small", "Medium", "Large"]
_ROUTE_COLUMNS = 12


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
    islands on them, traders / raiders and the routes within the province. Click a slot to place an island."""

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

    def set_map(self, positions, specials, bounds, assigned, lines, exits, highlight=None, background=None, cell=8, paths=None) -> None:
        self.positions, self.specials, self.bounds = positions, specials, bounds
        self.assigned, self.lines, self.exits, self.highlight = assigned, lines, exits, highlight
        self.background, self.background_cell, self.paths = background, cell, paths or []
        self.update()

    def _projection(self):
        low, high = self.bounds
        size = high - low
        margin = 46.0
        scale = min((self.width() - 2 * margin) / (2 * size), (self.height() - 2 * margin) / (2 * size))
        cx, cy = self.width() / 2.0, self.height() / 2.0

        def project(x: float, y: float) -> QPointF:
            u, v = x - low - size / 2.0, y - low - size / 2.0
            return QPointF(cx + (u - v) * scale, cy - (u + v) * scale)

        return project, scale

    # half the side of an island slot in map units (the slot squares of the templates), drawn a bit smaller so that
    # neighbouring islands do not touch
    HALF: ClassVar[dict[str, int]] = {"Small": 128, "Medium": 160, "Large": 216, "XL": 256, "Continental": 384}

    def _diamond(self, pos: dict[str, Any], project) -> QPolygonF:
        """The island's square in map units - a diamond on screen, like the map itself."""
        half = self.HALF.get(pos["size"], 160) * 0.8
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
            scale = min((self.width() - 92.0) / (2 * size), (self.height() - 92.0) / (2 * size))
            cx, cy, c0, k = self.width() / 2.0, self.height() / 2.0, low + size / 2.0, scale * self.background_cell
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

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        slot = self._slot_at(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if slot else Qt.CursorShape.ArrowCursor)
        pos = next((p for p in self.positions if p["slot"] == slot), None)
        if pos:
            text = f"{pos['label']} · {pos['size']}" + (f"\n{self.assigned[slot]}" if slot in self.assigned else "")
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        slot = self._slot_at(event.position())
        if slot and event.button() == Qt.MouseButton.LeftButton:
            self.slotClicked.emit(slot)


# ---------------------------------------------------------------------- ship template dialog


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
            self.ship.addItem(icons.icon(ship.get("icon"), 28), f"{ctx.i18n.loca(ship)} ({region_name})", ship["guid"])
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
        captain_row = QHBoxLayout()
        self.captain = QComboBox()
        self.captain.setIconSize(QSize(28, 28))
        self.captain.addItem(t("routes.noCaptain"), None)
        rarity = {"Common": 0, "Uncommon": 1, "Rare": 2, "Epic": 3, "Legendary": 4}
        captains = sorted(ctx.data.ships.get("captains", []), key=lambda c: (-rarity.get(c.get("rarity") or "", 0), ctx.i18n.loca(c)))
        for captain in captains:
            self.captain.addItem(icons.icon(captain.get("icon"), 28), ctx.i18n.loca(captain), captain["guid"])
            self.captain.setItemData(self.captain.count() - 1, self._buff_text(captain["buffs"]), Qt.ItemDataRole.ToolTipRole)
        self.captain.setCurrentIndex(max(0, self.captain.findData(template.captain)))
        self.captain.currentIndexChanged.connect(self._update)
        captain_row.addWidget(self.captain, 1)
        self.boosted = QCheckBox(t("routes.boosted"))
        self.boosted.setChecked(template.boosted)
        self.boosted.toggled.connect(self._update)
        captain_row.addWidget(self.boosted)
        layout.addWidget(label(f"<b>{t('routes.captain')}</b>"))
        layout.addLayout(captain_row)
        self.captain_info = label("", "dim", wrap=True)
        layout.addWidget(self.captain_info)
        layout.addWidget(label(f"<b>{t('routes.statsTitle')}</b>"))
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
        t = ctx.t
        total: dict[str, float] = {}
        for buff in buffs:
            for key, value in (ctx.data.ships.get("buffs", {}).get(str(buff)) or {}).items():
                total[key] = total.get(key, 0.0) + value
        parts: list[str] = []
        for key, value in total.items():
            if key in ("headwind", "current", "cargoImpact"):
                text = fmt(value, 0)  # "−70%" of the penalty
            elif key == "tailwind":
                text = fmt(-value, 0, sign=True)  # -75 = the favourable wind works 75 % stronger
            else:
                text = fmt(value, 0, sign=True)
            parts.append(t(f"routes.buff.{key}", value=text))
        return ", ".join(parts)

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
            captain=self.captain.currentData(),
            boosted=self.boosted.isChecked(),
        )

    def _update(self) -> None:
        t = self.ctx.t
        ship = self._ship()
        if ship is None:
            return
        # no more modules than the ship's module count
        used = sum(spin.value() for spin in self.module_spins.values())
        for guid, spin in self.module_spins.items():
            spin.blockSignals(True)
            spin.setMaximum(min(self.module_limits[guid], spin.value() + max(0, ship["maxModules"] - used)))
            spin.blockSignals(False)
        captain = next((c for c in self.ctx.data.ships.get("captains", []) if c["guid"] == self.captain.currentData()), None)
        self.boosted.setEnabled(bool(captain and captain["boostBuffs"]))
        if captain:
            buffs = captain["boostBuffs"] if self.boosted.isChecked() and captain["boostBuffs"] else captain["buffs"]
            hint = self.ctx.i18n.loca(captain["boostHint"]) if captain.get("boostHint") else ""
            self.captain_info.setText(self._buff_text(buffs) + (f"<br><i>{t('routes.boostHint')}: {hint}</i>" if hint else ""))
        else:
            self.captain_info.setText("")
        self._fill_stats(ship)

    def _fill_stats(self, ship: dict[str, Any]) -> None:
        """The bare ship (game values) next to the template with its modules, captain and the plan's effects; better
        values green, worse red."""
        t = self.ctx.t
        data = self.ctx.data
        while self.stats_grid.count():
            item = self.stats_grid.takeAt(0)
            widget = item.widget() if item else None
            if widget:
                widget.setParent(None)
        template = self.result_template()
        stats = ship_stats(data, self.plan, template)
        base = ship_stats(data, Plan(), ShipTemplate("", ship["guid"]))
        if stats is None or base is None:
            return
        rows: list[tuple[str, str, str, float]] = []  # name, game value, template value, > 0 better / < 0 worse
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

        def add(name: str, a: float, b: float, text=lambda v: fmt(v, 2), higher_better: bool = True) -> None:
            diff = 0.0 if abs(a - b) < 1e-6 else (b - a) * (1 if higher_better else -1)
            rows.append((name, text(a), text(b), diff))

        add(t("routes.statSpeed"), base.speed, stats.speed)
        add(t("routes.statTailwind"), base.speed_at(base.good_factor), stats.speed_at(stats.good_factor))
        add(t("routes.statSidewind"), base.speed_at(base.wind_factor(90.0)), stats.speed_at(stats.wind_factor(90.0)))
        add(t("routes.statHeadwind"), base.speed_at(base.bad_factor), stats.speed_at(stats.bad_factor))
        add(t("routes.statAverage"), base.average_speed, stats.average_speed)
        add(t("routes.statFull"), base.average_speed * base.cargo_full, stats.average_speed * stats.cargo_full)
        if "Egyptian" in data.region_by_id and ship["current"]["affected"]:
            add(t("routes.statDownstream"), base.speed_at(base.along_factor), stats.speed_at(stats.along_factor))
            add(t("routes.statUpstream"), base.speed_at(base.against_factor), stats.speed_at(stats.against_factor))
        add(t("routes.statWindAngle"), base.wind_angle, stats.wind_angle, lambda v: f"{fmt(v, 0)}°")
        add(t("routes.statCargo"), base.capacity, stats.capacity, lambda v: f"{fmt(v, 0)} t")
        add(t("routes.statLoading"), base.loading * 100, stats.loading * 100, lambda v: f"{fmt(v, 0)}%")
        # transfer times between the provinces of the game (each pair once)
        reference = transfer_reference(data)
        transfers = data.ships.get("transfers") or {}
        sessions = data.playable_sessions()
        for i, a in enumerate(sessions):
            for b in sessions[i + 1 :]:
                entry = (transfers.get(str(a["guid"])) or {}).get(str(b["guid"]))
                if not entry or a.get("regionId") == b.get("regionId"):
                    continue
                names = [self.ctx.i18n.loca(data.region_by_id.get(x.get("regionId") or ""), x.get("regionId") or "?") for x in (a, b)]
                seconds = float(entry["seconds"])
                add(
                    t("routes.statTransfer", a=names[0], b=names[1]),
                    base.transfer_seconds(seconds, reference),
                    stats.transfer_seconds(seconds, reference),
                    duration,
                    higher_better=False,
                )
        # running costs: the bare ship against the ship with its modules
        own, own_costs = template_upkeep(data, ShipTemplate("", ship["guid"]))
        total, costs = template_upkeep(data, template, self.plan)
        for product in sorted(set(own) | set(total), key=lambda g: (not data.is_workforce(g), g)):
            name = self.ctx.i18n.loca(data.asset(product), str(product))
            add(
                t("routes.statUpkeep", name=name),
                own.get(product, 0.0),
                total.get(product, 0.0),
                lambda v: fmt(v, 0),
                higher_better=False,
            )

        def cost_text(values: dict[int, float]) -> str:
            return "&nbsp; ".join(f"{icon_html(data.icon_of(g), 16)}&nbsp;{fmt(v, 0)}" for g, v in values.items()) or "–"

        rows.append((t("routes.statCost"), cost_text(own_costs), cost_text(costs), 0.0))
        header = [label(""), label(f"<b>{t('routes.statBase')}</b>"), label(f"<b>{t('routes.statTemplate')}</b>")]
        for column, widget in enumerate(header):
            self.stats_grid.addWidget(widget, 0, column)
        for row, (name, a, b, diff) in enumerate(rows, start=1):
            value = label(b)
            if diff:
                value.setStyleSheet(f"color: {theme.GREEN if diff > 0 else theme.RED};")
            name_label = label(name, "dim")
            name_label.setMinimumWidth(name_label.sizeHint().width())
            self.stats_grid.addWidget(name_label, row, 0)
            self.stats_grid.addWidget(label(a), row, 1)
            self.stats_grid.addWidget(value, row, 2)
        self.stats_grid.setColumnStretch(3, 1)


# ---------------------------------------------------------------------- fleet page


def upkeep_text(ctx: AppContext, upkeep: dict[int, float]) -> str:
    """Upkeep as text: "50 Denarii, 7 Libertus Workforce"."""
    return ", ".join(f"{fmt(v, 0)} {ctx.i18n.loca(ctx.data.asset(g), str(g))}" for g, v in upkeep.items())


class FleetPage(QWidget):
    """Ship templates (ship, modules, captain) with their values, and the effects reaching all ships. Works on the
    plan ``plan()`` returns and reports changes through ``changed()`` - the trade routes use the plan's fleet, the
    Workshop a sandbox that does not touch the calculator."""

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
        self.new_button.clicked.connect(self._new_template)
        self.edit_button.clicked.connect(self._edit_template)
        self.copy_button.clicked.connect(self._copy_template)
        self.delete_button.clicked.connect(self._delete_template)
        for button in (self.new_button, self.edit_button, self.copy_button, self.delete_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        buttons.addStretch(1)
        root.addLayout(buttons)
        self.fleet = _table(10)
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
        self.fleet.setHorizontalHeaderLabels(
            [
                t("routes.templateName"),
                t("routes.ship"),
                t("routes.modulesShort"),
                t("routes.captain"),
                t("routes.speed"),
                t("routes.capacity"),
                t("routes.windSpeed"),
                t("routes.riverSpeed"),
                t("routes.transferSpeed"),
                t("routes.upkeep"),
            ]
        )
        self.fleet_hint.setText(t("routes.fleetHint"))
        river = self.fleet.horizontalHeaderItem(7)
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
            table.setItem(row, 1, _item(self.ctx.i18n.loca(ship) if ship else "?", self.icons.icon(ship.get("icon") if ship else None, 24)))
            names: dict[str, int] = {}
            for guid in template.modules:
                module = modules.get(str(guid))
                module_name = self.ctx.i18n.loca(module) if module else str(guid)
                names[module_name] = names.get(module_name, 0) + 1
            table.setItem(row, 2, _item(", ".join(f"{n}× {k}" if n > 1 else k for k, n in names.items()) or "–"))
            captain = captains.get(template.captain or -1)
            captain_text = self.ctx.i18n.loca(captain) if captain else "–"
            if captain and template.boosted:
                captain_text += f" ({t('routes.boosted')})"
            table.setItem(row, 3, _item(captain_text, self.icons.icon(captain.get("icon"), 24) if captain else None))
            if stats:
                table.setItem(row, 4, _item(fmt(stats.speed, 2)))
                table.setItem(row, 5, _item(f"{stats.slots} × {fmt(stats.stack, 0)} t"))
                wind = f"{fmt(stats.average_speed, 2)} ({fmt(stats.speed_at(stats.good_factor), 2)} – {fmt(stats.speed_at(stats.bad_factor), 2)})"
                table.setItem(row, 6, _item(wind))
                # the Nile channels of Aegyptus: the current instead of the wind (Nile ships are fast there)
                river = f"{fmt(stats.base_speed * stats.along_speed, 2)} – {fmt(stats.base_speed * stats.against_speed, 2)}"
                table.setItem(row, 7, _item(river))
                table.setItem(row, 8, _item(fmt(stats.transfer * 100, 0) + "%"))
                upkeep, _ = template_upkeep(self.ctx.data, template, self.plan())
                data = self.ctx.data
                cell = label("&nbsp; ".join(f"{icon_html(data.icon_of(g), 18)}&nbsp;{fmt(v, 0)}" for g, v in upkeep.items()) or "–")
                cell.setToolTip(upkeep_text(self.ctx, upkeep))
                table.setCellWidget(row, 9, cell)
        table.resizeColumnsToContents()
        widths = [w.sizeHint().width() for r in range(table.rowCount()) if (w := table.cellWidget(r, 9)) is not None]
        if widths:
            table.setColumnWidth(9, max(table.columnWidth(9), max(widths) + 12))
        table.horizontalHeader().setStretchLastSection(True)
        for button in (self.edit_button, self.copy_button, self.delete_button):
            button.setEnabled(bool(templates))
        self._fill_effects()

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
        ctx.planChanged.connect(self._plan_changed)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ pages

    def _routes_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        controls = QHBoxLayout()
        self.detour = QDoubleSpinBox()
        self.detour.setRange(100, 300)
        self.detour.setSuffix(" %")
        self.detour.setDecimals(0)
        self.detour_label = label("")
        controls.addWidget(self.detour_label)
        controls.addWidget(self.detour)
        controls.addStretch(1)
        self.detour.valueChanged.connect(self._settings_changed)
        root.addLayout(controls)
        self.summary = label("", "subtitle", wrap=True)
        root.addWidget(self.summary)
        self.routes = _table(_ROUTE_COLUMNS)
        self.routes.setIconSize(QSize(22, 22))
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
        return page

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
        for name in TEMPLATES:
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
        root.addLayout(controls)
        self.map_hint = label("", "dim", wrap=True)
        root.addWidget(self.map_hint)
        self.region_strip = TabStrip(["", "", ""], "subTab", stretch=False)
        self.region_strip.currentChanged.connect(lambda _: self._fill_map())
        root.addWidget(self.region_strip)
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
        root.addWidget(splitter, 1)
        return page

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
        self.detour_label.setText(t("routes.detour"))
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
        self.map_labels[1].setText(t("routes.mapSize"))
        self.map_dlc.setText(t("routes.mapDlc01"))
        self.map_hint.setText(t("routes.mapHint"))
        self.clear_slot.setText(t("routes.clearSlot"))
        regions = self.regions()
        self.region_strip.set_labels([self.region_name(r) for r in regions] + [""] * (3 - len(regions)))
        for index, button in enumerate(self.region_strip.buttons):
            button.setVisible(index < len(regions))
        self._dirty = True
        self.refresh()

    def _page_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.refresh()

    def _plan_changed(self) -> None:
        self._dirty = True
        if self.isVisible():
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
        self.map_dlc.setChecked(plan.map.dlc01)
        self.map_dlc.setVisible(1 not in self.ctx.disabled_dlcs)
        self._filling = False
        self._dirty = False
        page = self.stack.currentIndex()
        if page == 0:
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
        if self.isVisible():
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
        engine = self.ctx.engine()
        return plan_routes(engine, engine.solve())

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
                f"{icon_html(self.ctx.data.icon_of(p), 20)}&nbsp;{fmt(v, 2)}" for p, v in sorted(route.goods.items(), key=lambda kv: -kv[1])
            )
            goods_label = QLabel(goods)
            goods_label.setToolTip("\n".join(f"{self.ctx.name(p)}: {fmt(v, 2)} t/min" for p, v in route.goods.items()))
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
                load = "&nbsp; ".join(f"{icon_html(self.ctx.data.icon_of(p), 20)}&nbsp;{fmt(v, 0)}&nbsp;t" for p, v in route.loads.items())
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
        # the loads take the free width, the goods their icons and amounts
        table.horizontalHeader().setSectionResizeMode(_ROUTE_COLUMNS - 1, QHeaderView.ResizeMode.Stretch)
        table.resizeRowsToContents()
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
        harbours = [supplier_island(plan, f"{GOVERNOR_PREFIX}{guid}") for guid in plan.governor_sources]
        islands = [i for i in (*plan.islands, *harbours) if i is not None and self.island_region(i) == region]
        positions = map_positions(self.ctx.data, plan, region)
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
        # one island per slot: whoever was there before loses it
        for other in (*self.ctx.plan.islands, *self.ctx.plan.governor_sources.values()):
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
