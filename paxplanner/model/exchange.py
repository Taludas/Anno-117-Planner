"""The Anno 117 exchange format: a tool-neutral plan file that the planner, the anno-117-calculator and savegame writers
read and write (specification: anno-mods/anno-117-savegame-exchange-format, ``docs/spec/exchange-format-requirements.md``).

This module reads and checks a file (``parse_exchange``) and holds the report of an import or export
(``ExchangeReport``). ``exchange_import`` turns a document into a plan, ``exchange_export`` a plan into a document.

The reader is tolerant (R19): unknown keys, unknown generators and newer minor versions are fine, a missing optional
field is never an error. It rejects what the planner must not read (R4): no JSON object, another format marker, a newer
major version, no generator name, missing or duplicate island ids.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

FORMAT = "anno117-exchange"
FORMAT_VERSION = "1.0"  # written; read: every 1.x (minor revisions only add optional fields)
SUPPORTED_MAJOR = 1
GENERATOR = "anno117-planner"
EXT_ID = "planner"  # the planner's extension block: ext.planner

Json = dict[str, Any]


class ExchangeError(Exception):
    """A file the planner does not read. ``code`` names the reason (an i18n key below ``exchange.error.``)."""

    def __init__(self, code: str, **params: Any):
        super().__init__(f"{code} {params}" if params else code)
        self.code = code
        self.params = params


@dataclass
class ReportLine:
    code: str  # i18n key below exchange.line.
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExchangeReport:
    """What an import or export did not take over exactly (R3), as plain data for the report dialog."""

    carried: list[ReportLine] = field(default_factory=list)  # kept as they are, written back on export
    not_mapped: list[ReportLine] = field(default_factory=list)  # in the file, not used by the planner
    approximated: list[ReportLine] = field(default_factory=list)  # used, but not exactly as the file has it
    not_provided: list[ReportLine] = field(default_factory=list)  # optional areas the file does not carry
    differences: list[ReportLine] = field(default_factory=list)  # the file's computed values against the planner's
    repaired: list[ReportLine] = field(default_factory=list)  # invalid in the file (tolerated): repaired or left out

    def add(self, section: str, code: str, /, **params: Any) -> None:
        """A line in ``section`` (carried, not_mapped, approximated, not_provided, differences, repaired); duplicates
        once."""
        line = ReportLine(code, params)
        target: list[ReportLine] = getattr(self, section)
        if line not in target:
            target.append(line)

    def empty(self) -> bool:
        return not (self.carried or self.not_mapped or self.approximated or self.not_provided or self.differences or self.repaired)


def version_parts(text: Any) -> tuple[int, int] | None:
    if not isinstance(text, str):
        return None
    major, _, minor = text.partition(".")
    if not major.isdigit():
        return None
    return int(major), int(minor) if minor.isdigit() else 0


def is_exchange(data: Any) -> bool:
    """Whether a parsed JSON value is an exchange document (and not a plan file of the planner)."""
    return isinstance(data, dict) and data.get("format") == FORMAT


def parse_exchange(text: str) -> Json:
    """The checked document of a file. Raises ``ExchangeError`` for a file the planner must not read."""
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ExchangeError("notJson", detail=str(error)) from error
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ExchangeError("notExchange")
    version = version_parts(data.get("formatVersion"))
    if version is None:
        raise ExchangeError("noVersion")
    if version[0] > SUPPORTED_MAJOR:
        raise ExchangeError("newerMajor", version=data["formatVersion"], supported=f"{SUPPORTED_MAJOR}.x")
    generator = data.get("generator")
    if not isinstance(generator, dict) or not isinstance(generator.get("name"), str) or not generator["name"]:
        raise ExchangeError("noGenerator")
    if "islands" not in data:
        raise ExchangeError("noIslands")
    islands = data["islands"]
    if not isinstance(islands, list):
        raise ExchangeError("badIslands")
    seen: set[str] = set()
    for island in islands:
        if not isinstance(island, dict) or not isinstance(island.get("id"), str) or not island["id"]:
            raise ExchangeError("islandWithoutId")
        if island["id"] in seen:
            raise ExchangeError("duplicateIsland", island=island["id"])
        seen.add(island["id"])
        for building, entry in (island.get("buildings") or {}).items() if isinstance(island.get("buildings"), dict) else []:
            built = entry.get("built") if isinstance(entry, dict) else None
            if built is not None and (isinstance(built, bool) or not isinstance(built, int) or built < 0):
                raise ExchangeError("badBuildingCount", island=island["id"], building=building)
    _check_item_records(data)
    return data


def _item_records(data: Json) -> list[tuple[str, Any]]:
    """Every item record of the file (R56) with the island it belongs to ("" for the account and unlocated items)."""
    records: list[tuple[str, Any]] = []
    for island in data.get("islands") or []:
        name = str(island.get("id"))
        records += [(name, r) for r in island.get("itemStorage") or [] if isinstance(island.get("itemStorage"), list)]
        for holder in island.get("itemHolders") or [] if isinstance(island.get("itemHolders"), list) else []:
            if isinstance(holder, dict):
                for key in ("items", "carried"):
                    if isinstance(holder.get(key), list):
                        records += [(name, r) for r in holder[key]]
    account = data.get("account")
    if isinstance(account, dict) and isinstance(account.get("items"), list):
        records += [("", r) for r in account["items"]]
    if isinstance(data.get("unlocatedItems"), list):
        records += [("", r) for r in data["unlocatedItems"]]
    return records


def _check_item_records(data: Json) -> None:
    """An item record names its item; an item instance id occurs once in the file (R56)."""
    instances: set[Any] = set()
    for island, record in _item_records(data):
        if not isinstance(record, dict) or isinstance(record.get("item"), bool) or not isinstance(record.get("item"), int):
            raise ExchangeError("itemWithoutItem", island=island or "–")
        instance = record.get("instance")
        if instance is not None:
            if instance in instances:
                raise ExchangeError("duplicateInstance", instance=str(instance))
            instances.add(instance)


def as_int(value: Any) -> int | None:
    """A GUID or count of the file: ints and int strings (JSON object keys are strings); None for anything else."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    return None


def as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


SAFE_INTEGER = 2**53  # the largest integer a JSON number of a JavaScript reader holds exactly


def object_id(value: Any) -> Any:
    """An object id of the game as the schema's integer, or as a decimal string from 2^53 on (item instances reach
    that; the schema takes both). Savegame ids are 8 bytes; the planner's savegame import keeps them as FileDB hex
    text ("0200000084230000"), the little-endian 64-bit number. Hex text is told from a decimal string written here by
    a leading zero or a letter (a decimal string has neither); anything else stays as it is."""
    if (
        isinstance(value, str)
        and len(value) == 16
        and all(c in "0123456789abcdefABCDEF" for c in value)
        and (value[0] == "0" or not value.isdigit())
    ):
        value = int.from_bytes(bytes.fromhex(value), "little")
    if isinstance(value, int) and not isinstance(value, bool) and value >= SAFE_INTEGER:
        return str(value)
    return value


def savegame_id(text: Any) -> Any:
    """A savegame's object id (FileDB hex of 8 little-endian bytes) as the format writes it: an integer below 2^53,
    else its decimal string. None or anything that is no such hex stays as it is."""
    if isinstance(text, str) and len(text) == 16 and all(c in "0123456789abcdefABCDEF" for c in text):
        return object_id(int.from_bytes(bytes.fromhex(text), "little"))
    return text


def normalize_island(record: Json) -> Json:
    """An island record in the schema's spellings. Files of planner 1.1.0 and plans imported with it used other keys
    for the savegame measurements, the harbour and the factory modules; reading and writing both go through here."""
    for holder in record.get("itemHolders") or []:
        if isinstance(holder, dict):
            if "building" in holder and "guid" not in holder:
                holder["guid"] = holder.pop("building")
            if "instance" in holder:
                holder["instance"] = object_id(holder["instance"])
    for entry in record.get("moduleAttachments") or []:
        if isinstance(entry, dict):
            for key in ("instance", "moduleInstance"):
                if key in entry:
                    entry[key] = object_id(entry[key])
    for entry in record.get("appliedEffects") or []:
        if isinstance(entry, dict):
            if "building" in entry and "type" not in entry:
                entry["type"] = entry.pop("building")
            if "sourceKind" in entry and "source" not in entry:
                entry["source"] = entry.pop("sourceKind")
    harbour = record.get("harbour")
    if isinstance(harbour, dict) and "spots" in harbour:
        # "spots" until the schema of 2026-11-17 (now "tradingSpots")
        spots = harbour.pop("spots")
        harbour.setdefault("tradingSpots", spots)
    for entry in (record.get("factories") or {}).values() if isinstance(record.get("factories"), dict) else []:
        if isinstance(entry, dict) and isinstance(entry.get("modules"), list):
            entry["modules"] = {str(m): True for m in entry["modules"] if as_int(m) is not None}
    villa = record.get("villaCoverage")
    if isinstance(villa, (int, float)) and not isinstance(villa, bool):
        record["villaCoverage"] = {"default": villa}
    return record
