"""Wiki: what every tier of every region needs. The left list picks one tier or the overview.

A tier: per need its category, at which population it unlocks, its weight toward the tier's upgrade and the attributes
it gives; for goods the consumption per residence and minute, for a chosen number of residences, and how many residences
one ton per minute supplies. Data: the residences' needs (``population.json``), times the need consumption of the plan's
Game Setup if wanted.

The overview: per residence of every region the most residents it can hold - from its needs, the needs only effects add,
the radius effects of buildings (Roast Beef Kitchens, shrines, ...), research, a patron at the highest devotion, the
splendour of the Amphitheatre and Hippodrome and, if wanted, items."""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import ItemSlot
from paxplanner.model.sandbox import SandboxState
from paxplanner.ui import theme
from paxplanner.ui.widgets import Icons, TabStrip, fmt, icon_html, label

TIER_COLUMNS = 8  # need, category, unlocked at, weight, per residence, for n residences, residences per t/min, attributes
# tier, number of needs, needs, needs through effects, building radii, research, patron, splendour, items, most residents
OVERVIEW_COLUMNS = 10
OVERVIEW = 0  # the left list's entry for the overview
ICON = 24
BEST_PATRON, NO_PATRON = -1, 0
PLAN_CONSUMPTION = "plan"  # the need consumption choice: the plan's Game Setup (else a game option's id)  # the patron choice of the overview besides a patron's GUID
# the order of the need categories in a tier (the game's own order puts Public first)
CATEGORY_ORDER = ("Food", "Public", "Fashion", "Household", "Wonders", "Culture")
GRID = "#4f6a91"  # cell borders of the tables
SKIPPED = ("deprecated", "dummy", "cheat", "testitem")  # internal names of assets that never reach a player

Source = tuple[str, Any, float]  # name, icon (file key or GUID), residents per residence
ItemPart = tuple[str, float, tuple[int, ...]]  # kind, residents, the goods or buildings it depends on


@dataclass
class ItemResidents:
    name: str
    icon: Any
    plain: float  # residents per residence without the boost
    boosted: float  # with the boost (the same for an item without one)
    # what the residents depend on, per part (kind, residents, GUIDs): "range" (residences in the villa's or officium's
    # range), "need" (where these goods are supplied: Baker Augcrusta's +2 with Bread), "building" (around the buildings
    # it is placed in: Iphitus of Iolia in a Spinner), "island" (its heroic effect, island-wide) or "islandNeed" (its
    # heroic effect where these goods are supplied: Hlidaskelfo with Loungers)
    plain_parts: list[ItemPart] = field(default_factory=list)
    boosted_parts: list[ItemPart] = field(default_factory=list)

    def parts(self, boosted: bool) -> list[ItemPart]:
        return self.boosted_parts if boosted else self.plain_parts


@dataclass
class NeedRow:
    need: dict[str, Any]
    rate: float | None  # t/min per residence; None: a public building or wonder (nothing is consumed)
    buff_only: bool  # a need that only comes through effects (Bread for Liberti)
    unlock: dict[str, Any] | None = None  # {level, amount}: unlocked at that population of a tier (0: from the start)


def residents_sum(sources: list[Source]) -> float:
    return sum(residents for _, _, residents in sources)


@dataclass
class PopulationSources:
    """Residents per residence by source, each as (name, icon, residents) for the tooltips."""

    needs: list[Source] = field(default_factory=list)
    buff_needs: list[Source] = field(default_factory=list)
    buildings: list[Source] = field(default_factory=list)
    research: list[Source] = field(default_factory=list)
    patrons: dict[int, list[Source]] = field(default_factory=dict)  # patron -> its effects at the highest devotion
    splendour: dict[int, list[Source]] = field(default_factory=dict)  # wonder -> per rank (index 0: rank 1)
    items: dict[int, ItemResidents] = field(default_factory=dict)

    def patron(self, choice: int = BEST_PATRON) -> tuple[int | None, list[Source]]:
        """The chosen patron (the one adding most residents for ``BEST_PATRON``) and its sources."""
        if choice == BEST_PATRON:
            best = max(self.patrons, key=lambda p: residents_sum(self.patrons[p]), default=None)
            return (best, self.patrons[best]) if best is not None and residents_sum(self.patrons[best]) > 0 else (None, [])
        return (choice, self.patrons[choice]) if choice in self.patrons else (None, [])

    def wonders(self, ranks: dict[int, int]) -> list[Source]:
        """The splendour of the wonders at the given ranks (0: not built)."""
        return [per_rank[rank - 1] for guid, rank in ranks.items() if 0 < rank <= len(per_rank := self.splendour.get(guid) or [])]

    def chosen_items(self, chosen: dict[int, bool]) -> list[Source]:
        """The chosen items (item -> boosted) that reach this residence."""
        found = ((self.items[g], boosted) for g, boosted in chosen.items() if g in self.items)
        return [(i.name, i.icon, i.boosted if boosted else i.plain) for i, boosted in found if (i.boosted if boosted else i.plain) > 0]

    def total(self, patron: int = BEST_PATRON, ranks: dict[int, int] | None = None, items: dict[int, bool] | None = None) -> float:
        parts = [self.needs, self.buff_needs, self.buildings, self.research, self.patron(patron)[1], self.wonders(ranks or {})]
        return sum(residents_sum(p) for p in [*parts, self.chosen_items(items or {})])


def radius_carriers(data: GameData, targets: Any, residence: dict[str, Any], language: str = "english") -> list[str]:
    """The building types of the residence's region among ``targets`` that reach residences around them (Sobek's
    Life-Giving Waters: the Aegyptian Cistern and the Water Channel Sump). Each one gives its effect to the residences
    in its range, so a residence near both gets it twice."""
    regions = set(residence.get("regions") or [])
    names: list[str] = []
    for guid in targets:
        building = data.buildings.get(guid) or {}
        if not building.get("effectRadius") or (regions and building.get("regions") and not regions & set(building["regions"])):
            continue
        if (name := GameData.loca(building, language)) not in names:
            names.append(name)
    return names


def residents_of(
    data: GameData,
    buffs: list[int],
    targets: Any,
    residence: dict[str, Any],
    products: set[int],
    scale: float = 1.0,
    depth: int = 0,
    per_building: bool = True,
    parts: list[ItemPart] | None = None,
) -> float:
    """Residents the buffs give the residence: their Population where it is a target (one bound to a good only where
    the residence needs that good, as Baker Augcrusta's +2 with Bread), and that of the effects they add to other
    buildings (Thermopolia: Porridge Stands give +1 to the residences around them) - where such a building of the
    residence's region exists, once per building type (``per_building``; an item sits in one building only).
    ``parts`` collects what each contribution depends on (see ``ItemResidents``)."""
    total = 0.0
    regions = set(residence.get("regions") or [])
    carriers = [set(b["regions"]) for g in targets if (b := data.buildings.get(g)) and b.get("regions")]
    carried = not regions or not carriers or any(r & regions for r in carriers)
    for buff in buffs:
        calc = (data.buffs.get(buff) or {}).get("calc") or {}
        if residence["guid"] in targets:
            plain = (calc.get("attributes") or {}).get("Population", 0.0) * scale
            total += plain
            if parts is not None and plain:
                parts.append(("range", plain, ()))
            bound = calc.get("needAttributes") or {}
            if not bound.get("products") or set(bound["products"]) & products:
                value = (bound.get("attributes") or {}).get("Population", 0.0) * scale
                total += value
                if parts is not None and value:
                    goods = tuple(p for p in bound.get("products") or [] if p in products)
                    parts.append(("need", value, goods) if goods else ("range", value, ()))
        functional = data.effects.get(calc["functionalEffect"]) if calc.get("functionalEffect") else None
        if functional and carried and depth < 3:
            # a patron's milestone scaling also scales them (Sobek: Cisterns and Water Sumps give +1 per point, +5 each)
            each = residents_of(data, functional["buffs"], functional["targets"], residence, products, scale, depth + 1, per_building)
            value = each * (max(1, len(radius_carriers(data, targets, residence))) if per_building else 1)
            total += value
            if parts is not None and value:
                parts.append(("building", value, tuple(_region_buildings(data, targets, residence))))
    return total


def _region_buildings(data: GameData, targets: Any, residence: dict[str, Any]) -> list[int]:
    """The buildings among ``targets`` that stand in the residence's region, one per name."""
    regions = set(residence.get("regions") or [])
    found: dict[str, int] = {}
    for guid in targets:
        building = data.buildings.get(guid)
        if not building or (regions and building.get("regions") and not regions & set(building["regions"])):
            continue
        found.setdefault(GameData.loca(building, "english"), guid)
    return list(found.values())


def _skipped(asset: dict[str, Any] | None) -> bool:
    internal = ((asset or {}).get("name") or "").lower()
    return any(word in internal for word in SKIPPED)


def population_sources(data: GameData, residence: dict[str, Any], language: str) -> PopulationSources:
    """What gives a residence its residents when everything is supplied: its needs, the needs only effects add, the
    radius effects of buildings, research (also "+1 where the market is supplied", Thermopolia), every patron at the
    highest devotion (local effects at the last milestone, dominant effects, wonder), the splendour ranks of the wonders
    and items (with and without their boost)."""
    result = PopulationSources()
    products: set[int] = set()
    for entry in residence["needs"]:
        need = data.needs.get(entry["need"]) or {}
        if need.get("product"):
            products.add(need["product"])
        source = (GameData.loca(need, language), need.get("icon") or need.get("product"), need.get("residents", 0.0))
        (result.buff_needs if entry["onlyThroughBuff"] else result.needs).append(source)
    regions = set(residence.get("regions") or [])

    def residents(effect: Any, scale: float = 1.0) -> float:
        found = data.effects.get(effect) if isinstance(effect, int) else None
        return residents_of(data, found["buffs"], found["targets"], residence, products, scale) if found else 0.0

    buildings: dict[str, Source] = {}  # one entry per building (its variants and several effects of it count once)
    for effect in data.effects.values():
        sources = effect.get("sources") or []
        if not sources or _skipped(effect):
            continue
        value = residents(effect["guid"])
        if value <= 0:
            continue
        for source in sources:
            kind = source.get("type")
            if kind == "building":
                building = data.buildings.get(source.get("guid")) or {}
                if regions and building.get("regions") and not regions & set(building["regions"]):
                    continue  # a building of another region never stands next to these residences
                name = GameData.loca(building, language)
                if value > buildings.get(name, ("", None, 0.0))[2]:
                    buildings[name] = (name, building.get("icon"), value)
                break
            if kind == "tech":
                tech = data.techs.get(source.get("guid")) or {}
                result.research.append((GameData.loca(tech, language), tech.get("icon") or data.ui_icons.get("sourceResearch"), value))
                break
    result.buildings = list(buildings.values())
    for guid, patron in data.patrons.items():
        entries: list[Source] = []
        for entry in patron.get("localEffects") or []:
            scale = float(entry["milestones"][-1]["buffScaling"]) if entry.get("milestones") else 1.0
            if (value := residents(entry["effect"], scale)) > 0:
                # the buildings that give it, where several do (Sobek: Cistern and Water Sump, +5 each)
                carriers = radius_carriers(data, (data.effects.get(entry["effect"]) or {}).get("targets") or [], residence, language)
                title = GameData.loca(entry.get("title") or patron, language) + (f" ({', '.join(carriers)})" if len(carriers) > 1 else "")
                entries.append((title, patron.get("icon"), value))
        for entry in patron.get("dominantEffects") or []:
            if (value := residents(entry["effect"])) > 0:
                entries.append((GameData.loca(entry.get("title") or patron, language), patron.get("icon"), value))
        if patron.get("wonder") and (value := residents(patron["wonder"])) > 0:
            entries.append((GameData.loca(patron.get("wonderName") or patron, language), patron.get("icon"), value))
        result.patrons[guid] = entries
    for guid, wonder in data.wonders.items():
        if regions and wonder.get("regions") and not regions & set(wonder["regions"]):
            continue
        ranks = wonder["ranks"]
        # as in the calculation: a rank's own effects replace the lower ones, the extra rewards of every reached rank stay
        per_rank = [
            sum(residents(e) for e in [*ranks[r]["effects"], *(x.get("additionalEffect") for x in ranks[: r + 1])] if e)
            for r in range(len(ranks))
        ]
        if any(per_rank):
            result.splendour[guid] = [(GameData.loca(wonder, language), wonder.get("icon"), value) for value in per_rank]
    for item in data.items.values():
        if _skipped(item):
            continue
        effect, boost, heroic = item.get("effect") or {}, item.get("boost") or {}, item.get("heroicEffect") or {}
        targets = effect.get("targets") or []
        plain_parts: list[ItemPart] = []
        plain = residents_of(data, effect.get("buffs") or [], targets, residence, products, per_building=False, parts=plain_parts)
        # the boost replaces the item's buffs (as in the engine); its heroic effect stays
        boosted_parts: list[ItemPart] = []
        if boost.get("buffs"):
            boosted = residents_of(data, boost["buffs"], targets, residence, products, per_building=False, parts=boosted_parts)
        else:
            boosted, boosted_parts = plain, list(plain_parts)
        heroic_parts: list[ItemPart] = []
        island = residents_of(
            data, heroic.get("buffs") or [], heroic.get("targets") or [], residence, products, per_building=False, parts=heroic_parts
        )
        # the heroic effect reaches the whole island, not just the range
        heroic_parts = [({"range": "island", "need": "islandNeed"}.get(kind, kind), value, refs) for kind, value, refs in heroic_parts]
        if plain + island > 0 or boosted + island > 0:
            result.items[item["guid"]] = ItemResidents(
                GameData.loca(item, language),
                item.get("icon"),
                plain + island,
                boosted + island,
                plain_parts + heroic_parts,
                boosted_parts + heroic_parts,
            )
    return result


class ConsumptionView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, wiki: Any = None):
        """``wiki``: the Wiki tab - its item catalogue and quests name the sources, ``open_unlock`` / ``open_quest``
        follow the links of the unlock column (None: plain names)."""
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.wiki = wiki
        self.regions = [r for r in ctx.data.regions.values() if r.get("id") and ctx.data.levels_for_region(r["id"])]
        self.chosen: dict[str, int] = {str(k): int(v) for k, v in (ctx.settings.get("wiki_consumption_tier") or {}).items()}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        self.region_tabs = TabStrip([""] * len(self.regions), "subTab", stretch=False)
        for button, region in zip(self.region_tabs.buttons, self.regions, strict=False):
            button.setIcon(icons.icon(region.get("icon"), 22))
            button.setIconSize(QSize(22, 22))
        self.region_tabs.currentChanged.connect(lambda _: self._region_changed())
        top.addWidget(self.region_tabs)
        top.addSpacing(20)
        # the tier's controls
        self.tier_bar = QWidget()
        bar = QHBoxLayout(self.tier_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.houses_label = label("")
        bar.addWidget(self.houses_label)
        self.houses = QSpinBox()
        self.houses.setRange(1, 1_000_000)
        self.houses.setValue(int(ctx.settings.get("wiki_consumption_houses", 100)))
        self.houses.setKeyboardTracking(False)
        self.houses.valueChanged.connect(self._houses_changed)
        bar.addWidget(self.houses)
        bar.addSpacing(20)
        # the need consumption: the plan's Game Setup or one of the game's options (Low 100 % ... Very High 175 %)
        self.consumption_label = label("")
        bar.addWidget(self.consumption_label)
        self.consumption = QComboBox()
        self.consumption.currentIndexChanged.connect(self._consumption_changed)
        bar.addWidget(self.consumption)
        top.addWidget(self.tier_bar)
        # the overview's: patron, splendour of the wonders, items
        self.overview_bar = QWidget()
        bar = QHBoxLayout(self.overview_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.patron_label = label("")
        bar.addWidget(self.patron_label)
        self.patron = QComboBox()
        self.patron.currentIndexChanged.connect(self._overview_changed)
        bar.addWidget(self.patron)
        self.ranks: dict[int, QComboBox] = {}
        for wonder in ctx.data.wonders.values():
            bar.addSpacing(12)
            icon = label()
            icon.setPixmap(icons.pixmap(wonder.get("icon"), 22))
            bar.addWidget(icon)
            self.ranks[wonder["guid"]] = combo = QComboBox()
            combo.currentIndexChanged.connect(self._overview_changed)
            bar.addWidget(combo)
        bar.addSpacing(12)
        # the items that count, each with or without its boost (item -> boosted)
        self.items: dict[int, bool] = {int(k): bool(v) for k, v in (ctx.settings.get("wiki_consumption_item_choice") or {}).items()}
        self.items_button = QPushButton()
        self.items_button.clicked.connect(self._choose_items)
        bar.addWidget(self.items_button)
        top.addWidget(self.overview_bar)
        top.addStretch(1)
        root.addLayout(top)
        self._sources: dict[tuple[int, str], PopulationSources] = {}  # residence, language -> its sources
        self._separators: set[int] = set()  # rows of the table that only separate
        self._filling = False  # the overview's controls are being filled (no refresh)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        # the overview and the tiers of the region: the chosen one is shown
        self.tiers = QListWidget()
        self.tiers.setIconSize(QSize(ICON, ICON))
        self.tiers.currentItemChanged.connect(lambda item, _: self._tier_chosen(item))
        splitter.addWidget(self.tiers)
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        # a tier's name and what its upgrade needs, above the column headers
        self.title = label("")
        self.title.setTextFormat(Qt.TextFormat.RichText)
        self.title.setStyleSheet(f"color: {theme.GOLD_SOFT}; font-weight: bold; padding: 4px 2px;")
        column.addWidget(self.title)
        self.table = QTableWidget(0, TIER_COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setIconSize(QSize(ICON, ICON))
        self.table.setShowGrid(True)
        self.table.verticalHeader().setMinimumSectionSize(2)  # the thin separator rows
        self.table.setStyleSheet(
            f"QTableWidget {{ gridline-color: {GRID}; border: 1px solid {GRID}; }}"
            f"QHeaderView::section {{ border-right: 1px solid {GRID}; border-bottom: 1px solid {theme.GOLD_SOFT}; }}"
        )
        column.addWidget(self.table, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 1200])
        root.addWidget(splitter, 1)
        self.hint = label("", "dim", wrap=True)
        root.addWidget(self.hint)
        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(self.refresh)
        self.retranslate()

    def region(self) -> str:
        return self.regions[max(0, self.region_tabs.current())]["id"]

    def tier(self) -> int:
        """The chosen tier's population level, or ``OVERVIEW``."""
        levels = [lvl["guid"] for lvl in self.ctx.data.levels_for_region(self.region())]
        chosen = self.chosen.get(self.region(), levels[0] if levels else OVERVIEW)
        return chosen if chosen == OVERVIEW or chosen in levels else (levels[0] if levels else OVERVIEW)

    def factor(self) -> float:
        """The chosen need consumption: the plan's (Game Setup) or the factor of one of the game's options."""
        choice = self.consumption.currentData()
        if not choice or choice == PLAN_CONSUMPTION:
            return self.ctx.engine().consumption_factor
        option = self.ctx.data.option("NeedConsumption", choice) or {}
        return float((option.get("values") or {}).get("ConsumptionFactor", 1.0) or 1.0)

    def _fill_consumption(self) -> None:
        """The plan's setting (with its percentage) and the game's options, at the remembered choice."""
        data, t = self.ctx.data, self.ctx.t
        chosen = str(self.ctx.settings.get("wiki_consumption_level") or PLAN_CONSUMPTION)
        self.consumption.blockSignals(True)
        self.consumption.clear()
        plan = fmt(self.ctx.engine().consumption_factor * 100, 0)
        self.consumption.addItem(t("consumption.planLevel", percent=plan), PLAN_CONSUMPTION)
        category = data.difficulty_category("NeedConsumption") or {}
        for option in category.get("options") or []:
            factor = float((option.get("values") or {}).get("ConsumptionFactor", 1.0) or 1.0)
            name = self.ctx.i18n.loca(option.get("loca"), option["id"]) if option.get("loca") else option["id"]
            self.consumption.addItem(f"{name} ({fmt(factor * 100, 0)} %)", option["id"])
        self.consumption.setCurrentIndex(max(0, self.consumption.findData(chosen)))
        self.consumption.blockSignals(False)
        self.consumption_label.setText(self.ctx.i18n.loca(category.get("loca"), "") + ":" if category.get("loca") else "")

    def needs_of(self, level: dict[str, Any]) -> list[NeedRow]:
        """Every need of the tier, by category (Food, Public, Fashion, Household, Marvels, Culture)."""
        data = self.ctx.data
        residence = data.residence_by_level.get(level["guid"])
        if residence is None:
            return []
        factor = self.factor()
        order = [*CATEGORY_ORDER, *(c for c in data.need_categories if c not in CATEGORY_ORDER)]
        needs = []
        for entry in residence["needs"]:
            need = data.needs.get(entry["need"])
            if not need:
                continue
            rate = entry["consumptionRate"] * factor if entry["consumptionRate"] and not need["isPublicService"] else None
            needs.append(NeedRow(need, rate, bool(entry["onlyThroughBuff"]), entry.get("unlock")))
        category = {id(row): (order.index(c) if (c := row.need.get("category")) in order else len(order)) for row in needs}
        needs.sort(key=lambda row: category[id(row)])  # stable: the game's order within a category
        return needs

    def rows(self, region: str) -> list[tuple[dict[str, Any], list[NeedRow]]]:
        """Per tier of the region: its needs."""
        return [(level, needs) for level in self.ctx.data.levels_for_region(region) if (needs := self.needs_of(level))]

    def unlock_links(self, row: NeedRow) -> list[tuple[str, int]]:
        """What brings the need when it is no population milestone: [(kind, guid)] - the discovery, a finished sector
        project (the Pyramid project: the restored pyramid of Aegyptus) and the items that provide it too, for a need
        only effects add what adds it (items, discoveries, buildings); kind "item" / "tech" / "building" / "project"."""
        unlock = row.unlock or {}
        added = unlock.get("addedBy") or {}
        if row.buff_only and added:
            return [(kind[:-1], guid) for kind in ("items", "techs", "buildings") for guid in added.get(kind) or []]
        if unlock.get("tech") and "level" not in unlock:
            return [("tech", unlock["tech"])]
        project = [("project", unlock["sectorProject"])] if unlock.get("sectorProject") else []
        return [*project, *(("item", guid) for guid in unlock.get("items") or [])]

    def unlock_html(self, row: NeedRow, shown: int = 2) -> str:
        """The links of ``unlock_links``: icon and name, items with the quest that gives them; "+n" for the rest."""
        data, parts = self.ctx.data, []
        links = self.unlock_links(row)
        for kind, guid in links[:shown]:
            if kind == "project":
                # the sector project's name, a link to its storyline in the Quests page
                unlock = row.unlock or {}
                name = self.ctx.i18n.loca(unlock.get("loca"), str(guid)) if unlock.get("loca") else str(guid)
                text = f"{icon_html(data.icon_path(row.need.get('icon')), 18)}&nbsp;" + self.ctx.t(
                    "consumption.projectDone",
                    project=(
                        f"<a href='quest:{unlock['quest']}' style='color:{theme.GOLD_SOFT}'>{html.escape(name)}</a>"
                        if unlock.get("quest")
                        else html.escape(name)
                    ),
                )
                parts.append(text)
                continue
            if kind == "tech":
                icon, name = data.ui_icons.get("sourceResearch"), self.ctx.i18n.loca(data.techs.get(guid), str(guid))
            else:
                icon, name = (data.asset(guid) or {}).get("icon"), self.ctx.name(guid)
            text = f"{icon_html(data.icon_path(icon), 18)}&nbsp;"
            text += (
                html.escape(name)
                if kind == "building"
                else f"<a href='{kind}:{guid}' style='color:{theme.GOLD_SOFT}'>{html.escape(name)}</a>"
            )
            quest = self._quest_of(guid) if kind == "item" else None
            if quest is not None:
                text += f" (<a href='quest:{quest[0]}' style='color:{theme.GOLD_SOFT}'>{html.escape(quest[1])}</a>)"
            parts.append(text)
        if len(links) > shown:
            parts.append(f"+{len(links) - shown}")
        return ", ".join(parts)

    def _quest_of(self, item: int) -> tuple[int, str] | None:
        """The quest whose reward the item is (the Aegyptus main story's reward for the Pyramid project)."""
        if self.wiki is None:
            return None
        entry = next((i for i in self.wiki.data.items.get("items") or [] if i.get("guid") == item), None) or {}
        owner = next((int(s["owner"]) for s in entry.get("sources") or [] if s.get("kind") == "quest" and s.get("owner")), None)
        quests = self.wiki.quest_data() if owner is not None else None
        quest = quests.by_guid.get(owner) if quests is not None and owner is not None else None
        return (owner, quests.title(quest, self.ctx.language)) if quests is not None and quest is not None and owner else None

    def _open_link(self, link: str) -> None:
        kind, _, guid = link.partition(":")
        if self.wiki is None or not guid.isdigit():
            return
        if kind == "quest":
            self.wiki.open_quest(int(guid))
        else:
            self.wiki.open_unlock({"kind": kind, "guid": int(guid)})

    def unlock_text(self, row: NeedRow) -> tuple[str, str | None]:
        """When the need unlocks: (text, icon of the tier) - "50 Peasants", "from the start", "through effects"."""
        t = self.ctx.t
        if row.unlock and row.unlock.get("tech") and "level" not in row.unlock:
            return self.ctx.i18n.loca(self.ctx.data.techs.get(row.unlock["tech"]), "?"), self.ctx.data.ui_icons.get("sourceResearch")
        if row.unlock and "level" in row.unlock:
            if not row.unlock.get("amount"):
                return t("consumption.fromStart"), None
            level = self.ctx.data.levels.get(row.unlock["level"])
            return f"{fmt(row.unlock['amount'], 0)} {self.ctx.i18n.loca(level, '?')}", (level or {}).get("icon")
        return (t("calc.onlyThroughBuff") if row.buff_only else "–"), None

    def upgrade_text(self, level: dict[str, Any]) -> str:
        """What the tier's residences need to move up: the supply weight per category ("Public 3 · Food 3 · ...")."""
        data = self.ctx.data
        residence = data.residence_by_level.get(level["guid"]) or {}
        targets = residence.get("upgrades") or []
        thresholds = {c: v for c, v in (residence.get("upgradeThresholds") or {}).items() if v}
        if not targets or not thresholds:
            return ""
        target = data.residences.get(targets[0]) or {}
        next_level = data.levels.get(target.get("populationLevel") or -1)
        parts = [f"{self.ctx.i18n.loca(data.need_categories.get(c), c)} {fmt(v, 0)}" for c, v in thresholds.items()]
        return self.ctx.t("consumption.upgrade", tier=self.ctx.i18n.loca(next_level, "") if next_level else "?", needs=" · ".join(parts))

    def attributes_html(self, need: dict[str, Any]) -> str:
        data = self.ctx.data
        parts = []
        for attribute, value in (need.get("attributes") or {}).items():
            icon = icon_html(data.icon_path((data.need_attributes.get(attribute) or {}).get("icon")), 18)
            parts.append(f"{icon}&nbsp;{fmt(value, 1, sign=True)}")
        return "&nbsp; ".join(parts)

    def _fill_tiers(self) -> None:
        self.tiers.blockSignals(True)
        self.tiers.clear()
        overview = QListWidgetItem(self.icons.icon(self.ctx.data.ui_icons.get("needs"), ICON), self.ctx.t("consumption.overview"))
        overview.setData(Qt.ItemDataRole.UserRole, OVERVIEW)
        bold = QFont(self.tiers.font())
        bold.setBold(True)
        overview.setFont(bold)
        self.tiers.addItem(overview)
        chosen = self.tier()
        for level in self.ctx.data.levels_for_region(self.region()):
            item = QListWidgetItem(self.icons.icon(level.get("icon"), ICON), self.ctx.i18n.loca(level))
            item.setData(Qt.ItemDataRole.UserRole, level["guid"])
            self.tiers.addItem(item)
        for index in range(self.tiers.count()):
            if self.tiers.item(index).data(Qt.ItemDataRole.UserRole) == chosen:
                self.tiers.setCurrentRow(index)
        self.tiers.blockSignals(False)

    def _tier_chosen(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        self.chosen[self.region()] = int(item.data(Qt.ItemDataRole.UserRole))
        self.ctx.settings["wiki_consumption_tier"] = dict(self.chosen)
        self.ctx.save_settings()
        self.refresh()

    def _region_changed(self) -> None:
        self._fill_tiers()
        self.refresh()

    def refresh(self) -> None:
        if not self.regions:
            return
        self.table.clearSpans()
        self.table.clearContents()
        self._separators = set()
        overview = self.tier() == OVERVIEW
        self.tier_bar.setVisible(not overview)
        self.overview_bar.setVisible(overview)
        self.title.setVisible(not overview)
        if overview:
            self._fill_overview()
        else:
            level = self.ctx.data.levels.get(self.tier())
            if level is not None:
                self._fill_tier(level)
        self.hint.setText(self.ctx.t("consumption.overviewHint" if overview else "consumption.hint"))

    def _head(self, row: int, text: str, icon: Any, columns: int) -> None:
        head = QTableWidgetItem(self.icons.icon(icon, ICON), text)
        bold = QFont(self.table.font())
        bold.setBold(True)
        head.setFont(bold)
        head.setForeground(QBrush(QColor(theme.GOLD_SOFT)))
        self.table.setItem(row, 0, head)
        self.table.setSpan(row, 0, 1, columns)

    def _separator(self, row: int, columns: int) -> None:
        """A thin row between two groups (categories of a tier, regions of the overview)."""
        line = QTableWidgetItem()
        line.setBackground(QBrush(QColor(theme.GOLD_SOFT)))
        line.setFlags(Qt.ItemFlag.NoItemFlags)
        self.table.setItem(row, 0, line)
        self.table.setSpan(row, 0, 1, columns)
        self._separators.add(row)

    def _setup_columns(self, columns: int, labels: list[str]) -> None:
        table = self.table
        table.setColumnCount(columns)
        header = table.horizontalHeader()
        # the overview: the tier names take the rest; a tier: every column as wide as its contents, the last one (the
        # attributes) also takes the rest
        overview = columns == OVERVIEW_COLUMNS
        for column in range(columns):
            mode = QHeaderView.ResizeMode.Stretch if overview and column == 0 else QHeaderView.ResizeMode.ResizeToContents
            header.setSectionResizeMode(column, mode)
        header.setStretchLastSection(not overview)
        table.setHorizontalHeaderLabels(labels)

    def _fill_tier(self, level: dict[str, Any]) -> None:
        ctx, t = self.ctx, self.ctx.t
        data = ctx.data
        houses = self.houses.value()
        table = self.table
        needs = self.needs_of(level)
        self._setup_columns(
            TIER_COLUMNS,
            [
                t("consumption.colNeed"),
                t("consumption.colCategory"),
                t("consumption.colUnlock"),
                t("consumption.colWeight"),
                t("consumption.colPerHouse"),
                t("consumption.colForN", n=fmt(houses, 0)),
                t("consumption.colHouses"),
                t("consumption.colAttributes"),
            ],
        )
        groups = len({row.need.get("category") for row in needs})
        table.setRowCount(len(needs) + max(0, groups - 1))
        upgrade = self.upgrade_text(level)
        icon = icon_html(data.icon_path(level.get("icon")), ICON)
        self.title.setText(
            f"{icon}&nbsp;{html.escape(ctx.i18n.loca(level))}" + (f"&nbsp; — &nbsp;{html.escape(upgrade)}" if upgrade else "")
        )
        row, previous = -1, None
        for entry in needs:
            row += 1
            if previous is not None and entry.need.get("category") != previous:
                self._separator(row, TIER_COLUMNS)
                row += 1
            previous = entry.need.get("category")
            need = entry.need
            name = ctx.i18n.loca(need) + (f" ({t('calc.onlyThroughBuff')})" if entry.buff_only else "")
            category = need.get("category") or ""
            unlock, unlock_icon = self.unlock_text(entry)
            unlock_cell = QTableWidgetItem(unlock)
            if unlock_icon:
                unlock_cell.setIcon(self.icons.icon(unlock_icon, ICON))
            if entry.unlock and entry.unlock.get("level") not in (None, level["guid"]):
                unlock_cell.setForeground(QBrush(QColor(theme.FG_DIM)))  # unlocked in an earlier tier
            links = self.unlock_html(entry) if self.unlock_links(entry) else ""
            if links:
                unlock_cell.setText("")
                unlock_cell.setIcon(QIcon())
                cell = label(links)
                cell.setTextFormat(Qt.TextFormat.RichText)
                cell.linkActivated.connect(self._open_link)
                cell.setToolTip(self.unlock_html(entry, shown=99).replace(", ", "<br>"))
                table.setCellWidget(row, 2, cell)
            cells = [
                QTableWidgetItem(self.icons.icon(need.get("icon") or need.get("product"), ICON), name),
                QTableWidgetItem(ctx.i18n.loca(data.need_categories.get(category), category)),
                unlock_cell,
                QTableWidgetItem(fmt(need.get("supplyWeight") or 0.0, 0)),
                QTableWidgetItem(fmt(entry.rate, 4) if entry.rate else "–"),
                QTableWidgetItem(fmt(entry.rate * houses, 2) if entry.rate else "–"),
                QTableWidgetItem(fmt(1.0 / entry.rate, 1) if entry.rate else "–"),
            ]
            for column, cell in enumerate(cells):
                if column >= 3:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, column, cell)
            attributes = label(self.attributes_html(need))
            attributes.setTextFormat(Qt.TextFormat.RichText)
            table.setCellWidget(row, TIER_COLUMNS - 1, attributes)
        self._finish(TIER_COLUMNS)
        plan_item = self.consumption.findData(PLAN_CONSUMPTION)  # follows the plan's Game Setup
        if plan_item >= 0:
            self.consumption.setItemText(plan_item, t("consumption.planLevel", percent=fmt(ctx.engine().consumption_factor * 100, 0)))
        weight = table.horizontalHeaderItem(3)
        if weight is not None:
            weight.setToolTip(t("consumption.colWeightTip"))
        unlock_header = table.horizontalHeaderItem(2)
        if unlock_header is not None:
            unlock_header.setToolTip(t("consumption.colUnlockTip"))

    def sources(self, residence: dict[str, Any]) -> PopulationSources:
        key = (residence["guid"], self.ctx.i18n.language)
        if key not in self._sources:
            self._sources[key] = population_sources(self.ctx.data, residence, self.ctx.i18n.language)
        return self._sources[key]

    def patron_choice(self) -> int:
        choice = self.patron.currentData()
        return int(choice) if choice is not None else BEST_PATRON

    def wonder_ranks(self) -> dict[int, int]:
        return {guid: max(0, combo.currentIndex()) for guid, combo in self.ranks.items()}

    def _fill_overview(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        data = ctx.data
        table = self.table
        self._setup_columns(
            OVERVIEW_COLUMNS,
            [
                t("consumption.colTier"),
                t("consumption.colCount"),
                t("consumption.colNeeds"),
                t("calc.onlyThroughBuff"),
                t("consumption.colBuildings"),
                t("consumption.colResearch"),
                t("consumption.colPatron"),
                t("consumption.colSplendour"),
                t("consumption.colItems"),
                t("consumption.colMost"),
            ],
        )
        patron, ranks, items = self.patron_choice(), self.wonder_ranks(), self.items
        blocks = [(r, [lvl for lvl in data.levels_for_region(r["id"]) if data.residence_by_level.get(lvl["guid"])]) for r in self.regions]
        table.setRowCount(sum(1 + len(levels) for _, levels in blocks) + len(blocks) - 1)
        row = 0
        for index, (region, levels) in enumerate(blocks):
            if index:
                self._separator(row, OVERVIEW_COLUMNS)
                row += 1
            self._head(row, ctx.i18n.loca(region), region.get("icon"), OVERVIEW_COLUMNS)
            row += 1
            for level in levels:
                sources = self.sources(data.residence_by_level[level["guid"]])
                chosen, patron_sources = sources.patron(patron)
                patron_name = ctx.i18n.loca(data.patrons.get(chosen)) if chosen is not None else ""
                all_needs = [*sources.needs, *((f"{n} ({t('calc.onlyThroughBuff')})", i, v) for n, i, v in sources.buff_needs)]
                count = QTableWidgetItem(str(len(all_needs)))
                count.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                count.setToolTip(self._tooltip(all_needs, values=False))
                wonders = sources.wonders(ranks)
                cells = [
                    QTableWidgetItem(self.icons.icon(level.get("icon"), ICON), ctx.i18n.loca(level)),
                    count,
                    self._number(sources.needs),
                    self._number(sources.buff_needs),
                    self._number(sources.buildings),
                    self._number(sources.research),
                    self._number(patron_sources, patron_name),
                    self._number(wonders),
                    self._items_cell(sources, items),
                    self._number(
                        [],
                        value=sources.total(patron, ranks, items),
                    ),
                ]
                font = QFont(table.font())
                font.setBold(True)
                cells[-1].setFont(font)
                for column, cell in enumerate(cells):
                    table.setItem(row, column, cell)
                row += 1
        self._finish(OVERVIEW_COLUMNS)
        for column, tip in ((6, "consumption.patronTip"), (7, "consumption.splendourTip"), (8, "consumption.itemsTip")):
            header = table.horizontalHeaderItem(column)
            if header is not None:
                header.setToolTip(t(tip))

    def _icon(self, key: Any) -> str:
        path = self.ctx.data.icon_path(key) if isinstance(key, str) else self.ctx.data.icon_of(key)
        return icon_html(path, 18)

    def _tooltip(self, parts: list[Source], title: str = "", values: bool = True) -> str:
        """One line per source: its icon, what it adds and its name (largest first)."""
        if values:
            parts = sorted((p for p in parts if p[2]), key=lambda p: -p[2])
        lines = [
            f"{self._icon(icon)}&nbsp;" + (f"<b>{fmt(value, 0, sign=True)}</b>&nbsp; " if values else "") + html.escape(name)
            for name, icon, value in parts
        ]
        return "<br>".join(([f"<b>{html.escape(title)}</b>"] if title else []) + lines)

    def item_effect(self, parts: list[ItemPart]) -> str:
        """What an item's residents depend on, one line per part: "+2 where Bread is supplied", "+1 around the
        Spinner it is placed in", "+2 on the whole island (heroic effect)"."""
        t = self.ctx.t
        lines = []
        for kind, value, refs in parts:
            amount = fmt(value, 0, sign=True)
            names = ", ".join(self.ctx.name(g) for g in refs[:4]) + (" …" if len(refs) > 4 else "")
            if kind == "need":
                lines.append(t("consumption.itemNeed", value=amount, needs=names))
            elif kind == "building":
                lines.append(t("consumption.itemBuilding", value=amount, buildings=names or "?"))
            elif kind == "island":
                lines.append(t("consumption.itemIsland", value=amount))
            elif kind == "islandNeed":
                lines.append(t("consumption.itemIslandNeed", value=amount, needs=names))
            else:
                lines.append(t("consumption.itemRange", value=amount))
        return "<br>".join(lines)

    def _items_cell(self, sources: PopulationSources, chosen: dict[int, bool]) -> QTableWidgetItem:
        """The chosen items' residents; the tooltip names each item with what its residents depend on."""
        cell = self._number(sources.chosen_items(chosen))
        lines = []
        for guid, boosted in chosen.items():
            item = sources.items.get(guid)
            value = (item.boosted if boosted else item.plain) if item else 0.0
            if item is None or value <= 0:
                continue
            star = " ★" if boosted and item.boosted != item.plain else ""
            effect = self.item_effect(item.parts(boosted)).replace("<br>", "<br>&nbsp;&nbsp;&nbsp;")
            lines.append(
                f"{self._icon(item.icon)}&nbsp;<b>{fmt(value, 0, sign=True)}</b>&nbsp; {html.escape(item.name)}{star}"
                f"<br>&nbsp;&nbsp;&nbsp;<span style='color:{theme.FG_DIM}'>{effect}</span>"
            )
        if lines:
            cell.setToolTip("<br>".join(lines))
        return cell

    def _number(self, parts: list[Source], title: str = "", value: float | None = None) -> QTableWidgetItem:
        total = residents_sum(parts) if value is None else value
        cell = QTableWidgetItem(fmt(total, 0) if total else "–")
        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if any(p[2] for p in parts):
            cell.setToolTip(self._tooltip(parts, title))
        return cell

    def _finish(self, columns: int) -> None:
        table = self.table
        for index in range(table.rowCount()):
            table.setRowHeight(index, 4 if index in self._separators else ICON + 10)
        # rich text cells (unlock links, attributes): their columns are as wide as their widest text
        header = table.horizontalHeader()
        for column in range(columns):
            widest = max((w.sizeHint().width() for r in range(table.rowCount()) if (w := table.cellWidget(r, column))), default=0)
            if not widest:
                continue
            if header.sectionResizeMode(column) != QHeaderView.ResizeMode.Stretch:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
                table.resizeColumnToContents(column)
            table.setColumnWidth(column, max(table.columnWidth(column), widest + 16))

    def _fill_overview_controls(self) -> None:
        """Patron and splendour choices in the current language, at the remembered choice."""
        ctx, t = self.ctx, self.ctx.t
        self._filling = True
        chosen = int(ctx.settings.get("wiki_consumption_patron", BEST_PATRON))
        self.patron.clear()
        self.patron.addItem(t("consumption.patronBest"), BEST_PATRON)
        self.patron.addItem(t("consumption.patronNone"), NO_PATRON)
        for guid, patron in sorted(ctx.data.patrons.items(), key=lambda p: p[1].get("order", 0)):
            self.patron.addItem(self.icons.icon(patron.get("icon"), 20), ctx.i18n.loca(patron), guid)
        self.patron.setCurrentIndex(max(0, self.patron.findData(chosen)))
        ranks = {str(k): int(v) for k, v in (ctx.settings.get("wiki_consumption_splendour") or {}).items()}
        for guid, combo in self.ranks.items():
            wonder = ctx.data.wonders[guid]
            combo.clear()
            combo.addItem(t("wonder.notBuilt"))
            for rank in range(1, len(wonder["ranks"]) + 1):
                combo.addItem(t("consumption.rank", rank=rank))
            combo.setCurrentIndex(min(ranks.get(str(guid), 0), len(wonder["ranks"])))
            combo.setToolTip(f"{ctx.i18n.loca(wonder)}: {t('wonder.rank')}")
        self._filling = False

    def _overview_changed(self) -> None:
        if self._filling:
            return
        self.ctx.settings["wiki_consumption_patron"] = self.patron_choice()
        self.ctx.settings["wiki_consumption_splendour"] = {str(g): r for g, r in self.wonder_ranks().items()}
        self.ctx.save_settings()
        self.refresh()

    def _update_items_button(self) -> None:
        self.items_button.setText(self.ctx.t("consumption.items", n=len(self.items)))

    def item_residents(self) -> dict[int, ItemResidents]:
        """Every item that adds residents to some residence, with the most it adds (unboosted, boosted)."""
        best: dict[int, ItemResidents] = {}
        for residence in self.ctx.data.residences.values():
            for guid, item in self.sources(residence).items.items():
                known = best.setdefault(guid, ItemResidents(item.name, item.icon, 0.0, 0.0))
                if item.plain > known.plain:
                    known.plain, known.plain_parts = item.plain, item.plain_parts
                if item.boosted > known.boosted:
                    known.boosted, known.boosted_parts = item.boosted, item.boosted_parts
        return best

    def _choose_items(self) -> None:
        dialog = ItemChoiceDialog(self, self.item_residents(), self.items)
        if dialog.exec():
            self.items = dialog.chosen()
            self.ctx.settings["wiki_consumption_item_choice"] = {str(g): b for g, b in self.items.items()}
            self.ctx.save_settings()
            self._update_items_button()
            self.refresh()

    def _houses_changed(self, value: int) -> None:
        self.ctx.settings["wiki_consumption_houses"] = value
        self.ctx.save_settings()
        self.refresh()

    def _consumption_changed(self) -> None:
        self.ctx.settings["wiki_consumption_level"] = self.consumption.currentData() or PLAN_CONSUMPTION
        self.ctx.save_settings()
        self.refresh()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.region_tabs.set_labels([self.ctx.i18n.loca(r) for r in self.regions])
        self.houses_label.setText(t("consumption.residences"))
        self.consumption.setToolTip(t("consumption.factorTip"))
        self._fill_consumption()
        self.patron_label.setText(t("consumption.patron"))
        self.patron.setToolTip(t("consumption.patronTip"))
        self.items_button.setToolTip(t("consumption.itemsTip"))
        self._update_items_button()
        self._fill_overview_controls()
        self._fill_tiers()
        self.refresh()


class ItemChoiceDialog(QDialog):
    """Which items count in the overview, each with or without its boost. A residence tier's favourite item setup of
    the building sandbox can be taken over."""

    def __init__(self, view: ConsumptionView, items: dict[int, ItemResidents], chosen: dict[int, bool]):
        super().__init__(view)
        self.ctx = view.ctx
        t = self.ctx.t
        self.setWindowTitle(t("consumption.itemsTitle"))
        layout = QVBoxLayout(self)
        layout.addWidget(label(t("consumption.itemsHint"), "dim", wrap=True))
        ordered = sorted(items.items(), key=lambda p: (-max(p[1].plain, p[1].boosted), p[1].name))
        self.table = QTableWidget(len(ordered), 5)
        self.table.setHorizontalHeaderLabels(
            [
                t("consumption.colItem"),
                t("consumption.colItemResidents"),
                t("consumption.colItemEffect"),
                t("consumption.colApplies"),
                t("consumption.colBoosted"),
            ]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setIconSize(QSize(ICON, ICON))
        header = self.table.horizontalHeader()
        for column in range(5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.checks: list[tuple[int, QTableWidgetItem, QTableWidgetItem]] = []  # item, applies, boosted
        for row, (guid, item) in enumerate(ordered):
            name = QTableWidgetItem(view.icons.icon(item.icon, ICON), item.name)
            name.setFlags(Qt.ItemFlag.ItemIsEnabled)
            residents = fmt(item.plain, 0, sign=True) + (f" / {fmt(item.boosted, 0, sign=True)}" if item.boosted != item.plain else "")
            value = QTableWidgetItem(residents)
            value.setFlags(Qt.ItemFlag.ItemIsEnabled)
            value.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setToolTip(t("consumption.colItemResidentsTip"))
            applies = QTableWidgetItem()
            applies.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            applies.setCheckState(Qt.CheckState.Checked if guid in chosen else Qt.CheckState.Unchecked)
            boosted = QTableWidgetItem()
            if item.boosted != item.plain:
                boosted.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                boosted.setCheckState(Qt.CheckState.Checked if chosen.get(guid, True) else Qt.CheckState.Unchecked)
            else:
                boosted.setFlags(Qt.ItemFlag.NoItemFlags)  # no boost
            self.checks.append((guid, applies, boosted))
            # what the residents depend on (the boosted parts in the tooltip, where the boost changes them)
            effect = label(view.item_effect(item.plain_parts or item.boosted_parts))
            effect.setTextFormat(Qt.TextFormat.RichText)
            if item.boosted_parts != item.plain_parts:
                effect.setToolTip(f"<b>{t('consumption.colBoosted')}</b><br>{view.item_effect(item.boosted_parts)}")
            for column, cell in enumerate((name, value, None, applies, boosted)):
                if cell is not None:
                    self.table.setItem(row, column, cell)
            self.table.setCellWidget(row, 2, effect)
        # the effects in full: their column as wide as the longest, each row as tall as its lines
        effects = [w for row in range(self.table.rowCount()) if (w := self.table.cellWidget(row, 2)) is not None]
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, max((w.sizeHint().width() for w in effects), default=100) + 16)
        for row in range(self.table.rowCount()):
            widget = self.table.cellWidget(row, 2)
            self.table.setRowHeight(row, max(ICON + 10, (widget.sizeHint().height() + 8) if widget else 0))
        # as wide as the table needs (names and effects in full), at most the screen
        self.table.resizeColumnToContents(0)
        needed = sum(self.table.columnWidth(c) for c in range(5)) + self.table.verticalScrollBar().sizeHint().width() + 48
        screen = self.screen().availableGeometry().width() if self.screen() else needed
        self.resize(min(needed, int(screen * 0.95)), 720)
        header.setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        favourite = QPushButton(t("consumption.itemsImport"))
        menu = QMenu(favourite)
        for title, slots in self.favourites():
            menu.addAction(title).triggered.connect(lambda _=False, s=slots: self.take(s))
        if menu.isEmpty():
            menu.addAction(t("consumption.itemsImportNone")).setEnabled(False)
        favourite.setMenu(menu)
        buttons.addWidget(favourite)
        none = QPushButton(t("consumption.itemsNone"))
        none.clicked.connect(lambda: self.take([]))
        buttons.addWidget(none)
        buttons.addStretch(1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        buttons.addWidget(box)
        layout.addLayout(buttons)

    def favourites(self) -> list[tuple[str, list[ItemSlot]]]:
        """Per residence tier of the building sandbox with a favourite setup: its title (tier and items) and items."""
        data = self.ctx.data
        state = SandboxState(data, self.ctx.settings.get("hub_production"))
        found = []
        for level, setups in state.residences.items():
            if setups.favourite is None or not setups.setups[setups.favourite].items:
                continue
            slots = setups.setups[setups.favourite].items
            names = ", ".join(self.ctx.name(s.item) for s in slots)
            found.append((f"{self.ctx.i18n.loca(data.levels.get(level), str(level))}: {names}", list(slots)))
        return found

    def take(self, slots: list[ItemSlot]) -> None:
        """Only these items apply, boosted as in the setup."""
        boosted = {s.item: s.boosted for s in slots}
        for guid, applies, cell in self.checks:
            applies.setCheckState(Qt.CheckState.Checked if guid in boosted else Qt.CheckState.Unchecked)
            if guid in boosted and cell.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                cell.setCheckState(Qt.CheckState.Checked if boosted[guid] else Qt.CheckState.Unchecked)

    def chosen(self) -> dict[int, bool]:
        """The items that apply -> boosted."""
        result = {}
        for guid, applies, cell in self.checks:
            if applies.checkState() == Qt.CheckState.Checked:
                result[guid] = bool(cell.flags() & Qt.ItemFlag.ItemIsUserCheckable) and cell.checkState() == Qt.CheckState.Checked
        return result
