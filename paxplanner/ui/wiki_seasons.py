"""Wiki: the two cycles of the game. The Latium volcano (DLC 1: dormant, awakening, eruption, winter, bloom) and the Nile
(DLC 3: harvest and flood season): timers, what is random, what differs the first time, effects and what the game says
about them. Data: ``volcano.json`` and ``seasons.json``."""

from __future__ import annotations

import html
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHeaderView,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.engine import Engine
from paxplanner.model.project import IslandPlan, Plan, SeasonSettings
from paxplanner.model.wiki import WikiData
from paxplanner.ui import theme
from paxplanner.ui.describe import effect_lines
from paxplanner.ui.widgets import AutoRowsTable, FlowLayout, Icons, TabStrip, clear_layout, fmt, icon_html, label
from paxplanner.ui.wiki_common import PoolHover, Section, effect_block, game_text, rich

Json = dict[str, Any]
# per position in the cycle
VOLCANO_COLOURS = ("#4f6b8a", "#c9a227", "#c0392b", "#9aa7b4", "#4f9d4f")
NILE_COLOURS = ("#c9a227", "#3f7fbf")
BAR_HEIGHT, LEGEND_HEIGHT, SWATCH, LEGEND_GAP = 28, 26, 12, 22
TABLE_ICON = 24
ORDINAL_LEVELS = 5  # the Volcanic Soil levels with a text of their own: "After the first eruption"
# the Game Setup's factors and their texts
SETUP_VALUES = {
    "DropsPerChunk": "setupDrops",
    "VolcanoIncidentAmountFactor": "setupAmount",
    "VolcanoIncidentIntervalFactor": "setupInterval",
    "VolcanoIncidentIntensityFactor": "setupIntensity",
}


def clock(minutes: float) -> str:
    """Minutes as the game's timers show them."""
    hours, rest = divmod(round(minutes), 60)
    return f"{hours}:{rest:02d} h" if hours else f"{rest} min"


class CycleBar(QWidget):
    """The parts of a cycle side by side, as long as they last, with a legend below."""

    def __init__(self, parts: list[tuple[str, float, str]]):
        super().__init__()
        self.parts = parts
        self.setMinimumHeight(BAR_HEIGHT + LEGEND_HEIGHT)

    def sizeHint(self) -> QSize:
        return QSize(600, BAR_HEIGHT + LEGEND_HEIGHT)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        total = sum(minutes for _, minutes, _ in self.parts) or 1.0
        left = 0.0
        for name, minutes, colour in self.parts:
            width = self.width() * minutes / total
            rect = QRect(round(left), 0, max(1, round(width)), BAR_HEIGHT)
            painter.fillRect(rect, QColor(colour))
            text = clock(minutes)
            if painter.fontMetrics().horizontalAdvance(f"{name} {text}") + 8 < rect.width():
                painter.setPen(QColor("#0b1626"))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{name} {text}")
            left += width
        x = 0
        painter.setPen(QColor(theme.FG_MAIN))
        for name, minutes, colour in self.parts:
            painter.fillRect(x, BAR_HEIGHT + 8, SWATCH, SWATCH, QColor(colour))
            text = f"{name} {clock(minutes)}"
            painter.drawText(x + SWATCH + 5, BAR_HEIGHT + 19, text)
            x += SWATCH + 5 + painter.fontMetrics().horizontalAdvance(text) + LEGEND_GAP


class ContentTable(AutoRowsTable):
    """As wide as its columns, also when they change later: the theme's fonts widen them when the table is first shown."""

    def updateGeometries(self) -> None:
        super().updateGeometries()
        self.setFixedWidth(self.horizontalHeader().length() + 2 * self.frameWidth())


def bullets(lines: list[str]) -> str:
    return "<br>".join(f"• {line}" for line in lines)


class SeasonsView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: WikiData, quest_data: Callable[[], Any], open_quest: Callable[[int], None]):
        super().__init__()
        source = data.season_wiki
        self.effects: Json = source.get("effects", {})
        self.ui_texts: Json = source.get("uiTexts", {})
        self.soil_maximum: dict[int, float] = {}  # effect -> what the highest Volcanic Soil level multiplies it by
        self.pools = PoolHover(ctx, source.get("assets", {}), self)
        self.ctx = ctx
        self.icons = icons
        self.quest_data = quest_data
        self.open_quest = open_quest
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        self.strip = TabStrip(["", ""], "subTab")
        root.addWidget(self.strip)
        self.stack = QStackedWidget()
        self.pages = [self._page(), self._page()]
        for scroll, _ in self.pages:
            self.stack.addWidget(scroll)
        root.addWidget(self.stack, 1)
        self.strip.currentChanged.connect(self.stack.setCurrentIndex)
        ctx.languageChanged.connect(self.rebuild)
        self.rebuild()

    @staticmethod
    def _page() -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setSpacing(8)
        scroll.setWidget(body)
        return scroll, layout

    def rebuild(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        regions = ctx.data.region_by_id
        volcano = ctx.data.volcanoes[0] if ctx.data.volcanoes else None
        nile = ctx.data.seasons[0] if ctx.data.seasons else None
        self.strip.set_labels(
            [
                t("seasonsPage.tabVolcano", region=ctx.i18n.loca(regions.get(volcano["region"] if volcano else "Roman"))),
                t("seasonsPage.tabNile", region=ctx.i18n.loca(regions.get(nile["region"] if nile else "Egyptian"), "")),
            ]
        )
        for (_, layout), config, fill in ((self.pages[0], volcano, self._fill_volcano), (self.pages[1], nile, self._fill_nile)):
            clear_layout(layout)
            if config is None:
                layout.addWidget(label(t("seasonsPage.noData"), "dim"))
            else:
                fill(layout, config)

    # ------------------------------------------------------------------ shared pieces

    def _table(self, headers: list[str], rows: list[list[Any]]) -> ContentTable:
        """Rows of text, as wide as their contents; a cell can be (icon, text)."""
        table = ContentTable(len(rows), len(headers), fit=True)
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setIconSize(QSize(TABLE_ICON, TABLE_ICON))
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        header.setStretchLastSection(False)
        for row, cells in enumerate(rows):
            for column, cell in enumerate(cells):
                item = (
                    QTableWidgetItem(self.icons.icon(cell[0], TABLE_ICON), cell[1]) if isinstance(cell, tuple) else QTableWidgetItem(cell)
                )
                table.setItem(row, column, item)
        table.adjust_rows()
        table.updateGeometries()
        return table

    def _effect_block(self, section: Section, guid: int, owner: str) -> None:
        """An effect as in the Item Inspector: its target pools (hovering lists their members) and the game's lines. The
        name only if it isn't the one of its phase or season (``owner``), which the section's title already shows."""
        effect = self.effects.get(str(guid))
        if effect is None:
            return
        name = self.ctx.i18n.loca(effect, "")
        if name != owner:
            icon = icon_html(self.ctx.data.icon_path(effect.get("icon")), 20)
            title = f"{icon} <span style='color:{theme.GOLD_SOFT}'><b>{html.escape(name)}</b></span>"
            maximum = self.soil_maximum.get(guid)
            if maximum is not None:
                soil = self.ctx.t("seasonsPage.levelTitle")
                title += f" – {html.escape(self.ctx.t('seasonsPage.levelScaled', soil=soil, max=fmt(maximum, 0)))}"
            section.add(rich(title))
        effect_block(self.ctx, section, effect, self.pools, self.ui_texts, depth=1)

    def _quest_buttons(self, guids: list[int]) -> QWidget:
        """A button per storyline that opens it in the Quests page."""
        holder = QWidget()
        holder.setObjectName("clear")
        flow = FlowLayout(holder, h_spacing=6, v_spacing=6)
        data = self.quest_data()
        by_guid = data.by_guid if data is not None else {}
        for guid in guids:
            quest = by_guid.get(guid)
            if quest is None:
                continue
            button = QPushButton(data.title(quest, self.ctx.language))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, g=guid: self.open_quest(g))
            flow.addWidget(button)
        return holder

    def _explainers(self, layout: QVBoxLayout, explainers: list[Json]) -> None:
        if not explainers:
            return
        section = Section(self.ctx.t("seasonsPage.gameTexts"))
        loca = self.ctx.i18n.loca
        for entry in explainers:
            lines = [game_text(loca(paragraph, "")) for paragraph in entry["paragraphs"]]
            section.add(rich(f"<b>{html.escape(loca(entry['topic'], ''))}</b><br>{bullets(lines)}"))
        layout.addWidget(section)

    # ------------------------------------------------------------------ volcano

    def _fill_volcano(self, layout: QVBoxLayout, config: Json) -> None:
        ctx, t = self.ctx, self.ctx.t
        loca = ctx.i18n.loca
        phases = config["phases"]
        names = {p["guid"]: loca(p) for p in phases}
        overtime = sum(p.get("maxAdded", 0.0) for p in phases if p.get("keepsOvertime"))
        shortest = sum(p["duration"] + p.get("minAdded", 0.0) for p in phases)
        longest = sum(p["duration"] + p.get("maxAdded", 0.0) for p in phases) + overtime

        section = Section(t("volcano.phases"))
        parts = [
            (loca(p), Engine.default_phase_minutes(p, phases), VOLCANO_COLOURS[i % len(VOLCANO_COLOURS)]) for i, p in enumerate(phases)
        ]
        section.add(rich(t("seasonsPage.cycle", min=clock(shortest), max=clock(longest), avg=clock(sum(m for _, m, _ in parts)))))
        section.add(CycleBar(parts))
        rows = []
        for phase in phases:
            first = phase.get("firstDuration") or [0.0, 0.0]
            extra = max(0.0, phase.get("maxAdded", 0.0)) + (overtime if phase.get("addsOvertime") else 0.0)
            added = f"{clock(phase.get('minAdded', 0.0))} – {clock(phase.get('maxAdded', 0.0))}" if phase.get("maxAdded") else "–"
            rows.append(
                [
                    (phase.get("icon"), loca(phase)),
                    clock(phase["duration"]),
                    added,
                    f"{clock(phase['duration'] + phase.get('minAdded', 0.0))} – {clock(phase['duration'] + extra)}",
                    f"{clock(first[0])} – {clock(first[1])}" if first[1] else "–",
                ]
            )
        section.add_left(
            self._table(
                [
                    t("volcano.phaseColumn"),
                    t("seasonsPage.colBase"),
                    t("seasonsPage.colAdded"),
                    t("seasonsPage.colTotal"),
                    t("seasonsPage.colFirst"),
                ],
                rows,
            )
        )
        keepers = ", ".join(loca(p) for p in phases if p.get("keepsOvertime"))
        receiver = next((loca(p) for p in phases if p.get("addsOvertime")), "")
        section.add(rich(t("seasonsPage.overtime", phases=html.escape(keepers), phase=html.escape(receiver), max=clock(overtime))))
        layout.addWidget(section)

        _, top = self._soil_levels(config)
        self.soil_maximum = {entry["effect"]: 1.0 + (top - 1) * entry.get("overdriveScale", 1.0) for entry in config["effects"]}
        self._first_eruption(layout, config, phases)
        for phase in phases:
            layout.addWidget(self._phase_section(phase, names))
        self._volcanic_soil(layout, config)
        self._obsidian(layout, config)
        self._game_setup(layout)
        decisions = config.get("decisions") or []
        if decisions:
            section = Section(t("seasonsPage.decisionsTitle"))
            for pool in decisions:
                text = t(
                    "seasonsPage.decisionsPool",
                    phase=html.escape(names.get(pool["phase"], "")),
                    limit=fmt(pool["limit"], 0),
                    cooldown=clock(pool["cooldown"]),
                )
                section.add(rich(text))
                section.add(self._quest_buttons(pool["storylines"]))
            layout.addWidget(section)
        self._explainers(layout, config.get("explainers") or [])
        layout.addWidget(label(t("seasonsPage.unverified"), "dim", wrap=True))

    def _first_eruption(self, layout: QVBoxLayout, config: Json, phases: list[Json]) -> None:
        t = self.ctx.t
        loca = self.ctx.i18n.loca
        first = config.get("firstRun") or {}
        dormant = next((p for p in phases if (p.get("firstDuration") or [0, 0])[1]), None)
        if dormant is None:
            return
        section = Section(t("seasonsPage.firstTitle"))
        low, high = dormant["firstDuration"]
        awakening = next((p for p in phases if p.get("abort")), None)
        lines = [
            t("seasonsPage.first1", phase=html.escape(loca(dormant)), min=clock(low), max=clock(high), base=clock(dormant["duration"])),
            t(
                "seasonsPage.first2",
                phase=html.escape(loca(awakening) if awakening else ""),
                timer=fmt(first.get("eruptionTimerMinutes", 0.0), 0),
            ),
            t("seasonsPage.first3", minutes=fmt(first.get("declinedMinutes", 0.0), 0)),
            t("seasonsPage.first4", minutes=fmt(first.get("requestMinutes", 0.0), 0)),
        ]
        section.add(rich(bullets(lines)))
        section.add(self._quest_buttons([g for g in (first.get("storyline"), first.get("preludeStoryline")) if g]))
        layout.addWidget(section)

    def _phase_section(self, phase: Json, names: dict[int, str]) -> Section:
        ctx, t = self.ctx, self.ctx.t
        title = f"{icon_html(ctx.data.icon_path(phase.get('icon')), 22)} {html.escape(ctx.i18n.loca(phase))}"
        section = Section(title)
        if phase.get("description"):
            section.add(rich(f"<i>{game_text(ctx.i18n.loca(phase['description'], ''))}</i>"))
        for guid in phase["effects"]:
            self._effect_block(section, guid, ctx.i18n.loca(phase))
        events: list[str] = []
        low, high = phase.get("tremors") or [0.0, 0.0]
        if high:
            offset = fmt(phase.get("tremorOffset", 0.0) * 100, 0)
            events.append(t("seasonsPage.tremors", min=fmt(low, 0), max=fmt(high, 0), offset=offset))
        for seconds in phase.get("tremorsAt") or []:
            events.append(t("seasonsPage.tremorAt", seconds=fmt(seconds, 0)))
        rockfall = phase.get("rockfall")
        if rockfall:
            pieces = [*rockfall["pieces"], 0.0, 0.0]
            events.append(
                t(
                    "seasonsPage.rockText",
                    delay=fmt(rockfall["delay"], 0),
                    duration=fmt(rockfall["impactDuration"], 0),
                    random=fmt(rockfall["impactRandomness"], 1),
                    fire=fmt(pieces[0], 0),
                    plain=fmt(pieces[1], 0),
                )
            )
        for flag, key in (
            ("preventsFestivals", "festivalsBlocked"),
            ("endsFestivals", "festivalsEnded"),
            ("pausesIncidents", "incidentsPaused"),
            ("pausesRuinRepair", "ruins"),
            ("raisesLevel", "raises"),
        ):
            if phase.get(flag):
                events.append(t(f"seasonsPage.{key}"))
        abort = phase.get("abort")
        if abort:
            events.append(
                t(
                    "seasonsPage.abort",
                    phase=html.escape(names.get(abort["phase"], "")),
                    value=fmt(abort["value"], 2),
                    modifier=fmt(abort["modifier"], 2),
                    factor=fmt(abort["nextDuration"], 2),
                    next=html.escape(ctx.i18n.loca(phase)),
                )
            )
        if events:
            section.add(rich(bullets(events)))
        goods = phase.get("unsellable") or []
        if goods:
            shown = ", ".join(f"{icon_html(ctx.data.icon_of(g), 18)} {html.escape(ctx.name(g))}" for g in goods)
            section.add(rich(f"{t('seasonsPage.unsellable')} {shown}"))
        return section

    @staticmethod
    def _soil_levels(config: Json) -> tuple[int, int]:
        """The highest Volcanic Soil level without and with the research."""
        base = 1 + int(config["defaultMaximumFactor"])
        return base, base + int(config["increasePerTech"])

    def _reached(self, level: int, base: int, tech: str) -> str:
        """The eruption that brings a Volcanic Soil level: the first one level 1, and so on."""
        t = self.ctx.t
        reached = t(f"seasonsPage.levelEruption{level}") if level <= ORDINAL_LEVELS else t("seasonsPage.levelEruption", count=level)
        return reached if level <= base else t("seasonsPage.levelResearch", reached=reached, tech=tech)

    def _volcanic_soil(self, layout: QVBoxLayout, config: Json) -> None:
        ctx, t = self.ctx, self.ctx.t
        base, top = self._soil_levels(config)
        tech = ctx.name(config["maximumIncreaseTech"])
        section = Section(t("seasonsPage.levelTitle"))
        section.add(rich(t("seasonsPage.levelIntro", max=base, top=top, tech=html.escape(tech))))
        rows = []
        for level in range(1, top + 1):
            effects = []
            for entry in config["effects"]:
                effect = ctx.data.effects.get(entry["effect"])
                if effect:
                    scale = 1.0 + (level - 1) * entry.get("overdriveScale", 1.0)
                    effects.append(f"{ctx.i18n.loca(effect)}: " + "; ".join(effect_lines(ctx, effect["buffs"], scale)))
            rows.append([str(level), self._reached(level, base, tech), "\n".join(effects)])
        section.add_left(self._table([t("seasonsPage.colLevel"), t("seasonsPage.colReached"), t("game.effects")], rows))
        layout.addWidget(section)

    def _obsidian(self, layout: QVBoxLayout, config: Json) -> None:
        ctx, t = self.ctx, self.ctx.t
        lode = config.get("lode")
        if not lode:
            return
        good = ctx.name(lode["product"])
        title = f"{icon_html(ctx.data.icon_of(lode['product']), 22)} {html.escape(good)}"
        section = Section(title)
        fallback = config.get("lodeFallback") or {}
        low, high = lode.get("levelAmount") or [0.0, 0.0]
        tech_low, tech_high = lode.get("techAmount") or [0.0, 0.0]
        tech = ctx.name(lode["increaseTech"])
        lines = [
            t("seasonsPage.lodeStart", amount=fmt(config.get("lodeStart", 0.0), 0)),
            t(
                "seasonsPage.lodeRefill",
                base=fmt(lode.get("eruptionBase", 0.0), 0),
                min=fmt(low, 0),
                max=fmt(high, 0),
                techMin=fmt(tech_low, 0),
                techMax=fmt(tech_high, 0),
                tech=html.escape(tech),
                distance=fmt(lode.get("distance", 0.0), 0),
            ),
            t("seasonsPage.lodeMaximum", amount=fmt(lode["increasePerTech"], 0), tech=html.escape(tech)),
            t(
                "seasonsPage.lodeFallback",
                below=fmt(fallback.get("below", 0.0), 0),
                amount=fmt(fallback.get("amount", 0.0), 0),
                batch=fmt(fallback.get("batch", 0.0), 0),
                cooldown=fmt(fallback.get("cooldown", 0.0), 0),
            ),
        ]
        section.add(rich(bullets(lines)))
        factors = config.get("lodeSizeFactor") or {}
        rows = [[size, fmt(amount, 0), f"×{fmt(factors.get(size) or 1.0, 1)}"] for size, amount in lode["maximum"].items()]
        section.add_left(self._table([t("seasonsPage.colSize"), t("seasonsPage.colMaximum"), t("seasonsPage.colFactor")], rows))
        layout.addWidget(section)

    def _game_setup(self, layout: QVBoxLayout) -> None:
        ctx, t = self.ctx, self.ctx.t
        rows = []
        for category_id in ("VolcanoEruptionActive", "VolcanoObsidianDrops", "VolcanoIncidents"):
            category = ctx.data.difficulty_category(category_id)
            if category is None:
                continue
            for option in category["options"]:
                values = ", ".join(self._setup_value(name, value) for name, value in option.get("values", {}).items() if value)
                rows.append(
                    [ctx.i18n.loca(category.get("loca"), category_id), ctx.i18n.loca(option.get("loca"), option["id"]), values or "–"]
                )
        section = Section(t("seasonsPage.setupTitle"))
        section.add_left(self._table([t("seasonsPage.colSetting"), t("seasonsPage.colChoice"), t("seasonsPage.colValues")], rows))
        section.add(label(t("seasonsPage.setupLeftover"), "dim", wrap=True))
        layout.addWidget(section)

    def _setup_value(self, name: str, value: float) -> str:
        text = SETUP_VALUES.get(name)
        if text is None:
            return f"{name} {fmt(value, 2)}"
        return f"{self.ctx.t(f'seasonsPage.{text}')} {(value - 1) * 100:+.0f}%"

    # ------------------------------------------------------------------ Nile

    def _fill_nile(self, layout: QVBoxLayout, config: Json) -> None:
        ctx, t = self.ctx, self.ctx.t
        loca = ctx.i18n.loca
        seasons = config["seasons"]
        section = Section(t("seasons.seasons"))
        parts = [(loca(s), s["duration"], NILE_COLOURS[i % len(NILE_COLOURS)]) for i, s in enumerate(seasons)]
        section.add(rich(t("seasonsPage.yearText", year=clock(sum(s["duration"] for s in seasons)))))
        section.add(CycleBar(parts))
        start = next((s for s in seasons if s["guid"] == config.get("startSeason")), None)
        rows = []
        for season in seasons:
            first = clock(config["startDuration"]) if season is start and config.get("startDuration") else "–"
            river = f"{fmt(season.get('riverHeight', 0.0), 2)} ({fmt(season.get('riverChange', 0.0), 0)} min)"
            rows.append([(season.get("icon"), loca(season)), clock(season["duration"]), first, river])
        section.add_left(
            self._table([t("seasons.season"), t("seasonsPage.colBase"), t("seasonsPage.colFirst"), t("seasonsPage.colRiver")], rows)
        )
        lines = []
        if start is not None:
            lines.append(
                t(
                    "seasonsPage.firstSeason",
                    season=html.escape(loca(start)),
                    first=clock(config["startDuration"]),
                    normal=clock(start["duration"]),
                )
            )
        lines.append(t("seasonsPage.noRandom"))
        if all(p.startswith("Human") for s in seasons for p in s.get("profiles", [])):
            lines.append(t("seasonsPage.playersOnly"))
        output = self._average_output(config)
        if output is not None:
            lines.append(t("seasons.output", building=t("seasons.floodplain"), factor=fmt(output, 2)))
        section.add(rich(bullets(lines)))
        layout.addWidget(section)

        section = Section(t("seasonsPage.startTitle"))
        section.add(rich(t("seasonsPage.startText")))
        section.add(self._quest_buttons(config.get("enabledBy") or []))
        layout.addWidget(section)

        for season in seasons:
            title = f"{icon_html(ctx.data.icon_path(season.get('icon')), 22)} {html.escape(loca(season))}"
            part = Section(title)
            for entry in season["effects"]:
                self._effect_block(part, entry["effect"], loca(season))
            scaled = [entry for entry in season["effects"] if entry.get("scale", 1.0) != 1.0]
            for unlock in config.get("unlocks") or []:
                if unlock["guid"] != season.get("scaleUnlock") or not scaled:
                    continue
                reduced = [
                    html.escape(line)
                    for entry in scaled
                    for line in effect_lines(ctx, (ctx.data.effects.get(entry["effect"]) or {}).get("buffs", []), entry["scale"])
                ]
                text = t(
                    "seasonsPage.hapy",
                    name=html.escape(loca(unlock)),
                    description=html.escape(loca(unlock.get("description"), "")),
                    reduced="; ".join(reduced),
                )
                part.add(rich(text))
                if not unlock.get("obtainable"):
                    part.add(rich(t("seasonsPage.hapyMissing", name=html.escape(loca(unlock)))))
            layout.addWidget(part)
        self._explainers(layout, config.get("explainers") or [])

    def _average_output(self, config: Json) -> float | None:
        """Output of a floodplain farm over the year compared to the same farm without seasons."""
        data = self.ctx.data
        session = next((s["guid"] for s in data.playable_sessions() if s.get("regionId") == config["region"]), None)
        targets: set[int] = set()
        for season in config["seasons"]:
            for entry in season["effects"]:
                effect = data.effects.get(entry["effect"]) or {}
                calcs = [(data.buffs.get(b) or {}).get("calc") or {} for b in effect.get("buffs", [])]
                if any(c.get("productivity") or c.get("productivityFactor") or c.get("additionalOutputs") for c in calcs):
                    targets.update(effect.get("targets", []))
        factory = next((f for f in data.factories.values() if f.guid in targets and f.inputs == []), None)
        if session is None or factory is None:
            return None
        island = IslandPlan("season", session)
        plain = Engine(data, Plan(islands=[island], seasons=SeasonSettings(enabled=False))).boost(island, factory)
        boost = Engine(data, Plan(islands=[island], seasons=SeasonSettings(enabled=True))).boost(island, factory)
        return boost.factor * (1 + boost.extra_same) / (plain.factor * (1 + plain.extra_same))
