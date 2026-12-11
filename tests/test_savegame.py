"""Savegame import: the merge rules, the autosave pick, the tool lookup, and (with a save and the tools at hand) the
whole import of a real savegame."""

import os
import time
from pathlib import Path
from typing import ClassVar

import pytest

from paxplanner.model.gamedata import GameData
from paxplanner.model.project import EVERYTHING, SURPLUS, FactorySettings, IslandPlan, ItemSlot, Plan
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
    effects, public, villa, item_coverage = derive_residences(area, data)
    assert effects == {LIBERTI: {effect: 50.0}}  # two of the four houses within 10 tiles
    assert public[LIBERTI][market["guid"]] == 50.0  # 30 and 40 are within 20 tiles of x = 45
    # public buildings of the tier's needs without a house in range are stored at 0 % (not the plan's default 100 %)
    assert all(v == 0.0 for g, v in public[LIBERTI].items() if g != market["guid"]) and len(public[LIBERTI]) > 1
    assert villa is None and item_coverage == {}
    # an item in a Governor's Villa (radius 36) and one in an Officium (24): the share of each tier's residences in range
    villa_item, officium_item = [g for g, i in data.items.items() if i.get("allocation") == "Villa" and peasants in i["effect"]["targets"]][
        :2
    ]
    holders = [
        {"id": "villa", "building": 31032, "x": 0.0, "z": 0.0, "angle": 0.0, "water": 0},
        {"id": "officium", "building": 87351, "x": 0.0, "z": 0.0, "angle": 0.0, "water": 0},
    ]
    area["placed"] = houses + sources + holders
    area["sockets"] = [
        {"building": 31032, "id": "villa", "items": [{"item": villa_item, "ref": None}]},
        {"building": 87351, "id": "officium", "items": [{"item": officium_item, "ref": None}]},
    ]
    _, _, villa, item_coverage = derive_residences(area, data)
    assert item_coverage == {villa_item: {LIBERTI: 75.0}, officium_item: {LIBERTI: 50.0}}  # x 5, 6, 30 / x 5, 6
    assert villa == 75.0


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


def _fake_github(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, members: list[str]) -> list[str]:
    """Serve a release with RdaConsole.zip holding ``members``; returns the URLs asked for."""
    import io
    import json
    import zipfile

    from paxplanner.savegame import tools

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        for name in members:
            zipped.writestr(name, b"MZ")
    asked: list[str] = []

    class Response(io.BytesIO):
        headers: ClassVar[dict[str, str]] = {}

    def urlopen(request, timeout=0):
        asked.append(request.full_url)
        if request.full_url.startswith("https://api.github.com/"):
            assets = [{"name": "RdaConsole.zip", "browser_download_url": "https://example.invalid/RdaConsole.zip"}]
            return Response(json.dumps({"assets": assets}).encode())
        return Response(buffer.getvalue())

    monkeypatch.setattr(tools.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(tools, "tools_dir", lambda: tmp_path / "tools")
    return asked


def test_rda_console_download_from_anno_mods(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """RdaConsole comes from anno-mods/RdaConsole (RDAExplorer's releases only hold the GUI); its zip keeps it in build/."""
    from paxplanner.savegame.tools import download_tool

    asked = _fake_github(monkeypatch, tmp_path, ["build/RdaConsole.exe"])
    settings: dict = {}
    exe = download_tool("RdaConsole", settings)
    assert asked[0] == "https://api.github.com/repos/anno-mods/RdaConsole/releases/latest"
    assert exe == tmp_path / "tools" / "RdaConsole" / "build" / "RdaConsole.exe"
    assert settings[TOOLS["RdaConsole"]["setting"]] == str(exe)
    assert find_tool("RdaConsole", {}) == exe  # found again without the setting


def test_tools_run_on_newer_dotnet(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """FileDBReader is built for .NET 6; with only .NET 8 / 11 installed it must roll forward to the newer runtime."""
    import subprocess

    from paxplanner.savegame import decode
    from paxplanner.savegame.tools import tool_env

    monkeypatch.delenv("DOTNET_ROLL_FORWARD", raising=False)
    assert tool_env()["DOTNET_ROLL_FORWARD"] == "Major"
    monkeypatch.setenv("DOTNET_ROLL_FORWARD", "LatestMajor")
    assert tool_env()["DOTNET_ROLL_FORWARD"] == "LatestMajor"  # the user's own choice stays

    calls: list[dict] = []
    monkeypatch.setattr(decode.subprocess, "run", lambda *a, **k: calls.append(k) or subprocess.CompletedProcess(a, 0, "", ""))
    decode._rda_extract(Path("RdaConsole.exe"), tmp_path / "x.a8s", tmp_path / "out")
    with pytest.raises(decode.ParseError):
        decode._filedb_to_xml(Path("FileDBReader.exe"), tmp_path / "data.bin")
    assert len(calls) == 2
    assert all(call["env"]["DOTNET_ROLL_FORWARD"] == "LatestMajor" for call in calls)


def test_save_with_missing_elements(tmp_path: Path) -> None:
    """Saves leave elements out (an unnamed trade route, an empty cargo slot, a station without owner, an effect
    without GUID): the reader skips or zeroes them instead of failing with 'NoneType' object has no attribute 'text'."""
    from paxplanner.savegame.convert import read_empire, read_session

    human = "29000000"  # participant 41
    outer = tmp_path / "outer.xml"
    outer.write_text(
        "\n".join(
            [
                "<Content>",
                "<RouteMap>",
                "<None>01000000</None>",
                "<None>",
                f"<Owner>{human}</Owner>",
                "<ID>07000000</ID>",
                "<Stations>",
                "<None>",
                "<AreaID>05000000</AreaID>",
                "<GoodInfos>",
                "<None>",
                "<Amount>0A000000</Amount>",
                "</None>",
                "<None>",
                "<ProductGUID>20080000</ProductGUID>",
                "<Amount>0A000000</Amount>",
                "</None>",
                "</GoodInfos>",
                "</None>",
                "<None />",
                "</Stations>",
                "<ManuallySaved>01</ManuallySaved>",
                "</None>",
                "</RouteMap>",
                "<MetaTechHandler>",
                "<TechProgress>",
                "<None>01</None>",
                "</TechProgress>",
                "</MetaTechHandler>",
                "</Content>",
            ]
        ),
        encoding="utf-8",
    )
    empire = read_empire(outer)
    assert empire["techs"] == [] and empire["queue"] == []
    route = empire["routes"][7]
    assert route["name"] == "" and route["manual"] is True  # ManuallySaved: the route's exchange "manual"
    assert route["stations"][0] == {"area": 5, "owner": 0, "slots": [{"product": 2080, "amount": 10, "load": True, "index": 0}]}
    assert route["stations"][1]["slots"] == []

    session = tmp_path / "session.xml"
    session.write_text(
        "\n".join(
            [
                "<Content>",
                "<A>",
                "<AreaInfo>",
                "<None>05000000</None>",
                "<None>",
                f"<OwnerProfile>{human}</OwnerProfile>",
                "</None>",
                "</AreaInfo>",
                "<B>",
                "<AreaManager_5>",
                "<AreaEffectManager>",
                "<Effects>",
                "<None>",
                "<Distance>01000000</Distance>",
                "</None>",
                "<None>",
                "<Guid>E8030000</Guid>",
                "</None>",
                "</Effects>",
                "</AreaEffectManager>",
                "</AreaManager_5>",
                "</B>",
                "</A>",
                "</Content>",
            ]
        ),
        encoding="utf-8",
    )
    areas = read_session(session)
    assert [e["guid"] for e in areas[0]["effects"]] == [1000]


def test_unexpected_import_error_names_its_place(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from paxplanner.savegame.decode import ParseError
    from paxplanner.ui import savegame_import

    monkeypatch.setattr(savegame_import, "user_dir", lambda: tmp_path)
    assert savegame_import.error_report(ParseError("RdaConsole failed")) == "RdaConsole failed"
    text = ""
    try:
        from paxplanner.savegame.convert import leaf

        leaf(None, "Name").upper()  # type: ignore[union-attr]
    except AttributeError as error:
        text = savegame_import.error_report(error)
    assert text.startswith("AttributeError: 'NoneType' object has no attribute 'upper' (test_savegame.py:")
    assert str(tmp_path / "savegame_import.log") in text
    assert "Traceback" in (tmp_path / "savegame_import.log").read_text(encoding="utf-8")


def test_download_without_the_program_cleans_up(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from paxplanner.savegame.tools import download_tool

    _fake_github(monkeypatch, tmp_path, ["RDAExplorerGUI.exe"])
    with pytest.raises(OSError, match="holds no RdaConsole.exe"):
        download_tool("RdaConsole", {})
    assert not (tmp_path / "tools" / "RdaConsole").exists()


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
    # the save's period snapshots: series of the file's islands, game clock (R28)
    island_ids = {i["id"] for i in document["islands"]}
    assert document["history"] and all(s["island"] in island_ids and s["clock"] == "game" for s in document["history"])
    assert "live" not in document  # no live link: nothing measured, nothing derived
    back, report = import_plan(parse_exchange(json.dumps(document)), data)
    strip = lambda p: [{k: v for k, v in i.items() if k != "ext"} for i in p.to_json()["islands"]]
    assert strip(back) == strip(plan) and not report.differences
    assert plan_to_document(back, data)[0]["history"] == document["history"]


def test_module_records_name_the_effect(data: GameData) -> None:
    """A module attachment record (scope 1) names the module's effect (Effect Silo Roman), the module data its buffs:
    the farm carrying the module counts as attached."""
    from paxplanner.savegame.convert import SCOPE_MODULE_OWNER, derive_production

    modules = {m["guid"]: m for m in data.silo_modules}
    farm = next(f for f, factory in data.factories.items() if factory.raw.get("additionalModule") in modules)
    module = data.factories[farm].raw["additionalModule"]
    effect = next(g for g, e in data.effects.items() if set(e["buffs"]) & set(modules[module]["functionalBuffs"]) and g not in e["buffs"])
    placed = [
        {"id": "f1", "building": farm, "x": 0.0, "z": 0.0, "angle": 0.0, "water": 0},
        {"id": "f2", "building": farm, "x": 9.0, "z": 0.0, "angle": 0.0, "water": 0},
        {"id": "m1", "building": module, "x": 2.0, "z": 0.0, "angle": 0.0, "water": 0},
    ]
    record = {"guid": effect, "scope": SCOPE_MODULE_OWNER, "source": "m1", "distance": None, "owner": "f1"}
    settings, decisions, notes = derive_production({"placed": placed, "sockets": [], "effects": [record]}, data, lambda _: False)
    assert settings[farm].silo and settings[farm].shares == {"silo": 50.0} and not [n for n in notes if n.startswith("module")]
    assert next(d for d in decisions if d["kind"] == "module")["affected_instances"] == ["f1"]


def test_wonder_ranks_volcano_and_fertilities(data: GameData) -> None:
    """Splendour ranks from the island's effect records, the volcano's level and unlocks from the session's records
    of the player, the save's fertilities as a complete set; a merge takes ranks (keeping the coverage) and volcano."""
    from paxplanner.model.project import VolcanoSettings, WonderSettings
    from paxplanner.savegame.convert import derive_volcano, derive_wonders, exchange_record

    amphitheatre, hippodrome = 3621, 152714
    if not data.volcano_effects or hippodrome not in data.wonders:
        pytest.skip("game data without the DLC")
    top = data.wonders[hippodrome]["ranks"][9]["effects"][0]
    reward = data.wonders[amphitheatre]["ranks"][3]["additionalEffect"]
    area = {"effects": [{"guid": top, "scope": 4}, {"guid": reward, "scope": 4}], "counts": {}}
    assert {g: w.rank for g, w in derive_wonders(area, data).items()} == {hippodrome: 10, amphitheatre: 4}
    assert derive_wonders({"effects": [], "counts": {amphitheatre: 1}}, data)[amphitheatre].rank == 1  # built, no splendour yet
    effects = sorted(data.volcano_effects)
    records = [{"guid": e, "scale": 5.0, "participant": 41} for e in effects[:2]]
    records.append({"guid": effects[2], "scale": 3.0, "participant": 31104})  # another participant's
    assert derive_volcano([{"session_effects": records}], [LATIUM], data) == (5, effects[:2])
    assert derive_volcano([{"session_effects": records}], [6627], data) is None  # Albion has no volcano
    fertility = next(iter(data.fertilities))
    raw = exchange_record({"fertilities": [fertility], "lode": [], "placed": [], "sockets": []}, data, [], "", {})["raw"]
    assert raw["fertilities"] == {str(fertility): True} and raw["fertilitiesComplete"] is True
    plan, save = _plan(), _save()
    plan.islands[0].wonders = {hippodrome: WonderSettings(rank=3, coverage=60.0)}
    plan.volcano.phase = 2
    save.islands[0].wonders = {hippodrome: WonderSettings(rank=10)}
    save.volcano = VolcanoSettings(enabled=True, level=5, effects=effects[:2])
    merge_savegame(plan, save)
    assert plan.islands[0].wonders[hippodrome] == WonderSettings(rank=10, coverage=60.0)
    assert (plan.volcano.enabled, plan.volcano.level, plan.volcano.effects, plan.volcano.phase) == (True, 5, effects[:2], 2)


def test_governor_harbour_from_the_routes(data: GameData) -> None:
    """A route loading at a governor's island makes the governor a supplier: its harbour gets what its production
    buildings in that session give. The routes go into trade.routes, the suppliers they give are "measured"."""
    from paxplanner.model.exchange_export import plan_to_document
    from paxplanner.savegame.convert import derive_trade

    governor = data.governors[0]["guid"]
    fisher = next(f for f in data.producers[SARDINES] if "Roman" in (f.raw.get("regions") or []))
    roma, capua = IslandPlan("Roma", LATIUM, id="a100", residences={LIBERTI: 300}), IslandPlan("Capua", LATIUM, id="a200")
    plan = Plan(islands=[roma, capua])
    load = lambda index: {"product": SARDINES, "amount": None, "load": True, "index": index}
    unload = {"product": SARDINES, "amount": 50, "load": False, "index": 0}
    fish = [{"area": 500, "owner": governor, "slots": [load(0)]}, {"area": 100, "owner": 41, "slots": [unload]}]
    more = [{"area": 200, "owner": 41, "slots": [load(1)]}, {"area": 100, "owner": 41, "slots": [unload]}]
    empire = {"routes": {7: {"name": "Fish", "ships": 2, "stations": fish}, 8: {"name": "More", "ships": 1, "stations": more}}}
    others = {500: {"key": 500, "owner": governor, "counts": {fisher.guid: 2}, "session": LATIUM, "slot": None}}
    report = derive_trade(plan, data, empire, {100: {"visits": {}}, 200: {"visits": {}}}, [], others)
    key = f"governor:{governor}@500"  # the governor's island the route loads at, a harbour of its own
    # route order: the governor's island gives up to what it produces, the island of the later route covers the rest
    assert roma.supplied_by[SARDINES] == {key: SURPLUS, "a200": EVERYTHING}
    harbour = plan.harbours[key]
    assert harbour.goods == {SARDINES: round(2 * fisher.per_minute, 4)} and (harbour.owner, harbour.area) == (governor, 500)
    assert harbour.session == LATIUM and report["governors"][0]["basis"] == "measured" and not plan.governor_sources
    assert f"{key}>a100" in plan.routes and "a200>a100" in plan.routes
    routes = plan.ext["raw"]["trade"]["routes"]
    assert "island" not in routes[0]["stations"][0] and routes[0]["stations"][0]["ext"]["planner"]["governor"] == governor
    assert routes[0]["stations"][0]["ext"]["planner"]["harbour"] == key
    assert [s.get("island") for s in routes[1]["stations"]] == ["a200", "a100"]
    assert plan.ext["planner"]["measuredImports"] == {f"a100|{SARDINES}": roma.supplied_by[SARDINES]}
    document, _ = plan_to_document(plan, data)
    entry = document["trade"]["imports"][0]
    assert entry["basis"] == "measured" and {"governor": governor, "mode": "surplus"} in entry["suppliers"]
    # one harbour per island of the governor in the format, with its game island
    (written,) = document["trade"]["governorHarbours"]
    assert written["governor"] == governor and written["ext"]["planner"] == {"harbour": key}
    assert written["gameIsland"]["areaKey"] == 500 and written["goods"] == [{"product": SARDINES, "rate": harbour.goods[SARDINES]}]
    assert key in document["ext"]["planner"]["harbours"] and len(document["trade"]["routes"]) == 2


def test_merge_takes_the_trade_of_the_save() -> None:
    """A merge adds the save's governor harbours, takes its routes (island ids of the plan) and marks the suppliers
    still as the routes give them."""
    from paxplanner.model.project import GovernorSource

    plan, save = _plan(), _save()
    save.governor_sources = {31099: GovernorSource(LATIUM, goods={SARDINES: 2.0})}
    save.ext = {
        "raw": {"trade": {"routes": [{"id": 1, "stations": [{"island": "a9025"}, {"island": "a8513"}, {}]}]}},
        "planner": {"measuredImports": {f"a8513|{SARDINES}": {"a9025": -1.0}, f"a9025|{SARDINES}": {"a8513": -1.0}}},
    }
    merge_savegame(plan, save)
    assert 31099 in plan.governor_sources
    assert [s.get("island") for s in plan.ext["raw"]["trade"]["routes"][0]["stations"]] == ["a9025", "x1", None]
    # roma keeps its planned supplier (protected): only the added island's entry is as the routes give it
    assert plan.ext["planner"]["measuredImports"] == {f"a9025|{SARDINES}": {"x1": -1.0}}


def test_producer_types_as_built(data: GameData) -> None:
    """The island's producer of a good is the most productive type it can build; other built types keep their
    count as fixed buildings (Gold Washers next to Gold Mines). A merge in protected mode keeps the plan's own fixed
    numbers of a good and takes the others."""
    from paxplanner.model.engine import Engine
    from paxplanner.savegame.convert import derive_fixed

    washer, mine = 31753, 50280
    if not all(g in data.factories for g in (washer, mine)):
        pytest.skip("game data without these producers")
    gold_ore = data.factories[mine].output
    island = IslandPlan("Cinis", LATIUM, id="a1", existing={washer: 9, mine: 13})
    engine = Engine(data, Plan(islands=[island]))
    chosen = engine.chosen_factory(island, gold_ore, "Roman")
    assert chosen is not None and chosen.guid == mine  # 0.4 t/min against 0.25
    fixed, notes = derive_fixed(island, engine, "Roman")
    assert fixed == {washer: 9} and len(notes) == 1
    plan, save = _plan(), _save()
    plan.islands[0].fixed_producers = {washer: 3}
    save.islands[0].fixed_producers = {washer: 9, 2200: 2}
    merge_savegame(plan, save, data=data)
    assert plan.islands[0].fixed_producers == {washer: 3, 2200: 2}


def test_trade_rules_of_the_reference_derivation(data: GameData) -> None:
    """R37: a route without ships moves nothing; where every stop loads and unloads a good, the roles come from the
    signs of the recorded net amounts. The recorded visits go into trade.visits."""
    from paxplanner.savegame.convert import derive_trade

    roma, capua = IslandPlan("Roma", LATIUM, id="a100", residences={LIBERTI: 300}), IslandPlan("Capua", LATIUM, id="a200")
    plan = Plan(islands=[roma, capua])
    both = lambda index: [
        {"product": SARDINES, "amount": 50, "load": True, "index": index},
        {"product": SARDINES, "amount": 50, "load": False, "index": index + 1},
    ]
    stations = [{"area": 200, "owner": 41, "slots": both(0)}, {"area": 100, "owner": 41, "slots": both(0)}]
    empire = {
        "routes": {
            5: {
                "name": "Idle",
                "ships": 0,
                "stations": [{"area": 200, "owner": 41, "slots": both(0)[:1]}, {"area": 100, "owner": 41, "slots": both(0)[1:]}],
            },
            6: {"name": "Both ways", "ships": 1, "stations": stations},
        }
    }
    visit = lambda net: {"route": 6, "trader": 41, "ship": 37224, "time": 1000, "goods": {SARDINES: net}}
    areas = {100: {"visits": {6: [1000]}, "recorded": [visit(30)]}, 200: {"visits": {6: [1000]}, "recorded": [visit(-30)]}}
    report = derive_trade(plan, data, empire, areas, [])
    assert roma.supplied_by == {SARDINES: {"a200": -1.0}} and not capua.supplied_by
    assert any("no ships" in n for n in report["notes"]) and any("recorded net amounts" in n for n in report["notes"])
    visits = plan.ext["raw"]["trade"]["visits"]
    assert {v["island"] for v in visits} == {"a100", "a200"} and visits[0]["clock"] == "game" and visits[0]["shipType"] == 37224
    assert len(plan.ext["raw"]["trade"]["routes"]) == 2  # the idle route is kept as configuration


def test_governor_islands_are_harbours_of_their_own(data: GameData) -> None:
    """A governor whose islands the routes load at, in two regions: each island is a harbour of its own with what its
    own production buildings make; an island without them gives nothing while another island of the governor makes the
    good (the governor's offer counts only where none does)."""
    from paxplanner.savegame.convert import derive_trade

    governor = data.governors[0]["guid"]
    fisher = next(f for f in data.producers[SARDINES] if "Roman" in (f.raw.get("regions") or []))
    roma = IslandPlan("Roma", LATIUM, id="a100", residences={LIBERTI: 300})
    plan = Plan(islands=[roma])
    load = {"product": SARDINES, "amount": None, "load": True, "index": 0}
    unload = {"product": SARDINES, "amount": 50, "load": False, "index": 0}
    route = lambda area: {
        "name": "Fish",
        "ships": 1,
        "stations": [{"area": area, "owner": governor, "slots": [load]}, {"area": 100, "owner": 41, "slots": [unload]}],
    }
    empire = {"routes": {7: route(500), 8: route(600), 9: route(501)}}
    others = {
        500: {"key": 500, "owner": governor, "counts": {fisher.guid: 1}, "session": LATIUM, "slot": None},
        501: {"key": 501, "owner": governor, "counts": {}, "session": LATIUM, "slot": None},
        600: {"key": 600, "owner": governor, "counts": {fisher.guid: 2}, "session": 6627, "slot": None},
    }
    derive_trade(plan, data, empire, {100: {"visits": {}}}, [], others, texts={})
    first, second, empty = (f"governor:{governor}@{area}" for area in (500, 600, 501))
    assert list(roma.supplied_by[SARDINES].items()) == [(first, SURPLUS), (second, SURPLUS), (empty, EVERYTHING)]
    assert plan.harbours[first].session == LATIUM and plan.harbours[first].goods == {SARDINES: round(fisher.per_minute, 4)}
    assert plan.harbours[second].session == 6627 and plan.harbours[second].goods == {SARDINES: round(2 * fisher.per_minute, 4)}
    assert plan.harbours[empty].goods == {} and plan.harbours[first].name.endswith("Latium 7")  # no city name: region + island
    assert not plan.governor_sources


def test_exchange_record_of_the_save_measurements(data: GameData) -> None:
    """Minimum stock, range bonuses, the enabled sockets and whether an item's boost condition is met."""
    from paxplanner.savegame.convert import exchange_record

    item = next(iter(data.items))
    area = {
        "placed": [],
        "minimum_stock": {SARDINES: 50},
        "range_buffs": {3621: 20},
        "itemMap": {"0A00000000000000": {"guid": item, "boosted": True}},
        "boost_conditions": {"0A00000000000000": True},
        "sockets": [{"building": 1, "id": "0100000000000000", "enabled": 2, "items": [{"item": item, "ref": "0A00000000000000"}]}],
    }
    raw = exchange_record(area, data, [], "", {})["raw"]
    assert raw["minimumStock"] == {str(SARDINES): 50} and raw["rangeBuffs"] == {"3621": 20}
    holder = raw["itemHolders"][0]
    assert holder["enabledSockets"] == 2 and holder["items"] == [
        {"item": item, "slot": 0, "instance": 10, "boosted": True, "boostConditionMet": True}
    ]


def test_finished_sector_project_from_session_effects() -> None:
    """A save whose session effects hold the restored Pyramid's effect for the player: the project is finished, the
    plan gets all its effects (saves of before 3.0.2 only have the Aegyptus one); another participant's doesn't count."""
    from paxplanner.model.gamedata import GameData
    from paxplanner.savegame.convert import HUMAN_PROFILE, derive_project_effects

    data = GameData()
    aegyptus = next(e for e, entry in data.project_area_effects.items() if entry["region"] == "Egyptian")
    extras = [{"session_effects": [{"guid": aegyptus, "scale": 1.0, "participant": HUMAN_PROFILE}]}]
    assert derive_project_effects(extras, data) == sorted(data.project_area_effects)
    rival = [{"session_effects": [{"guid": aegyptus, "scale": 1.0, "participant": HUMAN_PROFILE + 1}]}]
    assert derive_project_effects(rival, data) == []
