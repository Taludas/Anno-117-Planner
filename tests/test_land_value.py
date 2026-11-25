# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportArgumentType=false, reportAttributeAccessIssue=false
"""Tiles per product → Goods: a chain against houses on its tiles (net gain, break-even), the houses-instead reference
per region and chains whose steps stand where their tiles cost the fewest residents."""

import os
from dataclasses import replace
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from paxplanner.model.engine import Engine
from paxplanner.model.gamedata import GameData
from paxplanner.model.land_value import CheapestChain, break_even, default_disabled, house_residents, on_slot, reference
from paxplanner.model.project import IslandPlan, Plan

SOAP, SARDINES, TOGAS, TYRIAN_PURPLE = 2143, 2088, 2145, 2180
PATRICIANS_SPLENDOUR_FREE = 17.0  # Market, Tavern, Gambling House, Temple, Forum, Baths, Amphitheatre, Hippodrome


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _level(data: GameData, english: str) -> int:
    from paxplanner.i18n import I18n

    i18n = I18n(data)
    return next(guid for guid in data.levels if i18n.name(guid) == english)


def _ctx(data: GameData) -> SimpleNamespace:
    return SimpleNamespace(data=data, settings={})


def test_break_even_in_whole_buildings() -> None:
    """One building per t/min whose tiles cost 10 residents, 20 residences per t/min with +1 each: one building
    supplies up to 20 residences, so it pays off from the 10th; past 20 a second building is needed (costing 20 then)."""
    assert break_even([(1.0, 10.0)], 20.0, 1.0) == 10
    # half a building per t/min: still one whole building (10) for the first 40 residences
    assert break_even([(0.5, 10.0)], 20.0, 1.0) == 10
    # the tiles cost more than the need adds per t/min: never, however big the chain
    assert break_even([(1.0, 30.0)], 20.0, 1.0) is None
    # a need without residents never pays off
    assert break_even([(1.0, 1.0)], 20.0, 0.0) is None
    # two steps: rounding up the big one decides
    assert break_even([(0.1, 50.0), (1.0, 1.0)], 100.0, 1.0) == 51  # 1 x 50 + 1 x 1


def test_reference_houses_per_region(data: GameData) -> None:
    """Default: the tier holding the most residents per tile with public buildings and wonders only; splendour ranks
    of the wonders whose need the houses get add to it; stored ticks replace the default."""
    patricians = _level(data, "Patricians")
    tiles = lambda level: 11.0
    latium = reference(data, "Roman", None, {}, tiles)
    assert latium.level == patricians and latium.residents == pytest.approx(PATRICIANS_SPLENDOUR_FREE)
    assert latium.per_tile == pytest.approx(PATRICIANS_SPLENDOUR_FREE / 11.0)
    ranks = {guid: len(wonder["ranks"]) for guid, wonder in data.wonders.items()}
    with_splendour = reference(data, "Roman", None, ranks, tiles)
    assert with_splendour.splendour > 0 and with_splendour.residents == pytest.approx(latium.residents + with_splendour.splendour)
    # no splendour where the wonders' needs are unticked
    wonders = [
        e["need"] for e in data.residence_by_level[patricians]["needs"] if (data.needs.get(e["need"]) or {}).get("category") == "Wonders"
    ]
    _, splendour = house_residents(data, patricians, default_disabled(data, patricians) + wonders, ranks)
    assert splendour == 0
    # stored: another tier with every need ticked
    plebeians = _level(data, "Plebeians")
    stored = reference(data, "Roman", {"level": plebeians, "disabled": []}, {}, tiles)
    assert stored.level == plebeians and stored.residents > reference(data, "Roman", {"level": plebeians}, {}, tiles).residents
    # Aegyptus holds fewer residents per tile than Latium
    assert reference(data, "Egyptian", None, {}, tiles).per_tile < latium.per_tile


def test_mines_cost_no_residents(data: GameData) -> None:
    from paxplanner.i18n import I18n

    i18n = I18n(data)
    # mines and river slots, and coast / water buildings (Oyster Bed, Fishing Hut): no house could stand there
    mines = [g for g in data.factories if i18n.name(g) in ("Coal Mine", "Clay Pit", "Oyster Bed", "Fishing Hut", "Salt Ponds")]
    assert mines and all(on_slot(data, g) for g in mines)
    # Aegyptus' floodplain holds no houses; Albion's marsh does once drained
    assert data.floodplain_factories and all(on_slot(data, g) for g in data.floodplain_factories)
    assert not any(
        on_slot(data, g)
        for g in data.factories
        if i18n.name(g) in ("Eel Grabber", "Reed Gatherer") and "Celtic" in data.factories[g].regions
    )
    assert not any(on_slot(data, g) for g in data.factories if i18n.name(g) in ("Lavender Grower", "Soap Maker"))


def test_cheapest_chain_splits_soap_over_the_regions(data: GameData) -> None:
    """Without boosts: Latium's land holds the most residents, so soap is made in Aegyptus (its lard from Wild Goose
    Chasers on the floodplain, which holds no houses); with the final building fixed to Latium the inputs on land still
    come from elsewhere."""
    from paxplanner.ui.hub_tab import building_tiles, residence_tiles

    ctx = _ctx(data)
    engine = Engine(data, Plan())
    sessions = {s.get("regionId"): s["guid"] for s in data.playable_sessions()}
    regions = [r for r in sessions if data.levels_for_region(r)]
    refs = {r: reference(data, r, None, {}, lambda level: residence_tiles(ctx, level)) for r in regions}
    cheapest = CheapestChain(
        engine,
        regions,
        lambda region: (IslandPlan(name=region, session=sessions[region]), None),
        {r: ref.per_tile for r, ref in refs.items()},
        lambda factory, boost: building_tiles(ctx, engine, factory, boost),
    )
    chain = cheapest.chain(SOAP, 1.0)
    regions_used = {n.region for n in chain.walk() if n.factory}
    assert (
        chain.region == "Egyptian"
        and "Egyptian" in regions_used
        and "Roman" not in {n.region for n in chain.walk() if n.factory and not on_slot(data, n.factory.guid)}
    )
    in_latium = cheapest.chain(SOAP, 1.0, "Roman")
    # the inputs on land come from elsewhere (a mine costs nothing, so it may stand anywhere)
    inputs = [n for n in in_latium.walk() if n.factory and n is not in_latium and not on_slot(data, n.factory.guid)]
    assert in_latium.region == "Roman" and inputs and all(n.region != "Roman" for n in inputs)
    # cheaper than everything in Latium
    local = engine.chain(IslandPlan(name="Roman", session=sessions["Roman"]), SOAP, 1.0, "Roman")
    local_cost = sum(
        building_tiles(ctx, engine, n.factory, n.boost) * n.buildings * refs["Roman"].per_tile
        for n in local.walk()
        if n.factory and n.buildings
    )
    assert cheapest.cost(SOAP) < local_cost / 2


def _tiles_view():
    app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.hub_tab import ResourceHubTab
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]  # keep the user's settings untouched
    ctx.i18n.set_language("english")
    for key in ("land_reference", "public_splendour", "tiles_placement", "tiles_boosts"):
        ctx.settings.pop(key, None)
    ctx.settings["tiles_boosts"] = "none"
    hub = ResourceHubTab(ctx, Icons(ctx.data))
    app.processEvents()
    return ctx, hub, hub.tiles


def test_goods_table_compares_with_houses() -> None:
    ctx, _hub, tiles = _tiles_view()
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("none"))
    tiles.refresh()
    assert tiles.table.columnCount() == 14
    assert tiles.table.horizontalHeaderItem(6).toolTip()  # residents per tile has its infotip now
    patricians = _level(ctx.data, "Patricians")
    soap = next(r for r in tiles._rows if r["product"] == SOAP and r["level"] == patricians)
    land = soap["land"]
    # everything in Latium: 1 t/min supplies ~83 residences (+1 each) on ~500 tiles of Latium land
    assert land.gained == pytest.approx(soap["residencesPerTon"]) and land.net < -500 and land.needed is None
    sardines = next(r for r in tiles._rows if r["product"] == SARDINES and r["level"] == patricians)
    assert sardines["land"].net > 0 and sardines["land"].needed is not None
    # the table shows "never" for chains like soap and "–" for needs without residents
    texts = {tiles.table.item(r, tiles.BREAK_EVEN).text() for r in range(tiles.table.rowCount())}
    assert "never" in texts and "–" in texts

    # cheapest regions: soap is made in Aegyptus, much better than in Latium
    tiles.placement.setCurrentIndex(tiles.placement.findData("cheapest"))
    split = next(r for r in tiles._rows if r["product"] == SOAP and r["level"] == patricians)["land"]
    assert split.net > land.net + 400 and "Egyptian" in split.tiles and "Roman" not in split.tiles
    assert ctx.settings["tiles_placement"] == "cheapest"

    # the comparison: everything in Latium, the soap maker in Latium or in Aegyptus
    variants = tiles.variants(next(r for r in tiles._rows if r["product"] == SOAP and r["level"] == patricians))
    assert len(variants) == 3 and variants[0][0] == "Everything in Latium"
    assert max(v[2].net for v in variants) == pytest.approx(split.net)


def test_houses_instead_reference_is_stored_per_region() -> None:
    from paxplanner.ui.hub_tab import ReferenceDialog

    ctx, _hub, tiles = _tiles_view()
    before = tiles.references()["Roman"]
    dialog = ReferenceDialog(ctx, tiles.icons, "Roman", before, "Latium")
    plebeians = _level(ctx.data, "Plebeians")
    dialog.tier.setCurrentIndex(dialog.tier.findData(plebeians))
    assert dialog.chosen() == {"level": plebeians, "disabled": sorted(set(default_disabled(ctx.data, plebeians)))}
    ctx.settings["land_reference"] = {"Roman": dialog.chosen()}
    after = tiles.references()["Roman"]
    assert after.level == plebeians and after.per_tile < before.per_tile
    dialog._default()
    assert dialog.chosen() is None  # back to the default: nothing stored
    # splendour from the public buildings page raises Latium's houses
    ctx.settings.pop("land_reference")
    ctx.settings["public_splendour"] = {str(guid): len(w["ranks"]) for guid, w in ctx.data.wonders.items()}
    assert tiles.references()["Roman"].per_tile > before.per_tile


def test_balanced_chain_size() -> None:
    """The smallest number of end buildings at which at least 90 % of the land (by tiles) is in use; buildings on
    fixed slots don't count."""
    from paxplanner.model.land_value import BalancedStep, balanced_size

    end = BalancedStep(1, "Roman", 1.0, 20.0, 10.0, True)
    farm = BalancedStep(2, "Roman", 0.33, 300.0, 150.0, True)  # one farm feeds three end buildings
    mine = BalancedStep(3, "Roman", 0.05, 30.0, 0.0, False)
    assert balanced_size([end, farm, mine]) == (3, pytest.approx(357 / 360))  # tiles in use / tiles built
    # nothing reaches 90 % up to the limit: the best used size
    odd = BalancedStep(4, "Roman", 0.47, 10.0, 5.0, True)
    finals, usage = balanced_size([end, odd])
    assert usage >= 0.9 and finals <= 40


def test_balanced_chain_in_the_table() -> None:
    ctx, _hub, tiles = _tiles_view()
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("none"))
    tiles.placement.setCurrentIndex(tiles.placement.findData("cheapest"))
    tiles.refresh()
    assert tiles.table.columnCount() == 14
    patricians = _level(ctx.data, "Patricians")
    row = next(r for r in tiles._rows if r["product"] == SOAP and r["level"] == patricians)
    chain = row["balanced"]
    assert chain is not None and chain.usage >= 0.9 and chain.finals >= 1
    # its residences follow from the end buildings' output, its loss from the whole buildings' tiles
    assert chain.residences == pytest.approx(chain.tons * row["residencesPerTon"])
    assert chain.gained == pytest.approx(chain.residences * row["needResidents"])
    assert chain.lost == pytest.approx(sum(step.cost * count for step, count in chain.counts))
    assert all(count >= step.per_final * chain.finals - 1e-6 for step, count in chain.counts)
    tip = tiles.balanced_tip(chain)
    assert "Soap Maker" in tip and "Lavender" in tip
    # the comparison window shows it for every variant
    variants = tiles.variants(row)
    assert all(len(v) == 4 and v[3] is not None for v in variants)


def test_items_that_swap_inputs(data: GameData) -> None:
    """With the option on, a building may take an item swapping one of its inputs where that saves residents (togas:
    Tiranna turns the Loom Weavery's Tyrian Purple into Pigments)."""
    from paxplanner.i18n import I18n
    from paxplanner.model.land_value import input_swaps
    from paxplanner.ui.hub_tab import building_tiles, residence_tiles

    i18n = I18n(data)
    swaps = input_swaps(data)
    loom = next(g for g in swaps if i18n.name(g) == "Loom Weavery")
    assert any(i18n.name(item).startswith("Tiranna") for item, _ in swaps[loom])
    ctx = _ctx(data)
    engine = Engine(data, Plan())
    sessions = {s.get("regionId"): s["guid"] for s in data.playable_sessions()}
    regions = [r for r in sessions if data.levels_for_region(r)]
    refs = {r: reference(data, r, None, {}, lambda level: residence_tiles(ctx, level)) for r in regions}

    def cheapest(with_swaps: bool) -> CheapestChain:
        return CheapestChain(
            engine,
            regions,
            lambda region: (IslandPlan(name=region, session=sessions[region]), None),
            {r: ref.per_tile for r, ref in refs.items()},
            lambda factory, boost: building_tiles(ctx, engine, factory, boost),
            swaps if with_swaps else None,
        )

    plain, swapped = cheapest(False), cheapest(True)
    assert swapped.cost(TOGAS) < plain.cost(TOGAS)
    chain = swapped.chain(TOGAS, 1.0)
    assert chain.item is not None and i18n.name(chain.item).startswith("Tiranna")
    assert all(n.product != TYRIAN_PURPLE for n in chain.walk())


def test_tier_region_takes_the_land_cheapest_producer() -> None:
    """In the tier's region too, every step takes the building type whose tiles cost the fewest residents: the soap
    chain's fuel comes from a Coal Mine (mountain slot), not from a Charcoal Burner and its forest."""
    ctx, _hub, tiles = _tiles_view()
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("none"))
    tiles.placement.setCurrentIndex(tiles.placement.findData("local"))
    tiles.swaps.setChecked(False)
    tiles.refresh()
    from paxplanner.i18n import I18n

    i18n = I18n(ctx.data)
    patricians = _level(ctx.data, "Patricians")
    chain = next(r for r in tiles._rows if r["product"] == SOAP and r["level"] == patricians)["chain"]
    fuel = [n for n in chain.walk() if n.is_fuel]
    assert fuel and all(i18n.name(n.factory.guid) == "Coal Mine" for n in fuel)
    assert all(n.region in (None, "Roman") for n in chain.walk() if n.factory)


def test_best_possible_boosts(data: GameData) -> None:
    """Best possible: every building gets the largest granary (Aegyptus farms; since game 3.0.1 it blocks the smaller
    ones, so only it is listed), Thoth's Library effect (his wonder built) and in Latium the Hippodrome's rank X reward
    for buildings near Horse Breeders."""
    from paxplanner.i18n import I18n
    from paxplanner.model.best_boosts import BestContext
    from paxplanner.ui.hub_tab import building_tiles

    i18n = I18n(data)
    ctx = _ctx(data)
    best = BestContext(data, Plan(), lambda factory, boost: building_tiles(ctx, best.engine, factory, boost))

    def setup(region: str, name: str):
        island, boosts = best(region)
        guid = next(g for g, f in data.factories.items() if region in f.regions and i18n.name(g) == name)
        found = boosts.setup(guid)
        assert found is not None
        active = best.engine.available_area_boosts(island)
        granted = {i18n.name(data.area_boosts[e]["grantedBy"]) for e in found.settings.effects if e in active}
        return found, granted

    lavender, granted = setup("Egyptian", "Lavender Grower")
    # only the Capacious Granary (+35 %): it blocks the smaller ones, which would add nothing
    granaries = [g for g, b in data.building_boosts.items() if lavender_guid(data, i18n) in b["effect"]["targets"]]
    assert len(granaries) == 3
    listed = [i18n.name(data.building_boosts[g]["emitters"][0]) for g in lavender.settings.building_effects]
    assert listed == ["Capacious Granary"]
    island, boosts = best("Egyptian")
    island = replace(island, patron=lavender.patron, devotion=boosts.devotion)
    factory = data.factories[lavender_guid(data, i18n)]
    every = replace(lavender.settings, building_effects=granaries)
    assert best.engine.boost(island, factory, every).factor == pytest.approx(lavender.boost.factor)
    assert lavender.settings.aqueduct and lavender.patron
    assert any("Thoth" in name for name in granted) and "Chariot and Crew" not in granted  # no Hippodrome in Aegyptus
    wheat, granted = setup("Roman", "Wheat Farm")
    assert "Chariot and Crew" in granted and wheat.boost.factor > Engine(data, Plan()).boost(None, wheat_farm(data, i18n)).factor


def wheat_farm(data: GameData, i18n) -> object:
    return next(f for g, f in data.factories.items() if "Roman" in f.regions and i18n.name(g) == "Wheat Farm")


def test_best_possible_column() -> None:
    ctx, _hub, tiles = _tiles_view()
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("none"))
    tiles.placement.setCurrentIndex(tiles.placement.findData("cheapest"))
    tiles.refresh()
    assert tiles.table.columnCount() == 14
    patricians = _level(ctx.data, "Patricians")
    rows = {(r["product"], r["level"]): r for r in tiles._rows}
    best = tiles.best_rows(None, tiles.references(best=True))
    soap, oysters = (SOAP, patricians), (2140, patricians)
    assert best[oysters]["land"].net > rows[oysters]["land"].net  # better boosts, though richer houses instead
    # the same numbers as choosing "Best possible" as boosts
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("best"))
    again = next(r for r in tiles._rows if (r["product"], r["level"]) == soap)
    assert again["land"].net == pytest.approx(best[soap]["land"].net)
    row = next(
        r
        for r in range(tiles.table.rowCount())
        if tiles.table.item(r, 0).text() == "Soap" and tiles.table.item(r, 1).text() == "Patricians"
    )
    assert "Lavender Grower" in tiles.table.item(row, tiles.BEST).toolTip()


def lavender_guid(data: GameData, i18n) -> int:
    return next(g for g, f in data.factories.items() if "Egyptian" in f.regions and i18n.name(g) == "Lavender Grower")


def test_items_adding_residents(data: GameData) -> None:
    """Items adding residents: per supplied good (Baker Augcrusta: Bread), flat in range (Acerbas +1, also providing
    the Brooches need) and need providers."""
    from paxplanner.i18n import I18n
    from paxplanner.model.land_value import resident_items

    i18n = I18n(data)
    items = resident_items(data)
    residence = {i18n.name(g): g for g in data.residences}
    acerbas = 160507
    bread = items.supplied_bonus(residence["Plebeian Residence"], 2137)
    assert any(i18n.name(i) == "Baker Augcrusta" and v == 2 for i, v in bread.items())
    assert items.flat_bonus(residence["Patrician Residence"]).get(acerbas) == 1
    brooches = 2156
    assert acerbas in items.providers[(residence["Patrician Residence"], brooches)]
    # only the items asked for, boosted or not
    assert items.supplied_bonus(residence["Plebeian Residence"], 2137, {acerbas: False}) == {}


def test_resident_items_in_the_table() -> None:
    """Best possible: the items the player ticked (none by default) - for the good in the gain, for every residence in
    range in the houses instead, Decimus in percent; sandbox favourites: the items of the tier's favourite residence
    setup; need providers are named."""
    from paxplanner.model.project import ItemSlot
    from paxplanner.model.sandbox import Setup

    ctx, _hub, tiles = _tiles_view()
    plebeians, patricians = _level(ctx.data, "Plebeians"), _level(ctx.data, "Patricians")
    baker = next(i for i, v in tiles.items_index().supplied_bonus(ctx.data.residence_by_level[plebeians]["guid"], 2137).items() if v == 2)
    acerbas, decimus = 160507, 155327
    ctx.settings["tiles_items"] = {}
    plain = tiles.references(best=False)
    assert tiles.best_rows(None, tiles.references(best=True))[(2137, plebeians)]["itemResidents"] == {}
    assert all(ref.items == 0 for ref in tiles.references(best=True).values())
    ctx.settings["tiles_items"] = {str(baker): False, str(acerbas): False, str(decimus): True}
    best = tiles.best_rows(None, tiles.references(best=True))
    bread = best[(2137, plebeians)]
    assert bread["itemResidents"].get(baker) == 2 and bread["needResidents"] == bread["needOwn"] + sum(bread["itemResidents"].values())
    flat = tiles.references(best=True)
    assert flat["Roman"].item_flat == {acerbas: 1.0} and flat["Roman"].residents == pytest.approx(plain["Roman"].residents + 1)
    # Decimus (boost met): +15 % of the Nobles' residents, after Acerbas' +1
    assert flat["Celtic"].item_percent == {decimus: 15.0}
    assert flat["Celtic"].residents == pytest.approx((plain["Celtic"].residents + 1) * 1.15)
    ctx.settings["tiles_items"] = {}
    # the sandbox favourite of the tier
    setups = tiles.sandbox.state.residence(plebeians)
    setups.setups = [Setup([ItemSlot(baker)])]
    setups.favourite = 0
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("sandbox"))
    row = next(r for r in tiles._rows if (r["product"], r["level"]) == (2137, plebeians))
    assert row["itemResidents"] == {baker: 2}
    tiles.boosts.setCurrentIndex(tiles.boosts.findData("none"))
    row = next(r for r in tiles._rows if (r["product"], r["level"]) == (2137, plebeians))
    assert row["itemResidents"] == {}
    tiles.placement.setCurrentIndex(tiles.placement.findData("cheapest"))  # Brooches are made in Albion
    brooches = next(r for r in tiles._rows if (r["product"], r["level"]) == (2156, patricians))
    assert 160507 in brooches["providers"]


def test_best_possible_with_and_without_heroic_items() -> None:
    """Best possible leaves out the heroic items adding residents for a good (Gabrias: Standing Lyres, Hlidaskelfo:
    Loungers), ticked or not; the column next to it has all of them active."""
    ctx, _hub, tiles = _tiles_view()
    lyres, loungers = 2166, 2147
    patricians = _level(ctx.data, "Patricians")
    gabrias, hlidaskelfo = 160093, 160066
    ctx.settings["tiles_items"] = {str(gabrias): {"boosted": True, "heroic": True}}
    references = tiles.references(best=True)
    without = tiles.best_rows(None, references, heroic=False)
    with_heroic = tiles.best_rows(None, references, heroic=True)
    assert without[(lyres, patricians)]["itemResidents"] == {}  # ticked, still left out
    assert without[(loungers, patricians)]["itemResidents"] == {}
    assert with_heroic[(lyres, patricians)]["itemResidents"] == {gabrias: 2.0}
    assert with_heroic[(loungers, patricians)]["itemResidents"] == {hlidaskelfo: 2.0}  # not ticked, still counted
    gain = with_heroic[(loungers, patricians)]["land"].gained - without[(loungers, patricians)]["land"].gained
    assert gain > 0
    ctx.settings["tiles_items"] = {}
    tiles.refresh()
    row = next(r for r in range(tiles.table.rowCount()) if tiles.table.item(r, 0).text().startswith("Loungers"))
    assert tiles.table.item(row, tiles.BEST_HEROIC).data(Qt.ItemDataRole.UserRole) > tiles.table.item(row, tiles.BEST).data(
        Qt.ItemDataRole.UserRole
    )


def test_column_titles_wrap() -> None:
    from paxplanner.ui.hub_tab import wrap_title

    assert max(len(line) for line in wrap_title("Residences to break even", 2).splitlines()) == 13
    assert wrap_title("Residence area / production area ratio", 3).count("\n") == 2
    assert wrap_title("Goods", 3) == "Goods"


def test_sticky_tooltips() -> None:
    """Tooltips as the Item Inspector's pool popup: hover shows the cell's tip, the next cell updates it at once, a
    click on a value pins it, a click on the good does not."""
    from PySide6.QtCore import QEvent, QPoint, QPointF
    from PySide6.QtGui import QHelpEvent, QMouseEvent

    _ctx, _hub, tiles = _tiles_view()
    tiles.setParent(None)
    tiles.resize(1600, 900)
    tiles.show()
    QApplication.processEvents()
    tiles.refresh()
    table, tips = tiles.table, tiles.tips
    viewport = table.viewport()

    def center(row: int, column: int) -> QPoint:
        return table.visualRect(table.model().index(row, column)).center()

    def send_move(pos: QPoint) -> None:
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(pos),
            QPointF(viewport.mapToGlobal(pos)),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        tips.eventFilter(viewport, event)

    pos = center(0, tiles.NET)
    tips.eventFilter(viewport, QHelpEvent(QEvent.Type.ToolTip, pos, viewport.mapToGlobal(pos)))
    assert tips.tip.isVisible() and not tips.tip.pinned and tips.tip.text.text() == table.item(0, tiles.NET).toolTip()
    send_move(center(0, tiles.BREAK_EVEN))
    assert tips.tip.isVisible() and tips.tip.text.text() == table.item(0, tiles.BREAK_EVEN).toolTip()
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(center(0, tiles.NET)),
        QPointF(viewport.mapToGlobal(center(0, tiles.NET))),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tips.eventFilter(viewport, press)
    assert tips.tip.pinned and tips.tip.isVisible()
    tips.tip.hide()
    assert not tips.tip.pinned
    goods = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(center(0, 0)),
        QPointF(viewport.mapToGlobal(center(0, 0))),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tips.eventFilter(viewport, goods)
    assert not tips.tip.pinned  # the good opens the comparison by double-click instead
    tips.tip.hide()
    tiles.close()  # no window left open for the tests after this one


def test_comparison_window_needs_no_horizontal_scrolling() -> None:
    from paxplanner.ui.hub_tab import CompareRegionsDialog

    ctx, _hub, tiles = _tiles_view()
    tiles.placement.setCurrentIndex(tiles.placement.findData("cheapest"))
    patricians = _level(ctx.data, "Patricians")
    row = next(r for r in tiles._rows if (r["product"], r["level"]) == (SOAP, patricians))
    dialog = CompareRegionsDialog(tiles, row)
    dialog.show()
    QApplication.processEvents()
    table = dialog.table
    widths = sum(table.columnWidth(c) for c in range(table.columnCount()))
    assert table.horizontalScrollBar().maximum() == 0 and widths <= table.viewport().width() + 1
    assert "\n" in table.item(0, 1).text() or len(row["land"].tiles) == 1  # a region per line
    dialog.close()


def test_items_dialog_shows_the_inspector_effects() -> None:
    """One card per item with its effect as in the Item Inspector (Acerbas: the Fanum's area effect +1 residents)."""
    from PySide6.QtWidgets import QLabel

    from paxplanner.ui.hub_tab import ResidentItemsDialog

    _ctx, _hub, tiles = _tiles_view()
    dialog = ResidentItemsDialog(tiles, {155327: (True, False)})
    assert len(dialog.cards) == len(tiles.items_index().all_items())
    assert dialog.chosen() == {155327: (True, False)}
    # Gabrias: his residents (Standing Lyres) come from his heroic effect, which gets its own tick
    gabrias = 160093
    assert dialog.cards[gabrias].heroic_box is not None and gabrias not in tiles.items_index().supplied_bonus(
        _residence(tiles, "Patrician Residence"), 2166, {gabrias: (False, False)}
    )
    assert tiles.items_index().supplied_bonus(_residence(tiles, "Patrician Residence"), 2166, {gabrias: (False, True)}) == {gabrias: 2.0}
    card = dialog.cards[160507]
    texts = " ".join(label.text() for label in card.findChildren(QLabel))
    assert "Population" in texts and "+1" in texts
    # the tick sits in the title row, in front of the item's icon
    assert card.use_box is not None and card.box.itemAt(1).layout().itemAt(0).widget() is card.use_box
    assert card.boost_box is not None and not card.boost_box.isEnabled()  # only while the item is used
    card.use_box.setChecked(True)
    assert card.boost_box.isEnabled()
    assert dialog.chosen() == {155327: (True, False), 160507: (False, False)}
    # the boost: the game's hint and what it checks
    assert "The game checks:" in " ".join(label.text() for label in dialog.cards[155327].findChildren(QLabel))


def _residence(tiles, name: str) -> int:
    from paxplanner.i18n import I18n

    i18n = I18n(tiles.ctx.data)
    return next(g for g in tiles.ctx.data.residences if i18n.name(g) == name)
