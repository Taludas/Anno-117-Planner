"""The user's plan: islands, residences, chosen producers and applied boosts. Saved as JSON."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PLAN_VERSION = 2  # 2: game island name, preserved exchange data (ext)


class PlanVersionError(ValueError):
    """A plan file of a newer planner version."""

    def __init__(self, version: int):
        super().__init__(f"plan file version {version}, this planner reads up to {PLAN_VERSION}")
        self.version = version


@dataclass
class ItemSlot:
    """An item placed so that it affects a factory (e.g. in the villa/officium covering it)."""

    item: int
    boosted: bool = False
    # the building holding it, for items of residences: a Governor's Villa (radius 36) or an Officium (24); None
    # where the plan does not know it
    holder: int | None = None


@dataclass
class FactorySettings:
    """Per island and factory: boosts the player applied to this production building."""

    items: list[ItemSlot] = field(default_factory=list)
    aqueduct: bool = False
    silo: bool = False
    manual_productivity: float = 0.0
    effects: list[int] = field(default_factory=list)  # any other effect GUIDs (events, quests, ...)
    # radius effects of buildings this factory's buildings are in range of (granaries)
    building_effects: list[int] = field(default_factory=list)
    # share (%) of the factory's buildings an item / effect reaches (a savegame measures it; missing: all of them):
    # "item:<guid>", "effect:<guid>", "building:<guid>", "aqueduct", "silo"
    shares: dict[str, float] = field(default_factory=dict)
    # what gives the factory's buildings residents (Population for its tier: Market, Temple, a shrine, the Porridge
    # research's effect around Porridge Kitchens, ...): public building or area effect GUID -> share (%) of the
    # buildings in its range. Not used where a savegame measured the inhabitants (IslandPlan.building_inhabitants)
    residents: dict[int, float] = field(default_factory=dict)

    def share(self, key: str) -> float:
        return max(0.0, min(100.0, self.shares.get(key, 100.0))) / 100.0


@dataclass
class WonderSettings:
    """Splendour of a wonder (Amphitheatre, Hippodrome) on an island."""

    rank: int = 0  # 0 = not built, 1..10 = splendour rank
    coverage: float = 100.0  # share (%) of the island's buildings within the wonder's range


@dataclass
class VolcanoSettings:
    """Eruption cycle of the Latium volcano (DLC)."""

    enabled: bool = False
    level: int = 1  # Volcanic Soil level (1 + overdrive factor)
    effects: list[int] = field(default_factory=list)  # unlocked eruption effects (Obsidian Gathering, ...)
    phase: int | None = None  # None = average over the eruption cycle, else this phase only
    durations: dict[int, float] = field(default_factory=dict)  # phase -> minutes (overrides the game defaults)


@dataclass
class SeasonSettings:
    """Seasons of a region (Aegyptus: harvest and flood season of the Nile)."""

    enabled: bool = True
    phase: int | None = None  # None = average over the year, else this season only (season lengths are fixed)
    unlocks: list[int] = field(default_factory=list)  # unlocked effect scales (only if the game grants them)


@dataclass
class MapSettings:
    """The world the plan is played on: map template of the new game (Latium / Albion island slots) and the
    assumptions of the travel time estimate."""

    template: str = "Corners"  # Archipelago, Atoll, Corners, IslandChains, Rift
    size: str = "Large"  # Small, Medium, Large
    dlc01: bool = True  # Prophecies of Ash: the larger Latium map with Cinis
    # sailed distance in % of the straight line (harbour on the far coast, islands in the way); measured in game:
    # ~101-105 % on open water, ~120 % from a harbour facing away from the exit - per route adjustable; Aegyptus uses
    # path finding along the channels instead
    detour: float = 105.0


@dataclass
class ShipTemplate:
    """A ship configuration the player uses on trade routes: ship type, modules and captain."""

    name: str
    ship: int  # ship asset GUID
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    modules: list[int] = field(default_factory=list)  # module asset GUIDs (one entry per module)
    captain: int | None = None  # ship item GUID
    boosted: bool = False  # the captain's boost condition is met


@dataclass
class RouteSettings:
    """Per trade route (supplier island -> receiving island)."""

    template: str | None = None  # ShipTemplate id (None = first template)
    ships: int | None = None  # ships the player puts on the route (None = suggested amount)
    detour: float | None = None  # % of the straight line for this route (None = the plan's default)
    # Aegyptus: a water cell of the channel the ships take on the way out / back (None = the fastest path)
    via_out: int | None = None
    via_back: int | None = None
    # minutes between two trades of a ship, from the game's statistics (None = calculated from the distances)
    manual_minutes: float | None = None


GOVERNOR_PREFIX = "governor:"  # a governor's harbour as a supplier in ``IslandPlan.supplied_by``
TRADER_PREFIX = "trader:"  # a third-party trader's island as a supplier (a savegame route loading there)
# amounts of ``IslandPlan.supplied_by`` besides a cap in t/min: the supplier covers whatever the earlier ones leave
EVERYTHING = -1.0
# the supplier gives up to its surplus: what its built buildings make beyond its own needs (and the receivers served
# before), a governor's harbour up to what the governor produces; an island that imports the good itself passes on
# whatever its suppliers bring (island hopping)
SURPLUS = -2.0


@dataclass
class GovernorSource:
    """A non-player harbour the player buys from with own ships: a governor's main harbour (Trade page), or, from a
    savegame's routes, one island of a governor or a third-party trader's island. ``goods``: what it gives."""

    session: int  # where the harbour lies
    name: str = ""
    map_slot: str | None = None
    goods: dict[int, float] = field(default_factory=dict)  # product -> t/min the governor produces
    limits: dict[int, float | None] = field(default_factory=dict)  # product -> the most the harbour holds (None: no limit)
    kind: str = "governor"  # "governor" (the governor's prices) or "trader" (a third party's prices)
    owner: int | None = None  # the governor's / trader's participant GUID (harbours of ``Plan.harbours``)
    area: int | None = None  # the game's area key of the island (harbours of ``Plan.harbours``)

    @property
    def profile(self) -> str:
        """Whose prices the player pays there."""
        return "ThirdParty" if self.kind == "trader" else "SecondParty"


@dataclass
class PassiveTrade:
    """A trader's passive trade sent to the calculator; ``model.passive_trade`` turns it into t/min per island."""

    regions: list[str] = field(default_factory=list)  # where the trader's ships call
    tons: dict[int, float] = field(default_factory=dict)  # product -> tons a ship buys at one docking
    refill: dict[int, float | None] = field(default_factory=dict)  # product -> t/min the stock refills (None: no limit)
    limits: dict[int, float | None] = field(default_factory=dict)  # product -> the most the stock holds (None: no limit)
    ships: int = 1  # the trader's fleet in the game phase
    profile: str = "ThirdParty"  # whose prices apply ("SecondParty": a governor)


@dataclass
class IslandPlan:
    name: str
    session: int
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    residences: dict[int, int] = field(default_factory=dict)  # population level GUID -> number of residences
    disabled_needs: dict[int, list[int]] = field(default_factory=dict)  # population level -> need GUIDs not supplied
    producers: dict[int, int] = field(default_factory=dict)  # product -> factory GUID (0 = imported)
    # product -> {island id: t/min} delivered by other islands of the plan in this order (EVERYTHING: the rest,
    # SURPLUS: up to the supplier's surplus); what is left is traded
    supplied_by: dict[int, dict[str, float]] = field(default_factory=dict)
    # product -> {participant GUID: t/min} the island's ships deliver to non-player areas (a governor, a trader's
    # sector project): demand of the island, measured by a savegame import
    exports: dict[int, dict[int, float]] = field(default_factory=dict)
    existing: dict[int, int] = field(default_factory=dict)  # factory GUID -> buildings already built
    # factory GUID -> a fixed number of buildings of that type, running at full output: they supply their good first,
    # the island's producer (or its suppliers) covers the rest (e.g. Gold Washers next to Gold Mines)
    fixed_producers: dict[int, int] = field(default_factory=dict)
    factories: dict[int, FactorySettings] = field(default_factory=dict)
    island_effects: list[int] = field(default_factory=list)  # heroic island-wide effects, festivals, ...
    island_items: list[ItemSlot] = field(default_factory=list)  # items whose effect covers the whole island
    patron: int | None = None
    devotion: float = 0.0
    extra_demand: dict[int, float] = field(default_factory=dict)  # product -> t/min (manual)
    # building materials produced on the island (no resident needs them): the switch, and per material the wanted number
    # of end buildings; their t/min follow from the productivity set for those buildings, the inputs from theirs
    materials_on: bool = False
    materials: dict[int, int] = field(default_factory=dict)
    wonders: dict[int, WonderSettings] = field(default_factory=dict)  # wonder building GUID -> splendour
    # population level -> {public building GUID: share (%) of the tier's residences in its range}, for buildings of the
    # tier's needs and others that reach it (a Temple for Liberti); Amphitheatre and Hippodrome reach the whole island
    public_coverages: dict[int, dict[int, float]] = field(default_factory=dict)
    # the share without a value of its own (plans from when one share applied to all public buildings)
    public_coverage: float = 100.0
    # items in villas / officia affecting residences (radius effects) and the share (%) of residences in their range
    residence_items: list[ItemSlot] = field(default_factory=list)
    villa_coverage: float = 100.0
    # the share (%) of a tier's residences in range of one of these items: item -> {population level: %} (a savegame
    # import measures it per villa / officium); an item or tier without a value takes ``villa_coverage``
    item_coverage: dict[int, dict[int, float]] = field(default_factory=dict)
    # area effects on residences (shrines, Thermopolia, boons, ...): population level -> {effect: share (%) in range}
    residence_effects: dict[int, dict[int, float]] = field(default_factory=dict)
    # people living in non-residences (Population that public buildings, area effects and items give the buildings in
    # their range, counted for the building's tier; per production building see FactorySettings.residents),
    # measured by a savegame (the buildings' registered inhabitants): per production building type the inhabitants
    # per building, and per tier those of the other buildings (warehouses, institutions, public buildings, ...)
    building_inhabitants: dict[int, float] = field(default_factory=dict)
    other_inhabitants: dict[int, float] = field(default_factory=dict)
    # fertilities (and deposits) the island lacks - the buildings needing them only produce with fertility granted
    # by discoveries / items (productivity x granted %), else not at all
    missing_fertilities: list[int] = field(default_factory=list)
    island_size: str = "Large"  # Small, Medium, Large, XL, Continental (obsidian deposit of the Latium volcano)
    # where the island lies on its province's map: Latium / Albion slot index ("12"), "Cinis" or the Aegyptus island
    map_slot: str | None = None
    # the island's trading post (its level; None = the region's basic trading post), the trading piers built besides it
    # and an item in a villa whose radius reaches the harbour (loading speed, e.g. Julia Publica)
    harbour: int | None = None
    piers: int = 0
    harbour_item: ItemSlot | None = None
    # romanization (%) the game shows for the island; None = estimated from its residences and patron (blends the
    # city status sets: 0 % regional, 50 % mixed, 100 % Roman)
    romanization: float | None = None
    # the island in the game: the area key of a savegame ((area index << 13) | (island id << 6) | region code), set by
    # a savegame import, an exchange file or the live link, so that later imports and the live feed find this island
    game_key: int | None = None
    game_name: str | None = None  # the game island's name (display text only, never identity)
    # data of an exchange file the plan does not model: "raw" = the file's island record without the keys the plan
    # took over (written back on export), "planner" = the planner's own bookkeeping (live link mode, exchange id, ...)
    ext: dict[str, Any] = field(default_factory=dict)

    def remove_supplier(self, island_id: str) -> None:
        for product in list(self.supplied_by):
            self.supplied_by[product].pop(island_id, None)
            if not self.supplied_by[product]:
                del self.supplied_by[product]

    def factory(self, guid: int) -> FactorySettings:
        if guid not in self.factories:
            self.factories[guid] = FactorySettings()
        return self.factories[guid]


@dataclass
class Plan:
    name: str = "Imperium"
    islands: list[IslandPlan] = field(default_factory=list)
    difficulty: dict[str, str] = field(default_factory=dict)  # difficulty category -> option id
    techs: list[int] = field(default_factory=list)  # researched techs (apply empire-wide)
    tech_counts: dict[int, int] = field(default_factory=dict)  # repeatable techs: how often they were researched
    volcano: VolcanoSettings = field(default_factory=VolcanoSettings)
    seasons: SeasonSettings = field(default_factory=SeasonSettings)
    dominant_patron: int | None = None
    global_effects: list[int] = field(default_factory=list)  # empire-wide effects (e.g. long running festivals)
    research_queue: list[int] = field(default_factory=list)  # planned discoveries in order (repeatables repeated)
    knowledge_per_minute: float = 0.0  # for the research time estimate (0 = take the plan's Knowledge)
    map: MapSettings = field(default_factory=MapSettings)
    ship_templates: list[ShipTemplate] = field(default_factory=list)
    routes: dict[str, RouteSettings] = field(default_factory=dict)  # "<supplier id>><receiver id>" -> settings
    # effects on ships the plan cannot derive (decisions, quests): effect GUIDs the player has active
    ship_effects: list[int] = field(default_factory=list)
    # the NPC traders' round (Workshop, Trade): detour in % of the measured round, islands of the round (0: the plan's)
    trade_detour: float = 100.0
    trade_round_islands: int = 0
    passive_trade: dict[int, PassiveTrade] = field(default_factory=dict)  # trader / governor GUID -> sent budget
    # trader / governor GUID -> minutes between visits at an island, from the game's statistics (else estimated)
    trader_visits: dict[int, float] = field(default_factory=dict)
    governor_sources: dict[int, GovernorSource] = field(default_factory=dict)  # governor GUID -> harbour used by trade routes
    # the non-player islands a savegame's routes load at, by supplier id: every island of a governor on its own
    # ("governor:<GUID>@<area key>"), a third-party trader's island ("trader:<GUID>")
    harbours: dict[str, GovernorSource] = field(default_factory=dict)
    # document-level data of an exchange file the plan does not model ("raw") and the planner's bookkeeping ("planner")
    ext: dict[str, Any] = field(default_factory=dict)

    def island(self, island_id: str) -> IslandPlan | None:
        return next((i for i in self.islands if i.id == island_id), None)

    def remove_island(self, island: IslandPlan) -> None:
        """Delete an island with everything that names it: deliveries to others, its route settings (its preserved
        exchange data goes with it)."""
        self.islands.remove(island)
        for other in self.islands:
            other.remove_supplier(island.id)
        for key in [k for k in self.routes if island.id in k.split(">")]:
            del self.routes[key]

    def governor_source(self, supplier: str) -> GovernorSource | None:
        """The non-player harbour behind a supplier id of ``supplied_by``: a governor's main harbour, one of its
        islands or a trader's island."""
        if supplier in self.harbours:
            return self.harbours[supplier]
        if not supplier.startswith(GOVERNOR_PREFIX) or not supplier[len(GOVERNOR_PREFIX) :].isdigit():
            return None
        return self.governor_sources.get(int(supplier[len(GOVERNOR_PREFIX) :]))

    def remove_governor_source(self, guid: int) -> None:
        self.governor_sources.pop(guid, None)
        for island in self.islands:
            island.remove_supplier(f"{GOVERNOR_PREFIX}{guid}")

    def remove_harbour(self, supplier: str) -> None:
        self.harbours.pop(supplier, None)
        for island in self.islands:
            island.remove_supplier(supplier)

    # ------------------------------------------------------------------ persistence

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["version"] = PLAN_VERSION
        return data

    @staticmethod
    def from_json(data: dict[str, Any]) -> Plan:
        if int(data.get("version") or 1) > PLAN_VERSION:
            raise PlanVersionError(int(data["version"]))

        def ints(d: dict[str, Any]) -> dict[int, Any]:
            return {int(k): v for k, v in (d or {}).items()}

        islands: list[IslandPlan] = []
        for raw in data.get("islands", []):
            factories = {
                int(k): FactorySettings(
                    items=[ItemSlot(**s) for s in v.get("items", [])],
                    aqueduct=v.get("aqueduct", False),
                    silo=v.get("silo", False),
                    manual_productivity=v.get("manual_productivity", 0.0),
                    effects=v.get("effects", []),
                    # older plans stored a share (%) per effect
                    building_effects=[int(e) for e in (v.get("building_effects") or [])],
                    shares={str(key): float(share) for key, share in (v.get("shares") or {}).items()},
                    residents={int(key): float(share) for key, share in (v.get("residents") or {}).items()},
                )
                for k, v in (raw.get("factories") or {}).items()
            }
            islands.append(
                IslandPlan(
                    name=raw["name"],
                    session=raw["session"],
                    id=raw.get("id") or uuid.uuid4().hex[:10],
                    residences=ints(raw.get("residences")),
                    disabled_needs=ints(raw.get("disabled_needs")),
                    producers=ints(raw.get("producers")),
                    supplied_by={
                        int(k): ({v: -1.0} if isinstance(v, str) else {str(i): float(a) for i, a in v.items()})
                        for k, v in (raw.get("supplied_by") or {}).items()
                    },
                    existing={int(k): int(v) for k, v in (raw.get("existing") or {}).items()},
                    fixed_producers={int(k): int(v) for k, v in (raw.get("fixed_producers") or {}).items() if int(v) > 0},
                    factories=factories,
                    island_effects=raw.get("island_effects", []),
                    island_items=[ItemSlot(**s) for s in raw.get("island_items", [])],
                    patron=raw.get("patron"),
                    devotion=raw.get("devotion", 0.0),
                    extra_demand={int(k): float(v) for k, v in (raw.get("extra_demand") or {}).items()},
                    exports={int(k): {int(g): float(t) for g, t in (v or {}).items()} for k, v in (raw.get("exports") or {}).items()},
                    materials_on=bool(raw.get("materials_on", False)),
                    materials={int(k): int(v) for k, v in (raw.get("materials") or {}).items()},
                    wonders={int(k): WonderSettings(**v) for k, v in (raw.get("wonders") or {}).items()},
                    public_coverages={
                        int(level): {int(b): float(v) for b, v in shares.items()}
                        for level, shares in (raw.get("public_coverages") or {}).items()
                    },
                    public_coverage=float(raw.get("public_coverage", 100.0)),
                    residence_items=[ItemSlot(**s) for s in raw.get("residence_items", [])],
                    villa_coverage=float(raw.get("villa_coverage", 100.0)),
                    item_coverage={
                        int(item): {int(level): float(v) for level, v in tiers.items()}
                        for item, tiers in (raw.get("item_coverage") or {}).items()
                    },
                    residence_effects={
                        int(level): {int(e): float(v) for e, v in effects.items()}
                        for level, effects in (raw.get("residence_effects") or {}).items()
                    },
                    building_inhabitants={int(k): float(v) for k, v in (raw.get("building_inhabitants") or {}).items()},
                    other_inhabitants={int(k): float(v) for k, v in (raw.get("other_inhabitants") or {}).items()},
                    island_size=str(raw.get("island_size", "Large")),
                    missing_fertilities=[int(f) for f in raw.get("missing_fertilities", [])],
                    map_slot=None if raw.get("map_slot") is None else str(raw["map_slot"]),
                    harbour=raw.get("harbour"),
                    piers=int(raw.get("piers", 0)),
                    harbour_item=ItemSlot(**raw["harbour_item"]) if raw.get("harbour_item") else None,
                    romanization=None if raw.get("romanization") is None else float(raw["romanization"]),
                    game_key=None if raw.get("game_key") is None else int(raw["game_key"]),
                    game_name=None if raw.get("game_name") is None else str(raw["game_name"]),
                    ext=dict(raw["ext"]) if isinstance(raw.get("ext"), dict) else {},
                )
            )
        return Plan(
            name=data.get("name", "Imperium"),
            islands=islands,
            difficulty=data.get("difficulty", {}),
            techs=data.get("techs", []),
            tech_counts={int(k): int(v) for k, v in (data.get("tech_counts") or {}).items()},
            volcano=_volcano(data),
            seasons=_seasons(data),
            dominant_patron=data.get("dominant_patron"),
            global_effects=data.get("global_effects", []),
            research_queue=[int(t) for t in data.get("research_queue", [])],
            knowledge_per_minute=float(data.get("knowledge_per_minute", 0.0)),
            map=MapSettings(**{k: v for k, v in (data.get("map") or {}).items() if k in MapSettings.__dataclass_fields__}),
            ship_templates=[
                ShipTemplate(
                    name=t.get("name", ""),
                    ship=int(t["ship"]),
                    id=t.get("id") or uuid.uuid4().hex[:10],
                    modules=[int(m) for m in t.get("modules", [])],
                    captain=t.get("captain"),
                    boosted=bool(t.get("boosted", False)),
                )
                for t in data.get("ship_templates", [])
                if t.get("ship")
            ],
            routes={
                str(k): RouteSettings(
                    template=v.get("template"),
                    ships=v.get("ships"),
                    detour=v.get("detour"),
                    via_out=v.get("via_out"),
                    via_back=v.get("via_back"),
                    manual_minutes=v.get("manual_minutes"),
                )
                for k, v in (data.get("routes") or {}).items()
            },
            ship_effects=[int(e) for e in data.get("ship_effects", [])],
            trade_detour=float(data.get("trade_detour", 100.0)),
            trade_round_islands=int(data.get("trade_round_islands", 0)),
            passive_trade={
                int(k): PassiveTrade(
                    regions=list(v.get("regions") or []),
                    tons={int(p): float(a) for p, a in v["tons"].items()},
                    refill={int(p): None if a is None else float(a) for p, a in (v.get("refill") or {}).items()},
                    limits={int(p): None if a is None else float(a) for p, a in (v.get("limits") or {}).items()},
                    ships=int(v.get("ships", 1)),
                    profile=str(v.get("profile", "ThirdParty")),
                )
                for k, v in (data.get("passive_trade") or {}).items()
                if "tons" in v  # plans before the fleet model hold t/min averages: send those again
            },
            trader_visits={int(k): float(v) for k, v in (data.get("trader_visits") or {}).items()},
            governor_sources={int(k): load_harbour(v) for k, v in (data.get("governor_sources") or {}).items()},
            harbours={str(k): load_harbour(v) for k, v in (data.get("harbours") or {}).items()},
            ext=dict(data["ext"]) if isinstance(data.get("ext"), dict) else {},
        )

    def save(self, path: Path) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_json(), indent=1), encoding="utf-8")
        tmp.replace(path)

    @staticmethod
    def load(path: Path) -> Plan:
        return Plan.from_json(json.loads(path.read_text(encoding="utf-8")))


def load_harbour(v: dict[str, Any]) -> GovernorSource:
    """A harbour as ``to_json`` (or an exchange file's ext.planner.harbours) stores it."""
    return GovernorSource(
        session=int(v["session"]),
        name=str(v.get("name") or ""),
        map_slot=None if v.get("map_slot") is None else str(v["map_slot"]),
        goods={int(p): float(a) for p, a in (v.get("goods") or {}).items()},
        limits={int(p): None if a is None else float(a) for p, a in (v.get("limits") or {}).items()},
        kind=str(v.get("kind") or "governor"),
        owner=None if v.get("owner") is None else int(v["owner"]),
        area=None if v.get("area") is None else int(v["area"]),
    )


def _volcano(data: dict[str, Any]) -> VolcanoSettings:
    raw = data.get("volcano")
    if isinstance(raw, dict):
        return VolcanoSettings(
            enabled=bool(raw.get("enabled")),
            level=int(raw.get("level", 1)),
            effects=[int(e) for e in raw.get("effects", [])],
            phase=raw.get("phase"),
            durations={int(k): float(v) for k, v in (raw.get("durations") or {}).items()},
        )
    # plans of version 1.0 stored a level per volcano effect
    levels = {int(k): int(v) for k, v in (data.get("volcano_levels") or {}).items()}
    return VolcanoSettings(enabled=bool(levels), level=max(levels.values(), default=1), effects=list(levels))


def _seasons(data: dict[str, Any]) -> SeasonSettings:
    raw = data.get("seasons")
    if not isinstance(raw, dict):
        return SeasonSettings()
    return SeasonSettings(
        enabled=bool(raw.get("enabled", True)),
        phase=raw.get("phase"),
        unlocks=[int(u) for u in raw.get("unlocks", [])],
    )
