"""What a trader's fleet brings each island, and how the calculator uses it."""

import pytest

from paxplanner.model.engine import Engine
from paxplanner.model.gamedata import GameData
from paxplanner.model.passive_trade import REFERENCE_ISLANDS, REFERENCE_ROUND_MINUTES, estimate, round_minutes, trade_rates, visit_minutes
from paxplanner.model.project import IslandPlan, PassiveTrade, Plan


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def test_round_matches_the_measurement_and_scales() -> None:
    assert round_minutes(REFERENCE_ISLANDS) == pytest.approx(REFERENCE_ROUND_MINUTES)
    assert round_minutes(REFERENCE_ISLANDS, 150.0) == pytest.approx(REFERENCE_ROUND_MINUTES * 1.5)
    assert round_minutes(10) < round_minutes(20)
    # six ships on the measured round: one arrives about every 10 min
    assert visit_minutes(6, REFERENCE_ISLANDS) == pytest.approx(62.1 / 6)


def test_every_docking_brings_the_budgets_goods() -> None:
    """More islands do not split the goods of a docking: they only make the round longer."""
    good = estimate({1: 40.0}, {1: None}, {}, islands=6, minutes=10.0)[0]
    assert good.per_visit == pytest.approx(40.0)
    assert good.per_minute == pytest.approx(4.0)
    assert not good.limited


def test_stock_limits_what_a_docking_takes() -> None:
    # the stock holds 15 t
    held = estimate({1: 40.0}, {1: None}, {1: 15.0}, islands=1, minutes=10.0)[0]
    assert held.per_visit == pytest.approx(15.0) and held.limited
    # it refills 0.3 t/min for all islands together
    refilled = estimate({1: 40.0}, {1: 0.3}, {1: 15.0}, islands=3, minutes=10.0)[0]
    assert refilled.per_minute == pytest.approx(0.1) and refilled.per_visit == pytest.approx(1.0) and refilled.limited
    # not on offer in this phase
    assert estimate({1: 40.0}, {}, {}, islands=3, minutes=10.0)[0].per_minute == 0.0


def test_statistics_time_replaces_the_estimate() -> None:
    entry = PassiveTrade(tons={1: 12.0}, refill={1: None}, ships=2)
    estimated = trade_rates(entry, 23, 100.0, None)[0]
    assert estimated.per_minute == pytest.approx(12.0 / (62.1 / 2))
    entered = trade_rates(entry, 23, 100.0, 40.0)[0]
    assert entered.per_minute == pytest.approx(12.0 / 40.0)
    # a detour stretches the estimate, not a time from the game
    assert trade_rates(entry, 23, 200.0, None)[0].per_minute == pytest.approx(estimated.per_minute / 2)
    assert trade_rates(entry, 23, 200.0, 40.0)[0].per_minute == pytest.approx(entered.per_minute)


def test_calculator_covers_demand_with_the_budget(data: GameData) -> None:
    region = "Roman"
    session = next(s["guid"] for s in data.playable_sessions() if s.get("regionId") == region)
    level = next(lvl["guid"] for lvl in data.levels_for_region(region) if data.residence_by_level.get(lvl["guid"]))
    island = IslandPlan(name="a", session=session, residences={level: 100})
    base = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    product, line = next((p, ln) for p, ln in base.lines.items() if ln.factory is not None and ln.buildings > 0.1)
    part = line.amount / 2
    # a ship every 10 min with 10 x part tons: part t/min
    trade = PassiveTrade(regions=[region], tons={product: part * 10.0}, refill={product: None})
    plan = Plan(islands=[island], passive_trade={1: trade}, trader_visits={1: 10.0})
    helped = Engine(data, plan, round_buildings=False).solve()[island.id].lines[product]
    assert helped.passive == pytest.approx(part)
    assert helped.amount == pytest.approx(line.amount)
    assert helped.buildings == pytest.approx(line.buildings / 2, rel=0.02)
    # another region's trader does not call here
    other = Plan(islands=[island], passive_trade={1: PassiveTrade(regions=["Celtic"], tons={product: part}, refill={product: None})})
    assert Engine(data, other).solve()[island.id].lines[product].passive == 0.0


def test_more_islands_lengthen_the_round_in_the_calculator(data: GameData) -> None:
    """The island count is live: a new island makes the round longer for all of them."""
    region = "Roman"
    session = next(s["guid"] for s in data.playable_sessions() if s.get("regionId") == region)
    level = next(lvl["guid"] for lvl in data.levels_for_region(region) if data.residence_by_level.get(lvl["guid"]))
    first = IslandPlan(name="a", session=session, residences={level: 400})
    second = IslandPlan(name="b", session=session, residences={level: 400})
    base = Engine(data, Plan(islands=[first]), round_buildings=False).solve()[first.id]
    product = next(p for p, ln in base.lines.items() if ln.factory is not None and ln.buildings > 0.1)
    trade = PassiveTrade(regions=[region], tons={product: 0.01}, refill={product: None}, ships=2)
    one = Engine(data, Plan(islands=[first], passive_trade={1: trade}), round_buildings=False).solve()[first.id]
    two = Engine(data, Plan(islands=[first, second], passive_trade={1: trade}), round_buildings=False).solve()[first.id]
    assert two.lines[product].passive == pytest.approx(one.lines[product].passive / 2)


def test_passive_trade_survives_saving(tmp_path) -> None:
    path = tmp_path / "plan.json"
    trade = PassiveTrade(regions=["Roman"], tons={2139: 5.0}, refill={2139: 0.3}, limits={2139: None}, ships=4)
    plan = Plan(trade_detour=130.0, trade_round_islands=7, passive_trade={5: trade}, trader_visits={5: 22.5})
    plan.save(path)
    loaded = Plan.load(path)
    assert loaded.trade_detour == 130.0 and loaded.trade_round_islands == 7
    assert loaded.trader_visits == {5: 22.5}
    assert loaded.passive_trade[5] == trade


def test_plans_with_old_averages_load_without_them() -> None:
    plan = Plan.from_json({"passive_trade": {"5": {"regions": ["Roman"], "goods": {"2139": 0.25}}}})
    assert plan.passive_trade == {}


def test_used_goods_are_paid_in_the_balance(data: GameData) -> None:
    region = "Roman"
    session = next(s["guid"] for s in data.playable_sessions() if s.get("regionId") == region)
    level = next(lvl["guid"] for lvl in data.levels_for_region(region) if data.residence_by_level.get(lvl["guid"]))
    island = IslandPlan(name="a", session=session, residences={level: 100})
    base = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    product, line = next((p, ln) for p, ln in base.lines.items() if ln.factory is not None and ln.buildings > 0.1)
    assert base.trade_cost == 0.0
    # half the demand arrives
    trade = PassiveTrade(regions=[region], tons={product: line.amount / 2 * 10.0}, refill={product: None})
    plan = Plan(islands=[island], passive_trade={1: trade}, trader_visits={1: 10.0})
    engine = Engine(data, plan, round_buildings=False)
    half = engine.solve()[island.id]
    price = engine.trade_price(product)
    assert price > 0 and half.trade_cost == pytest.approx(line.amount / 2 * price)
    assert half.lines[product].passive_cost == pytest.approx(half.trade_cost)
    # a ship brings more than the island uses: only what it uses is paid
    trade.tons[product] = line.amount * 3 * 10.0
    more = Engine(data, plan, round_buildings=False).solve()[island.id]
    assert more.trade_cost == pytest.approx(line.amount * price)
    # all islands together
    combined = engine.combine(engine.solve().values())
    assert combined.trade_cost == pytest.approx(more.trade_cost)
    assert combined.lines[product].passive == pytest.approx(line.amount)
    # a governor's prices
    assert engine.trade_price(product, "SecondParty") > 0


def test_governor_harbour_supplies_an_island_with_a_route_and_a_price(data: GameData) -> None:
    from paxplanner.model.project import GOVERNOR_PREFIX, GovernorSource, ShipTemplate
    from paxplanner.model.routes import plan_routes

    session = next(s["guid"] for s in data.playable_sessions() if s.get("regionId") == "Roman")
    level = next(lvl["guid"] for lvl in data.levels_for_region("Roman") if data.residence_by_level.get(lvl["guid"]))
    island = IslandPlan(name="a", session=session, residences={level: 400}, map_slot="0")
    base = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    product, line = next((p, ln) for p, ln in base.lines.items() if ln.factory is not None and ln.buildings > 0.1)
    key = f"{GOVERNOR_PREFIX}31100"
    # the governor makes half of what the island needs: the rest comes from traders
    source = GovernorSource(session, "Tarragon", "1", {product: line.amount / 2}, {product: 250.0})
    island.producers[product] = 0
    island.supplied_by[product] = {key: -1.0}
    plan = Plan(islands=[island], governor_sources={31100: source}, ship_templates=[ShipTemplate("Trireme", 37223)])
    engine = Engine(data, plan, round_buildings=False)
    result = engine.solve()[island.id]
    split = engine.import_split(island, product, result.imports[product])
    assert split[key] == pytest.approx(line.amount / 2)
    assert split["trade"] == pytest.approx(line.amount / 2)
    assert result.trade_cost == pytest.approx(line.amount / 2 * engine.trade_price(product, "SecondParty"))
    routes = plan_routes(engine, engine.solve())
    assert len(routes) == 1 and routes[0].source.id == key and routes[0].target is island
    assert routes[0].goods[product] == pytest.approx(line.amount / 2)
    assert routes[0].voyage.sea_out > 0  # both harbours lie on the map
    # a harbour too small for one trip is reported
    source.limits[product] = 0.001
    assert product in plan_routes(engine, engine.solve())[0].stock_limited
    plan.remove_governor_source(31100)
    assert not island.supplied_by


def test_governor_source_survives_saving(tmp_path) -> None:
    from paxplanner.model.project import GovernorSource

    path = tmp_path / "plan.json"
    source = GovernorSource(3245, "Tarragon", "4", {2174: 12.5}, {2174: None})
    Plan(governor_sources={31100: source}).save(path)
    assert Plan.load(path).governor_sources[31100] == source
