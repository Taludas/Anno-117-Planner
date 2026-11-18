"""The items of an island that act beyond single factories: items in the Governor's Villas and Officia whose radius
reaches residences, and heroic (island-wide) effects. One card per item as in the Item Inspector; for villa items
the building holding it and the share of each tier's residences in its radius (a savegame import measures them).
"""

from __future__ import annotations

import html

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLineEdit, QScrollArea, QTabWidget, QVBoxLayout, QWidget

from paxplanner.context import AppContext
from paxplanner.i18n import sort_key
from paxplanner.model.project import IslandPlan, ItemSlot
from paxplanner.model.sandbox import is_real_item
from paxplanner.ui import theme
from paxplanner.ui.item_card import ItemCard, item_pools
from paxplanner.ui.widgets import Icons, fmt, icon_html, label
from paxplanner.ui.wiki_common import rich

VILLA, OFFICIUM = "VillaUrban", "GuestHouse"


def residence_item_guids(ctx: AppContext) -> list[int]:
    """Items placed in a villa / officium whose radius effect reaches residences."""
    residences = set(ctx.data.residences)
    return [
        guid
        for guid, item in ctx.data.items.items()
        if is_real_item(item) and item.get("allocation") == "Villa" and residences & set(item["effect"].get("targets") or [])
    ]


def heroic_item_guids(ctx: AppContext) -> list[int]:
    """Items with a heroic (island-wide) effect."""
    return [g for g, item in ctx.data.items.items() if is_real_item(item) and (item.get("heroicEffect") or {}).get("buffs")]


def items_reaching(ctx: AppContext, island: IslandPlan, level: int) -> list[int]:
    """The island's active items (villa items, heroic effects) whose effect reaches the tier's residences."""
    residence = (ctx.data.residence_by_level.get(level) or {}).get("guid")
    if residence is None:
        return []
    result: list[int] = []
    for slot in island.residence_items:
        effect = (ctx.data.items.get(slot.item) or {}).get("effect") or {}
        if residence in (effect.get("targets") or []):
            result.append(slot.item)
    heroic_of = {(i.get("heroicEffect") or {}).get("guid"): g for g, i in ctx.data.items.items() if i.get("heroicEffect")}
    for effect_guid in island.island_effects:
        item = heroic_of.get(effect_guid)
        heroic = (ctx.data.items.get(item) or {}).get("heroicEffect") or {} if item else {}
        if item and residence in (heroic.get("targets") or []) and item not in result:
            result.append(item)
    return result


class IslandItemsPanel(QWidget):
    """Villa / officium items and heroic effects of one island, as cards. ``apply`` writes them to the island."""

    def __init__(self, ctx: AppContext, icons: Icons, island: IslandPlan, level: int | None = None):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.island = island
        t = ctx.t
        pools = item_pools(ctx, self)
        collate = sort_key(ctx.i18n.language)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("boost.searchItems"))
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        self.tabs = tabs

        # ------------------------------------------------------------------ villa / officium
        tiers = [lvl for lvl, houses in island.residences.items() if houses > 0 and lvl in ctx.data.levels]
        order = list(ctx.data.levels)
        self.tiers = sorted(tiers, key=order.index)
        villa_page = QWidget()
        villa_layout = QVBoxLayout(villa_page)
        villa_layout.setContentsMargins(0, 4, 0, 0)
        villa_layout.addWidget(label(t("items.villaIntro"), "dim", wrap=True))
        default_row = QHBoxLayout()
        default_row.addWidget(label(t("items.defaultCoverage")))
        self.default_coverage = QDoubleSpinBox()
        self.default_coverage.setRange(0, 100)
        self.default_coverage.setDecimals(0)
        self.default_coverage.setSuffix(" %")
        self.default_coverage.setValue(island.villa_coverage)
        self.default_coverage.setToolTip(t("calc.villaCoverageTip"))
        self.default_coverage.valueChanged.connect(lambda _: self._summary())
        default_row.addWidget(self.default_coverage)
        default_row.addStretch(1)
        villa_layout.addLayout(default_row)
        self.summary = rich("")
        villa_layout.addWidget(self.summary)
        placed = {slot.item: slot for slot in island.residence_items}
        heroic_on = set(island.island_effects)
        reaching = set(items_reaching(ctx, island, level)) if level is not None else set()
        residence_of_level = (ctx.data.residence_by_level.get(level) or {}).get("guid") if level is not None else None
        villa_items = residence_item_guids(ctx)
        # the ticked ones first, then those reaching the chosen tier, then A to Z
        villa_items.sort(
            key=lambda g: (
                g not in placed,
                residence_of_level is not None and residence_of_level not in ctx.data.items[g]["effect"]["targets"],
                collate(ctx.name(g)),
            )
        )
        self.villa_cards: dict[int, ItemCard] = {}
        self.holders: dict[int, QComboBox] = {}
        self.coverage: dict[int, dict[int, QDoubleSpinBox]] = {}
        body = QWidget()
        body.setObjectName("clear")
        cards = QVBoxLayout(body)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(6)
        for guid in villa_items:
            item = ctx.data.items[guid]
            slot = placed.get(guid)
            heroic = item.get("heroicEffect") or {}
            holder = QComboBox()
            holder.addItem(t("items.holderUnknown"), None)
            for template in (VILLA, OFFICIUM):
                building = self._holder_building(template)
                if building is not None:
                    holder.addItem(icons.icon(building, 20), ctx.name(building), building)
            holder.setCurrentIndex(max(0, holder.findData(slot.holder if slot else None)))
            holder.setToolTip(t("items.holderTip"))
            card = ItemCard(
                ctx,
                guid,
                pools,
                use=slot is not None,
                boosted=bool(slot and slot.boosted) if (item.get("boost") or {}).get("buffs") else None,
                heroic=heroic.get("guid") in heroic_on if heroic.get("buffs") else None,
                controls=[holder],
            )
            holder.currentIndexChanged.connect(lambda _: self._summary())
            card.changed.connect(self._summary)
            self._coverage_row(card, guid)
            if guid in reaching or (residence_of_level is not None and residence_of_level in item["effect"]["targets"]):
                card.setToolTip(t("items.reachesTier", tier=ctx.name(level)))
            cards.addWidget(card)
            self.villa_cards[guid] = card
            self.holders[guid] = holder
        cards.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        villa_layout.addWidget(scroll, 1)
        tabs.addTab(villa_page, t("islandEffects.villa"))

        # ------------------------------------------------------------------ heroic effects of other items
        heroic_page = QWidget()
        heroic_layout = QVBoxLayout(heroic_page)
        heroic_layout.setContentsMargins(0, 4, 0, 0)
        heroic_layout.addWidget(label(t("items.heroicIntro"), "dim", wrap=True))
        body = QWidget()
        body.setObjectName("clear")
        cards = QVBoxLayout(body)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(6)
        self.heroic_cards: dict[int, ItemCard] = {}  # heroic effect -> card
        in_villa = set(villa_items)
        others = [g for g in heroic_item_guids(ctx) if g not in in_villa]
        others.sort(key=lambda g: (ctx.data.items[g]["heroicEffect"]["guid"] not in heroic_on, collate(ctx.name(g))))
        for guid in others:
            effect = ctx.data.items[guid]["heroicEffect"]["guid"]
            if effect in self.heroic_cards:
                continue
            card = ItemCard(ctx, guid, pools, use=effect in heroic_on, parts=("heroic",))
            cards.addWidget(card)
            self.heroic_cards[effect] = card
        cards.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        heroic_layout.addWidget(scroll, 1)
        tabs.addTab(heroic_page, t("islandEffects.heroic"))
        self._summary()

    def _holder_building(self, template: str) -> int | None:
        """The island region's Governor's Villa / Officium."""
        region = self.ctx.data.session_region(self.island.session)
        candidates = [g for g, b in self.ctx.data.buildings.items() if b.get("template") == template]
        return next(
            (g for g in candidates if region in (self.ctx.data.buildings[g].get("regions") or [])), candidates[0] if candidates else None
        )

    def _coverage_row(self, card: ItemCard, guid: int) -> None:
        """The share of each of the island's tiers (that the item reaches) in the item's radius."""
        targets = set(self.ctx.data.items[guid]["effect"].get("targets") or [])
        own = self.island.item_coverage.get(guid) or {}
        row = QHBoxLayout()
        row.addWidget(label(self.ctx.t("items.inRange"), "dim"))
        spins: dict[int, QDoubleSpinBox] = {}
        for level in self.tiers:
            residence = (self.ctx.data.residence_by_level.get(level) or {}).get("guid")
            if residence not in targets:
                continue
            spin = QDoubleSpinBox()
            spin.setRange(0, 100)
            spin.setDecimals(0)
            spin.setSuffix(" %")
            spin.setSpecialValueText(self.ctx.t("items.default"))
            spin.setMinimum(-1)
            spin.setValue(own.get(level, -1))
            spin.setToolTip(self.ctx.t("items.inRangeTip", tier=self.ctx.name(level)))
            row.addWidget(label(icon_html(self.ctx.data.icon_path((self.ctx.data.levels.get(level) or {}).get("icon")), 20), "dim"))
            row.addWidget(spin)
            spins[level] = spin
        row.addStretch(1)
        if spins:
            card.box.insertLayout(2, row)
        self.coverage[guid] = spins

    def _summary(self) -> None:
        """How many items sit in villas and officia, and how much of each tier they reach at most."""
        t = self.ctx.t
        counts = {VILLA: 0, OFFICIUM: 0, None: 0}
        for guid, card in self.villa_cards.items():
            if not card.used:
                continue
            building = self.holders[guid].currentData()
            template = (self.ctx.data.buildings.get(building) or {}).get("template") if building else None
            counts[template if template in (VILLA, OFFICIUM) else None] += 1
        parts = []
        for template, key in ((VILLA, "items.inVilla"), (OFFICIUM, "items.inOfficium"), (None, "items.inUnknown")):
            if counts[template]:
                parts.append(t(key, n=counts[template]))
        default = fmt(self.default_coverage.value(), 0)
        text = " · ".join(parts) if parts else t("items.noneUsed")
        self.summary.setText(
            f"<span style='color:{theme.GOLD_SOFT}'>{html.escape(text)}</span> — " + html.escape(t("items.defaultNote", share=default))
        )

    def _filter(self, text: str) -> None:
        for card in [*self.villa_cards.values(), *self.heroic_cards.values()]:
            card.setHidden(not card.matches(text.strip()))

    # ------------------------------------------------------------------ result

    def apply(self) -> None:
        island = self.island
        island.villa_coverage = float(self.default_coverage.value())
        island.residence_items = [
            ItemSlot(guid, card.boosted, holder=self.holders[guid].currentData()) for guid, card in self.villa_cards.items() if card.used
        ]
        coverage: dict[int, dict[int, float]] = {}
        for guid, spins in self.coverage.items():
            values = {level: float(spin.value()) for level, spin in spins.items() if spin.value() >= 0}
            if values:
                coverage[guid] = values
        # values of items the panel does not show (other tiers) stay
        for guid, tiers in island.item_coverage.items():
            for level, value in tiers.items():
                if level not in self.tiers:
                    coverage.setdefault(guid, {})[level] = value
        island.item_coverage = coverage
        heroic_of_villa = {(self.ctx.data.items[g].get("heroicEffect") or {}).get("guid"): card for g, card in self.villa_cards.items()}
        handled = set(self.heroic_cards) | {e for e in heroic_of_villa if e}
        effects = [e for e in island.island_effects if e not in handled]
        effects += [e for e, card in self.heroic_cards.items() if card.used]
        effects += [e for e, card in heroic_of_villa.items() if e and card.used and card.heroic and e not in effects]
        island.island_effects = effects
