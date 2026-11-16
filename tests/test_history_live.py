"""Recorded history and live values (exchange format R28): the savegame import writes the save's period snapshots as
``history[]``, the live link writes ``live``; imported data stays where the planner cannot refresh it, and nothing is
derived from the plan."""

import json

import pytest

from paxplanner.live.protocol import AreaStatistics, ProductionEntry
from paxplanner.live.store import StatisticsStore
from paxplanner.model.exchange import FORMAT, parse_exchange
from paxplanner.model.exchange_export import live_snapshot, plan_to_document
from paxplanner.model.exchange_import import import_plan
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import IslandPlan, Plan
from paxplanner.savegame.convert import history_series
from paxplanner.savegame.importer import merge_savegame

LATIUM, BREAD, FISH = 3245, 2137, 2088
STEP = 600_100


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _snapshots(stock: list[int], made: list[float]) -> list[dict]:
    return [
        {"time": 1000 + i * STEP, "storage": {BREAD: s, FISH: 0}, "production": {BREAD: m}, "consumption": {BREAD: 0.0}}
        for i, (s, m) in enumerate(zip(stock, made, strict=True))
    ]


def test_series_from_snapshots() -> None:
    """One series per island, product and kind with the save's values; all-zero series are left out; an uneven time
    axis is written as timestamped points."""
    series = history_series({8513: _snapshots([10, 12, 9], [2.0, 2.5, 2.0]), 99: _snapshots([1], [0.0])}, {8513: "a8513"})
    assert series == [
        {"island": "a8513", "product": BREAD, "kind": "storage", "clock": "game", "unit": "t", "start": 1000, "step": STEP, "values": [10, 12, 9]},
        {"island": "a8513", "product": BREAD, "kind": "production", "clock": "game", "unit": "t/min", "start": 1000, "step": STEP, "values": [2.0, 2.5, 2.0]},
    ]  # fmt: skip
    uneven = _snapshots([1, 2, 3], [0.0, 0.0, 0.0])
    uneven[1]["time"] += 7
    (only,) = history_series({1: uneven}, {1: "x"})
    assert only["points"] == [{"t": 1000, "v": 1}, {"t": 1000 + STEP + 7, "v": 2}, {"t": 1000 + 2 * STEP, "v": 3}]
    assert "values" not in only


def test_history_survives_round_trips_and_merges(data: GameData) -> None:
    """AE11: a file's storage series comes back unchanged; a savegame merge refreshes the series of the islands it
    holds and keeps the others."""
    kept = {"island": "Roma", "product": BREAD, "kind": "storage", "clock": "game", "unit": "t", "start": 5, "step": 10, "values": [1, 2]}
    other = {"island": "Ostia", "product": BREAD, "kind": "storage", "clock": "wall", "unit": "t", "points": [{"t": 1, "v": 3}]}
    live = {"clock": "wall", "timestamp": 17, "unit": "t/min", "islands": {"Roma": {str(BREAD): {"storage": 40, "generation": 1.5}}}}
    doc = {
        "format": FORMAT,
        "formatVersion": "1.0",
        "generator": {"name": "some-tool"},
        "islands": [{"id": "Roma", "session": LATIUM}, {"id": "Ostia", "session": LATIUM}],
        "history": [kept, other],
        "live": live,
    }
    plan, _ = import_plan(parse_exchange(json.dumps(doc)), data)
    out, _ = plan_to_document(plan, data)
    assert out["history"] == [kept, other] and out["live"] == live
    again, _ = import_plan(parse_exchange(json.dumps(out)), data)
    assert plan_to_document(again, data)[0]["history"] == [kept, other]

    # a save holding Roma (same game island) refreshes Roma's series only
    roma = plan.islands[0]
    roma.game_key = 8513
    save_island = IslandPlan("Roma", LATIUM, id="a8513")
    save_island.game_key = 8513
    fresh = history_series({8513: _snapshots([7, 8], [1.0, 1.0])}, {8513: "a8513"})
    save = Plan(islands=[save_island])
    save.ext["raw"] = {"history": fresh}
    merge_savegame(plan, save, protected=True, data=data)
    out, _ = plan_to_document(plan, data)
    assert other in out["history"] and kept not in out["history"]
    assert {s["island"] for s in out["history"]} == {"Roma", "Ostia"} and len(out["history"]) == 3
    assert out["live"] == live  # no live link: the file's snapshot stays


def _store(*areas: tuple[int, str, list[ProductionEntry]], measured: bool = True) -> StatisticsStore:
    store = StatisticsStore()
    store.measured = measured
    for island_id, name, entries in areas:
        store.add(AreaStatistics(1, island_id, 0, LATIUM, name, 0, entries))
    return store


def test_live_snapshot_from_the_live_link(data: GameData) -> None:
    """The live link's latest figures of linked islands are written as ``live`` (no storage: the feed has none); a
    replay or no connection keeps the imported block."""
    roma = IslandPlan("Roma", LATIUM, id="r")
    ostia = IslandPlan("Ostia", LATIUM, id="o")
    plan = Plan(islands=[roma, ostia])
    bread = ProductionEntry(
        BREAD, generation=2.0, consumption=1.5, delta=0.5, perfect_generation=2.2, buildings=2, summed_productivity=180.0
    )
    bread.average_productivity = 90.0
    store = _store((5, "Roma", [bread, ProductionEntry(FISH)]), (6, "Elsewhere", [ProductionEntry(FISH, generation=1.0)]))
    snapshot = live_snapshot(plan, store, {"r": "Roma-file"})
    assert snapshot is not None and snapshot["clock"] == "wall" and snapshot["unit"] == "t/min" and snapshot["timestamp"] > 0
    assert snapshot["islands"] == {
        "Roma-file": {
            str(BREAD): {"generation": 2.0, "consumption": 1.5, "delta": 0.5, "idealGeneration": 2.2, "buildings": 2, "productivity": 90.0}
        }
    }
    out, report = plan_to_document(plan, data, live_store=store)
    assert out["live"]["islands"].keys() == {"r"} and "liveRefreshed" in [line.code for line in report.carried]
    # a replay's figures are not the game's
    imported = {"clock": "wall", "timestamp": 1, "unit": "t/min", "islands": {"r": {str(BREAD): {"storage": 3}}}}
    plan.ext["raw"] = {"live": imported}
    out, _ = plan_to_document(plan, data, live_store=_store((5, "Roma", [bread]), measured=False))
    assert out["live"] == imported
    assert plan_to_document(plan, data)[0]["live"] == imported


def test_linked_game_island_by_reference() -> None:
    """A plan island from a savegame finds its game island in the live data by its area key (the In-game view and the
    live export share this)."""
    from paxplanner.model.game_island import area_key, linked_area_keys

    island = IslandPlan("Juliana (save)", LATIUM, id="a")
    island.game_key = area_key("Roman", 5, 0)
    store = _store((5, "Juliana", []), (6, "Juliana (save)", []))
    assert linked_area_keys(island, list(store.areas.values())) == [(LATIUM, 5, 0)]
