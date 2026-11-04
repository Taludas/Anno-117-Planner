"""Wiki: achievements by category, with the in-game hint and the condition the game really checks (its trigger).

The condition is shown when it tells more than the hint: it counts only the members of an asset pool (e.g. the
fields of some farms), uses numbers the hint does not mention, or has several parts. "Show every condition" shows
it for all achievements. Achievements that check a variable set at the end of a quest line have a button that opens
the quest line in the Quests page."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model import quests as Q
from paxplanner.model.wiki import ConditionLine, Describer, WikiData, unnamed_pool, variable_quests, zone_text
from paxplanner.ui import theme
from paxplanner.ui.widgets import Icons, clear_layout, icon_html, label, remember_splitter
from paxplanner.ui.wiki_common import rich

ICON_SIZE = 88
MEMBER_LIMIT = 40
DIFFICULTY_COLORS = {"Bronze": "#b0703a", "Silver": "#c0c6cc", "Gold": "#d4af37"}
SOLVED_BACKGROUND = "#1f4a2a"
# fame points per difficulty (not in the game files; the values the game awards)
FAME = {"Bronze": 15, "Silver": 30, "Gold": 50}
STRIPE_WIDTH = 6
CARD_SPACING = 12
# the "show the conditions" setting (a new key: every user starts with the conditions hidden)
SHOW_CONDITIONS = "wiki_show_conditions"


class AchievementsView(QWidget):
    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        data: WikiData,
        quest_data: Callable[[], Q.QuestData | None],
        open_quest: Callable[[int], None] = lambda _: None,
    ):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data = data.achievements
        self.quest_data = quest_data
        self.open_quest = open_quest
        self._variables: dict[str, list[int]] | None = None
        self.by_guid: dict[int, dict[str, Any]] = {a["guid"]: a for a in self.data.get("achievements", [])}
        self.assets: dict[str, dict[str, Any]] = self.data.get("assets", {})
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setIconSize(QSize(48, 48))
        self.list.currentRowChanged.connect(lambda _: self.show_set())
        left_box.addWidget(self.list, 1)
        self.show_all = QCheckBox()
        self.show_all.setChecked(bool(ctx.settings.get(SHOW_CONDITIONS, False)))
        self.show_all.toggled.connect(self._toggle_all)
        left_box.addWidget(self.show_all)
        splitter.addWidget(left)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 4, 12, 12)
        self.body_layout.setSpacing(8)
        self.scroll_area.setWidget(self.body)
        splitter.addWidget(self.scroll_area)
        root.addWidget(splitter)
        remember_splitter(ctx, splitter, "wiki_achievements", [320, 1400])
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def _toggle_all(self, on: bool) -> None:
        self.ctx.settings[SHOW_CONDITIONS] = on
        self.ctx.save_settings()
        self.show_set()

    # ------------------------------------------------------------------ names

    def name(self, guid: int) -> str:
        status = next((st for sts in self.ctx.data.city_status.values() for st in sts if st["guid"] == guid), None)
        if status is not None:
            return self.ctx.i18n.loca(status)
        entry = self.assets.get(str(guid))
        if entry and entry.get("loca"):
            return self.ctx.i18n.loca(entry["loca"], entry.get("name") or str(guid))
        known = self.ctx.name(guid)
        if known != str(guid):
            return known
        if entry and entry.get("members"):
            return unnamed_pool(self.ctx.t, entry["members"], self.template)
        quests = self.quest_data()
        owner = quests.component_owner().get(guid) if quests else None
        if quests and owner in quests.by_guid:
            # a step of a quest line ("PlaceBet"): the quest line and the step
            step = Q.pretty_name(str(entry.get("name"))) if entry and entry.get("name") else ""
            return (
                f"{quests.title(quests.by_guid[owner], self.ctx.language)} ({step})"
                if step
                else quests.title(quests.by_guid[owner], self.ctx.language)
            )
        return Q.pretty_name(str(entry.get("name"))) if entry and entry.get("name") else str(guid)

    def template(self, guid: int) -> str:
        return str((self.assets.get(str(guid)) or {}).get("template") or "")

    def members(self, guid: int) -> list[int]:
        return list((self.assets.get(str(guid)) or {}).get("members") or [])

    def condition_text(self, text_id: int) -> str:
        values = (self.data.get("conditionTexts") or {}).get(str(text_id)) or {}
        return self.ctx.i18n.loca(values, "") if values else ""

    def quest_guids(self, variable: str) -> list[int]:
        quests = self.quest_data()
        if quests is None:
            return []
        if self._variables is None:
            self._variables = variable_quests(quests.quests)
        return [g for g in self._variables.get(variable, []) if g in quests.by_guid]

    def quests_of(self, variable: str) -> list[str]:
        quests = self.quest_data()
        if quests is None:
            return []
        return [quests.title(quests.by_guid[g], self.ctx.language) for g in self.quest_guids(variable)]

    def linked_quests(self, achievement: dict[str, Any]) -> list[int]:
        """The quest lines whose end sets a variable the achievement checks, or one of whose steps it counts."""
        trigger = json.dumps(achievement.get("trigger"))
        variables = re.findall(r'"VariableToCheck": "([^"]+)"', trigger)
        found = [g for v in variables for g in self.quest_guids(v)]
        quests = self.quest_data()
        if quests is not None and '"QuestComponentEnded"' in trigger:
            owners = quests.component_owner()
            found += [owners[int(g)] for g in re.findall(r'"\$ref": (\d+)', trigger) if int(g) in owners]
        return list(dict.fromkeys(found))

    def describer(self) -> Describer:
        attribute = lambda literal: self.ctx.i18n.loca(self.ctx.data.need_attributes.get(literal), literal)
        return Describer(self.ctx.t, self.name, self.members, self.condition_text, self.quests_of, attribute, self.zone_name)

    def zone_name(self, literal: str) -> str:
        """A relation zone with the emperor ("EffortZone" -> the game's "Supporter")."""
        return zone_text(self.ctx.t, self.data.get("reputationZones") or {}, literal, self.ctx.i18n.loca)

    # ------------------------------------------------------------------ list

    def retranslate(self) -> None:
        t = self.ctx.t
        row = max(0, self.list.currentRow())
        self.list.blockSignals(True)
        self.list.clear()
        for entry in self.data.get("sets", []):
            item = QListWidgetItem(self.icons.icon(entry.get("icon"), 48), self.set_label(entry))
            item.setData(Qt.ItemDataRole.UserRole, entry["guid"])
            self.list.addItem(item)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self.show_all.setText(t("wiki.showAllConditions"))
        self.show_all.setToolTip(t("wiki.showAllConditionsTip"))
        self.show_set()

    def set_label(self, entry: dict[str, Any]) -> str:
        solved = len(self.solved() & set(entry["achievements"]))
        return f"{self.ctx.i18n.loca(entry)} ({solved}/{len(entry['achievements'])})"

    def retranslate_counts(self) -> None:
        sets = {s["guid"]: s for s in self.data.get("sets", [])}
        for row in range(self.list.count()):
            item = self.list.item(row)
            entry = sets.get(item.data(Qt.ItemDataRole.UserRole)) if item else None
            if item is not None and entry is not None:
                item.setText(self.set_label(entry))

    def current_set(self) -> dict[str, Any] | None:
        item = self.list.currentItem()
        if item is None:
            return None
        guid = item.data(Qt.ItemDataRole.UserRole)
        return next((s for s in self.data.get("sets", []) if s["guid"] == guid), None)

    # ------------------------------------------------------------------ cards

    def show_set(self) -> None:
        clear_layout(self.body_layout)
        entry = self.current_set()
        if entry is None:
            return
        ctx = self.ctx
        head = QHBoxLayout()
        image = QLabel()
        path = ctx.data.icon_path(entry.get("icon"))
        pixmap = QPixmap(str(path)) if path else QPixmap()
        if not pixmap.isNull():
            image.setPixmap(pixmap.scaledToHeight(96, Qt.TransformationMode.SmoothTransformation))
        head.addWidget(image)
        head.addWidget(label(ctx.i18n.loca(entry), "title"))
        head.addStretch(1)
        self.body_layout.addLayout(head)
        describer = self.describer()
        for guid in entry["achievements"]:
            achievement = self.by_guid.get(guid)
            if achievement:
                self.body_layout.addWidget(self.card(achievement, describer))
        self.body_layout.addStretch(1)

    def solved(self) -> set[int]:
        return {int(g) for g in self.ctx.settings.get("wiki_achievements_solved") or []}

    def _set_solved(self, guid: int, on: bool) -> None:
        solved = self.solved()
        if on:
            solved.add(guid)
        else:
            solved.discard(guid)
        self.ctx.settings["wiki_achievements_solved"] = sorted(solved)
        self.ctx.save_settings()
        self.show_set()
        self.retranslate_counts()

    def card(self, achievement: dict[str, Any], describer: Describer) -> QWidget:
        """Stripe in the difficulty colour, tick for "solved", icon, title with difficulty, hint; the condition the
        game checks in its own column (only with "Show the conditions")."""
        ctx = self.ctx
        t = ctx.t
        guid = achievement["guid"]
        solved = guid in self.solved()
        difficulty = achievement.get("difficulty") or ""
        stripe_color = DIFFICULTY_COLORS.get(difficulty, theme.FG_DIM)
        card = QWidget()
        card.setObjectName("achievement")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        background = SOLVED_BACKGROUND if solved else theme.BG_SECTION
        card.setStyleSheet(
            f"QWidget#achievement {{ background: {background}; border: 1px solid #3a5070; border-left: {STRIPE_WIDTH}px solid {stripe_color}; }}"
        )
        row = QHBoxLayout(card)
        # as far from the stripe as from the icon
        row.setContentsMargins(STRIPE_WIDTH + CARD_SPACING, 8, 8, 8)
        row.setSpacing(CARD_SPACING)
        fame = FAME.get(difficulty)
        if fame:
            # the reward: the game's fame currency and the points
            reward = QVBoxLayout()
            reward.setSpacing(0)
            coin = QLabel()
            coin.setPixmap(self.icons.pixmap(ctx.data.ui_icons.get("fame"), 32))
            coin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            points = label(str(fame), "subtitle")
            points.setAlignment(Qt.AlignmentFlag.AlignCenter)
            reward.addWidget(coin)
            reward.addWidget(points)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            holder.setLayout(reward)
            holder.setToolTip(t("wiki.fameTip", points=fame))
            row.addWidget(holder, 0, Qt.AlignmentFlag.AlignVCenter)
        tick = QCheckBox()
        tick.setChecked(solved)
        tick.setToolTip(t("wiki.solvedTip"))
        tick.toggled.connect(lambda on, g=guid: self._set_solved(g, on))
        row.addWidget(tick, 0, Qt.AlignmentFlag.AlignVCenter)
        icon = QLabel()
        icon.setPixmap(self.icons.pixmap(achievement.get("icon"), ICON_SIZE))
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        badge = icon_html(ctx.data.icon_path((self.data.get("difficulties") or {}).get(difficulty)), 24) if difficulty else ""
        title = rich(
            f"{badge} <span style='font-family:\"{theme.TITLE_FONT}\"; font-size:14pt'>{html.escape(ctx.i18n.loca(achievement))}</span>"
        )
        text.addWidget(title)
        text.addWidget(rich(f"<i>{html.escape(ctx.i18n.loca(achievement.get('description'), ''))}</i>", "dim"))
        quests = self.quest_data()
        for quest in self.linked_quests(achievement) if quests is not None else []:
            assert quests is not None
            entry = quests.by_guid[quest]
            button = QPushButton(t("wiki.openQuest", quest=quests.title(entry, ctx.language)))
            giver_icon = (quests.assets.get(entry.get("giver") or -1) or {}).get("icon")
            if giver_icon:
                button.setIcon(self.icons.icon(giver_icon, 20))
            button.setToolTip(t("wiki.openQuestTip"))
            button.clicked.connect(lambda _=False, g=quest: self.open_quest(g))
            holder = QHBoxLayout()
            holder.addWidget(button)
            holder.addStretch(1)
            text.addLayout(holder)
        text.addStretch(1)
        row.addLayout(text, 2)
        if self.show_all.isChecked():
            lines = describer.lines(achievement.get("trigger"))
            column = QVBoxLayout()
            column.setSpacing(3)
            column.addWidget(label(t("wiki.realCondition"), "subtitle"))
            column.addWidget(rich(self.lines_html(lines)) if lines else label("–", "dim"))
            column.addStretch(1)
            row.addLayout(column, 3)
        return card

    def lines_html(self, lines: list[ConditionLine]) -> str:
        parts: list[str] = []
        for line in lines:
            indent = "&nbsp;" * (4 * line.depth)
            parts.append(f"{indent}• {html.escape(line.text)}")
            for pool in line.pools:
                # regional variants of a building share its name: list each name once
                members = list({self.name(g): g for g in self.members(pool)}.values())
                shown = [self._member_html(g) for g in members[:MEMBER_LIMIT]]
                more = f" … (+{len(members) - MEMBER_LIMIT})" if len(members) > MEMBER_LIMIT else ""
                parts.append(
                    f"{indent}&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{theme.FG_DIM}'>{html.escape(self.ctx.t('wiki.counts', pool=self.name(pool), count=len(members)))}</span> "
                    + ", ".join(shown)
                    + more
                )
        return "<br>".join(parts)

    def _member_html(self, guid: int) -> str:
        entry = self.assets.get(str(guid)) or {}
        icon = icon_html(self.ctx.data.icon_path(entry.get("icon")), 18) if entry.get("icon") else ""
        return f"{icon}{html.escape(self.name(guid))}"
