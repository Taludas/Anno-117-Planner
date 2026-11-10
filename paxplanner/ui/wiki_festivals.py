"""Wiki: the festivals. A list on the left (grouped by what triggers them); on the right how a festival comes about, how
long it runs, what it does (the game's infotip lines, as in the Item Inspector), what the governor is asked to pay and
the items it can bring (a click on an item opens it in the Item Inspector). Data: ``festivals.json``."""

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
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.gamedata import MONEY
from paxplanner.model.wiki import WikiData, decision_cost, duration, festival_interval, goods_amount, interval_text
from paxplanner.ui import theme
from paxplanner.ui.widgets import FlowLayout, Icons, clear_layout, fmt, icon_html, label, remember_splitter
from paxplanner.ui.wiki_common import ClickIcon, PoolHover, Section, effect_block, game_text, icon_row, list_heading, rich

Json = dict[str, Any]
GROUPS = ("attribute", "deity", "war", "monument", "other")
REWARD_ICON = 40
COST_ICON = 28
TITLE_GAP = 6  # between a section's title and its effects
DEFAULT_ATTRIBUTE, MAX_ATTRIBUTE = 100, 999_999  # of the interval estimate
TOTALS_SPACING = 18


def icon_flow(icons: Icons, items: list[Json], size: int = REWARD_ICON, clicked: Callable[[int], None] | None = None) -> QWidget:
    """Icons of goods or items side by side, the name in the tooltip; with ``clicked`` they open their ``guid``."""
    holder = QWidget()
    holder.setObjectName("clear")
    flow = FlowLayout(holder, h_spacing=6, v_spacing=6)
    for item in items:
        picture = ClickIcon(item["guid"], clicked) if clicked is not None and item.get("guid") else QLabel()
        picture.setPixmap(icons.pixmap(item.get("icon"), size))
        picture.setToolTip(item.get("name") or "")
        flow.addWidget(picture)
    return holder


def named(ctx: AppContext, items: list[Json]) -> list[Json]:
    return [{"guid": item.get("guid"), "icon": item.get("icon"), "name": ctx.i18n.loca(item.get("loca"), "")} for item in items]


class FestivalsView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: WikiData, open_item: Callable[[int], None] = lambda _: None):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.open_item = open_item
        source = data.festivals
        self.festivals: list[Json] = source.get("festivals", [])
        self.assets: Json = source.get("assets", {})
        self.ui_texts: Json = source.get("uiTexts", {})
        self.cost_factors: Json = source.get("costFactors", {})
        self.pools = PoolHover(ctx, self.assets, self)
        self.attribute = DEFAULT_ATTRIBUTE
        self.interval_cells: list[tuple[QLabel, float]] = []
        self.by_guid = {f["guid"]: f for f in self.festivals}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.setIconSize(QSize(32, 32))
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
        remember_splitter(ctx, splitter, "festivals", [340, 1200])
        root.addWidget(splitter, 1)
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def retranslate(self) -> None:
        current = self.list.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        self.list.blockSignals(True)
        self.list.clear()
        for group in GROUPS:
            members = [f for f in self.festivals if f["trigger"].get("kind") == group]
            if not members:
                continue
            list_heading(self.list, self.ctx.t(f"fest.group.{group}"))
            for festival in members:
                item = QListWidgetItem(
                    self.icons.icon(festival.get("icon"), 32), self.ctx.i18n.loca(festival.get("loca"), festival["name"])
                )
                item.setData(Qt.ItemDataRole.UserRole, festival["guid"])
                self.list.addItem(item)
                if festival["guid"] == selected:
                    self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count() > 1:
            self.list.setCurrentRow(1)
        self.list.blockSignals(False)
        self._show()

    def _monument_name(self, literal: str) -> str:
        """The monument's name in the game ("Colosseum" is the Amphitheatre)."""
        buildings = self.ctx.data.buildings.values()
        found = next((b for b in buildings if b.get("name") == f"Wonder Roman {literal}" and b.get("loca")), None)
        return self.ctx.i18n.loca(found.get("loca"), literal) if found else literal

    def _trigger(self, festival: Json) -> QWidget:
        ctx = self.ctx
        t = ctx.t
        trigger = festival["trigger"]
        kind = trigger.get("kind")
        section = Section(t("fest.trigger"))
        if kind == "attribute":
            info = ctx.data.need_attributes.get(trigger["attribute"]) or {}
            icon = icon_html(ctx.data.icon_path(info.get("icon")), 20)
            section.add(rich(t("fest.triggerAttribute", attribute=f"{icon} {html.escape(ctx.i18n.loca(info, trigger['attribute']))}")))
            section.add(self._attribute_input())
            self.interval_cells = []
            holder = QWidget()
            holder.setObjectName("clear")
            grid = QGridLayout(holder)
            grid.setContentsMargins(0, 2, 0, 2)
            grid.setHorizontalSpacing(TOTALS_SPACING)
            row = 0
            for region in ctx.data.regions.values():
                values = trigger["thresholds"].get(region.get("id"))
                if values:
                    head = rich(f"{icon_html(ctx.data.icon_path(region.get('icon')), 20)} {html.escape(ctx.i18n.loca(region))}")
                    grid.addWidget(head, row, 0, Qt.AlignmentFlag.AlignTop)
                    for column, value in enumerate(values, 1):
                        cell = rich("")
                        self.interval_cells.append((cell, value))
                        grid.addWidget(cell, row, column, Qt.AlignmentFlag.AlignTop)
                    row += 1
            grid.setColumnStretch(grid.columnCount(), 1)
            section.add(holder)
            self._update_intervals()
            section.add(label(t("fest.triggerAttributeNote"), "dim", wrap=True))
        elif kind == "deity":
            icon = icon_html(ctx.data.icon_path(trigger.get("deityIcon")), 20)
            deity = f"{icon} {html.escape(ctx.i18n.loca(trigger.get('deityLoca'), '?'))}"
            section.add(rich(t("fest.triggerDeity", deity=deity, devotion=fmt(trigger.get("devotion") or 0, 0))))
        elif kind == "war":
            section.add(rich(t("fest.triggerWar")))
        elif kind == "monument":
            section.add(rich(t("fest.triggerMonument", monument=html.escape(self._monument_name(trigger.get("monument", "?"))))))
        else:
            section.add(rich(t("fest.triggerOther")))
        return section

    def _attribute_input(self) -> QWidget:
        """The island's attribute the intervals below are estimated for."""
        holder = QWidget()
        holder.setObjectName("clear")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(label(self.ctx.t("fest.attributeInput")))
        spin = QSpinBox()
        spin.setRange(1, MAX_ATTRIBUTE)
        spin.setValue(self.attribute)
        spin.valueChanged.connect(self._attribute_changed)
        row.addWidget(spin)
        row.addStretch(1)
        return holder

    def _attribute_changed(self, value: int) -> None:
        self.attribute = value
        self._update_intervals()

    def _update_intervals(self) -> None:
        for cell, value in self.interval_cells:
            minutes = festival_interval(value, self.attribute)
            estimate = f"<br><span style='color:{theme.GOLD_SOFT}'>~{interval_text(minutes)}</span>" if minutes is not None else ""
            cell.setText(f"{fmt(value, 0)}{estimate}")

    def _cost(self, option: Json) -> QWidget | None:
        """What an option costs per game phase: the money, or per good the whole tons (the cost divided by the good's
        price)."""
        ctx = self.ctx
        goods = option.get("goods") or []
        amount = float(option.get("amount") or 0.0)
        if not goods or amount <= 0:
            return None
        scaling = float(option.get("scaling") or 0.0)
        holder = QWidget()
        holder.setObjectName("clear")
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setHorizontalSpacing(TOTALS_SPACING)
        grid.setVerticalSpacing(2)
        for column, phase in enumerate(self.cost_factors, 1):
            head = label(ctx.t(f"trade.governorPhase.{phase}"), "dim")
            grid.addWidget(head, 0, column, Qt.AlignmentFlag.AlignCenter)
        for row, good in enumerate(goods, 1):
            name = html.escape(ctx.i18n.loca(good.get("loca"), ""))
            grid.addWidget(
                icon_row(ctx.data.icon_path(good.get("icon")), name, COST_ICON, stretch=True), row, 0, Qt.AlignmentFlag.AlignVCenter
            )
            price = float((ctx.data.products.get(good.get("guid")) or {}).get("basePrice") or 0.0)
            money = good.get("guid") == MONEY or not option.get("perPrice")
            for column, factors in enumerate(self.cost_factors.values(), 1):
                cost = decision_cost(amount, scaling, float(factors["money" if money else "goods"]))
                text = fmt(cost, 0) if money else f"{goods_amount(cost, price)} t" if price > 0 else "–"
                grid.addWidget(rich(f"<b>{text}</b>"), row, column, Qt.AlignmentFlag.AlignCenter)  # under its phase
        grid.setColumnStretch(grid.columnCount(), 1)
        return holder

    def _options(self, festival: Json) -> QWidget:
        ctx = self.ctx
        section = Section(ctx.t("fest.options"))
        for option in festival.get("options", []):
            text = game_text(ctx.i18n.loca(option.get("text"), ""))
            outcome = game_text(ctx.i18n.loca(option.get("outcome"), ""))
            section.add(rich(f"<b>{text}</b> <span style='color:{theme.FG_DIM}'>{outcome}</span>"))
            cost = self._cost(option)
            if cost is not None:
                section.add(cost)
                if option.get("perPrice"):
                    section.add(label(ctx.t("fest.oneGood"), "dim", wrap=True))
        return section

    def _rewards(self, festival: Json) -> QWidget:
        ctx = self.ctx
        section = Section(ctx.t("fest.rewards"))
        section.add(label(ctx.t("fest.rewardsNote"), "dim", wrap=True))
        for reward in festival.get("rewards", []):
            if reward.get("items"):
                section.add(label(ctx.t("fest.rewardChance", chance=fmt(reward["chance"], 1), count=len(reward["items"]))))
                section.add(icon_flow(self.icons, named(ctx, reward["items"]), clicked=self.open_item))
        return section

    def _effects(self, title: str, effects: list[Json]) -> QWidget:
        section = Section(title)
        section.box.addSpacing(TITLE_GAP)
        for effect in effects:
            effect_block(self.ctx, section, effect, self.pools, self.ui_texts)
        return section

    def _show(self) -> None:
        clear_layout(self.detail)
        self.detail_scroll.verticalScrollBar().setValue(0)
        current = self.list.currentItem()
        festival = self.by_guid.get(current.data(Qt.ItemDataRole.UserRole)) if current is not None else None
        if festival is None:
            return
        ctx = self.ctx
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(self.icons.pixmap(festival.get("icon"), 64))
        head.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.addWidget(label(ctx.i18n.loca(festival.get("loca"), festival["name"]), "title"))
        if festival.get("description"):
            words.addWidget(rich(game_text(ctx.i18n.loca(festival["description"], ""))))
        words.addWidget(label(ctx.t("fest.duration", time=duration(festival.get("seconds"))), "subtitle"))
        head.addLayout(words, 1)
        self.detail.addLayout(head)
        self.detail.addWidget(self._trigger(festival))
        if festival.get("effects"):
            self.detail.addWidget(self._effects(ctx.t("fest.effects"), festival["effects"]))
        if festival.get("recruitmentEffects"):
            self.detail.addWidget(self._effects(ctx.t("fest.recruitment"), festival["recruitmentEffects"]))
        if festival.get("options"):
            self.detail.addWidget(self._options(festival))
        if festival.get("rewards"):
            self.detail.addWidget(self._rewards(festival))
