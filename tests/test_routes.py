# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
import math
from itertools import pairwise

import pytest

from paxplanner.model.engine import Engine
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import IslandPlan, Plan, RouteSettings, ShipTemplate
from paxplanner.model.routes import (
    CAMPAIGN,
    Route,
    edge_distance,
    island_position,
    map_bounds,
    map_positions,
    map_specials,
    plan_routes,
    ship_stats,
)

LIBERTI = 1499
SARDINES = 2088
TRIREME = 37223
MAST = 31647
OARS = 31648
WINDBREAKER = 71554
MARINUS = 51284
NILE_SKIFF = 154038
PENTECONTER = 37222
SHUEMSAF = 71564
SHIP_SPEED_TECH_EFFECT = 82162


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _session(data: GameData, region: str) -> int:
    return next(s["guid"] for s in data.playable_sessions() if s["regionId"] == region)


def _plan(data: GameData, target_region: str = "Roman") -> tuple[Plan, IslandPlan, IslandPlan]:
    supplier = IslandPlan("Supplier", _session(data, "Roman"), residences={LIBERTI: 10}, map_slot="0")
    receiver = IslandPlan("Receiver", _session(data, target_region), residences={LIBERTI: 400} if target_region == "Roman" else {1500: 400})
    plan = Plan(islands=[supplier, receiver])
    return plan, supplier, receiver


def test_map_positions_and_edges(data: GameData) -> None:
    plan = Plan()
    latium = map_positions(data, plan, "Roman")
    assert len(latium) > 15 and any(p["slot"] == "Cinis" for p in latium)
    assert len(map_positions(data, plan, "Celtic")) == 16
    assert len(map_positions(data, plan, "Egyptian")) == 18
    bounds = map_bounds(data, plan, "Roman")
    assert bounds == (0.0, 2688.0)
    plan.map.dlc01 = False
    assert map_bounds(data, plan, "Roman") == (0.0, 2048.0)
    assert not any(p["slot"] == "Cinis" for p in map_positions(data, plan, "Roman"))
    # north-west is the upper left edge (y = max), south-east the lower right one (y = 0)
    assert edge_distance((500.0, 1800.0), "NorthWest", (0.0, 2048.0)) == pytest.approx(248.0)
    assert edge_distance((500.0, 1800.0), "SouthEast", (0.0, 2048.0)) == pytest.approx(1800.0)


def test_campaign_map_positions(data: GameData) -> None:
    """The campaign's maps of Latium and Albion: fixed islands by their file, numbered random slots, third parties."""
    plan = Plan()
    plan.map.template, plan.map.dlc01 = CAMPAIGN, False
    latium = {p["slot"]: p for p in map_positions(data, plan, "Roman")}
    assert {"player_01", "large_01", "large_02"} <= set(latium) and len(latium) == 15
    assert [f"#{n}" for n in range(12)] == [k for k in latium if k.startswith("#")]
    # the fixed island's centre: its corner plus half its 512 file; the starting islands are marked
    assert (latium["large_01"]["x"], latium["large_01"]["y"], latium["large_01"]["size"]) == (800.0, 840.0, "Large")
    assert latium["player_01"]["starter"] and latium["player_01"]["label"] == "Player 01"
    assert map_bounds(data, plan, "Roman") == (0.0, 2048.0)
    assert len(map_specials(data, plan, "Roman")) == 4  # two traders, Calidus, the raider
    albion = {p["slot"] for p in map_positions(data, plan, "Celtic")}
    assert {"player_01", "player_02", "player_03"} <= albion and len(albion) == 16
    assert len(map_positions(data, plan, "Egyptian")) == 18  # Aegyptus has one map anyway
    # Prophecies of Ash: the enlarged map adds Cinis and the volcanic slots, the numbers of the others stay
    plan.map.dlc01 = True
    enlarged = {p["slot"]: p for p in map_positions(data, plan, "Roman")}
    assert "Cinis" in enlarged and len(enlarged) == 22
    assert enlarged["#0"]["x"] == latium["#0"]["x"] and map_bounds(data, plan, "Roman") == (0.0, 2688.0)
    island = IslandPlan("Roma", _session(data, "Roman"), map_slot="player_01")
    assert island_position(data, plan, island) == (enlarged["player_01"]["x"], enlarged["player_01"]["y"])


def test_ship_stats_with_modules_captain_and_techs(data: GameData) -> None:
    plan = Plan()
    plain = ship_stats(data, plan, ShipTemplate("plain", TRIREME))
    assert plain is not None
    assert plain.speed == pytest.approx(4.3) and plain.capacity == pytest.approx(250)
    assert plain.good_factor == pytest.approx(1.4) and plain.bad_factor == pytest.approx(0.7)
    # the extra sail amplifies the favourable wind by 75 % (1.4 -> 1.7)
    sail = ship_stats(data, plan, ShipTemplate("sail", TRIREME, modules=[MAST]))
    assert sail.good_factor == pytest.approx(1.7)
    # every module takes a cargo slot: 5 - 1 slots
    assert sail.slots == 4 and sail.capacity == pytest.approx(200)
    # Marinus of Sidon: +10 % speed, -70 % of the headwind penalty, +40 % transfer speed (boosted: 15 / 80 / 50)
    marinus = ship_stats(data, plan, ShipTemplate("m", TRIREME, captain=MARINUS))
    assert marinus.speed == pytest.approx(4.3 * 1.1)
    assert marinus.bad_factor == pytest.approx(1 - 0.3 * 0.3)
    assert marinus.transfer == pytest.approx(1.4)
    boosted = ship_stats(data, plan, ShipTemplate("b", TRIREME, captain=MARINUS, boosted=True))
    assert boosted.transfer == pytest.approx(1.5)
    # oars (100 %) + Windbreaker (50 %): more than the whole headwind penalty -> faster against the wind (x1.15)
    rowing = ship_stats(data, plan, ShipTemplate("r", TRIREME, modules=[OARS], captain=WINDBREAKER))
    assert rowing.bad_factor == pytest.approx(1.15)
    # researched ship speed discovery
    tech = next(g for g, t in data.techs.items() if SHIP_SPEED_TECH_EFFECT in t.get("effects", []))
    faster = ship_stats(data, Plan(techs=[tech]), ShipTemplate("t", TRIREME))
    assert faster.speed > plain.speed
    # cargo: full load slows down to 70 %, up to half load no effect
    assert plain.cargo_factor(0.5) == pytest.approx(1.0) and plain.cargo_factor(1.0) == pytest.approx(0.7)


def test_routes_from_imports_within_a_province(data: GameData) -> None:
    plan, supplier, receiver = _plan(data)
    receiver.map_slot = "16"
    receiver.supplied_by[SARDINES] = {supplier.id: -1.0}
    plan.ship_templates.append(ShipTemplate("Trireme", TRIREME))
    engine = Engine(data, plan)
    routes = plan_routes(engine, engine.solve())
    assert len(routes) == 1
    route = routes[0]
    assert route.source is supplier and route.target is receiver
    assert set(route.goods) == {SARDINES} and route.rate > 0
    positions = {p["slot"]: (p["x"], p["y"]) for p in map_positions(data, plan, "Roman")}
    assert route.voyage.sea_out == pytest.approx(math.dist(positions["0"], positions["16"]) * 1.05)
    assert route.voyage.transfer == 0
    # one ship carries what the receiver needs per round trip
    assert route.suggested >= 1 and route.enough
    assert sum(route.loads.values()) == pytest.approx(route.rate * route.round_trip / 60.0 / route.ships)
    assert route.round_trip == pytest.approx(route.outbound + route.back + route.handling)


def test_routes_between_provinces_and_ship_count(data: GameData) -> None:
    plan, supplier, receiver = _plan(data, "Celtic")
    receiver.map_slot = "3"
    receiver.extra_demand[SARDINES] = 30.0
    receiver.supplied_by[SARDINES] = {supplier.id: -1.0}
    plan.ship_templates.append(ShipTemplate("Trireme", TRIREME))
    engine = Engine(data, plan)
    route = plan_routes(engine, engine.solve())[0]
    assert route.voyage.transfer == pytest.approx(900.0)  # Latium -> Albion: 15 min
    assert route.voyage.sea_out > 0 and route.voyage.sea_in > 0
    # 30 t/min over a round trip of more than 30 minutes needs several triremes (250 t each)
    assert route.round_trip > 1800
    assert route.suggested >= math.ceil(30.0 * route.round_trip / 60.0 / 250.0)
    assert route.enough
    # fewer ships than needed: they cannot carry it
    plan.routes[route.key] = RouteSettings(ships=1)
    short = plan_routes(engine, engine.solve())[0]
    assert short.ships == 1 and not short.enough
    # Marinus of Sidon shortens the transfer
    plan.routes.clear()
    plan.ship_templates[0].captain = MARINUS
    faster = plan_routes(engine, engine.solve())[0]
    assert faster.round_trip < route.round_trip


def test_plan_persists_map_fleet_and_routes(data: GameData) -> None:
    plan, _, receiver = _plan(data)
    receiver.map_slot = "Cinis"
    plan.map.template = "Rift"
    plan.ship_templates.append(ShipTemplate("Trade", TRIREME, modules=[MAST], captain=MARINUS, boosted=True))
    plan.routes["a>b"] = RouteSettings(template=plan.ship_templates[0].id, ships=3)
    restored = Plan.from_json(plan.to_json())
    assert restored.map.template == "Rift"
    assert restored.islands[1].map_slot == "Cinis"
    assert restored.ship_templates[0].modules == [MAST] and restored.ship_templates[0].boosted
    assert restored.routes["a>b"].ships == 3


NEPTUNE = 27899
MERCURY = 50311
JULIA_PUBLICA = 172289


def test_patrons_and_optional_effects_reach_the_ships(data: GameData) -> None:
    from paxplanner.model.routes import optional_ship_effects

    template = ShipTemplate("t", TRIREME)
    plain = ship_stats(data, Plan(), template)
    # Neptune as dominant patron: Triton's Conch, all ships 10 % faster
    neptune = ship_stats(data, Plan(dominant_patron=NEPTUNE), template)
    assert neptune.speed == pytest.approx(plain.speed * 1.1)
    # decisions / quests / the Naumachia are switched on by the player
    optional = optional_ship_effects(data)
    names = {e["loca"]["english"] for e in optional}
    assert {"Training for War", "Surf or Turf"} <= names
    assert "Amphitheatre Splendour VIII" not in names  # deprecated, not in the game
    surf = next(e for e in optional if e["loca"]["english"] == "Surf or Turf")
    boosted = ship_stats(data, Plan(ship_effects=[surf["guid"]]), template)
    assert boosted.speed == pytest.approx(plain.speed * 1.15) and boosted.loading == pytest.approx(1.5)


def test_harbour_per_island(data: GameData) -> None:
    from paxplanner.model.project import ItemSlot
    from paxplanner.model.routes import harbour_speed, harbours_of

    plan, supplier, receiver = _plan(data)
    assert harbour_speed(data, plan, supplier) == pytest.approx(2.0)  # trading post
    harbours = harbours_of(data, "Roman")
    assert any("Pier" in h["name"] and h["loadingSpeed"] == 2.0 for h in harbours)  # the trading pier
    grand = max(harbours, key=lambda h: h["loadingSpeed"])
    supplier.harbour = grand["guid"]
    assert harbour_speed(data, plan, supplier) == pytest.approx(5.0)
    # Mercury dominant (+50 %) and Julia Publica in a villa covering the harbour (+40 %, boosted +60 %)
    plan.dominant_patron = MERCURY
    supplier.harbour_item = ItemSlot(JULIA_PUBLICA)
    assert harbour_speed(data, plan, supplier) == pytest.approx(5.0 * 1.9)
    supplier.harbour_item = ItemSlot(JULIA_PUBLICA, boosted=True)
    assert harbour_speed(data, plan, supplier) == pytest.approx(5.0 * 2.1)
    # the round trip loads at the supplier's harbour and unloads at the receiver's
    receiver.map_slot = "16"
    receiver.supplied_by[SARDINES] = {supplier.id: -1.0}
    plan.ship_templates.append(ShipTemplate("Trireme", TRIREME))
    engine = Engine(data, plan)
    fast = plan_routes(engine, engine.solve())[0]
    supplier.harbour, supplier.harbour_item, plan.dominant_patron = None, None, None
    slow = plan_routes(engine, engine.solve())[0]
    assert fast.handling < slow.handling


def test_prophecies_of_ash_moves_the_northern_edges(data: GameData) -> None:
    # measured in game: Roma on slot 20 (240, 1800) sails ~900 units to the north-west edge of the 2688 map
    assert map_bounds(data, Plan(), "Roman") == (0.0, 2688.0)
    assert edge_distance((240.0, 1800.0), "NorthWest", (0.0, 2688.0)) == pytest.approx(888.0)


def test_transfer_time_depends_on_the_ship(data: GameData) -> None:
    from paxplanner.model.routes import transfer_reference

    reference = transfer_reference(data)
    assert reference == pytest.approx(5.348)  # a quinquireme with favourable wind
    quinquireme = ship_stats(data, Plan(), ShipTemplate("q", 37224))
    trireme = ship_stats(data, Plan(), ShipTemplate("t", TRIREME))
    # the 15 min Latium -> Albion hold for the reference ship; measured in game: a trireme 13:15-13:20
    assert quinquireme.transfer_seconds(900, reference) == pytest.approx(900, abs=1)
    assert trireme.transfer_seconds(900, reference) == pytest.approx(799.6, abs=1)
    # load and wind do not count on the world map
    sail = ship_stats(data, Plan(), ShipTemplate("s", TRIREME, modules=[MAST]))
    assert sail.transfer_seconds(900, reference) == pytest.approx(799.6, abs=1)
    # speed and transfer buffs add to the x1.4 of the world map - measured with a Penteconter: 12:00 plain, 10:30 with
    # Shuemsaf (+20 % speed: x1.6 instead of x1.68), 8:12 with Marinus of Sidon boosted (+15 % speed, +50 % transfer)
    for captain, boosted, measured in ((None, False, 12 * 60), (SHUEMSAF, False, 10 * 60 + 30), (MARINUS, True, 8 * 60 + 12)):
        stats = ship_stats(data, Plan(), ShipTemplate("p", PENTECONTER, captain=captain, boosted=boosted))
        assert stats.transfer_seconds(900, reference) == pytest.approx(measured, rel=0.01)


def test_detour_per_route(data: GameData) -> None:
    plan, supplier, receiver = _plan(data)
    assert plan.map.detour == 105.0  # measured in game: ~101-105 % on open water, ~120 % from a harbour facing away
    receiver.map_slot = "16"
    receiver.supplied_by[SARDINES] = {supplier.id: -1.0}
    plan.ship_templates.append(ShipTemplate("Trireme", TRIREME))
    engine = Engine(data, plan)
    default = plan_routes(engine, engine.solve())[0]
    plan.routes[default.key] = RouteSettings(detour=150.0)
    longer = plan_routes(engine, engine.solve())[0]
    assert longer.voyage.sea_out == pytest.approx(default.voyage.sea_out * 150 / 105)
    assert longer.round_trip > default.round_trip
    assert Plan.from_json(plan.to_json()).routes[default.key].detour == 150.0


EGYPT_TRIREME = 150442
NILE_GALLEY = 178644  # river ship, same base speed as the trireme


def _egypt_route(data: GameData, ship: int, source: str, target: str):
    egypt = _session(data, "Egyptian")
    a = IslandPlan("A", egypt, residences={149681: 50}, map_slot=source)
    b = IslandPlan("B", egypt, residences={149681: 50}, map_slot=target)
    product = next(p for p in data.need_products if data.name(p, "english") == "Sardines")
    b.extra_demand[product] = 10.0
    b.supplied_by[product] = {a.id: -1.0}
    plan = Plan(islands=[a, b], ship_templates=[ShipTemplate("t", ship)])
    engine = Engine(data, plan)
    return plan_routes(engine, engine.solve())[0], plan, a, b


def test_aegyptus_routes_follow_the_channels(data: GameData) -> None:
    from paxplanner.model.navigation import navigation

    nav = navigation(data)
    assert nav is not None and all(nav.harbours[i["name"]] for i in data.maps["egypt"]["islands"])
    route, plan, a, b = _egypt_route(data, EGYPT_TRIREME, "large_01", "large_09")
    straight = math.dist(island_position(data, plan, a), island_position(data, plan, b))
    assert route.paths and route.distance > straight * 1.3  # around the islands of the delta
    assert all(nav.water[c] for c in route.paths[0].cells)
    # river ships are about twice as fast on the Nile (x1.4 / x0.7 instead of x0.75 / x0.3)
    nile, *_ = _egypt_route(data, NILE_GALLEY, "large_01", "large_09")
    assert nile.round_trip < route.round_trip * 0.7
    # with the current faster than against it
    assert min(route.outbound, route.back) < max(route.outbound, route.back)


def test_river_ships_are_slow_between_provinces(data: GameData) -> None:
    from paxplanner.model.routes import transfer_reference

    reference = transfer_reference(data)
    trireme = ship_stats(data, Plan(), ShipTemplate("t", EGYPT_TRIREME))
    galley = ship_stats(data, Plan(), ShipTemplate("g", NILE_GALLEY))
    # on the world map a ship sails at its favourable-wind speed: x1.4 for sea ships, x0.5 for Nile ships
    assert trireme.transfer_seconds(480, reference) == pytest.approx(480 * 5.348 / (4.3 * 1.4), abs=1)
    assert galley.transfer_seconds(480, reference) == pytest.approx(480 * 5.348 / (4.3 * 0.5), abs=1)
    assert galley.good_factor == pytest.approx(0.5) and galley.along_factor == pytest.approx(1.4)


@pytest.mark.parametrize(
    ("ship", "up", "down"),
    [(154038, "4:15", "2:30"), (NILE_GALLEY, "4:43", "2:39"), (EGYPT_TRIREME, "9:10", "4:35")],
)
def test_delta_times_match_the_game(data: GameData, ship: int, up: str, down: str) -> None:
    """Timed in game: empty ships between the harbours of L03 and L09 (up = against the river flow)."""
    from paxplanner.model.navigation import navigation

    nav = navigation(data)
    stats = ship_stats(data, Plan(), ShipTemplate("t", ship))
    sea = stats.sea_time_factor
    l03, l09 = nav.harbours["large_03"], nav.harbours["large_09"]
    for (a, b), measured in (((l03, l09), up), ((l09, l03), down)):
        minutes, seconds = measured.split(":")
        path = nav.path(a, b, stats.along_speed, stats.against_speed, sea)
        assert stats.path_seconds(path, 0.0) == pytest.approx(int(minutes) * 60 + int(seconds), rel=0.1)


def test_aegyptus_border_points_and_leave_distance(data: GameData) -> None:
    """Timed in game: a Trireme with 125 t of dates from Thebes (L09) reached the border point east of M03 after 7:50,
    the transfer to Latium ended at 15:50."""
    from paxplanner.model.navigation import navigation
    from paxplanner.model.routes import transfer_reference

    nav = navigation(data)
    plan = Plan()
    stats = ship_stats(data, plan, ShipTemplate("t", EGYPT_TRIREME))
    start = nav.harbours["large_09"]
    cells = nav.exit_cells("NorthEast", *map_bounds(data, plan, "Egyptian"), start)
    assert all(abs(c // nav.size * nav.cell - 585) <= 32 for c in cells)  # the point east of M03
    leg = stats.path_seconds(nav.path(start, cells, stats.along_speed, stats.against_speed, stats.sea_time_factor), 0.5)
    assert leg == pytest.approx(7 * 60 + 50, rel=0.05)
    total = leg + stats.seconds(150, 0.5) + stats.transfer_seconds(480, transfer_reference(data))
    assert total == pytest.approx(15 * 60 + 50, rel=0.03)


def test_aegyptus_way_back_upstream(data: GameData) -> None:
    """Timed in game: the empty Trireme left Roma at 23:35 and reached Thebes again at 53:30 (crosswind in Latium)."""
    from paxplanner.model.navigation import navigation
    from paxplanner.model.routes import transfer_reference

    nav = navigation(data)
    plan = Plan()
    stats = ship_stats(data, plan, ShipTemplate("t", EGYPT_TRIREME))
    thebes = nav.harbours["large_09"]
    cells = nav.exit_cells("NorthEast", *map_bounds(data, plan, "Egyptian"), thebes)
    river = stats.path_seconds(nav.path(cells, thebes, stats.along_speed, stats.against_speed, stats.sea_time_factor), 0.0)
    latium = 1800 * 1.025 / stats.speed  # crosswind counts as no wind
    total = latium + stats.transfer_seconds(480, transfer_reference(data)) + stats.seconds(150, 0.0) + river
    assert total == pytest.approx(53 * 60 + 30 - (23 * 60 + 35), rel=0.03)


def test_template_upkeep_adds_the_modules(data: GameData) -> None:
    from paxplanner.model.routes import template_upkeep

    bare, _ = template_upkeep(data, ShipTemplate("t", TRIREME))
    upkeep, costs = template_upkeep(data, ShipTemplate("t", TRIREME, modules=[MAST]))
    assert bare == {1010017: 50, 2181: 7}
    assert upkeep == {1010017: 60, 2181: 9}  # the mast: 10 denarii, 2 Libertus workforce
    assert costs[1010017] == 4500


def test_captain_workforce_is_rounded_per_ship(data: GameData) -> None:
    """Connmhach (workforce -80 %, boosted -90 %): the game rounds each ship's workforce commercially."""
    from paxplanner.model.routes import round_half_up, template_upkeep

    connmhach = 42617
    penteconter, _ = template_upkeep(data, ShipTemplate("p", 37222, captain=connmhach))
    trireme, _ = template_upkeep(data, ShipTemplate("t", TRIREME, captain=connmhach))
    assert penteconter[2181] == 1 and trireme[2181] == 1  # 3 x 0.2 = 0.6 -> 1, 7 x 0.2 = 1.4 -> 1
    boosted, _ = template_upkeep(data, ShipTemplate("t", TRIREME, captain=connmhach, boosted=True))
    assert boosted[2181] == 1  # 7 x 0.1 = 0.7 -> 1
    assert trireme[1010017] == 50  # money unchanged
    assert round_half_up(2.5) == 3 and round_half_up(1.5) == 2 and round_half_up(0.49) == 0
    quinquireme, _ = template_upkeep(data, ShipTemplate("q", 37224, captain=connmhach, boosted=True))
    assert quinquireme[2181] == 2  # 15 x 0.1 = 1.5 -> 2 (not 1.4999... -> 1)


def test_aegyptus_channel_seen_in_game(data: GameData) -> None:
    """The way back from the border point to Thebes: the game took the eastern channel (L08 / L06), the planner can
    follow it; the choice is saved with the plan."""
    from paxplanner.model.routes import channel_options

    session = _session(data, "Egyptian")
    roma = IslandPlan("Roma", _session(data, "Roman"), map_slot="16")
    thebes = IslandPlan("Thebes", session, residences={1500: 10}, map_slot="large_09")
    product = 2088
    roma.extra_demand[product] = 10.0
    roma.supplied_by[product] = {thebes.id: -1.0}
    plan = Plan(islands=[thebes, roma], ship_templates=[ShipTemplate("t", EGYPT_TRIREME)])
    engine = Engine(data, plan)
    route = plan_routes(engine, engine.solve())[0]
    options = channel_options(data, plan, route, True, route.stats)
    assert len(options) >= 2 and options[0].via is None  # the fastest first
    east = next(o for o in options if "L06" in o.islands)
    assert east.path.time > options[0].path.time
    plan.routes[route.key] = RouteSettings(via_back=east.via)
    chosen = plan_routes(engine, engine.solve())[0]
    assert chosen.back > route.back  # (the way out changes a little: a longer round trip, more cargo per trip)
    assert Plan.from_json(plan.to_json()).routes[route.key].via_back == east.via


def test_wind_fades_with_the_angle(data: GameData) -> None:
    plan = Plan()
    plain = ship_stats(data, plan, ShipTemplate("p", PENTECONTER))
    assert plain is not None and plain.tail_angle == 90 and plain.headwind_angle == 90
    # measured in game: x1.4 from astern fading linearly to neutral from the side, from there to x0.7 from ahead
    assert plain.wind_factor(0) == pytest.approx(1.4) and plain.wind_factor(180) == pytest.approx(0.7)
    assert plain.wind_factor(90) == pytest.approx(1.0) and plain.wind_factor(45) == pytest.approx(1.2)
    assert plain.wind_factor(135) == pytest.approx(0.85)
    # side by side with a Nile Skiff (same base speed): equal with side wind, 33 s vs. 18 s 45 degrees off the bow
    skiff = ship_stats(data, plan, ShipTemplate("n", NILE_SKIFF))
    assert skiff.wind_factor(90) == pytest.approx(plain.wind_factor(90))
    # (a 45 degree headwind zone would make them equal there; measured 0.55, linear 0.65, cosine 0.46 - aiming errors)
    assert 0.45 < skiff.wind_factor(135) / plain.wind_factor(135) < 0.7
    assert plain.wind_factor(-30) == plain.wind_factor(30) == plain.wind_factor(330)
    # all wind directions: about as fast as without wind (time-weighted average)
    assert 0.95 < plain.average_wind_factor < 1.05
    assert plain.seconds(100.0, 0.0) == pytest.approx(100.0 * plain.sea_time_factor / plain.speed)
    # Shuemsaf: +45 degrees favourable angle - the tailwind reaches further, the headwind zone shrinks to 45 degrees
    shuemsaf = ship_stats(data, plan, ShipTemplate("s", PENTECONTER, captain=SHUEMSAF))
    assert shuemsaf.tail_angle == 135 and shuemsaf.headwind_angle == 45
    assert shuemsaf.wind_factor(90) > 1.0 and shuemsaf.average_wind_factor > plain.average_wind_factor
    # +20 % speed adds to the wind factor: x1.6 with tailwind (not x1.68), x1.2 without wind
    assert shuemsaf.speed_at(shuemsaf.good_factor) == pytest.approx(4.77 * 1.6) and shuemsaf.speed == pytest.approx(4.77 * 1.2)
    # boosted (+90 degrees): tailwind from every direction but dead ahead, no headwind zone left
    boosted = ship_stats(data, plan, ShipTemplate("b", PENTECONTER, captain=SHUEMSAF, boosted=True))
    assert boosted.tail_angle == 180 and boosted.headwind_angle == 0 and boosted.wind_factor(180) == pytest.approx(1.0)


def test_trading_post_and_piers(data: GameData) -> None:
    from paxplanner.model.routes import harbour_capacity, harbour_speed, island_piers, trading_pier, trading_posts

    plan, supplier, _ = _plan(data)
    posts = trading_posts(data, "Roman")
    pier = trading_pier(data, "Roman")
    assert [p["loadingSpeed"] for p in posts] == [2.0, 3.0, 5.0] and pier is not None and pier["loadingSpeed"] == 2.0
    # one berth per building (the data's 2 piers are a relic): basic trading post 2 t/s = 120 t/min, each pier 120 t/min
    assert harbour_capacity(data, plan, supplier) == pytest.approx(120.0)
    supplier.piers = 2
    assert harbour_capacity(data, plan, supplier) == pytest.approx(120.0 + 2 * 120.0)
    # a ship docks at the fastest berth: the grand trading post (5 t/s = 300 t/min)
    supplier.harbour = posts[-1]["guid"]
    assert harbour_speed(data, plan, supplier) == pytest.approx(5.0)
    assert harbour_capacity(data, plan, supplier) == pytest.approx(300.0 + 2 * 120.0)
    # Mercury dominant: every building +50 %
    plan.dominant_patron = MERCURY
    assert harbour_capacity(data, plan, supplier) == pytest.approx(1.5 * (300.0 + 2 * 120.0))
    # an old plan that chose the trading pier as its harbour: basic trading post and one pier
    old = Plan.from_json({**plan.to_json(), "islands": [{**plan.to_json()["islands"][0], "harbour": pier["guid"], "piers": 0}]})
    island = old.islands[0]
    assert island_piers(data, island) == 1 and harbour_speed(data, old, island) == pytest.approx(2.0 * 1.5)
    assert Plan.from_json(plan.to_json()).islands[0].piers == 2


def test_time_from_the_statistics_replaces_the_round_trip(data: GameData) -> None:
    """A time entered from the game decides the ships and the tons per trip."""
    plan, supplier, receiver = _plan(data, "Celtic")
    receiver.map_slot = "3"
    receiver.extra_demand[SARDINES] = 30.0
    receiver.supplied_by[SARDINES] = {supplier.id: -1.0}
    plan.ship_templates.append(ShipTemplate("Trireme", TRIREME))

    def route() -> Route:
        engine = Engine(data, plan)
        return plan_routes(engine, engine.solve())[0]

    computed = route()
    plan.routes[computed.key] = RouteSettings(manual_minutes=computed.round_trip / 60.0 * 2.0, ships=1)
    entered = route()
    assert entered.round_trip == pytest.approx(computed.round_trip * 2.0)
    assert entered.computed_round_trip == pytest.approx(entered.outbound + entered.back + entered.handling)
    assert sum(entered.loads.values()) == pytest.approx(entered.rate * entered.round_trip / 60.0)
    assert entered.suggested >= computed.suggested


def test_large_map_window_and_back() -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.ui.routes_view import LARGE_MAP_SHARE, TradeRoutesView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    view = TradeRoutesView(ctx, Icons(ctx.data))
    page = view.map_area.parentWidget()
    seen: list[tuple[bool, int, int]] = []

    def check_and_close() -> None:
        dialog = view.large_map
        assert dialog is not None
        screen = dialog.screen().availableGeometry()
        seen.append((view.map_area.parentWidget() is dialog, dialog.width(), int(screen.width() * LARGE_MAP_SHARE)))
        dialog.reject()

    QTimer.singleShot(0, check_and_close)
    view._open_large_map()
    assert seen and seen[0][0] and seen[0][1] == seen[0][2]  # the list and map moved into the large window
    assert view.map_area.parentWidget() is page and view.large_map is None  # and back when it closed
    view.deleteLater()


def test_island_hopping_chains_and_loops(data: GameData) -> None:
    from paxplanner.model.engine import Engine
    from paxplanner.model.project import IslandPlan

    session = next(s["guid"] for s in data.playable_sessions() if s.get("regionId") == "Roman")
    fish = data.needs[2665]["product"]
    islands = [IslandPlan(name, session, residences={1499: 100} if name == "A" else {}) for name in "ABCDE"]
    for receiver, supplier in pairwise(islands):
        receiver.producers[fish] = 0
        receiver.supplied_by[fish] = {supplier.id: -1.0}
    results = Engine(data, Plan(islands=islands)).solve()
    need = results[islands[0].id].imports[fish]
    # the demand of A travels along the whole chain: E at its end produces it
    last = results[islands[-1].id].lines[fish]
    assert not last.imported and last.amount == pytest.approx(need)
    # a loop (A from B, B from A): nobody produces it, so A buys it and B passes nothing on (not counted twice)
    a, b = IslandPlan("A", session, residences={1499: 100}), IslandPlan("B", session)
    a.producers[fish] = b.producers[fish] = 0
    a.supplied_by[fish], b.supplied_by[fish] = {b.id: -1.0}, {a.id: -1.0}
    engine = Engine(data, Plan(islands=[a, b]))
    results = engine.solve()
    assert engine.import_split(a, fish, results[a.id].imports[fish]) == {"trade": pytest.approx(results[a.id].imports[fish])}
    assert results[b.id].imports.get(fish, 0.0) == 0.0


def test_island_hopping_dialog_sets_the_suppliers() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.model.project import IslandPlan
    from paxplanner.ui.island_hopping import IslandHoppingDialog
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Roman")
    a, b, c = IslandPlan("A", session, residences={1499: 100}), IslandPlan("B", session), IslandPlan("C", session)
    ctx.plan.islands = [a, b, c]
    dialog = IslandHoppingDialog(ctx, Icons(ctx.data))
    dialog.target.setCurrentIndex(0)
    dialog.hub.setCurrentIndex(1)
    fish = ctx.data.needs[2665]["product"]
    row, _, combo = next(entry for entry in dialog.rows if entry[1] == fish)
    row.setCheckState(0, Qt.CheckState.Checked)
    combo.setCurrentIndex(combo.findData(c.id))
    dialog.apply()
    assert a.supplied_by[fish] == {b.id: -1.0} and b.supplied_by[fish] == {c.id: -1.0}
    results = ctx.engine().solve()
    assert results[c.id].lines[fish].amount == pytest.approx(results[a.id].imports[fish])
