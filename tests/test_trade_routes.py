"""Trade routes of a savegame as the planner's supplies: who supplies whom in which order (``derive_trade``), and how
the engine shares a supplier's surplus (``SURPLUS``) and counts deliveries to non-player areas (exports).

The cases follow the game: a ship loads at its sources in the circuit's order, unloads at its receivers, an island that
unloads and loads a good again keeps what it needs and passes on the rest (island hopping)."""

from typing import Any

import pytest

from paxplanner.model.engine import Engine
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import EVERYTHING, SURPLUS, GovernorSource, IslandPlan, Plan
from paxplanner.savegame.convert import HUMAN_PROFILE, derive_trade, trader_refill, trader_stock

LATIUM, ALBION, LIBERTI, SARDINES, BREAD = 3245, 6627, 1499, 2088, 2063
HERON_PROJECT = 182192  # a trader's sector project in Aegyptus: a non-player area the player delivers to
MANX = 27079  # a third-party trader in Albion


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


@pytest.fixture(scope="module")
def fisher(data: GameData) -> Any:
    return next(f for f in data.producers[SARDINES] if "Roman" in (f.raw.get("regions") or []))


def load(product: int = SARDINES, slot: int = 0) -> dict[str, Any]:
    return {"product": product, "amount": None, "load": True, "index": slot}


def unload(product: int = SARDINES, slot: int = 0) -> dict[str, Any]:
    return {"product": product, "amount": 50, "load": False, "index": slot}


def stop(area: int, *slots: dict[str, Any], owner: int = HUMAN_PROFILE) -> dict[str, Any]:
    return {"area": area, "owner": owner, "slots": list(slots)}


def islands(*names: str, residences: int = 0) -> list[IslandPlan]:
    """Islands "a1", "a2", ... named A, B, ..."""
    return [
        IslandPlan(name, LATIUM, id=f"a{index}", residences={LIBERTI: residences} if residences else {})
        for index, name in enumerate(names, 1)
    ]


def derive(plan: Plan, data: GameData, *routes: list[dict[str, Any]], areas: dict | None = None, others: dict | None = None):
    empire = {"routes": {rid: {"name": f"Route {rid}", "ships": 1, "stations": stations} for rid, stations in enumerate(routes, 1)}}
    areas = areas if areas is not None else {int(i.id[1:]): {"visits": {}} for i in plan.islands}
    return derive_trade(plan, data, empire, areas, [], others or {})


def test_simple_route(data: GameData) -> None:
    """1) A loads, B unloads: B gets everything from A."""
    a, b = islands("A", "B")
    plan = Plan(islands=[a, b])
    derive(plan, data, [stop(1, load()), stop(2, unload())])
    assert b.supplied_by == {SARDINES: {"a1": EVERYTHING}} and not a.supplied_by


def test_several_producers_in_loading_order(data: GameData) -> None:
    """3) A, C and D load for B: B takes A's surplus first, then C's, D covers the rest. The same holds when they load
    into the same ship slots: the first stop fills them, the next one tops them up."""
    a, b, c, d = islands("A", "B", "C", "D")
    plan = Plan(islands=[a, b, c, d])
    derive(plan, data, [stop(1, load()), stop(3, load()), stop(4, load()), stop(2, unload())])
    assert list(b.supplied_by[SARDINES].items()) == [("a1", SURPLUS), ("a3", SURPLUS), ("a4", EVERYTHING)]
    a, b, c = islands("A", "B", "C")
    plan = Plan(islands=[a, b, c])
    derive(plan, data, [stop(1, load(slot=1), load(slot=2)), stop(3, load(slot=1), load(slot=2)), stop(2, unload(slot=1))])
    assert list(b.supplied_by[SARDINES].items()) == [("a1", SURPLUS), ("a3", EVERYTHING)]


def test_receivers_with_their_own_pickups(data: GameData) -> None:
    """3) and 4) mixed: A loads for B, C for D. Each receiver takes from the stops since the last unloading first, the
    leftovers of the earlier ones after that."""
    a, b, c, d = islands("A", "B", "C", "D")
    plan = Plan(islands=[a, b, c, d])
    derive(plan, data, [stop(1, load()), stop(2, unload()), stop(3, load()), stop(4, unload())])
    assert list(b.supplied_by[SARDINES]) == ["a1", "a3"] and list(d.supplied_by[SARDINES]) == ["a3", "a1"]


def test_hop_keeps_what_it_needs_and_passes_on(data: GameData, fisher: Any) -> None:
    """4) and 5) A loads, B unloads everything and loads again what is above its minimum stock, C gets the rest: C is
    supplied through B (island hopping), B by A. A makes what B and C eat; B needs not eat itself."""
    for residences in (300, 0):
        a, b, c = islands("A", "B", "C")
        b.residences = {LIBERTI: residences} if residences else {}
        c.residences = {LIBERTI: 300}
        plan = Plan(islands=[a, b, c])
        derive(plan, data, [stop(1, load()), stop(2, unload(), load()), stop(3, unload())])
        assert c.supplied_by == {SARDINES: {"a2": EVERYTHING}} and b.supplied_by == {SARDINES: {"a1": EVERYTHING}}
        results = Engine(data, plan).solve()
        hop = results["a2"].lines[SARDINES]  # B's own residents and what it passes on to C
        assert hop.consumers["island:a3"] == pytest.approx(results["a3"].imports[SARDINES])
        assert ("need:1499" in hop.consumers) == bool(residences)
        assert results["a1"].lines[SARDINES].amount == pytest.approx(hop.amount)


@pytest.mark.parametrize("ids", [(1, 2, 3, 4), (4, 3, 2, 1)])
def test_hops_pass_forward_from_the_first_source(data: GameData, ids: tuple[int, ...]) -> None:
    """S loads, C, B and A unload and load again (a distribution circuit): walked once from S, each hop gets the good
    from the stop before it, never from a hop later in the walk - whatever the stops' ids (Nico, 2026-11-28)."""
    plan = Plan(islands=[IslandPlan(name, LATIUM, id=f"a{i}") for name, i in zip("SCBA", ids, strict=True)])
    s, c, b, _a = (f"a{i}" for i in ids)
    derive(plan, data, [stop(ids[0], load()), *(stop(i, unload(), load()) for i in ids[1:])])
    supplied = {i.name: list(i.supplied_by.get(SARDINES, {})) for i in plan.islands}
    assert supplied == {"S": [], "C": [s], "B": [c], "A": [b]}
    # no source: nothing moves
    plan = Plan(islands=islands("A", "B"))
    derive(plan, data, [stop(1, unload(), load()), stop(2, unload(), load())])
    assert all(not i.supplied_by for i in plan.islands)


def test_governors_before_the_consumer(data: GameData, fisher: Any) -> None:
    """6) X takes its bread from the governors' islands the ship calls at before it, in that order; each gives up to
    what its governor produces, the last one the rest (a governor's harbour gives at most what it produces)."""
    first, second = data.governors[0]["guid"], data.governors[1]["guid"]
    (x,) = islands("X", residences=300)
    plan = Plan(islands=[x])
    others = {
        500: {"key": 500, "owner": first, "counts": {fisher.guid: 1}, "session": LATIUM, "slot": None},
        600: {"key": 600, "owner": second, "counts": {fisher.guid: 1}, "session": LATIUM, "slot": None},
    }
    derive(plan, data, [stop(500, load(), owner=first), stop(600, load(), owner=second), stop(1, unload())], others=others)
    assert list(x.supplied_by[SARDINES].items()) == [(f"governor:{first}@500", SURPLUS), (f"governor:{second}@600", EVERYTHING)]


def test_several_goods_on_one_route(data: GameData) -> None:
    """Each good of a route has its own roles: sardines from A to B, bread from B to A."""
    a, b = islands("A", "B")
    plan = Plan(islands=[a, b])
    derive(plan, data, [stop(1, load(SARDINES), unload(BREAD, 1)), stop(2, unload(SARDINES), load(BREAD, 1))])
    assert b.supplied_by == {SARDINES: {"a1": EVERYTHING}} and a.supplied_by == {BREAD: {"a2": EVERYTHING}}


def test_local_consumption_first_then_the_next_producer(data: GameData, fisher: Any) -> None:
    """2) and 3) A feeds its own residents first; B gets only what A's built fishers make beyond that, C the rest."""
    a, b, c = islands("A", "B", "C")
    a.residences, b.residences = {LIBERTI: 300}, {LIBERTI: 600}
    plan = Plan(islands=[a, b, c])
    derive(plan, data, [stop(1, load()), stop(3, load()), stop(2, unload())])
    engine = Engine(data, plan)
    own = engine.solve()["a1"].lines[SARDINES].amount  # A without deliveries: what its residents eat
    a.existing = {fisher.guid: 10}
    engine = Engine(data, plan)
    results = engine.solve()
    line = results["a1"].lines[SARDINES]
    assert line.boost is not None
    built = 10 * fisher.per_minute * line.boost.factor * (1.0 + line.boost.extra_same)
    assert own < built < own + results["a2"].imports[SARDINES]  # the fishers feed A and part of B
    split = engine.import_split(b, SARDINES, results["a2"].imports[SARDINES])
    assert split["a1"] == pytest.approx(built - own) and split["a3"] == pytest.approx(results["a2"].imports[SARDINES] - (built - own))
    a.existing = {}
    engine = Engine(data, plan)
    assert "a1" not in engine.import_split(b, SARDINES, engine.solve()["a2"].imports[SARDINES])  # nothing built: no surplus


def test_a_surplus_is_shared_by_the_receivers_in_order(data: GameData, fisher: Any) -> None:
    """A's surplus goes to the receivers it is the first supplier of before those that get its leftovers."""
    a, b, c, d = islands("A", "B", "C", "D")
    b.residences, d.residences = {LIBERTI: 300}, {LIBERTI: 300}
    a.existing = {fisher.guid: 1}
    b.supplied_by = {SARDINES: {"a3": SURPLUS, "a1": EVERYTHING}}
    d.supplied_by = {SARDINES: {"a1": SURPLUS, "a3": EVERYTHING}}
    plan = Plan(islands=[a, b, c, d])
    engine = Engine(data, plan)
    results = engine.solve()
    surplus = engine.built_surplus(a, SARDINES, results["a1"])
    assert surplus > 0
    taken = engine.import_split(d, SARDINES, results["a4"].imports[SARDINES]).get("a1", 0.0)
    assert taken == pytest.approx(min(surplus, results["a4"].imports[SARDINES]))


def test_deliveries_to_a_non_player_area_are_exports(data: GameData) -> None:
    """A loads sardines for Heron's sector project: what A's ships took on board, per minute over the recorded visits,
    is A's demand, as an export to that participant."""
    (a,) = islands("A")
    plan = Plan(islands=[a])
    visit = lambda time: {"route": 1, "trader": HUMAN_PROFILE, "ship": 1, "time": time, "goods": {SARDINES: -50}}
    areas = {1: {"visits": {1: [0, 600000]}, "recorded": [visit(0), visit(600000)]}}  # 100 t in two visits 10 min apart
    report = derive(plan, data, [stop(1, load()), stop(900, unload(), owner=HERON_PROJECT)], areas=areas)
    assert a.exports == {SARDINES: {HERON_PROJECT: 5.0}} and report["exports"][0]["to"] == [HERON_PROJECT]
    line = Engine(data, plan).solve()["a1"].lines[SARDINES]
    assert line.consumers == {f"export:{HERON_PROJECT}": 5.0}


def test_ghost_cargo_only_chooses_the_pier(data: GameData) -> None:
    """A loads bread for B in slot 1; a good A never has (it makes none, no route brings it) loaded at A into the same
    slot and unloaded at B only sends the ship to a certain pier: no supply, every slot of it on the route marked
    ``ghost: true`` (format 1.0). Not a ghost: a good A makes, one A receives, and any good of a route without recorded
    movement."""
    green = next(p for p in data.products if p not in (BREAD, SARDINES) and data.producers.get(p))
    baker = next(f for f in data.producers[BREAD])

    def run(a_makes_green: bool = False, recorded: bool = True, extra_route: list | None = None):
        a, b = islands("A", "B", residences=100)
        a.existing = {baker.guid: 2} | ({data.producers[green][0].guid: 1} if a_makes_green else {})
        plan = Plan(islands=[a, b])
        visit = {"route": 1, "trader": HUMAN_PROFILE, "ship": 1, "time": 0, "goods": {BREAD: -50}}
        areas = {1: {"visits": {}, "recorded": [visit] if recorded else []}, 2: {"visits": {}, "recorded": []}}
        route = [stop(1, load(BREAD, 1), load(green, 1)), stop(2, unload(BREAD, 1), unload(green, 1))]
        report = derive(plan, data, route, *([extra_route] if extra_route else []), areas=areas)
        return a, b, plan, report

    _a, b, plan, report = run()
    assert b.supplied_by == {BREAD: {"a1": EVERYTHING}}
    assert report["ghosts"] == [{"route": 1, "name": "Route 1", "product": green, "loadedAt": ["a1"], "unloadedAt": ["a2"]}]
    stations = plan.ext["raw"]["trade"]["routes"][0]["stations"]
    assert [[s.get("ghost") for s in st["slots"]] for st in stations] == [[None, True], [None, True]]
    assert not any("ghostCargo" in s["ext"]["planner"] for s in stations)
    assert [s["slot"] for s in stations[0]["slots"]] == [1, 1]  # the route stays as the game has it
    assert plan.ext["planner"]["ghostCargo"] == report["ghosts"]
    for case in (run(a_makes_green=True), run(recorded=False), run(extra_route=[stop(2, load(green)), stop(1, unload(green))])):
        _a, b, _plan, report = case
        assert not report["ghosts"] and green in b.supplied_by


def test_split_dialog_keeps_order_and_modes(data: GameData) -> None:
    """Import from several islands…: the current suppliers come first in their order, with their modes; the dialog
    gives back fixed t/min, SURPLUS and EVERYTHING in its order, and names exports in the consumers' text."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.calculator_tab import ImportSplitDialog
    from paxplanner.ui.widgets import participant_name, supply_text

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]  # keep the user's settings untouched
    ctx.i18n.set_language("english")
    a, b, c, d = islands("A", "B", "C", "D")
    b.supplied_by = {SARDINES: {"a4": SURPLUS, "a1": EVERYTHING}}
    ctx.plan = Plan(islands=[a, b, c, d])
    dialog = ImportSplitDialog(ctx, b, SARDINES, 10.0)
    assert dialog.order == ["a4", "a1", "a3"]
    assert dialog.split() == {"a4": SURPLUS, "a1": EVERYTHING}
    mode, spin = dialog.rows["a3"]
    mode.setCurrentIndex(ImportSplitDialog.MODES.index("amount"))
    spin.setValue(2.5)
    assert list(dialog.split().items()) == [("a4", SURPLUS), ("a1", EVERYTHING), ("a3", 2.5)]
    # ▲ / ▼: the fixed amount supplies first, the first and last row can't move further
    dialog.moves["a3"][0].click()
    dialog.move_supplier("a3", -1)
    assert list(dialog.split().items()) == [("a3", 2.5), ("a4", SURPLUS), ("a1", EVERYTHING)]
    assert not dialog.moves["a3"][0].isEnabled() and not dialog.moves["a1"][1].isEnabled()
    dialog.move_supplier("a3", -1)
    assert dialog.order == ["a3", "a4", "a1"]
    assert supply_text(ctx, SURPLUS) == "up to its surplus" and supply_text(ctx, EVERYTHING) == "the rest"
    assert participant_name(ctx, 153067) == "Epistrategos Heron"
    assert participant_name(ctx, HERON_PROJECT) == "Pyramid Restoration Project (Epistrategos Heron)"
    assert participant_name(ctx, 1) == "Participant 1"


def test_exchange_keeps_the_order_the_surplus_mode_and_the_exports(data: GameData) -> None:
    """A planner file keeps the suppliers' order and modes and the exports (written into extraDemand for other tools)."""
    from paxplanner.model.exchange_export import plan_to_document
    from paxplanner.model.exchange_import import import_plan

    a, b, c = islands("A", "B", "C")
    b.residences = {LIBERTI: 300}
    b.supplied_by = {SARDINES: {"a3": SURPLUS, "a1": EVERYTHING}}
    a.exports = {SARDINES: {HERON_PROJECT: 2.5}}
    a.extra_demand = {SARDINES: 1.0}
    document, _ = plan_to_document(Plan(islands=[a, b, c]), data)
    record = next(i for i in document["islands"] if i["name"] == "A")
    assert record["extraDemand"] == {str(SARDINES): 3.5}
    plan, _ = import_plan(document, data)
    a, b = plan.islands[0], plan.islands[1]
    assert list(b.supplied_by[SARDINES].values()) == [SURPLUS, EVERYTHING]
    assert a.exports == {SARDINES: {HERON_PROJECT: 2.5}} and a.extra_demand == {SARDINES: 1.0}


def test_a_traders_island_supplies_up_to_his_stock(data: GameData) -> None:
    """A route loading at a third-party trader's island (Manx): his island is a harbour of the plan with what his stock
    refills; the receiver gets at most that, at the trader's prices, the rest is bought."""
    manx = next(t for t in data.trade["traders"] if t["guid"] == MANX)
    product, (rate, _limit) = next(iter(trader_stock(manx).items()))
    (x,) = islands("X")
    x.extra_demand = {product: 100.0}
    plan = Plan(islands=[x])
    others = {800: {"key": 800, "owner": MANX, "counts": {}, "session": ALBION, "slot": None, "cityNameGuid": None}}
    derive(plan, data, [stop(800, load(product), owner=MANX), stop(1, unload(product))], others=others)
    key = f"trader:{MANX}"
    assert x.supplied_by == {product: {key: EVERYTHING}}
    harbour = plan.harbours[key]
    given = rate * trader_refill(data, plan)
    assert (harbour.kind, harbour.owner, harbour.profile) == ("trader", MANX, "ThirdParty")
    assert harbour.goods == {product: pytest.approx(given, abs=1e-4)} and harbour.name == "Manx"
    engine = Engine(data, plan)
    result = engine.solve()["a1"]
    split = engine.import_split(x, product, result.imports[product])
    assert split[key] == pytest.approx(harbour.goods[product]) and split["trade"] == pytest.approx(100.0 - harbour.goods[product])
    assert result.trade_cost == pytest.approx(harbour.goods[product] * engine.trade_price(product, "ThirdParty"))


def test_exchange_keeps_governor_islands_and_traders(data: GameData) -> None:
    """The format has one supplier per governor (the sum of its harbours) and none for traders: the file gets the
    governor once and a harbour entry per island, the planner's own block keeps the trader and the exact suppliers; a
    planner file restores them. A saved plan keeps the harbours as well."""
    from paxplanner.model.exchange_export import plan_to_document
    from paxplanner.model.exchange_import import import_plan

    governor = data.governors[0]["guid"]
    x, y = islands("X", "Y", residences=300)
    first, second, trader = f"governor:{governor}@500", f"governor:{governor}@501", f"trader:{MANX}"
    harbours = {
        first: GovernorSource(LATIUM, "G – one", goods={SARDINES: 1.0}, owner=governor, area=500),
        second: GovernorSource(LATIUM, "G – two", goods={SARDINES: 2.0}, owner=governor, area=501),
        trader: GovernorSource(ALBION, "Manx", goods={SARDINES: 0.5}, kind="trader", owner=MANX, area=800),
    }
    x.supplied_by = {SARDINES: {first: SURPLUS, trader: SURPLUS, second: SURPLUS, "a2": EVERYTHING}}
    plan = Plan(islands=[x, y], harbours=harbours)
    document, _ = plan_to_document(plan, data)
    entry = next(e for e in document["trade"]["imports"] if e["island"] == "a1")
    assert [s.get("governor") or s.get("island") for s in entry["suppliers"]] == [governor, "a2"]
    written = document["trade"]["governorHarbours"]
    assert [(h["gameIsland"]["areaKey"], h["goods"]) for h in written] == [
        (500, [{"product": SARDINES, "rate": 1.0}]),
        (501, [{"product": SARDINES, "rate": 2.0}]),
    ]
    assert entry["suppliers"][0] == {"governor": governor, "mode": "surplus"}
    again, _ = import_plan(document, data)
    assert list(again.islands[0].supplied_by[SARDINES].items()) == list(x.supplied_by[SARDINES].items())
    assert set(again.harbours) == set(harbours) and again.harbours[trader].kind == "trader" and not again.governor_sources
    loaded = Plan.from_json(plan.to_json())
    assert loaded.harbours == harbours and loaded.governor_source(trader) == harbours[trader]


def test_trader_and_raider_islands_are_map_positions(data: GameData) -> None:
    """The third parties' and raiders' islands drawn on the map are positions a harbour can take: a trip to a trader's
    island has a distance (Aegyptus: along the channels from the water around it), and a savegame puts a trader's
    island on the nearest trader position."""
    from paxplanner.model.routes import all_positions, island_position, map_positions, special_slots, voyage
    from paxplanner.savegame.convert import special_slot

    plan = Plan()
    for region in ("Roman", "Celtic", "Egyptian"):
        specials = special_slots(data, plan, region)
        assert specials and {s["special"] for s in specials} <= {"Trader", "Raider"}
        assert len(all_positions(data, plan, region)) == len(map_positions(data, plan, region)) + len(specials)
    trader = next(s for s in special_slots(data, plan, "Roman") if s["special"] == "Trader")
    home = map_positions(data, plan, "Roman")[0]
    harbour = IslandPlan("Manx", LATIUM, id="trader:1", map_slot=trader["slot"])
    island = IslandPlan("A", LATIUM, id="a1", map_slot=home["slot"])
    assert island_position(data, plan, harbour) == (float(trader["x"]), float(trader["y"]))
    assert voyage(data, plan, harbour, island).sea_out > 0
    egypt = next(s for s in data.playable_sessions() if s.get("regionId") == "Egyptian")["guid"]
    valley = map_positions(data, plan, "Egyptian")[0]
    special = special_slots(data, plan, "Egyptian")[0]
    trip = voyage(
        data, plan, IslandPlan("T", egypt, id="t", map_slot=special["slot"]), IslandPlan("B", egypt, id="b", map_slot=valley["slot"])
    )
    assert trip.paths_out and not trip.missing
    # a save's trader island near the position: corner of a small island
    extra = {"elements": [{"x": int(trader["x"]) - 128, "z": int(trader["y"]) - 128 + 40, "stem": "third_party"}]}
    assert special_slot(extra, 1 << 6, data, plan, "Roman", "Trader") == trader["slot"]
    assert special_slot(extra, 1 << 6, data, plan, "Roman", "Raider") != trader["slot"]
