"""Production calculation: residents -> needs -> production chains -> buildings, workforce, tiles.

Formulas (see the anno-117-calculator for the reference implementation):
- need consumption per minute = residences * NeedConsumptionRate * difficulty factor * (1 + modifiers / 100)
- output per building and minute = amount * 60 / cycle time * boost
- boost = (100 + base productivity bonus) * (100 + productivity bonus) / 10000
- input demand = output * input amount / output amount (extra outputs of the same good are free)
- residents per residence = sum of the "Population" attribute of all supplied needs
- workforce supply = residents * PopulationToWorkforceFactor of the population level
"""

from __future__ import annotations

import copy
import math
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

from paxplanner.model import city_status as cs
from paxplanner.model.gamedata import MONEY, Factory, GameData
from paxplanner.model.passive_trade import trade_rates
from paxplanner.model.project import SURPLUS, FactorySettings, IslandPlan, ItemSlot, PassiveTrade, Plan

EPS = 1e-9


# ---------------------------------------------------------------------- boosts


@dataclass
class AppliedBuff:
    buff: int
    scale: float
    source: str  # "tech", "patron", "item", "heroic", "festival", "aqueduct", "silo", "manual", ...
    source_guid: int | None = None


@dataclass
class Boost:
    productivity: float = 0.0
    base: float = 0.0
    productivity_multiplier: float = 1.0  # percental productivity buffs (e.g. Ashfall -75 % -> x0.25)
    extra_same: float = 0.0  # additional output of the produced good per regular output
    extra_other: dict[int, float] = field(default_factory=dict)  # product -> additional units per regular output
    replace_inputs: dict[int, int | None] = field(default_factory=dict)
    input_amount: float = 0.0
    fuel_duration: float = 0.0
    workforce_factor: float = 0.0
    money_factor: float = 0.0
    replace_workforce: int | None = None
    needed_area: float = 0.0
    module_limit: float = 0.0
    added_fertility: list[int] = field(default_factory=list)
    applied: list[AppliedBuff] = field(default_factory=list)
    fertility: float = 1.0  # share of the needed fertility the building has on its island (multiplies productivity)

    @property
    def factor(self) -> float:
        total = (100.0 + self.base) * (100.0 + self.productivity) / 10000.0 * self.productivity_multiplier * self.fertility
        return max(0.01, total)

    @property
    def percent(self) -> float:
        return self.factor * 100.0


@dataclass
class ResidenceBoost:
    consumption: float = 0.0
    good_consumption: dict[int, float] = field(default_factory=dict)
    additional_needs: dict[int, float] = field(default_factory=dict)  # need -> share of the residences that have it
    residents_per_house: float = 0.0
    workforce: float = 0.0  # % more workforce from the residents (villa specialists)
    # residents also provide their full workforce as these types: workforce -> share of the residences reached
    additional_workforces: dict[int, float] = field(default_factory=dict)
    attributes: dict[str, float] = field(default_factory=dict)  # per residence
    attributes_percent: dict[str, float] = field(default_factory=dict)  # % of the residence's totals (Decimus)
    need_attributes: list[tuple[set[int], dict[str, float]]] = field(default_factory=list)  # (supplied goods, per residence)
    applied: list[AppliedBuff] = field(default_factory=list)


@dataclass
class EffectSource:
    """A set of buffs reaching some targets, e.g. one tech effect or one placed item."""

    buffs: list[int]
    targets: set[int]
    scale: float
    source: str
    guid: int | None


def blocked_buffs(data: Any, buff: int) -> list[int]:
    """The buffs this buff switches off on the same building (``Buff.BlocksOtherBuffs``: since game 3.0.1 a larger
    Aegyptus granary blocks the smaller ones' buffs, so granaries in range no longer stack)."""
    entries = (((data.buffs.get(buff) or {}).get("properties") or {}).get("Buff") or {}).get("BlocksOtherBuffs") or []
    return [int(e["BlockedBuff"]) for e in entries if isinstance(e, dict) and e.get("BlockedBuff")]


def apply_blocks(data: Any, sources: list[EffectSource]) -> list[EffectSource]:
    """Sources with their blocked buffs counted only for the buildings the blocking buff does not reach: a blocked
    buff's scale shrinks by the scales of the sources that block it (a large granary reaching half of the farms leaves
    the medium granary's buff for the other half)."""
    blockers: dict[int, float] = defaultdict(float)
    for source in sources:
        for buff in set(source.buffs):
            for blocked in blocked_buffs(data, buff):
                blockers[blocked] += source.scale
    if not blockers:
        return sources
    result: list[EffectSource] = []
    for source in sources:
        hit = [b for b in source.buffs if b in blockers]
        if not hit:
            result.append(source)
            continue
        kept = [b for b in source.buffs if b not in blockers]
        if kept:
            result.append(replace(source, buffs=kept))
        for buff in hit:
            scale = max(0.0, source.scale - min(blockers[buff], 1.0))
            if scale > 0:
                result.append(replace(source, buffs=[buff], scale=scale))
    return result


# ---------------------------------------------------------------------- results


@dataclass
class FixedProducer:
    """A fixed number of buildings of one type (``IslandPlan.fixed_producers``), running at full output: they supply
    their good first, the line's own producer or its imports cover the rest."""

    factory: Factory
    buildings: int
    output: float  # t/min of the good
    boost: Boost
    workforce: int | None = None
    workforce_amount: float = 0.0
    money: float = 0.0


@dataclass
class ProductionLine:
    product: int
    factory: Factory | None
    amount: float  # t/min required
    # the island lacks the fertility of the building (and nothing grants it): it cannot be produced there
    no_fertility: bool = field(default=False, kw_only=True)
    buildings: float = 0.0
    boost: Boost | None = None
    workforce: int | None = None
    workforce_amount: float = 0.0  # total for all buildings
    money: float = 0.0
    inputs: dict[int, float] = field(default_factory=dict)
    consumers: dict[str, float] = field(default_factory=dict)  # "need:<level>" / "factory:<guid>" / "extra" / "island:<id>" -> t/min
    imported: bool = False
    passive: float = 0.0  # t/min of the demand a trade budget sent from the Trade page covers
    passive_cost: float = 0.0  # coins per minute the trader is paid for that
    byproduct: float = 0.0  # t/min produced as additional output elsewhere
    byproduct_from: dict[int, float] = field(default_factory=dict)  # factory GUID -> t/min of that by-product
    deposit: bool = False  # island resource (e.g. obsidian): only the demand is shown, nothing to produce or import
    deposit_rate: float = math.inf  # t/min the island's deposit can deliver on average (refilled by each eruption)
    shortfall: float = 0.0  # demand the island's by-product / deposit cannot cover
    fixed: list[FixedProducer] = field(default_factory=list)  # other producer types with a fixed number of buildings

    @property
    def fixed_output(self) -> float:
        return sum(f.output for f in self.fixed)

    @property
    def surplus(self) -> float:
        """t/min the fixed buildings make beyond the demand."""
        return max(0.0, self.fixed_output - max(0.0, self.amount - self.byproduct - self.passive)) if self.fixed else 0.0

    @property
    def covered(self) -> float:
        """t/min of the demand covered by by-products of other buildings (deposit goods: see ``shortfall``)."""
        return 0.0 if self.deposit else min(self.amount, self.byproduct)

    @property
    def net_amount(self) -> float:
        """t/min the line's own buildings (or imports) have to deliver, after by-products, trade budgets and the
        fixed buildings of other types."""
        return self.amount if self.deposit else max(0.0, self.amount - self.byproduct - self.passive - self.fixed_output)

    @property
    def buildings_ceil(self) -> int:
        return math.ceil(self.buildings - 1e-6) if self.buildings > EPS else 0


@dataclass
class LevelResult:
    level: int
    houses: int
    residents: float
    workforce: int | None
    workforce_supply: float
    needs: list[tuple[int, float]]  # (need guid, t/min) for consumed goods
    public_needs: list[int]
    attributes: dict[str, float] = field(default_factory=dict)  # all residences of the level (incl. city status)
    # inhabitants of production and public buildings of this tier (Population from public buildings in range, splendour,
    # ...): they count as residents and workforce but consume nothing (consumption scales with the houses only)
    building_residents: float = 0.0
    # residents per residence: "goods" (consumed needs), "public" (public services incl. their area effects),
    # "effects" (items, patron, splendour, research, ...)
    per_house: dict[str, float] = field(default_factory=dict)
    # attributes the residences of the level gain per supplied need: need product -> attribute -> total
    need_attributes: dict[int, dict[str, float]] = field(default_factory=dict)
    workforce_bonus: float = 0.0  # % more workforce from the residences' residents (items)
    # the residences' workforce is provided a second time as these types (e.g. Liberti also as Plebeians): type -> share
    additional_workforces: dict[int, float] = field(default_factory=dict)


@dataclass
class IslandResult:
    island: IslandPlan | None
    region: str | None
    levels: list[LevelResult]
    lines: dict[int, ProductionLine]
    workforce_demand: dict[int, float]
    workforce_supply: dict[int, float]
    money: float
    imports: dict[int, float]
    attributes: dict[str, float] = field(default_factory=dict)
    city_status: dict[str, Any] | None = None
    next_city_status: dict[str, Any] | None = None
    status_population: float = 0.0
    romanization: float = 0.0  # share 0..1 that blends the city status sets (entered or estimated)
    trade_cost: float = 0.0  # coins per minute paid for the passive trade the island uses
    # island-wide attributes of empire effects on every island of the region (restored Pyramid: Belief), included in
    # ``attributes``: effect GUID -> attribute -> value
    area_attributes: dict[int, dict[str, float]] = field(default_factory=dict)

    @property
    def income(self) -> float:
        """Income from the Money attribute of all supplied needs (and city status / buffs)."""
        return self.attributes.get("Money", 0.0)

    @property
    def residents(self) -> float:
        return sum(lvl.residents for lvl in self.levels)


# ---------------------------------------------------------------------- engine


def _default_preset(data: GameData) -> dict[str, Any] | None:
    """The in-game "NORMAL" difficulty preset (level id "Easy"), remembered on the game data (it does not change)."""
    cache = data.engine_cache
    if "defaultPreset" not in cache:
        cache["defaultPreset"] = next((p for p in data.difficulty["presets"] if p["level"] == "Easy"), None)
    return cache["defaultPreset"]


def active_wonder_patrons(
    data: GameData, islands: list[IslandPlan], override: tuple[IslandPlan, int | None, float] | None = None
) -> list[int]:
    """Patrons whose wonder is unlocked: the devotion of all islands worshipping them, summed, reaches the wonder
    threshold (three islands of 1500 unlock it as one of 4500 does). ``override`` = (island, patron, devotion): values
    edited for one island and not saved yet."""
    threshold = data.religion_balancing.get("wonderThreshold", 4000)
    totals: dict[int, float] = {}
    for island in islands:
        patron, devotion = (
            (override[1], override[2]) if override is not None and override[0] is island else (island.patron, island.devotion)
        )
        if patron in data.patrons:
            totals[patron] = totals.get(patron, 0.0) + devotion
    if override is not None and override[1] in data.patrons and not any(i is override[0] for i in islands):
        totals[override[1]] = totals.get(override[1], 0.0) + override[2]  # an island not in the plan yet
    return [patron for patron, total in totals.items() if total >= threshold]


class Engine:
    def __init__(self, data: GameData, plan: Plan, round_buildings: bool = True, foreign_producers: bool = False):
        self.data = data
        self.plan = plan
        self.round_buildings = round_buildings
        # buildings of other regions cannot be built on an island (no Albion bakery in Latium): a producer choice of
        # another region is ignored unless allowed (Workshop comparisons of chains, e.g. the Egyptian mine)
        self.foreign_producers = foreign_producers
        self._most_productive: dict[tuple[str, int], int] = {}  # (island id, product) -> the default producer
        # assume the public buildings of an island reach all of its buildings (attribute buffs in street range)
        # needs of wonders (Amphitheatre, Hippodrome) reach the whole island, other public buildings only their range
        self.wonder_needs: set[int] = {
            need
            for service in data.infrastructure.get("publicServices", [])
            if service["guid"] in data.wonders
            for need in service.get("providedNeeds") or []
        }
        self.public_building_of_need: dict[int, int] = {
            need: service["guid"]
            for service in data.infrastructure.get("publicServices", [])
            for need in service.get("providedNeeds") or []
        }
        self._silo_by_guid = {m["guid"]: m for m in data.silo_modules}
        self._obtainable_unlocks = {u["guid"] for c in data.seasons for u in c.get("unlocks", []) if u.get("obtainable")}
        # (receiver id, product, supplier) -> t/min a SURPLUS supplier gives, shared out by the last ``solve``
        self.surplus_caps: dict[tuple[str, int, str], float] = {}
        # island_sources per (island object, cycles), only while ``solve`` runs (the plan does not change meanwhile);
        # the island is kept in the value so that its id() stays unique
        self._sources_cache: dict[tuple[int, bool], tuple[IslandPlan, list[EffectSource]]] | None = None

    # ------------------------------------------------------------------ difficulty

    def difficulty_choice(self, category: str) -> str | None:
        if category in self.plan.difficulty:
            return self.plan.difficulty[category]
        # Default: the in-game "NORMAL" preset (difficulty level id "Easy").
        default = _default_preset(self.data)
        return default["choices"].get(category) if default else None

    def difficulty_values(self, category: str) -> dict[str, Any]:
        choice = self.difficulty_choice(category)
        option = self.data.option(category, choice) if choice else None
        return option["values"] if option else {}

    @property
    def consumption_factor(self) -> float:
        return float(self.difficulty_values("NeedConsumption").get("ConsumptionFactor", 1.0) or 1.0)

    def maintenance_percent(self, product: int) -> float:
        choice = self.difficulty_choice("Maintenance")
        tables = self.data.engine_cache.setdefault("maintenance", {})
        table = tables.get(choice)
        if table is None:
            table = {}
            for entry in reversed(self.difficulty_values("Maintenance").get("Products", [])):
                table[entry.get("Product")] = float(entry.get("MaintenancePercentage", 100.0))  # the first entry wins
            tables[choice] = table
        return table.get(product, 100.0)

    # ------------------------------------------------------------------ effect sources

    def _effect(self, guid: int) -> dict[str, Any] | None:
        return self.data.effects.get(guid)

    def _from_effect(self, guid: int, scale: float, source: str) -> EffectSource | None:
        effect = self._effect(guid)
        if not effect:
            return None
        return EffectSource(effect["buffs"], set(effect["targets"]), scale, source, guid)

    def item_sources(self, slot: ItemSlot, source: str = "item") -> list[EffectSource]:
        item = self.data.items.get(slot.item)
        if not item:
            return []
        result: list[EffectSource] = []
        effect = item["effect"]
        buffs = effect["buffs"]
        if slot.boosted and item.get("boost") and item["boost"]["buffs"]:
            buffs = item["boost"]["buffs"]
        if buffs:
            result.append(EffectSource(buffs, set(effect["targets"]), 1.0, source, item["guid"]))
        heroic = item.get("heroicEffect")
        if heroic and heroic["buffs"]:
            result.append(EffectSource(heroic["buffs"], set(heroic["targets"]), 1.0, "heroic", item["guid"]))
        return result

    def volcano_phase_weights(self, config: dict[str, Any]) -> dict[int, float]:
        """Share of time per volcano phase: the selected phase only, or the average over the eruption cycle."""
        settings = self.plan.volcano
        phases = config["phases"]
        if settings.phase is not None and any(p["guid"] == settings.phase for p in phases):
            return {settings.phase: 1.0}
        durations = {p["guid"]: max(0.0, settings.durations.get(p["guid"], self.default_phase_minutes(p, phases))) for p in phases}
        total = sum(durations.values())
        return {guid: minutes / total for guid, minutes in durations.items()} if total > 0 else {}

    @staticmethod
    def default_phase_minutes(phase: dict[str, Any], phases: list[dict[str, Any]]) -> float:
        """Base duration plus the average added time (the player can stretch phases). Bloom also gets the average
        added time the phases before it carry over."""
        minutes = phase["duration"] + Engine.average_added_minutes(phase)
        return minutes + Engine.carried_minutes(phases) if phase.get("addsOvertime") else minutes

    @staticmethod
    def average_added_minutes(phase: dict[str, Any]) -> float:
        return (phase.get("minAdded", 0.0) + phase.get("maxAdded", 0.0)) / 2.0

    @staticmethod
    def carried_minutes(phases: list[dict[str, Any]]) -> float:
        """Average added time of the phases that pass theirs on to a later phase."""
        return sum(Engine.average_added_minutes(p) for p in phases if p.get("keepsOvertime"))

    def volcano_phases(self, region: str | None) -> list[tuple[float, list[EffectSource]]]:
        """(share of time, effects) per volcano phase in the volcano's region. Unlockable effects (obsidian, Fertile
        Soil) count only when ticked and scale with the Volcanic Soil level."""
        settings = self.plan.volcano
        if not settings.enabled:
            return []
        result: list[tuple[float, list[EffectSource]]] = []
        for config in self.data.volcanoes:
            if config["region"] != region:
                continue
            weights = self.volcano_phase_weights(config)
            for phase in config["phases"]:
                weight = weights.get(phase["guid"], 0.0)
                if weight <= 0:
                    continue
                sources: list[EffectSource] = []
                for effect in phase["effects"]:
                    unlockable = self.data.volcano_effects.get(effect)
                    scale = 1.0
                    if unlockable:
                        if effect not in settings.effects:
                            continue
                        level = min(max(1, settings.level), unlockable["maxLevelWithTech"])
                        scale = 1.0 + (level - 1) * unlockable["overdriveScale"]
                    src = self._from_effect(effect, scale, "volcano")
                    if src:
                        sources.append(src)
                result.append((weight, sources))
        return result

    def season_weights(self, config: dict[str, Any]) -> dict[int, float]:
        """Share of time per season: the selected season only, or the average over the year."""
        settings = self.plan.seasons
        seasons = config["seasons"]
        if settings.phase is not None and any(s["guid"] == settings.phase for s in seasons):
            return {settings.phase: 1.0}
        durations = {s["guid"]: max(0.0, s["duration"]) for s in seasons}
        total = sum(durations.values())
        return {guid: minutes / total for guid, minutes in durations.items()} if total > 0 else {}

    def season_phases(self, region: str | None) -> list[tuple[float, list[EffectSource]]]:
        """(share of time, effects) per season of the region (Aegyptus: harvest and flood season)."""
        settings = self.plan.seasons
        if not settings.enabled:
            return []
        result: list[tuple[float, list[EffectSource]]] = []
        for config in self.data.seasons:
            if config["region"] != region:
                continue
            weights = self.season_weights(config)
            for season in config["seasons"]:
                weight = weights.get(season["guid"], 0.0)
                if weight <= 0:
                    continue
                unlocked = season.get("scaleUnlock") in settings.unlocks and season.get("scaleUnlock") in self._obtainable_unlocks
                sources: list[EffectSource] = []
                for entry in season["effects"]:
                    src = self._from_effect(entry["effect"], entry["scale"] if unlocked else 1.0, "season")
                    if src:
                        sources.append(src)
                result.append((weight, sources))
        return result

    def cycle_phases(self, region: str | None) -> list[tuple[float, list[EffectSource]]]:
        """All combinations of the region's cyclic phases (volcano, seasons) with their share of time."""
        combined: list[tuple[float, list[EffectSource]]] = [(1.0, [])]
        for phases in (self.volcano_phases(region), self.season_phases(region)):
            if phases:
                combined = [(w1 * w2, [*s1, *s2]) for w1, s1 in combined for w2, s2 in phases]
        return combined if len(combined) > 1 or combined[0][1] else []

    @staticmethod
    def weighted_sources(phases: list[tuple[float, list[EffectSource]]]) -> list[EffectSource]:
        """Cyclic effects weighted with the time they are active (exact for linear effects like attributes)."""
        merged: dict[tuple[int | None, float], EffectSource] = {}
        for weight, sources in phases:
            for source in sources:
                key = (source.guid, source.scale)
                if key in merged:
                    merged[key].scale += weight * source.scale
                else:
                    merged[key] = replace(source, scale=weight * source.scale)
        return list(merged.values())

    def volcano_sources(self, region: str | None) -> list[EffectSource]:
        return self.weighted_sources(self.volcano_phases(region))

    def season_sources(self, region: str | None) -> list[EffectSource]:
        return self.weighted_sources(self.season_phases(region))

    def wonder_sources(self, island: IslandPlan) -> list[EffectSource]:
        """Splendour rank effects of the island's wonders. Effects for buildings in range are weighted with the
        share of buildings in range; bonuses for residences supplied with the wonder's service apply fully."""
        sources: list[EffectSource] = []
        for guid, settings in island.wonders.items():
            wonder = self.data.wonders.get(guid)
            if not wonder or settings.rank <= 0:
                continue
            reached = wonder["ranks"][: min(settings.rank, len(wonder["ranks"]))]
            coverage = max(0.0, min(100.0, settings.coverage)) / 100.0
            # the rank's own effects replace the lower ones (they grow per rank); the extra rewards of every reached
            # rank stay (Bread for Liberti from rank IV is still there at rank X)
            for effect in [*reached[-1]["effects"], *(r.get("additionalEffect") for r in reached)]:
                data = self._effect(effect) if effect else None
                if not data:
                    continue
                calcs = [(self.data.buffs.get(b) or {}).get("calc") or {} for b in data["buffs"]]
                supplied_only = all(set(c) <= {"needAttributes"} for c in calcs if c)
                src = self._from_effect(effect, 1.0 if supplied_only else coverage, "wonder")
                if src:
                    src.guid = guid
                    sources.append(src)
        return sources

    @staticmethod
    def patron_scale(milestones: list[dict[str, float]], devotion: float) -> float:
        """Buff multiplier of a patron's local effect: the BuffScaling of the highest reached milestone.

        Patron buffs are defined per scaling point (e.g. +1 % productivity), BuffScaling 50 -> +50 %.
        """
        scale = 0.0
        for milestone in milestones:
            if devotion >= milestone["devotion"]:
                scale = float(milestone["buffScaling"])
        return scale

    def active_wonder_patrons(self) -> list[int]:
        """Patrons whose wonder is unlocked (see ``active_wonder_patrons``)."""
        return active_wonder_patrons(self.data, self.plan.islands)

    def patron_wonder_sources(self) -> list[EffectSource]:
        """Wonders (e.g. Ceres: Vervactor's plough, Cernunnos: Arboreal Rhizome) work on every island of the empire."""
        sources: list[EffectSource] = []
        for patron in self.active_wonder_patrons():
            wonder = self.data.patrons[patron].get("wonder")
            src = self._from_effect(wonder, 1.0, "patron") if wonder else None
            if src:
                src.guid = patron
                sources.append(src)
        return sources

    def island_sources(self, island: IslandPlan | None, cycles: bool = True) -> list[EffectSource]:
        """Effects reaching (potentially) every building of an island. ``cycles``: include the volcano phases and
        seasons weighted with their share of time (production buildings evaluate them phase by phase instead)."""
        cache = self._sources_cache
        if cache is not None and island is not None:
            cached = cache.get((id(island), cycles))
            if cached is None:
                cached = cache[(id(island), cycles)] = (island, self._island_sources(island, cycles))
            return list(cached[1])
        return self._island_sources(island, cycles)

    def _island_sources(self, island: IslandPlan | None, cycles: bool) -> list[EffectSource]:
        sources: list[EffectSource] = []
        for tech in self.plan.techs:
            tech_data = self.data.techs.get(tech) or {}
            # repeatable discoveries stack once per completed research
            times = max(1, self.plan.tech_counts.get(tech, 1)) if tech_data.get("repeatable") else 1
            for effect in tech_data.get("relevantEffects", []):
                src = self._from_effect(effect, float(times), "tech")
                if src:
                    src.guid = tech
                    sources.append(src)
        if self.plan.dominant_patron in self.data.patrons:
            for entry in self.data.patrons[self.plan.dominant_patron]["dominantEffects"]:
                src = self._from_effect(entry["effect"], 1.0, "patron")
                if src:
                    sources.append(src)
        for effect in self.plan.global_effects:
            src = self._from_effect(effect, 1.0, "global")
            if src:
                sources.append(src)
        sources.extend(self.patron_wonder_sources())
        if island is None:
            return sources
        if cycles:
            sources.extend(self.weighted_sources(self.cycle_phases(self.data.session_region(island.session))))
        sources.extend(self.wonder_sources(island))
        if island.patron in self.data.patrons:
            patron = self.data.patrons[island.patron]
            for entry in patron["localEffects"]:
                scale = self.patron_scale(entry["milestones"], island.devotion)
                src = self._from_effect(entry["effect"], scale, "patron") if scale > 0 else None
                if src:
                    sources.append(src)
        for effect in island.island_effects:
            effect_data = self._effect(effect)
            source = "festival" if effect_data and any(s["type"] == "festival" for s in effect_data["sources"]) else "island"
            src = self._from_effect(effect, 1.0, source)
            if src:
                sources.append(src)
        for slot in island.island_items:
            sources.extend(self.item_sources(slot))
        # villa / officium items: their radius reaches only part of the residences (per tier: residence_boost)
        for slot in island.residence_items:
            for src in self.item_sources(slot, "villa"):
                if src.source != "heroic":
                    src.scale *= self.item_share(island, slot.item, None)
                sources.append(src)
        # Heroic (island-wide) effects of items placed for single factories reach the whole island.
        for settings in island.factories.values():
            for slot in settings.items:
                sources.extend(s for s in self.item_sources(slot) if s.source == "heroic")
        return sources

    def factory_sources(
        self, island: IslandPlan | None, factory: Factory, settings: FactorySettings | None, cycles: bool = True
    ) -> list[EffectSource]:
        sources = [s for s in self.island_sources(island, cycles) if factory.guid in s.targets]
        if settings is None:
            return apply_blocks(self.data, sources)
        # each scaled with the share of the factory's buildings it reaches (measured by a savegame import)
        for slot in settings.items:
            share = settings.share(f"item:{slot.item}")
            sources.extend(
                replace(s, scale=s.scale * share) for s in self.item_sources(slot) if s.source != "heroic" and factory.guid in s.targets
            )
        aqueduct = factory.raw.get("aqueduct")
        if settings.aqueduct and aqueduct:
            sources.append(EffectSource(aqueduct["buffs"], {factory.guid}, settings.share("aqueduct"), "aqueduct", None))
        silo = self.silo_for(factory)
        if settings.silo and silo and self.unlocked(silo["guid"]):
            sources.append(EffectSource(silo["functionalBuffs"], {factory.guid}, settings.share("silo"), "silo", silo["guid"]))
        available = self.available_area_boosts(island) if island is not None else set()
        for effect in settings.effects:
            area = effect in self.data.area_boosts
            if area and effect not in available:
                continue  # its source (e.g. Hippodrome splendour X) is not active on this island
            src = self._from_effect(effect, settings.share(f"effect:{effect}"), "area" if area else "other")
            if src:
                src.targets.add(factory.guid)
                sources.append(src)
        # granaries and other buildings with a radius the factory's buildings are in range of
        for effect in settings.building_effects:
            boost = self.data.building_boosts.get(effect)
            if boost and factory.guid in boost["effect"]["targets"]:
                share = settings.share(f"building:{effect}")
                sources.append(EffectSource(boost["effect"]["buffs"], {factory.guid}, share, "area", boost["emitters"][0]))
        return apply_blocks(self.data, sources)

    def available_area_boosts(self, island: IslandPlan) -> set[int]:
        """Area effects whose granting buff is active on the island (a building in range can get them)."""
        active = {buff for source in self.island_sources(island) for buff in source.buffs}
        return {guid for guid, area in self.data.area_boosts.items() if area["grantedBy"] in active}

    def silo_for(self, factory: Factory) -> dict[str, Any] | None:
        return self._silo_by_guid.get(factory.raw.get("additionalModule") or -1)

    def unlocked(self, asset: int) -> bool:
        """Modules a patron wonder unlocks (Epona: silos, Sobek: the dovecote) only work once the wonder is reached."""
        patron = self.data.wonder_unlocks.get(asset)
        return patron is None or patron in self.active_wonder_patrons()

    # ------------------------------------------------------------------ boost evaluation

    def boost(self, island: IslandPlan | None, factory: Factory, settings: FactorySettings | None = None) -> Boost:
        """Productivity, extra goods, ... of a factory. Cyclic effects (volcano phases, seasons) are evaluated per
        phase and the output is averaged over time: additive and multiplicative effects of different phases do not
        combine (e.g. double output in the harvest season, x0.25 in the flood season -> 0.6 * 2 + 0.4 * 0.25)."""
        if settings is None and island is not None:
            settings = island.factories.get(factory.guid)
        base = self.factory_sources(island, factory, settings, cycles=False)
        phases = self.cycle_phases(self.data.session_region(island.session)) if island is not None else []
        phase_sources = [(w, [s for s in sources if factory.guid in s.targets]) for w, sources in phases]
        if not any(sources for _, sources in phase_sources):
            result = self._evaluate(factory, base, settings)
        else:
            result = self._average(
                [(w, self._evaluate(factory, [*base, *sources], settings)) for w, sources in phase_sources],
                self._evaluate(factory, base, settings),
            )
        result.fertility = self.fertility_factor(island, factory, base)
        return result

    def fertility_factor(self, island: IslandPlan | None, factory: Factory, sources: list[EffectSource]) -> float:
        """Share of the needed fertility: 100 % if the island has it, else what discoveries, effects and items
        grant to the building (e.g. a specialist: Barley fertility 75 % -> productivity x0.75; 0 % -> no production).
        Fertilities the island's region never has (grapes in Albion) count as missing on every island there."""
        needed = factory.raw.get("neededFertility")
        if island is None or not needed:
            return 1.0
        if needed not in island.missing_fertilities and self.data.natural_fertility(needed, self.data.session_region(island.session)):
            return 1.0
        percent = 0.0
        for source in sources:
            for guid in source.buffs:
                calc = (self.data.buffs.get(guid) or {}).get("calc") or {}
                if calc.get("addedFertility") == needed:
                    percent += source.scale * float(calc.get("fertilityPercent") or 100.0)
                if calc.get("areaFertility") == needed:
                    percent += source.scale * float(calc.get("areaFertilityPercent") or 100.0)
        return max(0.0, min(1.0, percent / 100.0))

    @staticmethod
    def _average(boosts: list[tuple[float, Boost]], base: Boost) -> Boost:
        """Time-weighted average of the phase boosts with the same total output."""
        total = sum(w for w, _ in boosts) or 1.0
        boosts = [(w / total, b) for w, b in boosts]
        result = Boost()
        factor = sum(w * b.factor for w, b in boosts)
        for name in (
            "productivity",
            "base",
            "input_amount",
            "fuel_duration",
            "workforce_factor",
            "money_factor",
            "needed_area",
            "module_limit",
        ):
            setattr(result, name, sum(w * getattr(b, name) for w, b in boosts))
        additive = (100.0 + result.base) * (100.0 + result.productivity) / 10000.0
        result.productivity_multiplier = factor / additive if additive > 0 else 1.0
        if factor > 0:
            result.extra_same = sum(w * b.factor * (1.0 + b.extra_same) for w, b in boosts) / factor - 1.0
            for _, b in boosts:
                for product in b.extra_other:
                    result.extra_other[product] = sum(w * x.factor * x.extra_other.get(product, 0.0) for w, x in boosts) / factor
        for _, b in boosts:
            result.replace_inputs.update(b.replace_inputs)
            result.replace_workforce = result.replace_workforce or b.replace_workforce
            result.added_fertility.extend(f for f in b.added_fertility if f not in result.added_fertility)
        # effects of every phase once, cyclic ones with their share of time
        result.applied = list(base.applied)
        known = {(a.buff, a.source, a.source_guid) for a in base.applied}
        cyclic: dict[tuple[int, str, int | None], float] = {}
        for w, b in boosts:
            for applied in b.applied:
                key = (applied.buff, applied.source, applied.source_guid)
                if key not in known:
                    cyclic[key] = cyclic.get(key, 0.0) + w * applied.scale  # one entry per effect over all phases
        result.applied.extend(AppliedBuff(buff, scale, source, guid) for (buff, source, guid), scale in cyclic.items())
        return result

    def _evaluate(self, factory: Factory, sources: list[EffectSource], settings: FactorySettings | None) -> Boost:
        boost = Boost()
        seen_non_stackable: set[int] = set()
        for source in sources:
            for buff_guid in source.buffs:
                buff = self.data.buffs.get(buff_guid)
                if not buff or not buff["calc"]:
                    continue
                if not buff["stackable"]:
                    if buff_guid in seen_non_stackable:
                        continue
                    seen_non_stackable.add(buff_guid)
                self._apply_factory_buff(boost, factory, buff, source.scale)
                boost.applied.append(AppliedBuff(buff_guid, source.scale, source.source, source.guid))
        if settings and settings.manual_productivity:
            boost.productivity += settings.manual_productivity
            boost.applied.append(AppliedBuff(0, 1.0, "manual"))
        return boost

    @staticmethod
    def _apply_factory_buff(boost: Boost, factory: Factory, buff: dict[str, Any], scale: float) -> None:
        calc = buff["calc"]
        boost.productivity += scale * calc.get("productivity", 0.0)
        if calc.get("productivityFactor"):
            # scale < 1 = active part of the time (volcano phases): average multiplier
            boost.productivity_multiplier *= max(0.0, 1.0 + scale * calc["productivityFactor"] / 100.0)
        boost.module_limit += scale * calc.get("moduleLimitPercent", 0.0)
        # More field tiles allowed -> more productivity (the calculator models "Ceres: more fields" this way).
        boost.base += scale * calc.get("moduleLimitPercent", 0.0)
        boost.input_amount += scale * calc.get("inputAmount", 0.0)
        boost.fuel_duration += scale * calc.get("fuelDuration", 0.0)
        boost.workforce_factor += scale * calc.get("workforceMaintenanceFactor", 0.0)
        boost.money_factor += scale * calc.get("maintenanceFactor", 0.0)
        boost.needed_area += scale * calc.get("neededArea", 0.0)
        if calc.get("addedFertility"):
            boost.added_fertility.append(calc["addedFertility"])
        for extra in calc.get("additionalOutputs", []):
            per_output = scale * (extra.get("amount") or 1) / (extra.get("cycle") or 1)
            if extra.get("sameAsOutput") or extra.get("product") == factory.output:
                boost.extra_same += per_output
            elif extra.get("product"):
                boost.extra_other[extra["product"]] = boost.extra_other.get(extra["product"], 0.0) + per_output
        if scale > 0:
            for replacement in calc.get("replaceInputs", []):
                boost.replace_inputs[replacement["old"]] = replacement.get("new")
            replace = calc.get("replaceWorkforce")
            if replace and replace.get("old") == factory.workforce:
                boost.replace_workforce = replace.get("new")

    def available_residence_effects(self, island: IslandPlan | None) -> set[int]:
        """Area effects on residences the island can have: from buildings always, granted ones when their buff is active
        (also the regular effect of items placed for a production building: their radius reaches residences)."""
        active = {buff for source in self.island_sources(island) for buff in source.buffs}
        if island is not None:
            for settings in island.factories.values():
                for slot in settings.items:
                    active.update(buff for source in self.item_sources(slot) for buff in source.buffs)
        return {
            g
            for g, a in self.data.residence_area_effects.items()
            if a["grantedBy"] is None or a["grantedBy"] in active or active & set(a.get("granters") or ())
        }

    def residence_area_sources(self, island: IslandPlan | None, residence_guid: int) -> list[EffectSource]:
        """Area effects the player put in range of this tier's residences, scaled with the share in range."""
        if island is None:
            return []
        level = (self.data.residences.get(residence_guid) or {}).get("populationLevel")
        chosen = (island.residence_effects.get(level) if level is not None else None) or {}
        if not chosen:
            return []
        available = self.available_residence_effects(island)
        result: list[EffectSource] = []
        for guid, percent in chosen.items():
            area = self.data.residence_area_effects.get(guid)
            if area and guid in available and percent > 0:
                effect = area["effect"]
                result.append(EffectSource(effect["buffs"], set(effect["targets"]), min(percent, 100.0) / 100.0, "area", guid))
        return apply_blocks(self.data, result)

    def residence_boost(self, island: IslandPlan | None, residence_guid: int) -> ResidenceBoost:
        result = ResidenceBoost()
        level = (self.data.residences.get(residence_guid) or {}).get("populationLevel")
        for source in [*self.island_sources(island), *self.residence_area_sources(island, residence_guid)]:
            if residence_guid not in source.targets:
                continue
            if source.source == "villa":
                # the share of this tier's residences in the item's radius
                source = replace(source, scale=self.item_share(island, source.guid, level))
            for buff_guid in source.buffs:
                buff = self.data.buffs.get(buff_guid)
                if not buff or not buff["calc"]:
                    continue
                calc = buff["calc"]
                touched = False
                if calc.get("consumptionModifier"):
                    result.consumption += source.scale * calc["consumptionModifier"]
                    touched = True
                if calc.get("workforceModifier"):
                    result.workforce += source.scale * calc["workforceModifier"]
                    touched = True
                if calc.get("additionalWorkforces") and source.scale > 0:
                    for workforce in calc["additionalWorkforces"]:
                        share = result.additional_workforces.get(workforce, 0.0) + source.scale
                        result.additional_workforces[workforce] = min(1.0, share)
                    touched = True
                for entry in calc.get("goodConsumption", []):
                    product = entry.get("product")
                    if product:
                        result.good_consumption[product] = result.good_consumption.get(product, 0.0) + source.scale * entry["percent"]
                        touched = True
                if source.scale > 0 and calc.get("additionalNeeds"):
                    for need in calc["additionalNeeds"]:
                        result.additional_needs[need] = min(1.0, result.additional_needs.get(need, 0.0) + source.scale)
                    touched = True
                for attribute, value in calc.get("attributes", {}).items():
                    if attribute == "Population":
                        result.residents_per_house += source.scale * value
                    else:
                        result.attributes[attribute] = result.attributes.get(attribute, 0.0) + source.scale * value
                    touched = True
                for attribute, value in calc.get("attributesPercent", {}).items():
                    result.attributes_percent[attribute] = result.attributes_percent.get(attribute, 0.0) + source.scale * value
                    touched = True
                need_attributes = calc.get("needAttributes")
                if need_attributes and need_attributes.get("attributes"):
                    scaled = {k: v * source.scale for k, v in need_attributes["attributes"].items()}
                    result.need_attributes.append((set(need_attributes.get("products") or []), scaled))
                    touched = True
                if touched:
                    result.applied.append(AppliedBuff(buff_guid, source.scale, source.source, source.guid))
        return result

    # ------------------------------------------------------------------ helpers

    def house_consumption(self, island: IslandPlan | None, product: int, region: str | None) -> list[tuple[int, float, bool]]:
        """(population level, t/min per residence, only through a buff) for every residence of the region consuming
        ``product`` - incl. the difficulty factor and the consumption modifiers reaching the residence."""
        result: list[tuple[int, float, bool]] = []
        for level in self.data.levels.values():
            residence = self.data.residence_by_level.get(level["guid"])
            if not residence or (region is not None and region not in (level.get("regions") or [])):
                continue
            entries = [
                e
                for e in residence["needs"]
                if e["consumptionRate"]
                and (need := self.data.needs.get(e["need"]))
                and need.get("product") == product
                and not need["isPublicService"]
            ]
            if not entries:
                continue
            rboost = self.residence_boost(island, residence["guid"])
            modifier = max(0.0, 1.0 + (rboost.consumption + rboost.good_consumption.get(product, 0.0)) / 100.0)
            rate = sum(e["consumptionRate"] for e in entries) * self.consumption_factor * modifier
            if rate > 0:
                result.append((level["guid"], rate, all(e["onlyThroughBuff"] for e in entries)))
        return result

    def chosen_factory(self, island: IslandPlan | None, product: int, region: str | None) -> Factory | None:
        if island is not None and product in island.producers:
            choice = island.producers[product]
            if choice == 0:
                return None
            factory = self.data.factories.get(choice)
            if factory is not None and (self.foreign_producers or region is None or region in factory.regions):
                return factory
        producers = self.data.producers_for(product, region)
        if region is not None:
            # Goods of other regions are imported unless the player picks a producer explicitly.
            regional = [f for f in producers if region in f.regions]
            if island is not None and len(regional) > 1:
                return self.most_productive(island, product, regional)
            return regional[0] if regional else None
        return producers[0] if producers else None

    def most_productive(self, island: IslandPlan, product: int, candidates: list[Factory]) -> Factory:
        """The type that makes the most of the good per building on the island (with its productivity and extra
        output), among the types it can build: in the build menu or a floodplain variant, with the fertility it needs.
        Ties keep the data order (e.g. the Charcoal Kiln before the Coal Mine)."""
        key = (island.id, product)
        if key not in self._most_productive:
            best, rate = candidates[0], -1.0
            for factory in candidates:
                if not factory.in_build_menu and factory.guid not in self.data.floodplain_factories:
                    continue
                boost = self.boost(island, factory)
                if boost.fertility <= 0.0:
                    continue
                output = factory.per_minute * boost.factor * (1.0 + boost.extra_same)
                if output > rate + 1e-9:
                    best, rate = factory, output
            self._most_productive[key] = best.guid
        return self.data.factories[self._most_productive[key]]

    def material_factory(self, island: IslandPlan, product: int, region: str | None) -> Factory | None:
        """What makes a building material here: the chosen producer, else the region's (when it is set to be imported)."""
        chosen = self.chosen_factory(island, product, region)
        if chosen is not None:
            return chosen
        return next((f for f in self.data.producers_for(product, region) if region is None or region in f.regions), None)

    def material_rate(self, island: IslandPlan, product: int, region: str | None) -> float:
        """t/min one end building of a material makes on the island, with the productivity set for it."""
        factory = self.material_factory(island, product, region)
        if factory is None or factory.per_minute <= 0:
            return 0.0
        boost = self.boost(island, factory)
        return factory.per_minute * boost.factor * (1.0 + boost.extra_same)

    def factory_inputs(self, factory: Factory, boost: Boost) -> list[tuple[int, float]]:
        inputs: list[tuple[int, float]] = []
        for product, amount in factory.inputs:
            replaced = boost.replace_inputs.get(product, product) if product in boost.replace_inputs else product
            if replaced:
                inputs.append((replaced, amount * (1.0 + boost.input_amount / 100.0)))
        return inputs

    def fuel_per_building(self, factory: Factory, boost: Boost) -> float:
        """t/min of fuel one working building burns: one unit lasts the burn time (game data: 120 s, longer with fuel
        duration buffs), whatever the building's cycle time and productivity. Measured in game (2026-10-12) with Better
        Bellows +20 % and Gobannus-Model Bellows +30 %: the building shows a 3 min (180 s) burn cycle, a Tessera Works
        (120 s cycle) burns a little more than 0.3 t/min, a 90 s building also shows 3 min, also at 1000 % productivity
        -> 60 / (120 x 1.5) = 0.33 t/min for both (cycle time / burn time would give 0.67 and 0.5)."""
        fuel = self.data.fuel
        if not fuel or not fuel.get("duration"):
            return 0.0
        return 60.0 / (fuel["duration"] * (1.0 + boost.fuel_duration / 100.0))

    def workforce_per_building(self, factory: Factory, boost: Boost) -> tuple[int | None, float]:
        workforce = boost.replace_workforce or factory.workforce
        if workforce is None:
            return None, 0.0
        amount = factory.workforce_amount * (1.0 + boost.workforce_factor / 100.0) * self.maintenance_percent(workforce) / 100.0
        return workforce, max(0.0, amount)

    def money_per_building(self, factory: Factory, boost: Boost) -> float:
        # reductions beyond -100 % do not turn the maintenance into income
        return max(0.0, factory.money * (1.0 + boost.money_factor / 100.0) * self.maintenance_percent(MONEY) / 100.0)

    # ------------------------------------------------------------------ island solving

    def solve_island(self, island: IslandPlan, extra: dict[int, dict[str, float]] | None = None) -> IslandResult:
        region = self.data.session_region(island.session)
        base: dict[int, float] = defaultdict(float)
        consumers: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        levels: list[LevelResult] = []

        for level_guid, houses in island.residences.items():
            level = self.data.levels.get(level_guid)
            residence = self.data.residence_by_level.get(level_guid)
            if not level or not residence or houses <= 0:
                continue
            rboost = self.residence_boost(island, residence["guid"])
            disabled = set(island.disabled_needs.get(level_guid, []))
            residents_per_house = rboost.residents_per_house
            breakdown = {"goods": 0.0, "public": 0.0, "effects": rboost.residents_per_house}
            need_attributes: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
            per_house: dict[str, float] = dict(rboost.attributes)
            supplied_products: set[int] = set()
            consumed: list[tuple[int, float]] = []
            public: list[int] = []
            for entry in residence["needs"]:
                need = self.data.needs.get(entry["need"])
                if not need or need["guid"] in disabled:
                    continue
                # needs added by buffs (e.g. Bread for Liberti near a splendid Amphitheatre) for part of the houses
                share = rboost.additional_needs.get(need["guid"], 0.0) if entry["onlyThroughBuff"] else 1.0
                if need["isPublicService"]:
                    share *= self.public_need_share(island, level_guid, need["guid"])
                if share <= 0:
                    continue
                residents_per_house += share * need.get("residents", 0.0)
                breakdown["public" if need["isPublicService"] else "goods"] += share * need.get("residents", 0.0)
                for attribute, value in need.get("attributes", {}).items():
                    need_attributes[need["product"]][attribute] += share * value * houses
                    if attribute != "Population":
                        per_house[attribute] = per_house.get(attribute, 0.0) + share * value
                supplied_products.add(need["product"])
                if need["isPublicService"] or not entry["consumptionRate"]:
                    public.append(need["guid"])
                    continue
                product = need["product"]
                modifier = rboost.consumption + rboost.good_consumption.get(product, 0.0)
                amount = share * houses * entry["consumptionRate"] * self.consumption_factor * max(0.0, 1.0 + modifier / 100.0)
                base[product] += amount
                consumers[product][f"need:{level_guid}"] += amount
                consumed.append((need["guid"], amount))
            for products, attributes in rboost.need_attributes:
                if products & supplied_products:
                    for attribute, value in attributes.items():
                        need_attributes[min(products & supplied_products)][attribute] += value * houses
                        if attribute == "Population":
                            residents_per_house += value
                            breakdown["effects"] += value
                        else:
                            per_house[attribute] = per_house.get(attribute, 0.0) + value
            # percentages of the residence's totals (Decimus: Population +10 %, rival specialists: Health +25 %, ...)
            for attribute, percent in rboost.attributes_percent.items():
                if attribute == "Population":
                    added = residents_per_house * percent / 100.0
                    residents_per_house += added
                    breakdown["effects"] += added
                elif attribute in per_house:
                    per_house[attribute] *= 1.0 + percent / 100.0
            residents = houses * residents_per_house
            per_house["Population"] = residents_per_house
            levels.append(
                LevelResult(
                    level=level_guid,
                    houses=houses,
                    residents=residents,
                    workforce=level.get("workforce"),
                    workforce_supply=residents * level.get("populationToWorkforceFactor", 0.0) * (1.0 + rboost.workforce / 100.0),
                    needs=consumed,
                    public_needs=public,
                    attributes={k: v * houses for k, v in per_house.items()},
                    per_house=breakdown,
                    need_attributes={p: dict(a) for p, a in need_attributes.items()},
                    workforce_bonus=rboost.workforce,
                    additional_workforces={w: v for w, v in rboost.additional_workforces.items() if w != level.get("workforce")},
                )
            )
        self._add_public_residents(island, region, levels)
        for product, amount in island.extra_demand.items():
            if amount > 0:
                base[product] += amount
                consumers[product]["extra"] += amount
        for product, destinations in island.exports.items():
            for participant, amount in destinations.items():
                if amount > 0:
                    base[product] += amount
                    consumers[product][f"export:{participant}"] += amount
        if island.materials_on:
            for product, count in island.materials.items():
                amount = count * self.material_rate(island, product, region)
                if amount > 0:
                    base[product] += amount
                    consumers[product]["material"] += amount
        for product, by_island in (extra or {}).items():
            for island_id, amount in by_island.items():
                base[product] += amount
                consumers[product][f"island:{island_id}"] += amount

        lines, imports = self._propagate(island, region, dict(base), consumers)
        # only what the island uses is bought: a ship leaves the rest once the storage is full
        trade_cost = 0.0
        if self.plan.passive_trade:
            prices = self.passive_prices(island)
            for line in lines.values():
                line.passive_cost = line.passive * prices.get(line.product, 0.0)
                trade_cost += line.passive_cost
        # goods bought at a governor's harbour or a trader's island with own ships
        for product in island.supplied_by:
            for supplier, tons in self.import_split(island, product, imports.get(product, 0.0)).items():
                harbour = self.plan.governor_source(supplier)
                if harbour is not None:
                    trade_cost += tons * self.trade_price(product, harbour.profile)

        workforce_demand: dict[int, float] = defaultdict(float)
        money = 0.0
        for line in lines.values():
            if line.workforce is not None:
                workforce_demand[line.workforce] += line.workforce_amount
            for entry in line.fixed:
                if entry.workforce is not None:
                    workforce_demand[entry.workforce] += entry.workforce_amount
            money += line.money
        self._add_building_residents(island, region, levels, lines)
        status, next_status, status_population = self._city_status(region, levels)
        romanization = self.romanization(island, levels)
        if status:
            # one value for every residence of the island: the sets blended by the romanization, plus the progress
            # towards the next status
            progress = cs.progress(status, next_status, status_population)
            values = cs.game_values(status, next_status, progress, region, romanization)
            for lvl in levels:
                for attribute, value in values.items():
                    if value < 0:
                        value *= self.negative_attribute_factor(attribute)
                    lvl.attributes[attribute] = lvl.attributes.get(attribute, 0.0) + value * lvl.houses

        workforce_supply: dict[int, float] = defaultdict(float)
        for lvl in levels:
            if lvl.workforce is not None:
                workforce_supply[lvl.workforce] += lvl.workforce_supply
            for workforce, share in lvl.additional_workforces.items():
                workforce_supply[workforce] += self.house_workforce(lvl) * share
        building_attributes = self._building_attributes(island, region, levels, lines)

        levels.sort(key=lambda lvl: (self.data.levels[lvl.level].get("group") or 0, self.data.levels[lvl.level].get("tier", 0)))
        attributes: dict[str, float] = defaultdict(float)
        for lvl in levels:
            for attribute, value in lvl.attributes.items():
                attributes[attribute] += value
        for attribute, value in building_attributes.items():
            attributes[attribute] += value
        area_attributes = self.area_attributes(region)
        for values in area_attributes.values():
            for attribute, value in values.items():
                attributes[attribute] += value
        return IslandResult(
            island,
            region,
            levels,
            lines,
            dict(workforce_demand),
            dict(workforce_supply),
            money,
            imports,
            dict(attributes),
            status,
            next_status,
            status_population,
            romanization,
            trade_cost,
            area_attributes,
        )

    def area_attributes(self, region: str | None) -> dict[int, dict[str, float]]:
        """Island-wide attributes the plan's empire effects give every island of ``region``: the finished sector
        project's (restored Pyramid: Belief +1500 in Aegyptus, +800 Latium, +500 Albion). The island's Belief is what
        the devotion to its patron rises to."""
        result: dict[int, dict[str, float]] = {}
        for effect in self.plan.global_effects:
            entry = self.data.project_area_effects.get(effect)
            if entry is not None and entry["region"] == region and entry["attributes"]:
                result[effect] = dict(entry["attributes"])
        return result

    def built_counts(self, lines: dict[int, ProductionLine]) -> dict[int, float]:
        """The production buildings of the lines: the producers' (rounded up when the engine rounds) and the fixed
        buildings of other types."""
        counts: dict[int, float] = defaultdict(float)
        for line in lines.values():
            if line.factory is not None and not line.imported:
                counts[line.factory.guid] += line.buildings_ceil if self.round_buildings else line.buildings
            for entry in line.fixed:
                counts[entry.factory.guid] += entry.buildings
        return dict(counts)

    def _building_attributes(
        self, island: IslandPlan | None, region: str | None, levels: list[LevelResult], lines: dict[int, ProductionLine]
    ) -> dict[str, float]:
        """Attributes of the production buildings (e.g. -Happiness of a tannery), attribute buffs on them (e.g. the
        splendour of an Amphitheatre in range), the attribute buffs public buildings give to the residences in their
        street range (tiers that do not have the building's need; the tier's public building coverage) and what the
        player put in range of each production building type (its Area effects tab; wonders reach everything)."""
        result: dict[str, float] = defaultdict(float)
        counts: dict[int, float] = defaultdict(float)
        for guid, count in self.built_counts(lines).items():
            factory = self.data.factories[guid]
            counts[guid] += count
            for attribute, value in (factory.raw.get("attributes") or {}).items():
                if attribute != "Population":  # inhabitants of buildings count per tier (_add_building_residents)
                    result[attribute] += value * count
        for source in self.island_sources(island) if island is not None else []:
            targeted = [(guid, count) for guid, count in counts.items() if guid in source.targets]
            if not targeted:
                continue
            for buff_guid in source.buffs:
                for attribute, value in ((self.data.buffs.get(buff_guid) or {}).get("calc") or {}).get("attributes", {}).items():
                    if attribute != "Population":  # residents live in residences only
                        result[attribute] += source.scale * value * sum(count for _, count in targeted)
        # a tier's public building coverage is that of its residences; production buildings get public buildings from
        # their own Area effects tab below, only the wonders reach them everywhere
        for service, effect, reach in self._public_area_effects_by_service(island, region, levels):
            targets = set(effect["targets"])
            covered = sum(
                lvl.houses * reach(lvl.level)
                for lvl in levels
                if (self.data.residence_by_level.get(lvl.level) or {}).get("guid") in targets
            )
            if service in self.data.wonders:
                covered += sum(c for guid, c in counts.items() if guid in targets)
            for attribute, value in effect["attributes"].items():
                if attribute != "Population":  # residents of residences in range are part of the residents (see solve_island)
                    result[attribute] += value * covered
        # what the player put in range of each production building type (its Area effects tab)
        chosen = {guid: self.factory_area(island, guid) for guid in counts} if island is not None else {}
        for guid, picked in chosen.items():
            for _, attributes, share in picked:
                for attribute, value in attributes.items():
                    if attribute != "Population":  # inhabitants count per tier (_add_building_residents)
                        result[attribute] += value * share * counts[guid]
        return dict(result)

    def _public_area_effects(
        self, island: IslandPlan | None, region: str | None, levels: list[LevelResult]
    ) -> list[tuple[dict[str, Any], Callable[[int | None], float]]]:
        """Attribute effects of the island's public buildings (one per supplied service), each with the share it reaches
        of a tier's buildings."""
        return [(effect, reach) for _, effect, reach in self._public_area_effects_by_service(island, region, levels)]

    def _public_area_effects_by_service(
        self, island: IslandPlan | None, region: str | None, levels: list[LevelResult]
    ) -> list[tuple[int, dict[str, Any], Callable[[int | None], float]]]:
        """``_public_area_effects`` with the public building of each effect."""
        supplied_public = {need for lvl in levels for need in lvl.public_needs}
        result: list[tuple[int, dict[str, Any], Callable[[int | None], float]]] = []
        for service in self._public_buildings(island, region, levels):
            needed = bool(set(service.get("providedNeeds") or []) & supplied_public)
            reach = partial(self._public_reach, island, service["guid"], needed)
            result.extend((service["guid"], effect, reach) for effect in service.get("attributeEffects") or [])
        return result

    def _public_buildings(self, island: IslandPlan | None, region: str | None, levels: list[LevelResult]) -> list[dict[str, Any]]:
        """One building of each public service the island's residents use, and those entered for tiers without their need."""
        supplied_public = {need for lvl in levels for need in lvl.public_needs}
        entered = self._entered_public_buildings(island) if island is not None else set()
        used_needs: set[int] = set()
        result: list[dict[str, Any]] = []
        for service in self.data.infrastructure.get("publicServices", []):
            if region and region not in (service.get("regions") or []):
                continue
            provided = set(service.get("providedNeeds") or []) & supplied_public
            if (not provided or provided <= used_needs) and service["guid"] not in entered:
                continue
            used_needs |= provided
            result.append(service)
        return result

    def _entered_public_buildings(self, island: IslandPlan) -> set[int]:
        """Public buildings with a share above 0 for a tier that has residences and no need for them."""
        result: set[int] = set()
        for level, shares in island.public_coverages.items():
            residence = self.data.residence_by_level.get(level)
            if residence and island.residences.get(level, 0) > 0:
                needs = {entry["need"] for entry in residence["needs"]}
                result |= {
                    building
                    for building, share in shares.items()
                    if share > 0 and not any(self.public_building_of_need.get(need) == building for need in needs)
                }
        return result

    def _public_reach(self, island: IslandPlan | None, building: int, needed: bool, tier: int | None) -> float:
        """The share of a tier's buildings in range of a public building: as entered for the tier, else the island's default
        if a tier there needs the building, else none. Wonders reach the whole island."""
        if building in self.data.wonders:
            return 1.0
        if island is not None and tier is not None and building in (island.public_coverages.get(tier) or {}):
            return self.public_share(island, tier, building)
        return self.public_share(island, None, None) if needed else 0.0

    def _building_tier(self, guid: int) -> int | None:
        """The tier whose coverage counts for a production or public building."""
        factory = self.data.factories.get(guid)
        if factory is not None:
            return factory.raw.get("populationLevel")
        return next((s.get("populationLevel") for s in self.data.infrastructure.get("publicServices", []) if s["guid"] == guid), None)

    def _add_building_residents(
        self, island: IslandPlan, region: str | None, levels: list[LevelResult], lines: dict[int, ProductionLine]
    ) -> None:
        """Production and public buildings get Population from public buildings in range, splendour, items, ...:
        inhabitants of the building's tier (AttributeProvider.Population). Not for residences (handled per house)."""
        # guid, count, tier, own attributes, is a production building
        buildings: list[tuple[int, float, int | None, dict[str, float], bool]] = []
        for guid, count in self.built_counts(lines).items():
            factory = self.data.factories[guid]
            buildings.append((guid, count, factory.raw.get("populationLevel"), factory.raw.get("attributes") or {}, True))
        measured_others = bool(island.other_inhabitants)
        if not measured_others:
            for service in self._public_buildings(island, region, levels):
                buildings.append((service["guid"], 1.0, service.get("populationLevel"), service.get("attributes") or {}, False))
        added: dict[int, float] = defaultdict(float)
        for tier, amount in island.other_inhabitants.items():
            added[tier] += amount  # warehouses, institutions, public buildings, ... as the savegame measured them
        if not buildings and not added:
            return
        area = self._public_area_effects(island, region, levels)
        wonders = [e for e in self._public_area_effects_by_service(island, region, levels) if e[0] in self.data.wonders]
        sources = self.island_sources(island)
        for guid, count, tier, own, production in buildings:
            if tier is None or count <= 0:
                continue
            if production and guid in island.building_inhabitants:
                # measured: all sources together, per building of this type
                added[tier] += island.building_inhabitants[guid] * count
                continue
            population = own.get("Population", 0.0)
            if production:
                # production buildings mostly stand outside the city: what the player put in range of this type, and
                # the wonders, which reach the whole island
                population += sum(value * share for _, value, share in self.factory_residents(island, guid))
                population += sum(effect["attributes"].get("Population", 0.0) for _, effect, _ in wonders if guid in effect["targets"])
            else:
                population += sum(
                    effect["attributes"].get("Population", 0.0) * reach(tier) for effect, reach in area if guid in effect["targets"]
                )
            for source in sources:
                if guid in source.targets:
                    for buff in source.buffs:
                        calc = (self.data.buffs.get(buff) or {}).get("calc") or {}
                        population += source.scale * (calc.get("attributes") or {}).get("Population", 0.0)
            if population:
                added[tier] += population * count
        by_level = {lvl.level: lvl for lvl in levels}
        for tier, amount in added.items():
            level = self.data.levels.get(tier)
            if level is None:
                continue
            lvl = by_level.get(tier)
            if lvl is None:
                lvl = LevelResult(tier, 0, 0.0, level.get("workforce"), 0.0, [], [])
                levels.append(lvl)
                by_level[tier] = lvl
            lvl.building_residents += amount
            lvl.residents += amount
            lvl.attributes["Population"] = lvl.attributes.get("Population", 0.0) + amount
            lvl.workforce_supply = self._workforce_supply(lvl)

    def area_sources(self, island: IslandPlan | None, factory: int) -> list[tuple[int, dict[str, float], bool]]:
        """What reaches a production building with attributes on the island: public buildings of the region and area
        effects (shrines, workshops nearby, the Porridge research around Porridge Kitchens, item specialists): (public
        building or area effect, attributes per building in range - Population are residents of its tier, the others
        count for the island like those of residences -, available on the island)."""
        region = self.data.session_region(island.session) if island is not None else None
        result: list[tuple[int, dict[str, float], bool]] = []
        for service in self.data.infrastructure.get("publicServices", []):
            if region and region not in (service.get("regions") or [region]):
                continue
            if service["guid"] in self.data.wonders:
                continue  # wonders reach every building of the island (_building_attributes)
            attributes: dict[str, float] = defaultdict(float)
            for effect in service.get("attributeEffects") or []:
                if factory in effect["targets"]:
                    for attribute, value in (effect.get("attributes") or {}).items():
                        attributes[attribute] += value
            if any(attributes.values()):
                result.append((service["guid"], {a: v for a, v in attributes.items() if v}, True))
        available = self.available_residence_effects(island)
        for guid, area in self.data.residence_area_effects.items():
            effect = area["effect"]
            if factory not in effect["targets"] or (area.get("item") and guid not in available):
                continue  # items' effects only while the item is used on the island
            if area["emitters"] and region and not any(self._in_region(e, region) for e in area["emitters"]):
                continue
            attributes = defaultdict(float)
            for buff in effect["buffs"]:
                for attribute, value in (((self.data.buffs.get(buff) or {}).get("calc") or {}).get("attributes") or {}).items():
                    attributes[attribute] += value
            if any(attributes.values()):
                result.append((guid, {a: v for a, v in attributes.items() if v}, guid in available))
        return result

    def resident_sources(self, island: IslandPlan | None, factory: int) -> list[tuple[int, float, bool]]:
        """``area_sources`` that give residents: (source, Population per building in range, available)."""
        return [(g, a["Population"], available) for g, a, available in self.area_sources(island, factory) if a.get("Population")]

    def _in_region(self, building: int, region: str) -> bool:
        raw = self.data.factories[building].raw if building in self.data.factories else self.data.buildings.get(building) or {}
        return region in (raw.get("regions") or [region])

    def factory_residents(self, island: IslandPlan, factory: int) -> list[tuple[int, float, float]]:
        """``factory_area`` that gives residents: (source, Population per building in range, share in range)."""
        return [(g, a["Population"], share) for g, a, share in self.factory_area(island, factory) if a.get("Population")]

    def factory_area(self, island: IslandPlan, factory: int) -> list[tuple[int, dict[str, float], float]]:
        """What the player put in range of the factory's buildings (FactorySettings.residents) and is available:
        (source, attributes per building in range, share of the buildings in range)."""
        chosen = (island.factories.get(factory) or FactorySettings()).residents
        if not chosen:
            return []
        picked = [
            (guid, attributes, min(max(chosen[guid], 0.0), 100.0) / 100.0)
            for guid, attributes, available in self.area_sources(island, factory)
            if available and guid in chosen
        ]
        # granaries in range block each other's buffs (game 3.0.1): the blocked share drops out
        areas = self.data.residence_area_effects
        sources = [EffectSource(list(areas[g]["effect"]["buffs"]), set(), share, "area", g) for g, _, share in picked if g in areas]
        scales: dict[int, float] = defaultdict(float)
        for source in apply_blocks(self.data, sources):
            if source.guid is not None:
                scales[source.guid] = max(scales[source.guid], source.scale)
        return [(g, value, scales.get(g, 0.0) if g in areas else share) for g, value, share in picked if g not in areas or scales.get(g)]

    def _add_public_residents(self, island: IslandPlan | None, region: str | None, levels: list[LevelResult]) -> None:
        """Public buildings give +Population to residences in range whose tier does not have their need (e.g. Temple
        +2): those are real residents (and workforce) of the island."""
        effects = self._public_area_effects(island, region, levels)
        for lvl in levels:
            residence = self.data.residence_by_level.get(lvl.level)
            if not residence:
                continue
            per_house = sum(
                effect["attributes"].get("Population", 0.0) * reach(lvl.level)
                for effect, reach in effects
                if residence["guid"] in effect["targets"]
            )
            if per_house:
                lvl.per_house["public"] = lvl.per_house.get("public", 0.0) + per_house
                added = per_house * lvl.houses
                lvl.residents += added
                lvl.attributes["Population"] = lvl.attributes.get("Population", 0.0) + added
                lvl.workforce_supply = self._workforce_supply(lvl)

    def house_workforce(self, lvl: LevelResult) -> float:
        """Workforce of the level's residences only (items like Euphrosyne provide it a second time as another type)."""
        factor = self.data.levels[lvl.level].get("populationToWorkforceFactor", 0.0)
        return (lvl.residents - lvl.building_residents) * (1.0 + lvl.workforce_bonus / 100.0) * factor

    def _workforce_supply(self, lvl: LevelResult) -> float:
        """Workforce of a level: residents of the residences (with item bonuses) and inhabitants of other buildings."""
        factor = self.data.levels[lvl.level].get("populationToWorkforceFactor", 0.0)
        houses = lvl.residents - lvl.building_residents
        return (houses * (1.0 + lvl.workforce_bonus / 100.0) + lvl.building_residents) * factor

    def volcano_cycle_minutes(self, config: dict[str, Any]) -> float:
        durations = self.plan.volcano.durations
        phases = config["phases"]
        return sum(max(0.0, durations.get(p["guid"], self.default_phase_minutes(p, phases))) for p in phases)

    def deposit_capacity(self, island: IslandPlan, config: dict[str, Any]) -> float:
        """Maximum of the island's deposit (by island size), raised by the repeatable discovery (Thermic Shock)."""
        lode = config.get("lode") or {}
        maximum = (lode.get("maximum") or {}).get(island.island_size, 0.0)
        tech = lode.get("increaseTech")
        researched = self.plan.tech_counts.get(tech, 0) if tech is not None else 0
        return maximum + researched * lode.get("increasePerTech", 0.0)

    def deposit_rate(self, island: IslandPlan | None, product: int) -> float:
        """Average t/min of a deposit good the island can get: the deposit is refilled once per eruption cycle."""
        if island is None or not self.plan.volcano.enabled:
            return math.inf
        region = self.data.session_region(island.session)
        for config in self.data.volcanoes:
            if config["region"] == region and (config.get("lode") or {}).get("product") == product:
                minutes = self.volcano_cycle_minutes(config)
                return self.deposit_capacity(island, config) / minutes if minutes > 0 else math.inf
        return math.inf

    @staticmethod
    def public_share(island: IslandPlan | None, level: int | None, building: int | None) -> float:
        """The share of a tier's residences in range of a public building."""
        if island is None:
            return 1.0
        shares = island.public_coverages.get(level) or {} if level is not None else {}
        value = shares.get(building, island.public_coverage) if building is not None else island.public_coverage
        return max(0.0, min(100.0, value)) / 100.0

    def public_need_share(self, island: IslandPlan | None, level: int | None, need: int) -> float:
        """The share of a tier's residences that have a public need: a need of a finished sector project all of them on
        every island of its region (restored Pyramid), none before; wonders' needs all; the others the coverage of
        their public building."""
        if need in self.data.project_needs:
            region = self.data.session_region(island.session) if island is not None else None
            return 1.0 if need in self.project_needs(region) else 0.0
        if need in self.wonder_needs:
            return 1.0
        return self.public_share(island, level, self.public_building_of_need.get(need))

    def project_needs(self, region: str | None) -> set[int]:
        """Public needs the plan's finished sector projects fulfil on every island of ``region``."""
        return {
            need
            for effect in self.plan.global_effects
            if (entry := self.data.project_area_effects.get(effect)) is not None and entry["region"] == region
            for need in entry["needs"]
        }

    def tier_public_coverage(self, island: IslandPlan, level: int) -> dict[int, float]:
        """Share (%) per public building for a tier as the calculation uses it: the buildings of its needs and the others
        that reach its residences. Without the wonders, which reach the whole island."""
        residence = self.data.residence_by_level.get(level)
        if residence is None:
            return {}
        needs = {entry["need"] for entry in residence["needs"]}
        region = self.data.session_region(island.session)
        shares = island.public_coverages.get(level) or {}
        result: dict[int, float] = {}
        for service in self.data.infrastructure.get("publicServices", []):
            guid = service["guid"]
            if guid in self.data.wonders or (region and region not in (service.get("regions") or [])):
                continue
            provided = set(service.get("providedNeeds") or [])
            if provided & needs:
                result[guid] = shares.get(guid, island.public_coverage)
            elif any(residence["guid"] in effect["targets"] for effect in service.get("attributeEffects") or []):
                result[guid] = shares.get(guid, island.public_coverage if self._needed_on_island(island, provided) else 0.0)
        return result

    def _needed_on_island(self, island: IslandPlan, provided: set[int]) -> bool:
        """Does a tier of the island have one of these needs, ticked and with residences in range?"""
        for level, houses in island.residences.items():
            residence = self.data.residence_by_level.get(level)
            if not residence or houses <= 0:
                continue
            disabled = set(island.disabled_needs.get(level, []))
            for entry in residence["needs"]:
                need = entry["need"]
                if (
                    need in provided
                    and need not in disabled
                    and self.public_share(island, level, self.public_building_of_need.get(need)) > 0
                ):
                    return True
        return False

    @staticmethod
    def villa_share(island: IslandPlan | None) -> float:
        return max(0.0, min(100.0, island.villa_coverage)) / 100.0 if island is not None else 1.0

    @staticmethod
    def item_share(island: IslandPlan | None, item: int | None, level: int | None) -> float:
        """The share of a tier's residences in range of a villa / officium item (its own value, else the island's)."""
        if island is None:
            return 1.0
        tiers = island.item_coverage.get(item) if item is not None else None
        if tiers:
            value = tiers.get(level) if level is not None else max(tiers.values())
            if value is not None:
                return max(0.0, min(100.0, value)) / 100.0
        return max(0.0, min(100.0, island.villa_coverage)) / 100.0

    def negative_attribute_factor(self, attribute: str) -> float:
        factors = self.difficulty_values("NegativeCityStatusAttributes").get("AttributeFactorPerAttributeType", {})
        entry = factors.get(attribute) if isinstance(factors, dict) else None
        return float((entry or {}).get("FactorPercentage", 100.0)) / 100.0

    def romanization_points(self, island: IslandPlan | None, levels: list[LevelResult]) -> dict[str, float]:
        """Romanization points of the island by culture: residences (Mercator 2, Smith 2, ...) and the patron's
        devotion (0.1 per devotion). Public buildings, shrines and wonders are not planned per island here."""
        points: dict[str, float] = defaultdict(float)
        for lvl in levels:
            residence = self.data.residences.get(self.data.levels[lvl.level].get("residence") or 0) or {}
            romanization = residence.get("romanization") or {}
            if romanization.get("type") in ("Roman", "Regional"):
                points[romanization["type"]] += lvl.houses * float(romanization.get("value") or 0.0)
        patron = self.data.patrons.get(island.patron or 0) if island else None
        if patron and patron.get("romanization") in ("Roman", "Regional") and island:
            points[patron["romanization"]] += island.devotion * float(patron.get("romanizationPerDevotion") or 0.0)
        return dict(points)

    def romanization(self, island: IslandPlan | None, levels: list[LevelResult]) -> float:
        """Romanization share (0..1) of the island: as entered (the game shows it), else estimated from the
        romanization points of its residences and patron."""
        if island is not None and island.romanization is not None:
            return max(0.0, min(1.0, island.romanization / 100.0))
        points = self.romanization_points(island, levels)
        total = points.get("Roman", 0.0) + points.get("Regional", 0.0)
        return points.get("Roman", 0.0) / total if total > 0 else 0.0

    def _city_status(self, region: str | None, levels: list[LevelResult]) -> tuple[dict[str, Any] | None, dict[str, Any] | None, float]:
        """Current and next city status from the population of the region's population group."""
        statuses = self.data.city_status.get(region or "", [])
        if not statuses:
            return None, None, 0.0
        by_group: dict[int, float] = defaultdict(float)
        for lvl in levels:
            group = self.data.group_by_level.get(lvl.level)
            if group is not None:
                by_group[group] += lvl.residents
        current: dict[str, Any] | None = None
        upcoming: dict[str, Any] | None = None
        for status in statuses:
            if all(by_group.get(r["populationGroup"], 0.0) >= r["population"] for r in status["required"]):
                current = status
            elif upcoming is None:
                upcoming = status
        group = self.data.region_group.get(region or "")
        return current, upcoming, by_group.get(group, 0.0) if group else sum(by_group.values())

    def manual_for_target(self, island: IslandPlan, factory: Factory, target_percent: float) -> float:
        """Manual productivity bonus that makes the factory reach ``target_percent`` total productivity."""
        settings = island.factories.get(factory.guid)
        base_settings = FactorySettings(
            items=list(settings.items) if settings else [],
            aqueduct=settings.aqueduct if settings else False,
            silo=settings.silo if settings else False,
            effects=list(settings.effects) if settings else [],
            building_effects=list(settings.building_effects) if settings else [],
        )
        boost = self.boost(island, factory, base_settings)
        return target_percent * 100.0 / ((100.0 + boost.base) * boost.productivity_multiplier) - 100.0 - boost.productivity

    def _propagate(
        self,
        island: IslandPlan | None,
        region: str | None,
        base: dict[int, float],
        base_consumers: dict[int, dict[str, float]],
    ) -> tuple[dict[int, ProductionLine], dict[int, float]]:
        """Fixed-point iteration over the production graph (chains are shallow, converges quickly)."""
        total = dict(base)
        lines: dict[int, ProductionLine] = {}
        imports: dict[int, float] = {}
        boosts: dict[int, Boost] = {}
        # by-products of the previous round: they cover part of the demand, the rest needs buildings or imports
        covered_by: dict[int, float] = {}
        # other producer types with a fixed number of buildings, per good
        fixed_by_product: dict[int, list[tuple[Factory, int]]] = defaultdict(list)
        for guid, count in island.fixed_producers.items() if island is not None else []:
            fixed_factory = self.data.factories.get(guid)
            if fixed_factory is not None and count > 0 and fixed_factory.per_minute > 0 and fixed_factory.output:
                fixed_by_product[fixed_factory.output].append((fixed_factory, count))

        def consumers_of_fixed(entry: FixedProducer, consumers: dict[int, dict[str, float]]) -> dict[int, float]:
            """What the fixed buildings of a type take of each input (their consumer key)."""
            key = f"fixed:{entry.factory.guid}"
            return {p: c[key] for p, c in consumers.items() if c.get(key)}

        credit = self.passive_credit(island)
        for _ in range(64):
            derived: dict[int, float] = defaultdict(float)
            byproducts: dict[int, float] = defaultdict(float)
            byproduct_from: dict[int, dict[int, float]] = defaultdict(lambda: defaultdict(float))
            consumers: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
            for product, entries in base_consumers.items():
                for key, value in entries.items():
                    consumers[product][key] += value
            lines = {}
            imports = {}
            for product in [*total, *(p for p in fixed_by_product if p not in total)]:
                amount = total.get(product, 0.0)
                fixed_types = fixed_by_product.get(product, [])
                if amount <= EPS and not fixed_types:
                    continue
                if product in self.data.deposit_products:
                    lines[product] = ProductionLine(product, None, amount, deposit=True, deposit_rate=self.deposit_rate(island, product))
                    continue
                net = max(0.0, amount - covered_by.get(product, 0.0) - credit.get(product, 0.0))
                # fixed buildings of other types run at full output and supply first
                fixed: list[FixedProducer] = []
                for fixed_factory, count in fixed_types:
                    if fixed_factory.guid not in boosts:
                        boosts[fixed_factory.guid] = self.boost(island, fixed_factory)
                    fixed_boost = boosts[fixed_factory.guid]
                    regular = count * fixed_factory.per_minute * fixed_boost.factor if fixed_boost.fertility > 0.0 else 0.0
                    entry = FixedProducer(fixed_factory, count, regular * (1.0 + fixed_boost.extra_same), fixed_boost)
                    work = self._run(
                        island, fixed_factory, fixed_boost, regular, float(count), derived, consumers, byproducts, byproduct_from
                    )
                    entry.workforce, entry.workforce_amount, entry.money = work
                    fixed.append(entry)
                fixed_output = sum(f.output for f in fixed)
                rest = max(0.0, net - fixed_output)
                factory = None if island is not None and product in island.supplied_by else self.chosen_factory(island, product, region)
                if factory is None or factory.per_minute <= 0:
                    if rest > EPS:
                        imports[product] = rest
                    if rest > EPS or credit.get(product) or fixed:
                        lines[product] = ProductionLine(product, None, amount, imported=rest > EPS or not fixed, fixed=fixed)
                    continue
                if factory.guid not in boosts:
                    boosts[factory.guid] = self.boost(island, factory)
                boost = boosts[factory.guid]
                if boost.fertility <= 0.0:
                    # the island lacks the fertility: the good has to come from elsewhere
                    if rest > EPS:
                        imports[product] = rest
                    if rest > EPS or fixed:
                        lines[product] = ProductionLine(product, None, amount, imported=rest > EPS, no_fertility=rest > EPS, fixed=fixed)
                    continue
                # the line keeps the full demand; only what by-products and fixed buildings do not cover needs buildings
                regular = rest / (1.0 + boost.extra_same)
                buildings = regular / (factory.per_minute * boost.factor)
                line = ProductionLine(product, factory, amount, buildings, boost, fixed=fixed)
                count = math.ceil(buildings - 1e-6) if self.round_buildings else buildings
                line.workforce, line.workforce_amount, line.money = self._run(
                    island, factory, boost, regular, count, derived, consumers, byproducts, byproduct_from, line.inputs
                )
                for entry in fixed:
                    line.money += entry.money
                    for input_product, need in consumers_of_fixed(entry, consumers).items():
                        line.inputs[input_product] = line.inputs.get(input_product, 0.0) + need
                lines[product] = line
            for line in lines.values():
                if line.factory is None:
                    for entry in line.fixed:
                        line.money += entry.money
                        for input_product, need in consumers_of_fixed(entry, consumers).items():
                            line.inputs[input_product] = line.inputs.get(input_product, 0.0) + need

            new_total = dict(base)
            for product, amount in derived.items():
                new_total[product] = new_total.get(product, 0.0) + amount
            for product, line in lines.items():
                line.consumers = dict(consumers.get(product, {}))
                line.passive = min(line.amount, credit.get(product, 0.0))
                line.byproduct = byproducts.get(product, 0.0)
                line.byproduct_from = dict(byproduct_from.get(product, {}))
                if line.deposit:
                    # the by-product is capped by the deposit; what is missing comes from other islands or traders
                    line.shortfall = max(0.0, line.amount - min(line.byproduct, line.deposit_rate))
                    if (
                        island is not None
                        and (product in island.supplied_by or island.producers.get(product) == 0)
                        and line.shortfall > EPS
                    ):
                        imports[product] = line.shortfall
            converged = (
                set(new_total) == set(total)
                and all(abs(new_total[p] - total[p]) < 1e-7 for p in total)
                and set(byproducts) == set(covered_by)
                and all(abs(byproducts[p] - covered_by[p]) < 1e-7 for p in byproducts)
            )
            total = new_total
            covered_by = {p: v for p, v in byproducts.items() if p not in self.data.deposit_products}
            if converged:
                break
        return lines, imports

    def _run(
        self,
        island: IslandPlan | None,
        factory: Factory,
        boost: Boost,
        regular: float,
        count: float,
        derived: dict[int, float],
        consumers: dict[int, dict[str, float]],
        byproducts: dict[int, float],
        byproduct_from: dict[int, dict[int, float]],
        inputs: dict[int, float] | None = None,
    ) -> tuple[int | None, float, float]:
        """Buildings of one type making ``regular`` t/min (before extra output): their inputs, fuel and silo goods go
        into ``derived`` (under the consumer key "factory:<guid>", or "fixed:<guid>" without ``inputs``), their
        by-products into ``byproducts``. Returns (workforce type, workforce, money) for ``count`` buildings."""
        key = f"factory:{factory.guid}" if inputs is not None else f"fixed:{factory.guid}"
        silo_key = f"silo:{factory.guid}" if inputs is not None else key

        def take(product: int, need: float, consumer: str) -> None:
            derived[product] += need
            consumers[product][consumer] += need
            if inputs is not None:
                inputs[product] = inputs.get(product, 0.0) + need

        for input_product, input_amount in self.factory_inputs(factory, boost):
            take(input_product, regular * input_amount / factory.output_amount, key)
        if factory.raw.get("needsFuel") and self.data.fuel:
            take(self.data.fuel["product"], (regular / (factory.per_minute * boost.factor) if factory.per_minute else 0.0)
                 * self.fuel_per_building(factory, boost), key)  # fmt: skip
        settings = island.factories.get(factory.guid) if island is not None else None
        silo = self.silo_for(factory) if settings and settings.silo else None
        if silo and self.unlocked(silo["guid"]):
            for entry in silo["inputs"]:
                take(entry["product"], count * entry["amount"] * 60.0 / (silo["cycleTime"] or 60.0), silo_key)
        for other, per_output in boost.extra_other.items():
            byproducts[other] += regular * per_output
            byproduct_from[other][factory.guid] += regular * per_output
        for other, extra_amount in factory.extra_outputs:
            byproducts[other] += regular * extra_amount / factory.output_amount
            byproduct_from[other][factory.guid] += regular * extra_amount / factory.output_amount
        workforce, per_building = self.workforce_per_building(factory, boost)
        return workforce, count * per_building, count * self.money_per_building(factory, boost)

    def trade_price(self, product: int, profile: str = "ThirdParty") -> float:
        """Coins per ton when an NPC (``ThirdParty`` / ``SecondParty``) sells the good to the player."""
        factors = self.data.trade.get("passiveTrade", {}).get("priceFactors", {}).get(profile, {})
        choice = self.difficulty_choice("TraderTradePrices") or "Normal"
        factor = (factors.get(choice) or factors.get("Normal") or {}).get("GlobalProductSellPriceFactor", 1.0)
        return (self.data.products.get(product) or {}).get("basePrice", 0.0) * factor

    def passive_prices(self, island: IslandPlan) -> dict[int, float]:
        """Coins per ton of each good the island gets through passive trade (several traders: by what each brings)."""
        tons: dict[int, float] = defaultdict(float)
        coins: dict[int, float] = defaultdict(float)
        for guid, entry, count in self._passive_entries(island):
            for good in trade_rates(entry, count, self.plan.trade_detour, self.plan.trader_visits.get(guid)):
                tons[good.product] += good.per_minute
                coins[good.product] += good.per_minute * self.trade_price(good.product, entry.profile)
        return {product: coins[product] / rate for product, rate in tons.items() if rate > 0}

    def _passive_entries(self, island: IslandPlan) -> list[tuple[int, PassiveTrade, int]]:
        """The sent trades whose ships call at the island, each with the islands of its round."""
        plan = self.plan
        region = self.data.session_region(island.session)
        result: list[tuple[int, PassiveTrade, int]] = []
        for guid, entry in plan.passive_trade.items():
            if entry.regions and region not in entry.regions:
                continue
            count = plan.trade_round_islands or sum(
                1 for other in plan.islands if not entry.regions or self.data.session_region(other.session) in entry.regions
            )
            result.append((guid, entry, count))
        return result

    def passive_credit(self, island: IslandPlan | None) -> dict[int, float]:
        """t/min per good the passive trades sent from the Trade page bring this island: every island of a trader's
        regions gets the same, from the round over all of them (or the time between visits entered on that page)."""
        if island is None or not self.plan.passive_trade:
            return {}
        credit: dict[int, float] = defaultdict(float)
        for guid, entry, count in self._passive_entries(island):
            for good in trade_rates(entry, count, self.plan.trade_detour, self.plan.trader_visits.get(guid)):
                credit[good.product] += good.per_minute
        return credit

    def solve(self) -> dict[str, IslandResult]:
        """Solve all islands; products supplied by other islands become their demand. A pass moves demand one island
        further along a chain (island hopping: A gets bread from B, B from C), so it runs until nothing changes, at
        most once per island and two more."""
        extra: dict[str, dict[int, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
        results: dict[str, IslandResult] = {}
        self.surplus_caps = {}
        # an island's result depends only on the island, the demand of other islands on it (``extra``) and the surplus
        # caps of its own imports: a pass solves again only the islands where one of these changed
        inputs: dict[str, Any] = {}
        self._sources_cache = {}
        try:
            return self._solve_passes(extra, results, inputs)
        finally:
            self._sources_cache = None

    def _solve_passes(
        self, extra: dict[str, dict[int, dict[str, float]]], results: dict[str, IslandResult], inputs: dict[str, Any]
    ) -> dict[str, IslandResult]:
        for _ in range(len(self.plan.islands) + 2):
            caps_by_island: dict[str, dict[tuple[str, int, str], float]] = defaultdict(dict)
            for key, value in self.surplus_caps.items():
                caps_by_island[key[0]][key] = value
            solved: dict[str, IslandResult] = {}
            for island in self.plan.islands:
                own = (extra.get(island.id) or None, caps_by_island.get(island.id) or None)
                if island.id in results and inputs.get(island.id) == own:
                    solved[island.id] = results[island.id]
                else:
                    solved[island.id] = self.solve_island(island, extra.get(island.id))
                    inputs[island.id] = copy.deepcopy(own)
            results = solved
            caps_before = self.surplus_caps
            self.surplus_caps = self.share_surplus(results)
            new_extra: dict[str, dict[int, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
            for island in self.plan.islands:
                for product in island.supplied_by:
                    for supplier, amount in self.import_split(island, product, results[island.id].imports.get(product, 0.0)).items():
                        if supplier != "trade" and amount > EPS:
                            new_extra[supplier][product][island.id] = amount
            if new_extra == extra and self.surplus_caps == caps_before:
                break
            extra = new_extra
        return results

    def built_surplus(self, island: IslandPlan, product: int, result: IslandResult) -> float:
        """t/min the island's built buildings make of the good beyond its own demand (deliveries to other islands not
        counted): the production buildings already built of its producer at full output, its fixed buildings, the
        by-products and the trade budgets."""
        line = result.lines.get(product)
        if line is None or line.deposit:
            return 0.0
        built = 0.0
        if line.factory is not None and line.boost is not None and line.boost.fertility > 0:
            count = island.existing.get(line.factory.guid, 0)
            built = count * line.factory.per_minute * line.boost.factor * (1.0 + line.boost.extra_same)
        own = line.amount - sum(v for k, v in line.consumers.items() if k.startswith("island:"))
        return max(0.0, built + line.fixed_output + line.byproduct + line.passive - own)

    def share_surplus(self, results: dict[str, IslandResult]) -> dict[tuple[str, int, str], float]:
        """What each SURPLUS supplier gives each receiver. A supplier's surplus is shared out by the receivers' order of
        suppliers: first every receiver's first supplier, then the second ones, ... (islands in plan order within a
        rank), so that a producer serves the receivers it loads for directly before those that get its leftovers. An
        island importing the good itself passes on whatever is asked (island hopping)."""
        plan = self.plan
        left: dict[tuple[str, int], float] = {}
        need: dict[tuple[str, int], float] = {}
        ranked: list[tuple[IslandPlan, int, list[tuple[str, float]]]] = []
        for island in plan.islands:
            for product, suppliers in island.supplied_by.items():
                if island.id in results:
                    need[(island.id, product)] = results[island.id].imports.get(product, 0.0)
                    ranked.append((island, product, list(suppliers.items())))

        def capacity(supplier: str, product: int) -> float | None:
            """What the supplier still has (None: no limit)."""
            key = (supplier, product)
            if key not in left:
                source = plan.governor_source(supplier)
                other = plan.island(supplier)
                if source is not None:
                    left[key] = source.goods.get(product, 0.0)
                elif other is not None and product in other.supplied_by:
                    return None  # a hop: it passes on what its own suppliers bring
                elif other is not None and supplier in results:
                    left[key] = self.built_surplus(other, product, results[supplier])
                else:
                    left[key] = 0.0
            return left[key]

        caps: dict[tuple[str, int, str], float] = {}
        for rank in range(max((len(s) for _, _, s in ranked), default=0)):
            for island, product, suppliers in ranked:
                if rank >= len(suppliers):
                    continue
                supplier, wanted = suppliers[rank]
                rest = need[(island.id, product)]
                if rest <= EPS or supplier == island.id:
                    continue
                if plan.governor_source(supplier) is None and (not plan.island(supplier) or self.feeds_back(island.id, supplier, product)):
                    continue
                available = capacity(supplier, product) if wanted == SURPLUS or plan.governor_source(supplier) else None
                take = rest if wanted < 0 else min(wanted, rest)
                if available is not None:
                    take = min(take, available)
                    left[(supplier, product)] = available - take
                if wanted == SURPLUS:
                    caps[(island.id, product, supplier)] = round(take, 9)
                need[(island.id, product)] = rest - take
        return caps

    def import_split(self, island: IslandPlan, product: int, amount: float) -> dict[str, float]:
        """Split an imported amount into deliveries of other islands (in the configured order) and trade."""
        result: dict[str, float] = {}
        remaining = amount
        for supplier, wanted in (island.supplied_by.get(product) or {}).items():
            source = self.plan.governor_source(supplier)
            if supplier == island.id or remaining <= EPS or (source is None and not self.plan.island(supplier)):
                continue
            if source is None and self.feeds_back(island.id, supplier, product):
                continue  # a loop (A from B, B from A): nobody produces it, so it's bought
            if wanted == SURPLUS:
                # its share of the supplier's surplus, as the last ``solve`` shared it out
                take = min(remaining, self.surplus_caps.get((island.id, product, supplier), 0.0))
            else:
                take = remaining if wanted < 0 else min(wanted, remaining)
            if source is not None:  # a governor's harbour gives what the governor produces, the rest comes from traders
                take = min(take, source.goods.get(product, 0.0))
            if take <= EPS:
                continue
            result[supplier] = take
            remaining -= take
        if remaining > EPS:
            result["trade"] = remaining
        return result

    def feeds_back(self, island_id: str, supplier: str, product: int) -> bool:
        """Does the supplier get the product (over any number of islands) from ``island_id`` itself?"""
        seen: set[str] = set()
        todo = [supplier]
        while todo:
            current = todo.pop()
            if current in seen:
                continue
            seen.add(current)
            other = self.plan.island(current)
            for next_supplier in (other.supplied_by.get(product) or {}) if other is not None else ():
                if next_supplier == island_id:
                    return True
                todo.append(next_supplier)
        return False

    def combine(self, results: Iterable[IslandResult]) -> IslandResult:
        """Sum of several islands (the "All" entry)."""
        levels: dict[int, LevelResult] = {}
        lines: dict[tuple[int, int | None], ProductionLine] = {}
        workforce_demand: dict[int, float] = defaultdict(float)
        workforce_supply: dict[int, float] = defaultdict(float)
        imports: dict[int, float] = defaultdict(float)
        attributes: dict[str, float] = defaultdict(float)
        area_attributes: dict[int, dict[str, float]] = {}
        money = 0.0
        trade_cost = 0.0
        for result in results:
            for lvl in result.levels:
                if lvl.level in levels:
                    agg = levels[lvl.level]
                    agg.houses += lvl.houses
                    agg.residents += lvl.residents
                    agg.workforce_supply += lvl.workforce_supply
                    agg.building_residents += lvl.building_residents
                    for product, gained in lvl.need_attributes.items():
                        merged = agg.need_attributes.setdefault(product, {})
                        for attribute, value in gained.items():
                            merged[attribute] = merged.get(attribute, 0.0) + value
                else:
                    levels[lvl.level] = LevelResult(
                        lvl.level,
                        lvl.houses,
                        lvl.residents,
                        lvl.workforce,
                        lvl.workforce_supply,
                        list(lvl.needs),
                        list(lvl.public_needs),
                        building_residents=lvl.building_residents,
                        need_attributes={p: dict(a) for p, a in lvl.need_attributes.items()},
                    )
            for line in result.lines.values():
                if line.imported and not line.fixed:
                    continue
                key = (line.product, line.factory.guid if line.factory else None)
                if key not in lines:
                    lines[key] = ProductionLine(line.product, line.factory, 0.0, 0.0, line.boost, line.workforce)
                agg_line = lines[key]
                agg_line.amount += line.amount
                agg_line.byproduct += line.byproduct
                for k, v in line.byproduct_from.items():
                    agg_line.byproduct_from[k] = agg_line.byproduct_from.get(k, 0.0) + v
                agg_line.buildings += line.buildings
                for entry in line.fixed:
                    same = next((f for f in agg_line.fixed if f.factory.guid == entry.factory.guid), None)
                    if same is None:
                        agg_line.fixed.append(FixedProducer(entry.factory, entry.buildings, entry.output, entry.boost, entry.workforce,
                                                            entry.workforce_amount, entry.money))  # fmt: skip
                    else:
                        same.buildings += entry.buildings
                        same.output += entry.output
                        same.workforce_amount += entry.workforce_amount
                        same.money += entry.money
                agg_line.workforce_amount += line.workforce_amount
                agg_line.money += line.money
                agg_line.passive += line.passive
                agg_line.passive_cost += line.passive_cost
                for p, v in line.inputs.items():
                    agg_line.inputs[p] = agg_line.inputs.get(p, 0.0) + v
                for k, v in line.consumers.items():
                    if not k.startswith("island:"):
                        agg_line.consumers[k] = agg_line.consumers.get(k, 0.0) + v
            for k, v in result.workforce_demand.items():
                workforce_demand[k] += v
            for k, v in result.workforce_supply.items():
                workforce_supply[k] += v
            for k, v in result.imports.items():
                imports[k] += v
            for k, v in result.attributes.items():
                attributes[k] += v
            for effect, values in result.area_attributes.items():
                merged = area_attributes.setdefault(effect, {})
                for k, v in values.items():
                    merged[k] = merged.get(k, 0.0) + v
            money += result.money
            trade_cost += result.trade_cost
        by_product: dict[int, ProductionLine] = {}
        for (product, _), line in sorted(lines.items(), key=lambda kv: -kv[1].amount):
            if product in by_product:
                # Same product made by different factories on different islands: keep the largest as main line.
                by_product[product].amount += line.amount
                by_product[product].byproduct += line.byproduct
                by_product[product].passive += line.passive
                by_product[product].passive_cost += line.passive_cost
                by_product[product].fixed.extend(line.fixed)
                for k, v in line.byproduct_from.items():
                    by_product[product].byproduct_from[k] = by_product[product].byproduct_from.get(k, 0.0) + v
                continue
            by_product[product] = line
        # Imports that are produced elsewhere in the plan are no imports of the whole plan.
        for product in list(imports):
            if product in by_product:
                del imports[product]
        sorted_levels = sorted(
            levels.values(), key=lambda lvl: (self.data.levels[lvl.level].get("group") or 0, self.data.levels[lvl.level].get("tier", 0))
        )
        return IslandResult(
            None,
            None,
            sorted_levels,
            by_product,
            dict(workforce_demand),
            dict(workforce_supply),
            money,
            dict(imports),
            dict(attributes),
            trade_cost=trade_cost,
            area_attributes=area_attributes,
        )

    # ------------------------------------------------------------------ chains

    def chain(
        self,
        island: IslandPlan | None,
        product: int,
        amount: float,
        region: str | None = None,
        boosts: dict[int, Boost] | None = None,
        _depth: int = 0,
        _seen: frozenset[int] = frozenset(),
    ) -> ChainNode:
        """Production tree for ``amount`` t/min of ``product``. ``boosts`` overrides boosts per factory GUID."""
        if region is None and island is not None:
            region = self.data.session_region(island.session)
        factory = self.chosen_factory(island, product, region)
        node = ChainNode(product, factory, amount)
        if factory is None or product in _seen or _depth > 12:
            return node
        boost = (boosts or {}).get(factory.guid) or self.boost(island, factory)
        if boost.fertility <= 0.0:
            node.factory = None  # no fertility on the island: imported
            return node
        node.boost = boost
        regular = amount / (1.0 + boost.extra_same)
        node.buildings = regular / (factory.per_minute * boost.factor) if factory.per_minute else 0.0
        node.workforce, per_building = self.workforce_per_building(factory, boost)
        node.workforce_amount = node.buildings * per_building
        for input_product, input_amount in self.factory_inputs(factory, boost):
            node.children.append(
                self.chain(
                    island, input_product, regular * input_amount / factory.output_amount, region, boosts, _depth + 1, _seen | {product}
                )
            )
        if factory.raw.get("needsFuel") and self.data.fuel:
            fuel = self.chain(
                island,
                self.data.fuel["product"],
                node.buildings * self.fuel_per_building(factory, boost),
                region,
                boosts,
                _depth + 1,
                _seen | {product},
            )
            fuel.is_fuel = True
            node.children.append(fuel)
        return node

    # ------------------------------------------------------------------ tiles

    def factory_tiles(self, factory: Factory, boost: Boost | None = None) -> dict[str, float]:
        """Tiles of one building incl. modules / free area at full productivity."""
        raw = factory.raw
        boost = boost or Boost()
        result = {"building": float((raw.get("width") or 0) * (raw.get("height") or 0)), "modules": 0.0, "area": 0.0}
        module = self.data.field_modules.get(raw.get("module") or -1)
        if module and raw.get("moduleLimit"):
            limit = raw["moduleLimit"] * (1.0 + boost.module_limit / 100.0)
            result["modules"] = limit * (module.get("width") or 1) * (module.get("height") or 1)
        free_area = raw.get("freeArea")
        if free_area:
            result["area"] = free_area["neededArea"] * max(0.0, 1.0 + boost.needed_area / 100.0)
        return result


@dataclass
class ChainNode:
    product: int
    factory: Factory | None
    amount: float
    buildings: float = 0.0
    boost: Boost | None = None
    workforce: int | None = None
    workforce_amount: float = 0.0
    children: list[ChainNode] = field(default_factory=list)
    is_fuel: bool = False
    region: str | None = None  # where the building stands, if not the chain's region (chains over several regions)
    item: int | None = None  # an item swapping the building's inputs (Tiles per product)

    def walk(self) -> Iterable[ChainNode]:
        yield self
        for child in self.children:
            yield from child.walk()

    def buildings_of(self, factory_guid: int) -> float:
        return sum(n.buildings for n in self.walk() if n.factory is not None and n.factory.guid == factory_guid)

    def output_per_building(self, factory_guid: int) -> float:
        """t/min of this chain's product that one building of ``factory_guid`` (anywhere in the chain) supports."""
        buildings = self.buildings_of(factory_guid)
        return self.amount / buildings if buildings > 1e-12 else 0.0
