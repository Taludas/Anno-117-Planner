"""Savegame import: the merge rules, the autosave pick, the tool lookup, and (with a save and the tools at hand) the
whole import of a real savegame."""

import os
import time
from pathlib import Path

import pytest

from paxplanner.model.gamedata import GameData
from paxplanner.model.project import FactorySettings, IslandPlan, ItemSlot, Plan
from paxplanner.savegame.importer import city_names, merge_savegame
from paxplanner.savegame.tools import TOOLS, find_tool

LATIUM, LIBERTI, SARDINES = 3245, 1499, 2088


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _save() -> Plan:
    """What a savegame gives: one known island (by its game key), one new island that supplies it."""
    known = IslandPlan(
        "Roma", LATIUM, id="a8513", game_key=8513, residences={LIBERTI: 300}, existing={2693: 4}, patron=43594, devotion=2500.0
    )
    known.factories = {2693: FactorySettings(items=[ItemSlot(41350, True)], aqueduct=True)}
    known.missing_fertilities = [1234]
    known.island_size = "XL"
    known.harbour, known.piers = 3403, 2
    known.supplied_by = {SARDINES: {"a9025": -1.0}}
    new = IslandPlan("Ostia", LATIUM, id="a9025", game_key=9025, residences={LIBERTI: 50})
    new.supplied_by = {SARDINES: {"a8513": -1.0}}
    save = Plan(islands=[known, new], techs=[10, 11], tech_counts={11: 2}, dominant_patron=43594)
    return save


def _plan() -> Plan:
    roma = IslandPlan("roma", LATIUM, id="x1", residences={LIBERTI: 900}, existing={2693: 1})
    roma.factory(2693).manual_productivity = 15.0
    roma.disabled_needs = {LIBERTI: [2750]}
    roma.supplied_by = {SARDINES: {"x2": -1.0}}
    other = IslandPlan("Capua", LATIUM, id="x2")
    return Plan(islands=[roma, other], techs=[1], research_queue=[5])


def test_merge_protected_keeps_the_planning() -> None:
    plan = _plan()
    report = merge_savegame(plan, _save(), protected=True)
    roma = plan.islands[0]
    # matched by region and name (the first import), and linked to the game island from now on
    assert report.updated == ["roma"] and roma.game_key == 8513
    # what is built and set in the game
    assert roma.existing == {2693: 4}
    assert roma.factories[2693].items == [ItemSlot(41350, True)] and roma.factories[2693].aqueduct
    assert roma.factories[2693].manual_productivity == 15.0  # a manual productivity stays
    assert (roma.patron, roma.devotion, roma.island_size, roma.harbour, roma.piers) == (43594, 2500.0, "XL", 3403, 2)
    assert roma.missing_fertilities == [1234]
    # the planning stays: residences, suppliers, need choices, the research queue
    assert roma.residences == {LIBERTI: 900}
    assert roma.supplied_by == {SARDINES: {"x2": -1.0}} and roma.disabled_needs == {LIBERTI: [2750]}
    assert plan.techs == [10, 11] and plan.tech_counts == {11: 2} and plan.research_queue == [5]
    # the new island is added; its supplier points at the plan's island
    assert report.added == ["Ostia"]
    ostia = plan.islands[-1]
    assert ostia.supplied_by == {SARDINES: {"x1": -1.0}}


def test_merge_without_protection_takes_the_residences_and_matches_by_game_key() -> None:
    plan = _plan()
    merge_savegame(plan, _save(), protected=True)
    plan.islands[0].name = "Roma (renamed in the plan)"
    save = _save()
    save.islands[0].residences = {LIBERTI: 420}
    report = merge_savegame(plan, save, protected=False)
    # the second import finds the island by its game island, also after a rename; nothing is added twice
    assert report.updated == ["Roma (renamed in the plan)", "Ostia"] and not report.added
    assert plan.islands[0].residences == {LIBERTI: 420} and report.residences
    assert len(plan.islands) == 3


def test_merge_takes_the_residence_coverages_of_the_save_tiers() -> None:
    plan = _plan()
    plan.islands[0].residence_effects = {LIBERTI: {111: 100.0}, 9999: {222: 40.0}}  # 9999: a tier only planned
    save = _save()
    save.islands[0].residence_effects = {LIBERTI: {111: 35.5}}
    save.islands[0].public_coverages = {LIBERTI: {3527: 80.0, 3528: 0.0}}
    save.islands[0].villa_coverage = 21.0
    save.islands[0].factories[2693].shares = {"aqueduct": 60.0}
    merge_savegame(plan, save)
    roma = plan.islands[0]
    assert roma.residence_effects == {LIBERTI: {111: 35.5}, 9999: {222: 40.0}}
    assert roma.public_coverages[LIBERTI] == {3527: 80.0, 3528: 0.0} and roma.villa_coverage == 21.0
    assert roma.factories[2693].shares == {"aqueduct": 60.0}


def test_merge_takes_the_measurements_of_the_save() -> None:
    """What the save measures beyond the plan (exchange island records) follows the latest save."""
    plan = _plan()
    plan.islands[0].ext = {"raw": {"population": {"1499": 5.0}, "itemHolders": [{"building": 1}], "notes": {"keep": 1}}}
    save = _save()
    save.islands[0].ext = {"raw": {"population": {"1499": 9.0}}, "planner": {"factoriesImported": {"2693": {}}}}
    merge_savegame(plan, save)
    raw = plan.islands[0].ext["raw"]
    assert raw == {"population": {"1499": 9.0}, "notes": {"keep": 1}}  # item holders gone from the game, notes stay
    assert plan.islands[0].ext["planner"]["factoriesImported"] == {"2693": {}}


def test_campaign_islands_find_their_slots(data: GameData) -> None:
    """A campaign save: fixed islands by their file, random islands by the nearest slot (the game moves them inside
    it), no slot for third parties; the plan plays on the campaign map, also after a merge."""
    from paxplanner.model.routes import CAMPAIGN
    from paxplanner.savegame.convert import derive_position

    extra = {
        "map_file": "data/base/provinces/roman/templates/campaign/roman_province_campaign_01/roman_province_campaign_01.a7tinfo",
        "elements": [
            {"x": 1144, "z": 608, "stem": "roman_island_campaign_player_01"},
            {"x": 552, "z": 152, "stem": "roman_island_medium_02"},  # 91 units from the slot at (480, 96)
            {"x": 1368, "z": 296, "stem": "roman_island_campaign_calidus_01"},
        ],
    }
    position = lambda island_id: derive_position(extra, island_id << 6, data, "Roman")[:2]
    assert position(1) == ("player_01", "Large")
    assert position(2) == ("#11", "Medium")
    assert position(3) == (None, "Large")
    # a sandbox save keeps its slots unset: the random template can't be told from the save
    assert derive_position({**extra, "map_file": "roman_province_archipel_large_01.a7tinfo"}, 2 << 6, data, "Roman")[0] is None
    plan, save = _plan(), _save()
    save.map.template, save.map.dlc01 = CAMPAIGN, True
    merge_savegame(plan, save)
    assert (plan.map.template, plan.map.dlc01) == (CAMPAIGN, True)


def test_heroic_effects_of_villa_items(data: GameData) -> None:
    """An item for another building (Mythic 13 for the Grammaticus) brings its island-wide effect; a merge replaces
    the island's item effects with the save's and keeps the others (a festival)."""
    from paxplanner.savegame.convert import derive_heroic_effects

    villa = next(g for g, b in data.buildings.items() if b.get("template") == "VillaUrban")
    item = next(
        i
        for i in data.items.values()
        if (i.get("heroicEffect") or {}).get("guid") in data.effects and not set(data.residences) & set(i["effect"]["targets"])
    )
    area = {"sockets": [{"building": villa, "id": "v", "items": [{"item": item["guid"], "ref": None}]}]}
    heroic = item["heroicEffect"]["guid"]
    assert derive_heroic_effects(area, data, [], {}) == [heroic]
    # already in the plan through a production building: not twice
    assert derive_heroic_effects(area, data, [], {1: FactorySettings(items=[ItemSlot(item["guid"], False)])}) == []
    plan, save = _plan(), _save()
    other = next(i["heroicEffect"]["guid"] for i in data.items.values() if (i.get("heroicEffect") or {}).get("guid") not in (None, heroic))
    plan.islands[0].island_effects = [other, 555]  # an item taken out in the game, a festival
    save.islands[0].island_effects = [heroic]
    merge_savegame(plan, save, data=data)
    assert plan.islands[0].island_effects == [555, heroic]


def test_factory_share_scales_its_effect(data: GameData) -> None:
    from paxplanner.model.engine import Engine

    oat_farm = 2200
    island = IslandPlan("A", next(g for g, s in data.sessions.items() if s.get("regionId") == "Roman" and not s["isMeta"]))
    engine = Engine(data, Plan(islands=[island]))
    factory = data.factories[oat_farm]
    base = engine.boost(island, factory, FactorySettings()).percent
    full = engine.boost(island, factory, FactorySettings(aqueduct=True)).percent
    half = engine.boost(island, factory, FactorySettings(aqueduct=True, shares={"aqueduct": 50.0})).percent
    assert full > base and half == pytest.approx(base + (full - base) / 2)
    # a plan keeps the shares
    island.factories[oat_farm] = FactorySettings(aqueduct=True, shares={"aqueduct": 50.0})
    assert Plan.from_json(Plan(islands=[island]).to_json()).islands[0].factories[oat_farm].shares == {"aqueduct": 50.0}


def test_residence_coverage_from_the_effect_records(data: GameData) -> None:
    from paxplanner.savegame.convert import SCOPE_RADIUS, derive_residences

    peasants = next(g for g, r in data.residences.items() if r["populationLevel"] == LIBERTI)
    effect = next(g for g, a in data.residence_area_effects.items() if a["emitters"] and peasants in a["effect"]["targets"])
    emitter = data.residence_area_effects[effect]["emitters"][0]
    market = next(s for s in data.infrastructure["publicServices"] if 2750 in (s.get("providedNeeds") or []))
    service = next(g for g, e in data.effects.items() if peasants in e["targets"] and g not in data.residence_area_effects)
    houses = [{"id": f"h{i}", "building": peasants, "x": x, "z": 0.0, "angle": 0.0, "water": 0} for i, x in enumerate((5, 6, 30, 40))]
    sources = [
        {"id": "src", "building": emitter, "x": 0.0, "z": 0.0, "angle": 0.0, "water": 0},
        {"id": "mkt", "building": market["guid"], "x": 45.0, "z": 0.0, "angle": 0.0, "water": 0},
    ]
    area = {
        "placed": houses + sources,
        "sockets": [],
        "roads": [],
        "effects": [
            {"guid": effect, "scope": SCOPE_RADIUS, "source": "src", "distance": 10, "owner": None},
            {"guid": service, "scope": SCOPE_RADIUS, "source": "mkt", "distance": 20, "owner": None},
        ],
    }
    effects, public, villa = derive_residences(area, data)
    assert effects == {LIBERTI: {effect: 50.0}}  # two of the four houses within 10 tiles
    assert public[LIBERTI][market["guid"]] == 50.0  # 30 and 40 are within 20 tiles of x = 45
    # public buildings of the tier's needs without a house in range are stored at 0 % (not the plan's default 100 %)
    assert all(v == 0.0 for g, v in public[LIBERTI].items() if g != market["guid"]) and len(public[LIBERTI]) > 1
    assert villa is None


def test_newest_autosave(tmp_path: Path) -> None:
    from paxplanner.ui.savegame_import import newest_autosave

    older = tmp_path / "account" / "game" / "Autosave 1.a8s"
    newer = tmp_path / "account" / "other" / "autosave 2.a8s"
    manual = tmp_path / "account" / "game" / "Marcia 69.a8s"
    for path in (older, newer, manual):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    now = time.time()
    os.utime(older, (now - 100, now - 100))
    os.utime(newer, (now - 50, now - 50))
    os.utime(manual, (now, now))  # newest, but no autosave
    assert newest_autosave(tmp_path) == newer
    assert newest_autosave(tmp_path / "missing") is None


def test_tool_paths_from_the_settings(tmp_path: Path) -> None:
    exe = tmp_path / "MyRda.exe"
    exe.write_bytes(b"")
    assert find_tool("RdaConsole", {TOOLS["RdaConsole"]["setting"]: str(exe)}) == exe


def test_city_names_from_the_game(data: GameData) -> None:
    names = city_names(data, "english")
    if not names:
        pytest.skip("game data without the regions' city names (older export)")
    assert all(isinstance(k, int) and v for k, v in names.items())


@pytest.mark.skipif(not os.environ.get("ANNO_TEST_SAVE"), reason="set ANNO_TEST_SAVE to a .a8s (and have the tools) for the full import")
def test_real_savegame(data: GameData) -> None:
    from paxplanner.model.engine import Engine
    from paxplanner.savegame.importer import read_savegame
    from paxplanner.savegame.tools import tool_paths

    settings: dict = {}
    if not all(tool_paths(settings).values()):
        pytest.skip("RdaConsole / FileDBReader not found")
    plan, report = read_savegame(Path(os.environ["ANNO_TEST_SAVE"]), settings, data, "english")
    assert plan.islands and all(island.game_key for island in plan.islands)
    assert report["applied"] >= 0
    Engine(data, plan).solve()
    # merging the same save into its own plan updates every island and adds none
    merged = merge_savegame(Plan.from_json(plan.to_json()), plan)
    assert len(merged.updated) == len(plan.islands) and not merged.added
    # the exchange file carries what the save measured (population, item holders, applied range effects, source) and
    # gives the same plan back
    import json

    from paxplanner.model.exchange import parse_exchange
    from paxplanner.model.exchange_export import plan_to_document
    from paxplanner.model.exchange_import import import_plan

    document, _ = plan_to_document(plan, data)
    assert document["source"]["kind"] == "savegame" and document["source"]["file"].endswith(".a8s")
    assert any(i.get("population") for i in document["islands"]) and any(i.get("itemHolders") for i in document["islands"])
    assert any(i.get("appliedEffects") for i in document["islands"]) and all(i.get("gameIsland") for i in document["islands"])
    back, report = import_plan(parse_exchange(json.dumps(document)), data)
    strip = lambda p: [{k: v for k, v in i.items() if k != "ext"} for i in p.to_json()["islands"]]
    assert strip(back) == strip(plan) and not report.differences
