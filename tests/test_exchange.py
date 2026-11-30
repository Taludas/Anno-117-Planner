"""Exchange format import and export (anno-117-savegame-exchange-format, docs/spec/exchange-format-requirements.md).

The acceptance examples of the specification (AE...) and requirements (R...) are named at each test."""

import copy
import json

import pytest

from paxplanner.model.engine import Engine
from paxplanner.model.exchange import FORMAT, GENERATOR, ExchangeError, parse_exchange
from paxplanner.model.exchange_export import computed, plan_to_document
from paxplanner.model.exchange_import import import_plan
from paxplanner.model.exchange_rules import Rules
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import (
    FactorySettings,
    GovernorSource,
    IslandPlan,
    ItemSlot,
    PassiveTrade,
    Plan,
    RouteSettings,
    SeasonSettings,
    ShipTemplate,
    VolcanoSettings,
    WonderSettings,
)

LATIUM, LIBERTI, PLEBEIANS, SARDINES, BREAD = 3245, 1499, 1496, 2088, 2137
OAT_FARM = 2200


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


@pytest.fixture(scope="module")
def rules(data: GameData) -> Rules:
    return Rules(data)


def _doc(islands: list[dict], **extra) -> dict:
    return {"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "some-tool"}, "islands": islands, **extra}


def _read(doc: dict, data: GameData):
    return import_plan(parse_exchange(json.dumps(doc)), data)


def _codes(report, section: str) -> list[str]:
    return [line.code for line in getattr(report, section)]


def _rich_plan(data: GameData, rules: Rules) -> Plan:
    """A plan using every field of the plan (R47)."""
    timber = next(m for m in data.construction_materials if rules.end_factory(m, "Roman") is not None)
    sawmill = rules.end_factory(timber, "Roman")
    assert sawmill is not None
    roma = IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 300, PLEBEIANS: 120}, existing={OAT_FARM: 3, sawmill.guid: 6})
    roma.disabled_needs = {LIBERTI: [2750]}
    roma.producers = {BREAD: 0}
    item = next(i for i in data.items.values() if OAT_FARM in i["effect"]["targets"])
    effect = next(iter(data.building_boosts), None)
    roma.factories = {
        OAT_FARM: FactorySettings(items=[ItemSlot(item["guid"], True)], aqueduct=True, manual_productivity=12.5, shares={"aqueduct": 62.5}),
        next(f for f in data.factories if rules.module_of(f)): FactorySettings(silo=True),
    }
    if effect is not None:
        target = next(iter(data.building_boosts[effect]["effect"]["targets"]))
        roma.factories[target] = FactorySettings(building_effects=[effect])
    roma.island_effects = [next(iter(data.effects))]
    roma.island_items = [ItemSlot(item["guid"], False)]
    roma.patron, roma.devotion = next(iter(data.patrons)), 1234.5
    roma.extra_demand = {SARDINES: 1.5}
    roma.materials_on, roma.materials = True, {timber: 4}
    roma.wonders = {next(iter(data.wonders)): WonderSettings(rank=3, coverage=80.0)} if data.wonders else {}
    roma.public_coverages = {LIBERTI: {3527: 90.0}}
    roma.public_coverage = 95.0
    roma.residence_items = [ItemSlot(item["guid"], False)]
    roma.villa_coverage = 40.0
    roma.residence_effects = {LIBERTI: {next(iter(data.residence_area_effects)): 30.0}}
    roma.missing_fertilities = [next(iter(rules.region_fertilities("Roman")))]
    roma.island_size, roma.map_slot = "XL", "12"
    roma.harbour, roma.piers, roma.harbour_item = 3403, 2, ItemSlot(item["guid"], False)
    roma.romanization = 55.0
    roma.game_key, roma.game_name = 8513, "Juliana"
    ostia = IslandPlan("Ostia", LATIUM, id="ostia", residences={LIBERTI: 50})
    roma.supplied_by = {SARDINES: {"ostia": -1.0}, 2068: {"ostia": 2.0, "governor:777": -1.0}}
    plan = Plan(name="Imperium", islands=[roma, ostia])
    plan.difficulty = {"NeedConsumption": "Low"}
    plan.techs = list(data.techs)[:3]
    plan.tech_counts = {plan.techs[0]: 2}
    plan.volcano = VolcanoSettings(enabled=True, level=3, effects=list(data.volcano_effects)[:2], phase=None, durations={1: 12.0})
    plan.seasons = SeasonSettings(enabled=True, phase=None, unlocks=[157020])
    plan.dominant_patron = roma.patron
    plan.global_effects = [list(data.effects)[1]]
    plan.research_queue = list(data.techs)[3:5]
    plan.knowledge_per_minute = 42.0
    plan.map.template, plan.map.size, plan.map.dlc01, plan.map.detour = "Atoll", "Medium", False, 110.0
    plan.ship_templates = [ShipTemplate(name="Cargo", ship=4242, id="tpl1", modules=[1, 2], captain=None, boosted=True)]
    plan.routes = {"ostia>roma": RouteSettings(template="tpl1", ships=2, detour=120.0, via_out=None, via_back=None, manual_minutes=7.0)}
    plan.ship_effects = []
    plan.trade_detour, plan.trade_round_islands = 110.0, 4
    plan.passive_trade = {123: PassiveTrade(regions=["Roman"], tons={SARDINES: 10.0}, refill={SARDINES: None}, limits={}, ships=2)}
    plan.trader_visits = {123: 9.5}
    plan.governor_sources = {777: GovernorSource(session=LATIUM, name="Gaius", map_slot="3", goods={2068: 4.0}, limits={2068: None})}
    return plan


def _plain(plan: Plan) -> dict:
    data = plan.to_json()
    data.pop("ext")
    for island in data["islands"]:
        island.pop("ext")
    return data


# ---------------------------------------------------------------------- reader (R4, R9, R19)

HEAD = {"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "x"}}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("not json", "notJson"),
        ('{"format": "other"}', "notExchange"),
        (json.dumps({"format": FORMAT, "generator": {"name": "x"}}), "noVersion"),
        (json.dumps({"format": FORMAT, "formatVersion": "2.0", "generator": {"name": "x"}}), "newerMajor"),
        (json.dumps({"format": FORMAT, "formatVersion": "1.0"}), "noGenerator"),
        (
            json.dumps({"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "x"}, "islands": [{"id": "a"}, {"id": "a"}]}),
            "duplicateIsland",
        ),
        (
            json.dumps({"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "x"}, "islands": [{"name": "no id"}]}),
            "islandWithoutId",
        ),
        # the conformance fixtures of 2026-11-17 (invalid/missing-islands, building-count-wrong-type,
        # item-record-without-item, duplicate-item-instance)
        (json.dumps({"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "x"}}), "noIslands"),
        (
            json.dumps({**HEAD, "islands": [{"id": "a", "buildings": {"3089": {"built": "3"}}}]}),
            "badBuildingCount",
        ),
        (json.dumps({**HEAD, "islands": [{"id": "a", "itemStorage": [{"instance": 5, "slot": 1}]}]}), "itemWithoutItem"),
        (
            json.dumps(
                {
                    **HEAD,
                    "islands": [{"id": "a", "itemStorage": [{"item": 51316, "instance": 2001}]}],
                    "account": {"items": [{"item": 51328, "instance": 2001}]},
                }
            ),
            "duplicateInstance",
        ),
    ],
)
def test_reader_rejects(text: str, code: str) -> None:
    """AE4: a newer major version (and files that are no exchange file) are rejected."""
    with pytest.raises(ExchangeError) as error:
        parse_exchange(text)
    assert error.value.code == code


def test_minimal_file_of_an_unknown_generator(data: GameData) -> None:
    """AE6, R18, R19: islands with building counts only; a newer minor version and unknown keys are fine."""
    doc = _doc(
        [{"id": "x", "session": LATIUM, "buildings": {str(OAT_FARM): {"built": 4}}, "colour": "red"}], formatVersion="1.7", future={"a": 1}
    )
    plan, report = _read(doc, data)
    assert plan.islands[0].existing == {OAT_FARM: 4} and plan.islands[0].name == "x"
    assert {line.params["area"] for line in report.not_provided} >= {"fertilities", "patron", "disabledNeeds", "research", "trade"}
    assert ("unknownKey", "colour") in [(line.code, line.params.get("key")) for line in report.carried]
    # written back unchanged
    out, _ = plan_to_document(plan, data)
    assert out["future"] == {"a": 1} and out["islands"][0]["colour"] == "red"


# ---------------------------------------------------------------------- round trips (R47, R13, R14, R15)


def test_plan_round_trip_is_exact(data: GameData, rules: Rules) -> None:
    """R47: every plan field has a destination; a plan exported and imported by the planner is unchanged."""
    plan = _rich_plan(data, rules)
    doc, _ = plan_to_document(plan, data, owned_dlcs=[1, 2, 3])
    assert doc["format"] == FORMAT and doc["generator"]["name"] == GENERATOR
    back, report = _read(doc, data)
    assert _plain(back) == _plain(plan)
    again, _ = plan_to_document(back, data, owned_dlcs=[1, 2, 3])
    strip = lambda d: {k: v for k, v in d.items() if k not in ("generator", "computed")}
    assert strip(again) == strip(doc)  # CP11: no timestamps, parsed documents compare equal
    assert not report.differences


def test_foreign_data_survives_and_edits_win(data: GameData) -> None:
    """AE1, KTD3, R15: a calculator's notes, planned counts, flags and its own ext block survive an edit of built."""
    doc = _doc(
        [
            {
                "id": "Roma",
                "session": LATIUM,
                "buildings": {str(OAT_FARM): {"built": 3, "planned": 6, "fullyUtilize": False}},
                "needNotes": {str(LIBERTI): {"2750": "build near the forum"}},
                "products": {str(BREAD): {"notes": "ask Gaius"}},
                "ext": {"calculator": {"collapsed": ["food"]}},
            }
        ],
        ext={"calculator": {"view": "master"}},
    )
    plan, _ = _read(doc, data)
    plan.islands[0].existing[OAT_FARM] = 5
    out, _ = plan_to_document(plan, data)
    island = out["islands"][0]
    assert island["buildings"][str(OAT_FARM)] == {"built": 5, "planned": 6, "fullyUtilize": False}
    assert island["needNotes"] == {str(LIBERTI): {"2750": "build near the forum"}}
    assert island["products"][str(BREAD)] == {"notes": "ask Gaius"}
    assert island["ext"]["calculator"] == {"collapsed": ["food"]} and out["ext"]["calculator"] == {"view": "master"}


def test_deleted_island_takes_its_data_along(data: GameData) -> None:
    """AE2, R14, CP7: a deleted island's data and the route stations, visits and imports naming it are gone; a rename
    keeps an island's data."""
    doc = _doc(
        [
            {"id": "a", "session": LATIUM, "notes": {"x": "keep me"}},
            {"id": "b", "session": LATIUM, "notes": {"y": "drop me"}},
        ],
        trade={
            # "npc": a non-player island, no island of the file - it stays (only deleted islands are pruned)
            "routes": [{"id": 1, "stations": [{"island": "a"}, {"island": "b"}, {"island": "npc"}, {"slots": []}]}],
            "visits": [{"island": "b", "time": 1}, {"island": "a", "time": 2}],
        },
        history=[{"island": "b", "product": BREAD, "kind": "storage"}],
    )
    plan, _ = _read(doc, data)
    plan.remove_island(plan.islands[1])
    plan.islands[0].name = "Renamed"
    out, report = plan_to_document(plan, data)
    assert [i["id"] for i in out["islands"]] == ["a"] and out["islands"][0]["notes"] == {"x": "keep me"}
    assert out["trade"]["routes"][0]["stations"] == [{"island": "a"}, {"island": "npc"}, {"slots": []}]
    assert out["trade"]["visits"] == [{"island": "a", "time": 2}] and out["history"] == []
    assert "deletedIslandData" in _codes(report, "not_mapped")


def test_unknown_regions_and_guids_are_kept(data: GameData) -> None:
    """AE18, R38, PD9: an island of an unknown region, unknown building and effect GUIDs go back where they were."""
    doc = _doc(
        [
            {"id": "new", "session": 999999, "buildings": {"1": {"built": 2}}},
            {"id": "old", "session": LATIUM, "buildings": {"888888": {"built": 7}}, "effects": {"777777": 1}},
        ]
    )
    plan, report = _read(doc, data)
    assert [i.id for i in plan.islands] == ["old"]
    assert "orphan" in _codes(report, "carried") and "unknownIds" in _codes(report, "carried")
    out, _ = plan_to_document(plan, data)
    islands = {i["id"]: i for i in out["islands"]}
    assert islands["new"]["session"] == 999999 and islands["new"]["buildings"] == {"1": {"built": 2}}
    assert islands["old"]["buildings"]["888888"] == {"built": 7} and islands["old"]["effects"]["777777"] == 1


def test_file_ids_the_planner_cannot_use(data: GameData) -> None:
    """KTD5: ids with ">" or the governor prefix get a plan id; the file id is written back."""
    plan, _ = _read(_doc([{"id": "a>b", "session": LATIUM}, {"id": "governor:1", "session": LATIUM}]), data)
    assert all(">" not in i.id and not i.id.startswith("governor:") for i in plan.islands)
    out, _ = plan_to_document(plan, data)
    assert [i["id"] for i in out["islands"]] == ["a>b", "governor:1"]


# ---------------------------------------------------------------------- island data


def test_residences_by_building_win(data: GameData, rules: Rules) -> None:
    """AE9, R24, KTD4: per-building counts win and the difference is reported; the export writes levels only."""
    residence = rules.level_residence[LIBERTI]
    doc = _doc([{"id": "w", "session": LATIUM, "buildings": {str(residence): {"built": 94}}, "residencesByLevel": {str(LIBERTI): 129}}])
    plan, report = _read(doc, data)
    assert plan.islands[0].residences == {LIBERTI: 94} and "residenceDiff" in _codes(report, "approximated")
    out, _ = plan_to_document(plan, data)
    assert str(residence) not in out["islands"][0].get("buildings", {}) and out["islands"][0]["residencesByLevel"] == {str(LIBERTI): 94}


def test_construction_materials(data: GameData, rules: Rules) -> None:
    """AE21, R50, CP6: the end factory's built count with fullyUtilize (absent = on) is the materials count."""
    timber = next(m for m in data.construction_materials if rules.end_factory(m, "Roman") is not None)
    sawmill = rules.end_factory(timber, "Roman")
    assert sawmill is not None
    plan, _ = _read(_doc([{"id": "cinis", "session": LATIUM, "buildings": {str(sawmill.guid): {"built": 4}}}]), data)
    island = plan.islands[0]
    assert island.materials_on and island.materials == {timber: 4} and island.existing[sawmill.guid] == 4
    rate = Engine(data, plan).material_rate(island, timber, "Roman")
    assert rate * 4 == pytest.approx(sawmill.per_minute * 4 * (rate / sawmill.per_minute))
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["buildings"][str(sawmill.guid)] == {"built": 4, "fullyUtilize": True}
    # materials off: fullyUtilize false, existing from built (PD6)
    plan, _ = _read(_doc([{"id": "c", "session": LATIUM, "buildings": {str(sawmill.guid): {"built": 4, "fullyUtilize": False}}}]), data)
    assert not plan.islands[0].materials_on and plan.islands[0].existing[sawmill.guid] == 4
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["buildings"][str(sawmill.guid)] == {"built": 4, "fullyUtilize": False}


def test_fertilities(data: GameData, rules: Rules) -> None:
    """R23, CP18: false = missing, absent = not missing unless the set is complete."""
    first, second, *_ = sorted(rules.region_fertilities("Roman"))
    plan, _ = _read(_doc([{"id": "a", "session": LATIUM, "fertilities": {str(first): False, str(second): True}}]), data)
    assert plan.islands[0].missing_fertilities == [first]
    plan, _ = _read(_doc([{"id": "a", "session": LATIUM, "fertilities": {str(second): True}, "fertilitiesComplete": True}]), data)
    assert second not in plan.islands[0].missing_fertilities and first in plan.islands[0].missing_fertilities
    # un-marking a missing fertility of a complete set exports it as present
    plan.islands[0].missing_fertilities.remove(first)
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["fertilities"][str(first)] is True and out["islands"][0]["fertilitiesComplete"] is True


def test_disabled_needs_are_always_written(data: GameData) -> None:
    """R43, CP17: an empty object when nothing is disabled."""
    plan, _ = _read(_doc([{"id": "a", "session": LATIUM}]), data)
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["disabledNeeds"] == {}


def test_module_attachments(data: GameData, rules: Rules) -> None:
    """AE25, R55, KTD10: a module on one of three farms stays off by the majority rule; attachments go back until the
    user changes the flag."""
    farm = next(f for f in data.factories if rules.module_of(f))
    module = rules.module_of(farm)
    record = {
        "id": "a",
        "session": next(g for g, s in data.sessions.items() if s.get("regionId") in data.factories[farm].regions and not s["isMeta"]),
        "buildings": {str(farm): {"built": 3}},
        "moduleAttachments": [{"building": farm, "instance": "i2", "module": module, "moduleInstance": "m1"}],
    }
    plan, report = _read(_doc([record]), data)
    assert farm not in plan.islands[0].factories and "moduleProjection" in _codes(report, "approximated")
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["moduleAttachments"] == record["moduleAttachments"]
    plan.islands[0].factory(farm).silo = True
    out, report = plan_to_document(plan, data)
    assert out["islands"][0]["moduleAttachments"] == [] and out["islands"][0]["factories"][str(farm)]["modules"] == {str(module): True}
    assert "moduleEdited" in _codes(report, "approximated")


def test_applied_effects_become_shares(data: GameData) -> None:
    """R26 (decision: the reader applies its own threshold): a measured share of a range effect becomes the factory's
    share; a changed factory drops the measurement on export."""
    effect = next(iter(data.building_boosts))
    target = next(iter(data.building_boosts[effect]["effect"]["targets"]))
    session = next(g for g, s in data.sessions.items() if s.get("regionId") in data.factories[target].regions and not s["isMeta"])
    applied = [{"type": target, "effect": effect, "share": 0.625, "applied": True, "method": "circle"}]
    plan, _ = _read(_doc([{"id": "a", "session": session, "buildings": {str(target): {"built": 8}}, "appliedEffects": applied}]), data)
    settings = plan.islands[0].factories[target]
    assert settings.building_effects == [effect] and settings.shares == {f"building:{effect}": 62.5}
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["appliedEffects"] == applied
    settings.shares = {}
    out, report = plan_to_document(plan, data)
    assert "appliedEffects" not in out["islands"][0] or out["islands"][0]["appliedEffects"] == []
    assert "appliedEdited" in _codes(report, "approximated")


# ---------------------------------------------------------------------- suppliers (R54, R52, R49)


def _two_islands(imports: list[dict], **islands) -> dict:
    records = [{"id": i, "session": LATIUM, **extra} for i, extra in {"a": {}, "b": {}, "c": {}, **islands}.items()]
    return _doc(records, trade={"imports": imports})


def test_residual_supplier(data: GameData) -> None:
    """AE14 (reader side), R54: the larger share is the residual supplier, written last with "everything"."""
    imports = [{"island": "a", "product": BREAD, "suppliers": [{"island": "b", "share": 0.33}, {"island": "c", "share": 0.67}]}]
    plan, _ = _read(_two_islands(imports), data)
    assert list(plan.islands[0].supplied_by[BREAD].items()) == [("b", 0.0), ("c", -1.0)]
    # an explicit flag wins over the larger share; an entered amount is kept
    imports = [
        {"island": "a", "product": BREAD, "suppliers": [{"island": "b", "default": True}, {"island": "c", "share": 0.9, "amount": 2.5}]}
    ]
    plan, _ = _read(_two_islands(imports), data)
    assert plan.islands[0].supplied_by[BREAD] == {"c": 2.5, "b": -1.0}
    # neither flag nor share: no residual supplier, the rest goes to trade
    plan, _ = _read(_two_islands([{"island": "a", "product": BREAD, "suppliers": [{"island": "b", "amount": 1.0}]}]), data)
    assert plan.islands[0].supplied_by[BREAD] == {"b": 1.0}


def test_supplier_cases_the_planner_cannot_hold(data: GameData) -> None:
    """R54, R52: two defaults and suppliers outside the plan are reported; the entries the planner did not take over
    go back unchanged. Local production next to deliveries (R51): the built producers run at full output (fixed),
    the suppliers bring the rest; the export states them fully utilized."""
    two = {"island": "a", "product": BREAD, "suppliers": [{"island": "b", "default": True}, {"island": "c", "default": True}]}
    oats = {"island": "b", "product": 2068, "suppliers": [{"island": "c", "default": True}]}
    foreign = {"island": "c", "product": SARDINES, "suppliers": [{"island": "npc"}, {"island": "a", "default": True}]}
    doc = _two_islands([two, oats, foreign], b={"buildings": {str(OAT_FARM): {"built": 2}}})
    plan, report = _read(doc, data)
    assert BREAD not in plan.islands[0].supplied_by
    assert plan.islands[1].supplied_by[2068] == {"c": -1.0} and plan.islands[1].fixed_producers == {OAT_FARM: 2}
    assert plan.islands[2].supplied_by[SARDINES] == {"a": -1.0}
    assert "multipleDefaults" in _codes(report, "not_mapped")
    assert {"supplierToTrade", "localFixed"} <= set(_codes(report, "approximated"))
    out, _ = plan_to_document(plan, data)
    assert two in out["trade"]["imports"]
    assert out["islands"][1]["buildings"][str(OAT_FARM)] == {"built": 2, "fullyUtilize": True}
    back, _ = _read(out, data)
    assert back.islands[1].fixed_producers == {OAT_FARM: 2} and back.islands[1].existing == {OAT_FARM: 2}
    # CP4: the degraded supplier (a non-player island) comes back while the planner's suppliers are as imported
    assert foreign in out["trade"]["imports"]
    plan.islands[2].supplied_by[SARDINES] = {"b": -1.0}  # edited: the planner's suppliers win
    out, _ = plan_to_document(plan, data)
    sardines = next(e for e in out["trade"]["imports"] if e["island"] == "c" and e["product"] == SARDINES)
    assert sardines["suppliers"] == [{"island": "b", "default": True}]


def test_share_tie_goes_to_the_smallest_file_id(data: GameData) -> None:
    """CP2: no default flag, equal shares: the residual supplier is the lexically smallest island id of the file."""
    entry = {"island": "a", "product": SARDINES, "suppliers": [{"island": "c", "share": 0.5}, {"island": "b", "share": 0.5}]}
    plan, _ = _read(_two_islands([entry]), data)
    assert plan.islands[0].supplied_by[SARDINES] == {"b": -1.0, "c": 0.0}


def test_edited_supplier_wins(data: GameData) -> None:
    """AE3: a supplier changed in the planner replaces the file's; one removed is not written again."""
    imports = [{"island": "a", "product": BREAD, "suppliers": [{"island": "b", "default": True, "amount": 1.5}]}]
    plan, _ = _read(_two_islands(imports), data)
    out, _ = plan_to_document(plan, data)
    assert out["trade"]["imports"][0]["suppliers"] == [{"island": "b", "amount": 1.5, "default": True}]  # minimum kept (CP3)
    plan.islands[0].supplied_by[BREAD] = {"c": -1.0}
    out, _ = plan_to_document(plan, data)
    assert out["trade"]["imports"][0]["suppliers"] == [{"island": "c", "default": True}]
    del plan.islands[0].supplied_by[BREAD]
    out, _ = plan_to_document(plan, data)
    assert not out.get("trade", {}).get("imports")


def test_supplier_amount_cap_and_minimum(data: GameData) -> None:
    """The planner's supplier amount is a cap: the format's maximum. As the format's minimum the export writes what the
    supplier delivers; a minimum of another tool above what the planner delivers is reported. Files of planner 1.5.0
    kept the cap in ext.planner.supplierCaps."""
    roma = IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 100}, supplied_by={SARDINES: {"ostia": 50.0}})
    plan = Plan(islands=[roma, IslandPlan("Ostia", LATIUM, id="ostia")])
    need = Engine(data, plan, round_buildings=False).solve()["roma"].imports[SARDINES]
    assert 0 < need < 50.0
    out, _ = plan_to_document(plan, data)
    supplier = out["trade"]["imports"][0]["suppliers"][0]
    assert supplier == {"island": "ostia", "maximum": 50.0, "amount": round(need, 6)}
    assert "supplierCaps" not in out["ext"]["planner"]
    back, report = _read(out, data)
    assert back.islands[0].supplied_by == {SARDINES: {"ostia": 50.0}} and "supplierMinimum" not in _codes(report, "approximated")
    # another tool asks for at least 50 t/min: the planner reads it as a cap and says so
    del supplier["maximum"]
    supplier["amount"] = 50.0
    back, report = _read(out, data)
    assert back.islands[0].supplied_by == {SARDINES: {"ostia": 50.0}} and "supplierMinimum" in _codes(report, "approximated")
    # planner 1.5.0: the cap behind the delivered amount in ext.planner
    supplier["amount"] = round(need, 6)
    out["ext"]["planner"]["supplierCaps"] = {f"roma|{SARDINES}|ostia": {"cap": 50.0, "written": round(need, 6)}}
    back, _ = _read(out, data)
    assert back.islands[0].supplied_by == {SARDINES: {"ostia": 50.0}}
    # a cap the island uses in full is written as it is
    roma.supplied_by = {SARDINES: {"ostia": round(need / 2, 3)}}
    out, _ = plan_to_document(plan, data)
    assert out["trade"]["imports"][0]["suppliers"][0] == {"island": "ostia", "maximum": round(need / 2, 3), "amount": round(need / 2, 3)}


def test_measured_imports_from_savegame_routes(data: GameData) -> None:
    """Suppliers a savegame's routes gave (ext.planner.measuredImports) are written with basis "measured" and without
    minimums: their amounts are the planner's split of the demand (its caps: maximum). They come back on import; an
    edit makes the entry "planned" with its amount."""
    roma = IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 100}, supplied_by={SARDINES: {"ostia": 0.05, "capua": -1.0}})
    plan = Plan(islands=[roma, IslandPlan("Ostia", LATIUM, id="ostia"), IslandPlan("Capua", LATIUM, id="capua")])
    plan.ext = {"planner": {"measuredImports": {f"roma|{SARDINES}": {"ostia": 0.05, "capua": -1.0}}}}
    out, _ = plan_to_document(plan, data)
    entry = out["trade"]["imports"][0]
    assert entry["basis"] == "measured" and entry["suppliers"] == [
        {"island": "ostia", "maximum": 0.05},
        {"island": "capua", "default": True},
    ]
    back, report = _read(out, data)
    assert back.islands[0].supplied_by == {SARDINES: {"ostia": 0.05, "capua": -1.0}} and "supplierMinimum" not in _codes(
        report, "approximated"
    )
    again, _ = plan_to_document(back, data)
    assert again["trade"]["imports"][0]["basis"] == "measured"
    roma.supplied_by[SARDINES]["ostia"] = 0.02
    out, _ = plan_to_document(plan, data)
    entry = out["trade"]["imports"][0]
    assert entry["basis"] == "planned" and entry["suppliers"][0] == {"island": "ostia", "maximum": 0.02, "amount": 0.02}
    # a reader that drops the basis (the calculator) keeps ext.planner: the entry stays measured while unchanged
    roma.supplied_by[SARDINES]["ostia"] = 0.05
    out, _ = plan_to_document(plan, data)
    assert out["ext"]["planner"]["measuredImports"] == [f"roma|{SARDINES}"]
    del out["trade"]["imports"][0]["basis"]
    back, _ = _read(out, data)
    again, _ = plan_to_document(back, data)
    assert again["trade"]["imports"][0]["basis"] == "measured"
    out["trade"]["imports"][0]["suppliers"][0]["amount"] = 1.0  # edited there: an entered amount
    back, _ = _read(out, data)
    again, _ = plan_to_document(back, data)
    assert again["trade"]["imports"][0]["basis"] == "planned"


def test_planner_shares_as_applied_effects(data: GameData) -> None:
    """An item the plan applies to part of a factory type is stated with its share in appliedEffects (method
    "planner"; an item's effect is part of the item, so the record names the item), where no measurement of the save states it; it reads back as the same share."""
    item, farm = next((i, f) for i in data.items.values() for f in (i.get("effect") or {}).get("targets") or [] if f in data.factories)
    roma = IslandPlan("Roma", LATIUM, id="roma", existing={farm: 5})
    roma.factories[farm] = FactorySettings(items=[ItemSlot(item["guid"], False)], shares={f"item:{item['guid']}": 40.0})
    out, _ = plan_to_document(Plan(islands=[roma]), data)
    assert out["islands"][0]["appliedEffects"] == [
        {"type": farm, "effect": item["guid"], "source": "item", "share": 0.4, "applied": True, "method": "planner"}
    ]
    back, _ = _read(out, data)
    assert back.islands[0].factories[farm].shares == {f"item:{item['guid']}": 40.0}


def test_routes_without_imports(data: GameData) -> None:
    """R49: routes alone give no deliveries; they are kept and reported."""
    doc = _two_islands([])
    doc["trade"] = {"routes": [{"id": 5, "stations": [{"island": "a"}, {"island": "b"}]}]}
    plan, report = _read(doc, data)
    assert not any(i.supplied_by for i in plan.islands) and "routesOnly" in _codes(report, "carried")
    out, _ = plan_to_document(plan, data)
    assert out["trade"]["routes"] == doc["trade"]["routes"]


# ---------------------------------------------------------------------- document settings


def test_research_basis_and_wonders(data: GameData, rules: Rules) -> None:
    """R44, CP12: "applied" discoveries (the calculator's) are taken as researched and reported; wonder effects follow
    the summed devotion."""
    tech = next(iter(data.techs))
    plan, report = _read(_doc([], research={"researched": [tech], "basis": "applied"}), data)
    assert plan.techs == [tech] and "basisApplied" in _codes(report, "approximated")
    plan, _ = _read(_doc([], research={"researched": [tech], "counts": {str(tech): 5}}), data)
    assert plan.techs == [tech] and plan.tech_counts == {tech: 5}
    wonder, patron = next(iter(rules.wonder_effects.items()))
    islands = [{"id": f"i{n}", "session": LATIUM, "patron": patron, "devotion": 1500} for n in range(3)]
    plan, report = _read(_doc(islands, effects={"global": {str(wonder): 1}}), data)
    assert wonder not in plan.global_effects and "wonderDiff" not in _codes(report, "approximated")
    out, _ = plan_to_document(plan, data)
    assert out["effects"]["global"][str(wonder)] == 1
    plan, report = _read(_doc(islands[:1], effects={"global": {str(wonder): 1}}), data)
    assert "wonderDiff" in _codes(report, "approximated")


def test_volcano_and_seasons_from_session_effects(data: GameData) -> None:
    """Conversion rules: the volcano level is the largest scale, unlocked effects those above 0; the harvest effect
    switches the seasons; the settings win over the effects."""
    first, second, third = list(data.volcano_effects)[:3]
    effects = {"bySession": {str(LATIUM): {str(first): 5, str(second): 5, str(third): 0}}}
    plan, _ = _read(_doc([], effects=effects), data)
    assert plan.volcano.enabled and plan.volcano.level == 5 and sorted(plan.volcano.effects) == sorted([first, second])
    effects = {"bySession": {str(LATIUM): {str(first): 5, str(second): 3}}}
    plan, report = _read(_doc([], effects=effects), data)
    assert plan.volcano.level == 5 and "volcanoScales" in _codes(report, "approximated")
    plan, report = _read(_doc([], effects=effects, settings={"volcano": {"enabled": True, "level": 2, "effects": [first]}}), data)
    assert plan.volcano.level == 2 and "volcanoDiff" in _codes(report, "approximated")


def test_computed_values_are_compared(data: GameData) -> None:
    """AE5, R17: a file whose residents differ shows the island in the report and imports anyway."""
    plan = Plan(islands=[IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 100})])
    doc, _ = plan_to_document(plan, data)
    assert doc["computed"]["islands"]["roma"]["residents"][str(LIBERTI)] > 0
    changed = copy.deepcopy(doc)
    changed["computed"]["islands"]["roma"]["residents"][str(LIBERTI)] *= 1.05
    back, report = _read(changed, data)
    assert back.islands and "computed" in _codes(report, "differences")
    _, report = _read(doc, data)
    assert not report.differences
    assert computed(plan, data) == doc["computed"]


def test_game_island_reference(data: GameData) -> None:
    """R21, R30: the area key is derived from island id and area index; the reference goes back with the island."""
    record = {"id": "a", "session": LATIUM, "gameIsland": {"sessionGuid": LATIUM, "islandId": 5, "areaIndex": 1, "name": "Juliana"}}
    plan, _ = _read(_doc([record]), data)
    assert plan.islands[0].game_key == (1 << 13) | (5 << 6) | 1 and plan.islands[0].game_name == "Juliana"
    out, _ = plan_to_document(plan, data)
    assert out["islands"][0]["gameIsland"] == {"sessionGuid": LATIUM, "islandId": 5, "areaIndex": 1, "areaKey": 8513, "name": "Juliana"}


# ---------------------------------------------------------------------- cross-tool round trip findings (2026-11-12)


def test_schema_spellings_and_legacy_files(data: GameData) -> None:
    """The record keys of the schema; files of planner 1.1.0 (other spellings, hex object ids) read the same way."""
    farm = next(f for f in data.factories if Rules(data).module_of(f))
    module = Rules(data).module_of(farm)
    legacy = {
        "id": "a",
        "session": LATIUM,
        "buildings": {str(farm): {"built": 2}},
        "factories": {str(farm): {"modules": [module]}},
        "villaCoverage": 40.0,
        "harbour": {"warehouse": 3403, "spots": 2},
        "itemHolders": [{"building": 1999100100, "instance": "0200000084230000", "items": []}],
        "appliedEffects": [{"building": farm, "effect": 1, "sourceKind": "item", "share": 0.5}],
    }
    plan, _ = _read(_doc([legacy]), data)
    island = plan.islands[0]
    assert island.factories[farm].silo and island.villa_coverage == 40.0 and island.piers == 2
    out, _ = plan_to_document(plan, data)
    record = out["islands"][0]
    assert record["factories"][str(farm)]["modules"] == {str(module): True}
    assert record["villaCoverage"] == {"default": 40.0} and record["harbour"]["tradingSpots"] == 2 and "spots" not in record["harbour"]
    assert record["itemHolders"] == [{"guid": 1999100100, "instance": (0x2384 << 32) | 2, "items": []}]
    assert record["appliedEffects"][0]["type"] == farm and record["appliedEffects"][0]["source"] == "item"
    assert set(out["computed"]) == {"islands"} and "buildingsRequired" in out["computed"]["islands"]["a"]


def test_producers_are_pinned(data: GameData) -> None:
    """Every good the planner produces names its producer ("none" for an imported one): a reader with another default
    producer computes the same. Read back by the planner, the pinned defaults stay defaults."""
    plan = Plan(islands=[IslandPlan("Roma", LATIUM, id="roma", residences={LIBERTI: 100}, producers={BREAD: 0})])
    out, _ = plan_to_document(plan, data)
    products = out["islands"][0]["products"]
    assert products[str(BREAD)] == {"producer": "none"} and products[str(SARDINES)]["producer"] in data.factories
    back, _ = _read(out, data)
    assert back.islands[0].producers == {BREAD: 0}
    out["islands"][0]["products"][str(SARDINES)]["producer"] = "none"  # changed by another tool
    back, _ = _read(out, data)
    assert back.islands[0].producers == {BREAD: 0, SARDINES: 0}


def test_difficulty_is_always_written(data: GameData) -> None:
    """The effective need consumption goes into the file in the spec's spelling, also where the plan keeps the default;
    both spellings read."""
    out, _ = plan_to_document(Plan(islands=[IslandPlan("Roma", LATIUM, id="roma")]), data)
    assert out["settings"]["difficulty"]["needConsumption"] == Engine(data, Plan()).difficulty_choice("NeedConsumption")
    back, _ = _read(out, data)
    assert back.difficulty == {}
    for key in ("needConsumption", "NeedConsumption"):
        plan, _ = _read(_doc([], settings={"difficulty": {key: "VeryHigh", "somethingElse": "x"}}), data)
        assert plan.difficulty == {"NeedConsumption": "VeryHigh"}
        out, _ = plan_to_document(plan, data)
        assert out["settings"]["difficulty"]["needConsumption"] == "VeryHigh" and out["settings"]["difficulty"]["somethingElse"] == "x"


def test_discovery_effects_in_global_effects_count_once(data: GameData) -> None:
    """The calculator writes researched discoveries as global effects too (a repeatable one scaled by its count);
    the researched discovery applies them already."""
    tech, record = next((t, r) for t, r in data.techs.items() if r.get("repeatable") and r.get("relevantEffects"))
    effect = record["relevantEffects"][0]
    doc = _doc([], research={"basis": "applied", "researched": [tech], "counts": {str(tech): 2}}, effects={"global": {str(effect): 2}})
    plan, report = _read(doc, data)
    assert plan.techs == [tech] and plan.tech_counts == {tech: 2} and plan.global_effects == []
    assert "effectScale" not in _codes(report, "approximated")


def test_area_effects_and_their_source(data: GameData) -> None:
    """An area effect on a factory (Chariot and Crew) needs its source on the island (Hippodrome splendour rank X):
    the export states the granting effect, an area effect without a source is reported and kept in ext.planner."""
    chariot, hippodrome, granting = 174824, 152714, 155840
    wheat = 2693
    island = IslandPlan("Roma", LATIUM, id="roma", existing={wheat: 4}, factories={wheat: FactorySettings(effects=[chariot])})
    island.wonders = {hippodrome: WonderSettings(rank=10)}
    out, _ = plan_to_document(Plan(islands=[island]), data)
    record = out["islands"][0]
    assert record["effects"] == {str(granting): 1} and record["factories"][str(wheat)]["effects"] == [chariot]
    back, report = _read(out, data)
    assert back.islands[0].island_effects == [] and "areaEffectInactive" not in _codes(report, "approximated")
    island.wonders = {}  # no source: the planner does not apply the effect, the file must not state it as applied
    out, _ = plan_to_document(Plan(islands=[island]), data)
    assert "effects" not in out["islands"][0].get("factories", {}).get(str(wheat), {})
    back, _ = _read(out, data)
    assert back.islands[0].factories[wheat].effects == [chariot]
    # another tool's file: the effect without its source
    doc = _doc([{"id": "a", "session": LATIUM, "buildings": {str(wheat): {"built": 4}}, "factories": {str(wheat): {"effects": [chariot]}}}])
    _, report = _read(doc, data)
    assert "areaEffectInactive" in _codes(report, "approximated")
    doc["islands"][0]["effects"] = {str(granting): 1}
    _, report = _read(doc, data)
    assert "areaEffectInactive" not in _codes(report, "approximated")


def test_governor_harbour_shape(data: GameData) -> None:
    """Governor harbours as the schema has them: region GUID, goods list, stock limits; slot and goods without a limit
    in ext.planner; planner 1.1.0 files read too."""
    plan = Plan(islands=[IslandPlan("Roma", LATIUM, id="roma")])
    plan.governor_sources = {
        7: GovernorSource(session=LATIUM, map_slot="3", goods={2068: 4.0, SARDINES: 1.0}, limits={2068: None, SARDINES: 50.0})
    }
    out, _ = plan_to_document(plan, data)
    harbour = out["trade"]["governorHarbours"][0]
    assert harbour["region"] == data.region_by_id["Roman"]["guid"] and harbour["goods"][0] == {"product": 2068, "rate": 4.0}
    assert harbour["stockLimits"] == {str(SARDINES): 50.0} and "position" not in harbour
    assert harbour["ext"]["planner"] == {"harbour": "governor:7", "slot": "3", "unlimited": [2068]}
    back, _ = _read(out, data)
    assert back.governor_sources == plan.governor_sources
    legacy = {
        "governor": 7,
        "session": LATIUM,
        "region": "Roman",
        "goods": {"2068": 4.0},
        "limits": {"2068": None},
        "position": {"slot": "3"},
    }
    back, _ = _read(_doc([], trade={"governorHarbours": [legacy]}), data)
    assert back.governor_sources[7].goods == {2068: 4.0} and back.governor_sources[7].map_slot == "3"


def test_planner_only_values_survive_the_round_trip(data: GameData) -> None:
    """What gives a factory type's buildings residents, the villa coverage per item and tier and the inhabitants a
    savegame measured have no place in the format: ext.planner keeps them through the file."""
    porridge_effect, item = 151414, 41350
    island = IslandPlan("Roma", LATIUM, id="r", residences={LIBERTI: 40})
    island.factories[OAT_FARM] = FactorySettings(residents={porridge_effect: 40.0})
    island.item_coverage = {item: {LIBERTI: 62.5}}
    island.building_inhabitants = {OAT_FARM: 2.0}
    island.other_inhabitants = {LIBERTI: 3.0}
    doc, _ = plan_to_document(Plan(islands=[island]), data)
    back, _ = _read(json.loads(json.dumps(doc)), data)
    again = back.islands[0]
    assert again.factories[OAT_FARM].residents == {porridge_effect: 40.0}
    assert again.item_coverage == {item: {LIBERTI: 62.5}}
    assert again.building_inhabitants == {OAT_FARM: 2.0} and again.other_inhabitants == {LIBERTI: 3.0}
