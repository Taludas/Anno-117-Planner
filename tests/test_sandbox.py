# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
import pytest

from paxplanner.model.gamedata import GameData
from paxplanner.model.project import ItemSlot, Plan
from paxplanner.model.sandbox import (
    AUTO,
    SUGGESTIONS,
    SandboxState,
    Setup,
    evaluate_factory,
    evaluate_residence,
    factory_attributes,
    items_for,
    officium_slots,
    patron_productivity,
    patrons_for,
    production_groups,
    productivity_breakdown,
    socket_techs,
    suggest_setups,
    villa_slots,
)

LIBERTI = 1499
SHEEP = 2786  # Roman sheep farm: silo module, Eponalia festival
EPONA = 80861
EPONALIA = 99969
BAKERY = 3174
VIGILANT_BAKER = 51635  # an item that only gives the bakery an area effect


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _productivity_item(data: GameData, factory_guid: int) -> int:
    """An item raising the factory's productivity (its regular effect)."""
    for item in data.items.values():
        if factory_guid in item["effect"]["targets"]:
            for buff in item["effect"]["buffs"]:
                if (data.buffs.get(buff) or {}).get("calc", {}).get("productivity", 0) > 0:
                    return item["guid"]
    raise AssertionError("no productivity item")


def test_officium_slots_grow_with_the_discovery(data: GameData) -> None:
    techs = socket_techs(data)
    assert techs, "the discovery adding an Officium socket is in the data"
    assert officium_slots(data, "Roman", []) == (2, 0)
    assert officium_slots(data, "Roman", techs) == (3, 1)


def test_villa_slots_follow_the_prestige_thresholds(data: GameData) -> None:
    assert villa_slots(data, "Roman", 0) == (4, 0)
    assert villa_slots(data, "Roman", 249) == (4, 0)
    assert villa_slots(data, "Roman", 250) == (5, 1)
    assert villa_slots(data, "Egyptian", 400_000) == (11, 7)


def test_every_buildable_factory_is_in_a_chain(data: GameData) -> None:
    for region in ("Roman", "Celtic", "Egyptian"):
        grouped = {f.guid for group in production_groups(data, region) for chain in group.chains for f in chain.factories}
        buildable = {f.guid for f in data.factories.values() if f.in_build_menu and region in f.regions}
        assert grouped == buildable
        # tiers in order, a chain starts with its end building
        groups = production_groups(data, region)
        tiers = [data.levels[g.level]["tier"] for g in groups if g.level in data.levels]
        assert tiers == sorted(tiers)
        for group in groups:
            for chain in group.chains:
                assert chain.factories[0].output == chain.product


def test_item_setup_raises_output_and_counts_buildings(data: GameData) -> None:
    state = SandboxState(data)
    plan = Plan()
    engine = state.engine(plan)
    island = state.island("Roman")
    factory = next(f for f in data.factories.values() if f.in_build_menu and "Roman" in f.regions and f.inputs)
    item = _productivity_item(data, factory.guid)
    plain = evaluate_factory(engine, island, factory, state.settings(engine, factory, Setup(), 2), 1)
    boosted = evaluate_factory(engine, island, factory, state.settings(engine, factory, Setup([ItemSlot(item)]), 2), 1)
    assert plain.productivity == pytest.approx(100.0)
    assert plain.output == pytest.approx(factory.per_minute)
    assert plain.cycle == pytest.approx(factory.cycle_time)
    assert boosted.productivity > plain.productivity
    assert boosted.cycle < plain.cycle
    # items beyond the slots do not count
    assert evaluate_factory(
        engine, island, factory, state.settings(engine, factory, Setup([ItemSlot(item)]), 0), 1
    ).productivity == pytest.approx(100.0)
    five = evaluate_factory(engine, island, factory, state.settings(engine, factory, Setup(), 2), 5)
    assert five.output == pytest.approx(5 * plain.output)
    assert five.workforce_amount == pytest.approx(5 * plain.workforce_amount)
    assert five.inputs[0][1] == pytest.approx(5 * plain.inputs[0][1])


def test_favourite_setup_feeds_the_chain_boosts(data: GameData) -> None:
    state = SandboxState(data)
    plan = Plan()
    factory = next(f for f in data.factories.values() if f.in_build_menu and "Roman" in f.regions)
    setups = state.factory(factory.guid)
    setups.setups.append(Setup([ItemSlot(_productivity_item(data, factory.guid))]))
    engine = state.engine(plan)
    assert state.favourite_boosts(engine, "Roman", plan)[factory.guid].percent == pytest.approx(100.0)
    setups.favourite = 1
    boosted = state.favourite_boosts(engine, "Roman", plan)[factory.guid]
    assert boosted.percent > 100.0
    chain = engine.chain(state.island("Roman"), factory.output, 1.0, "Roman", {factory.guid: boosted})
    assert chain.buildings == pytest.approx(1.0 / (factory.per_minute * boosted.factor))


def test_residence_items_change_the_tier(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    island = state.island("Roman")
    residence = data.residence_by_level[LIBERTI]["guid"]
    item = next(
        i["guid"]
        for i in data.items.values()
        if residence in i["effect"]["targets"]
        and any("Money" in ((data.buffs.get(b) or {}).get("calc", {}).get("attributes") or {}) for b in i["effect"]["buffs"])
    )
    plain = evaluate_residence(engine, island, LIBERTI, [], [], 100)
    with_item = evaluate_residence(engine, island, LIBERTI, [ItemSlot(item)], [], 100)
    assert plain is not None and with_item is not None
    assert plain.houses == 100
    assert with_item.attributes["Money"] != plain.attributes["Money"]
    assert island.residences == {} and island.residence_items == []  # the sandbox island stays untouched


def test_state_round_trip(data: GameData) -> None:
    state = SandboxState(data)
    state.villa, state.prestige, state.use_plan = True, 1500.0, False
    state.island("Celtic").devotion = 500.0
    setups = state.factory(next(iter(data.factories)))
    setups.setups.append(Setup([ItemSlot(next(iter(data.items)), True)]))
    setups.favourite, setups.count, setups.aqueduct = 1, 7, True
    state.residence(LIBERTI).effects.append(42)
    copy = SandboxState(data, state.to_json())
    assert copy.to_json() == state.to_json()
    assert copy.island("Celtic").devotion == 500.0
    assert copy.residence(LIBERTI).count == 1  # one residence by default: values per house
    assert SandboxState(data, None).use_plan


def test_silo_needs_eponas_wonder_and_burns_grain(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    sheep = data.factories[SHEEP]
    state.factory(SHEEP).silo = True
    assert not state.settings(engine, sheep, Setup(), 2).silo  # locked
    state.wonders.add(EPONA)
    engine = state.engine(Plan())
    settings = state.settings(engine, sheep, Setup(), 2)
    assert settings.silo
    silo = engine.silo_for(sheep)
    grain = silo["inputs"][0]["product"]
    result = evaluate_factory(engine, state.island("Roman"), sheep, settings, 3)
    assert dict(result.inputs)[grain] == pytest.approx(3 * 60.0 / silo["cycleTime"] * silo["inputs"][0]["amount"])


def test_festival_prestige_reaches_the_radius(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    sheep = data.factories[SHEEP]
    island = state.island("Roman")
    settings = state.settings(engine, sheep, Setup(), 2)
    assert not [p for p in factory_attributes(engine, island, sheep, settings) if p.radius]
    island.island_effects.append(EPONALIA)
    radius = [p for p in factory_attributes(engine, island, sheep, settings) if p.radius]
    assert any(p.attribute == "Prestige" and p.part.value > 0 and p.part.source == "festival" for p in radius)


def test_auto_patron_picks_the_best_one_with_its_devotion(data: GameData) -> None:
    state = SandboxState(data)
    factory = next(f for f in data.factories.values() if f.in_build_menu and "Roman" in f.regions and patrons_for(data, f.guid))
    engine = state.engine(Plan())
    assert state.factory_patron(engine, factory, "Roman") is None  # no devotion yet
    patron = patrons_for(data, factory.guid)[0]
    state.devotion[patron] = 50_000.0
    assert state.factory(factory.guid).patron == AUTO
    chosen = state.factory_patron(engine, factory, "Roman")
    if chosen is not None:
        plain = evaluate_factory(engine, state.with_patron("Roman", None), factory, state.settings(engine, factory, Setup(), 2), 1)
        with_patron = evaluate_factory(engine, state.with_patron("Roman", chosen), factory, state.settings(engine, factory, Setup(), 2), 1)
        assert with_patron.output >= plain.output
        assert with_patron.patron == chosen
    state.factory(factory.guid).patron = 0
    assert state.factory_patron(engine, factory, "Roman") is None


def test_productivity_breakdown_adds_up(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    factory = next(f for f in data.factories.values() if f.in_build_menu and "Roman" in f.regions and f.inputs)
    item = _productivity_item(data, factory.guid)
    result = evaluate_factory(engine, state.island("Roman"), factory, state.settings(engine, factory, Setup([ItemSlot(item)]), 2), 1)
    parts = productivity_breakdown(data, factory, result.boost)
    assert parts.base == 100.0
    assert [p.source for p in parts.parts] == ["item"] and parts.parts[0].guid == item
    total = (parts.base + sum(p.value for p in parts.base_parts)) * (100.0 + sum(p.value for p in parts.parts)) / 100.0
    for factor in parts.factors:
        total *= factor.value
    assert total == pytest.approx(parts.total)


def test_items_with_only_area_effects_are_offered(data: GameData) -> None:
    assert VIGILANT_BAKER in {i["guid"] for i in items_for(data, BAKERY)}


def test_suggestions_fill_the_slots_with_the_best_items(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    island = state.island("Roman")
    factory = next(f for f in data.factories.values() if f.in_build_menu and "Roman" in f.regions and f.inputs)
    base = state.settings(engine, factory, Setup(), 3)
    suggestions = suggest_setups(engine, island, factory, base, 3)
    assert suggestions and {name for name, _ in suggestions} <= set(SUGGESTIONS)
    plain = evaluate_factory(engine, island, factory, base, 1)
    for name, items in suggestions:
        assert 0 < len(items) <= 3 and len({s.item for s in items}) == len(items)
        result = evaluate_factory(engine, island, factory, state.settings(engine, factory, Setup(items), 3), 1)
        if name == "productivity":
            assert result.output > plain.output
    assert len({frozenset(s.item for s in items) for _, items in suggestions}) == len(suggestions)  # no duplicates


def test_old_setup_format_still_loads() -> None:
    assert Setup.from_json([[42, True]]).items == [ItemSlot(42, True)]
    assert Setup.from_json({"items": [[42, False]], "name": "extra"}) == Setup([ItemSlot(42)], "extra")


def test_output_and_maintenance_suggestions_leave_out_heroic_items(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    island = state.island("Roman")
    for factory in [f for f in data.factories.values() if f.in_build_menu and "Roman" in f.regions][:40]:
        for name, items in suggest_setups(engine, island, factory, state.settings(engine, factory, Setup(), 3), 3):
            if name != "extra":
                assert not any((data.items[s.item].get("heroicEffect") or {}).get("buffs") for s in items), (factory.guid, name)


def test_patron_productivity_follows_the_milestones(data: GameData) -> None:
    assert patron_productivity(data, EPONA, SHEEP, 0.0) == 0.0
    assert patron_productivity(data, EPONA, SHEEP, 8000.0) == pytest.approx(80.0)  # milestone 8,000: x80 of +1 %


def test_sandbox_has_its_own_volcano_and_seasons(data: GameData) -> None:
    state = SandboxState(data)
    plan = Plan()
    plan.volcano.enabled = True
    plan.seasons.enabled = True
    state.plan.seasons.enabled = False
    engine_plan = state.engine_plan(plan)
    assert not engine_plan.volcano.enabled and not engine_plan.seasons.enabled  # the sandbox's, not the plan's
    state.copy_from_plan(plan, [])
    assert state.engine_plan(plan).volcano.enabled and state.engine_plan(plan).seasons.enabled


PILEUS_FELTER = 3188
LIBERTINE = 51386  # changes neither output nor maintenance of the Pileus Felter
OAT_FARM = 2200


def test_suggestions_fill_free_slots_and_skip_an_empty_third_row(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    felter = data.factories[PILEUS_FELTER]
    suggestions = dict(suggest_setups(engine, state.island("Roman"), felter, state.settings(engine, felter, Setup(), 3), 3))
    assert set(suggestions) == {"productivity", "maintenance"}  # no extra goods or heroic items for it
    assert len(suggestions["productivity"]) == 3 and LIBERTINE in {s.item for s in suggestions["productivity"]}
    assert len(suggestions["maintenance"]) == 3


def test_maintenance_never_turns_into_income(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    for guid in (OAT_FARM, SHEEP):
        factory = data.factories[guid]
        for _, items in suggest_setups(engine, state.island("Roman"), factory, state.settings(engine, factory, Setup(), 3), 3):
            result = evaluate_factory(engine, state.island("Roman"), factory, state.settings(engine, factory, Setup(items), 3), 1)
            assert result.money >= 0.0 and result.workforce_amount >= 0.0


def test_residence_breakdown_adds_up(data: GameData) -> None:
    from paxplanner.model.sandbox import residence_breakdown, residence_trial

    state = SandboxState(data)
    engine = state.engine(Plan())
    residence = data.residence_by_level[LIBERTI]
    items = [ItemSlot(i["guid"]) for i in items_for(data, residence["guid"])[:3]]
    trial = residence_trial(state.island("Roman"), LIBERTI, items, [], 100)
    level = next(lvl for lvl in engine.solve_island(trial).levels if lvl.level == LIBERTI)
    parts = residence_breakdown(engine, trial, level)
    assert sum(p.value for p in parts["residents"]) == pytest.approx(level.residents)
    assert sum(p.value for p in parts["workforce"]) == pytest.approx(level.workforce_supply)
    for attribute, total in level.attributes.items():
        if attribute != "Population" and total:
            assert sum(p.value for p in parts[attribute]) == pytest.approx(total), attribute
    assert any(p.source == "need" for p in parts["Money"])


def test_needs_are_chosen_per_tier(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    residence = data.residence_by_level[LIBERTI]
    food = next(e["need"] for e in residence["needs"] if data.needs[e["need"]].get("residents") and not e["onlyThroughBuff"])
    every = evaluate_residence(engine, state.island("Roman"), LIBERTI, [], [], 100)
    fewer = evaluate_residence(engine, state.island("Roman"), LIBERTI, [], [], 100, [food])
    assert every is not None and fewer is not None
    assert fewer.residents < every.residents
    assert food not in {n for n, _ in fewer.needs}


def test_items_for_needs_a_tier_lacks_are_not_offered(data: GameData) -> None:
    from paxplanner.model.sandbox import residence_relevant

    residence = data.residence_by_level[LIBERTI]
    requested = {data.needs[e["need"]]["product"] for e in residence["needs"] if not e["onlyThroughBuff"]}
    # a bonus on a need the tier does not have (e.g. +Happiness from a theatre) changes nothing
    lacking = next(
        g
        for g, b in data.buffs.items()
        if set(b.get("calc") or {}) == {"needAttributes"}
        and not set(b["calc"]["needAttributes"].get("products") or []) & requested
        and b["calc"]["needAttributes"].get("attributes")
    )
    assert not residence_relevant(data, [lacking], residence)
    having = next(
        g
        for g, b in data.buffs.items()
        if set(b.get("calc") or {}) == {"needAttributes"} and set(b["calc"]["needAttributes"].get("products") or []) & requested
    )
    assert residence_relevant(data, [having], residence)


def test_public_buildings_without_the_need_add_residents(data: GameData) -> None:
    from paxplanner.model.sandbox import add_public_buildings, public_buildings_for, residence_breakdown, residence_trial

    state = SandboxState(data)
    engine = state.engine(Plan())
    plebeians = 1496
    residence = data.residence_by_level[plebeians]
    temple = next(s for s in public_buildings_for(data, residence, "Roman") if s["loca"]["english"] == "Temple")
    trial = residence_trial(state.island("Roman"), plebeians, [], [], 100)
    level = next(lvl for lvl in engine.solve_island(trial).levels if lvl.level == plebeians)
    before = (level.residents, level.workforce_supply, level.attributes.get("Belief", 0.0))
    parts = residence_breakdown(engine, trial, level)
    for key, extra in add_public_buildings(engine, level, [temple]).items():
        parts.setdefault(key, []).extend(extra)
    assert level.residents == pytest.approx(before[0] + 2 * 100)  # Temple: +2 residents per residence in range
    assert level.workforce_supply > before[1]
    assert level.attributes["Belief"] == pytest.approx(before[2] + 6 * 100)
    assert sum(p.value for p in parts["residents"]) == pytest.approx(level.residents)
    assert sum(p.value for p in parts["workforce"]) == pytest.approx(level.workforce_supply)
    needs = {e["need"] for e in residence["needs"]}
    assert all(not needs & set(s.get("providedNeeds") or []) for s in public_buildings_for(data, residence, "Roman"))


def test_residences_hold_only_their_own_residents(data: GameData) -> None:
    state = SandboxState(data)
    engine = state.engine(Plan())
    level = evaluate_residence(engine, state.island("Roman"), LIBERTI, [], [], 1)
    assert level is not None and level.building_residents == 0.0
    residence = data.residence_by_level[LIBERTI]
    supplied = sum(data.needs[e["need"]].get("residents", 0.0) for e in residence["needs"] if not e["onlyThroughBuff"])
    assert level.residents == pytest.approx(supplied)  # the needs of one Liberti residence, nothing else
    factor = data.levels[LIBERTI]["populationToWorkforceFactor"]
    assert level.workforce_supply == pytest.approx(level.residents * factor)


def test_chosen_city_status_acts_on_the_residences(data: GameData) -> None:
    from paxplanner.model.sandbox import city_status_attributes, residence_breakdown, residence_trial

    state = SandboxState(data)
    status = next(s for s in data.city_status["Roman"] if any(v for v in (s.get("attributes") or {}).get("Roman", {}).values()))
    engine = state.engine(Plan())
    plain = evaluate_residence(engine, state.island("Roman"), LIBERTI, [], [], 10)
    state.city_status["Roman"] = status["guid"]
    engine = state.engine(Plan())
    trial = residence_trial(state.island("Roman"), LIBERTI, [], [], 10)
    level = evaluate_residence(engine, state.island("Roman"), LIBERTI, [], [], 10)
    assert plain is not None and level is not None
    effects = city_status_attributes(engine, status, LIBERTI)
    for attribute, value in effects.items():
        if attribute != "Population":
            assert level.attributes.get(attribute, 0.0) - plain.attributes.get(attribute, 0.0) == pytest.approx(value * 10)
    full = next(lvl for lvl in engine.solve_island(trial).levels if lvl.level == LIBERTI)
    parts = residence_breakdown(engine, trial, full)
    assert any(p.source == "cityStatus" for ps in parts.values() for p in ps)


def test_workshop_setups_are_presets_in_the_boost_dialog(data: GameData) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.model.project import IslandPlan
    from paxplanner.model.sandbox import BuildingSetups, Setup
    from paxplanner.ui.dialogs import FactoryBoostDialog
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    factory = next(f for f in ctx.data.factories.values() if "Roman" in f.regions and f.raw.get("aqueduct"))
    usable = [i["guid"] for i in ctx.data.items.values() if factory.guid in i["effect"]["targets"]][:3]
    assert len(usable) >= 2
    setups = BuildingSetups(setups=[Setup([ItemSlot(usable[0])]), Setup([ItemSlot(usable[1])])], favourite=1, aqueduct=True)
    ctx.settings["hub_production"] = {"factories": {str(factory.guid): setups.to_json()}}
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Roman")
    dialog = FactoryBoostDialog(ctx, Icons(ctx.data), IslandPlan("A", session), factory)
    # the favourite comes first, with its star
    assert dialog.presets.count() == 3 and dialog.presets.itemText(1).startswith("★")
    dialog._apply_preset(1)
    ticked = [g for g, (row, _) in dialog._item_rows.items() if row.checkState(0) == Qt.CheckState.Checked]
    assert ticked == [usable[1]] and dialog.settings.items == [ItemSlot(usable[1])]
    assert dialog.settings.aqueduct
    dialog._apply_preset(2)
    assert [s.item for s in dialog.settings.items] == [usable[0]]
    # without setups in the Workshop the choice is off
    ctx.settings["hub_production"] = {}
    assert not FactoryBoostDialog(ctx, Icons(ctx.data), IslandPlan("B", session), factory).presets.isEnabled()
