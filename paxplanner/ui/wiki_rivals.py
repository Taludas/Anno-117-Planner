"""Wiki: the rivals and the emperors (``rivals.json``). Rivals: who they are, their favourite patron, where they settle, their main quest,
their alliance effect and the items it boosts, the item they leave when defeated, whether they romanize, what they trade
passively per game phase and what they like and dislike with the value the game checks.
Emperors: what they like and dislike (traits of decisions, each decision with a button to its quest), their exclusive
requests and, side by side as in the game's infotips, what each reputation zone and imperial title means for the player."""

from __future__ import annotations

import html
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model import quests as Q
from paxplanner.model.wiki import Describer, WikiData, interval_text, zone_text
from paxplanner.ui import theme
from paxplanner.ui.widgets import FlowLayout, Icons, clear_layout, fmt, icon_html, label, remember_splitter
from paxplanner.ui.wiki_common import PoolHover, Section, effect_block, game_text, icon_row, list_heading, rich, separator
from paxplanner.ui.wiki_festivals import icon_flow
from paxplanner.ui.wiki_items import condition_inline

Json = dict[str, Any]
PORTRAIT = 140
PATRON_ICON = 52
REGION_ICON = 24
CARD_ICON = 44
LINE_ICON = 24
UNIT_ICON = 26
DECISION_INDENT = 34
CONSUL_STATE = "Consul"
PHASES = ("EarlyGame", "EarlyMidGame", "MidGame", "LateMidGame", "LateGame", "EndGame")
PRODUCT_ICON = 30
MAX_CHECK, MAX_TIMER = 160, 14  # characters of a checked value
META_REGION = "Meta"
MAIN_QUEST_GROUP = "rivals"
MAIN_QUEST_MARK = "SPQL W"  # the rival's own quest line among the residents' quests (Concordia)


def useful_check(text: str) -> bool:
    """A checked value worth showing: not an empty one ("War score:"), an unnamed counter, a timer of the reason ("for
    5 s"), an internal island file name or the long list of difficulty settings that excludes some games."""
    text = text.strip()
    return bool(text) and not (
        text.endswith(":")
        or text.startswith("None")
        or len(text) > MAX_CHECK
        or text.endswith(" s")
        and len(text) < MAX_TIMER
        or "_dlc" in text
    )


class RivalsView(QWidget):
    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        data: WikiData,
        quest_data: Callable[[], Q.QuestData | None] = lambda: None,
        open_quest: Callable[[int], None] = lambda _: None,
        open_unlock: Callable[[Json], None] = lambda _: None,
    ):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.quest_data = quest_data
        self.open_quest = open_quest
        self.open_unlock = open_unlock
        source = data.rivals
        self.source = source
        self.rivals: list[Json] = source.get("rivals", [])
        self.emperors: list[Json] = source.get("emperors", [])
        self.zones: Json = source.get("zones", {})
        self.assets: Json = source.get("assets", {})
        self.ui_texts: Json = source.get("uiTexts", {})
        self.pools = PoolHover(ctx, self.assets, self)
        self.people = {p["guid"]: p for p in (*self.rivals, *self.emperors)}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.setIconSize(QSize(44, 44))
        self.list.currentItemChanged.connect(lambda *_: self._show())
        splitter.addWidget(self.list)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.detail_scroll = scroll
        body = QWidget()
        self.detail = QVBoxLayout(body)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.detail.setSpacing(8)
        scroll.setWidget(body)
        splitter.addWidget(scroll)
        remember_splitter(ctx, splitter, "rivals", [300, 1240])
        root.addWidget(splitter, 1)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def retranslate(self) -> None:
        current = self.list.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        self.list.blockSignals(True)
        self.list.clear()
        for title, people in ((self.ctx.t("rival.rivals"), self.rivals), (self.ctx.t("rival.emperors"), self.emperors)):
            list_heading(self.list, title)
            for person in people:
                item = QListWidgetItem(self.icons.icon(person.get("portrait"), 44), self.ctx.i18n.loca(person.get("loca"), person["name"]))
                item.setData(Qt.ItemDataRole.UserRole, person["guid"])
                self.list.addItem(item)
                if person["guid"] == selected:
                    self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count() > 1:
            self.list.setCurrentRow(1)
        self.list.blockSignals(False)
        self._show()

    # ------------------------------------------------------------------ helpers

    def _go_to(self, text: str, callback: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _=False: callback())
        return button

    def _row(self, text: str, button: QPushButton | None = None) -> QWidget:
        """Rich text and, right next to it, a button."""
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        words = label(text)
        words.setTextFormat(Qt.TextFormat.RichText)
        row.addWidget(words)
        if button is not None:
            row.addWidget(button)
        row.addStretch(1)
        return holder

    def _describer(self) -> Describer:
        ctx = self.ctx
        texts = self.source.get("conditionTexts") or {}
        return Describer(
            ctx.t,
            self.pools.name,
            lambda guid: list((self.assets.get(str(guid)) or {}).get("members") or []),
            lambda text_id: ctx.i18n.loca(texts.get(str(text_id)), "") if texts.get(str(text_id)) else "",
            attribute=lambda literal: ctx.i18n.loca(ctx.data.need_attributes.get(literal), literal),
            zone=lambda literal: zone_text(ctx.t, self.zones, literal, ctx.i18n.loca),
        )

    def _quest_title(self, guid: int) -> str:
        quests = self.quest_data()
        quest = quests.by_guid.get(guid) if quests else None
        return quests.title(quest, self.ctx.language) if quests and quest else str(guid)

    def main_quests(self, rival: int) -> list[int]:
        """The rival's own quest line(s)."""
        quests = self.quest_data()
        if quests is None:
            return []
        active = [q for q in quests.by_guid.values() if not q.get("unused")]
        own = [q["guid"] for q in active if q.get("group") == MAIN_QUEST_GROUP and q.get("giver") == rival]
        return own or [q["guid"] for q in active if MAIN_QUEST_MARK in (q.get("name") or "") and rival in (q.get("characters") or [])]

    # ------------------------------------------------------------------ parts

    def _head(self, person: Json) -> QHBoxLayout:
        ctx = self.ctx
        head = QHBoxLayout()
        picture = QLabel()
        picture.setPixmap(self.icons.pixmap(person.get("portrait"), PORTRAIT))
        head.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.addWidget(label(ctx.i18n.loca(person.get("loca"), person["name"]), "title"))
        if person.get("short"):
            words.addWidget(rich(game_text(ctx.i18n.loca(person["short"], "")), "subtitle"))
        if person.get("description"):
            words.addWidget(rich(game_text(ctx.i18n.loca(person["description"], ""))))
        if person.get("patron"):
            words.addWidget(self._patron(person["patron"]))
        if person.get("forbiddenRegions"):
            words.addWidget(self._settles(person["forbiddenRegions"]))
        words.addStretch(1)
        head.addLayout(words, 1)
        return head

    def _patron(self, patron: Json) -> QWidget:
        """The favourite patron stands out at the end of the introduction."""
        ctx = self.ctx
        name = html.escape(ctx.i18n.loca(patron.get("loca"), "?"))
        icon = icon_html(ctx.data.icon_path(patron.get("icon")), PATRON_ICON)
        return self._row(
            f"{icon} <span style='color:{theme.GOLD}; font-size:15pt'><b>{html.escape(ctx.t('rival.patron', patron=name))}</b></span>"
        )

    def _settles(self, forbidden: list[str]) -> QWidget:
        """The regions a rival is limited to."""
        ctx = self.ctx
        allowed = [r for r in ctx.data.regions.values() if r.get("id") != META_REGION and r.get("id") not in forbidden]
        names = ", ".join(f"{icon_html(ctx.data.icon_path(r.get('icon')), REGION_ICON)} {html.escape(ctx.i18n.loca(r))}" for r in allowed)
        return self._row(f"<b>{ctx.t('rival.regions', regions=names)}</b>")

    def _alliance(self, rival: Json) -> Section:
        ctx = self.ctx
        section = Section(ctx.t("rival.alliance"))
        if rival.get("allianceDescription"):
            section.add(rich(f"<span style='color:{theme.FG_DIM}'>{game_text(ctx.i18n.loca(rival['allianceDescription'], ''))}</span>"))
        if rival.get("alliance"):
            effect_block(ctx, section, rival["alliance"], self.pools, self.ui_texts)
        items = rival.get("allianceItems") or []
        if items:
            section.box.addSpacing(6)
            section.add(rich(f"<b>{html.escape(ctx.t('rival.allianceItems'))}</b>"))
            for item in items:
                text = f"{icon_html(ctx.data.icon_path(item.get('icon')), 28)} {html.escape(ctx.i18n.loca(item.get('loca'), '?'))}"
                section.add(
                    self._row(text, self._go_to(ctx.t("rival.goTo"), lambda g=item["guid"]: self.open_unlock({"kind": "item", "guid": g})))
                )
        return section

    def _quests_section(self, title: str, guids: list[int], note: str = "") -> Section:
        ctx = self.ctx
        section = Section(title)
        if note:
            section.add(label(note, "dim", wrap=True))
        for guid in guids:
            section.add(
                self._row(html.escape(self._quest_title(guid)), self._go_to(ctx.t("rival.goTo"), lambda g=guid: self.open_quest(g)))
            )
        return section

    def _character(self, rival: Json) -> Section:
        """When defeated and how they romanize."""
        ctx = self.ctx
        t = ctx.t
        section = Section(t("rival.character"))
        item = rival.get("defeatItem")
        if item:
            icon = icon_html(ctx.data.icon_path(item.get("icon")), 28)
            text = t("rival.defeatItem", item=f"{icon} {html.escape(ctx.i18n.loca(item.get('loca'), '?'))}")
            section.add(self._row(text, self._go_to(t("rival.goTo"), lambda: self.open_unlock({"kind": "item", "guid": item["guid"]}))))
        for region_id, direction in (rival.get("romanization") or {}).items():
            region = next((r for r in ctx.data.regions.values() if r.get("id") == region_id), None)
            if region is not None:
                icon = icon_html(ctx.data.icon_path(region.get("icon")), 22)
                section.add(rich(f"{icon} {html.escape(ctx.i18n.loca(region))}: {html.escape(t(f'rival.romanization.{direction}'))}"))
        return section

    def _trades(self, rival: Json) -> Section:
        ctx = self.ctx
        t = ctx.t
        section = Section(t("rival.trades"))
        section.add(self._row(html.escape(t("rival.tradesNote")), self._go_to(t("rival.goTo"), lambda: ctx.openTrader.emit(rival["guid"]))))
        holder = QWidget()
        holder.setObjectName("clear")
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.addWidget(label(t("rival.offers"), "subtitle"), 0, 1)
        grid.addWidget(label(t("rival.requests"), "subtitle"), 0, 2)
        row = 1
        for phase in PHASES:
            trade = (rival.get("trades") or {}).get(phase)
            if not trade:
                continue
            grid.addWidget(label(t(f"trade.governorPhase.{phase}")), row, 0, Qt.AlignmentFlag.AlignTop)
            for column, key in ((1, "offers"), (2, "requests")):
                goods = [{"icon": g, "name": ctx.name(g)} for g in trade.get(key, [])]
                grid.addWidget(icon_flow(self.icons, goods, PRODUCT_ICON), row, column)
            row += 1
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        section.add(holder)
        return section

    def _reason_line(self, reason: Json, describer: Describer, colour: str) -> list[QWidget]:
        """The reason's title with its value and, below, what the game checks."""
        ctx = self.ctx
        text = html.escape(ctx.i18n.loca(reason.get("headline"), ""))
        line = rich(f"<span style='color:{colour}'><b>{fmt(reason['value'], 0, sign=True)}</b></span> {text}")
        if reason.get("body"):
            line.setToolTip(game_text(ctx.i18n.loca(reason["body"], "")))
        widgets: list[QWidget] = [line]
        checks = [
            condition_inline([ln for ln in describer.lines(tree) if useful_check(ln.text)]) for tree in reason.get("conditions") or []
        ]
        checked = "; ".join(dict.fromkeys(c for c in checks if c))
        if checked:
            suffix = f" ({ctx.t('rival.relative')})" if reason.get("relative") else ""
            detail = rich(f"<span style='color:{theme.FG_DIM}; font-size:9pt'>{html.escape(checked + suffix)}</span>")
            detail.setContentsMargins(24, 0, 0, 2)
            widgets.append(detail)
        return widgets

    def _reasons(self, rival: Json) -> QWidget:
        """What raises and lowers their will to make treaties: two columns, strongest first."""
        ctx = self.ctx
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        reasons = rival.get("reasons", [])
        likes = [r for r in reasons if r["value"] > 0]
        dislikes = sorted((r for r in reasons if r["value"] < 0), key=lambda r: r["value"])
        describer = self._describer()
        for title, entries, colour in ((ctx.t("rival.likes"), likes, theme.GREEN), (ctx.t("rival.dislikes"), dislikes, theme.RED)):
            section = Section(title)
            for reason in entries:
                for widget in self._reason_line(reason, describer, colour):
                    section.add(widget)
            row.addWidget(section, 1, Qt.AlignmentFlag.AlignTop)
        return holder

    def _decision_quest(self, decision: int) -> int | None:
        """The quest line a decision belongs to."""
        quests = self.quest_data()
        if quests is None:
            return None
        return decision if decision in quests.by_guid else quests.component_owner().get(decision)

    def _decision_row(self, option: Json, value: float) -> QWidget:
        """A decision option with what it changes, and a button to its quest if it has one."""
        ctx = self.ctx
        intensity = (self.source.get("traitIntensity") or {}).get(option.get("intensity"), 1.0)
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(DECISION_INDENT, 0, 0, 0)
        row.addWidget(
            rich(f"<b>{fmt(value * float(intensity), 0, sign=True)}</b> &nbsp;{game_text(ctx.i18n.loca(option.get('text'), ''))}"), 1
        )
        quest = self._decision_quest(option["decision"])
        if quest is not None:
            button = self._go_to(ctx.t("rival.goTo"), lambda: self.open_quest(quest))
            button.setToolTip(html.escape(self._quest_title(quest)))
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        return holder

    def _trait(self, trait: str, value: float, colour: str) -> QWidget:
        """A trait with an arrow that unfolds the decision options tagged with it."""
        ctx = self.ctx
        t = ctx.t
        tagged = (self.source.get("traitOptions") or {}).get(trait) or []
        holder = QWidget()
        holder.setObjectName("clear")
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        toggle = QToolButton()
        toggle.setArrowType(Qt.ArrowType.RightArrow)
        toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle.setEnabled(bool(tagged))
        top.addWidget(toggle)
        top.addWidget(
            rich(
                f"<span style='color:{colour}'><b>{fmt(value, 0, sign=True)}</b></span> {html.escape(t(f'rival.trait.{trait}'))}"
                f" <span style='color:{theme.FG_DIM}'>({html.escape(t('rival.traitDecisions', count=len(tagged)))})</span>"
            ),
            1,
        )
        box.addLayout(top)
        details = QWidget()
        details.setObjectName("clear")
        rows = QVBoxLayout(details)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(3)
        details.hide()
        box.addWidget(details)

        def flip() -> None:
            if not rows.count():  # built on demand: most stay closed
                for option in tagged:
                    rows.addWidget(self._decision_row(option, value))
            details.setVisible(details.isHidden())
            toggle.setArrowType(Qt.ArrowType.RightArrow if details.isHidden() else Qt.ArrowType.DownArrow)

        toggle.clicked.connect(lambda _=False: flip())
        return holder

    def _traits(self, emperor: Json) -> QWidget:
        """Likes and dislikes: the decision options tagged with a trait change the reputation by the trait's value times
        the option's intensity."""
        t = self.ctx.t
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        traits = emperor.get("traits") or {}
        groups = (
            (t("rival.likes"), [(k, v) for k, v in traits.items() if v > 0], theme.GREEN),
            (t("rival.dislikes"), [(k, v) for k, v in traits.items() if v < 0], theme.RED),
        )
        for title, entries, colour in groups:
            section = Section(title)
            for trait, value in entries:
                section.add(self._trait(trait, value, colour))
            row.addWidget(section, 1, Qt.AlignmentFlag.AlignTop)
        return holder

    def _icon_line(self, icon: Any, text: str, value: str = "") -> QWidget:
        """A line of a zone or title: icon, rich text that wraps, the value at the right edge."""
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        picture = QLabel()
        picture.setPixmap(self.icons.pixmap(icon, LINE_ICON))
        picture.setFixedWidth(LINE_ICON)
        row.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(rich(text), 1)
        if value:
            row.addWidget(rich(value), 0, Qt.AlignmentFlag.AlignTop)
        return holder

    def _card(self, icon: Any, title: str, subtitle: str) -> Section:
        """A zone or title as in the game's infotip: icon, name and kind above a gold line."""
        card = Section()
        head = QHBoxLayout()
        head.setSpacing(10)
        picture = QLabel()
        picture.setPixmap(self.icons.pixmap(icon, CARD_ICON))
        head.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(rich(f"<span style='font-size:13pt'><b>{html.escape(title)}</b></span>"))
        words.addWidget(label(subtitle, "dim"))
        head.addLayout(words, 1)
        card.box.addLayout(head)
        card.add(separator())
        card.box.addSpacing(4)
        return card

    def _consequences(self, card: Section, entry: Json) -> None:
        """The effects below "Globally:" with its symbol, then the unlocked and locked consequences."""
        ctx = self.ctx
        effects = entry.get("effects") or []
        if effects:
            scope = (self.ui_texts.get("Scope") or {}).get("Meta") or {}
            holder = QWidget()
            holder.setObjectName("clear")
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 2, 0, 0)
            row.addWidget(rich(f"<b>{html.escape(ctx.i18n.loca(scope.get('loca'), ''))}</b>"), 1)
            picture = QLabel()
            picture.setPixmap(self.icons.pixmap(scope.get("icon"), LINE_ICON))
            row.addWidget(picture)
            card.add(holder)
            texts = self.source.get("titleTexts") or {}
            for line in effects:
                cost = bool(line.get("settlementCost"))
                name = texts.get("settlementCost") if cost else None
                icon = self.source.get("settlementIcon") if cost else line.get("icon")
                text = html.escape(ctx.i18n.loca(name or line.get("text"), ""))
                card.add(self._icon_line(icon, text, str(line.get("value") or "")))
        for unlock in entry.get("unlocks") or []:
            card.add(self._icon_line(unlock.get("icon"), game_text(ctx.i18n.loca(unlock.get("loca"), ""))))

    def _zone(self, zone: Json) -> Section:
        ctx = self.ctx
        info = self.zones.get(zone["zone"]) or {}
        bounds = f"{fmt(info['from'], 0)} … {fmt(info['to'], 0)}" if "from" in info and "to" in info else ""
        card = self._card(info.get("icon"), ctx.i18n.loca(info.get("loca"), zone["zone"]), bounds)
        self._consequences(card, zone)
        card.box.addStretch(1)
        return card

    def _title(self, title: Json) -> Section | None:
        """An imperial title; the game's states while one is pending have no name and are not shown."""
        ctx = self.ctx
        info = self.zones.get(title["state"]) or {}
        if not info.get("loca"):
            return None
        texts = self.source.get("titleTexts") or {}
        card = self._card(info.get("icon"), ctx.i18n.loca(info["loca"], title["state"]), ctx.i18n.loca(texts.get("imperialTitle"), ""))
        card.add(rich(html.escape(ctx.i18n.loca(texts.get("privileges"), ""))))
        card.box.addSpacing(4)
        for line in info.get("descriptions") or []:
            card.add(self._icon_line(line.get("icon"), game_text(ctx.i18n.loca(line.get("text"), ""))))
        self._consequences(card, title)
        if title["state"] == CONSUL_STATE and texts.get("consulWar"):
            card.box.addSpacing(4)
            note = label(ctx.i18n.loca(texts["consulWar"], ""), "dim", wrap=True)
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.add(note)
        card.box.addStretch(1)
        return card

    def _unit_cell(self, units: list[Json]) -> QWidget:
        """Icons with their numbers (tooltip: the unit); the total first: how strong the wave is."""
        ctx = self.ctx
        holder = QWidget()
        holder.setObjectName("clear")
        flow = FlowLayout(holder, h_spacing=10, v_spacing=2)
        flow.addWidget(rich(f"<span style='color:{theme.GOLD}'><b>Σ {sum(u['amount'] for u in units)}</b></span>"))
        for unit in units:
            cell = icon_row(ctx.data.icon_path(unit.get("icon")), str(unit["amount"]), UNIT_ICON)
            role = str(unit.get("name") or "").rsplit(" - ", 1)[-1]
            key = f"rival.shipRole.{role}"
            kind = ctx.t(key) if ctx.t(key) != key else ""
            name = ctx.i18n.loca(unit.get("loca"), str(unit.get("name") or ""))
            cell.setToolTip(f"{name} ({kind})" if kind else name)
            flow.addWidget(cell)
        return holder

    def _rebellion(self, emperor: Json) -> Section | None:
        """The waves the emperor sends at a rebel: when they come and what they bring."""
        ctx = self.ctx
        t = ctx.t
        data = emperor.get("rebellion") or {}
        waves = data.get("waves") or []
        if not waves:
            return None
        section = Section(t("rival.rebellionTitle"))
        section.add(
            label(
                t(
                    "rival.rebellionNote",
                    count=len(waves),
                    minutes=fmt(float(waves[0]["seconds"]) / 60, 0),
                    extra=fmt(float(data.get("extraSeconds") or 0) / 60, 0),
                ),
                "dim",
                wrap=True,
            )
        )
        holder = QWidget()
        holder.setObjectName("clear")
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(3)
        for column, key in enumerate(("rival.wave", "rival.waveWait", "rival.warships", "rival.landingShips", "rival.troops")):
            grid.addWidget(label(t(key), "subtitle"), 0, column)
        for row, wave in enumerate(waves, 1):
            grid.addWidget(label(str(row)), row, 0)
            grid.addWidget(label(interval_text(float(wave["seconds"]) / 60)), row, 1)
            for column, key in ((2, "warships"), (3, "landing"), (4, "troops")):
                grid.addWidget(self._unit_cell(wave.get(key) or []), row, column)
        grid.setColumnStretch(2, 2)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(4, 2)
        section.add(holder)
        section.add(
            label(
                t(
                    "rival.rebellionFiles",
                    timer=fmt(float(data.get("lastWaveSeconds") or 0) / 60, 0),
                    win=fmt(data.get("lastWaveWin") or 0, 0),
                    defeat=fmt(data.get("defeatPercent") or 0, 0),
                    bonus=fmt(data.get("loyalistBonus") or 0, 0),
                ),
                "dim",
                wrap=True,
            )
        )
        return section

    def _side_by_side(self, cards: list[Section | None]) -> QWidget:
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        for card in cards:
            if card is not None:
                row.addWidget(card, 1)
        return holder

    def _show_emperor(self, emperor: Json) -> None:
        ctx = self.ctx
        if emperor.get("traits"):
            self.detail.addWidget(label(ctx.t("rival.traitsNote"), "dim", wrap=True))
            self.detail.addWidget(self._traits(emperor))
        else:
            self.detail.addWidget(label(ctx.t("rival.noTraits"), "dim", wrap=True))
        if emperor.get("exclusiveRequests"):
            shared = len(emperor.get("requests") or []) - len(emperor["exclusiveRequests"])
            note = ctx.t("rival.requestsNote", shared=shared)
            self.detail.addWidget(self._quests_section(ctx.t("rival.exclusiveRequests"), emperor["exclusiveRequests"], note))
        self.detail.addWidget(label(ctx.t("rival.zonesTitle"), "subtitle"))
        self.detail.addWidget(label(ctx.t("rival.zonesNote"), "dim", wrap=True))
        self.detail.addWidget(self._side_by_side([self._zone(zone) for zone in emperor["zones"]]))
        self.detail.addWidget(label(ctx.t("rival.titlesTitle"), "subtitle"))
        self.detail.addWidget(self._side_by_side([self._title(title) for title in emperor.get("titles") or []]))
        rebellion = self._rebellion(emperor)
        if rebellion is not None:
            self.detail.addWidget(rebellion)

    def _show(self) -> None:
        clear_layout(self.detail)
        self.detail_scroll.verticalScrollBar().setValue(0)
        current = self.list.currentItem()
        person = self.people.get(current.data(Qt.ItemDataRole.UserRole)) if current is not None else None
        if person is None:
            return
        self.detail.addLayout(self._head(person))
        if "zones" in person:
            self._show_emperor(person)
            return
        main = self.main_quests(person["guid"])
        if main:
            self.detail.addWidget(self._quests_section(self.ctx.t("rival.mainQuest"), main))
        if person.get("alliance") or person.get("allianceDescription"):
            self.detail.addWidget(self._alliance(person))
        if person.get("defeatItem") or person.get("romanization"):
            self.detail.addWidget(self._character(person))
        if person.get("trades"):
            self.detail.addWidget(self._trades(person))
        if person.get("reasons"):
            self.detail.addWidget(label(self.ctx.t("rival.reasonsNote"), "dim", wrap=True))
            self.detail.addWidget(self._reasons(person))
