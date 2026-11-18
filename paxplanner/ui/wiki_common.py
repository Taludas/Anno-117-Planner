"""Shared pieces of the wiki pages: the game's infotip lines (text, value, icon) and small layout helpers."""

from __future__ import annotations

import html
import math
import re
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget

from paxplanner.context import AppContext
from paxplanner.i18n import fold
from paxplanner.model.quests import pretty_name
from paxplanner.model.wiki import unnamed_pool
from paxplanner.ui import theme
from paxplanner.ui.widgets import fmt, icon_html, label

_NUMBER = re.compile(r"^([+-]?)(\d+(?:\.\d+)?)(.*)$")
POPUP_MAX = (720, 600)  # largest size of the pool popup (it scrolls beyond)
POPUP_ROWS = 12  # entries per column before the popup adds a column
# effect types whose game texts have no icon: the symbol of the game's UI for them
FALLBACK_ICONS = {
    "BuffAdditionalFactoryOutput": "goods",
    "BuffFactoryInput": "replaceGoods",
    "BuffResidenceAdditionalNeedDemand": "needs",
    "BuffGenerateLimitedLode": "fertility",
}


def game_text(text: str) -> str:
    """A game text for rich text: its tags (<i>, <b>, <br/>) work, its line breaks stay, the padding between paragraphs goes."""
    text = re.sub(r"&(?!\w+;|#\d+;)", "&amp;", text)
    lines = (" ".join(part.split()) for part in text.split("\n"))
    return "<br>".join(line for line in lines if line)


def list_heading(widget: QListWidget, text: str) -> None:
    """A golden heading between the entries of a list (not selectable)."""
    item = QListWidgetItem()
    item.setFlags(Qt.ItemFlag.NoItemFlags)
    title = label(text, "subtitle")
    title.setContentsMargins(6, 6, 6, 2)
    item.setSizeHint(title.sizeHint())
    widget.addItem(item)
    widget.setItemWidget(item, title)


class ClickIcon(QLabel):
    """A picture that opens what it shows."""

    def __init__(self, guid: int, clicked: Callable[[int], None]):
        super().__init__()
        self.guid = guid
        self.clicked = clicked
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked(self.guid)
        super().mousePressEvent(event)


class PoolPopup(QFrame):
    """The members of a target pool: follows the mouse while hovering, stays (scrollable) after a click."""

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.ToolTip)
        self.setObjectName("panel")
        self.setStyleSheet(f"QFrame#panel {{ background: {theme.BG_SECTION}; border: 1px solid {theme.GOLD_SOFT}; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 6, 8, 8)
        self.title = label("", "subtitle")
        box.addWidget(self.title)
        self.hint = label("", "dim")
        box.addWidget(self.hint)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        box.addWidget(self.area, 1)
        self.pinned = False

    def fill(self, title: str, entries: list[str], hint: str) -> None:
        self.title.setText(title)
        self.hint.setText(hint)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        # up to three columns of equal length, so that the list fits without scrolling where it can
        columns = max(1, min(3, math.ceil(len(entries) / POPUP_ROWS)))
        rows = max(1, math.ceil(len(entries) / columns))
        for index, text in enumerate(entries):
            entry = label(text)
            entry.setTextFormat(Qt.TextFormat.RichText)
            grid.addWidget(entry, index % rows, index // rows)
        self.area.setWidget(body)
        self.hint.setVisible(bool(hint))
        content = body.sizeHint()
        chrome = self.title.sizeHint().height() + (self.hint.sizeHint().height() if hint else 0) + 40
        width = content.width() + 40
        height = content.height() + chrome
        if height > POPUP_MAX[1]:
            width += self.area.verticalScrollBar().sizeHint().width()
        self.resize(min(POPUP_MAX[0], max(width, self.title.sizeHint().width() + 24)), min(POPUP_MAX[1], height))

    def show_at(self, pos: QPoint, pinned: bool) -> None:
        self.pinned = pinned
        # pinned: a popup window that keeps its place until a click elsewhere (and can be scrolled)
        self.setWindowFlags(Qt.WindowType.Popup if pinned else Qt.WindowType.ToolTip)
        self.move(pos)
        self.show()


class PoolHover:
    """Names of an export's assets and the popup listing the members of a target pool: its links (``pool:<guid>``) show
    it while hovered and keep it open after a click."""

    def __init__(self, ctx: AppContext, assets: dict[str, Any], parent: QWidget):
        self.ctx = ctx
        self.assets = assets
        self.popup = PoolPopup(parent)

    def name(self, guid: int | None) -> str:
        if guid is None:
            return "?"
        entry = self.assets.get(str(guid))
        if entry and entry.get("loca"):
            return self.ctx.i18n.loca(entry["loca"], str(guid))
        known = self.ctx.name(guid)
        if known != str(guid):
            return known
        if entry and entry.get("members"):
            return unnamed_pool(self.ctx.t, entry["members"], self.template)
        return pretty_name(str(entry.get("name"))) if entry and entry.get("name") else str(guid)

    def template(self, guid: int) -> str:
        return str((self.assets.get(str(guid)) or {}).get("template") or "")

    def members(self, guid: int) -> list[int]:
        return list((self.assets.get(str(guid)) or {}).get("members") or [])

    def link(self, guid: int, size: int = 20) -> str:
        """The pool's name as a link (hovering lists its members) behind its icon."""
        icon = icon_html(self.ctx.data.icon_path(self.icon(guid)), size)
        return f"{icon} <a href='pool:{guid}' style='color:#7fb3ff'>{html.escape(self.name(guid))}</a>".strip()

    def icon(self, guid: int) -> Any:
        """An asset's icon; a pool without one shows the icon of its first member that has one."""
        own = (self.assets.get(str(guid)) or {}).get("icon")
        if own:
            return own
        return next((icon for g in self.members(guid) if (icon := (self.assets.get(str(g)) or {}).get("icon"))), None)

    def plain_name(self, guid: int) -> str:
        """A building's name without the suffix the app gives floodplain farms (their land twin has the same name)."""
        data = self.ctx.data
        raw = data.factories[guid].raw if guid in data.factories else data.buildings.get(guid) or data.residences.get(guid)
        if raw and raw.get("loca"):
            return self.ctx.i18n.loca(raw["loca"], self.name(guid))
        return self.name(guid)

    def _variants(self) -> dict[str, dict[str | None, set[bool]]]:
        """Which versions of a building the game has: name -> region -> {floodplain?} (all buildings)."""
        if getattr(self, "_variants_for", None) != self.ctx.language:
            data = self.ctx.data
            variants: dict[str, dict[str | None, set[bool]]] = {}
            for guid in (*data.factories, *data.buildings, *data.residences):
                for region in self.regions_of(guid) or [None]:
                    variants.setdefault(self.plain_name(guid), {}).setdefault(region, set()).add(guid in data.floodplain_factories)
            self._variant_cache, self._variants_for = variants, self.ctx.language
        return self._variant_cache

    def regions_of(self, guid: int) -> list[str]:
        data = self.ctx.data
        if guid in data.factories:
            return list(data.factories[guid].regions)
        return list((data.buildings.get(guid) or data.residences.get(guid) or {}).get("regions") or [])

    def region_marks(self, regions: list[str], size: int = 16) -> str:
        icons = {r.get("id"): r.get("icon") for r in self.ctx.data.regions.values()}
        return " ".join(icon_html(self.ctx.data.icon_path(icons.get(r)), size) for r in regions if icons.get(r))

    def entries(self, guid: int) -> list[str]:
        """The pool's members, one line per building: its regional and land / floodplain versions together, with the
        region icons where the game has the building in several regions and the terrain icons where it has both a land
        and a floodplain version (as in the standalone Item Inspector)."""
        data = self.ctx.data
        grouped: dict[str, dict[str, Any]] = {}
        for g in self.members(guid):
            name = self.plain_name(g)
            entry = grouped.setdefault(name, {"icon": None, "regions": {}})
            flood = g in data.floodplain_factories
            regions = self.regions_of(g) or [None]
            icon = (self.assets.get(str(g)) or {}).get("icon") or (data.asset(g) or {}).get("icon")
            # the land version in Latium stands for the line
            if icon and (entry["icon"] is None or ("Roman" in regions and not flood)):
                entry["icon"] = icon
            for region in regions:
                entry["regions"].setdefault(region, set()).add(flood)
        lines: list[str] = []
        for name in sorted(grouped, key=fold):
            entry = grouped[name]
            icon = icon_html(data.icon_path(entry["icon"]), 18) or "•"
            lines.append(f"{icon} {html.escape(name)} {self.marks(name, entry['regions'])}".rstrip())
        return lines

    def marks(self, name: str, regions: dict[str | None, set[bool]]) -> str:
        """The region icons of a building's versions where the game has it in several regions, and its land / floodplain
        versions as ([land]|[floodplain]) where the game has both."""
        data = self.ctx.data
        order = [r.get("id") for r in data.regions.values()]
        in_game = self._variants().get(name, {})
        several = len({r for r in (set(in_game) | set(regions)) if r}) > 1
        terrain = {flag: icon_html(data.ui_icon(key), 16) for flag, key in ((False, "terrainLand"), (True, "terrainFloodplain"))}
        marks: list[str] = []
        for region in sorted(regions, key=lambda r: order.index(r) if r in order else len(order)):
            parts = [self.region_marks([region])] if several and region else []
            if (in_game.get(region, set()) | regions[region]) >= {True, False}:
                parts.append(f"({'|'.join(terrain[flag] for flag in (False, True) if flag in regions[region])})")
            if any(parts):
                marks.append(" ".join(part for part in parts if part))
        return " · ".join(marks)

    def target_marks(self, guid: int) -> str:
        """The marks of a single target (a tin mine of Albion: the game also has one in Aegyptus)."""
        regions: dict[str | None, set[bool]] = {r: {guid in self.ctx.data.floodplain_factories} for r in self.regions_of(guid)}
        return self.marks(self.plain_name(guid), regions) if regions else ""

    def target_html(self, guid: int, size: int = 20) -> str:
        """A target: a pool as a link, a building with its icon and region marks."""
        if self.members(guid):
            return self.link(guid, size)
        icon = (self.assets.get(str(guid)) or {}).get("icon") or (self.ctx.data.asset(guid) or {}).get("icon")
        text = f"{icon_html(self.ctx.data.icon_path(icon), size)} {html.escape(self.name(guid))}".strip()
        marks = self.target_marks(guid)
        return f"{text} {marks}" if marks else text

    def count(self, guid: int) -> int:
        """Buildings in a pool: every regional and land / floodplain version counts."""
        return len(set(self.members(guid)))

    def hover(self, link: str) -> None:
        if self.popup.pinned and self.popup.isVisible():
            return
        if not link.startswith("pool:"):
            self.popup.hide()
            return
        guid = int(link.split(":", 1)[1])
        entries = self.entries(guid)
        self.popup.fill(f"{self.name(guid)} ({self.count(guid)})", entries, self.ctx.t("wiki.poolPin"))
        self.popup.show_at(QCursor.pos() + QPoint(14, 14), pinned=False)

    def pin(self, link: str) -> None:
        if not link.startswith("pool:"):
            return
        guid = int(link.split(":", 1)[1])
        entries = self.entries(guid)
        self.popup.fill(f"{self.name(guid)} ({self.count(guid)})", entries, "")
        self.popup.show_at(QCursor.pos() + QPoint(14, 14), pinned=True)


def effect_block(
    ctx: AppContext,
    section: Section,
    effect: dict[str, Any],
    pools: PoolHover,
    ui_texts: dict[str, Any],
    depth: int = 0,
    ship: bool = False,
) -> None:
    """An effect as in the Item Inspector: its targets with the game's scope wording (hovering a pool lists its members),
    then the infotip lines with icons and the area effects its buildings give. ``ship`` (captains, ship items): the
    targets plain with the ship symbol, no pool popup (its members are the many unnamed ships of other participants)."""
    parts: list[str] = []
    ship_icon = ((ui_texts.get("ItemAllocation") or {}).get("Ship") or {}).get("icon")
    for guid in effect.get("targets") or []:
        if ship:
            parts.append(f"{icon_html(ctx.data.icon_path(ship_icon), 20)} {html.escape(pools.name(guid))}".strip())
        else:
            parts.append(pools.target_html(guid))
    if parts:
        scope = effect.get("scope")
        shown = "Radius" if scope == "Local" else scope
        scope_entry = (ui_texts.get("Scope") or {}).get(shown or "") if not ship else None
        scope_text = ctx.i18n.loca(scope_entry.get("loca"), "") if scope_entry else ""
        joined = ", ".join(parts)
        head = rich(f"<b>{joined} {html.escape(scope_text)}</b>" if scope_text else f"<b>{joined}:</b>")
        head.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        head.linkHovered.connect(pools.hover)
        head.linkActivated.connect(pools.pin)
        section.add(head)
    indent = "&nbsp;" * 4 * (depth + 1 if parts else depth)
    seen: set[str] = set()
    for buff in effect.get("buffs") or []:
        for line in buff.get("lines") or []:
            text = line_html(ctx, line, size=20)
            if text and text not in seen:
                seen.add(text)
                entry_label = label(f"{indent}{text}")
                entry_label.setTextFormat(Qt.TextFormat.RichText)
                section.add(entry_label)
        functional = buff.get("functional")
        if functional:
            keyword = (ui_texts.get("keywords") or {}).get("areaEffect")
            title = ctx.i18n.loca(keyword, "") if keyword else ctx.t("wiki.areaEffect")
            radius = icon_html(ctx.data.ui_icon("scopeRadius"), 20)
            section.add(rich(f"{indent}{radius} <span style='color:{theme.GOLD_SOFT}'><b>{html.escape(title)}</b></span>"))
            for inner in functional.get("buffs") or []:
                for line in inner.get("lines") or []:
                    entry_label = label(f"{indent}{'&nbsp;' * 4}{line_html(ctx, line, size=20)}")
                    entry_label.setTextFormat(Qt.TextFormat.RichText)
                    section.add(entry_label)


def scaled_value(value: str, scale: float) -> str:
    """'+1%' x 10 -> '+10%' (patron milestones scale the buff values); other values stay as they are."""
    match = _NUMBER.match(value.strip())
    if match is None or scale == 1.0:
        return value
    sign, number, rest = match.groups()
    result = float(number) * scale
    return f"{sign}{fmt(result, 2)}{rest}"


def line_html(ctx: AppContext, line: dict[str, Any], scale: float = 1.0, size: int = 18) -> str:
    """One infotip line of the game: icon, text and value (scaled). The product, need or fertility a line names gets
    its icon in front of its name (named elsewhere: after the text); additional goods the goods symbol, added
    fertilities the fertility symbol."""
    path = ctx.data.icon_path(line.get("icon")) if line.get("icon") else None
    if line.get("kind") == "AddedFertility":
        path = ctx.data.ui_icon("fertility") or path
    elif path is None and line.get("kind") in FALLBACK_ICONS:
        path = ctx.data.ui_icon(FALLBACK_ICONS[str(line.get("kind"))])
    icon = icon_html(path, size) if path else ""
    text = html.escape(ctx.i18n.loca(line.get("text"), ""))
    product = line.get("product")
    if product:
        name = html.escape(ctx.i18n.loca(line["productLoca"], "") if line.get("productLoca") else ctx.name(product))
        product_icon = ctx.data.icon_path(line.get("productIcon")) if line.get("productIcon") else ctx.data.icon_of(product)
        marked = f"{icon_html(product_icon, size)}&nbsp;{name}" if product_icon else name
        if name and name in text:
            text = text.replace(name, marked, 1)
        elif name:
            text = f"{text}: {marked}"
    value = scaled_value(str(line.get("value") or ""), scale)
    tail = f" <span style='color:{theme.GOLD_SOFT}'><b>{html.escape(value)}</b></span>" if value else ""
    return f"{icon} {text}{tail}".strip()


def lines_html(ctx: AppContext, lines: list[dict[str, Any]], scale: float = 1.0, size: int = 18) -> str:
    return "<br>".join(dict.fromkeys(line_html(ctx, line, scale, size) for line in lines))


def lines_box(ctx: AppContext, lines: list[dict[str, Any]], scale: float = 1.0, indent: int = 0) -> QWidget:
    """The lines as one label per line (rich labels with icons and line breaks get too little height)."""
    holder = QWidget()
    box = QVBoxLayout(holder)
    box.setContentsMargins(indent, 0, 0, 0)
    box.setSpacing(5)
    for text in dict.fromkeys(line_html(ctx, line, scale) for line in lines):
        lbl = label(text)
        lbl.setTextFormat(Qt.TextFormat.RichText)
        box.addWidget(lbl)
    return holder


def icon_row(icon: Any, text: str, size: int = 22, stretch: bool = False) -> QWidget:
    """Icon and rich text side by side, both centred vertically (an inline <img> sits the text too high)."""
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    pixmap = QPixmap(str(icon)) if icon else QPixmap()
    if not pixmap.isNull():
        image = QLabel()
        image.setPixmap(pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        row.addWidget(image, 0, Qt.AlignmentFlag.AlignVCenter)
    words = label(text)
    words.setTextFormat(Qt.TextFormat.RichText)
    row.addWidget(words, 0, Qt.AlignmentFlag.AlignVCenter)
    if stretch:
        row.addStretch(1)
    return holder


def separator() -> QFrame:
    """The gold line between the parts of a details page."""
    line = QFrame()
    line.setFixedHeight(2)
    line.setStyleSheet(f"background: {theme.GOLD_SOFT};")
    return line


class Block(QFrame):
    """A highlighted block inside a section: a heading and its lines (one effect, one source, ...)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("wikiBlock")
        self.setStyleSheet(f"QFrame#wikiBlock {{ background: {theme.BG_MAIN}; border-radius: 3px; }}")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(10, 6, 10, 8)
        self.box.setSpacing(5)

    def add(self, widget: QWidget) -> QWidget:
        self.box.addWidget(widget)
        return widget


def rich(text: str, name: str | None = None) -> QLabel:
    lbl = label(text, name, wrap=True)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lbl


class Section(QFrame):
    """A boxed section with a gold title line (like the details panel of the Item Inspector)."""

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("panel")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(10, 6, 10, 8)
        self.box.setSpacing(4)
        self.title = label(title, "subtitle")
        self.title.setTextFormat(Qt.TextFormat.RichText)
        self.box.addWidget(self.title)
        if not title:
            self.title.hide()

    def add_left(self, widget: QWidget) -> QWidget:
        """For a widget narrower than the section."""
        self.box.addWidget(widget, 0, Qt.AlignmentFlag.AlignLeft)
        return widget

    def add(self, widget: QWidget) -> QWidget:
        self.box.addWidget(widget)
        return widget
