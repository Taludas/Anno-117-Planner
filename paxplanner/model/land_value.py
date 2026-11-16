"""What the tiles of a production chain would hold as houses (Workshop → Tiles per product → Goods).

Every region has a reference: a residence tier and the needs its houses get there (by default only public buildings
and wonders), plus the splendour ranks of the Amphitheatre and the Hippodrome. That gives the residents one tile of
houses holds in the region. A chain's tiles cost the residents houses would hold in the region each building stands
in; the chain pays off where the need adds more residents than that.

``cheapest_chain`` builds every step of a chain in the region where its tiles cost the fewest residents (the final
building too, unless a region is given for it), with that region's boosts."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from paxplanner.model.engine import Boost, ChainNode, Engine
from paxplanner.model.gamedata import Factory, GameData
from paxplanner.model.project import IslandPlan

# region -> the island a chain is built on there and the boosts that replace its own (None: the island's)
Context = Callable[[str], tuple[IslandPlan, "dict[int, Boost] | None"]]
# tiles of one production building incl. its warehouse share and streets
BuildingTiles = Callable[[Factory, Boost], float]


@dataclass
class Reference:
    """Houses instead of a chain in one region: a tier, the needs its houses get and what that holds."""

    region: str
    level: int
    disabled: list[int]  # needs of the tier the houses don't get
    residents: float  # per house: the ticked needs and the splendour of the wonders they get
    splendour: float  # of which from splendour ranks
    tiles: float  # per house incl. its street share
    items: float = 0.0  # of the residents, from items in range (best possible)
    item_flat: dict[int, float] = field(default_factory=dict)  # item -> residents per house
    item_percent: dict[int, float] = field(default_factory=dict)  # item -> % more residents per house

    @property
    def per_tile(self) -> float:
        return self.residents / self.tiles if self.tiles > 0 else 0.0


def default_disabled(data: GameData, level: int) -> list[int]:
    """Everything but public buildings and wonders: houses supplied only with what needs no production chain."""
    residence = data.residence_by_level.get(level) or {}
    return [e["need"] for e in residence.get("needs", []) if not (data.needs.get(e["need"]) or {}).get("isPublicService")]


def splendour_attributes(data: GameData, guid: int, rank: int, residence: int, needs: Iterable[int]) -> dict[str, float]:
    """What the splendour rank of a wonder (Amphitheatre, Hippodrome) adds to a residence in its range: the rank's own
    effects replace the lower ones, the extra rewards of every reached rank stay; attributes of supplied residences
    need its service (``needs``: the tier's needs the wonder serves)."""
    wonder = data.wonders.get(guid)
    if not wonder or rank <= 0:
        return {}
    reached = wonder["ranks"][:rank]
    products = {data.needs.get(n, {}).get("product") for n in needs}
    result: dict[str, float] = {}
    for effect_guid in [*reached[-1]["effects"], *(r.get("additionalEffect") for r in reached)]:
        effect = data.effects.get(effect_guid) if effect_guid else None
        for buff in (effect or {}).get("buffs", []):
            calc = (data.buffs.get(buff) or {}).get("calc") or {}
            if effect and residence in effect.get("targets", []):
                for attribute, value in (calc.get("attributes") or {}).items():
                    result[attribute] = result.get(attribute, 0.0) + value
            supplied = calc.get("needAttributes") or {}
            if products & set(supplied.get("products") or []):
                for attribute, value in (supplied.get("attributes") or {}).items():
                    result[attribute] = result.get(attribute, 0.0) + value
    return result


def house_residents(data: GameData, level: int, disabled: Iterable[int], ranks: dict[int, int]) -> tuple[float, float]:
    """Residents of one house of the tier with the needs not ``disabled`` and the splendour ``ranks`` (wonder GUID ->
    rank) of the wonders whose need it gets: (all, of which from splendour)."""
    residence = data.residence_by_level.get(level) or {}
    off = set(disabled)
    ticked = [e["need"] for e in residence.get("needs", []) if e["need"] not in off and not e["onlyThroughBuff"]]
    residents = sum((data.needs.get(n) or {}).get("residents", 0.0) for n in ticked)
    splendour = 0.0
    services = {s["guid"]: s for s in data.infrastructure.get("publicServices", [])}
    for guid, rank in ranks.items():
        served = [n for n in (services.get(guid) or {}).get("providedNeeds") or [] if n in ticked]
        if served and rank > 0:
            splendour += splendour_attributes(data, guid, rank, residence.get("guid", -1), served).get("Population", 0.0)
    return residents + splendour, splendour


def reference(
    data: GameData,
    region: str,
    stored: dict[str, Any] | None,
    ranks: dict[int, int],
    house_tiles: Callable[[int], float],
) -> Reference | None:
    """The region's reference: the stored tier and ticks, else the tier whose houses hold the most residents per tile
    with public buildings and wonders only."""
    levels = [lvl["guid"] for lvl in data.levels_for_region(region) if lvl["guid"] in data.residence_by_level]
    if not levels:
        return None

    def build(level: int, disabled: list[int]) -> Reference:
        residents, splendour = house_residents(data, level, disabled, ranks)
        return Reference(region, level, disabled, residents, splendour, house_tiles(level))

    stored = stored or {}
    level = stored.get("level")
    if isinstance(level, int) and level in levels:
        disabled = stored.get("disabled")
        return build(level, [int(n) for n in disabled] if isinstance(disabled, list) else default_disabled(data, level))
    return max((build(lvl, default_disabled(data, lvl)) for lvl in levels), key=lambda r: r.per_tile)


# ---------------------------------------------------------------------- chains over regions


def on_slot(data: GameData, guid: int) -> bool:
    """A building where no house could stand, so its tiles cost no residents: on a fixed slot (mountain, river), on
    the coast or in the water (Oyster Bed, Fishing Hut, Salt Ponds) or on Aegyptus' floodplain (riverbank farms) - not
    where it may also stand on normal land. Albion's marsh counts: drained, it holds houses."""
    if guid in data.floodplain_factories:  # the riverbank variants of Aegyptus' farms
        return True
    building = data.buildings.get(guid) or {}
    if building.get("mountainBuilding") or building.get("riverBuilding") or building.get("waterBuilding"):
        return True
    terrain = set(building.get("terrain") or [])
    return bool(terrain & {"Coast", "Water", "Embankment"}) and "NormalLand" not in terrain


def input_swaps(data: GameData) -> dict[int, list[tuple[int, dict[int, int | None]]]]:
    """Production building -> the items that swap its inputs and their swaps (old input -> new one, None: dropped),
    e.g. Tiranna: Tyrian Purple -> Pigments in the Loom Weavery."""
    result: dict[int, list[tuple[int, dict[int, int | None]]]] = {}
    for guid, item in data.items.items():
        effect = item.get("effect") or {}
        swaps: dict[int, int | None] = {}
        for buff in effect.get("buffs") or []:
            for replacement in ((data.buffs.get(buff) or {}).get("calc") or {}).get("replaceInputs") or []:
                swaps[replacement["old"]] = replacement.get("new")
        if swaps:
            for target in effect.get("targets") or []:
                result.setdefault(target, []).append((guid, swaps))
    return result


def _buildable(data: GameData, factories: list[Factory]) -> list[Factory]:
    """The types a player can build (build menu or floodplain variant); all if none is."""
    shown = [f for f in factories if f.in_build_menu or f.guid in data.floodplain_factories]
    return shown or factories


@dataclass
class Choice:
    """The cheapest way to make a good: building, region, residents lost per t/min, its boost and swapping item."""

    factory: Factory
    region: str
    lost: float
    boost: Boost
    item: int | None = None
    tiles: float = 0.0  # of its own buildings per t/min: decides between types that cost the same residents


class CheapestChain:
    """Builds chains whose steps stand where their tiles cost the fewest residents (per t/min, so the choice is the
    same for every amount)."""

    def __init__(
        self,
        engine: Engine,
        regions: list[str],
        context: Context,
        per_tile: dict[str, float],
        building_tiles: BuildingTiles,
        swaps: dict[int, list[tuple[int, dict[int, int | None]]]] | None = None,
    ):
        """``swaps``: items that swap a building's inputs (``input_swaps``); a building takes one where it saves
        residents (only the swap counts, not the item's other effects)."""
        self.engine = engine
        self.swaps = swaps or {}
        self.data = engine.data
        self.regions = regions
        self.context = context
        self.per_tile = per_tile
        self.building_tiles = building_tiles
        self._islands: dict[str, tuple[IslandPlan, dict[int, Boost] | None]] = {}
        # product (and the final building's region, if fixed) -> the cheapest way to make it
        self._best: dict[tuple[int, str | None], Choice | None] = {}

    def _island(self, region: str) -> tuple[IslandPlan, dict[int, Boost] | None]:
        if region not in self._islands:
            self._islands[region] = self.context(region)
        return self._islands[region]

    def boost(self, factory: Factory, region: str) -> Boost:
        island, boosts = self._island(region)
        return (boosts or {}).get(factory.guid) or self.engine.boost(island, factory)

    def options(self, product: int, region: str | None = None) -> list[tuple[Factory, str]]:
        """Every building type and region that can make the good (only ``region``, if given)."""
        result = []
        for where in self.regions if region is None else [region]:
            regional = [f for f in self.data.producers_for(product, where) if where in f.regions]
            result += [(f, where) for f in _buildable(self.data, regional)]
        return result

    def cost(self, product: int, region: str | None = None, _seen: frozenset[int] = frozenset()) -> float:
        """Residents the tiles of 1 t/min cost with every step at its cheapest place (0: nobody can make it)."""
        best = self.best(product, region, _seen)
        return best.lost if best else 0.0

    def variants(self, factory: Factory, boost: Boost) -> list[tuple[int | None, Boost]]:
        """The building's boost as it is and with each item swapping its inputs."""
        result: list[tuple[int | None, Boost]] = [(None, boost)]
        for item, swaps in self.swaps.get(factory.guid, []):
            result.append((item, replace(boost, replace_inputs={**boost.replace_inputs, **swaps})))
        return result

    def best(self, product: int, region: str | None = None, _seen: frozenset[int] = frozenset()) -> Choice | None:
        if product in _seen or len(_seen) > 12:
            return None  # a cycle (or a chain too deep): not built
        key = (product, region)
        if key in self._best:
            return self._best[key]
        found: Choice | None = None
        for factory, where in self.options(product, region):
            plain = self.boost(factory, where)
            if plain.fertility <= 0.0 or factory.per_minute <= 0:
                continue
            for item, boost in self.variants(factory, plain):
                regular = 1.0 / (1.0 + boost.extra_same)
                buildings = regular / (factory.per_minute * boost.factor)
                own = buildings * self.building_tiles(factory, boost) * self.per_tile.get(where, 0.0)
                lost = 0.0 if on_slot(self.data, factory.guid) else own
                for input_product, input_amount in self.engine.factory_inputs(factory, boost):
                    lost += regular * input_amount / factory.output_amount * self.cost(input_product, None, _seen | {product})
                if factory.raw.get("needsFuel") and self.data.fuel:
                    fuel = buildings * self.engine.fuel_per_building(factory, boost)
                    lost += fuel * self.cost(self.data.fuel["product"], None, _seen | {product})
                tiles = buildings * self.building_tiles(factory, boost)
                if found is None or lost < found.lost - 1e-9 or (abs(lost - found.lost) <= 1e-9 and tiles < found.tiles - 1e-9):
                    found = Choice(factory, where, lost, boost, item, tiles)
        if not _seen:
            self._best[key] = found  # only results without a cycle cut short are kept
        elif found is not None:
            self._best.setdefault(key, found)
        return found

    def chain(self, product: int, amount: float, region: str | None = None, _seen: frozenset[int] = frozenset()) -> ChainNode:
        """The chain for ``amount`` t/min; ``region``: where the final building stands (the inputs: anywhere)."""
        best = self.best(product, region, _seen)
        if best is None:
            return ChainNode(product, None, amount)
        factory, where, boost = best.factory, best.region, best.boost
        node = ChainNode(product, factory, amount, boost=boost, region=where, item=best.item)
        regular = amount / (1.0 + boost.extra_same)
        node.buildings = regular / (factory.per_minute * boost.factor)
        node.workforce, per_building = self.engine.workforce_per_building(factory, boost)
        node.workforce_amount = node.buildings * per_building
        for input_product, input_amount in self.engine.factory_inputs(factory, boost):
            node.children.append(self.chain(input_product, regular * input_amount / factory.output_amount, None, _seen | {product}))
        if factory.raw.get("needsFuel") and self.data.fuel:
            fuel = self.chain(
                self.data.fuel["product"], node.buildings * self.engine.fuel_per_building(factory, boost), None, _seen | {product}
            )
            fuel.is_fuel = True
            node.children.append(fuel)
        return node


def break_even(steps: list[tuple[float, float]], residences_per_ton: float, need_residents: float) -> int | None:
    """The fewest residences a chain of whole buildings must supply to add more residents than houses on its tiles
    would hold. ``steps``: per building type of the chain, (buildings per t/min, residents one building's tiles cost).
    None: never (the need adds no more residents per t/min than the tiles cost, or none at all).

    Supplying N residences takes N / residences_per_ton t/min; every step is built in whole buildings. Between two
    sizes where a step needs one building more, the gain grows by ``need_residents`` per residence, so only the
    start of each such stretch and the residence where the gain catches up need checking."""
    if need_residents <= 0 or residences_per_ton <= 0:
        return None
    exact = sum(buildings * cost for buildings, cost in steps)
    if residences_per_ton * need_residents <= exact + 1e-9:
        return None
    steps = [(b, c) for b, c in steps if b > 1e-12 and c > 0]
    supplied = 1
    while supplied < 10_000_000:
        tons = supplied / residences_per_ton
        counts = [math.ceil(b * tons - 1e-9) for b, _ in steps]
        short = sum(n * c for n, (_, c) in zip(counts, steps, strict=True)) - supplied * need_residents
        if short <= 1e-9:
            return supplied
        # the next size at which some step needs another building
        following = min(
            (math.floor(n * residences_per_ton / b + 1e-9) + 1 for n, (b, _) in zip(counts, steps, strict=True)), default=supplied + 1
        )
        caught_up = supplied + math.ceil(short / need_residents - 1e-9)
        if caught_up < following:
            return caught_up
        supplied = max(following, supplied + 1)
    return None


@dataclass
class LandValue:
    """A chain against houses on its tiles, per t/min of the good."""

    gained: float  # residents the need adds
    tiles: dict[str, float]  # region -> tiles of the chain there (on land where houses could stand)
    lost: float  # residents houses would hold on those tiles
    needed: int | None  # residences to supply until a chain of whole buildings pays off (None: never)
    residences_per_ton: float
    per_tile: dict[str, float] = field(default_factory=dict)  # region -> residents one tile of houses holds there
    free_tiles: float = 0.0  # tiles of buildings where no house could stand (mines, river, coast, floodplain)
    # per building type on land: (factory, region, buildings per t/min, residents one building's tiles cost)
    steps: list[tuple[int, str, float, float]] = field(default_factory=list)

    @property
    def net(self) -> float:
        return self.gained - self.lost

    @property
    def tons(self) -> float:
        """t/min of the chain at the break-even."""
        return (self.needed or 0) / self.residences_per_ton if self.residences_per_ton else 0.0


BALANCED_USE = 0.9  # share of a balanced chain's land in use (whole buildings leave some idle)
BALANCED_LIMIT = 40  # end buildings tried at most


@dataclass
class BalancedStep:
    """One building type of a chain (per region) with its buildings per end building."""

    factory: int
    region: str
    per_final: float  # buildings per end building (exact ratio)
    tiles: float  # tiles of one building (warehouse share and streets included)
    cost: float  # residents houses would hold on those tiles (0 on a fixed slot)
    on_land: bool  # not on a fixed slot (mine, river)
    item: int | None = None  # an item swapping its inputs


@dataclass
class Balanced:
    """The smallest chain of whole buildings with at least ``BALANCED_USE`` of its land in use (or, if no size up to
    ``BALANCED_LIMIT`` end buildings gets there, the best used one)."""

    finals: int  # end buildings
    tons: float  # t/min it makes
    gained: float  # residents its residences gain
    residences: float  # residences it supplies
    counts: list[tuple[BalancedStep, int]]  # buildings built per step
    usage: float  # share of its land in use

    @property
    def tiles(self) -> dict[str, float]:
        """Tiles on land per region."""
        result: dict[str, float] = {}
        for step, count in self.counts:
            if step.on_land:
                result[step.region] = result.get(step.region, 0.0) + step.tiles * count
        return result

    @property
    def lost(self) -> float:
        return sum(step.cost * count for step, count in self.counts)

    @property
    def net(self) -> float:
        return self.gained - self.lost


def balanced_size(steps: list[BalancedStep]) -> tuple[int, float]:
    """End buildings of the smallest balanced chain and the share of its land in use there: the tiles its buildings
    on land need at the exact ratio over the tiles of the whole buildings (a half-empty farm wastes more than a
    half-empty workshop)."""
    land = [s for s in steps if s.on_land and s.per_final > 1e-12 and s.tiles > 0]
    if not land:
        return 1, 1.0
    best = (1, 0.0)
    for finals in range(1, BALANCED_LIMIT + 1):
        used = sum(s.per_final * finals * s.tiles for s in land)
        built = sum(math.ceil(s.per_final * finals - 1e-6) * s.tiles for s in land)
        usage = used / built
        if usage >= BALANCED_USE - 1e-9:
            return finals, usage
        if usage > best[1] + 1e-9:
            best = (finals, usage)
    return best


def balanced_chain(
    chain: ChainNode, region: str, building_tiles: BuildingTiles, per_tile: Callable[[str], float], data: GameData
) -> tuple[list[BalancedStep], float] | None:
    """The steps of a chain (1 t/min) per building type and region, and the t/min of one end building."""
    if chain.factory is None or chain.buildings <= 1e-12:
        return None
    per_final_ton = 1.0 / chain.buildings  # t/min of one end building
    merged: dict[tuple[int, str, int | None], BalancedStep] = {}
    for node in chain.walk():
        if node.factory is None or node.buildings <= 0:
            continue
        where = node.region or region
        key = (node.factory.guid, where, node.item)
        if key not in merged:
            tiles = building_tiles(node.factory, node.boost or Boost())
            land = not on_slot(data, node.factory.guid)
            merged[key] = BalancedStep(node.factory.guid, where, 0.0, tiles, tiles * per_tile(where) if land else 0.0, land, node.item)
        merged[key].per_final += node.buildings * per_final_ton
    return list(merged.values()), per_final_ton


def balanced(
    chain: ChainNode,
    region: str,
    building_tiles: BuildingTiles,
    per_tile: Callable[[str], float],
    data: GameData,
    residences_per_ton: float,
    need_residents: float,
) -> Balanced | None:
    found = balanced_chain(chain, region, building_tiles, per_tile, data)
    if found is None:
        return None
    steps, per_final_ton = found
    finals, usage = balanced_size(steps)
    tons = finals * per_final_ton
    counts = [(s, math.ceil(s.per_final * finals - 1e-6)) for s in steps]
    residences = tons * residences_per_ton
    return Balanced(finals, tons, residences * need_residents, residences, counts, usage)


# ---------------------------------------------------------------------- items adding residents


@dataclass
class ResidentItems:
    """Items whose effects add residents to residences (their own effect or one they give a building in range):

    - ``supplied``: (residence, product) -> item -> (residents, boosted residents) for residences supplied with the good;
    - ``flat``: residence -> item -> (residents, boosted) for every residence in range;
    - ``percent``: residence -> item -> (% residents, boosted) for every residence in range (Decimus: +10 / +15 %);
    - ``providers``: (residence, product) -> items that provide the need without the good (named, not counted).

    Values are (regular, boost met, heroic effect active - on top of the other). ``items`` (item -> (boost met,
    heroic active), or just boost met) picks the items the player uses; None: every item at its best."""

    supplied: dict[tuple[int, int], dict[int, tuple[float, float, float]]]
    flat: dict[int, dict[int, tuple[float, float, float]]]
    percent: dict[int, dict[int, tuple[float, float, float]]]
    providers: dict[tuple[int, int], list[int]]

    @staticmethod
    def _pick(found: dict[int, tuple[float, float, float]], items: dict[int, Any] | None) -> dict[int, float]:
        result: dict[int, float] = {}
        for item, values in found.items():
            if items is None:
                boosted, heroic = True, True
            elif item in items:
                use = items[item]
                boosted, heroic = (bool(use[0]), bool(use[1])) if isinstance(use, tuple) else (bool(use), False)
            else:
                continue
            value = (values[1] if boosted else values[0]) + (values[2] if heroic else 0.0)
            if value:
                result[item] = value
        return result

    def heroic_items(self) -> set[int]:
        """Items whose heroic effect adds residents."""
        return {i for table in (self.supplied, self.flat, self.percent) for items in table.values() for i, v in items.items() if v[2]}

    def supplied_bonus(self, residence: int, product: int, items: dict[int, Any] | None = None) -> dict[int, float]:
        """Item -> residents per residence supplied with the good."""
        return self._pick(self.supplied.get((residence, product), {}), items)

    def flat_bonus(self, residence: int, items: dict[int, Any] | None = None) -> dict[int, float]:
        """Item -> residents every residence in its range gains."""
        return self._pick(self.flat.get(residence, {}), items)

    def percent_bonus(self, residence: int, items: dict[int, Any] | None = None) -> dict[int, float]:
        """Item -> % more residents for every residence in its range."""
        return self._pick(self.percent.get(residence, {}), items)

    def all_items(self) -> set[int]:
        found = {i for table in (self.supplied, self.flat, self.percent) for items in table.values() for i in items}
        return found


def resident_items(data: GameData) -> ResidentItems:
    residences = set(data.residences)
    supplied: dict[tuple[int, int], dict[int, list[float]]] = {}
    flat: dict[int, dict[int, list[float]]] = {}
    percent: dict[int, dict[int, list[float]]] = {}
    providers: dict[tuple[int, int], list[int]] = {}

    def walk(buffs: list[int], targets: set[int], seen: frozenset[int] = frozenset()) -> Iterable[tuple[dict[str, Any], set[int]]]:
        for buff in buffs:
            calc = (data.buffs.get(buff) or {}).get("calc") or {}
            if targets & residences:
                yield calc, targets & residences
            effect = calc.get("functionalEffect")
            if effect and effect not in seen:  # an effect the item gives the building it sits in (a radius)
                found = data.effects.get(effect) or {}
                yield from walk(found.get("buffs") or [], set(found.get("targets") or []), seen | {effect})

    def add(table: dict[Any, dict[int, list[float]]], key: Any, item: int, index: int, value: float) -> None:
        values = table.setdefault(key, {}).setdefault(item, [0.0, 0.0, 0.0])
        values[index] = max(values[index], value)

    for guid, item in data.items.items():
        # the regular effect, the one with the boost met and the heroic effect (activated, on top of the others)
        for index, part in enumerate(("effect", "boost", "heroicEffect")):
            effect = item.get(part) or {}
            reached = effect.get("targets") or (item["effect"]["targets"] if part == "boost" else [])
            for calc, targets in walk(effect.get("buffs") or [], set(reached)):
                population = (calc.get("attributes") or {}).get("Population", 0.0)
                population_percent = (calc.get("attributesPercent") or {}).get("Population", 0.0)
                need = calc.get("needAttributes") or {}
                need_population = (need.get("attributes") or {}).get("Population", 0.0)
                for residence in targets:
                    if population:
                        add(flat, residence, guid, index, population)
                    if population_percent:
                        add(percent, residence, guid, index, population_percent)
                    if need_population:
                        for product in need.get("products") or []:
                            add(supplied, (residence, product), guid, index, need_population)
                    for provided in calc.get("providedNeeds") or []:
                        product = (data.needs.get(provided) or {}).get("product")
                        if product is not None and guid not in providers.setdefault((residence, product), []):
                            providers[(residence, product)].append(guid)

    def frozen(table: dict[Any, dict[int, list[float]]]) -> dict[Any, dict[int, tuple[float, float, float]]]:
        # a boost without its own value keeps the regular one
        return {k: {i: (v[0], max(v[0], v[1]), v[2]) for i, v in items.items()} for k, items in table.items()}

    return ResidentItems(frozen(supplied), frozen(flat), frozen(percent), providers)
