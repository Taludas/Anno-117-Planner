"""Wiki: religion overview, from top to bottom. Per deity its artwork, name and description, the two local effects
with their devotion milestones, the production buildings of the first local effect (complete production chains, the
other buildings below), and the three global effects (shrine, wonder, dominant patron) on one track with their
devotion thresholds; what a wonder unlocks with its own effects and inputs (Isis: a second shrine, Epona: silos,
Sobek: the dovecote)."""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.gamedata import Factory
from paxplanner.ui import theme
from paxplanner.ui.patron_view import MilestoneTrack
from paxplanner.ui.widgets import Icons, clear_layout, fmt, icon_html, label, remember_splitter, run_later
from paxplanner.ui.wiki_common import Block, Section, lines_box, lines_html, rich

ARTWORK_MIN = 120  # smallest artwork height (the text beside it decides the height)


class LinesTrack(MilestoneTrack):
    """Milestone track whose tooltips show the game's own lines (also effects on ships, troops, ...)."""

    def __init__(self, ctx: AppContext, lines: list[dict[str, Any]], milestones: list[dict[str, float]], devotion: float):
        super().__init__(ctx, None, milestones, devotion)
        self.lines = lines
        self.fill = theme.GREEN

    def tooltip(self, index: int, milestone: dict[str, float]) -> str:
        head = self.ctx.t("patron.milestone", devotion=fmt(milestone["devotion"], 0))
        return head + "<br>" + lines_html(self.ctx, self.lines, milestone["buffScaling"])


class GlobalTrack(MilestoneTrack):
    """Shrine, wonder and dominant patron on one track (milestone tooltips: what each one gives)."""

    def __init__(self, ctx: AppContext, milestones: list[dict[str, float]], texts: list[str], devotion: float):
        super().__init__(ctx, None, milestones, devotion)
        self.texts = texts
        self.fill = theme.GREEN

    def tooltip(self, index: int, milestone: dict[str, float]) -> str:
        return self.ctx.t("patron.milestone", devotion=fmt(milestone["devotion"], 0)) + "<br>" + self.texts[index]


class ReligionView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.setIconSize(QSize(40, 40))
        self.list.currentRowChanged.connect(lambda _: self.show_patron())
        splitter.addWidget(self.list)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 4, 12, 12)
        self.body_layout.setSpacing(10)
        self.scroll_area.setWidget(self.body)
        splitter.addWidget(self.scroll_area)
        root.addWidget(splitter)
        remember_splitter(ctx, splitter, "wiki_religion", [260, 1400])
        self.devotion = QSpinBox()
        self.devotion.setRange(0, 1_000_000)
        self.devotion.setSingleStep(500)
        self.devotion.valueChanged.connect(self._devotion_changed)
        self.artwork = QLabel()
        self.artwork_pixmap = QPixmap()
        self.side: QWidget | None = None
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def _devotion_changed(self, value: int) -> None:
        """Every deity keeps its own devotion."""
        patron = self.patron()
        if patron is None:
            return
        self.ctx.settings.setdefault("wiki_devotions", {})[str(patron["guid"])] = value
        self.ctx.save_settings()
        self.show_patron()

    def stored_devotion(self, patron: dict[str, Any]) -> int:
        return int((self.ctx.settings.get("wiki_devotions") or {}).get(str(patron["guid"]), 7000))

    def patrons(self) -> list[dict[str, Any]]:
        return sorted(self.ctx.data.patrons.values(), key=lambda p: p.get("order", 99))

    def retranslate(self) -> None:
        row = max(0, self.list.currentRow())
        self.list.blockSignals(True)
        self.list.clear()
        for patron in self.patrons():
            item = QListWidgetItem(self.icons.icon(patron.get("icon"), 40), self.ctx.i18n.loca(patron))
            item.setData(Qt.ItemDataRole.UserRole, patron["guid"])
            self.list.addItem(item)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self.show_patron()

    def patron(self) -> dict[str, Any] | None:
        item = self.list.currentItem()
        return self.ctx.data.patrons.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    # ------------------------------------------------------------------ page

    def show_patron(self) -> None:
        # the devotion box and the artwork live in the page: take them out before the page is cleared
        self.devotion.setParent(None)
        self.artwork.setParent(None)
        clear_layout(self.body_layout)
        self.side = None
        patron = self.patron()
        if patron is None:
            return
        ctx = self.ctx
        t = ctx.t
        self.devotion.blockSignals(True)
        self.devotion.setValue(self.stored_devotion(patron))
        self.devotion.blockSignals(False)
        devotion = float(self.devotion.value())
        # deity: artwork as high as the text beside it
        head = QHBoxLayout()
        head.setSpacing(18)
        path = ctx.data.icon_path(patron.get("artwork"))
        self.artwork_pixmap = QPixmap(str(path)) if path else QPixmap()
        head.addWidget(self.artwork, 0, Qt.AlignmentFlag.AlignTop)
        side = QWidget()
        side_box = QVBoxLayout(side)
        side_box.setContentsMargins(0, 0, 0, 0)
        side_box.addWidget(label(ctx.i18n.loca(patron), "title"))
        if patron.get("description"):
            side_box.addWidget(rich(f"<i>{html.escape(ctx.i18n.loca(patron['description'], ''))}</i>", "dim"))
        setting = QHBoxLayout()
        setting.addWidget(label(t("wiki.devotion")))
        setting.addWidget(self.devotion)
        setting.addStretch(1)
        side_box.addLayout(setting)
        side_box.addWidget(label(t("wiki.devotionTip"), "dim", wrap=True))
        self.side = side
        head.addWidget(side, 1, Qt.AlignmentFlag.AlignTop)
        self.body_layout.addLayout(head)
        self.body_layout.addWidget(self._local_effects(patron, devotion))
        self.body_layout.addWidget(self._global_effects(patron, devotion))
        self.body_layout.addStretch(1)
        self._scale_artwork(ARTWORK_MIN)
        self._fit()
        run_later(self._fit)

    def _scale_artwork(self, height: int) -> None:
        if not self.artwork_pixmap.isNull():
            self.artwork.setPixmap(self.artwork_pixmap.scaledToHeight(max(ARTWORK_MIN, height), Qt.TransformationMode.SmoothTransformation))

    def _fit(self) -> None:
        """The artwork as high as the text beside it; scroll instead of squeezing the sections into the window height
        (the page is as high as its content needs at the current width)."""
        if self.side is not None and self.side.width() > 0:
            # the text's own height at its current width (the artwork's width changes it: two rounds settle it)
            for _ in range(2):
                wanted = self.side.heightForWidth(self.side.width()) if self.side.hasHeightForWidth() else self.side.sizeHint().height()
                if abs(wanted - self.artwork.height()) > 2:
                    self._scale_artwork(wanted)
        layout = self.body_layout
        width = self.scroll_area.viewport().width()
        height = layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else layout.sizeHint().height()
        self.body.setMinimumHeight(max(height, layout.minimumSize().height()))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        run_later(self._fit)

    def _local_effects(self, patron: dict[str, Any], devotion: float) -> QWidget:
        ctx = self.ctx
        t = ctx.t
        engine = ctx.engine()
        section = Section(t("wiki.localEffects"))
        for index, entry in enumerate(patron.get("localEffects", [])):
            lines = ctx.data.patron_effect_lines.get(entry["effect"], [])
            scale = engine.patron_scale(entry["milestones"], devotion)
            title = ctx.i18n.loca(entry.get("title"), "") or ctx.name(entry["effect"])
            # (the first effect's description, "Increased production of", is the building list below)
            description = ctx.i18n.loca(entry.get("description"), "") if index > 0 else ""
            block = Block()
            block.add(rich(f"◆ <b>{html.escape(title)}</b> &nbsp; <span style='color:{theme.FG_DIM}'>{html.escape(description)}</span>"))
            block.add(lines_box(ctx, lines, scale, indent=18) if scale else label(t("islandEffects.inactive"), "dim"))
            block.add(LinesTrack(ctx, lines, entry["milestones"], devotion))
            if index == 0:
                block.add(self._affected_buildings(entry["effect"]))
            section.add(block)
        return section

    def chains(self, targets: set[int]) -> tuple[list[tuple[list[int], list[int], list[str]]], list[int]]:
        """The complete production chains of the buffed buildings: every building of the chain is buffed (apart from
        the fuel: coal); (end products, buildings from the raw material to the end, regions). End products whose
        chains are the same share an entry (Pig Farm: Armour, Sandals, Soap); regional variants (same names) are one
        entry with the icons of their regions. Second: the buffed buildings that are in no complete chain."""
        data = self.ctx.data
        name = self.ctx.name
        fuel = data.fuel["product"] if data.fuel else None
        order = [r.get("id") for r in data.regions.values()]
        regions = sorted({r for g in targets for r in data.factories[g].regions}, key=lambda r: order.index(r) if r in order else 99)
        found: dict[tuple[str, ...], tuple[list[int], list[int], list[str]]] = {}
        for region in regions:
            factories = [f for f in data.factories.values() if f.in_build_menu and region in f.regions]
            by_output: dict[int, list[Factory]] = {}
            for factory in factories:
                by_output.setdefault(factory.output, []).append(factory)
            processed = {product for f in factories for product, _ in f.inputs}

            def complete(factory: Factory, seen: frozenset[int], by_output: dict[int, list[Factory]] = by_output) -> list[int] | None:
                """The buffed buildings of the chain up to ``factory`` (raw material first), None if one is missing."""
                if factory.guid not in targets or factory.guid in seen:
                    return None
                result: list[int] = []
                for product, _ in factory.inputs:
                    if product == fuel:
                        continue
                    supply = next(
                        (c for p in by_output.get(product, []) if (c := complete(p, seen | {factory.guid}, by_output)) is not None), None
                    )
                    if supply is None:
                        return None
                    result += [g for g in supply if g not in result]
                return [*result, factory.guid]

            # (coal is the fuel, no chain of its own)
            ends = (f for f in factories if f.output not in processed and f.output != fuel)
            for end in sorted(ends, key=lambda f: name(f.output)):
                chain = complete(end, frozenset())
                if chain is None or len(chain) < 2:
                    continue  # (a single building is no chain: listed with the other buildings)
                products, _, chain_regions = found.setdefault(tuple(name(g) for g in chain), ([], chain, []))
                if name(end.output) not in {name(p) for p in products}:
                    products.append(end.output)
                if region not in chain_regions:
                    chain_regions.append(region)
        in_chains = {name(g) for _, chain, _ in found.values() for g in chain}
        # alternative producers of a chain's goods (the floodplain farms) belong to that chain
        chain_goods = {data.factories[g].output for _, chain, _ in found.values() for g in chain}
        rest = list(
            {
                name(g): g for g in sorted(targets, key=name) if name(g) not in in_chains and data.factories[g].output not in chain_goods
            }.values()
        )
        return list(found.values()), rest

    def _affected_buildings(self, effect_guid: int) -> QWidget:
        """The production buildings the first local effect boosts: the complete production chains (end product:
        buildings from the raw material on; a building already named in a chain above is dimmed), then the other
        buffed buildings."""
        ctx = self.ctx
        t = ctx.t
        effect = ctx.data.effects.get(effect_guid) or {}
        targets = {g for g in effect.get("targets") or [] if g in ctx.data.factories}
        chains, rest = self.chains(targets)
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(4)
        names = {ctx.name(g) for g in targets}
        box.addWidget(label(t("wiki.affectedBuildings", count=len(names)), "dim"))
        region_icons = {r.get("id"): r.get("icon") for r in ctx.data.regions.values()}

        def marks(regions: list[str]) -> str:
            return " ".join(icon_html(ctx.data.icon_path(region_icons.get(r)), 14) for r in regions)

        listed: set[str] = set()
        repeated = False
        if chains:
            box.addWidget(label(t("wiki.completeChains"), "dim"))
        for products, buffed, regions in chains:
            parts: list[str] = []
            for guid in buffed:
                building = html.escape(ctx.name(guid))
                if ctx.name(guid) in listed:
                    repeated = True
                    parts.append(f"<span style='color:{theme.FG_DIM}'><i>{icon_html(ctx.data.icon_of(guid), 18)} {building}</i></span>")
                else:
                    listed.add(ctx.name(guid))
                    parts.append(f"{icon_html(ctx.data.icon_of(guid), 20)} {building}")
            arrow = f" <span style='color:{theme.GOLD_SOFT}'>›</span> "
            goods = ", ".join(
                f"{icon_html(ctx.data.icon_of(p), 20)} <span style='color:{theme.GOLD_SOFT}'>{html.escape(ctx.name(p))}</span>"
                for p in products
            )
            line = rich(f"{goods} {marks(regions)}: &nbsp;{arrow.join(parts)}")
            line.setContentsMargins(18, 0, 0, 0)
            box.addWidget(line)
        if repeated:
            note = label(t("wiki.chainRepeated"), "dim", wrap=True)
            note.setContentsMargins(18, 2, 0, 0)
            box.addWidget(note)
        if rest:
            # buffed buildings without a complete chain (Vulcan: mines of many chains), with the regions they exist in
            if chains:
                box.addWidget(label(t("wiki.furtherBuildings"), "dim"))
            grid_holder = QWidget()
            grid = QGridLayout(grid_holder)
            grid.setContentsMargins(18, 0, 0, 0)
            grid.setHorizontalSpacing(18)
            columns = 4
            for index, guid in enumerate(rest):
                regions = list(dict.fromkeys(r for g in targets if ctx.name(g) == ctx.name(guid) for r in ctx.data.factories[g].regions))
                chip = label(f"{icon_html(ctx.data.icon_of(guid), 20)} {html.escape(ctx.name(guid))} {marks(regions)}")
                chip.setTextFormat(Qt.TextFormat.RichText)
                grid.addWidget(chip, index // columns, index % columns)
            for column in range(columns):
                grid.setColumnStretch(column, 1)
            box.addWidget(grid_holder)
        if not chains and not rest:
            box.addWidget(label("–", "dim"))
        return holder

    def _global_effects(self, patron: dict[str, Any], devotion: float) -> QWidget:
        ctx = self.ctx
        t = ctx.t
        balancing = ctx.data.religion_balancing
        lines_of = ctx.data.patron_effect_lines
        section = Section(t("wiki.globalEffects"))
        # (threshold, title, description, lines, unlocked assets)
        entries: list[tuple[float, str, str, list[dict[str, Any]], list[int]]] = []
        # shrine: unlocked at the shrine threshold, the shrine building's effect on the buildings around it
        shrine_lines = [line for guid in patron.get("shrineEffects", []) for line in lines_of.get(guid, [])]
        shrine = (patron.get("shrineBuildings") or [None])[0]
        shrine_name = ctx.name(shrine) if shrine else t("wiki.shrine")
        entries.append((float(balancing.get("shrineThreshold", 1000)), f"{t('wiki.shrine')}: {shrine_name}", "", shrine_lines, []))
        # wonder: an effect or an unlock (buildings, modules, units) for the whole empire
        wonder_name = ctx.i18n.loca(patron.get("wonderName"), "") or ctx.name(patron.get("wonder"))
        wonder_text = ctx.i18n.loca(patron.get("wonderDescription"), "") if patron.get("wonderDescription") else ""
        # unlocked buildings / modules with a name (troops are not part of the data: the description names them)
        unlocks = list({ctx.name(g): g for g in patron.get("wonderUnlocks") or [] if not ctx.name(g).isdigit()}.values())
        wonder_lines = lines_of.get(patron.get("wonder") or -1, [])
        entries.append(
            (float(balancing.get("wonderThreshold", 4000)), f"{t('patron.wonder')}: {wonder_name}", wonder_text, wonder_lines, unlocks)
        )
        # dominant patron: the patron with the highest devotion of the empire above the threshold
        dominant = float(balancing.get("dominantPatronThreshold", 7000))
        for entry in patron.get("dominantEffects", []):
            title = ctx.i18n.loca(entry.get("title"), "")
            description = ctx.i18n.loca(entry.get("description"), "") if entry.get("description") else ""
            entries.append((dominant, f"{t('patron.dominant')}: {title}", description, lines_of.get(entry["effect"], []), []))
        milestones = [{"devotion": d, "buffScaling": 1.0} for d, _, _, _, _ in entries]
        tips = [f"<b>{html.escape(title)}</b><br>{html.escape(text)}<br>{lines_html(ctx, lines)}" for _, title, text, lines, _ in entries]
        section.add(GlobalTrack(ctx, milestones, tips, devotion))
        details = patron.get("unlockDetails") or {}
        for threshold, title, text, lines, unlocks in entries:
            color = theme.GREEN if devotion >= threshold else theme.FG_DIM
            block = Block()
            block.add(
                rich(f"◆ <b>{html.escape(title)}</b> <span style='color:{color}'>({t('patron.from', devotion=fmt(threshold, 0))})</span>")
            )
            if text:
                note = label(text, wrap=True)
                note.setContentsMargins(18, 0, 0, 0)
                block.add(note)
            if lines:
                block.add(lines_box(ctx, lines, indent=18))
            for guid in unlocks:
                block.add(self._unlock(guid, details.get(str(guid)) or {}))
            section.add(block)
        section.add(label(t("wiki.globalTip"), "dim", wrap=True))
        return section

    def _unlock(self, guid: int, details: dict[str, Any]) -> QWidget:
        """An unlocked building or module: its name, its own effects (a shrine's attributes, a silo's productivity) and
        the goods it consumes."""
        ctx = self.ctx
        t = ctx.t
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(18, 2, 0, 0)
        box.setSpacing(4)
        head = label(f"{icon_html(ctx.data.icon_of(guid), 20)} <b>{html.escape(t('wiki.unlocks', what=ctx.name(guid)))}</b>")
        head.setTextFormat(Qt.TextFormat.RichText)
        box.addWidget(head)
        lines = [line for effect in details.get("effects") or [] for line in ctx.data.patron_effect_lines.get(effect, [])]
        if lines:
            box.addWidget(lines_box(ctx, lines, indent=22))
        cycle = float(details.get("cycleTime") or 0.0)
        for entry in details.get("inputs") or []:
            per_minute = entry["amount"] * 60.0 / cycle if cycle else entry["amount"]
            text = t("wiki.unlockInput", amount=fmt(per_minute, 2), good=ctx.name(entry["product"]))
            line = label(f"{icon_html(ctx.data.icon_of(entry['product']), 18)} {html.escape(text)}")
            line.setTextFormat(Qt.TextFormat.RichText)
            line.setContentsMargins(22, 0, 0, 0)
            box.addWidget(line)
        return holder
