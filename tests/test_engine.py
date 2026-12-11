# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
import json

import pytest

from paxplanner.model.engine import Engine, IslandResult
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import FactorySettings, IslandPlan, ItemSlot, Plan, SeasonSettings, VolcanoSettings, WonderSettings

LIBERTI = 1499
PLEBEIANS = 1496
OAT_FARM = 2200
OATS = 2068
SARDINES = 2088


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _session(data: GameData, region: str) -> int:
    return next(s["guid"] for s in data.playable_sessions() if s["regionId"] == region)


def _solve(data: GameData, island: IslandPlan, **plan_kwargs) -> tuple[Engine, IslandResult]:
    plan = Plan(islands=[island], **plan_kwargs)
    engine = Engine(data, plan, round_buildings=False)
    return engine, engine.solve()[island.id]


def test_residents_and_consumption_scale_with_houses(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    engine, result = _solve(data, island, difficulty={"NeedConsumption": "Low"})
    assert engine.consumption_factor == 1.0
    level = result.levels[0]
    residence = data.residence_by_level[LIBERTI]
    expected_residents = 100 * sum(data.needs[n["need"]]["residents"] for n in residence["needs"] if not n["onlyThroughBuff"])
    assert level.residents - level.building_residents == pytest.approx(expected_residents)  # houses only
    rate = next(n["consumptionRate"] for n in residence["needs"] if data.needs[n["need"]]["product"] == SARDINES)
    assert result.lines[SARDINES].amount == pytest.approx(100 * rate)

    island.residences[LIBERTI] = 200
    _, doubled = _solve(data, island, difficulty={"NeedConsumption": "Low"})
    assert doubled.lines[SARDINES].amount == pytest.approx(2 * result.lines[SARDINES].amount)


def test_difficulty_consumption_factor(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    _, low = _solve(data, island, difficulty={"NeedConsumption": "Low"})
    _, high = _solve(data, island, difficulty={"NeedConsumption": "VeryHigh"})
    assert high.lines[SARDINES].amount == pytest.approx(1.75 * low.lines[SARDINES].amount)


def test_chain_inputs_are_propagated(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    _, result = _solve(data, island)
    # porridge is made from oats: the oat farm must produce what the porridge stands consume
    porridge_line = next(line for line in result.lines.values() if line.factory and OATS in dict(line.factory.inputs))
    assert result.lines[OATS].amount == pytest.approx(porridge_line.inputs[OATS])


def test_aqueduct_boost_reduces_buildings(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300})
    _, base = _solve(data, island)
    island.factories[OAT_FARM] = FactorySettings(aqueduct=True)
    _, boosted = _solve(data, island)
    assert boosted.lines[OATS].boost.percent > 100
    assert boosted.lines[OATS].buildings < base.lines[OATS].buildings
    assert boosted.lines[OATS].amount == pytest.approx(base.lines[OATS].amount)


def test_manual_productivity(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300})
    _, base = _solve(data, island)
    island.factories[OAT_FARM] = FactorySettings(manual_productivity=100)
    _, doubled = _solve(data, island)
    assert doubled.lines[OATS].buildings == pytest.approx(base.lines[OATS].buildings / 2)


def test_foreign_goods_are_imported_and_can_be_supplied(data: GameData) -> None:
    latium = IslandPlan("Roma", _session(data, "Roman"), residences={LIBERTI: 100})
    albion = IslandPlan("Britannia", _session(data, "Celtic"), residences={})
    plan = Plan(islands=[latium, albion])
    results = Engine(data, plan).solve()
    imports = results[latium.id].imports
    assert imports, "Latium residents need goods that are only produced in other regions"
    product = next(p for p in imports if any("Celtic" in f.regions for f in data.producers.get(p, [])))
    latium.supplied_by[product] = {albion.id: -1.0}
    results = Engine(data, plan).solve()
    assert product in results[albion.id].lines
    assert results[albion.id].lines[product].amount == pytest.approx(imports[product])


def test_item_effect_applies_only_to_targets(data: GameData) -> None:
    item = next(
        i
        for i in data.items.values()
        if OAT_FARM in i["effect"]["targets"] and any(data.buffs[b]["calc"].get("productivity", 0) > 0 for b in i["effect"]["buffs"])
    )
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300})
    island.factories[OAT_FARM] = FactorySettings(items=[ItemSlot(item["guid"])])
    _, result = _solve(data, island)
    assert result.lines[OATS].boost.percent > 100
    assert any(a.source == "item" for a in result.lines[OATS].boost.applied)


def test_patron_milestones(data: GameData) -> None:
    milestones = [{"devotion": 50, "buffScaling": 10}, {"devotion": 100, "buffScaling": 20}]
    assert Engine.patron_scale(milestones, 0) == 0
    assert Engine.patron_scale(milestones, 75) == pytest.approx(10)
    assert Engine.patron_scale(milestones, 1000) == pytest.approx(20)


def test_combined_all_islands(data: GameData) -> None:
    a = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    b = IslandPlan("B", _session(data, "Roman"), residences={LIBERTI: 50, PLEBEIANS: 20})
    engine = Engine(data, Plan(islands=[a, b]))
    results = engine.solve()
    total = engine.combine(results.values())
    assert total.residents == pytest.approx(results[a.id].residents + results[b.id].residents)
    assert total.lines[SARDINES].amount == pytest.approx(results[a.id].lines[SARDINES].amount + results[b.id].lines[SARDINES].amount)


def test_tiles_include_fields(data: GameData) -> None:
    engine = Engine(data, Plan())
    tiles = engine.factory_tiles(data.factories[OAT_FARM])
    assert tiles["building"] > 0
    assert tiles["modules"] == pytest.approx(data.factories[OAT_FARM].raw["moduleLimit"])


def test_attributes_income_and_city_status(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300, PLEBEIANS: 400})
    _, result = _solve(data, island)
    assert result.attributes["Population"] >= result.residents  # public buildings add Population to buildings in range
    assert result.income > 0
    status = result.city_status
    assert status is not None
    group_population = result.status_population
    assert all(group_population >= r["population"] for r in status["required"])
    if result.next_city_status:
        assert any(group_population < r["population"] for r in result.next_city_status["required"])


def test_manual_for_target(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    island.factories[OAT_FARM] = FactorySettings(aqueduct=True)
    engine = Engine(data, Plan(islands=[island]))
    factory = data.factories[OAT_FARM]
    island.factories[OAT_FARM].manual_productivity = engine.manual_for_target(island, factory, 250)
    assert engine.boost(island, factory).percent == pytest.approx(250)


def test_game_order(data: GameData) -> None:
    wood = next(g for g, p in data.products.items() if (p.get("loca") or {}).get("english") == "Wood")
    bread = next(g for g, p in data.products.items() if (p.get("loca") or {}).get("english") == "Bread")
    assert data.product_order(wood) < data.product_order(bread)


def test_import_split_between_islands_and_trade(data: GameData) -> None:
    roma = IslandPlan("Roma", _session(data, "Roman"), residences={LIBERTI: 300})
    a = IslandPlan("A", _session(data, "Roman"))
    b = IslandPlan("B", _session(data, "Roman"))
    plan = Plan(islands=[roma, a, b])
    engine = Engine(data, plan)
    total = engine.solve()[roma.id].lines[SARDINES].amount
    roma.producers[SARDINES] = 0
    roma.supplied_by[SARDINES] = {a.id: 1.0, b.id: 0.5}
    results = Engine(data, plan).solve()
    assert results[a.id].lines[SARDINES].amount == pytest.approx(1.0)
    assert results[b.id].lines[SARDINES].amount == pytest.approx(0.5)
    split = Engine(data, plan).import_split(roma, SARDINES, total)
    assert split["trade"] == pytest.approx(total - 1.5)


def test_wonder_applies_above_threshold(data: GameData) -> None:
    ceres = next(p for p in data.patrons.values() if p.get("wonder") and (p.get("loca") or {}).get("english") == "Ceres")
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300}, patron=ceres["guid"], devotion=0)
    low = Engine(data, Plan(islands=[island])).boost(island, data.factories[OAT_FARM])
    island.devotion = data.religion_balancing["wonderThreshold"]
    high = Engine(data, Plan(islands=[island])).boost(island, data.factories[OAT_FARM])
    assert high.base > low.base


def test_building_attributes_count(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300, PLEBEIANS: 300})
    plan = Plan(islands=[island])
    full = Engine(data, plan).solve()[island.id]
    island.public_coverage = 50.0
    half = Engine(data, plan).solve()[island.id]
    # public building needs (e.g. Plebeians' services) and their attribute effects reach only half of the island
    assert half.attributes != full.attributes
    assert sum(lvl.residents for lvl in half.levels) < sum(lvl.residents for lvl in full.levels)


def _fertile_soil(data: GameData) -> int:
    return next(g for g in data.volcano_effects if any(data.buffs[b]["calc"].get("productivity") for b in data.effects[g]["buffs"]))


def test_volcano_phase_effects(data: GameData) -> None:
    config = data.volcanoes[0]
    island = IslandPlan("A", _session(data, config["region"]), residences={LIBERTI: 300})
    farm = data.factories[OAT_FARM]
    fertile = _fertile_soil(data)

    def boost(**settings):
        return Engine(data, Plan(islands=[island], volcano=VolcanoSettings(enabled=True, **settings))).boost(island, farm)

    off = Engine(data, Plan(islands=[island])).boost(island, farm)
    bloom = next(p["guid"] for p in config["phases"] if fertile in p["effects"] and len(p["effects"]) > 3)
    winter = next(p["guid"] for p in config["phases"] if fertile not in p["effects"] and len(p["effects"]) > 3)
    # Fertile Soil scales with the Volcanic Soil level, only when unlocked
    assert boost(phase=bloom, level=1).productivity == off.productivity
    level1 = boost(phase=bloom, level=1, effects=[fertile]).productivity - off.productivity
    level3 = boost(phase=bloom, level=3, effects=[fertile]).productivity - off.productivity
    assert level1 > 0 and level3 == pytest.approx(3 * level1)
    # Ashfall in the volcanic winter multiplies farm productivity (x0.25)
    assert boost(phase=winter).factor == pytest.approx(off.factor * 0.25)
    # the average weights every phase with its duration
    average = boost(effects=[fertile], level=3).factor
    assert off.factor * 0.25 < average < boost(phase=bloom, level=3, effects=[fertile]).factor
    # other regions are not affected
    other = IslandPlan("B", next(s["guid"] for s in data.playable_sessions() if s["regionId"] != config["region"]))
    sources = Engine(data, Plan(islands=[other], volcano=VolcanoSettings(enabled=True, effects=[fertile]))).island_sources(other)
    assert not any(s.source == "volcano" for s in sources)


def test_obsidian_by_product_stays_next_to_demand(data: GameData) -> None:
    config = data.volcanoes[0]
    obsidian = next(iter(data.deposit_products))
    tiers = {level: 400 for level in island_levels(data, config["region"])}
    island = IslandPlan("A", _session(data, config["region"]), residences=tiers)
    plain = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id].lines[obsidian]
    unlocked = [
        e["effect"]
        for e in config["effects"]
        if any(
            x.get("product") == obsidian
            for b in data.effects[e["effect"]]["buffs"]
            for x in data.buffs[b]["calc"].get("additionalOutputs", [])
        )
    ]
    plan = Plan(islands=[island], volcano=VolcanoSettings(enabled=True, level=5, effects=unlocked))
    line = Engine(data, plan, round_buildings=False).solve()[island.id].lines[obsidian]
    assert line.deposit and plain.byproduct == 0
    assert line.amount == pytest.approx(plain.amount)  # gross demand of the workshops
    assert line.byproduct > 0


def island_levels(data: GameData, region: str) -> list[int]:
    return [level["guid"] for level in data.levels_for_region(region)]


def test_wonder_splendour(data: GameData) -> None:
    amphitheatre = next(w for w in data.wonders.values() if len(w["ranks"]) >= 4 and w["ranks"][3].get("additionalEffect"))
    bread_buff = data.effects[amphitheatre["ranks"][3]["additionalEffect"]]
    assert any(data.buffs[b]["calc"].get("additionalNeeds") for b in bread_buff["buffs"])
    session = _session(data, "Roman")
    island = IslandPlan("A", session, residences={LIBERTI: 100})
    base = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    island.wonders = {amphitheatre["guid"]: WonderSettings(rank=4, coverage=50.0)}
    ranked = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    # attributes of buildings in range: more residents per house (for half of the houses)
    assert ranked.levels[0].residents > base.levels[0].residents
    # rank IV: Bread becomes a need of the Liberti in range
    bread = next(n for n in data.needs.values() if n["guid"] in bread_buff_needs(data, bread_buff))
    assert ranked.levels[0].houses == base.levels[0].houses
    assert any(need == bread["guid"] and amount > 0 for need, amount in ranked.levels[0].needs)
    assert not any(need == bread["guid"] for need, _ in base.levels[0].needs)


def bread_buff_needs(data: GameData, effect: dict) -> set[int]:
    return {n for b in effect["buffs"] for n in data.buffs[b]["calc"].get("additionalNeeds", [])}


def _floodplain_factory(data: GameData, config: dict) -> int:
    dry = data.effects[config["seasons"][0]["effects"][0]["effect"]]
    return next(g for g in dry["targets"] if g in data.factories)


def test_seasons_average_output_per_season(data: GameData) -> None:
    config = data.seasons[0]
    island = IslandPlan("E", _session(data, config["region"]))
    factory = data.factories[_floodplain_factory(data, config)]

    def output(**settings) -> float:
        boost = Engine(data, Plan(islands=[island], seasons=SeasonSettings(**settings))).boost(island, factory)
        return boost.factor * (1.0 + boost.extra_same)

    plain = output(enabled=False)
    dry, flood = (s["duration"] for s in config["seasons"])
    share = dry / (dry + flood)
    # harvest: one extra good every cycle (x2); flood: x0.25 -> weighted per season, not multiplied
    assert output() == pytest.approx(plain * (share * 2.0 + (1 - share) * 0.25))
    assert output(phase=config["seasons"][1]["guid"]) == pytest.approx(plain * 0.25)
    # an unlock nothing in the game grants (Hapyography) does not change the flood penalty
    unlock = config["seasons"][1]["scaleUnlock"]
    assert not any(u["obtainable"] for u in config["unlocks"] if u["guid"] == unlock)
    assert output(unlocks=[unlock]) == pytest.approx(output())


def test_silo_consumes_grain_and_boosts_the_farm(data: GameData) -> None:
    silo = next(m for m in data.silo_modules if (m.get("loca") or {}).get("english") == "Silo")
    farm = next(f for f in data.factories.values() if f.raw.get("additionalModule") == silo["guid"] and "Roman" in f.regions)
    grain = silo["inputs"][0]["product"]
    island = IslandPlan("S", _session(data, "Roman"))
    island.extra_demand = {farm.output: 10.0}
    plain = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    island.factory(farm.guid).silo = True
    # without Epona's wonder the silo does nothing: no boost, no grain
    locked = Engine(data, Plan(islands=[island]), round_buildings=False)
    assert not locked.unlocked(silo["guid"])
    assert locked.boost(island, farm).percent == pytest.approx(plain.lines[farm.output].boost.percent)
    assert grain not in locked.solve()[island.id].lines or f"silo:{farm.guid}" not in locked.solve()[island.id].lines[grain].consumers
    # the wonder: any island of the plan worshipping Epona with the wonder threshold's devotion
    threshold = data.religion_balancing["wonderThreshold"]
    temple = IslandPlan("E", _session(data, "Celtic"), patron=data.wonder_unlocks[silo["guid"]], devotion=threshold - 1)
    assert not Engine(data, Plan(islands=[island, temple])).unlocked(silo["guid"])
    temple.devotion = threshold
    engine = Engine(data, Plan(islands=[island, temple]), round_buildings=False)
    assert engine.unlocked(silo["guid"])
    with_silo = engine.solve()[island.id]
    boost = engine.boost(island, farm)
    assert boost.productivity >= 100 and boost.extra_same > 0  # +100 % productivity, +1 good every 3 cycles
    assert with_silo.lines[farm.output].buildings < plain.lines[farm.output].buildings
    # the silo itself consumes grain (1 t every 300 s per farm)
    assert with_silo.lines[grain].consumers.get(f"silo:{farm.guid}", 0.0) > 0
    assert grain not in plain.lines or f"silo:{farm.guid}" not in plain.lines[grain].consumers


def test_area_boost_needs_its_source(data: GameData) -> None:
    thoth_area = next(
        g
        for g, a in data.area_boosts.items()
        if any(s["type"] == "patron-wonder" for e in data.effects.values() if a["grantedBy"] in e["buffs"] for s in e.get("sources", []))
    )
    area = data.area_boosts[thoth_area]
    patron = next(
        p for p in data.patrons.values() if p.get("wonder") and area["grantedBy"] in data.effects.get(p["wonder"], {}).get("buffs", [])
    )
    factory = data.factories[next(g for g in area["effect"]["targets"] if g in data.factories)]
    region = next(iter(factory.regions))
    island = IslandPlan("T", _session(data, region), patron=patron["guid"], devotion=0)
    island.factory(factory.guid).effects = [thoth_area]
    low = Engine(data, Plan(islands=[island])).boost(island, factory).productivity
    island.devotion = data.religion_balancing["wonderThreshold"]
    engine = Engine(data, Plan(islands=[island]))
    assert thoth_area in engine.available_area_boosts(island)
    island.factory(factory.guid).effects = []
    without = engine.boost(island, factory).productivity
    island.factory(factory.guid).effects = [thoth_area]
    assert engine.boost(island, factory).productivity == pytest.approx(without + 20.0)
    assert low < engine.boost(island, factory).productivity


def test_deposit_capped_per_eruption_and_shortfall_imported(data: GameData) -> None:
    config = data.volcanoes[0]
    lode = config["lode"]
    obsidian = lode["product"]
    session = _session(data, config["region"])
    tiers = {level["guid"]: 400 for level in data.levels_for_region(config["region"])}
    unlocked = [e["effect"] for e in config["effects"] if e.get("unlockTech")]
    volcano = VolcanoSettings(enabled=True, level=5, effects=unlocked)
    small = IslandPlan("A", session, residences=tiers, island_size="Small")
    engine = Engine(data, Plan(islands=[small], volcano=volcano), round_buildings=False)
    line = engine.solve()[small.id].lines[obsidian]
    cycle = engine.volcano_cycle_minutes(config)
    assert line.deposit_rate == pytest.approx(lode["maximum"]["Small"] / cycle)
    assert line.shortfall == pytest.approx(line.amount - min(line.byproduct, line.deposit_rate))
    # Thermic Shock raises the deposit
    plan = Plan(islands=[small], volcano=volcano, techs=[lode["increaseTech"]], tech_counts={lode["increaseTech"]: 2})
    bigger = Engine(data, plan, round_buildings=False).solve()[small.id].lines[obsidian]
    assert bigger.deposit_rate == pytest.approx((lode["maximum"]["Small"] + 2 * lode["increasePerTech"]) / cycle)
    # the shortfall comes from another island when chosen as source
    helper = IslandPlan("B", session, island_size="Continental")
    small.supplied_by = {obsidian: {helper.id: -1.0}}
    results = Engine(data, Plan(islands=[small, helper], volcano=volcano), round_buildings=False).solve()
    assert results[small.id].imports[obsidian] == pytest.approx(line.shortfall)
    assert results[helper.id].lines[obsidian].amount == pytest.approx(line.shortfall)


def test_splendour_extras_stay_at_higher_ranks(data: GameData) -> None:
    amphitheatre = next(w for w in data.wonders.values() if len(w["ranks"]) >= 4 and w["ranks"][3].get("additionalEffect"))
    bread = bread_buff_needs(data, data.effects[amphitheatre["ranks"][3]["additionalEffect"]])
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    island.wonders = {amphitheatre["guid"]: WonderSettings(rank=len(amphitheatre["ranks"]))}
    result = Engine(data, Plan(islands=[island]), round_buildings=False).solve()[island.id]
    assert any(need in bread and amount > 0 for need, amount in result.levels[0].needs)


def test_population_attribute_equals_residents(data: GameData) -> None:
    # public buildings' +Population counts for residences in range (as residents), never for production buildings
    for region in ("Roman", "Celtic", "Egyptian"):
        island = IslandPlan("P", _session(data, region), residences={lvl["guid"]: 300 for lvl in data.levels_for_region(region)})
        result = Engine(data, Plan(islands=[island])).solve()[island.id]
        assert result.attributes.get("Population", 0.0) == pytest.approx(result.residents)
        assert result.status_population == pytest.approx(result.residents)


def test_buildings_in_range_add_inhabitants_of_their_tier(data: GameData) -> None:
    island = IslandPlan("B", _session(data, "Roman"), residences={LIBERTI: 300, PLEBEIANS: 300})
    result = Engine(data, Plan(islands=[island])).solve()[island.id]
    by_level = {lvl.level: lvl for lvl in result.levels}
    # e.g. the Oat Farm (a Liberti building) next to a Market: inhabitants count as Liberti, workforce included
    assert by_level[LIBERTI].building_residents > 0
    level = data.levels[LIBERTI]
    assert by_level[LIBERTI].workforce_supply == pytest.approx(by_level[LIBERTI].residents * level["populationToWorkforceFactor"])
    # they consume nothing: consumption is the same with 0 % public building coverage (no building inhabitants)
    island.public_coverage = 0.0
    without = Engine(data, Plan(islands=[island])).solve()[island.id]
    sardines = result.lines[SARDINES].amount
    assert without.lines[SARDINES].amount == pytest.approx(sardines)


def test_houses_supplied_per_limiting_building(data: GameData) -> None:
    # Oysters with Caviar: one Sturgeon Hatchery (river slot) -> 0.667 t/min -> ~88.6 Patrician residences on low consumption
    oysters_caviar, hatchery, patricians = 2140, 2971, 1498
    island = IslandPlan("A", _session(data, "Roman"))
    engine = Engine(data, Plan(islands=[island], difficulty={"NeedConsumption": "Low"}), round_buildings=False)
    chain = engine.chain(island, oysters_caviar, 5.0, "Roman")
    per_building = chain.output_per_building(hatchery)
    assert per_building == pytest.approx(60 / 90)
    rates = {level: rate for level, rate, _ in engine.house_consumption(island, oysters_caviar, "Roman")}
    assert per_building / rates[patricians] == pytest.approx(88.56, abs=0.05)


def test_public_coverage_per_tier_and_building(data: GameData) -> None:
    from paxplanner.model.project import Plan as StoredPlan

    market, tavern = 3527, 3528
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300, PLEBEIANS: 300})

    def solve() -> dict[int, float]:
        result = Engine(data, Plan(islands=[island])).solve()[island.id]
        return {lvl.level: lvl.residents - lvl.building_residents for lvl in result.levels}

    full = solve()
    # only this tier loses this building's need, for this share of its residences
    island.public_coverages = {LIBERTI: {market: 50.0}}
    half = solve()
    assert half[LIBERTI] == pytest.approx(full[LIBERTI] - 300 * 0.5 * data.needs[2750]["residents"])
    assert half[PLEBEIANS] == pytest.approx(full[PLEBEIANS])
    # at 0 % for one tier the building still serves the other
    island.public_coverages = {LIBERTI: {market: 0.0}}
    engine = Engine(data, Plan(islands=[island]))
    assert engine.tier_public_coverage(island, LIBERTI)[market] == 0.0
    assert engine.tier_public_coverage(island, PLEBEIANS)[market] == 100.0
    assert tavern in engine.tier_public_coverage(island, LIBERTI)
    assert not set(engine.tier_public_coverage(island, LIBERTI)) & set(data.wonders)

    # the values survive saving, and a plan from before keeps its one share for all tiers and buildings
    island.public_coverages = {LIBERTI: {market: 40.0}}
    restored = StoredPlan.from_json(json.loads(json.dumps(Plan(islands=[island]).to_json()))).islands[0]
    assert restored.public_coverages == island.public_coverages
    old = Plan(islands=[IslandPlan("B", _session(data, "Roman"), residences={LIBERTI: 300}, public_coverage=50.0)]).to_json()
    del old["islands"][0]["public_coverages"]
    loaded = StoredPlan.from_json(old).islands[0]
    assert Engine.public_share(loaded, LIBERTI, market) == 0.5


def test_public_building_that_is_no_need_of_the_tier(data: GameData) -> None:
    temple = next(s for s in data.infrastructure["publicServices"] if s["guid"] == 3619)
    effect = temple["attributeEffects"][0]
    residence = data.residence_by_level[LIBERTI]
    assert residence["guid"] in effect["targets"] and not {e["need"] for e in residence["needs"]} & set(temple["providedNeeds"])
    per_house = effect["attributes"]["Population"]
    belief = effect["attributes"]["Belief"]

    def solve(island: IslandPlan) -> IslandResult:
        return Engine(data, Plan(islands=[island])).solve()[island.id]

    def houses(result: IslandResult) -> float:
        lvl = next(lvl for lvl in result.levels if lvl.level == LIBERTI)
        return lvl.residents - lvl.building_residents

    # nobody on the island needs a temple: it isn't there until it's entered for the tier
    alone = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 300})
    engine = Engine(data, Plan(islands=[alone]))
    assert engine.tier_public_coverage(alone, LIBERTI)[3619] == 0.0
    base = solve(alone)
    alone.public_coverages = {LIBERTI: {3619: 50.0}}
    entered = solve(alone)
    assert houses(entered) == pytest.approx(houses(base) + 300 * 0.5 * per_house)
    assert entered.attributes["Belief"] - base.attributes.get("Belief", 0.0) >= 300 * 0.5 * belief - 1e-6

    # a tier with the need brings the temple: Liberti count at the island's default until a share is entered
    tier = next(g for g, r in data.residence_by_level.items() if 2759 in {e["need"] for e in r["needs"]})
    shared = IslandPlan("B", _session(data, "Roman"), residences={LIBERTI: 300, tier: 100})
    assert Engine(data, Plan(islands=[shared])).tier_public_coverage(shared, LIBERTI)[3619] == 100.0
    full = solve(shared)
    shared.public_coverages = {LIBERTI: {3619: 25.0}}
    assert houses(solve(shared)) == pytest.approx(houses(full) - 300 * 0.75 * per_house)


def test_needs_dialog_edits_public_coverage() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.ui.residence_options import NeedsPickDialog
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    island = IslandPlan("A", _session(ctx.data, "Roman"), residences={LIBERTI: 300})
    residence = ctx.data.residence_by_level[LIBERTI]
    coverage = ctx.engine().tier_public_coverage(island, LIBERTI)
    dialog = NeedsPickDialog(ctx, Icons(ctx.data), "Liberti", residence, set(), None, coverage)
    assert 3527 in dialog.spins and 3619 in dialog.spins  # Market is a need, Temple reaches them anyway
    assert dialog.spins[3527].value() == 100 and dialog.spins[3619].value() == 0
    assert dialog.coverage_changes() == {}
    # directly below the tier's own public buildings
    others = dialog.tree.topLevelItem(1)
    assert others.text(0) == ctx.t("calc.needsPublicExtra") and not others.isExpanded()
    assert dialog.tree.topLevelItem(0).isExpanded()
    assert dialog.tree.topLevelItem(0).text(0) == ctx.i18n.loca(ctx.data.need_categories[ctx.data.needs[2750]["category"]])

    def row(text: str):
        iterator = QTreeWidgetItemIterator(dialog.tree)
        while iterator.value():
            if iterator.value().text(0) == text:
                return iterator.value()
            iterator += 1
        raise AssertionError(text)

    def residents_of(text: str) -> str:
        return dialog.tree.itemWidget(row(text), 1).text()

    total = ctx.t("calc.needsTotalInRange")
    before = residents_of(total)
    dialog.spins[3527].setValue(50)
    dialog.spins[3619].setValue(50)
    assert dialog.coverage_changes() == {3527: 50.0, 3619: 50.0}
    assert "+6" in before and "+6.5" in residents_of(total)  # Market -0.5, Temple +1
    # an unticked need's box is off
    market = row(ctx.i18n.loca(ctx.data.needs[2750]))
    market.setCheckState(0, Qt.CheckState.Unchecked)
    assert not dialog.spins[3527].isEnabled()
    # the Workshop's dialog stays without boxes
    plain = NeedsPickDialog(ctx, Icons(ctx.data), "Liberti", residence, set())
    assert plain.tree.columnCount() == 3 and not plain.spins


def test_needs_dialog_shows_long_sums_in_full() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator

    app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.ui import theme
    from paxplanner.ui.residence_options import ATTRIBUTES_COLUMN, NeedsPickDialog
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    tier = next(g for g, r in ctx.data.residence_by_level.items() if 2759 in {e["need"] for e in r["needs"]})
    island = IslandPlan("A", _session(ctx.data, "Roman"), residences={LIBERTI: 300, tier: 100})
    residence = ctx.data.residence_by_level[LIBERTI]
    dialog = NeedsPickDialog(ctx, Icons(ctx.data), "Liberti", residence, set(), None, ctx.engine().tier_public_coverage(island, LIBERTI))
    theme.load_fonts()
    dialog.setStyleSheet(theme.stylesheet())
    dialog.setFont(theme.body_font(11))
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    app.processEvents()
    dialog.tree.topLevelItem(1).setExpanded(True)
    app.processEvents()
    column = dialog.tree.columnWidth(ATTRIBUTES_COLUMN)
    iterator = QTreeWidgetItemIterator(dialog.tree)
    widest = 0
    while iterator.value():
        widget = dialog.tree.itemWidget(iterator.value(), ATTRIBUTES_COLUMN)
        if widget is not None:
            assert widget.sizeHint().width() <= column
            widest = max(widest, widget.sizeHint().width())
        iterator += 1
    assert widest > 320  # the sum of this category is longer than the column used to be
    # the total's name isn't cut off either
    total = dialog.tree.topLevelItem(dialog.tree.topLevelItemCount() - 1)
    assert QFontMetrics(total.font(0)).horizontalAdvance(total.text(0)) < dialog.tree.columnWidth(0)
    # nothing is pushed out of the window (unless the screen is too small for it): the boxes still fit beside the column
    fits = dialog.tree.header().length() <= dialog.tree.viewport().width()
    assert fits or dialog.width() >= dialog.screen().availableGeometry().width()
    dialog.close()


def test_residents_per_house_and_villa_coverage(data: GameData) -> None:
    def population(item: dict) -> float:
        return sum(
            ((data.buffs.get(b) or {}).get("calc") or {}).get("attributes", {}).get("Population", 0.0) for b in item["effect"]["buffs"]
        )

    item = data.items[149292]  # Nanny (villa specialist): +2 Population for Plebeian residences in range
    island = IslandPlan("A", _session(data, "Roman"), residences={PLEBEIANS: 100})
    _, plain = _solve(data, island)
    level = next(lvl for lvl in plain.levels if lvl.level == PLEBEIANS)
    assert sum(level.per_house.values()) * 100 == pytest.approx(level.residents - level.building_residents)

    island.residence_items = [ItemSlot(item["guid"])]
    _, full = _solve(data, island)
    island.villa_coverage = 50.0
    _, half = _solve(data, island)
    gain_full = next(lvl for lvl in full.levels if lvl.level == PLEBEIANS).per_house["effects"] - level.per_house["effects"]
    gain_half = next(lvl for lvl in half.levels if lvl.level == PLEBEIANS).per_house["effects"] - level.per_house["effects"]
    assert gain_full == pytest.approx(population(item))
    assert gain_half == pytest.approx(gain_full / 2)


def test_residence_area_effects_per_tier(data: GameData) -> None:
    thermopolia, tech, shrine_of_mars = 151414, 151419, 99057  # porridge stands (research) / Shrine of Mars (building)
    island = IslandPlan("A", _session(data, "Roman"), residences={PLEBEIANS: 100})
    plain = next(lvl for lvl in _solve(data, island)[1].levels if lvl.level == PLEBEIANS)
    island.residence_effects = {PLEBEIANS: {thermopolia: 50.0, shrine_of_mars: 100.0}}
    without_tech = next(lvl for lvl in _solve(data, island)[1].levels if lvl.level == PLEBEIANS)
    with_tech = next(lvl for lvl in _solve(data, island, techs=[tech])[1].levels if lvl.level == PLEBEIANS)
    # the shrine always counts, Thermopolia only once researched - for half of the residences
    assert without_tech.per_house["effects"] - plain.per_house["effects"] == pytest.approx(1.0)
    assert with_tech.per_house["effects"] - without_tech.per_house["effects"] == pytest.approx(0.5)


def test_need_attributes_per_tier(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    level = _solve(data, island)[1].levels[0]
    residence = data.residence_by_level[LIBERTI]
    need = next(data.needs[n["need"]] for n in residence["needs"] if data.needs[n["need"]]["product"] == SARDINES)
    assert level.need_attributes[SARDINES] == pytest.approx({k: 100 * v for k, v in need["attributes"].items()})


def test_villa_workforce_modifier(data: GameData) -> None:
    trainer = 92878  # Equestrian Trainer: +15 % workforce from Equites residences
    residence = next(t for t in data.items[trainer]["effect"]["targets"] if t in data.residences)
    level = data.residences[residence]["populationLevel"]
    island = IslandPlan("A", _session(data, "Roman"), residences={level: 100}, public_coverage=0.0)
    plain = next(lvl for lvl in _solve(data, island)[1].levels if lvl.level == level)
    island.residence_items = [ItemSlot(trainer)]
    boosted = next(lvl for lvl in _solve(data, island)[1].levels if lvl.level == level)
    factor = data.levels[level]["populationToWorkforceFactor"]
    houses = plain.residents - plain.building_residents
    assert boosted.workforce_supply - plain.workforce_supply == pytest.approx(houses * factor * 0.15)


def test_villa_additional_workforce(data: GameData) -> None:
    euphrosyne = 51288  # Liberti residences also provide their full workforce as Plebeian workforce
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    plain = _solve(data, island)[1]
    extra = data.buffs[data.items[euphrosyne]["effect"]["buffs"][0]]["calc"]["additionalWorkforces"][0]
    island.residence_items = [ItemSlot(euphrosyne)]
    island.villa_coverage = 50.0
    engine, boosted = _solve(data, island)
    level = next(lvl for lvl in boosted.levels if lvl.level == LIBERTI)
    own = data.levels[LIBERTI]["workforce"]
    assert boosted.workforce_supply[own] == pytest.approx(plain.workforce_supply[own])
    gained = boosted.workforce_supply.get(extra, 0.0) - plain.workforce_supply.get(extra, 0.0)
    assert gained == pytest.approx(engine.house_workforce(level) * 0.5)


def test_producers_of_other_regions_only_in_the_hub(data: GameData) -> None:
    # a good made in Latium and Aegyptus (e.g. minerals): the Egyptian building cannot be built in Latium
    product, latium, egypt = next(
        (p, roman, other)
        for p, factories in data.producers.items()
        for roman in factories
        for other in factories
        if roman.regions == ["Roman"] and other.regions == ["Egyptian"]
    )
    island = IslandPlan("A", _session(data, "Roman"))
    island.producers[product] = egypt.guid
    assert Engine(data, Plan(islands=[island])).chosen_factory(island, product, "Roman") is latium
    assert Engine(data, Plan(islands=[island]), foreign_producers=True).chosen_factory(island, product, "Roman") is egypt


def test_switched_off_dlcs_are_removed() -> None:
    no_egypt = GameData(disabled_dlcs={3})
    assert "Egyptian" not in {s["regionId"] for s in no_egypt.playable_sessions()}
    assert not no_egypt.seasons and all("Egyptian" not in f.regions or len(f.regions) > 1 for f in no_egypt.factories.values())
    no_ash = GameData(disabled_dlcs={1})
    assert not no_ash.volcanoes and not no_ash.deposit_products
    no_hippodrome = GameData(disabled_dlcs={2})
    assert len(no_hippodrome.wonders) == len(GameData().wonders) - 1
    # DLC goods (obsidian, statuettes) are neither needed nor produced any more
    full = GameData()
    dlc_goods = {g for g, p in full.products.items() if g not in no_ash.products}
    assert dlc_goods
    tiers = {lvl["guid"]: 200 for lvl in no_ash.levels_for_region("Roman")}
    island = IslandPlan("A", next(s["guid"] for s in no_ash.playable_sessions() if s["regionId"] == "Roman"), residences=tiers)
    result = Engine(no_ash, Plan(islands=[island])).solve()[island.id]
    assert not dlc_goods & set(result.lines)


def test_missing_fertility_and_granting_items(data: GameData) -> None:
    barley_farm, barley_fertility, specialist = 2799, 2212, 54060  # Albion barley; item: Barley fertility 75 %
    farm = data.factories[barley_farm]
    assert farm.raw.get("neededFertility") == barley_fertility
    island = IslandPlan("A", _session(data, "Celtic"))
    island.extra_demand = {farm.output: 5.0}
    full = _solve(data, island)[1].lines[farm.output]
    # the island lacks the fertility: no production, the good is imported
    island.missing_fertilities = [barley_fertility]
    missing = _solve(data, island)[1]
    assert missing.lines[farm.output].no_fertility and farm.output in missing.imports
    # a specialist grants the fertility at 75 %: productivity x0.75
    island.factories[barley_farm] = FactorySettings(items=[ItemSlot(specialist)])
    engine, granted = _solve(data, island)
    line = granted.lines[farm.output]
    assert not line.imported and engine.boost(island, farm).fertility == pytest.approx(0.75)
    assert line.buildings == pytest.approx(full.buildings / 0.75)


CERNUNNOS = 50242
CHARCOAL_BURNER_CELTIC = 5977
RESIN = 31695


def test_fuel_is_burned_by_time_not_by_cycle(data: GameData) -> None:
    from paxplanner.model.engine import Boost

    engine = Engine(data, Plan(islands=[]))
    tessera_works = data.factories[3203]
    assert tessera_works.cycle_time == 120
    # in-game: both bellows techs (+50 %) -> 180 s burn time, 0.33 t/min for the 120 s Tessera Works
    assert engine.fuel_per_building(tessera_works, Boost(fuel_duration=50.0)) == pytest.approx(1 / 3)
    sixty = next(f for f in data.factories.values() if f.raw.get("needsFuel") and f.cycle_time == 60)
    assert engine.fuel_per_building(sixty, Boost(fuel_duration=50.0)) == pytest.approx(1 / 3)


def test_patron_wonder_works_on_every_island(data: GameData) -> None:
    celtic = _session(data, "Celtic")
    residences = {1500: 300, 1501: 200, 1503: 100}
    worshipper = IslandPlan("A", celtic, residences=dict(residences), patron=CERNUNNOS, devotion=6000)
    other = IslandPlan("B", celtic, residences=dict(residences))
    charcoal = data.factories[CHARCOAL_BURNER_CELTIC]
    engine = Engine(data, Plan(islands=[worshipper, other]), round_buildings=False)
    for island in (worshipper, other):
        assert engine.boost(island, charcoal).extra_other.get(RESIN, 0.0) > 0.0
    worshipper.devotion = 3000
    engine = Engine(data, Plan(islands=[worshipper, other]), round_buildings=False)
    assert RESIN not in engine.boost(other, charcoal).extra_other


def test_byproduct_keeps_the_line_and_reduces_buildings(data: GameData) -> None:
    island = IslandPlan("A", _session(data, "Celtic"), residences={1500: 300, 1501: 200, 1503: 100}, patron=CERNUNNOS, devotion=6000)
    _, result = _solve(data, island)
    line = result.lines[RESIN]
    # the demand stays visible, the charcoal burners' by-product covers part or all of it
    assert line.amount == pytest.approx(sum(line.consumers.values()))
    assert line.covered > 0.0 and CHARCOAL_BURNER_CELTIC in line.byproduct_from
    assert line.byproduct == pytest.approx(sum(line.byproduct_from.values()))
    assert line.buildings * line.factory.per_minute * line.boost.factor == pytest.approx(line.net_amount)


VINO_VERITAS = 38446
CELTIC_VINEYARD = 23723


def test_fertility_the_region_never_has(data: GameData) -> None:
    # grapes never grow in Albion: the Celtic vineyard needs Vino Veritas (50 % fertility -> 50 % productivity)
    assert not data.natural_fertility(2205, "Celtic")
    assert data.natural_fertility(2205, "Roman")
    island = IslandPlan("A", _session(data, "Celtic"), residences={1500: 300, 1501: 200, 1502: 100})
    vineyard = data.factories[CELTIC_VINEYARD]
    engine = Engine(data, Plan(islands=[island]))
    assert engine.boost(island, vineyard).fertility == 0.0
    engine = Engine(data, Plan(islands=[island], techs=[VINO_VERITAS]))
    assert engine.boost(island, vineyard).fertility == pytest.approx(0.5)


IPHITUS = 160048  # Iphitus of Iolia: Spinner item, heroic effect on all clothiers


def test_item_radius_effects_on_residences(data: GameData) -> None:
    # the item's buff gives its building a radius effect on residences: +2 Prestige around the Spinner (regular),
    # +1 residents and +1 income around every clothier (heroic) - with the share of residences in range per tier
    regular, heroic = 166504, 166508
    assert data.residence_area_effects[regular]["item"] == IPHITUS
    assert data.residence_area_effects[heroic]["item"] == IPHITUS
    island = IslandPlan("A", _session(data, "Roman"), residences={LIBERTI: 100})
    engine = Engine(data, Plan(islands=[island]))
    assert not {regular, heroic} & engine.available_residence_effects(island)  # item not used
    spinner = next(g for g in data.items[IPHITUS]["effect"]["targets"] if "Roman" in data.factories[g].regions)
    island.factories[spinner] = FactorySettings(items=[ItemSlot(IPHITUS)])
    available = engine.available_residence_effects(island)
    assert {regular, heroic} <= available  # placed for the Spinner: its radius and its heroic effect are there
    residence = data.residence_by_level[LIBERTI]["guid"]
    before = engine.residence_boost(island, residence)
    island.residence_effects[LIBERTI] = {heroic: 50.0}  # half of the Liberti houses near a clothier
    after = engine.residence_boost(island, residence)
    assert after.residents_per_house - before.residents_per_house == pytest.approx(0.5)
    assert after.attributes.get("Money", 0.0) - before.attributes.get("Money", 0.0) == pytest.approx(0.5)


EGYPT_BARLEY_FIELD = 151993
GRANARY_FARMS = {152969: 15.0, 153059: 25.0, 153060: 35.0}  # granary tier -> productivity of farms in its radius


def test_granaries_boost_farms_in_range(data: GameData) -> None:
    by_emitter = {b["emitters"][0]: g for g, b in data.building_boosts.items()}
    assert set(GRANARY_FARMS) <= set(by_emitter)
    farm = data.factories[EGYPT_BARLEY_FIELD]
    island = IslandPlan("A", _session(data, "Egyptian"))
    engine = Engine(data, Plan(islands=[island]), round_buildings=False)
    base = engine.boost(island, farm)
    for granary, productivity in GRANARY_FARMS.items():
        effect = by_emitter[granary]
        assert EGYPT_BARLEY_FIELD in data.building_boosts[effect]["effect"]["targets"]
        settings = FactorySettings(building_effects=[effect])
        sources = [s for s in engine.factory_sources(island, farm, settings) if s.source == "area"]
        assert [(s.guid, s.scale) for s in sources] == [(granary, 1.0)]
        assert engine.boost(island, farm, settings).productivity == pytest.approx(base.productivity + productivity)
    # saved with the plan; older plans stored a share per effect
    island.factories[EGYPT_BARLEY_FIELD] = FactorySettings(building_effects=[by_emitter[153060]])
    raw = Plan(islands=[island]).to_json()
    assert Plan.from_json(raw).islands[0].factories[EGYPT_BARLEY_FIELD].building_effects == [by_emitter[153060]]
    raw["islands"][0]["factories"][EGYPT_BARLEY_FIELD]["building_effects"] = {str(by_emitter[153060]): 60.0}
    assert Plan.from_json(raw).islands[0].factories[EGYPT_BARLEY_FIELD].building_effects == [by_emitter[153060]]


def test_granaries_in_range_do_not_stack(data: GameData) -> None:
    """Since game 3.0.1 a larger granary blocks the smaller ones' buffs (BlocksOtherBuffs): farms in range of several
    granaries get the largest one; with shares the smaller one counts for the farms the larger does not reach."""
    by_emitter = {b["emitters"][0]: g for g, b in data.building_boosts.items()}
    farm = data.factories[EGYPT_BARLEY_FIELD]
    island = IslandPlan("A", _session(data, "Egyptian"))
    engine = Engine(data, Plan(islands=[island]), round_buildings=False)
    base = engine.boost(island, farm).productivity
    every = FactorySettings(building_effects=[by_emitter[g] for g in GRANARY_FARMS])
    assert engine.boost(island, farm, every).productivity == pytest.approx(base + 35.0)
    large, medium = by_emitter[153060], by_emitter[153059]
    half = FactorySettings(building_effects=[large, medium], shares={f"building:{large}": 50.0})
    assert engine.boost(island, farm, half).productivity == pytest.approx(base + 0.5 * 35.0 + 0.5 * 25.0)


def test_building_materials_add_end_buildings_and_their_chain(data: GameData) -> None:
    """The switch adds the wanted end buildings with their inputs, at the productivity set for each building; the
    "In game" comparison reads the same lines."""
    concrete = next(p for p in data.construction_materials if (data.products[p].get("loca") or {}).get("english") == "Concrete")
    island = IslandPlan("Quarry", _session(data, "Roman"), materials={concrete: 3})
    _, result = _solve(data, island)
    assert concrete not in result.lines  # the switch is off

    island.materials_on = True
    _, result = _solve(data, island)
    line = result.lines[concrete]
    assert abs(line.buildings - 3) < 1e-6 and line.inputs
    assert all(product in result.lines for product in line.inputs)
    assert line.consumers["material"] == line.amount
    assert line.factory is not None

    # more productivity on the end building: more output and input for the same three buildings
    island.factories[line.factory.guid] = FactorySettings(manual_productivity=100.0)
    _, boosted = _solve(data, island)
    assert abs(boosted.lines[concrete].buildings - 3) < 1e-6 and boosted.lines[concrete].amount > line.amount
    input_product = next(iter(line.inputs))
    assert boosted.lines[input_product].buildings > result.lines[input_product].buildings

    # productivity on an input building: fewer of those for the same demand
    input_factory = result.lines[input_product].factory
    assert input_factory is not None
    island.factories[input_factory.guid] = FactorySettings(manual_productivity=100.0)
    _, both = _solve(data, island)
    assert both.lines[input_product].buildings < boosted.lines[input_product].buildings


def test_building_materials_survive_saving(data: GameData) -> None:
    island = IslandPlan("Quarry", _session(data, "Roman"), materials={2178: 3}, materials_on=True)
    loaded = Plan.from_json(json.loads(json.dumps(Plan(islands=[island]).to_json()))).islands[0]
    assert loaded.materials_on and loaded.materials == {2178: 3}


def test_fixed_buildings_of_another_type(data: GameData) -> None:
    """Fixed buildings of a type run at full output and supply first; the island's producer (the most productive
    type) covers the rest, or its suppliers do. Beyond the demand they make a surplus."""
    washer, mine = 31753, 50280
    if not all(g in data.factories for g in (washer, mine)):
        pytest.skip("game data without the gold producers")
    gold_ore = data.factories[mine].output
    rate_washer, rate_mine = data.factories[washer].per_minute, data.factories[mine].per_minute
    island = IslandPlan("Cinis", 3245, id="c", extra_demand={gold_ore: 5.0}, fixed_producers={washer: 9})
    other = IslandPlan("Roma", 3245, id="r")
    plan = Plan(islands=[island, other])
    line = Engine(data, plan, round_buildings=False).solve()["c"].lines[gold_ore]
    assert line.factory.guid == mine and line.fixed_output == pytest.approx(9 * rate_washer)
    assert line.buildings == pytest.approx((5.0 - 9 * rate_washer) / rate_mine) and line.surplus == 0.0
    workforce = data.factories[washer].raw.get("workforce")
    if workforce:
        assert Engine(data, plan, round_buildings=False).solve()["c"].workforce_demand.get(workforce, 0.0) > 0
    # the rest from another island: the fixed buildings stay, only the rest is imported
    island.supplied_by = {gold_ore: {"r": -1.0}}
    result = Engine(data, plan, round_buildings=False).solve()["c"]
    assert result.imports[gold_ore] == pytest.approx(5.0 - 9 * rate_washer) and result.lines[gold_ore].fixed_output > 0
    # more fixed output than demand: a surplus, no import
    island.extra_demand = {gold_ore: 1.0}
    result = Engine(data, plan, round_buildings=False).solve()["c"]
    assert gold_ore not in result.imports and result.lines[gold_ore].surplus == pytest.approx(9 * rate_washer - 1.0)


def test_restored_pyramid_belief(data: GameData) -> None:
    """The finished Pyramid Restoration Project (game 3.0.2) gives every island of a region Belief: +1500 in Aegyptus,
    +800 in Latium, +500 in Albion. Kept as empire effects; the island's Belief is what its devotion rises to."""
    effects = {entry["region"]: effect for effect, entry in data.project_area_effects.items()}
    assert {r: data.project_area_effects[e]["attributes"] for r, e in effects.items()} == {
        "Egyptian": {"Belief": 1500.0},
        "Roman": {"Belief": 800.0},
        "Celtic": {"Belief": 500.0},
    }
    islands = [IslandPlan(region, _session(data, region), residences={}) for region in ("Egyptian", "Roman", "Celtic")]
    before = Engine(data, Plan(islands=islands)).solve()
    engine = Engine(data, Plan(islands=islands, global_effects=list(effects.values())))
    after = engine.solve()
    for island, region in zip(islands, ("Egyptian", "Roman", "Celtic"), strict=True):
        bonus = data.project_area_effects[effects[region]]["attributes"]["Belief"]
        gained = after[island.id].attributes.get("Belief", 0.0) - before[island.id].attributes.get("Belief", 0.0)
        assert gained == pytest.approx(bonus)
        assert after[island.id].area_attributes == {effects[region]: {"Belief": bonus}}
    total = engine.combine(after.values())
    assert sum(v["Belief"] for v in total.area_attributes.values()) == pytest.approx(2800.0)


def test_restored_pyramid_supplies_its_need(data: GameData) -> None:
    """The Pyramid need of Chanters and Gymnasiarchs has no building: the finished project supplies it on every island
    in Aegyptus (whatever the public coverage), and nothing does before."""
    pyramid = next(iter(data.project_needs))
    effect = next(e for e, entry in data.project_area_effects.items() if pyramid in entry["needs"])
    need = data.needs[pyramid]
    island = IslandPlan("Delta", _session(data, "Egyptian"), residences={150511: 100}, public_coverage=0.0)
    _, before = _solve(data, island)
    engine, after = _solve(data, island, global_effects=[effect])
    assert engine.public_need_share(island, 150511, pyramid) == 1.0
    for attribute, value in need["attributes"].items():
        if attribute != "Population":
            gained = after.attributes.get(attribute, 0.0) - before.attributes.get(attribute, 0.0)
            assert gained >= 100 * value - 1e-6  # the need's attributes for all 100 houses (Belief adds 1500 on top)
    assert Engine(data, Plan(islands=[island])).public_need_share(island, 150511, pyramid) == 0.0
