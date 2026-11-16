"""Wiki: the Hall of Fame, as the game's menu. Per region (Latium, Albion, Aegyptus, Empire) its tiers; per tier the
reward cards in a grid of 5 x 3 (cards of 1 or 2 cells), each with its price in fame; the selected card's name,
description and picture on the right; below, how much fame has been spent in the tier and how much opens the next one,
and the fame left.

Fame comes from the achievements ticked as solved in the Achievements page (Bronze 15, Silver 30, Gold 50) and from
the community challenges: the completed local (10 fame) and global ones (50 fame), entered by hand (the game gets the
challenges from Ubisoft's servers: the game files hold only the text "Community: {}" and the fame's online item id);
bought cards are kept in the settings ("hall_of_fame_owned") and their prices are spent. The cards come from the game files,
the tiers and prices from ``hall_of_fame.json`` (transcribed from the game's menu: Ubisoft serves them online)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.wiki import WikiData
from paxplanner.ui import theme
from paxplanner.ui.widgets import Icons, TabStrip, clear_layout, icon_html, label, run_later
from paxplanner.ui.wiki_achievements import FAME

COLUMNS, ROWS = 5, 3
CELL_RANGE = (110, 260)  # edge of a grid cell: the grid takes the room the window gives it
GAP = 8
DETAIL_WIDTH = 380  # the selected reward on the right
CHROME_HEIGHT = 260  # tabs, title, tier bar and note above and below the grid
ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII")
OWNED = "hall_of_fame_owned"
COMMUNITY = "hall_of_fame_community"  # completed community challenges per kind, entered by hand
# fame per completed community challenge (the user's values; the game gets the challenges online): a local one,
# and a global one all players work towards together
COMMUNITY_FAME = {"local": 10, "global": 50}
SELECTED_BACKGROUND = "#4a0e2b"
OWNED_GREEN = "#3f7a2a"


def draw_check(painter: QPainter, center: QPointF, size: float, color: str) -> None:
    """A tick (fonts do not always have the glyph)."""
    painter.save()
    painter.setPen(QPen(QColor(color), max(2.0, size / 6), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    path = QPainterPath(QPointF(center.x() - size / 2, center.y()))
    path.lineTo(center.x() - size / 8, center.y() + size / 3)
    path.lineTo(center.x() + size / 2, center.y() - size / 3)
    painter.drawPath(path)
    painter.restore()


def draw_lock(painter: QPainter, center: QPointF, size: float, color: str) -> None:
    """A padlock: the shackle and the body with a keyhole."""
    painter.save()
    painter.setPen(QPen(QColor(color), max(2.0, size / 8)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    shackle = QRectF(center.x() - size / 4, center.y() - size / 2, size / 2, size / 2)
    painter.drawArc(shackle, 0, 180 * 16)
    painter.drawLine(QPointF(shackle.left(), shackle.center().y()), QPointF(shackle.left(), center.y()))
    painter.drawLine(QPointF(shackle.right(), shackle.center().y()), QPointF(shackle.right(), center.y()))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    body = QRectF(center.x() - size * 0.4, center.y() - size * 0.05, size * 0.8, size * 0.55)
    painter.drawRoundedRect(body, size / 12, size / 12)
    painter.setBrush(QColor(theme.BG_DEEP))
    painter.drawEllipse(QPointF(center.x(), body.center().y() - size / 16), size / 14, size / 14)
    painter.drawRect(QRectF(center.x() - size / 40, body.center().y() - size / 16, size / 20, size / 6))
    painter.restore()


class CardTile(QWidget):
    """One reward card of the grid: its picture, the price (or a tick when owned), a lock while its tier is closed. It
    paints its own background and takes its picture from the view's cache, so that a click repaints at once."""

    clicked = Signal(int)

    def __init__(self, view: HallOfFameView, tile: dict[str, Any], owned: bool, locked: bool, selected: bool):
        super().__init__()
        self.view = view
        self.tile = tile
        self.owned = owned
        self.locked = locked
        self.selected = selected
        self.card = view.cards.get(str(tile["card"])) or {}
        width = tile["w"] * view.cell + (tile["w"] - 1) * GAP
        height = tile["h"] * view.cell + (tile["h"] - 1) * GAP
        self.setFixedSize(width, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(view.card_name(self.card))

    def set_selected(self, selected: bool) -> None:
        if selected != self.selected:
            self.selected = selected
            self.update()

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(int(self.tile["card"]))
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setPen(QPen(QColor(theme.GOLD_SOFT if self.selected else "#2a3b55"), 1))
        painter.setBrush(QColor(SELECTED_BACKGROUND if self.selected else theme.BG_DEEP))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(6, 6, -6, -30)
        if self.card.get("color"):
            # a profile colour: the game shows the colour as a disc
            radius = min(rect.width(), rect.height()) * 0.32
            if self.locked:
                painter.setOpacity(0.35)
            painter.setPen(QPen(QColor(theme.GOLD_SOFT), 3))
            painter.setBrush(QColor(self.card["color"]))
            painter.drawEllipse(QPointF(rect.center().x(), rect.center().y()), radius, radius)
            painter.setOpacity(1.0)
        else:
            # tall cards (deities, portraits) fill their tile like in the game, the others fit in
            scaled = self.view.card_pixmap(self.card.get("image"), rect.width(), rect.height(), self.tile["h"] > self.tile["w"])
            if not scaled.isNull():
                x = rect.x() + (rect.width() - scaled.width()) // 2
                y = rect.y() + (rect.height() - scaled.height()) // 2
                if self.locked:
                    painter.setOpacity(0.35)
                painter.drawPixmap(x, y, scaled)
                painter.setOpacity(1.0)
        bottom = QRectF(0, self.height() - 28, self.width(), 26)
        if self.owned:
            painter.fillRect(bottom.adjusted(4, 0, -4, 0), QColor(OWNED_GREEN))
            draw_check(painter, bottom.center(), 16, theme.FG_MAIN)
        else:
            fame = self.view.fame_pixmap(20)
            text = str(self.tile.get("cost")) if self.tile.get("cost") is not None else "?"
            painter.setFont(QFont(theme.BODY_FONT, 13))
            text_width = painter.fontMetrics().horizontalAdvance(text)
            left = (self.width() - (20 + 4 + text_width)) / 2
            if not fame.isNull():
                painter.drawPixmap(int(left), int(bottom.y() + 3), fame)
            painter.setPen(QPen(QColor(theme.PARCHMENT)))
            painter.drawText(QRectF(left + 24, bottom.y(), text_width + 4, bottom.height()), Qt.AlignmentFlag.AlignVCenter, text)
        if self.locked:
            area = QRectF(self.rect().adjusted(0, 0, 0, -28))
            draw_lock(painter, area.center(), 40, theme.PARCHMENT)
        painter.end()


class TierBar(QWidget):
    """The fame spent in the tier towards the next tier: "I" ——— "II" with "20/50" below."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(64)
        self.current = ""
        self.following = ""
        self.value = 0.0
        self.maximum = 0.0
        self.text = ""
        self.fame = QPixmap()

    def set_values(self, current: str, following: str, value: float, maximum: float, text: str, fame: QPixmap) -> None:
        self.current, self.following, self.value, self.maximum, self.text, self.fame = current, following, value, maximum, text, fame
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = 24
        left, right = 40, self.width() - 40
        track = QRectF(left, middle - 7, right - left, 14)
        painter.setPen(QPen(QColor("#4b6488"), 1))
        painter.setBrush(QColor(theme.BG_DEEP))
        painter.drawRect(track)
        share = min(1.0, self.value / self.maximum) if self.maximum > 0 else (1.0 if self.value > 0 else 0.0)
        if share > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.BEIGE_BAR))
            painter.drawRect(QRectF(track.x() + 1, track.y() + 1, (track.width() - 2) * share, track.height() - 2))
        for x, radius, text in ((left, 22, self.current), (right, 16, self.following)):
            painter.setPen(QPen(QColor(theme.GOLD_SOFT), 2))
            painter.setBrush(QColor(theme.BG_SECTION))
            painter.drawEllipse(QRectF(x - radius, middle - radius, 2 * radius, 2 * radius))
            painter.setPen(QPen(QColor(theme.PARCHMENT)))
            painter.setFont(QFont(theme.TITLE_FONT, 16 if radius > 20 else 12))
            painter.drawText(QRectF(x - radius, middle - radius, 2 * radius, 2 * radius), Qt.AlignmentFlag.AlignCenter, text)
        painter.setFont(QFont(theme.BODY_FONT, 10))
        width = painter.fontMetrics().horizontalAdvance(self.text)
        x = right - 30 - width
        if not self.fame.isNull():
            painter.drawPixmap(int(x - 22), middle + 20, self.fame)
        painter.setPen(QPen(QColor(theme.FG_MAIN)))
        painter.drawText(QRectF(x, middle + 18, width + 4, 22), Qt.AlignmentFlag.AlignVCenter, self.text)
        painter.end()


class HallOfFameView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: WikiData, open_unlock: Callable[[dict[str, Any]], None] = lambda _: None):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data = data.hall_of_fame
        self.achievements = data.achievements
        self.open_unlock = open_unlock
        self.cards: dict[str, dict[str, Any]] = self.data.get("cards", {})
        layout_regions = {r["id"]: r for r in (self.data.get("layout") or {}).get("regions", [])}
        order = ("Roman", "Celtic", "Egyptian", "Empire")
        self.regions = [r for r in order if r in (self.data.get("regions") or {}) or r in layout_regions]
        self.layouts = layout_regions
        self.tier = 0
        self.selected: int | None = None
        self.cell = CELL_RANGE[0]
        self._pictures: dict[tuple[Any, ...], QPixmap] = {}  # scaled card pictures
        self.tiles: list[CardTile] = []
        self.tier_strip: TabStrip | None = None
        self._shown_fame: tuple[int, int] | None = None  # the fame the page was last filled with
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        self.region_tabs = TabStrip([""] * len(self.regions), "subTab", stretch=False)
        for button, region in zip(self.region_tabs.buttons, self.regions):
            icon = next((r.get("icon") for r in ctx.data.regions.values() if r.get("id") == region), None)
            if icon:
                button.setIcon(icons.icon(icon, 22))
                button.setIconSize(QSize(22, 22))
        self.region_tabs.currentChanged.connect(lambda _: self._region_changed())
        top.addWidget(self.region_tabs)
        top.addStretch(1)
        self.community_label = label("", "dim")
        top.addWidget(self.community_label)
        # completed challenges per kind (local, global)
        self.community: dict[str, QSpinBox] = {}
        self.community_kind_labels: dict[str, QLabel] = {}
        counts = self.community_counts()
        for kind in COMMUNITY_FAME:
            self.community_kind_labels[kind] = label("", "dim")
            top.addWidget(self.community_kind_labels[kind])
            spin = QSpinBox()
            spin.setRange(0, 10_000)
            spin.setKeyboardTracking(False)
            spin.setValue(counts[kind])
            spin.valueChanged.connect(lambda value, k=kind: self._community_changed(k, value))
            self.community[kind] = spin
            top.addWidget(spin)
        top.addSpacing(16)
        self.balance = label("", "title")
        self.balance.setTextFormat(Qt.TextFormat.RichText)
        top.addWidget(self.balance)
        root.addLayout(top)
        self.title = label("", "title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.title)
        self.tier_holder = QHBoxLayout()
        root.addLayout(self.tier_holder)
        body = QHBoxLayout()
        body.setSpacing(16)
        grid_panel = QFrame()
        grid_panel.setObjectName("panel")
        self.grid = QGridLayout(grid_panel)
        self.grid.setContentsMargins(12, 12, 12, 12)
        self.grid.setSpacing(GAP)
        body.addWidget(grid_panel, 1, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.detail = QFrame()
        self.detail.setObjectName("panel")
        self.detail.setFixedWidth(DETAIL_WIDTH)
        self.detail_box = QVBoxLayout(self.detail)
        self.detail_box.setContentsMargins(16, 12, 16, 12)
        body.addWidget(self.detail, 0)
        root.addLayout(body, 1)
        self.bar = TierBar()
        root.addWidget(self.bar)
        self.note = label("", "dim", wrap=True)
        root.addWidget(self.note)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ state

    def free(self) -> set[int]:
        """Rewards every profile owns from the beginning (Latium: Neptune, Ceres, Mars, the governor's flagship)."""
        return {
            int(t["card"]) for r in self.layouts.values() for tier in r.get("tiers", []) for t in tier.get("tiles", []) if t.get("free")
        }

    def owned(self) -> set[int]:
        return {int(g) for g in self.ctx.settings.get(OWNED) or []} | self.free()

    def achievement_fame(self) -> int:
        """Fame of the achievements ticked as solved."""
        solved = {int(g) for g in self.ctx.settings.get("wiki_achievements_solved") or []}
        return sum(FAME.get(a.get("difficulty") or "", 0) for a in self.achievements.get("achievements", []) if a["guid"] in solved)

    def community_counts(self) -> dict[str, int]:
        """Completed community challenges per kind, as entered (the game files do not hold the challenges)."""
        stored = self.ctx.settings.get(COMMUNITY)
        stored = stored if isinstance(stored, dict) else {}
        counts = {}
        for kind in COMMUNITY_FAME:
            try:
                counts[kind] = max(0, int(stored.get(kind) or 0))
            except (TypeError, ValueError):
                counts[kind] = 0
        return counts

    def community_fame(self) -> int:
        """Fame from the community challenges entered: 10 per local, 50 per global one."""
        return sum(COMMUNITY_FAME[kind] * count for kind, count in self.community_counts().items())

    def earned(self) -> int:
        return self.achievement_fame() + self.community_fame()

    def _community_changed(self, kind: str, value: int) -> None:
        counts = self.community_counts()
        if value != counts[kind]:
            self.ctx.settings[COMMUNITY] = {**counts, kind: value}
            self.ctx.save_settings()
            self.refresh()

    def spent(self, tiles: list[dict[str, Any]] | None = None) -> int:
        owned = self.owned()
        if tiles is None:
            tiles = [t for r in self.layouts.values() for tier in r.get("tiers", []) for t in tier.get("tiles", [])]
        return sum(int(t.get("cost") or 0) for t in tiles if int(t["card"]) in owned)

    def region(self) -> str:
        return self.regions[max(0, self.region_tabs.current())] if self.regions else ""

    def tiers(self) -> list[dict[str, Any]]:
        return (self.layouts.get(self.region()) or {}).get("tiers", [])

    def spent_up_to(self, index: int) -> int:
        """Fame spent in the region's tiers I to ``index`` + 1."""
        return self.spent([t for tier in self.tiers()[: index + 1] for t in tier.get("tiles", [])])

    def unlock_cost(self, index: int) -> int | None:
        """Fame spent in the region in total that opens tier ``index`` (None: not known, or the first tier)."""
        unlocks = (self.layouts.get(self.region()) or {}).get("unlocks") or []
        return int(unlocks[index - 1]) if 0 < index <= len(unlocks) else None

    def unlocked(self, index: int) -> bool:
        """A tier opens once the fame spent in the region's tiers before it reaches its threshold (Latium: II at 50,
        III at 160, ...)."""
        need = self.unlock_cost(index)
        if index == 0 or need is None:
            return True
        return self.unlocked(index - 1) and self.spent_up_to(index - 1) >= need

    # ------------------------------------------------------------------ texts

    def card_name(self, card: dict[str, Any]) -> str:
        return self.ctx.i18n.loca(card.get("loca"), card.get("name") or "?") if card.get("loca") else str(card.get("name") or "?")

    def game_text(self, key: str, *values: str) -> str:
        """The game's own words of the menu ("Tier {}", "Owned"), the app's text where the game has none."""
        loca = (self.data.get("texts") or {}).get(key)
        text = self.ctx.i18n.loca(loca, "") if loca else ""
        if not text:
            return self.ctx.t(f"hof.{key}", value=values[0] if values else "")
        return text.replace("{}", values[0]) if values else text

    def fame_pixmap(self, size: int) -> QPixmap:
        return self.icons.pixmap(self.ctx.data.ui_icons.get("fame"), size)

    def card_pixmap(self, image: str | None, width: int, height: int, fill: bool = False) -> QPixmap:
        """A card's picture scaled to the given room (kept: the pictures are large, a tier shows up to fifteen)."""
        key = (image, width, height, fill)
        if key not in self._pictures:
            path = self.ctx.data.icon_path(image)
            source = QPixmap(str(path)) if path else QPixmap()
            if not source.isNull():
                mode = Qt.AspectRatioMode.KeepAspectRatioByExpanding if fill else Qt.AspectRatioMode.KeepAspectRatio
                source = source.scaled(width, height, mode, Qt.TransformationMode.SmoothTransformation)
                if source.width() > width or source.height() > height:
                    source = source.copy(
                        (source.width() - width) // 2 if source.width() > width else 0,
                        0,
                        min(source.width(), width),
                        min(source.height(), height),
                    )
            self._pictures[key] = source
        return self._pictures[key]

    def fame_html(self, value: Any, size: int = 22) -> str:
        return f"{icon_html(self.ctx.data.ui_icon('fame'), size)} {value}"

    # ------------------------------------------------------------------ page

    def retranslate(self) -> None:
        labels = []
        for region in self.regions:
            header = (self.data.get("regions") or {}).get(region) or {}
            text = self.ctx.i18n.loca(header.get("loca"), region) if header.get("loca") else region
            labels.append(text.title())
        self.region_tabs.set_labels(labels)
        self.community_label.setText(self.ctx.t("hof.community"))
        self.community_label.setToolTip(self.ctx.t("hof.communityTip"))
        for kind, spin in self.community.items():
            fame = COMMUNITY_FAME[kind]
            self.community_kind_labels[kind].setText(self.ctx.t(f"hof.community.{kind}"))
            self.community_kind_labels[kind].setToolTip(self.ctx.t(f"hof.community.{kind}Tip", fame=fame))
            spin.setToolTip(self.ctx.t(f"hof.community.{kind}Tip", fame=fame))
        self._region_changed()

    def _region_changed(self) -> None:
        self.tier = 0
        self.selected = None
        self.refresh()

    def _tier_changed(self, index: int) -> None:
        self.tier = index
        self.selected = None
        self.refresh()

    def _select(self, card: int) -> None:
        """Only the marked tile and the panel on the right change."""
        self.selected = card
        for tile in self.tiles:
            tile.set_selected(int(tile.tile["card"]) == card)
        clear_layout(self.detail_box)
        tiers = self.tiers()
        tiles = tiers[min(self.tier, len(tiers) - 1)].get("tiles", []) if tiers else []
        chosen = next((x for x in tiles if int(x["card"]) == card), None)
        if chosen is not None:
            self._fill_detail(chosen, not self.unlocked(self.tier), self.earned() - self.spent())

    def refresh(self) -> None:
        t = self.ctx.t
        region = self.region()
        header = (self.data.get("regions") or {}).get(region) or {}
        self.title.setText(self.ctx.i18n.loca(header.get("loca"), region) if header.get("loca") else region)
        tiers = self.tiers()
        # tier tabs ("Tier I", "II", ...), none for a region with one tier (Empire)
        names = [self.game_text("tier", ROMAN[i]) if i == self.tier else ROMAN[i] for i in range(len(tiers))]
        if self.tier_strip is None or len(self.tier_strip.buttons) != len(tiers):
            clear_layout(self.tier_holder)
            self.tier_strip = None
            if len(tiers) > 1:
                self.tier_strip = TabStrip(names, "subTab")
                self.tier_strip.currentChanged.connect(self._tier_changed)
                self.tier_holder.addWidget(self.tier_strip)
        if self.tier_strip is not None:
            self.tier_strip.set_labels(names)
            self.tier_strip.buttons[min(self.tier, len(tiers) - 1)].setChecked(True)
        clear_layout(self.grid)
        clear_layout(self.detail_box)
        self.tiles = []
        owned = self.owned()
        available = self.earned() - self.spent()
        self._shown_fame = (self.earned(), self.spent())
        self.balance.setText(f"{self.fame_html(available, 30)}")
        self.balance.setToolTip(t("hof.balanceTip", earned=self.achievement_fame(), community=self.community_fame(), spent=self.spent()))
        if not tiers:
            self.grid.addWidget(label(t("hof.noLayout"), "dim", wrap=True), 0, 0)
            self.bar.set_values("", "", 0, 0, "", QPixmap())
            self.note.setText("")
            return
        tier = tiers[min(self.tier, len(tiers) - 1)]
        tiles = tier.get("tiles", [])
        locked = not self.unlocked(self.tier)
        if self.selected is None and tiles:
            self.selected = int(tiles[0]["card"])
        self.cell = self.cell_size()
        for row in range(ROWS):
            self.grid.setRowMinimumHeight(row, self.cell)
        for column in range(COLUMNS):
            self.grid.setColumnMinimumWidth(column, self.cell)
        for tile in tiles:
            widget = CardTile(self, tile, int(tile["card"]) in owned, locked, int(tile["card"]) == self.selected)
            widget.clicked.connect(self._select)
            self.tiles.append(widget)
            self.grid.addWidget(widget, tile["row"], tile["col"], tile["h"], tile["w"])
        selected = next((x for x in tiles if int(x["card"]) == self.selected), None)
        if selected is not None:
            self._fill_detail(selected, locked, available)
        # fame spent in the region up to this tier towards the threshold of the next one
        need = self.unlock_cost(self.tier + 1) if self.tier + 1 < len(tiers) else None
        spent = self.spent_up_to(self.tier)
        if need:
            self.bar.set_values(ROMAN[self.tier], ROMAN[self.tier + 1], spent, need, f"{min(spent, need)}/{need}", self.fame_pixmap(18))
        else:
            self.bar.set_values(ROMAN[self.tier], "?", spent, 0, str(spent), self.fame_pixmap(18))
        self.note.setText(t("hof.note"))

    def _fill_detail(self, tile: dict[str, Any], locked: bool, available: int) -> None:
        ctx = self.ctx
        t = ctx.t
        card = self.cards.get(str(tile["card"])) or {}
        box = self.detail_box
        name = label(self.card_name(card), "title")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setWordWrap(True)
        box.addWidget(name)
        line = QFrame()
        line.setFixedHeight(1)
        line.setObjectName("hofLine")
        box.addWidget(line)
        if card.get("description"):
            description = label(ctx.i18n.loca(card["description"], ""), wrap=True)
            description.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(description)
        picture = QLabel()
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = self.card_pixmap(card.get("preview") or card.get("image"), DETAIL_WIDTH - 40, DETAIL_WIDTH - 40)
        if not pixmap.isNull():
            picture.setPixmap(pixmap)
        picture.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        box.addWidget(picture, 1)
        unlocks = card.get("unlocks")
        if unlocks:
            link = QPushButton(t(f"hof.open.{unlocks['kind']}"))
            link.setCursor(Qt.CursorShape.PointingHandCursor)
            link.clicked.connect(lambda: self.open_unlock(unlocks))
            box.addWidget(link, 0, Qt.AlignmentFlag.AlignCenter)
        guid = int(tile["card"])
        owned = guid in self.owned()
        cost = tile.get("cost")
        if owned:
            button = QPushButton(self.game_text("owned"))
            button.setObjectName("hofOwned")
            free = guid in self.free()
            button.setToolTip(t("hof.freeTip") if free else t("hof.unbuyTip"))
            # owned from the beginning: nothing to take back
            button.setEnabled(not free)
        else:
            button = QPushButton(str(cost) if cost is not None else "?")
            button.setIcon(self.icons.icon(ctx.data.ui_icons.get("fame"), 24))
            button.setIconSize(QSize(24, 24))
            affordable = cost is None or cost <= available
            button.setEnabled(not locked and affordable)
            button.setToolTip(t("hof.lockedTip") if locked else (t("hof.buyTip") if affordable else t("hof.tooExpensive")))
            button.setObjectName("hofBuy")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self._toggle(guid))
        box.addWidget(button, 0, Qt.AlignmentFlag.AlignCenter)

    def cell_size(self) -> int:
        """Edge of a grid cell: as large as the window leaves room for (five across, three down)."""
        width = (self.width() - DETAIL_WIDTH - 16 - 24 - (COLUMNS - 1) * GAP) // COLUMNS
        height = (self.height() - CHROME_HEIGHT - 24 - (ROWS - 1) * GAP) // ROWS
        return max(CELL_RANGE[0], min(CELL_RANGE[1], width, height))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.cell_size() != self.cell:
            run_later(self.refresh)

    def _toggle(self, guid: int) -> None:
        if guid in self.free():
            return
        owned = {int(g) for g in self.ctx.settings.get(OWNED) or []}
        if guid in owned:
            owned.discard(guid)
        else:
            owned.add(guid)
        self.ctx.settings[OWNED] = sorted(owned)
        self.ctx.save_settings()
        self.refresh()

    def showEvent(self, event) -> None:
        # achievements ticked meanwhile change the fame (nothing to do otherwise)
        super().showEvent(event)
        if self._shown_fame != (self.earned(), self.spent()) or self.cell_size() != self.cell:
            self.refresh()
