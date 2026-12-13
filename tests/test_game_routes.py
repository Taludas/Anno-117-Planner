"""Trade routes as the game has them (In game view): the cargo on board from the slots, the round trip from the map,
the random map and island slots a savegame tells, and the merge rebuilding the suppliers from the save's routes."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from paxplanner.model.game_routes import GameSlot, GameStop, RecordedCycle, _cargo, game_routes, has_game_routes, recorded_cycle
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import EVERYTHING, IslandPlan, Plan, RouteSettings, ShipTemplate
from paxplanner.model.routes import SLOT_HALF
from paxplanner.savegame import convert
from paxplanner.savegame.importer import merge_savegame

LATIUM, ALBION = 3245, 6627
TRIREME = 37223
AMPHORAE, BREAD, FISH = 2108, 31700, 2088


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _stop(*slots: GameSlot) -> GameStop:
    return GameStop("x", None, None, list(slots))


def test_cargo_follows_the_slots() -> None:
    """A loading stop fills a ship slot up to its amount, an unloading stop takes its amount out; ghost cargo is never
    loaded. The walk keeps the second round, so goods left on board count from the start."""
    stops = [
        _stop(GameSlot(AMPHORAE, True, 0, 50), GameSlot(BREAD, True, 1, 30), GameSlot(FISH, True, 2, 50, ghost=True)),
        _stop(GameSlot(AMPHORAE, False, 0, 50)),
        _stop(GameSlot(BREAD, False, 1, 20)),
    ]
    on_board, handled = _cargo(stops)
    # stop 1 tops the bread slot up from 10 t (20 of 30 unloaded at stop 3) and fills the amphorae: 50 + 20
    assert on_board == [80.0, 30.0, 10.0]
    assert handled == [70.0, 50.0, 20.0]


def test_recorded_cycle_single_ship() -> None:
    """One ship: the latest visits stop by stop around the circuit and back; a stop of others records nothing, so its
    time is in the leg before it. Older cycles and visits out of turn (a call without trade) don't count."""
    stops = [GameStop("a", None, None, [], True), GameStop("g", None, None), GameStop("b", None, None, [], True)]
    visits = [(0.0, "a", None), (100.0, "b", None), (200.0, "a", None), (260.0, "a", None), (400.0, "b", None), (430.0, "a", None)]
    cycle = recorded_cycle(stops, visits, 1)
    assert isinstance(cycle, RecordedCycle)
    assert (cycle.round_trip, cycle.legs, cycle.end) == (170.0, [140.0, None, 30.0], 430.0)
    # the last visits out of turn: the cycle before them
    cycle = recorded_cycle(stops, [*visits, (500.0, "a", None)], 1)
    assert isinstance(cycle, RecordedCycle) and cycle.round_trip == 170.0
    assert recorded_cycle(stops, [(0.0, "a", None), (90.0, "a", None)], 1) == "noCycle"
    assert recorded_cycle([GameStop("g", None, None)], visits, 1) == "noOwnStop"


def test_recorded_cycle_several_ships() -> None:
    """Two ships of one type: from a visit to the second next at the same stop, each ship calling once at every own
    stop in between; only the round trip (the visits don't tell the ships apart)."""
    stops = [GameStop("a", None, None, [], True), GameStop("b", None, None, [], True)]
    visits = [(0.0, "a", None), (50.0, "a", None), (100.0, "b", None), (150.0, "b", None), (200.0, "a", None), (250.0, "a", None)]
    cycle = recorded_cycle(stops, visits, 2)
    assert isinstance(cycle, RecordedCycle) and cycle.round_trip == 200.0 and cycle.legs == [None, None]
    # a call at b missing (nothing to unload): no full cycle in these visits
    assert recorded_cycle(stops, [v for v in visits if v[0] != 150.0], 2) == "noCycle"


def _plan(*, positions: bool = True) -> Plan:
    a = IslandPlan("Roma", LATIUM, id="a1", map_slot="0" if positions else None)
    b = IslandPlan("Capua", LATIUM, id="a2", map_slot="1" if positions else None)
    plan = Plan(islands=[a, b])
    plan.map.template, plan.map.size, plan.map.dlc01 = "Corners", "Large", True
    plan.ship_templates = [ShipTemplate("Trireme", TRIREME, id="t1")]
    plan.ext = {
        "raw": {
            "trade": {
                "routes": [
                    {
                        "id": 7,
                        "name": "Amphorae",
                        "stations": [
                            {"island": "a1", "slots": [{"product": AMPHORAE, "mode": "load", "slot": 0, "amount": 50}]},
                            {"island": "a2", "slots": [{"product": AMPHORAE, "mode": "unload", "slot": 0, "amount": 50}]},
                            {"slots": [], "ext": {"planner": {"area": 99, "owner": 182192}}},
                        ],
                        "ships": [{"type": TRIREME, "count": 2, "modules": []}],
                    },
                    {
                        "id": 8,
                        "stations": [
                            {"island": "a1", "slots": [{"product": BREAD, "mode": "load", "slot": 0, "amount": 40}]},
                            {"island": "a2", "slots": [{"product": BREAD, "mode": "unload", "slot": 0, "amount": 40}]},
                        ],
                        "ships": [{"type": TRIREME, "count": 1, "modules": []}],
                    },
                ],
                "visits": [
                    {"route": 8, "island": "a1", "time": 600_000, "shipType": TRIREME, "goods": {str(BREAD): -40}},
                    {"route": 8, "island": "a2", "time": 720_000, "shipType": TRIREME, "goods": {str(BREAD): 40}},
                    {"route": 8, "island": "a1", "time": 840_000, "shipType": TRIREME, "goods": {str(BREAD): -40}},
                    {"route": 7, "island": "a1", "time": 900_000, "shipType": TRIREME, "goods": {str(AMPHORAE): -50}},
                ],
            }
        }
    }
    return plan


def test_round_trip_from_the_map(data: GameData) -> None:
    plan = _plan()
    assert has_game_routes(plan) and not has_game_routes(Plan())
    routes = game_routes(data, plan)
    with_unknown, simple = routes
    # a stop the plan doesn't know (a sector project's area): no time for the route, but the stops are listed
    assert with_unknown.round_trip is None and len(with_unknown.stops) == 3 and with_unknown.stops[2].owner == 182192
    ships = simple.slowest
    assert ships is not None and ships.template.id == "t1"  # the plan's template of that ship type and modules
    assert simple.round_trip is not None and simple.round_trip > 0
    legs = [leg for leg in ships.legs if leg is not None]
    assert len(legs) == 2 and all(leg > 0 for leg in legs)
    # loaded out, empty back: the loaded leg is not faster than the empty one; 40 t loaded and unloaded
    assert legs[0] >= legs[1] and ships.loads == [40.0, 0.0]
    assert simple.round_trip == pytest.approx(sum(legs) + sum(ships.handling))
    assert simple.upkeep(data, plan)  # the ships' upkeep
    # without map positions there is no round trip
    assert game_routes(data, _plan(positions=False))[1].round_trip is None
    # the save's last full cycle: 4 minutes, ended a minute before the save's last visit
    assert simple.recorded_round_trip == 240.0 and ships.recorded is not None
    assert ships.recorded.legs == [120.0, 120.0] and ships.recorded.age == 60.0
    assert with_unknown.recorded_round_trip is None and with_unknown.ships[0].unrecorded == "noCycle"


def _elements(data: GameData, size: str, kind: str, offset: float = 30.0) -> list[dict]:
    """A session's island elements on the slots of a random map's profile: the island's corner near the slot's corner."""
    words = {"Small": "small", "Medium": "medium", "Large": "large", "XL": "extralarge"}
    elements = []
    for slot in data.maps["profiles"][f"Corners|{size}|1"][kind]:
        half = SLOT_HALF[slot["size"]]
        elements.append(
            {
                "x": slot["x"] - half + offset,
                "z": slot["y"] - half + offset,
                "stem": f"roman_island_{words[slot['size']]}_0{len(elements) % 9}",
            }
        )
    return elements


def test_random_map_and_slots_from_the_save(data: GameData) -> None:
    """The save's map file names the template and Prophecies of Ash; the island size option is the one whose slots fit
    the islands' positions; each island takes its slot."""
    latium = _elements(data, "Medium", "latium")
    albion = _elements(data, "Medium", "albion")
    extras = [
        {
            "map_file": "data/dlc01/provinces/roman/templates/pool/x/roman_province_corners_01_easy_dlc01expanded.a7tinfo",
            "elements": latium,
        },
        {"map_file": "data/base/provinces/celtic/templates/pool/x/celtic_province_corners_01_easy.a7tinfo", "elements": albion},
    ]
    found = convert.sandbox_map(extras, [LATIUM, ALBION], data)
    assert found is not None
    template, size, dlc01, slots = found
    assert (template, size, dlc01) == ("Corners", "Medium", True)
    profile = data.maps["profiles"]["Corners|Medium|1"]
    assert slots[0] == {n: str(s["index"]) for n, s in enumerate(profile["latium"], start=1)}
    assert len(slots[1]) == len(profile["albion"])
    # the campaign: no random map
    campaign = [{"map_file": "data/base/provinces/roman/templates/campaign/roman_campaign.a7tinfo", "elements": latium}]
    assert convert.sandbox_map(campaign, [LATIUM], data) is None


def test_aegyptus_valley_with_layer(data: GameData) -> None:
    """Since 3.0.2 some valley files carry a layer: egypt_dlc_03_valley_large_10_layer01 is large_10."""
    names = {i["name"] for i in (data.maps.get("egypt") or {}).get("islands", [])}
    if "large_10" not in names:
        pytest.skip("game data without Aegyptus")
    extra = {
        "map_file": "egypt_province_default_01.a7tinfo",
        "elements": [{"x": 0, "z": 512, "stem": "egypt_dlc_03_valley_large_10_layer01"}],
    }
    key = 1 << 6 | 1 << 13
    assert convert.derive_position(extra, key, data, "Egyptian")[0] == "large_10"


def test_merge_without_protection_rebuilds_the_suppliers() -> None:
    """Protected mode keeps the plan's suppliers; without it the save's routes give them. A supplier an earlier save
    gave that the routes no longer carry goes, one the plan set itself for a good no route carries stays. The save's
    ship templates and pair settings come along; detour and channels of a pair stay."""

    def save() -> Plan:
        roma = IslandPlan("Roma", LATIUM, id="a1", game_key=1)
        roma.supplied_by = {BREAD: {"a2": EVERYTHING}}
        roma.exports = {AMPHORAE: {182192: 1.5}}
        capua = IslandPlan("Capua", LATIUM, id="a2", game_key=2)
        imported = Plan(islands=[roma, capua], ship_templates=[ShipTemplate("Trireme 1", TRIREME, id="t1")])
        imported.routes = {"a2>a1": RouteSettings(template="t1", ships=3)}
        imported.ext = {
            "planner": {"measuredImports": {f"a1|{BREAD}": {"a2": EVERYTHING}}, "measuredExports": {f"a1|{AMPHORAE}": {"182192": 1.5}}}
        }
        return imported

    def plan() -> Plan:
        roma = IslandPlan("Roma", LATIUM, id="p1", game_key=1)
        # fish from an earlier save, sardines planned by hand, bread planned from another island
        roma.supplied_by = {FISH: {"p2": EVERYTHING}, 2089: {"p2": EVERYTHING}, BREAD: {"p3": EVERYTHING}}
        capua = IslandPlan("Capua", LATIUM, id="p2", game_key=2)
        third = IslandPlan("Neapolis", LATIUM, id="p3")
        result = Plan(islands=[roma, capua, third])
        result.routes = {"p2>p1": RouteSettings(template=None, ships=1, detour=120.0)}
        result.ext = {"planner": {"measuredImports": {f"p1|{FISH}": {"p2": EVERYTHING}}}}
        return result

    protected = plan()
    merge_savegame(protected, save(), protected=True)
    assert protected.islands[0].supplied_by[BREAD] == {"p3": EVERYTHING} and FISH in protected.islands[0].supplied_by

    rebuilt = plan()
    merge_savegame(rebuilt, save(), protected=False)
    roma = rebuilt.islands[0]
    assert roma.supplied_by == {2089: {"p2": EVERYTHING}, BREAD: {"p2": EVERYTHING}}
    assert roma.exports == {AMPHORAE: {182192: 1.5}}
    template = next(t for t in rebuilt.ship_templates if t.ship == TRIREME)
    pair = rebuilt.routes["p2>p1"]
    assert (pair.template, pair.ships, pair.detour) == (template.id, 3, 120.0)
    # the save's suppliers are marked as measured again (exported with basis "measured")
    assert rebuilt.ext["planner"]["measuredImports"] == {f"p1|{BREAD}": {"p2": EVERYTHING}}
    assert rebuilt.ext["planner"]["measuredExports"] == {f"p1|{AMPHORAE}": {"182192": 1.5}}


def test_trade_routes_view_switch() -> None:
    """In game is offered with the save's routes only; it lists every route whatever island the calculator shows."""
    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.routes_view import TradeRoutesView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.save_plan = lambda: None  # type: ignore[method-assign]
    ctx.plan = Plan()
    view = TradeRoutesView(ctx, Icons(ctx.data))
    view.refresh()
    assert not view.view_strip.buttons[1].isEnabled()
    ctx.plan = _plan()
    view.set_island("a1")
    view.refresh()
    assert view.view_strip.buttons[1].isEnabled()
    view.view_strip.set_current(1)
    games = view.game_view
    assert games.list.topLevelItemCount() == 2
    games.filter.setText(ctx.t("gameRoutes.unnamed", id=8))  # a route the player never named
    assert [i.isHidden() for i in games._items()].count(False) == 1
    games.filter.setText("")
    assert games.selected() is not None and games.cards.count() >= 2
    assert view.detour.isHidden() and view.hopping.isHidden()  # planning tools only
    assert games.maps.shown == 1
    # the times of the save's last full cycle instead of the calculated ones
    games.times_strip.set_current(1)
    assert ctx.settings["game_routes_times"] == "recorded"
    texts = {i.data(0, Qt.ItemDataRole.UserRole): i.text(3) for i in games._items()}
    assert texts == {0: "–", 1: "4:00 min"}


def test_route_across_provinces_shows_both_maps() -> None:
    """A route from Latium to Albion: a map per province, the legs leaving each map towards its edge and between the
    maps an arrow per leg with the transfer time."""
    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.game_routes_view import GameRoutesView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.save_plan = lambda: None  # type: ignore[method-assign]
    plan = _plan()
    plan.islands.append(IslandPlan("Londinium", ALBION, id="a3", map_slot="0"))
    plan.ext["raw"]["trade"]["routes"] = [
        {
            "id": 9,
            "name": "Across",
            "stations": [
                {"island": "a1", "slots": [{"product": AMPHORAE, "mode": "load", "slot": 0, "amount": 50}]},
                {"island": "a3", "slots": [{"product": AMPHORAE, "mode": "unload", "slot": 0, "amount": 50}]},
            ],
            "ships": [{"type": TRIREME, "count": 1, "modules": []}],
        }
    ]
    ctx.plan = plan
    view = GameRoutesView(ctx, Icons(ctx.data))
    view.resize(1800, 1000)
    view.refresh()
    assert view.maps.shown == 2
    latium, albion = view.maps.canvases()
    assert latium.edge_lines and albion.edge_lines and latium.exits and albion.exits
    out, back = view.maps.crossings[0]
    assert out[0] and not back[0]  # towards the later map, and back
    transfer = ctx.t("gameRoutes.transfer", time="").strip()
    assert transfer in out[2] and transfer in back[2]
    # not wide enough for the maps beside the route: one page, the route's details in full and the maps below them
    view.show()
    QApplication.processEvents()
    QApplication.processEvents()
    assert not view.wide and view.right.currentWidget() is view.page
    assert view.detail_widget.parent() is not None and view.maps.height() >= view.MAPS_MIN_HEIGHT
    assert view.detail_widget.y() + view.detail_widget.height() <= view.maps.y()
    # full screen: the maps beside the route; two stops in one row, the maps take the rest
    view.resize(2560, 1300)
    QApplication.processEvents()
    QApplication.processEvents()
    assert view.wide and view.right.currentWidget() is view.wide_split
    cards = [w for i in range(view.cards.count()) if (item := view.cards.itemAt(i)) and (w := item.widget())]
    assert len({c.y() for c in cards}) == 1
    assert view.wide_split.sizes()[1] >= 600
    # the arrows between the maps shrink with the panel
    view.wide_split.setSizes([2000, 300])
    QApplication.processEvents()
    assert all(a.width() <= view.maps.width() for a in view.maps.arrows if a.isVisible())
    view.close()
    # another route in one province: one map again
    plan.ext["raw"]["trade"]["routes"] = _plan().ext["raw"]["trade"]["routes"]
    view._stale = True
    view.refresh()
    assert view.maps.shown == 1


def test_map_zoom_and_click() -> None:
    """The wheel zooms at the pointer, dragging the zoomed map moves it without placing an island, a click places,
    a double click shows the whole map."""
    _app = QApplication.instance() or QApplication([])
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest

    from paxplanner.ui.routes_view import MapCanvas

    canvas = MapCanvas()
    canvas.resize(600, 600)
    canvas.set_map([{"slot": "s1", "x": 1024, "y": 1024, "size": "Large", "label": "#1"}], [], (0.0, 2048.0), {}, [], [], view="A")
    clicked: list[str] = []
    canvas.slotClicked.connect(clicked.append)
    centre = QPoint(300, 300)
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=centre)
    assert clicked == ["s1"]
    wheel = QWheelEvent(
        QPointF(400, 300),
        QPointF(400, 300),
        QPoint(0, 0),
        QPoint(0, 240),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    canvas.wheelEvent(wheel)
    assert canvas.zoom == pytest.approx(1.5625) and canvas.pan.x() != 0
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=centre)
    QTest.mouseMove(canvas, QPoint(360, 330))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(360, 330))
    assert clicked == ["s1"]  # dragged: nothing placed
    # the same map again keeps the zoom, another one shows all of it
    canvas.set_map(canvas.positions, [], (0.0, 2048.0), {}, [], [], view="A")
    assert canvas.zoom > 1
    canvas.set_map(canvas.positions, [], (0.0, 2048.0), {}, [], [], view="B")
    assert canvas.zoom == 1 and canvas.pan.x() == 0


def test_crossing_texts_fit_beside_the_maps() -> None:
    """Beside the maps a narrow arrow wraps its texts and grows in height instead of cutting them off."""
    _app = QApplication.instance() or QApplication([])
    from paxplanner.ui.game_routes_view import CrossingArrow

    arrow = CrossingArrow()
    legs = [
        (True, "1 Forest of Wren → 2 Cinis", "Transfer 13:33 min · Leg 21:56 min"),
        (False, "2 Cinis → 1 Forest of Wren", "Transfer 13:33 min · Leg 21:49 min"),
    ]
    arrow.set_crossings(legs, True)
    arrow.show()
    arrow.resize(230, arrow.minimumHeight())
    QApplication.processEvents()
    wide = arrow.minimumHeight()
    arrow.resize(100, wide)
    QApplication.processEvents()
    assert arrow.minimumHeight() > wide
    rows = arrow._rows(100)
    assert all("\n" in times for _, _, times in rows)  # transfer and leg on two lines
    assert sum(h + t + 3 * arrow.ROW_GAP for h, t, _ in rows) <= arrow.minimumHeight()
    arrow.close()
