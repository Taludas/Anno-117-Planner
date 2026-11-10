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

    def add(self, section: str, code: str, /, **params: Any) -> None:
        """A line in ``section`` (carried, not_mapped, approximated, not_provided, differences); duplicates once."""
        line = ReportLine(code, params)
        target: list[ReportLine] = getattr(self, section)
        if line not in target:
            target.append(line)

    def empty(self) -> bool:
        return not (self.carried or self.not_mapped or self.approximated or self.not_provided or self.differences)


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
    islands = data.get("islands", [])
    if not isinstance(islands, list):
        raise ExchangeError("badIslands")
    seen: set[str] = set()
    for island in islands:
        if not isinstance(island, dict) or not isinstance(island.get("id"), str) or not island["id"]:
            raise ExchangeError("islandWithoutId")
        if island["id"] in seen:
            raise ExchangeError("duplicateIsland", island=island["id"])
        seen.add(island["id"])
    return data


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
