"""An item with its effects as the Item Inspector shows them, for every place in the app that offers items (the
calculator's factory and residence items, heroic effects, the sandbox, the ship workshop, the Workshop's items in
range): a card with the item in its title row (a tick in front of its icon to use it), then its heroic effect, its
effect and its boost, each with what the game shows and what it checks.

The item catalogue (the Item Inspector's data) is read once per data folder.
"""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QWidget

from paxplanner.context import AppContext
from paxplanner.model.wiki import ConditionLine, Describer, WikiData, zone_text
from paxplanner.ui import theme
from paxplanner.ui.wiki_common import PoolHover, Section, effect_block, rich

_CATALOGS: dict[str, WikiData] = {}
_INDEXES: dict[str, dict[int, dict[str, Any]]] = {}


def item_catalog(ctx: AppContext) -> WikiData:
    """The item catalogue, read once per data folder."""
    key = str(ctx.data.directory)
    if key not in _CATALOGS:
        _CATALOGS[key] = WikiData(ctx.data.directory)
    return _CATALOGS[key]


def catalog_entry(ctx: AppContext, item: int) -> dict[str, Any]:
    """The Item Inspector's record of an item (effects with infotip lines, boost, heroic effect)."""
    key = str(ctx.data.directory)
    if key not in _INDEXES:
        _INDEXES[key] = {i["guid"]: i for i in item_catalog(ctx).items.get("items", [])}
    return _INDEXES[key].get(item) or {}


def condition_inline(lines: list[ConditionLine]) -> str:
    """The condition lines in one line: parts joined by "; ", the members of a "one of" group by " / "."""
    parts: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        members: list[str] = []
        while index + 1 < len(lines) and lines[index + 1].depth > line.depth:
            index += 1
            members.append(lines[index].text)
        parts.append(f"{line.text} {' / '.join(members)}" if members else line.text)
        index += 1
    return "; ".join(parts)


def catalog_describer(ctx: AppContext) -> Describer:
    """The condition describer with the catalogue's names, pools, texts and matchers."""
    data = item_catalog(ctx).items
    assets: dict[str, Any] = data.get("assets", {})

    def name(guid: int) -> str:
        found = assets.get(str(guid)) or {}
        return ctx.i18n.loca(found["loca"], str(guid)) if found.get("loca") else ctx.name(guid)

    def members(guid: int) -> list[int]:
        return list((assets.get(str(guid)) or {}).get("members") or [])

    def text(text_id: int) -> str:
        values = (data.get("conditionTexts") or {}).get(str(text_id)) or {}
        return ctx.i18n.loca(values, "") if values else ""

    zones = (data.get("uiTexts") or {}).get("reputationZones") or {}
    return Describer(
        ctx.t,
        name,
        members,
        text,
        attribute=lambda literal: ctx.i18n.loca(ctx.data.need_attributes.get(literal), literal),
        zone=lambda literal: zone_text(ctx.t, zones, literal, ctx.i18n.loca),
        asset=lambda guid: assets.get(str(guid)) or {},
    )


def boost_condition(ctx: AppContext, item: int) -> str:
    """The condition the game checks for an item's boost, in one line (the Item Inspector's wording); "" if unknown."""
    condition = (catalog_entry(ctx, item).get("boost") or {}).get("condition")
    return condition_inline(catalog_describer(ctx).lines(condition)) if condition else ""


def item_pools(ctx: AppContext, parent: QWidget) -> PoolHover:
    """The pool popup of the target lists (one per window)."""
    return PoolHover(ctx, item_catalog(ctx).items.get("assets", {}), parent)


class ItemCard(Section):
    """One item: title row (tick, icon, name, rarity and allocation, optional controls on the right), its heroic effect,
    its effect and its boost. ``use``/``boosted``/``heroic`` None leave out that tick; ``parts`` picks what is shown."""

    changed = Signal()

    def __init__(
        self,
        ctx: AppContext,
        item: int,
        pools: PoolHover,
        *,
        use: bool | None = None,
        boosted: bool | None = None,
        heroic: bool | None = None,
        controls: list[QWidget] | None = None,
        parts: tuple[str, ...] = ("heroic", "effect", "boost"),
        note: str = "",
    ):
        super().__init__()
        self.ctx = ctx
        self.item = item
        t = ctx.t
        entry = catalog_entry(ctx, item)
        raw = ctx.data.items.get(item) or {}
        self.entry = entry

        # title row: [tick] icon name · rarity · allocation ........ controls
        row = QHBoxLayout()
        row.setSpacing(6)
        self.use_box: QCheckBox | None = None
        if use is not None:
            self.use_box = QCheckBox()
            self.use_box.setChecked(use)
            self.use_box.setToolTip(t("item.useTip"))
            self.use_box.toggled.connect(lambda _: self._ticks_changed())
            row.addWidget(self.use_box)
        icon = QLabel()
        icon.setPixmap(_pixmap(ctx, raw.get("icon") or entry.get("icon")))
        row.addWidget(icon)
        rarity = self._literal("Rarity", entry.get("rarity") or raw.get("rarity"))
        allocation = self._literal("ItemAllocation", entry.get("allocation") or raw.get("allocation"))
        details = " · ".join(x for x in (rarity, allocation) if x)
        # the game's name; the catalogue's for items the names table lacks (captains)
        self.name = ctx.i18n.loca(entry["loca"], ctx.name(item)) if entry.get("loca") else ctx.name(item)
        title = rich(
            f"<span style='color:{theme.GOLD}; font-weight:bold'>{html.escape(self.name)}</span>"
            + (f" <span style='color:{theme.FG_DIM}'>{html.escape(details)}</span>" if details else "")
        )
        row.addWidget(title, 1)
        for widget in controls or []:
            row.addWidget(widget)
        self.box.addLayout(row)
        if note:
            self.add(rich(f"<span style='color:{theme.FG_DIM}'>{note}</span>"))

        ui_texts: dict[str, Any] = item_catalog(ctx).items.get("uiTexts", {})
        self.heroic_box: QCheckBox | None = None
        self.boost_box: QCheckBox | None = None
        effect = entry.get("effect")
        ship = (entry.get("allocation") or raw.get("allocation")) == "Ship"
        self._texts: list[str] = [self.name, details]

        if "heroic" in parts and entry.get("heroic"):
            heroic_effect = entry["heroic"]
            name = ctx.i18n.loca(heroic_effect.get("loca"), "") if heroic_effect.get("loca") else ""
            heading = f"<b>{html.escape(t('wiki.heroicEffect'))}</b>" + (f": {html.escape(name)}" if name else "")
            self.heroic_box = self._heading(heading, heroic, t("hub.itemHeroicActive"))
            effect_block(ctx, self, heroic_effect, pools, ui_texts, depth=1, ship=ship)
        if "effect" in parts and effect:
            effect_block(ctx, self, effect, pools, ui_texts, ship=ship)
        boost = entry.get("boost") or {}
        if "boost" in parts and boost.get("buffs"):
            hint = ctx.i18n.loca(boost.get("hint"), "") if boost.get("hint") else ""
            heading = f"<b>{html.escape(t('wiki.boost'))}</b>" + (f" <i>{html.escape(hint)}</i>" if hint else "")
            self.boost_box = self._heading(heading, boosted, t("hub.itemBoostMet"))
            checked = boost_condition(ctx, item)
            if checked:
                # what the game actually checks behind its hint
                line = rich(
                    f"&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{theme.FG_DIM}'>{html.escape(t('item.checks'))}</span> "
                    f"{html.escape(checked)}"
                )
                line.setToolTip(t("wiki.conditionChecked"))
                self.add(line)
                self._texts.append(checked)
            boosted_effect = {"buffs": boost["buffs"], "targets": (effect or {}).get("targets") or [], "scope": (effect or {}).get("scope")}
            effect_block(ctx, self, boosted_effect, pools, ui_texts, depth=1, ship=ship)
        self._ticks_changed(emit=False)

    def _literal(self, dataset: str, value: Any) -> str:
        if not value:
            return ""
        entry = ((item_catalog(self.ctx).items.get("uiTexts") or {}).get(dataset) or {}).get(str(value))
        return self.ctx.i18n.loca(entry.get("loca"), str(value)) if entry and entry.get("loca") else str(value)

    def _heading(self, heading: str, checked: bool | None, tick_text: str) -> QCheckBox | None:
        """A part's heading; with ``checked`` not None a tick for it at the right ("Boost met", "Heroic effect active")."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 0)
        row.addWidget(rich(heading), 1)
        box: QCheckBox | None = None
        if checked is not None:
            box = QCheckBox(tick_text)
            box.setChecked(checked)
            box.toggled.connect(lambda _: self._ticks_changed())
            row.addWidget(box, 0, Qt.AlignmentFlag.AlignTop)
        self.box.addLayout(row)
        return box

    def _ticks_changed(self, emit: bool = True) -> None:
        # boost and heroic only matter while the item is used
        used = self.used
        for box in (self.boost_box, self.heroic_box):
            if box is not None:
                box.setEnabled(used)
        # a used item's card has a gold frame (only where it can be ticked)
        self.setProperty("used", used and self.use_box is not None)
        self.style().unpolish(self)
        self.style().polish(self)
        if emit:
            self.changed.emit()

    # ------------------------------------------------------------------ state

    @property
    def used(self) -> bool:
        return self.use_box is None or self.use_box.isChecked()

    @property
    def boosted(self) -> bool:
        return self.boost_box is not None and self.boost_box.isChecked()

    @property
    def heroic(self) -> bool:
        return self.heroic_box is not None and self.heroic_box.isChecked()

    def set_state(self, use: bool | None = None, boosted: bool | None = None, heroic: bool | None = None) -> None:
        """Set ticks without emitting ``changed`` per tick (one signal at the end)."""
        for box, value in ((self.use_box, use), (self.boost_box, boosted), (self.heroic_box, heroic)):
            if box is not None and value is not None:
                box.blockSignals(True)
                box.setChecked(value)
                box.blockSignals(False)
        self._ticks_changed()

    def matches(self, text: str) -> bool:
        """For a search field: the name, rarity, allocation and the condition."""
        if not text:
            return True
        folded = text.lower()
        return any(folded in part.lower() for part in self._texts)


def _pixmap(ctx: AppContext, icon: Any) -> Any:
    from PySide6.QtGui import QPixmap

    path = ctx.data.icon_path(icon) if isinstance(icon, str) else None
    pix = QPixmap(str(path)) if path else QPixmap()
    return pix.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation) if not pix.isNull() else pix
