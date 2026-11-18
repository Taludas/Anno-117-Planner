"""Wiki: the Island Atlas and the map template database (data: ``island_atlas.json`` from the island and template
files of the game, plus the hand-measured atlas values of Latium and Albion).

Island Atlas: one card per island of a region (artwork / tile map, total tiles, coasts, buildability, houses). The colours
of Latium and Albion come from the reference atlas (``ratings`` of an island). The islands it does not rate (Aegyptus,
the extra large ones) compare a value with the islands of the same region and size: the best third green, the middle
yellow, the last red; coasts by their number of coast tiles, buildability by the grade (two parts in Albion and Aegyptus:
land and swamp / Nile bank).

Map templates: per map type and island size the island slots of Latium (with and without the Prophecies of Ash
enlargement), Albion and the fixed Aegyptus map, drawn as the game shows the map (a diamond), with the number of islands
per size and the average buildable tiles they bring (islands of a size: the average of the atlas)."""

from __future__ import annotations

import html
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QRegion,
    QShortcut,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.ui import theme
from paxplanner.ui.widgets import FlowLayout, Icons, TabStrip, clear_layout, fmt, label

Json = dict[str, Any]

SIZES = ("Continental", "XL", "Large", "Medium", "Small")
SIZE_LETTERS = {"Continental": "C", "XL": "XL", "Large": "L", "Medium": "M", "Small": "S"}
GOOD, MIDDLE, BAD = "#c6efce", "#ffeb9c", "#ffc7ce"  # rating colours (dark text on them)
RATING_TEXT = "#1a1a1a"
SEA = "#5b7f8f"  # card background of the artwork
# markings of the tile types, the colours of the tile maps
TILE_MARKS = {"dry": "#d6ba84", "marsh": "#80763e", "fertile": "#689640", "riverbank": "#307062"}
# map templates: fills and borders of the island slots
SLOT_DARK, SLOT_LIGHT = "#1f0510", "#e8c9b0"
BORDER_NORMAL, BORDER_STARTER, BORDER_VOLCANIC = "#3aa89a", "#8fce2e", "#e8821e"
BORDER_TRADER, BORDER_RAIDER = "#b07cd0", "#c84848"
BORDER_WIDTH = 3.0
TABLE_ROW = 30  # height of a row of the tables below the maps
TABLE_ROWS = 7  # the most rows a table has: all tables start at one height
TABLE_COLUMNS = 3  # name and two variants of a map
# the labels of the Aegyptus pieces: as on the slots of the other regions (text, parchment on dark)
EGYPT_LABELS = {
    "large": ("L", True),
    "medium": ("M", False),
    "small": ("S", False),
    "village": ("trader", False),
    "trader": ("trader", False),
    "sector": ("trader", False),
    "pirate": ("raider", False),
}
ZOOM_RANGE = (0.05, 16.0)
TILES_PER_HOUSE = 12  # Aegyptus: tiles per residence on dry and fertile land (no houses on the Nile bank)
GRADES = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}
CARD_WIDTH = 270
IMAGE_SIZE = 240
# Aegyptus: the island size option swaps the first k islands of a shuffled list for their smaller version
# (Anno 117 Seed Finder, EgyptGenerator: Large map 2 of the 8 larges, Medium 4 larges + 2 mediums, Small 6 + 4)
EGYPT_SWITCHABLE = {
    "large": ["large_08", "large_07", "large_06", "large_10", "large_03", "large_05", "large_01", "large_02"],
    "medium": ["medium_02", "medium_04", "medium_03", "medium_01"],
}
EGYPT_SWAPS = {"Large": (2, 0), "Medium": (4, 2), "Small": (6, 4)}
# Aegyptus: values rated by hand against the thirds (the reference atlas does not cover this region)
_EGYPT = "egypt_dlc_03_valley_"
EGYPT_RATED = {
    "tiles": {f"{_EGYPT}large_03": MIDDLE, f"{_EGYPT}large_09": MIDDLE},
    "riverbank": {f"{_EGYPT}medium_02": MIDDLE, f"{_EGYPT}large_04": MIDDLE},
    "coast": {f"{_EGYPT}medium_01": BAD, f"{_EGYPT}medium_02": GOOD, f"{_EGYPT}medium_04": BAD},
}
# Aegyptus: smaller versions without a group of their own to rate against take the colours of their normal version
# (small_04_layer01, since game update 3.0.1 the only small one; it differs little from small_04)
EGYPT_COPIED = {f"{_EGYPT}small_04_layer01": f"{_EGYPT}small_04"}


def with_copies(colours: dict[str, str]) -> dict[str, str]:
    """The colours plus those of ``EGYPT_COPIED`` taken from the normal version."""
    return {**colours, **{copy: colours[base] for copy, base in EGYPT_COPIED.items() if base in colours}}


RATING_COLOURS = {"good": GOOD, "middle": MIDDLE, "bad": BAD}


def grade_value(grades: list[str]) -> float | None:
    values = [GRADES[g] for g in grades if g in GRADES]
    return sum(values) / len(values) if values else None


def grade_colour(value: float | None) -> str | None:
    if value is None:
        return None
    return GOOD if value <= 2.0 else MIDDLE if value <= 3.0 else BAD


def total_tiles(island: Json) -> float:
    """The atlas' tiles: hand-measured (Latium: land; Albion: land + swamp), Aegyptus from the island files (dry +
    fertile ground + Nile bank)."""
    manual = island.get("manual") or {}
    auto = island["auto"]
    if island["region"] == "Egyptian":
        return float(auto["dry"] + auto["fertile"] + auto["riverbank"])
    if manual.get("tiles"):
        return float(manual["tiles"])
    return float(auto["dry"] + auto["marsh"])


def file_tiles(island: Json) -> int:
    """Buildable land tiles in the island files (Latium: dry; Albion: dry + marsh; Aegyptus: dry + fertile + bank)."""
    auto = island["auto"]
    return auto["dry"] + auto["marsh"] + auto["fertile"] + auto["riverbank"]


def coast_score(island: Json) -> float:
    """The number of coast tiles (hand-measured), else the coast line of the island files."""
    manual = island.get("manual") or {}
    return float(manual.get("coastTiles") or island["auto"]["coastLine"])


def houses(island: Json) -> float:
    manual = island.get("manual") or {}
    if manual.get("houses"):
        return float(manual["houses"])
    auto = island["auto"]
    return (auto["dry"] + auto["fertile"]) / TILES_PER_HOUSE


def rated(island: Json, key: str, computed: str | None) -> str | None:
    """The reference atlas' colour of a value (a value it leaves plain stays plain), else the computed one."""
    ratings = island.get("ratings")
    return computed if ratings is None else RATING_COLOURS.get(ratings.get(key))


def terciles(islands: list[Json], value: Callable[[Json], float]) -> dict[str, str]:
    """Rating colour per island within its region and size (the smaller versions among themselves): best third,
    middle, last third."""
    groups: dict[tuple[str, str, bool], list[Json]] = defaultdict(list)
    for island in islands:
        groups[(island["region"], island["size"], bool(island.get("variantOf")))].append(island)
    result: dict[str, str] = {}
    for members in groups.values():
        if len(members) < 3:
            continue
        ranked = sorted(members, key=value, reverse=True)
        n = len(ranked)
        for rank, island in enumerate(ranked):
            result[island["file"]] = GOOD if rank < n / 3 else MIDDLE if rank < 2 * n / 3 else BAD
    return result


def size_averages(islands: list[Json], with_dlc01: bool) -> dict[tuple[str, str], float]:
    """Average atlas tiles per region and size: the base game's islands, or with Prophecies of Ash its volcanic
    islands as well (they join the island pools)."""
    sums: dict[tuple[str, str], list[float]] = defaultdict(list)
    for island in islands:
        if island.get("variantOf") or (island.get("dlc") == "DLC01" and not with_dlc01):
            continue
        sums[(island["region"], island["size"])].append(total_tiles(island))
    return {k: sum(v) / len(v) for k, v in sums.items() if v}


def atlas_style() -> str:
    """The cells of the atlas: one sheet on each page, the widgets choose by name and property."""
    border = f"border: 1px solid {theme.GOLD_SOFT};"
    rules = [
        f"QLabel#atlasName {{ {border} padding: 5px 8px; }}",
        f"QLabel#atlasValue {{ {border} padding: 5px; }}",
        f"QLabel#atlasRule {{ {border} padding: 3px 10px; }}",
        f"QLabel#atlasCell {{ {border} padding: 2px 8px; }}",
        f"QWidget#atlasCarousel, QWidget#atlasCarousel QLabel, QWidget#atlasCarousel QToolButton {{ background: {SEA}; border-radius: 4px; }}",
        f"QToolButton#atlasArrow {{ color: {theme.PARCHMENT}; font-size: 20pt; border: none; }}",
        f"QPushButton#atlasToggle:checked {{ background: {theme.BURGUNDY}; color: {theme.PARCHMENT}; }}",
        f"QPushButton#atlasNoVariant {{ text-decoration: line-through; color: {theme.FG_DIM}; }}",
    ]
    rules += [f'QLabel#atlasName[mark="{colour[1:]}"] {{ border-left: 7px solid {colour}; }}' for colour in TILE_MARKS.values()]
    rules += [
        f'QLabel#atlasValue[rating="{colour[1:]}"] {{ background: {colour}; color: {RATING_TEXT}; }}' for colour in (GOOD, MIDDLE, BAD)
    ]
    return "\n".join(rules)


# ---------------------------------------------------------------------- island cards


class ClickLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class ImageView(QGraphicsView):
    """Zooms with the wheel around the mouse, moves when dragged."""

    def __init__(self, scene: QGraphicsScene, zoomed: Callable[[], None]):
        super().__init__(scene)
        self.zoomed = zoomed
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(SEA))

    def zoom(self) -> float:
        return self.transform().m11()

    def wheelEvent(self, event) -> None:
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        if ZOOM_RANGE[0] <= self.zoom() * factor <= ZOOM_RANGE[1]:
            self.scale(factor, factor)
            self.zoomed()


class ImageWindow(QDialog):
    """An island's picture in its full resolution: zoom, move, copy to the clipboard, save."""

    def __init__(self, parent: QWidget, ctx: AppContext, title: str, pixmap: QPixmap):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.ctx = ctx
        self.title = title
        self.pixmap = pixmap
        t = ctx.t
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        bar = QHBoxLayout()
        fit, full, copy, save = (
            QPushButton(t("atlas.zoomFit")),
            QPushButton("100 %"),
            QPushButton(t("research.copy")),
            QPushButton(t("research.save")),
        )
        self.percent = label("", "dim")
        hint = label(t("atlas.imageHelp"), "dim")
        for widget in (fit, full, self.percent):
            bar.addWidget(widget)
        bar.addStretch(1)
        bar.addWidget(hint)
        bar.addStretch(1)
        bar.addWidget(copy)
        bar.addWidget(save)
        layout.addLayout(bar)
        scene = QGraphicsScene(self)
        self.item = QGraphicsPixmapItem(pixmap)
        scene.addItem(self.item)
        self.view = ImageView(scene, self._zoomed)
        layout.addWidget(self.view, 1)
        fit.clicked.connect(self.fit)
        full.clicked.connect(self.actual_size)
        copy.clicked.connect(self.copy)
        save.clicked.connect(self.save)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Copy), self).activated.connect(self.copy)
        screen = self.screen().availableGeometry()
        self.resize(int(screen.width() * 0.7), int(screen.height() * 0.8))
        self._fitted = False

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._fitted:
            self._fitted = True
            self.fit()

    def _zoomed(self) -> None:
        zoom = self.view.zoom()
        self.percent.setText(f"{zoom * 100:.0f} %")
        # the tile maps stay crisp when zoomed in
        mode = Qt.TransformationMode.SmoothTransformation if zoom < 1.0 else Qt.TransformationMode.FastTransformation
        self.item.setTransformationMode(mode)

    def fit(self) -> None:
        self.view.fitInView(self.item, Qt.AspectRatioMode.KeepAspectRatio)
        self._zoomed()

    def actual_size(self) -> None:
        self.view.resetTransform()
        self._zoomed()

    def copy(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setPixmap(self.pixmap)

    def save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self.ctx.t("research.save"), f"{self.title}.png", "PNG (*.png)")
        if path:
            self.pixmap.save(path)


class ImageCarousel(QWidget):
    """Artwork / tile map of an island with arrows and dots; a click opens the picture in full size."""

    def __init__(self, view: IslandAtlasPage, title: str, images: list[tuple[str, str]], start: int = 0):
        super().__init__()
        self.view = view
        self.title = title
        self.images = images  # (card picture, full size picture)
        self.index = min(start, max(0, len(images) - 1))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.left, self.right = QToolButton(), QToolButton()
        for button, text, step in ((self.left, "‹", -1), (self.right, "›", 1)):
            button.setText(text)
            button.setAutoRaise(True)
            button.setObjectName("atlasArrow")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, s=step: self.step(s))
        self.picture = ClickLabel()
        self.picture.setFixedSize(IMAGE_SIZE - 40, IMAGE_SIZE - 40)
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.picture.setToolTip(view.ctx.t("atlas.openFull"))
        self.picture.clicked.connect(self.open_full)
        row.addWidget(self.left)
        row.addWidget(self.picture, 1)
        row.addWidget(self.right)
        layout.addLayout(row)
        self.dots = QLabel()
        self.dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.dots)
        self.setObjectName("atlasCarousel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        visible = len(self.images) > 1
        self.left.setVisible(visible)
        self.right.setVisible(visible)
        self.show_current()

    def step(self, delta: int) -> None:
        if self.images:
            self.index = (self.index + delta) % len(self.images)
            self.show_current()

    def show_current(self) -> None:
        if not self.images:
            return
        pixmap = self.view.island_pixmap(self.images[self.index][0])
        self.picture.setPixmap(
            pixmap.scaled(self.picture.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        self.dots.setText(" ".join("●" if i == self.index else "○" for i in range(len(self.images))) if len(self.images) > 1 else "")

    def open_full(self) -> None:
        if self.images:
            pixmap = QPixmap(str(self.view.ctx.data.directory / self.images[self.index][1]))
            if not pixmap.isNull():
                ImageWindow(self.view, self.view.ctx, self.title, pixmap).show()


class IslandBody(QWidget):
    """The picture and the values of one island version."""

    def __init__(self, view: IslandAtlasPage, island: Json, title: str):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        files = island.get("images") or {}
        images = []
        if files.get("art"):
            images.append((files["art"], files.get("artFull") or files["art"]))
        if files.get("tiles"):
            images.append((files["tiles"], files["tiles"]))
        layout.addWidget(ImageCarousel(view, title, images, view.image_mode))
        grid = QGridLayout()
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        for row, (name, value, colour, tip, mark) in enumerate(view.rows(island)):
            # the looks come from the style sheet of the page (one sheet per label would take long on many cards)
            name_cell = label(name, "atlasName")
            value_cell = label(value, "atlasValue")
            value_cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if mark:
                name_cell.setProperty("mark", mark[1:])
            if colour:
                value_cell.setProperty("rating", colour[1:])
            if tip:
                name_cell.setToolTip(tip)
                value_cell.setToolTip(tip)
            grid.addWidget(name_cell, row, 0)
            grid.addWidget(value_cell, row, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        layout.addLayout(grid)
        layout.addStretch(1)


class IslandCard(QFrame):
    """One island; an island with a smaller version (Aegyptus) holds both, switched with a toggle."""

    def __init__(self, view: IslandAtlasPage, island: Json, smaller: Json | None = None):
        super().__init__()
        self.setObjectName("panel")
        self.setFixedWidth(CARD_WIDTH)
        t = view.ctx.t
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)
        head = QHBoxLayout()
        region = view.region_info(island["region"])
        icon = QLabel()
        icon.setPixmap(view.icons.pixmap(region.get("icon"), 26))
        head.addWidget(icon)
        name = island["short"].replace("dlc01_", "")
        name = t("atlas.cinis") if island["size"] == "Continental" else name
        title = label(name)
        title.setFont(QFont(theme.TITLE_FONT, 12, QFont.Weight.Bold))
        head.addWidget(title, 1)
        if island.get("dlc"):
            # the DLC's logo, its name in the tooltip
            from paxplanner.ui.wiki_items import origin_logo  # (the Item Inspector imports the Workshop)

            logo, dlc_name = origin_logo(view.ctx, island["dlc"])
            dlc = QLabel()
            dlc.setPixmap(view.icons.pixmap(logo, 26))
            dlc.setToolTip(dlc_name)
            head.addWidget(dlc)
        if island.get("starter"):
            star = label("★")
            star.setStyleSheet(f"color: {theme.GOLD};")
            star.setToolTip(t("atlas.starterTip"))
            head.addWidget(star)
        layout.addLayout(head)
        self.stack = QStackedWidget()
        self.stack.addWidget(IslandBody(view, island, name))
        if smaller is not None:
            toggle = QPushButton(t("atlas.smallVariant"))
            toggle.setCheckable(True)
            toggle.setObjectName("atlasToggle")
            toggle.setToolTip(t("atlas.smallVariantTip"))
            toggle.toggled.connect(lambda on: self.stack.setCurrentIndex(1 if on else 0))
            layout.addWidget(toggle)
            self.stack.addWidget(IslandBody(view, smaller, f"{name} ({t('atlas.smallVariant')})"))
        elif island["region"] == "Egyptian":
            # all cards of the region look alike: this island has no smaller version
            toggle = QPushButton(t("atlas.smallVariant"))
            toggle.setObjectName("atlasNoVariant")
            toggle.setEnabled(False)
            toggle.setToolTip(t("atlas.noSmallVariant"))
            layout.addWidget(toggle)
        layout.addWidget(self.stack)


class IslandAtlasPage(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: Json):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.islands: list[Json] = data.get("islands", [])
        found = {i["region"] for i in self.islands}
        self.regions = [r for r in ctx.data.regions.values() if r.get("id") in found]
        self.image_mode = int(ctx.settings.get("atlas_image", 0) or 0)
        self._pixmaps: dict[str, QPixmap] = {}
        self.setStyleSheet(atlas_style())
        self.tile_colours = with_copies({**terciles(self.islands, total_tiles), **EGYPT_RATED["tiles"]})
        self.coast_colours = with_copies({**terciles(self.islands, coast_score), **EGYPT_RATED["coast"]})
        self.part_colours = {
            "dry": with_copies(terciles(self.islands, lambda i: float(i["auto"]["dry"]))),
            "fertile": with_copies(terciles(self.islands, lambda i: float(i["auto"]["fertile"]))),
            "riverbank": with_copies({**terciles(self.islands, lambda i: float(i["auto"]["riverbank"])), **EGYPT_RATED["riverbank"]}),
            "land": terciles(self.islands, lambda i: float((i.get("manual") or {}).get("land") or 0.0)),
            "swamp": terciles(self.islands, lambda i: float((i.get("manual") or {}).get("swamp") or 0.0)),
        }
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        self.region_tabs = TabStrip([""] * len(self.regions), "subTab", stretch=False)
        for button, region in zip(self.region_tabs.buttons, self.regions):
            button.setIcon(icons.icon(region.get("icon"), 22))
            button.setIconSize(QSize(22, 22))
        self.region_tabs.currentChanged.connect(lambda _: self.refresh())
        top.addWidget(self.region_tabs)
        top.addSpacing(16)
        self.size_tabs = TabStrip(["", "", "", "", "", ""], "subTab", stretch=False)
        self.size_tabs.currentChanged.connect(lambda _: self.refresh())
        top.addWidget(self.size_tabs)
        top.addStretch(1)
        self.mode_button = QPushButton()
        self.mode_button.clicked.connect(self._toggle_mode)
        top.addWidget(self.mode_button)
        root.addLayout(top)
        self.explain = label("", "dim", wrap=True)
        self.explain.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(self.explain)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.sections = QVBoxLayout(body)
        self.sections.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.sections.setSpacing(10)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        self.slot_rules: Json = data.get("slotRules", {})
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ data

    def region_info(self, region_id: str) -> Json:
        return next((r for r in self.ctx.data.regions.values() if r.get("id") == region_id), {})

    def island_pixmap(self, path: str | None) -> QPixmap:
        if not path:
            return QPixmap()
        if path not in self._pixmaps:
            self._pixmaps[path] = QPixmap(str(self.ctx.data.directory / path))
        return self._pixmaps[path]

    def rows(self, island: Json) -> list[tuple[str, str, str | None, str, str | None]]:
        """(name, value, rating colour, tooltip, tile type marking) of the card's table."""
        t = self.ctx.t
        manual = island.get("manual") or {}
        auto = island["auto"]
        region = island["region"]
        rows: list[tuple[str, str, str | None, str, str | None]] = []
        files = file_tiles(island)
        total = total_tiles(island)
        if region == "Egyptian":
            rows.append((t("atlas.totalTiles"), fmt(total, 0), self.tile_colours.get(island["file"]), t("atlas.egyptTilesTip"), None))
            rows.append(
                (
                    t("atlas.dryTiles"),
                    fmt(auto["dry"], 0),
                    self.part_colours["dry"].get(island["file"]),
                    t("atlas.dryTilesTip"),
                    TILE_MARKS["dry"],
                )
            )
            rows.append(
                (
                    t("atlas.fertileTiles"),
                    fmt(auto["fertile"], 0),
                    self.part_colours["fertile"].get(island["file"]),
                    t("atlas.fertileTilesTip"),
                    TILE_MARKS["fertile"],
                )
            )
            rows.append(
                (
                    t("atlas.riverbankTiles"),
                    fmt(auto["riverbank"], 0),
                    self.part_colours["riverbank"].get(island["file"]),
                    t("atlas.riverbankTilesTip"),
                    TILE_MARKS["riverbank"],
                )
            )
        else:
            compare = t("atlas.filesCompare", files=fmt(files, 0), diff=fmt((files / total - 1) * 100 if total else 0, 1, sign=True))
            if region == "Celtic":
                land, swamp = manual.get("land"), manual.get("swamp")
                rows.append(
                    (
                        t("atlas.landTiles"),
                        fmt(land, 0) if land is not None else "–",
                        rated(island, "land", self.part_colours["land"].get(island["file"]) if land is not None else None),
                        t("atlas.landFiles", files=fmt(auto["dry"], 0)),
                        TILE_MARKS["dry"],
                    )
                )
                rows.append(
                    (
                        t("atlas.swampTiles"),
                        fmt(swamp, 0) if swamp is not None else "–",
                        rated(island, "swamp", self.part_colours["swamp"].get(island["file"]) if swamp is not None else None),
                        t("atlas.swampFiles", files=fmt(auto["marsh"], 0)),
                        TILE_MARKS["marsh"],
                    )
                )
            rows.append(
                (
                    t("atlas.totalTiles"),
                    fmt(total, 0),
                    rated(island, "total", self.tile_colours.get(island["file"])),
                    t("atlas.totalTilesTip") + "<br><br>" + compare,
                    None,
                )
            )
        coast_tip = t("atlas.coastFiles", coasts=auto["coasts"], line=fmt(auto["coastLine"], 0))
        if manual.get("coasts") is not None:
            value = f"{manual['coasts']}/{fmt(manual['coastTiles'], 1)}"
            if manual.get("notes"):
                notes = []
                if manual.get("deadTiles"):
                    notes.append(t("atlas.deadTiles"))
                if manual.get("diagonal"):
                    notes.append(t("atlas.diagonal"))
                coast_tip = ", ".join(notes) + "<br><br>" + coast_tip
            coast_tip = t("atlas.coastsTip") + "<br><br>" + coast_tip
        else:
            value = f"{auto['coasts']}/{fmt(auto['coastLine'], 0)}"
            coast_tip = t("atlas.coastsTip") + "<br><br>" + t("atlas.coastsAuto")
        rows.append((t("atlas.coasts"), value, rated(island, "coast", self.coast_colours.get(island["file"])), coast_tip, None))
        grades = [g for g in manual.get("grades") or []]
        shown = " / ".join(g or "–" for g in grades) if grades else "–"
        tip_key = {"Celtic": "atlas.buildabilityAlbion", "Egyptian": "atlas.buildabilityEgypt"}.get(region, "atlas.buildabilityLatium")
        # which grade belongs to which part of the island
        parts = t(f"atlas.gradeParts.{region}") if region in ("Celtic", "Egyptian") else ""
        name = t("atlas.buildability")
        if parts:
            name += f"<br><span style='font-size:8pt; color:{theme.FG_DIM}'>{html.escape(parts)}</span>"
        grade = rated(island, "build", grade_colour(grade_value(grades)))
        rows.append((name, shown, grade, t("atlas.buildabilityTip") + "<br><br>" + t(tip_key), None))
        house_tip = {"Roman": "atlas.housesLatium", "Celtic": "atlas.housesAlbion"}.get(region, "atlas.housesEgypt")
        rows.append((t("atlas.maxHouses"), fmt(houses(island), 0), None, t(house_tip, tiles=TILES_PER_HOUSE), None))
        return rows

    def _marsh_table(self, region: str, sizes: list[str]) -> QHBoxLayout | None:
        """Albion: the marsh slots per island size. They are fixed: no map setting changes them."""
        counts: dict[str, list[int]] = defaultdict(list)
        for island in self.islands:
            if island["region"] == region and not island.get("variantOf"):
                counts[island["size"]].append(int(((island["auto"].get("slots") or {}).get("marsh") or {}).get("fixed", 0)))
        if not any(any(values) for values in counts.values()):
            return None
        t = self.ctx.t
        grid = QGridLayout()
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        for column, text in enumerate((t("atlas.slots.marsh"), t("atlas.slotsFixed"))):
            cell = label(text, "atlasRule")
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(cell, 0, column)
        for row, size in enumerate((s for s in sizes if s in counts), start=1):
            grid.addWidget(label(t(f"atlas.size.{size}"), "atlasRule"), row, 0)
            low, high = min(counts[size]), max(counts[size])
            cell = label(f"{low} – {high}" if low != high else str(low), "atlasRule")
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(cell, row, 1)
        box = QHBoxLayout()
        box.addLayout(grid)
        note = label(t("atlas.slotsMarshTip"), "dim", wrap=True)
        note.setMaximumWidth(280)
        box.addWidget(note, 0, Qt.AlignmentFlag.AlignTop)
        return box

    def _slot_rules_panel(self, region: str, sizes: list[str]) -> QFrame | None:
        """How many mountain / river slots the map generator activates per island size and raw material setting."""
        rules = self.slot_rules.get(region) or {}
        if not rules:
            return None
        t = self.ctx.t
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 8, 10, 10)
        note = t("atlas.slotRulesHint") + (" " + t("atlas.slotRulesEgypt") if region == "Egyptian" else "")
        layout.addWidget(label(note, "dim", wrap=True))
        tables = QHBoxLayout()
        tables.setSpacing(24)
        category = self.ctx.data.difficulty_category("RawMaterials") or {}
        options = {o["id"]: self.ctx.i18n.loca(o.get("loca"), o["id"]) for o in category.get("options", [])}
        levels = ("High", "Medium", "Low")
        for kind, by_size in rules.items():
            grid = QGridLayout()
            grid.setHorizontalSpacing(0)
            grid.setVerticalSpacing(0)
            head = t("atlas.slots.mine") if region == "Egyptian" else t(f"atlas.slots.{kind}")
            for column, text in enumerate([head, *(options.get(level, level) for level in levels)]):
                cell = label(text, "atlasRule")
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                grid.addWidget(cell, 0, column)
            for row, size in enumerate((s for s in sizes if s in by_size), start=1):
                grid.addWidget(label(t(f"atlas.size.{size}"), "atlasRule"), row, 0)
                for column, level in enumerate(levels, start=1):
                    low, high = by_size[size].get(level, [0, 0])
                    cell = label(f"{low} – {high}", "atlasRule")
                    cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    grid.addWidget(cell, row, column)
            tables.addLayout(grid)
            tables.setAlignment(grid, Qt.AlignmentFlag.AlignTop)
        marsh = self._marsh_table(region, sizes)
        if marsh is not None:
            tables.addLayout(marsh)
            tables.setAlignment(marsh, Qt.AlignmentFlag.AlignTop)
        tables.addStretch(1)
        layout.addLayout(tables)
        return panel

    # ------------------------------------------------------------------ view

    def _toggle_mode(self) -> None:
        self.image_mode = 1 - self.image_mode
        self.ctx.settings["atlas_image"] = self.image_mode
        self.ctx.save_settings()
        self.retranslate()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.region_tabs.set_labels([self.ctx.i18n.loca(r) for r in self.regions])
        self.size_tabs.set_labels([t("atlas.allSizes"), *(t(f"atlas.size.{s}") for s in SIZES)])
        self.mode_button.setText(t("atlas.showTiles") if self.image_mode == 0 else t("atlas.showArt"))
        self.refresh()

    def refresh(self) -> None:
        if not self.regions:
            return
        t = self.ctx.t
        region = self.regions[max(0, self.region_tabs.current())]["id"]
        size_index = self.size_tabs.current()
        sizes_here = {i["size"] for i in self.islands if i["region"] == region}
        for index, size in enumerate(SIZES, start=1):
            self.size_tabs.buttons[index].setVisible(size in sizes_here)
        size = SIZES[size_index - 1] if size_index > 0 else None
        if size is not None and size not in sizes_here:
            self.size_tabs.set_current(0)
            return
        paragraphs = [t("atlas.explain"), t(f"atlas.explain.{region}")]
        self.explain.setText("".join(f"<p style='margin:0 0 6px 0'>{html.escape(p)}</p>" for p in paragraphs if p))
        clear_layout(self.sections)
        here = [i for i in self.islands if i["region"] == region]
        smaller = {i["variantOf"]: i for i in here if i.get("variantOf")}
        main = [i for i in here if not i.get("variantOf")]
        present = [s for s in SIZES if any(i["size"] == s for i in main)]
        panel = self._slot_rules_panel(region, present)
        if panel is not None:
            self.sections.addWidget(panel)
        for current in present:
            if size is not None and current != size:
                continue
            # every size under its own heading
            self.sections.addWidget(label(t(f"atlas.size.{current}"), "section"))
            holder = QWidget()
            cards = FlowLayout(holder, h_spacing=12, v_spacing=12)
            for island in main:
                if island["size"] == current:
                    cards.addWidget(IslandCard(self, island, smaller.get(island["file"])))
            self.sections.addWidget(holder)


# ---------------------------------------------------------------------- map templates


class TemplateMap(QWidget):
    """A map template as the game draws the map: a diamond (corner (0, 0) at the bottom), island slots as squares with
    their size letter, traders / raider, the player start point and Cinis. Border colours: green = starting islands,
    orange = volcanic islands. Aegyptus is one fixed map: its pieces from the island files, in the colours of the slots.
    A drawn map is kept: switching back and forth only shows the pictures."""

    def __init__(self, directory: Any) -> None:
        super().__init__()
        self.directory = directory
        self.setMinimumSize(240, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.template: Json | None = None
        self.labels: dict[str, str] = {}
        self._overview: QImage | None = None
        self._overview_path: str | None = None
        self._pictures: dict[tuple[int, int, int], QPixmap] = {}  # template, width, height

    def set_template(self, template: Json | None, labels: dict[str, str]) -> None:
        if template is self.template and labels == self.labels:
            return
        if labels != self.labels:
            self._pictures.clear()
        self.template, self.labels = template, labels
        overview = (template or {}).get("overview") or {}
        if overview.get("image") != self._overview_path:
            self._overview_path = overview.get("image")
            self._overview = QImage(str(self.directory / self._overview_path)) if self._overview_path else None
        self.update()

    def paintEvent(self, event) -> None:
        template = self.template
        if not template:
            return
        key = (id(template), self.width(), self.height())
        if key not in self._pictures:
            if len(self._pictures) > 40:  # old window sizes
                self._pictures.clear()
            ratio = self.devicePixelRatioF()
            picture = QPixmap(int(self.width() * ratio), int(self.height() * ratio))
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(picture)
            self._draw(painter, template)
            painter.end()
            self._pictures[key] = picture
        p = QPainter(self)
        p.drawPixmap(0, 0, self._pictures[key])
        p.end()

    def _draw(self, p: QPainter, template: Json) -> None:
        size = float((template.get("size") or [2048])[0])
        playable = [float(v) for v in template.get("playable") or []]
        # Aegyptus: the land ends at the playable area (the rest of its 2560 map is open water)
        high = playable[2] + playable[0] if self._overview is not None and len(playable) == 4 else size
        margin = 6.0
        scale = min(self.width() - 2 * margin, self.height() - 2 * margin) / (2 * high)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        def project(x: float, y: float) -> QPointF:
            u, v = x - high / 2.0, y - high / 2.0
            return QPointF(cx + (u - v) * scale, cy - (u + v) * scale)

        def square(x0: float, y0: float, x1: float, y1: float) -> QPolygonF:
            return QPolygonF([project(x0, y0), project(x1, y0), project(x1, y1), project(x0, y1)])

        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.GOLD_SOFT), 1.5))
        p.setBrush(QColor("#4a6b78"))
        p.drawPolygon(square(0, 0, high, high))
        if self._overview is not None and not self._overview.isNull():
            # image pixel (i, j) = map (i * cell, j * cell): X = cx + s(x - y) - .., Y = cy - s(x + y) + ..
            cell = float(((template.get("overview") or {}).get("cell")) or 4)
            k = scale * cell
            p.save()
            p.setClipRegion(QRegion(square(0, 0, high, high).toPolygon()))
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setTransform(QTransform(k, -k, -k, -k, cx, cy + scale * high))
            p.drawImage(0, 0, self._overview)
            p.restore()
            self._egypt_labels(p, template, project, scale)
        elif len(playable) == 4:
            p.setPen(QPen(QColor("#2f5a8a"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(square(*playable))
        for element in template.get("elements", []):
            if element["type"] == "start":
                point = project(element["x"], element["y"])
                p.setPen(QPen(QColor("#9fd6ff"), 1.5))
                p.setBrush(QColor("#2f7fc4"))
                p.drawEllipse(point, 4, 4)
                continue
            if self._overview is not None:
                continue
            kind = element.get("kind")
            w = float(element.get("w", 256))
            inset = w * 0.06
            polygon = square(element["x"] + inset, element["y"] + inset, element["x"] + w - inset, element["y"] + w - inset)
            if kind == "trader":
                self._slot(p, polygon, self.labels.get("trader", "3RD"), SLOT_LIGHT, QColor(theme.BURGUNDY), 0.32, False, BORDER_TRADER)
            elif kind == "raider":
                self._slot(p, polygon, self.labels.get("raider", "RAIDER"), SLOT_LIGHT, QColor(theme.BURGUNDY), 0.22, False, BORDER_RAIDER)
            elif kind == "continental":
                self._slot(p, polygon, "C", SLOT_DARK, QColor(theme.GOLD), 0.55, True, BORDER_VOLCANIC)
            elif kind == "decoration":
                continue  # the campaign's landmarks (Stonehenge, the legion's eagle): nobody settles them
            else:
                island_size = element.get("size", "")
                letter = SIZE_LETTERS.get(island_size, "?")
                fill = theme.BURGUNDY if island_size == "XL" else SLOT_DARK if island_size == "Large" else SLOT_LIGHT
                text = QColor(theme.PARCHMENT) if island_size in ("XL", "Large") else QColor(theme.BURGUNDY)
                border = BORDER_STARTER if kind == "starter" else BORDER_VOLCANIC if kind == "volcanic" else BORDER_NORMAL
                self._slot(p, polygon, letter, fill, text, 0.42, True, border)

    def _egypt_labels(self, p: QPainter, template: Json, project: Callable[[float, float], QPointF], scale: float) -> None:
        """The labels on the Aegyptus pieces, as on the slots of the other regions: L, M, S, third parties and raiders."""
        for element in template.get("elements", []):
            entry = EGYPT_LABELS.get(element.get("role", ""))
            spot = element.get("label")
            if not entry or not spot:
                continue
            text, dark = entry
            word = self.labels.get(text)
            font = QFont(theme.TITLE_FONT, max(7, int(60 * scale)) if word else max(10, int(100 * scale)))
            font.setBold(not word)
            p.setFont(font)
            metrics = QFontMetricsF(font)
            shown = word or text
            width, height = metrics.horizontalAdvance(shown) + 2, metrics.height()
            centre = project(spot[0], spot[1])
            p.setPen(QColor(theme.PARCHMENT) if dark else QColor(theme.BURGUNDY))
            p.drawText(QRectF(centre.x() - width / 2, centre.y() - height / 2, width, height), Qt.AlignmentFlag.AlignCenter, shown)

    @staticmethod
    def _slot(p: QPainter, polygon: QPolygonF, text: str, fill: str, colour: QColor, size: float, bold: bool, border: str) -> None:
        p.setPen(QPen(QColor(border), BORDER_WIDTH))
        p.setBrush(QColor(fill))
        p.drawPolygon(polygon)
        rect = polygon.boundingRect()
        font = QFont(theme.TITLE_FONT, max(6, int(rect.height() * size * 0.55)))
        font.setBold(bold)
        p.setFont(font)
        p.setPen(colour)
        p.drawText(QRectF(rect), Qt.AlignmentFlag.AlignCenter, text)


class TemplateColumn(QFrame):
    """One region of a map template: the map (Latium: with and without Prophecies of Ash) and its numbers."""

    def __init__(self, page: MapTemplatesPage, region: Json):
        super().__init__()
        self.page = page
        self.setObjectName("panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(page.icons.pixmap(region.get("icon"), 30))
        head.addWidget(icon)
        head.addWidget(label(page.ctx.i18n.loca(region), "subtitle"), 1)
        layout.addLayout(head)
        row = QHBoxLayout()
        self.left, self.right = QToolButton(), QToolButton()
        for button, text, step in ((self.left, "‹", -1), (self.right, "›", 1)):
            button.setText(text)
            button.setAutoRaise(True)
            button.setObjectName("atlasArrow")
            button.clicked.connect(lambda _=False, s=step: self.step(s))
        self.map = TemplateMap(page.ctx.data.directory)
        row.addWidget(self.left)
        row.addWidget(self.map, 1)
        row.addWidget(self.right)
        layout.addLayout(row, 1)
        self.variant_label = label("", "dim")
        self.variant_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.variant_label.setFixedHeight(22)
        layout.addWidget(self.variant_label)
        # the same height everywhere: all tables start at one height below their maps
        holder = QWidget()
        holder.setFixedHeight(TABLE_ROW * TABLE_ROWS)
        self.table = QGridLayout(holder)
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setHorizontalSpacing(0)
        self.table.setVerticalSpacing(0)
        self.table.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(holder)
        # the cells exist from the start: a change of template only changes their texts
        self.cells: list[list[QLabel]] = []
        for row in range(TABLE_ROWS):
            cells = [label("", "atlasCell") for _ in range(TABLE_COLUMNS)]
            for column, cell in enumerate(cells):
                cell.setFixedHeight(TABLE_ROW)
                if column:
                    cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.hide()
                self.table.addWidget(cell, row, column)
            self.cells.append(cells)
        self.variants: list[tuple[str, Json]] = []
        self.index = 0

    def set_variants(self, variants: list[tuple[str, Json]], rows: list[tuple[str, list[str]]], headers: list[str]) -> None:
        self.variants = variants
        self.index = min(self.index, max(0, len(variants) - 1))
        several = len(variants) > 1
        self.left.setVisible(several)
        self.right.setVisible(several)
        self._show()
        lines = ([["", *headers]] if headers else []) + [[name, *values] for name, values in rows]
        for r, cells in enumerate(self.cells):
            texts = lines[r] if r < len(lines) else []
            for column, cell in enumerate(cells):
                if column < len(texts):
                    cell.setText(texts[column])
                cell.setVisible(column < len(texts))

    def step(self, delta: int) -> None:
        if self.variants:
            self.index = (self.index + delta) % len(self.variants)
            self._show()

    def _show(self) -> None:
        if not self.variants:
            self.map.set_template(None, {})
            self.variant_label.setText("")
            return
        name, template = self.variants[self.index]
        self.map.set_template(template, self.page.slot_labels())
        dots = " ".join("●" if i == self.index else "○" for i in range(len(self.variants))) if len(self.variants) > 1 else ""
        self.variant_label.setText(f"{name}  {dots}".strip())


class MapTemplatesPage(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: Json):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.templates: list[Json] = data.get("templates", [])
        self.islands: list[Json] = data.get("islands", [])
        self.averages = size_averages(self.islands, with_dlc01=False)
        self.averages_dlc01 = size_averages(self.islands, with_dlc01=True)
        types: dict[int, Json] = {}
        for template in self.templates:
            if template["region"] in ("Roman", "Celtic") and template.get("type") and not template.get("campaign"):
                types.setdefault(template["type"], template)
        self.types = list(types.values())
        # the campaign's maps of Latium and Albion: the last tab, without the island size option
        self.campaign = {tpl["region"]: tpl for tpl in self.templates if tpl.get("campaign")}
        self.sizes = ["Large", "Medium", "Small"]
        self.setStyleSheet(atlas_style())
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        self.type_tabs = TabStrip([""] * (len(self.types) + bool(self.campaign)), "subTab", stretch=False)
        self.type_tabs.currentChanged.connect(lambda _: self.refresh())
        top.addWidget(self.type_tabs)
        top.addSpacing(16)
        self.size_label = label("")
        top.addWidget(self.size_label)
        self.size_tabs = TabStrip([""] * len(self.sizes), "subTab", stretch=False)
        self.size_tabs.currentChanged.connect(lambda _: self.refresh())
        top.addWidget(self.size_tabs)
        top.addStretch(1)
        root.addLayout(top)
        self.explain = label("", "dim", wrap=True)
        self.explain.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(self.explain)
        columns = QHBoxLayout()
        self.columns: dict[str, TemplateColumn] = {}
        for region in ctx.data.regions.values():
            if region.get("id") in {t["region"] for t in self.templates}:
                column = TemplateColumn(self, region)
                self.columns[region["id"]] = column
                columns.addWidget(column, 1)
        root.addLayout(columns, 1)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def slot_labels(self) -> dict[str, str]:
        t = self.ctx.t
        return {"trader": t("atlas.slotTrader"), "raider": t("atlas.slotRaider")}

    def size_name(self, size: str) -> str:
        category = self.ctx.data.difficulty_category("StartSessionIslandSize") or {}
        option = next((o for o in category.get("options", []) if o.get("id") == size), None)
        return self.ctx.i18n.loca(option.get("loca"), size) if option else size

    def retranslate(self) -> None:
        t = self.ctx.t
        self.type_tabs.set_labels(
            [self.ctx.i18n.loca(tpl.get("typeLoca"), tpl["name"]) for tpl in self.types] + ([t("atlas.campaign")] if self.campaign else [])
        )
        category = self.ctx.data.difficulty_category("StartSessionIslandSize") or {}
        self.size_label.setText(self.ctx.i18n.loca(category.get("loca"), "") + ":")
        self.size_tabs.set_labels([self.size_name(s) for s in self.sizes])
        self.refresh()

    def is_campaign(self) -> bool:
        return bool(self.campaign) and self.type_tabs.current() == len(self.types)

    def counts(self, template: Json) -> dict[str, int]:
        result: dict[str, int] = defaultdict(int)
        for element in template.get("elements", []):
            if element["type"] != "island":
                continue
            role = element.get("role")
            if role is not None:  # Aegyptus piece
                if role in ("large", "medium", "small"):
                    result[role.capitalize()] += 1
            elif element.get("kind") in ("normal", "starter", "volcanic", "continental"):
                result[element.get("size", "Small")] += 1
        return result

    def average_tiles(self, region: str, counts: dict[str, int], with_dlc01: bool) -> float:
        averages = self.averages_dlc01 if with_dlc01 else self.averages
        return sum(n * averages.get((region, size), 0.0) for size, n in counts.items())

    def egypt_tiles(self, island_size: str) -> float:
        """Aegyptus: buildable tiles of the 18 islands; the smaller island sizes swap some islands for their smaller
        version (the expected value over the random choice)."""
        by_short = {i["short"]: i for i in self.islands if i["region"] == "Egyptian"}
        total = 0.0
        swaps = dict(zip(("large", "medium"), EGYPT_SWAPS.get(island_size, (0, 0))))
        for short, island in by_short.items():
            if island.get("variantOf"):
                continue
            tiles = total_tiles(island)
            kind = short.split("_")[0]
            switchable = EGYPT_SWITCHABLE.get(kind, [])
            smaller = by_short.get(short + "_layer01")
            if short in switchable and smaller is not None:
                share = swaps.get(kind, 0) / len(switchable)
                tiles = share * total_tiles(smaller) + (1 - share) * tiles
            total += tiles
        return total

    def refresh(self) -> None:
        if not self.types:
            return
        t = self.ctx.t
        campaign = self.is_campaign()
        kind = None if campaign else self.types[max(0, self.type_tabs.current())]["type"]
        size = self.sizes[max(0, self.size_tabs.current())]
        self.size_label.setVisible(not campaign)
        self.size_tabs.setVisible(not campaign)
        paragraphs = (t("atlas.templatesExplain"), t("atlas.templatesExplainCampaign" if campaign else "atlas.templatesExplainEgypt"))
        self.explain.setText("".join(f"<p style='margin:0 0 4px 0'>{html.escape(p)}</p>" for p in paragraphs))
        size_rows = [
            ("XL", "atlas.islandsXL"),
            ("Large", "atlas.islandsLarge"),
            ("Medium", "atlas.islandsMedium"),
            ("Small", "atlas.islandsSmall"),
        ]
        for region, column in self.columns.items():
            if region == "Egyptian":
                template = next((tpl for tpl in self.templates if tpl["region"] == region), None)
            elif campaign:
                template = self.campaign.get(region)
            else:
                template = next(
                    (
                        tpl
                        for tpl in self.templates
                        if tpl["region"] == region and tpl.get("type") == kind and tpl["islandSize"] == size and not tpl.get("campaign")
                    ),
                    None,
                )
            if template is None:
                column.set_variants([], [], [])
                continue
            variants: list[tuple[str, Json]] = []
            if template.get("dlc01"):
                variants.append((t("atlas.withDlc01"), template["dlc01"]))
            variants.append((t("atlas.vanilla") if template.get("dlc01") else "", template))
            sets = [self.counts(v) for _, v in variants]
            rows: list[tuple[str, list[str]]] = []
            if any(c.get("Continental") for c in sets):
                rows.append((t("atlas.islandsContinental"), [str(c["Continental"]) if c.get("Continental") else "–" for c in sets]))
            for key, text in size_rows:
                if region != "Roman" and key == "XL":
                    continue
                rows.append((t(text), [str(c.get(key, 0)) if c.get(key) else "–" for c in sets]))
            if region == "Egyptian":
                rows.append((t("atlas.avgTiles"), [fmt(self.egypt_tiles(size), 0)]))
            else:
                with_dlc = [name == t("atlas.withDlc01") for name, _ in variants]
                rows.append((t("atlas.avgTiles"), [fmt(self.average_tiles(region, c, d), 0) for c, d in zip(sets, with_dlc)]))
            headers = [name for name, _ in variants] if len(variants) > 1 else []
            column.set_variants(variants, rows, headers)


# ---------------------------------------------------------------------- the page


class AtlasView(QWidget):
    """Wiki page with two sub pages: the Island Atlas and the map templates."""

    def __init__(self, ctx: AppContext, icons: Icons, data: Json):
        super().__init__()
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        self.strip = TabStrip(["", ""], "subTab", stretch=False)
        layout.addWidget(self.strip)
        self.stack = QStackedWidget()
        self.stack.addWidget(IslandAtlasPage(ctx, icons, data))
        self.stack.addWidget(MapTemplatesPage(ctx, icons, data))
        layout.addWidget(self.stack, 1)
        self.strip.currentChanged.connect(self.stack.setCurrentIndex)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.strip.set_labels([t("atlas.islands"), t("atlas.templates")])
