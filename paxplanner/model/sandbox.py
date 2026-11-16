"""Production and residence sandbox of the Workshop: item setups for single buildings, compared side by side.

The sandbox keeps its own plan (one island per region with island effects and splendour, the dominant patron) and per
building a list of item setups. Discoveries, empire effects, difficulty and the volcano / season settings come from the
calculator's plan when the player wants them (``use_plan``), so the sandbox never changes the plan.

Religion is set once for the whole sandbox: a devotion per patron and the patrons whose wonder is built. Every building
gets the patron that suits it best (or one the player picks) with that patron's devotion; the wonders work on every
building and unlock the modules they grant (Epona: silos, Sobek: the dovecote).

Item slots: an Officium has 2 (+1 with the discovery that adds a socket), the governor villa 4 plus one for each
prestige threshold that grants a socket (both from the game data, ``infrastructure.villas``).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from paxplanner.model import city_status as cs
from paxplanner.model.engine import Boost, Engine, LevelResult
from paxplanner.model.gamedata import Factory, GameData
from paxplanner.model.project import FactorySettings, IslandPlan, ItemSlot, Plan

AUTO = -1  # BuildingSetups.patron: the patron that suits the building best
NO_PATRON = 0

# ---------------------------------------------------------------------- item slots


def item_building(data: GameData, region: str | None, guest_house: bool) -> dict[str, Any] | None:
    """The region's governor villa or its Officium (guest house) from ``infrastructure.villas``."""
    villas = data.infrastructure.get("villas", [])
    houses = {v["guestHouse"] for v in villas if v.get("guestHouse")}
    matching = [v for v in villas if (v["guid"] in houses) == guest_house]
    return next((v for v in matching if region in (v.get("regions") or [])), matching[0] if matching else None)


def officium_slots(data: GameData, region: str | None, techs: list[int]) -> tuple[int, int]:
    """(sockets of the region's Officium, of them added by researched discoveries)."""
    officium = item_building(data, region, guest_house=True)
    if officium is None:
        return 2, 0
    effects = {e for tech in techs for e in (data.techs.get(tech) or {}).get("effects", [])}
    added = sum(int(e["sockets"]) for e in officium.get("socketEffects", []) if e["effect"] in effects)
    return int(officium["sockets"]) + added, added


def villa_slots(data: GameData, region: str | None, prestige: float) -> tuple[int, int]:
    """(sockets of the region's governor villa at this island prestige, of them granted by prestige)."""
    villa = item_building(data, region, guest_house=False)
    if villa is None:
        return 4, 0
    granted = sum(1 for threshold in villa.get("prestigeSockets", []) if prestige >= threshold)
    return int(villa["sockets"]) + granted, granted


def socket_techs(data: GameData) -> list[int]:
    """Discoveries that add Officium sockets."""
    effects = {e["effect"] for v in data.infrastructure.get("villas", []) for e in v.get("socketEffects", [])}
    return [guid for guid, tech in data.techs.items() if effects & set(tech.get("effects", []))]


def next_prestige_socket(data: GameData, region: str | None, prestige: float) -> float | None:
    villa = item_building(data, region, guest_house=False)
    return next((t for t in (villa or {}).get("prestigeSockets", []) if t > prestige), None)


# ---------------------------------------------------------------------- building groups


@dataclass
class Chain:
    product: int  # end product
    factories: list[Factory]  # the end building first, then its suppliers


@dataclass
class TierGroup:
    level: int | None  # population level that unlocks the end buildings
    chains: list[Chain] = field(default_factory=list)


def production_groups(data: GameData, region: str) -> list[TierGroup]:
    """The region's production buildings by tier and chain: a chain is an end product (a good no building of the
    region processes further, e.g. Bread, Bricks, Weapons) with every building that supplies it. A building can be
    part of several chains; buildings in no chain go into a chain of their own."""
    factories = [f for f in data.factories.values() if f.in_build_menu and region in f.regions]
    by_output: dict[int, list[Factory]] = {}
    for factory in factories:
        by_output.setdefault(factory.output, []).append(factory)
    processed = {p for f in factories for p, _ in f.inputs}
    if data.fuel:
        processed.add(data.fuel["product"])

    def suppliers(factory: Factory, seen: set[int]) -> list[Factory]:
        result: list[Factory] = []
        inputs = [p for p, _ in factory.inputs]
        if factory.raw.get("needsFuel") and data.fuel:
            inputs.append(data.fuel["product"])
        for product in inputs:
            for supplier in by_output.get(product, []):
                if supplier.guid not in seen:
                    seen.add(supplier.guid)
                    result.append(supplier)
                    result.extend(suppliers(supplier, seen))
        return result

    tiers: dict[int | None, TierGroup] = {}
    covered: set[int] = set()
    ends = [f for f in factories if f.output not in processed]
    for end in sorted(ends, key=lambda f: f.guid):
        chain = [end, *suppliers(end, {end.guid})]
        covered.update(f.guid for f in chain)
        level = end.raw.get("populationLevel")
        tiers.setdefault(level, TierGroup(level)).chains.append(Chain(end.output, chain))
    for factory in factories:
        if factory.guid not in covered:
            level = factory.raw.get("populationLevel")
            tiers.setdefault(level, TierGroup(level)).chains.append(Chain(factory.output, [factory]))

    def tier_key(group: TierGroup) -> tuple[int, int]:
        level = data.levels.get(group.level or -1)
        return (0, level.get("tier", 0)) if level else (1, 0)

    return sorted(tiers.values(), key=tier_key)


def is_real_item(item: dict[str, Any]) -> bool:
    """Skip debug/placeholder items (names like "$Quest Reward Official")."""
    name = ((item.get("loca") or {}).get("english") or item.get("name") or "").strip()
    return bool(name) and not name.startswith("$") and "placeholder" not in name.lower()


def items_for(data: GameData, target: int) -> list[dict[str, Any]]:
    """Items whose regular or heroic (island-wide) effect reaches the building - whatever they do there (productivity,
    attributes, area effects in its radius, ...)."""
    result = []
    for item in data.items.values():
        if not is_real_item(item):
            continue
        heroic = item.get("heroicEffect") or {}
        direct = target in item["effect"]["targets"] and (item["effect"]["buffs"] or (item.get("boost") or {}).get("buffs"))
        if direct or (heroic.get("buffs") and target in heroic.get("targets", [])):
            result.append(item)
    return result


# ---------------------------------------------------------------------- religion


PRODUCTIVITY_KEYS = {"productivity", "productivityFactor", "moduleLimitPercent"}


def patrons_for(data: GameData, target: int, productivity: bool = False) -> list[int]:
    """Patrons whose local effects (island patron) reach the building; ``productivity``: only those raising its
    productivity (not the ones that only give attributes)."""
    result = []
    for guid, patron in data.patrons.items():
        for entry in patron["localEffects"]:
            effect = data.effects.get(entry["effect"])
            if not effect or target not in effect["targets"]:
                continue
            calcs = [(data.buffs.get(b) or {}).get("calc") or {} for b in effect["buffs"]]
            if not productivity or any(PRODUCTIVITY_KEYS & set(c) for c in calcs):
                result.append(guid)
                break
    return result


def patron_productivity(data: GameData, patron: int, target: int, devotion: float) -> float:
    """Productivity (%) the patron's local effects add to the building at this devotion."""
    total = 0.0
    for entry in data.patrons[patron]["localEffects"]:
        effect = data.effects.get(entry["effect"])
        if not effect or target not in effect["targets"]:
            continue
        scale = Engine.patron_scale(entry["milestones"], devotion)
        for buff in effect["buffs"]:
            total += scale * ((data.buffs.get(buff) or {}).get("calc") or {}).get("productivity", 0.0)
    return total


def wonder_unlocks(data: GameData) -> dict[int, int]:
    """Asset (module, building, ...) -> the patron whose wonder unlocks it."""
    return data.wonder_unlocks


class SandboxEngine(Engine):
    """The engine with the sandbox's wonders instead of those reached on the plan's islands, and the city status the
    player chose per region instead of the one the (few) residences of the sandbox would reach."""

    def __init__(
        self,
        data: GameData,
        plan: Plan,
        wonders: set[int],
        city_status: dict[str, int] | None = None,
        romanization: dict[str, float] | None = None,
    ):
        super().__init__(data, plan, round_buildings=False)
        self.wonders = wonders
        self.city_status = city_status or {}
        self.region_romanization = romanization or {}  # region -> romanization (%) chosen next to the city status

    def active_wonder_patrons(self) -> list[int]:
        return [p for p in self.data.patrons if p in self.wonders]

    def chosen_city_status(self, region: str | None) -> dict[str, Any] | None:
        guid = self.city_status.get(region or "")
        return next((s for s in self.data.city_status.get(region or "", []) if s["guid"] == guid), None)

    def _city_status(self, region: str | None, levels: list[LevelResult]) -> tuple[dict[str, Any] | None, dict[str, Any] | None, float]:
        return self.chosen_city_status(region), None, 0.0

    def romanization(self, island: IslandPlan | None, levels: list[LevelResult]) -> float:
        region = self.data.session_region(island.session) if island else None
        return self.romanization_of(region)

    def romanization_of(self, region: str | None) -> float:
        return max(0.0, min(1.0, self.region_romanization.get(region or "", 0.0) / 100.0))


def city_status_attributes(engine: Engine, status: dict[str, Any] | None, level: int) -> dict[str, float]:
    """Per residence of the tier: what the city status gives (negative values with the difficulty's factor)."""
    if not status:
        return {}
    data = engine.data
    region = (data.levels[level].get("regions") or [None])[0]
    romanization = engine.romanization_of(region) if isinstance(engine, SandboxEngine) else 0.0
    result: dict[str, float] = {}
    for attribute, value in cs.blended(status, region, romanization).items():
        result[attribute] = value * engine.negative_attribute_factor(attribute) if value < 0 else value
    return result


def strip_building_residents(engine: Engine, level: LevelResult) -> LevelResult:
    """Only what the residences themselves hold: without the inhabitants of the production and public buildings that
    supply their needs (the engine counts them as residents of the tier)."""
    if level.building_residents:
        level.residents -= level.building_residents
        level.attributes["Population"] = level.attributes.get("Population", 0.0) - level.building_residents
        level.building_residents = 0.0
        level.workforce_supply = engine._workforce_supply(level)
    return level


# ---------------------------------------------------------------------- evaluation


@dataclass
class FactoryResult:
    boost: Boost
    count: int
    productivity: float  # %
    cycle: float  # seconds per output at this productivity
    output: float  # t/min of the building's good (all buildings, incl. extra goods of the same kind)
    extra: dict[int, float]  # other goods produced additionally: product -> t/min
    inputs: list[tuple[int, float]]  # (product, t/min) incl. fuel and the inputs of a module (silo: grain)
    workforce: int | None
    workforce_amount: float  # all buildings
    workforce_base: float
    money: float  # maintenance of all buildings
    money_base: float
    tiles: float  # per building incl. fields and free area
    patron: int | None = None  # the island patron the building was evaluated with

    @property
    def workforce_per_ton(self) -> float:
        return self.workforce_amount / self.output if self.output > 1e-9 else 0.0

    @property
    def extra_amount(self) -> float:
        """t/min produced as additional output (other goods and the extra goods of the same kind)."""
        same = self.output * self.boost.extra_same / (1.0 + self.boost.extra_same)
        return same + sum(self.extra.values())


def evaluate_factory(engine: Engine, island: IslandPlan, factory: Factory, settings: FactorySettings, count: int) -> FactoryResult:
    # the island with these settings in place: the heroic (island-wide) effects of the items count as well
    island = replace(island, factories={**island.factories, factory.guid: settings})
    boost = engine.boost(island, factory, settings)
    regular = factory.per_minute * boost.factor * count
    inputs: dict[int, float] = {}
    for product, amount in engine.factory_inputs(factory, boost):
        inputs[product] = inputs.get(product, 0.0) + regular / factory.output_amount * amount
    if factory.raw.get("needsFuel") and engine.data.fuel:
        fuel = engine.data.fuel["product"]
        inputs[fuel] = inputs.get(fuel, 0.0) + engine.fuel_per_building(factory, boost) * count
    module = engine.silo_for(factory) if settings.silo else None
    if module and module.get("cycleTime"):
        # the module works on its own cycle (a silo burns 1 grain every 300 s), whatever the building produces
        for entry in module.get("inputs") or []:
            inputs[entry["product"]] = inputs.get(entry["product"], 0.0) + entry["amount"] * 60.0 / module["cycleTime"] * count
    workforce, per_building = engine.workforce_per_building(factory, boost)
    _, base_workforce = engine.workforce_per_building(factory, Boost())
    tiles = engine.factory_tiles(factory, boost)
    return FactoryResult(
        boost=boost,
        count=count,
        productivity=boost.percent,
        cycle=factory.cycle_time / boost.factor if boost.factor > 0 else 0.0,
        output=regular * (1.0 + boost.extra_same),
        extra={p: regular * share for p, share in boost.extra_other.items() if share > 0},
        inputs=list(inputs.items()),
        workforce=workforce,
        workforce_amount=per_building * count,
        workforce_base=base_workforce * count,
        money=engine.money_per_building(factory, boost) * count,
        money_base=engine.money_per_building(factory, Boost()) * count,
        tiles=sum(tiles.values()),
        patron=island.patron,
    )


@dataclass
class Part:
    """One contribution to a value: where it comes from and how much."""

    source: str  # "base", "tech", "patron", "item", "heroic", "festival", ... (see Engine sources)
    guid: int | None
    value: float


@dataclass
class ProductivityBreakdown:
    base: float  # the building's base productivity (100 %)
    base_parts: list[Part]  # added to the base (more fields: Ceres)
    parts: list[Part]  # productivity buffs (+x %)
    factors: list[Part]  # multipliers (Ashfall x0.25) incl. the fertility share
    total: float


def productivity_breakdown(data: GameData, factory: Factory, boost: Boost) -> ProductivityBreakdown:
    base = float(factory.raw.get("baseProductivity") or 100.0)
    base_parts: list[Part] = []
    parts: list[Part] = []
    factors: list[Part] = []
    for applied in boost.applied:
        if applied.source == "manual":
            continue
        calc = (data.buffs.get(applied.buff) or {}).get("calc") or {}
        if calc.get("productivity"):
            parts.append(Part(applied.source, applied.source_guid, applied.scale * calc["productivity"]))
        if calc.get("moduleLimitPercent"):
            base_parts.append(Part(applied.source, applied.source_guid, applied.scale * calc["moduleLimitPercent"]))
        if calc.get("productivityFactor"):
            factors.append(Part(applied.source, applied.source_guid, max(0.0, 1.0 + applied.scale * calc["productivityFactor"] / 100.0)))
    if boost.fertility < 1.0:
        factors.append(Part("fertility", factory.raw.get("neededFertility"), boost.fertility))
    return ProductivityBreakdown(base, base_parts, parts, factors, boost.percent)


@dataclass
class AttributePart:
    attribute: str
    radius: bool  # given to the buildings / residences in the building's radius (not to the building itself)
    part: Part


def factory_attributes(engine: Engine, island: IslandPlan, factory: Factory, settings: FactorySettings) -> list[AttributePart]:
    """Attributes of one building (its own, e.g. -Happiness of a tannery, and buffs on it) and those it gives to its
    radius (area effects granted by festivals, wonders, items: Prestige around animal farms, ...)."""
    island = replace(island, factories={**island.factories, factory.guid: settings})
    result = [
        AttributePart(attribute, False, Part("base", factory.guid, value))
        for attribute, value in (factory.raw.get("attributes") or {}).items()
        if attribute != "Population" and value
    ]
    for source in engine.factory_sources(island, factory, settings):
        for buff in source.buffs:
            calc = (engine.data.buffs.get(buff) or {}).get("calc") or {}
            for attribute, value in (calc.get("attributes") or {}).items():
                result.append(AttributePart(attribute, False, Part(source.source, source.guid, source.scale * value)))
            area = engine.data.effects.get(calc.get("functionalEffect") or -1)
            for inner in area["buffs"] if area else []:
                for attribute, value in ((engine.data.buffs.get(inner) or {}).get("calc") or {}).get("attributes", {}).items():
                    result.append(AttributePart(attribute, True, Part(source.source, source.guid, source.scale * value)))
    return result


def residence_trial(
    island: IslandPlan, level: int, items: list[ItemSlot], effects: list[int], count: int, disabled: list[int] | None = None
) -> IslandPlan:
    """The island with only this tier's residences, these items in a villa / officium in range, the area effects and
    the needs the player supplies (all but ``disabled``)."""
    return replace(
        island,
        residences={level: count},
        disabled_needs={level: list(disabled)} if disabled else {},
        residence_items=list(items),
        villa_coverage=100.0,
        residence_effects={level: {e: 100.0 for e in effects}} if effects else {},
        public_coverages={},
        public_coverage=100.0,
        extra_demand={},
        supplied_by={},
    )


def evaluate_residence(
    engine: Engine,
    island: IslandPlan,
    level: int,
    items: list[ItemSlot],
    effects: list[int],
    count: int,
    disabled: list[int] | None = None,
) -> LevelResult | None:
    """The tier's residences with these items in range, the area effects and the needs supplied (all but
    ``disabled``)."""
    result = engine.solve_island(residence_trial(island, level, items, effects, count, disabled))
    found = next((lvl for lvl in result.levels if lvl.level == level), None)
    return strip_building_residents(engine, found) if found is not None else None


def residence_breakdown(engine: Engine, trial: IslandPlan, result: LevelResult) -> dict[str, list[Part]]:
    """Where the tier's values come from (all residences): "residents", "workforce" and every attribute ("Money",
    "Happiness", ...). Parts: the supplied needs (source "need"), the buffs of items, patrons, discoveries, effects
    (their source), the inhabitants of production and public buildings ("buildings") and the rest ("rest": city
    status, public buildings in range) - the parts add up to the totals of ``result``."""
    data = engine.data
    level = data.levels[result.level]
    residence = data.residence_by_level[result.level]
    houses = float(result.houses)
    rboost = engine.residence_boost(trial, residence["guid"])
    disabled = set(trial.disabled_needs.get(result.level, []))
    parts: dict[str, list[Part]] = {}

    def add(key: str, part: Part) -> None:
        if abs(part.value) > 1e-9:
            parts.setdefault(key, []).append(part)

    supplied: set[int] = set()
    for entry in residence["needs"]:
        need = data.needs.get(entry["need"])
        if not need or need["guid"] in disabled:
            continue
        share = rboost.additional_needs.get(need["guid"], 0.0) if entry["onlyThroughBuff"] else 1.0
        if need["isPublicService"] and need["guid"] not in engine.wonder_needs:
            share *= engine.public_share(trial, result.level, engine.public_building_of_need.get(need["guid"]))
        if share <= 0:
            continue
        supplied.add(need["product"])
        add("residents", Part("need", need["guid"], share * need.get("residents", 0.0) * houses))
        for attribute, value in need.get("attributes", {}).items():
            if attribute != "Population":
                add(attribute, Part("need", need["guid"], share * value * houses))
    factor = level.get("populationToWorkforceFactor", 0.0)
    house_residents = result.residents - result.building_residents
    # a percentage's share of a total: the percentages apply to the sum of everything else
    percent_total = dict(rboost.attributes_percent)
    totals_after = {"residents": house_residents, **{a: v for a, v in result.attributes.items() if a != "Population"}}
    for applied in rboost.applied:
        calc = (data.buffs.get(applied.buff) or {}).get("calc") or {}
        for attribute, value in (calc.get("attributes") or {}).items():
            add(
                "residents" if attribute == "Population" else attribute,
                Part(applied.source, applied.source_guid, applied.scale * value * houses),
            )
        for attribute, value in (calc.get("attributesPercent") or {}).items():
            key = "residents" if attribute == "Population" else attribute
            total = totals_after.get(key, 0.0)
            share = applied.scale * value / (100.0 + percent_total.get(attribute, 0.0))
            add(key, Part(applied.source, applied.source_guid, total * share))
        need_attributes = calc.get("needAttributes") or {}
        if set(need_attributes.get("products") or []) & supplied:
            for attribute, value in (need_attributes.get("attributes") or {}).items():
                key = "residents" if attribute == "Population" else attribute
                add(key, Part(applied.source, applied.source_guid, applied.scale * value * houses))
        if calc.get("workforceModifier"):
            add(
                "workforce",
                Part(applied.source, applied.source_guid, house_residents * factor * applied.scale * calc["workforceModifier"] / 100.0),
            )
    add("residents", Part("buildings", None, result.building_residents))
    add("workforce", Part("residents", None, house_residents * factor))
    add("workforce", Part("buildings", None, result.building_residents * factor))
    region = data.session_region(trial.session)
    status = engine._city_status(region, [result])[0]
    for attribute, value in city_status_attributes(engine, status, result.level).items():
        add(attribute, Part("cityStatus", status["guid"] if status else None, value * houses))
    totals = {"residents": result.residents, "workforce": result.workforce_supply}
    totals.update({a: v for a, v in result.attributes.items() if a != "Population"})
    for key, total in totals.items():
        rest = total - sum(part.value for part in parts.get(key, []))
        add(key, Part("rest", None, rest))
    return parts


def public_buildings_for(data: GameData, residence: dict[str, Any], region: str) -> list[dict[str, Any]]:
    """Public buildings of the region whose area effect reaches the tier although it does not need them (a temple
    near Plebeian houses: +2 residents, +6 Belief). Buildings of the tier's own needs count through the needs."""
    needs = {e["need"] for e in residence["needs"]}
    result = []
    for service in data.infrastructure.get("publicServices", []):
        if region not in (service.get("regions") or [region]) or needs & set(service.get("providedNeeds") or []):
            continue
        if any(residence["guid"] in effect["targets"] for effect in service.get("attributeEffects") or []):
            result.append(service)
    return result


def public_building_attributes(service: dict[str, Any], residence: int) -> dict[str, float]:
    """Per residence: what the public building gives a residence in its range."""
    result: dict[str, float] = {}
    for effect in service.get("attributeEffects") or []:
        if residence in effect["targets"]:
            for attribute, value in (effect.get("attributes") or {}).items():
                result[attribute] = result.get(attribute, 0.0) + value
    return result


def add_public_buildings(engine: Engine, level: LevelResult, services: list[dict[str, Any]]) -> dict[str, list[Part]]:
    """The residences are in range of these public buildings: their residents, workforce and attributes grow (the
    engine only counts public buildings of supplied needs). Returns the parts for the breakdown."""
    residence = engine.data.residence_by_level[level.level]["guid"]
    houses = float(level.houses)
    parts: dict[str, list[Part]] = {}
    for service in services:
        for attribute, value in public_building_attributes(service, residence).items():
            if attribute == "Population":
                before = level.workforce_supply
                level.residents += value * houses
                level.per_house["public"] = level.per_house.get("public", 0.0) + value
                level.workforce_supply = engine._workforce_supply(level)
                parts.setdefault("residents", []).append(Part("public", service["guid"], value * houses))
                parts.setdefault("workforce", []).append(Part("public", service["guid"], level.workforce_supply - before))
            else:
                level.attributes[attribute] = level.attributes.get(attribute, 0.0) + value * houses
                parts.setdefault(attribute, []).append(Part("public", service["guid"], value * houses))
    return parts


def residence_relevant(data: GameData, buffs: list[int], residence: dict[str, Any]) -> bool:
    """Do these buffs change anything for the residence? Bonuses for a need it does not have (e.g. +Happiness from a
    theatre for a tier without theatres) or for goods it does not consume do not."""
    needs = [data.needs[e["need"]] for e in residence["needs"] if e["need"] in data.needs]
    requested = {n["product"] for n, e in zip(needs, residence["needs"], strict=False) if not e["onlyThroughBuff"]}
    need_guids = {n["guid"] for n in needs}
    consumed = {n["product"] for n in needs if not n["isPublicService"]}
    for buff in buffs:
        calc = (data.buffs.get(buff) or {}).get("calc") or {}
        if calc.get("consumptionModifier") or calc.get("workforceModifier") or calc.get("additionalWorkforces"):
            return True
        if any(v for v in (calc.get("attributes") or {}).values()):
            return True
        if any(e.get("product") in consumed for e in calc.get("goodConsumption") or []):
            return True
        if need_guids & set(calc.get("additionalNeeds") or []) or need_guids & set(calc.get("providedNeeds") or []):
            return True
        need_attributes = calc.get("needAttributes") or {}
        if need_attributes.get("attributes") and requested & set(need_attributes.get("products") or []):
            return True
    return False


# ---------------------------------------------------------------------- suggestions

SUGGESTIONS = ("productivity", "maintenance", "extra")


SUGGESTION_VERSION = 2  # raised when the rules change: stored suggestions are made anew
RARITY_ORDER = ("Mythic", "Unique", "Legendary", "Epic", "Rare", "Uncommon", "Common")


def suggest_setups(
    engine: Engine, island: IslandPlan, factory: Factory, base: FactorySettings, slots: int
) -> list[tuple[str, list[ItemSlot]]]:
    """Up to three item setups for the building:

    - "productivity": the highest output,
    - "maintenance": the lowest maintenance (money and workforce per ton),
    - "extra": the most extra goods and heroic items - only if the building has such items.

    The first two use no heroic items. Every item is tried alone (regular effect) and the best ones are combined
    (productivity, extra goods and maintenance of different items add up). Free slots are filled with items that
    change neither output nor maintenance there (attributes, area effects, ...; the rarest first), so no slot stays
    empty while such an item is left."""
    data = engine.data
    plain = evaluate_factory(engine, island, factory, base, 1)

    def cost(result: FactoryResult) -> float:
        if result.output <= 1e-9:
            return float("inf")
        total = 0.0
        if plain.money > 0:
            total += (result.money / result.output) / (plain.money / plain.output)
        if plain.workforce_amount > 0:
            total += (result.workforce_amount / result.output) / (plain.workforce_amount / plain.output)
        return total

    def rarity(item: dict[str, Any]) -> float:
        name = item.get("rarity") or "Common"
        return float(len(RARITY_ORDER) - RARITY_ORDER.index(name)) if name in RARITY_ORDER else 0.0

    scores: dict[str, list[tuple[float, dict[str, Any]]]] = {name: [] for name in SUGGESTIONS}
    output_any: list[tuple[float, dict[str, Any]]] = []  # productivity items incl. heroic ones (extra goods row)
    neutral: list[tuple[float, dict[str, Any]]] = []  # change neither output nor maintenance
    heroic_items: set[int] = set()
    for item in items_for(data, factory.guid):
        trial = replace(base, items=[ItemSlot(item["guid"])])
        result = evaluate_factory(engine, island, factory, trial, 1)
        gain = result.output - plain.output
        saving = cost(plain) - cost(result)
        extra = result.extra_amount - plain.extra_amount
        heroic = bool((item.get("heroicEffect") or {}).get("buffs"))
        if heroic:
            heroic_items.add(item["guid"])
        if gain > 1e-6:
            output_any.append((gain, item))
            if not heroic:
                scores["productivity"].append((gain, item))
        if saving > 1e-6 and not heroic:
            scores["maintenance"].append((saving, item))
        if extra > 1e-6 or heroic:
            scores["extra"].append((extra * 1000.0 + (1.0 if heroic else 0.0) + max(0.0, gain), item))
        if abs(gain) <= 1e-6 and abs(saving) <= 1e-6 and extra <= 1e-6 and not heroic:
            neutral.append((rarity(item), item))

    def pick(ranked: list[tuple[float, dict[str, Any]]], chosen: list[dict[str, Any]]) -> None:
        for _, item in sorted(ranked, key=lambda r: -r[0]):
            if len(chosen) >= slots:
                return
            group = item.get("exclusiveGroup")
            if item in chosen or (group not in (None, "None") and any(c.get("exclusiveGroup") == group for c in chosen)):
                continue
            chosen.append(item)

    suggestions: list[tuple[str, list[ItemSlot]]] = []
    seen: list[set[int]] = []
    for name in SUGGESTIONS:
        chosen: list[dict[str, Any]] = []
        pick(scores[name], chosen)
        if not chosen:
            continue  # e.g. no extra goods or heroic items for this building: no third row
        if name == "extra":
            pick(output_any, chosen)
        pick(neutral, chosen)
        guids = {i["guid"] for i in chosen}
        if guids not in seen:
            seen.append(guids)
            suggestions.append((name, [ItemSlot(i["guid"]) for i in chosen]))
    return suggestions


# ---------------------------------------------------------------------- state


@dataclass
class Setup:
    items: list[ItemSlot] = field(default_factory=list)
    name: str = ""  # a suggestion ("productivity", "maintenance", "extra") or empty

    def to_json(self) -> dict[str, Any]:
        return {"items": [[s.item, s.boosted] for s in self.items], "name": self.name}

    @staticmethod
    def from_json(raw: Any) -> Setup:
        if isinstance(raw, dict):
            return Setup([ItemSlot(int(i), bool(b)) for i, b in raw.get("items") or []], str(raw.get("name") or ""))
        return Setup([ItemSlot(int(i), bool(b)) for i, b in raw or []])


@dataclass
class BuildingSetups:
    """Item setups of one production building or residence tier; the other boosts (aqueduct, module, buildings in
    range, the island patron) apply to every setup."""

    setups: list[Setup] = field(default_factory=lambda: [Setup()])
    favourite: int | None = None
    count: int = 1
    aqueduct: bool = False
    silo: bool = False
    effects: list[int] = field(default_factory=list)  # area effects of other buildings (and for residences)
    building_effects: list[int] = field(default_factory=list)  # granaries
    disabled_needs: list[int] = field(default_factory=list)  # residences: needs the player does not supply
    public_buildings: list[int] = field(default_factory=list)  # residences: public buildings in range without the need
    patron: int = AUTO  # island patron: AUTO, NO_PATRON or a patron GUID
    suggested: int = 0  # SUGGESTION_VERSION the suggested setups were made with (0: never)
    suggested_slots: int = 0  # the item slots they were made for

    def to_json(self) -> dict[str, Any]:
        return {
            "setups": [s.to_json() for s in self.setups],
            "favourite": self.favourite,
            "count": self.count,
            "aqueduct": self.aqueduct,
            "silo": self.silo,
            "effects": self.effects,
            "buildingEffects": self.building_effects,
            "disabledNeeds": self.disabled_needs,
            "publicBuildings": self.public_buildings,
            "patron": self.patron,
            "suggested": self.suggested,
            "suggestedSlots": self.suggested_slots,
        }

    @staticmethod
    def from_json(raw: dict[str, Any], count: int = 1) -> BuildingSetups:
        setups = [Setup.from_json(s) for s in raw.get("setups") or []] or [Setup()]
        favourite = raw.get("favourite")
        return BuildingSetups(
            setups=setups,
            favourite=favourite if isinstance(favourite, int) and 0 <= favourite < len(setups) else None,
            count=max(1, int(raw.get("count") or count)),
            aqueduct=bool(raw.get("aqueduct")),
            silo=bool(raw.get("silo")),
            effects=[int(e) for e in raw.get("effects") or []],
            building_effects=[int(e) for e in raw.get("buildingEffects") or []],
            disabled_needs=[int(e) for e in raw.get("disabledNeeds") or []],
            public_buildings=[int(e) for e in raw.get("publicBuildings") or []],
            patron=int(raw.get("patron", AUTO)),
            suggested=int(raw.get("suggested") or 0),  # older versions stored True (= 1)
            suggested_slots=int(raw.get("suggestedSlots") or 0),
        )


RESIDENCE_COUNT = 1  # default number of residences of a tier


class SandboxState:
    """Everything the sandbox stores (``settings["hub_production"]``)."""

    def __init__(self, data: GameData, raw: dict[str, Any] | None = None):
        self.data = data
        raw = raw if isinstance(raw, dict) else {}
        self.villa = bool(raw.get("villa"))
        self.prestige = float(raw.get("prestige") or 0.0)
        self.use_plan = bool(raw.get("usePlan", True))
        self.plan = Plan.from_json(raw["plan"]) if isinstance(raw.get("plan"), dict) else Plan(name="sandbox")
        self.devotion: dict[int, float] = {int(k): float(v) for k, v in (raw.get("devotion") or {}).items()}
        self.wonders: set[int] = {int(p) for p in raw.get("wonders") or []}
        # region -> chosen city status (residences tab); none: no city status effects
        self.city_status: dict[str, int] = {str(k): int(v) for k, v in (raw.get("cityStatus") or {}).items()}
        # region -> romanization (%) of the sandbox islands: blends the city status sets (Albion, Aegyptus)
        self.romanization: dict[str, float] = {str(k): float(v) for k, v in (raw.get("romanization") or {}).items()}
        self.factories = {int(k): BuildingSetups.from_json(v) for k, v in (raw.get("factories") or {}).items()}
        self.residences = {int(k): BuildingSetups.from_json(v, RESIDENCE_COUNT) for k, v in (raw.get("residences") or {}).items()}

    def to_json(self) -> dict[str, Any]:
        return {
            "villa": self.villa,
            "prestige": self.prestige,
            "usePlan": self.use_plan,
            "plan": self.plan.to_json(),
            "devotion": {str(k): v for k, v in self.devotion.items() if v},
            "wonders": sorted(self.wonders),
            "cityStatus": self.city_status,
            "romanization": self.romanization,
            "factories": {str(k): v.to_json() for k, v in self.factories.items()},
            "residences": {str(k): v.to_json() for k, v in self.residences.items()},
        }

    def island(self, region: str) -> IslandPlan:
        """The sandbox island of a region (island effects, splendour; the patron is chosen per building)."""
        found = next((i for i in self.plan.islands if self.data.session_region(i.session) == region), None)
        if found is None:
            session = next((s["guid"] for s in self.data.playable_sessions() if s.get("regionId") == region), None)
            found = IslandPlan(name=region, session=session or next(iter(self.data.sessions)))
            self.plan.islands.append(found)
        return found

    def with_patron(self, region: str, patron: int | None) -> IslandPlan:
        """The region's island worshipping ``patron`` with the sandbox's devotion to it."""
        if not patron:
            return replace(self.island(region), patron=None, devotion=0.0)
        return replace(self.island(region), patron=patron, devotion=self.devotion.get(patron, 0.0))

    def engine_plan(self, plan: Plan) -> Plan:
        """The sandbox plan (with its own volcano and season settings) and the discoveries, empire effects and the
        difficulty of the calculator's plan."""
        own = self.use_plan
        return replace(
            self.plan,
            techs=list(plan.techs) if own else [],
            tech_counts=dict(plan.tech_counts) if own else {},
            global_effects=list(plan.global_effects) if own else [],
            difficulty=dict(plan.difficulty),
        )

    def engine(self, plan: Plan) -> SandboxEngine:
        return SandboxEngine(self.data, self.engine_plan(plan), self.wonders, self.city_status, self.romanization)

    def slots(self, region: str | None, plan: Plan) -> int:
        """Item slots of the chosen building (Officium: discoveries of the calculator's plan / Research Planner)."""
        if self.villa:
            return villa_slots(self.data, region, self.prestige)[0]
        return officium_slots(self.data, region, plan.techs)[0]

    def unlocked(self, asset: int | None) -> bool:
        """Modules (and other assets) a patron wonder unlocks are only there with that wonder built."""
        patron = wonder_unlocks(self.data).get(asset or -1)
        return patron is None or patron in self.wonders

    def factory(self, guid: int) -> BuildingSetups:
        if guid not in self.factories:
            self.factories[guid] = BuildingSetups()
        return self.factories[guid]

    def residence(self, level: int) -> BuildingSetups:
        if level not in self.residences:
            self.residences[level] = BuildingSetups(count=RESIDENCE_COUNT)
        return self.residences[level]

    def settings(self, engine: Engine, factory: Factory, setup: Setup, slots: int) -> FactorySettings:
        setups = self.factory(factory.guid)
        module = engine.silo_for(factory)
        return FactorySettings(
            items=list(setup.items[:slots]),
            aqueduct=setups.aqueduct,
            silo=setups.silo and module is not None and self.unlocked(module["guid"]),
            effects=list(setups.effects),
            building_effects=list(setups.building_effects),
        )

    def factory_patron(self, engine: Engine, factory: Factory, region: str) -> int | None:
        """The building's island patron: the chosen one, or (auto) among the patrons raising its productivity the one
        with the highest output at the sandbox's devotion (none if no patron adds output)."""
        setups = self.factory(factory.guid)
        if setups.patron != AUTO:
            return setups.patron or None
        base = self.settings(engine, factory, Setup(), 0)
        best: tuple[float, int | None] | None = None
        for patron in [None, *patrons_for(self.data, factory.guid, productivity=True)]:
            if patron is not None and not self.devotion.get(patron):
                continue
            output = round(evaluate_factory(engine, self.with_patron(region, patron), factory, base, 1).output, 9)
            if best is None or output > best[0]:
                best = (output, patron)
        return best[1] if best else None

    def residence_patron(self, engine: Engine, level: int, region: str) -> int | None:
        """The tier's island patron: the chosen one, or (auto) the one with the most residents, then income."""
        setups = self.residence(level)
        if setups.patron != AUTO:
            return setups.patron or None
        residence = self.data.residence_by_level[level]["guid"]
        best: tuple[float, float, int | None] | None = None
        for patron in [None, *patrons_for(self.data, residence)]:
            if patron is not None and not self.devotion.get(patron):
                continue
            result = evaluate_residence(
                engine, self.with_patron(region, patron), level, [], setups.effects, setups.count, setups.disabled_needs
            )
            if result is None:
                continue
            key = (round(result.residents, 6), result.attributes.get("Money", 0.0))
            if best is None or key > best[:2]:
                best = (*key, patron)
        return best[2] if best else None

    def copy_from_plan(self, plan: Plan, active_wonders: list[int]) -> None:
        """Religion, island effects, splendour, volcano and seasons of the plan: the dominant patron, the highest
        devotion per patron, the wonders built and per region the effects of the plan's first island there."""
        self.plan.dominant_patron = plan.dominant_patron
        self.plan.volcano = replace(plan.volcano, effects=list(plan.volcano.effects), durations=dict(plan.volcano.durations))
        self.plan.seasons = replace(plan.seasons, unlocks=list(plan.seasons.unlocks))
        self.wonders = set(active_wonders)
        self.devotion = {}
        for island in plan.islands:
            if island.patron:
                self.devotion[island.patron] = max(self.devotion.get(island.patron, 0.0), island.devotion)
        copied: set[str] = set()
        for island in plan.islands:
            region = self.data.session_region(island.session)
            if region is None or region in copied:
                continue
            copied.add(region)
            own = self.island(region)
            own.island_effects = list(island.island_effects)
            own.wonders = {k: replace(v) for k, v in island.wonders.items()}
            own.island_size = island.island_size

    def favourite_boosts(self, engine: Engine, region: str, plan: Plan) -> dict[int, Boost]:
        """Boost per factory of the region with its favourite setup (buildings without one: no items)."""
        slots = self.slots(region, plan)
        result: dict[int, Boost] = {}
        for guid, setups in self.factories.items():
            factory = self.data.factories.get(guid)
            if factory is None or region not in factory.regions:
                continue
            setup = setups.setups[setups.favourite] if setups.favourite is not None else Setup()
            settings = self.settings(engine, factory, setup, slots)
            island = replace(self.with_patron(region, self.factory_patron(engine, factory, region)), factories={guid: settings})
            result[guid] = engine.boost(island, factory, settings)
        return result
