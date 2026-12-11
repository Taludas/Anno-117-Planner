"""Conformance with the released exchange format 1.0 (schema, fixtures and manifest vendored in tests/exchange_format).

The planner is a tolerant reader (spec, Validation and fixture scope): it reads every valid fixture, rejects every
invalid one, and may accept those the manifest marks ``"tolerantReader": "accept"``. Whatever it reads, it writes back
as a file the schema accepts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from paxplanner.model.exchange import ExchangeError, parse_exchange
from paxplanner.model.exchange_export import plan_to_document
from paxplanner.model.exchange_import import import_plan
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import IslandPlan, Plan

SPEC = Path(__file__).parent / "exchange_format"
MANIFEST: list[dict[str, Any]] = json.loads((SPEC / "fixtures" / "MANIFEST.json").read_text(encoding="utf-8"))["fixtures"]
VALID = [e["file"] for e in MANIFEST if e["valid"]]
STRICT = [e["file"] for e in MANIFEST if not e["valid"] and e.get("tolerantReader") != "accept"]
TOLERATED = [e["file"] for e in MANIFEST if not e["valid"] and e.get("tolerantReader") == "accept"]
LATIUM = 3245


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


@pytest.fixture(scope="module")
def validator() -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(json.loads((SPEC / "schema" / "anno117-exchange.schema.json").read_text(encoding="utf-8")))


def _text(name: str) -> str:
    return (SPEC / "fixtures" / name).read_text(encoding="utf-8")


def _errors(validator: jsonschema.Draft202012Validator, doc: Any) -> list[str]:
    return ["/".join(map(str, e.absolute_path)) + ": " + e.message for e in validator.iter_errors(doc)]


def test_every_fixture_is_in_a_list() -> None:
    assert len(VALID) + len(STRICT) + len(TOLERATED) == len(MANIFEST) and VALID and STRICT


@pytest.mark.parametrize("name", VALID)
def test_valid_fixtures_read_and_write_back_valid(name: str, data: GameData, validator: jsonschema.Draft202012Validator) -> None:
    plan, _report = import_plan(parse_exchange(_text(name)), data)
    out, _ = plan_to_document(plan, data)
    assert _errors(validator, out) == []


@pytest.mark.parametrize("name", STRICT)
def test_invalid_fixtures_are_rejected(name: str, data: GameData) -> None:
    with pytest.raises(ExchangeError):
        import_plan(parse_exchange(_text(name)), data)


@pytest.mark.parametrize("name", TOLERATED)
def test_tolerated_fixtures_read_without_harm(name: str, data: GameData, validator: jsonschema.Draft202012Validator) -> None:
    """A tolerant reader may accept these; the planner repairs or leaves out the invalid part, names it in the report,
    and what it writes back satisfies the schema."""
    try:
        plan, report = import_plan(parse_exchange(_text(name)), data)
    except ExchangeError:
        return
    assert report.repaired
    out, _ = plan_to_document(plan, data)
    assert _errors(validator, out) == []


def test_repair_lines(data: GameData) -> None:
    """What the report names: a clamped coverage, a trading spot count read as a number, a supplier left out."""

    def repaired(name: str) -> list[tuple[str, dict[str, Any]]]:
        _plan, report = import_plan(parse_exchange(_text(name)), data)
        return [(line.code, line.params) for line in report.repaired]

    assert repaired("invalid/coverage-out-of-range.json") == [
        ("invalidClamped", {"path": "islands[a].villaCoverage.byLevel.1499", "value": 101, "fixed": 100})
    ]
    assert ("invalidNumber", {"path": "islands[a].harbour.tradingSpots", "value": "3", "fixed": 3}) in repaired(
        "invalid/trading-spots-wrong-type.json"
    )
    assert repaired("invalid/ambiguous-supplier-kind.json") == [("invalidDropped", {"path": "trade.imports[0].suppliers[0]"})]
    assert repaired("valid/residence-coverages.json") == []  # nothing to repair in a valid file


def test_manual_productivity_and_extra_demand(data: GameData) -> None:
    """Signed manual productivity (percentage points on the productivity sum) and route-independent extra demand."""
    plan, _ = import_plan(parse_exchange(_text("valid/manual-production-and-demand.json")), data)
    island = plan.islands[0]
    assert island.factories[3174].manual_productivity == -12.5 and island.factories[3070].manual_productivity == 25
    assert island.extra_demand.get(2137) == 2.5 and not island.extra_demand.get(2115)
    out, _ = plan_to_document(plan, data)
    record = out["islands"][0]
    assert record["factories"]["3174"]["manualProductivity"] == -12.5 and record["factories"]["3070"]["manualProductivity"] == 25
    assert record["extraDemand"] == {"2137": 2.5}  # a zero states no demand: the writer may leave it out


def test_ghost_slots_round_trip(data: GameData) -> None:
    """Ghost cargo slots keep ``ghost: true``; the file's imports give the ghost good no supply."""
    plan, _ = import_plan(parse_exchange(_text("valid/trade-ghost-cargo.json")), data)
    out, _ = plan_to_document(plan, data)
    flags = [[(s["product"], s.get("ghost")) for s in st["slots"]] for st in out["trade"]["routes"][0]["stations"]]
    assert flags == [[(151680, None), (2137, True)]] * 2
    assert {e["product"] for e in out["trade"]["imports"]} == {151680}


def test_ghost_cargo_of_planner_1_6_0(data: GameData, validator: jsonschema.Draft202012Validator) -> None:
    """Planner 1.6.0 listed ghost goods in its station ext; export writes the format's slot flag instead."""
    a, b = IslandPlan("A", LATIUM, id="a"), IslandPlan("B", LATIUM, id="b")
    plan = Plan(islands=[a, b])

    def station(island: str, mode: str) -> dict[str, Any]:
        slots = [{"product": 151680, "mode": mode, "slot": 0}, {"product": 2137, "mode": mode, "slot": 1}]
        return {"island": island, "slots": slots, "ext": {"planner": {"area": 1, "ghostCargo": [2137]}}}

    route = {"id": 1, "stations": [station("a", "load"), station("b", "unload")], "ships": [{"type": 1001, "count": 1}]}
    plan.ext = {"raw": {"trade": {"routes": [route]}}}
    out, _ = plan_to_document(plan, data)
    stations = out["trade"]["routes"][0]["stations"]
    assert [[s.get("ghost") for s in st["slots"]] for st in stations] == [[None, True], [None, True]]
    assert [st["ext"]["planner"] for st in stations] == [{"area": 1}, {"area": 1}]
    assert _errors(validator, out) == []
