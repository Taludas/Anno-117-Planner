"""Repairs of invalid parts a tolerant reader may accept (format 1.0, fixtures/MANIFEST.json ``"tolerantReader":
"accept"``): coverages outside 0 to 100 or of the wrong shape, history series and live values without their required
keys, a trading spot count that is no whole number, incomplete module attachments, suppliers that are both or neither
island and governor.

The planner reads such a file, but writes files the schema accepts ("the mark does not make a file valid: writers
conform to the schema"). So these parts are repaired or left out once, on import, before the planner reads or keeps
anything of the file; the report names each one."""

from __future__ import annotations

from typing import Any

from paxplanner.model.exchange import Json, normalize_island

Repair = tuple[str, dict[str, Any]]  # (report line code, params)

COVERAGE_MAPS = ("byLevel", "byResidence")
NESTED_COVERAGES = ("residenceEffects", "publicCoverages")
ATTACHMENT_KEYS = ("building", "instance", "module", "moduleInstance")


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _guid_key(key: Any) -> bool:
    return isinstance(key, str) and key.isdigit()


def _percent(value: Any, path: str, repairs: list[Repair]) -> float | None:
    """A coverage percentage: clamped to 0..100; None (left out) when it is no number."""
    if not _number(value):
        repairs.append(("invalidDropped", {"path": path}))
        return None
    fixed = min(100, max(0, value))
    if fixed != value:
        repairs.append(("invalidClamped", {"path": path, "value": value, "fixed": fixed}))
    return fixed


def _percentage_map(value: Any, path: str, repairs: list[Repair]) -> Json | None:
    """GUID -> percent; entries with another key or no number are left out."""
    if not isinstance(value, dict):
        repairs.append(("invalidDropped", {"path": path}))
        return None
    result: Json = {}
    for key, share in value.items():
        if not _guid_key(key):
            repairs.append(("invalidDropped", {"path": f"{path}.{key}"}))
            continue
        fixed = _percent(share, f"{path}.{key}", repairs)
        if fixed is not None:
            result[key] = fixed
    return result


def _island(island: Json, repairs: list[Repair]) -> None:
    normalize_island(island)  # the spellings of older planner files first: they are no defects
    name = f"islands[{island.get('id')}]"
    villa = island.get("villaCoverage")
    if villa is not None:
        if not isinstance(villa, dict):
            repairs.append(("invalidDropped", {"path": f"{name}.villaCoverage"}))
            del island["villaCoverage"]
        else:
            if "default" in villa:
                fixed = _percent(villa["default"], f"{name}.villaCoverage.default", repairs)
                if fixed is None:
                    del villa["default"]
                else:
                    villa["default"] = fixed
            for key in COVERAGE_MAPS:
                if key in villa:
                    fixed_map = _percentage_map(villa[key], f"{name}.villaCoverage.{key}", repairs)
                    if fixed_map is None:
                        del villa[key]
                    else:
                        villa[key] = fixed_map
    for area in NESTED_COVERAGES:
        nested = island.get(area)
        if nested is None:
            continue
        if not isinstance(nested, dict):
            repairs.append(("invalidDropped", {"path": f"{name}.{area}"}))
            del island[area]
            continue
        for level in list(nested):
            path = f"{name}.{area}.{level}"
            if not _guid_key(level):
                repairs.append(("invalidDropped", {"path": path}))
                del nested[level]
                continue
            fixed_map = _percentage_map(nested[level], path, repairs)
            if fixed_map is None:
                del nested[level]
            else:
                nested[level] = fixed_map
    if "publicCoverage" in island:
        fixed = _percent(island["publicCoverage"], f"{name}.publicCoverage", repairs)
        if fixed is None:
            del island["publicCoverage"]
        else:
            island["publicCoverage"] = fixed
    harbour = island.get("harbour")
    if isinstance(harbour, dict) and "tradingSpots" in harbour:
        spots = harbour["tradingSpots"]
        if not (isinstance(spots, int) and not isinstance(spots, bool) and spots >= 0):
            path = f"{name}.harbour.tradingSpots"
            whole: int | None = None
            if isinstance(spots, str) and spots.strip().isdigit():
                whole = int(spots.strip())
            elif isinstance(spots, float) and spots.is_integer() and spots >= 0:
                whole = int(spots)
            if whole is None:
                repairs.append(("invalidDropped", {"path": path}))
                del harbour["tradingSpots"]
            else:
                repairs.append(("invalidNumber", {"path": path, "value": spots, "fixed": whole}))
                harbour["tradingSpots"] = whole
    attachments = island.get("moduleAttachments")
    if isinstance(attachments, list):
        kept = []
        for index, record in enumerate(attachments):
            if isinstance(record, dict) and all(key in record for key in ATTACHMENT_KEYS):
                kept.append(record)
            else:
                repairs.append(("invalidDropped", {"path": f"{name}.moduleAttachments[{index}]"}))
        island["moduleAttachments"] = kept


def _series_complete(series: Any) -> bool:
    if not isinstance(series, dict) or not isinstance(series.get("clock"), str) or not isinstance(series.get("unit"), str):
        return False
    return all(key in series for key in ("start", "step", "values")) or "points" in series


def repair(doc: Json) -> list[Repair]:
    """Repairs ``doc`` in place; the repairs as report lines (section ``repaired``)."""
    repairs: list[Repair] = []
    for island in doc.get("islands") or []:
        if isinstance(island, dict):
            _island(island, repairs)
    history = doc.get("history")
    if isinstance(history, list):
        kept = []
        for index, series in enumerate(history):
            if _series_complete(series):
                kept.append(series)
            else:
                repairs.append(("invalidDropped", {"path": f"history[{index}]"}))
        doc["history"] = kept
    live = doc.get("live")
    if live is not None and not (
        isinstance(live, dict)
        and isinstance(live.get("clock"), str)
        and isinstance(live.get("unit"), str)
        and _number(live.get("timestamp"))
    ):
        repairs.append(("invalidDropped", {"path": "live"}))
        del doc["live"]
    trade = doc.get("trade")
    for index, entry in enumerate((trade.get("imports") or []) if isinstance(trade, dict) else []):
        suppliers = entry.get("suppliers") if isinstance(entry, dict) else None
        if not isinstance(suppliers, list):
            continue
        kept = []
        for number, supplier in enumerate(suppliers):
            # a supplier is an island or a governor, never both or neither (schema: oneOf)
            if isinstance(supplier, dict) and (("island" in supplier) != ("governor" in supplier)):
                kept.append(supplier)
            else:
                repairs.append(("invalidDropped", {"path": f"trade.imports[{index}].suppliers[{number}]"}))
        entry["suppliers"] = kept
    return repairs
