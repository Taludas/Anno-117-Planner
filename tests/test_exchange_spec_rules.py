"""Exchange format rules the specification settled on 2026-11-28 (anno-117-savegame-exchange-format, branch evidence,
``spec/format.md``): supplier ``maximum`` and ``mode``, a governor as the default supplier, several governor harbours
per governor, string instance ids, the producer fallback, map keys from the game data and the calculator's volcano."""

import json

import pytest

from paxplanner.model.exchange import FORMAT, SAFE_INTEGER, object_id, parse_exchange, savegame_id
from paxplanner.model.exchange_export import plan_to_document
from paxplanner.model.exchange_import import import_plan
from paxplanner.model.exchange_rules import VOLCANO_REGION, Rules
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import EVERYTHING, SURPLUS, GovernorSource, IslandPlan, Plan

LATIUM, LIBERTI, SARDINES = 3245, 1499, 2088
DORMANT_VOLCANO = 145352


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _doc(islands: list[dict], **extra) -> dict:
    return {"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "some-tool"}, "islands": islands, **extra}


def _read(doc: dict, data: GameData):
    return import_plan(parse_exchange(json.dumps(doc)), data)


def _codes(report, section: str) -> list[str]:
    return [line.code for line in getattr(report, section)]


def test_supplier_modes_are_written_in_the_suppliers(data: GameData) -> None:
    """Up to the surplus: ``mode: "surplus"``; the rest: ``default``, a governor too (R54); planner 1.5.0 kept both
    in ext.planner, which is read as well."""
    roma = IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 300})
    roma.supplied_by = {SARDINES: {"ostia": SURPLUS, "governor:7": EVERYTHING}}
    plan = Plan(islands=[roma, IslandPlan("Ostia", LATIUM, id="ostia")])
    plan.governor_sources = {7: GovernorSource(session=LATIUM, goods={SARDINES: 5.0})}
    out, _ = plan_to_document(plan, data)
    assert out["trade"]["imports"][0]["suppliers"] == [{"island": "ostia", "mode": "surplus"}, {"governor": 7, "default": True}]
    own = out["ext"]["planner"]
    assert not {"governorResidual", "surplusSuppliers", "supplierCaps"} & set(own)
    back, report = _read(out, data)
    assert back.islands[0].supplied_by == roma.supplied_by and "governorDefault" not in _codes(report, "not_mapped")
    # planner 1.5.0
    out["trade"]["imports"][0]["suppliers"] = [{"island": "ostia"}, {"governor": 7}]
    own["surplusSuppliers"] = [f"roma|{SARDINES}|ostia"]
    own["governorResidual"] = [f"roma|{SARDINES}|7"]
    back, _ = _read(out, data)
    assert back.islands[0].supplied_by == roma.supplied_by


def test_several_harbours_of_a_governor(data: GameData) -> None:
    """Another writer's governor with an entry per island (``gameIsland``): each island a harbour of the planner, the
    supplier {governor} their sum - up to their surplus, the last the rest; a maximum split by their rates."""
    governor = data.governors[0]["guid"]
    island = {"id": "roma", "session": LATIUM, "residencesByLevel": {str(LIBERTI): 300}}

    def entry(area: int, rate: float) -> dict:
        game = {"sessionGuid": LATIUM, "islandId": (area >> 6) & 127, "areaIndex": area >> 13, "areaKey": area}
        return {"governor": governor, "session": LATIUM, "gameIsland": game, "goods": [{"product": SARDINES, "rate": rate}]}

    harbours = [entry(8193, 1.0), entry(8257, 3.0)]
    first, second = f"governor:{governor}@8193", f"governor:{governor}@8257"
    supplier = {"governor": governor, "default": True}
    imports = [{"island": "roma", "product": SARDINES, "suppliers": [supplier]}]
    plan, _ = _read(_doc([island], trade={"governorHarbours": harbours, "imports": imports}), data)
    assert set(plan.harbours) == {first, second} and not plan.governor_sources
    assert plan.harbours[second].goods == {SARDINES: 3.0} and plan.harbours[second].area == 8257
    assert plan.islands[0].supplied_by == {SARDINES: {first: SURPLUS, second: EVERYTHING}}
    supplier.pop("default")
    supplier["maximum"] = 2.0
    plan, _ = _read(_doc([island], trade={"governorHarbours": harbours, "imports": imports}), data)
    assert plan.islands[0].supplied_by == {SARDINES: {first: 0.5, second: 1.5}}
    # written back: one entry per harbour, matched to the file's entries
    harbours[0]["notes"] = "kept"
    plan, _ = _read(_doc([island], trade={"governorHarbours": harbours, "imports": imports}), data)
    out, _ = plan_to_document(plan, data)
    written = out["trade"]["governorHarbours"]
    assert [h["ext"]["planner"]["harbour"] for h in written] == [first, second] and written[0]["notes"] == "kept"


def test_a_main_harbour_and_islands_of_one_governor(data: GameData) -> None:
    """The Trade page's main harbour and a harbour added by hand: two entries of one governor, read back as they were."""
    plan = Plan(islands=[IslandPlan("Roma", LATIUM, id="roma")])
    plan.governor_sources = {7: GovernorSource(session=LATIUM, goods={SARDINES: 1.0})}
    plan.harbours = {"governor:7@m1": GovernorSource(LATIUM, "Second", goods={SARDINES: 2.0}, owner=7)}
    out, _ = plan_to_document(plan, data)
    assert [h["ext"]["planner"]["harbour"] for h in out["trade"]["governorHarbours"]] == ["governor:7", "governor:7@m1"]
    back, _ = _read(out, data)
    assert back.governor_sources == plan.governor_sources and back.harbours == plan.harbours


def test_large_object_ids_are_strings() -> None:
    """Game ids reach 2^53 and beyond (item instances): decimal strings then; hex of a savegame is read as hex."""
    assert object_id(SAFE_INTEGER - 1) == SAFE_INTEGER - 1 and object_id(SAFE_INTEGER) == str(SAFE_INTEGER)
    assert object_id("0200000084230000") == int.from_bytes(bytes.fromhex("0200000084230000"), "little")
    assert object_id("9007199254740993") == "9007199254740993"  # a decimal string stays as it is
    assert savegame_id("ffffffffffffff7f") == str(2**63 - 1) and savegame_id(None) is None
    doc = _doc([{"id": "a", "itemHolders": [{"guid": 1, "instance": "9007199254740993", "items": [{"item": 5, "instance": "1"}]}]}])
    assert parse_exchange(json.dumps(doc))["islands"][0]["itemHolders"][0]["instance"] == "9007199254740993"


def test_producer_fallback_is_the_most_built_type(data: GameData) -> None:
    """A file without producer: the type with the most buildings of the good on the island, also when only one type
    is built (the planner's default otherwise)."""
    fishers = [f.guid for f in data.producers[SARDINES] if "Roman" in (f.raw.get("regions") or [])]
    island = {"id": "a", "session": LATIUM, "buildings": {str(fishers[-1]): {"built": 2}}}
    plan, _ = _read(_doc([island]), data)
    assert plan.islands[0].producers.get(SARDINES) == fishers[-1]
    island["products"] = {str(SARDINES): {"producer": "none"}}
    plan, _ = _read(_doc([island]), data)
    assert plan.islands[0].producers[SARDINES] == 0


def test_volcano_of_a_calculator_file(data: GameData) -> None:
    """The calculator states the switch and the phase Dormant Volcano only: level and unlocked effects come from the
    volcano effects' scales."""
    if not data.volcano_effects:
        pytest.skip("no volcano effects in the game data")
    effect = next(iter(data.volcano_effects))
    session = Rules(data).sessions_of(VOLCANO_REGION, meta=True)[0]
    doc = _doc(
        [],
        settings={"volcano": {"enabled": True, "phase": DORMANT_VOLCANO}},
        effects={"bySession": {str(session): {str(effect): 3}}},
    )
    plan, _ = _read(doc, data)
    assert plan.volcano.enabled and plan.volcano.phase == DORMANT_VOLCANO
    assert plan.volcano.level == 3 and plan.volcano.effects == [effect]


def test_map_keys_of_a_savegame(data: GameData) -> None:
    """Template file and asset, element and its coordinates (spec, Maps); the export keeps them next to the slot."""
    from paxplanner.savegame.convert import map_position

    template = next(
        t for t in json.loads((data.directory / "island_atlas.json").read_text(encoding="utf-8"))["templates"] if t.get("campaign")
    )
    save_file = template["file"].rsplit(".", 1)[0] + ".a7tinfo"
    extra = {"map_file": save_file, "elements": [{"x": 10, "z": 20, "stem": ""}, {"x": 300, "z": 400, "stem": ""}]}
    position = map_position(extra, (1 << 13) | (2 << 6) | 1, data)
    assert position == {"mapFile": save_file, "mapAsset": template["guid"], "element": 2, "x": 300, "z": 400}
    island = IslandPlan("Roma", LATIUM, id="roma", map_slot="#1")
    island.ext = {"raw": {"position": position}}
    out, _ = plan_to_document(Plan(islands=[island]), data)
    assert out["islands"][0]["position"] == {**position, "slot": "#1"}


def test_measured_imports_from_traders_only(data: GameData) -> None:
    """A good only a trader brings has no imports entry (traders aren't suppliers in the format): it stays measured
    through the planner's own list."""
    roma = IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 300})
    roma.supplied_by = {SARDINES: {"trader:7": EVERYTHING}}
    plan = Plan(islands=[roma])
    plan.harbours = {"trader:7": GovernorSource(LATIUM, "Trader", goods={SARDINES: 1.0}, kind="trader", owner=7)}
    plan.ext = {"planner": {"measuredImports": {f"roma|{SARDINES}": {"trader:7": EVERYTHING}}}}
    out, _ = plan_to_document(plan, data)
    assert out["ext"]["planner"]["measuredImports"] == [f"roma|{SARDINES}"] and not out.get("trade", {}).get("imports")
    back, _ = _read(out, data)
    again, _ = plan_to_document(back, data)
    assert back.islands[0].supplied_by == roma.supplied_by
    assert again["ext"]["planner"]["measuredImports"] == [f"roma|{SARDINES}"]


def test_only_the_main_harbour_of_a_governor_with_more(data: GameData) -> None:
    """The format's {governor} stands for all its harbours: when the plan takes the good from one of them only, the
    planner's own supplier order keeps that choice."""
    roma = IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 300})
    roma.supplied_by = {SARDINES: {"governor:7": EVERYTHING}}
    plan = Plan(islands=[roma])
    plan.governor_sources = {7: GovernorSource(session=LATIUM, goods={SARDINES: 1.0})}
    plan.harbours = {"governor:7@m1": GovernorSource(LATIUM, "Second", goods={SARDINES: 2.0}, owner=7)}
    out, _ = plan_to_document(plan, data)
    assert out["trade"]["imports"][0]["suppliers"] == [{"governor": 7, "default": True}]
    back, _ = _read(out, data)
    assert back.islands[0].supplied_by == roma.supplied_by
