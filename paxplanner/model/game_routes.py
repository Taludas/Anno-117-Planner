"""The trade routes as the game has them (``trade.routes`` of the plan, from a savegame merge or an exchange file): one
entry per route with its stops in circuit order, the cargo slots of each stop and the ships sailing it, and the time of
one round trip calculated from the map.

The round trip is the same estimate as for the planned routes, leg by leg around the circuit (stop 1 -> 2 -> ... ->
back to stop 1): the sailing time of each leg with the route's ship (wind, river current, the province transfer and the
load on board) and the time to load and unload at every stop. The load on board follows the slots: a ship slot holds
one good, at most 50 t; a loading stop fills the slot up to the amount set for it, an unloading stop takes the set
amount out. Ghost cargo (a good only there to choose a pier) is never loaded. This is what the routes would do on the
map, not what the ships moved.

Beside it, the last full cycle the save recorded (``trade.visits``): the game notes a visit at the player's own islands
whenever a ship trades there, with the game time and the ship type, not which ship it was. Only the latest cycle counts
(routes change often): for a single ship of its type the last run of visits stop by stop around the circuit and back to
where it began, giving the round trip and the time from each own stop to the next; with several ships of one type the
last span in which each of them called once at every own stop (the round trip only: the visits don't tell the ships
apart). Stops of others record no visits, nor does a call without trade.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from paxplanner.model.exchange import EXT_ID
from paxplanner.model.gamedata import GameData
from paxplanner.model.navigation import navigation
from paxplanner.model.project import IslandPlan, Plan, ShipTemplate
from paxplanner.model.routes import (
    ShipStats,
    harbour_speed,
    ship_stats,
    supplier_island,
    template_upkeep,
    transfer_reference,
    voyage,
)

SLOT_TONS = 50.0  # what one cargo slot holds at most (the amount a stop sets is 1 to 50 t)


@dataclass
class GameSlot:
    product: int
    load: bool  # True: loads at the stop, False: unloads
    slot: int  # the ship's cargo slot
    amount: float  # tons set for the slot (1 to 50)
    ghost: bool = False  # only there to choose a pier: never loaded


@dataclass
class GameStop:
    place: str | None  # an island of the plan or a non-player harbour of plan.harbours; None: unknown to the plan
    island: IslandPlan | None  # the plan's island or the harbour standing in for one (None: no position known)
    owner: int | None  # participant of a non-player stop (a sector project, a trader without harbour)
    slots: list[GameSlot] = field(default_factory=list)
    own: bool = False  # an island of the plan (the player's): the game records the visits there


@dataclass
class RecordedCycle:
    """The last full cycle the save recorded for the ships of one type on a route."""

    round_trip: float  # seconds
    legs: list[float | None]  # per stop: seconds from its visit to the visit at the next own stop (None: a stop of
    # others, or several ships of the type: their visits don't tell them apart)
    end: float  # game seconds of the cycle's last visit
    ships: int  # ships of the type on the route
    age: float = 0.0  # seconds from the cycle's end to the last visit the save recorded on any route


@dataclass
class GameShips:
    template: ShipTemplate  # the plan's template of that ship type and modules, else one made up for it
    count: int
    stats: ShipStats | None = None
    round_trip: float | None = None  # seconds (None: a stop or leg without a position)
    legs: list[float | None] = field(default_factory=list)  # sailing seconds stop i -> stop i+1 (the last: back to stop 1)
    handling: list[float] = field(default_factory=list)  # seconds loading and unloading at stop i
    loads: list[float] = field(default_factory=list)  # tons on board leaving stop i
    recorded: RecordedCycle | None = None  # the last full cycle of the save's visits
    unrecorded: str | None = None  # why there is none: "noOwnStop", "noCycle"


@dataclass
class GameRoute:
    id: Any
    name: str
    stops: list[GameStop]
    ships: list[GameShips]
    manual: bool = False

    @property
    def ship_count(self) -> int:
        return sum(s.count for s in self.ships)

    @property
    def slowest(self) -> GameShips | None:
        """The ships whose round trip is longest (the route's round trip); None without ships."""
        timed = [s for s in self.ships if s.round_trip is not None]
        if timed:
            return max(timed, key=lambda s: s.round_trip or 0.0)
        return self.ships[0] if self.ships else None

    @property
    def round_trip(self) -> float | None:
        slowest = self.slowest
        return slowest.round_trip if slowest is not None else None

    @property
    def recorded_slowest(self) -> GameShips | None:
        """The ships whose recorded cycle is longest; None without any recorded cycle."""
        timed = [s for s in self.ships if s.recorded is not None]
        return max(timed, key=lambda s: s.recorded.round_trip if s.recorded else 0.0) if timed else None

    @property
    def recorded_round_trip(self) -> float | None:
        slowest = self.recorded_slowest
        return slowest.recorded.round_trip if slowest is not None and slowest.recorded is not None else None

    def upkeep(self, data: GameData, plan: Plan) -> dict[int, float]:
        total: dict[int, float] = {}
        for ships in self.ships:
            upkeep, _ = template_upkeep(data, ships.template, plan)
            for product, amount in upkeep.items():
                total[product] = total.get(product, 0.0) + amount * ships.count
        return total


def has_game_routes(plan: Plan) -> bool:
    return bool(raw_routes(plan))


def raw_routes(plan: Plan) -> list[dict[str, Any]]:
    trade = (plan.ext.get("raw") or {}).get("trade") or {}
    return [r for r in trade.get("routes") or [] if isinstance(r, dict)]


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _stop(plan: Plan, station: dict[str, Any], aliases: dict[str, str]) -> GameStop:
    own = (station.get("ext") or {}).get(EXT_ID) or {}
    island_id = station.get("island")
    island_id = aliases.get(str(island_id), island_id) if island_id is not None else None
    place: str | None = None
    island: IslandPlan | None = None
    player = False
    if island_id is not None and plan.island(str(island_id)) is not None:
        place = str(island_id)
        island = plan.island(place)
        player = True
    elif own.get("harbour") and plan.governor_source(str(own["harbour"])) is not None:
        place = str(own["harbour"])
        island = supplier_island(plan, place)
    owner = own.get("owner") if island is None else None
    slots = [
        GameSlot(
            product=int(s["product"]),
            load=s.get("mode") != "unload",
            slot=int(_number(s.get("slot"))),
            amount=min(SLOT_TONS, _number(s.get("amount"), SLOT_TONS)),
            ghost=bool(s.get("ghost")),
        )
        for s in station.get("slots") or []
        if isinstance(s, dict) and s.get("product") is not None
    ]
    return GameStop(place, island, int(owner) if isinstance(owner, int) else None, slots, player)


def _template(plan: Plan, ship_type: int, modules: list[int], index: int) -> ShipTemplate:
    """The plan's template of this ship type with these modules (a captain is not in the route's record), else one
    made up for it."""
    wanted = sorted(modules)
    for template in plan.ship_templates:
        if template.ship == ship_type and sorted(template.modules) == wanted:
            return template
    return ShipTemplate(name="", ship=ship_type, id=f"route-ship-{ship_type}-{index}", modules=list(modules))


def _cargo(stops: list[GameStop]) -> tuple[list[float], list[float]]:
    """Tons on board leaving each stop and tons loaded plus unloaded at each stop, once the circuit repeats: the walk
    goes round twice and keeps the second round."""
    held: dict[int, tuple[int, float]] = {}  # ship slot -> (good, tons)
    on_board: list[float] = [0.0] * len(stops)
    handled: list[float] = [0.0] * len(stops)
    for lap in range(2):
        for index, stop in enumerate(stops):
            moved = 0.0
            for slot in stop.slots:
                good, tons = held.get(slot.slot, (slot.product, 0.0))
                if slot.load:
                    if slot.ghost or (good != slot.product and tons > 0):
                        continue  # never there to load / the slot holds another good
                    if tons < slot.amount:
                        moved += slot.amount - tons
                        held[slot.slot] = (slot.product, slot.amount)
                elif good == slot.product and tons > 0:
                    taken = min(tons, slot.amount)
                    moved += taken
                    held[slot.slot] = (good, tons - taken)
            if lap == 1:
                handled[index] = moved
                on_board[index] = sum(tons for _, tons in held.values())
    return on_board, handled


class LegCache:
    """Voyages between two places of the plan, kept while the plan does not change (many routes share stops)."""

    def __init__(self) -> None:
        self.voyages: dict[tuple[str, str], Any] = {}

    def voyage(self, data: GameData, plan: Plan, a: GameStop, b: GameStop) -> Any:
        assert a.place is not None and b.place is not None and a.island is not None and b.island is not None
        key = (a.place, b.place)
        if key not in self.voyages:
            self.voyages[key] = voyage(data, plan, a.island, b.island)
        return self.voyages[key]


def _time(data: GameData, plan: Plan, stops: list[GameStop], ships: GameShips, cache: LegCache) -> None:
    stats = ships.stats
    on_board, handled = _cargo(stops)
    ships.loads = on_board
    ships.legs, ships.handling = [], []
    if stats is None or len(stops) < 2:
        ships.round_trip = None
        return
    nav = navigation(data)
    capacity = stats.capacity or 1.0
    reference = transfer_reference(data)
    complete = True
    for index, stop in enumerate(stops):
        following = stops[(index + 1) % len(stops)]
        speed = harbour_speed(data, plan, stop.island) * stats.loading if stop.island is not None else 0.0
        ships.handling.append(handled[index] / speed if speed > 0 else 0.0)
        if stop.place is None or following.place is None or stop.island is None or following.island is None:
            ships.legs.append(None)
            complete = False
            continue
        if stop.place == following.place:
            ships.legs.append(0.0)
            continue
        trip = cache.voyage(data, plan, stop, following)
        if trip.missing:
            ships.legs.append(None)
            complete = False
            continue
        load = min(1.0, on_board[index] / capacity)
        seconds = stats.seconds(trip.sea_out + trip.sea_in, load)
        if nav is not None:
            for start, end in trip.paths_out:
                path = nav.path(start, end, stats.along_speed, stats.against_speed, stats.sea_time_factor)
                seconds += stats.path_seconds(path, load)
        if trip.transfer:
            seconds += stats.transfer_seconds(trip.transfer, reference)
        ships.legs.append(seconds)
    ships.round_trip = sum(leg or 0.0 for leg in ships.legs) + sum(ships.handling) if complete else None


Visit = tuple[float, str, int | None]  # game seconds, island of the plan, ship type


def recorded_cycle(stops: list[GameStop], visits: Sequence[Visit], ships: int) -> RecordedCycle | str:
    """The last full cycle in the route's visits of one ship type (sorted by time), else why there is none."""
    own = [i for i, s in enumerate(stops) if s.own and s.place is not None]
    if not own:
        return "noOwnStop"
    pattern = [stops[i].place for i in own]
    wanted = set(pattern)
    seq = [v for v in visits if v[1] in wanted]
    m = len(pattern)
    if ships <= 1:
        # the latest m + 1 visits stop by stop around the circuit, back at the first
        for end in range(len(seq) - 1, m - 1, -1):
            window = seq[end - m : end + 1]
            if window[0][1] != window[-1][1]:
                continue
            islands = [v[1] for v in window[:m]]
            for start in range(m):
                if all(islands[k] == pattern[(start + k) % m] for k in range(m)):
                    legs: list[float | None] = [None] * len(stops)
                    for k in range(m):
                        legs[own[(start + k) % m]] = window[k + 1][0] - window[k][0]
                    return RecordedCycle(window[-1][0] - window[0][0], legs, window[-1][0], 1)
        return "noCycle"
    # several ships: from a visit to the ships-th next one at the same stop, each own stop called at once per ship
    needed = {place: pattern.count(place) * ships for place in wanted}
    for end in range(len(seq) - 1, -1, -1):
        place = seq[end][1]
        calls = 0
        for begin in range(end - 1, -1, -1):
            if seq[begin][1] != place:
                continue
            calls += 1
            if calls < needed[place]:
                continue
            counts: dict[str, int] = {}
            for v in seq[begin + 1 : end + 1]:
                counts[v[1]] = counts.get(v[1], 0) + 1
            if counts == needed:
                return RecordedCycle(seq[end][0] - seq[begin][0], [None] * len(stops), seq[end][0], ships)
            break
    return "noCycle"


def _visits(plan: Plan, aliases: dict[str, str]) -> tuple[dict[Any, list[Visit]], float]:
    """The save's recorded visits of the player's ships per route (sorted by time) and the time of the last one."""
    trade = (plan.ext.get("raw") or {}).get("trade") or {}
    per_route: dict[Any, list[Visit]] = {}
    latest = 0.0
    for visit in trade.get("visits") or []:
        if not isinstance(visit, dict) or visit.get("time") is None or visit.get("island") is None:
            continue
        seconds = _number(visit["time"]) / 1000.0
        latest = max(latest, seconds)
        island = str(visit["island"])
        ship = visit.get("shipType")
        per_route.setdefault(visit.get("route"), []).append((seconds, aliases.get(island, island), int(ship) if ship is not None else None))
    for entries in per_route.values():
        entries.sort(key=lambda v: v[0])
    return per_route, latest


def game_routes(data: GameData, plan: Plan, cache: LegCache | None = None) -> list[GameRoute]:
    """The plan's game routes in the save's order with the round trip of each ship configuration."""
    cache = cache or LegCache()
    # an exchange file's island id the import had to replace: the stops still name it
    aliases = {
        str(eid): i.id for i in plan.islands if (eid := (i.ext.get("planner") or {}).get("exchangeId")) and plan.island(str(eid)) is None
    }
    visits, latest = _visits(plan, aliases)
    routes: list[GameRoute] = []
    for record in raw_routes(plan):
        stops = [_stop(plan, s, aliases) for s in record.get("stations") or [] if isinstance(s, dict)]
        ships: list[GameShips] = []
        for index, entry in enumerate(record.get("ships") or []):
            if not isinstance(entry, dict) or entry.get("type") is None:
                continue
            template = _template(plan, int(entry["type"]), [int(m) for m in entry.get("modules") or []], index)
            ships.append(GameShips(template, int(_number(entry.get("count"), 1)), ship_stats(data, plan, template)))
        for group in ships:
            _time(data, plan, stops, group, cache)
        own_visits = visits.get(record.get("id")) or []
        for ship_type in {g.template.ship for g in ships}:
            count = sum(g.count for g in ships if g.template.ship == ship_type)
            typed = [v for v in own_visits if v[2] is None or v[2] == ship_type]
            cycle = recorded_cycle(stops, typed, count)
            if isinstance(cycle, RecordedCycle):
                cycle.age = max(0.0, latest - cycle.end)
            for group in ships:
                if group.template.ship == ship_type:
                    group.recorded, group.unrecorded = (cycle, None) if isinstance(cycle, RecordedCycle) else (None, cycle)
        routes.append(GameRoute(record.get("id"), str(record.get("name") or ""), stops, ships, bool(record.get("manual"))))
    return routes
