"""A savegame as a plan (decode, read, convert) and the merge of a savegame into an open plan.

Merge: islands of the save are matched to the plan's islands by their game island (``IslandPlan.game_key``, the area
key of the save), else by region and name. A matched island takes from the save what is built and set in the game: the
built production buildings with their items, aqueduct, modules and buildings in range (each with the share of the
buildings it reaches), the share of each tier's residences in range of public buildings, radius effects and villa
items, the patron and devotion, the fertilities, island size and map position, and the harbour. Islands the plan doesn't have are added. The plan takes the
researched discoveries and the dominant patron. Protected mode (the default) keeps the plan's own planning: residences,
suppliers and need choices; without it the residences come from the save as well.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from paxplanner.model.gamedata import GameData
from paxplanner.model.project import FactorySettings, IslandPlan, Plan
from paxplanner.model.routes import CAMPAIGN
from paxplanner.savegame import convert, decode
from paxplanner.savegame.tools import tool_paths


@dataclass
class MergeReport:
    updated: list[str] = field(default_factory=list)  # names of the plan's islands that took the save's values
    added: list[str] = field(default_factory=list)  # islands of the save new to the plan
    residences: bool = False  # the residences were taken over as well (protected mode off)


def city_names(data: GameData, language: str) -> dict[int, str]:
    """The game's island names (text id -> name), the save's ``CityNameGuid``: the regions' default names (lists and
    text folders), the rivals' cities and the names quests give."""
    names: dict[int, str] = {}
    for table in [region.get("cityNames") or {} for region in data.regions.values()] + [data.island_names]:
        for line, loca in table.items():
            text = str(loca.get(language) or loca.get("english") or "").replace("\u200b", "").strip()
            if text:
                names[int(line)] = text
    return names


def read_savegame(
    save: Path, settings: dict[str, Any], data: GameData, language: str, say: Callable[[str], None] = lambda _: None
) -> tuple[Plan, dict[str, Any]]:
    """The plan of a savegame and the converter's report. Decodes into a temporary folder that is removed afterwards.
    Raises ``decode.ParseError`` when a tool is missing or fails."""
    paths = tool_paths(settings)
    rda, fdb = paths["RdaConsole"], paths["FileDBReader"]
    if rda is None or fdb is None:
        raise decode.ParseError("tools")
    work = Path(tempfile.mkdtemp(prefix="anno117planner_save_"))
    try:
        outer, sessions = decode.decode_save(save, rda, fdb, work, say)
        guids = decode.session_guids(outer)
        if len(guids) != len(sessions):
            raise decode.ParseError("the session count does not match the session GUIDs")
        say("read")
        empire = convert.read_empire(outer)
        areas = [convert.read_session(xml) for xml in sessions]
        extras = [convert.read_session_extra(xml) for xml in sessions]
        plan, report = convert.build_plan(data, save.stem, empire, areas, extras, guids, city_names(data, language))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for island in plan.islands:
        island.game_key = int(island.id[1:]) if island.id.startswith("a") and island.id[1:].isdigit() else None
        island.game_name = island.name
    # where the plan came from (exchange format R22); the game version is not stored readably in the save
    saved = datetime.fromtimestamp(save.stat().st_mtime, tz=UTC).isoformat(timespec="seconds")
    plan.ext = {"raw": {"source": {"kind": "savegame", "file": save.name, "savedAt": saved}}}
    return plan, report


def _match(plan: Plan, imported: IslandPlan) -> IslandPlan | None:
    """The plan's island of a save's island: the same game island, else the only one of that region and name."""
    for island in plan.islands:
        if imported.game_key is not None and island.game_key == imported.game_key:
            return island
    found = next((i for i in plan.islands if i.id == imported.id), None)
    if found is not None:
        return found
    named = [
        i for i in plan.islands if i.game_key is None and i.session == imported.session and i.name.casefold() == imported.name.casefold()
    ]
    return named[0] if len(named) == 1 else None


def merge_savegame(plan: Plan, imported: Plan, protected: bool = True, data: GameData | None = None) -> MergeReport:
    """Take the save's values into ``plan`` (see the module description). With ``data`` the heroic effects of items
    follow the save (items taken out in the game end theirs); without, the save's are added."""
    report = MergeReport(residences=not protected)
    heroic = {(i.get("heroicEffect") or {}).get("guid") for i in data.items.values()} - {None} if data is not None else set()
    ids: dict[str, str] = {}  # save island id -> plan island id
    added: list[IslandPlan] = []
    for source in imported.islands:
        target = _match(plan, source)
        if target is None:
            added.append(source)
            ids[source.id] = source.id
            continue
        ids[source.id] = target.id
        _update_island(target, source, protected, heroic)
        report.updated.append(target.name)
    for source in added:
        island = replace(source)
        # supplies between the save's islands point at the plan's islands
        island.supplied_by = {
            product: {ids.get(s, s): amount for s, amount in suppliers.items() if ids.get(s, s) in ids.values() or s.startswith("governor")}
            for product, suppliers in source.supplied_by.items()
        }
        island.supplied_by = {p: s for p, s in island.supplied_by.items() if s}
        plan.islands.append(island)
        report.added.append(island.name)
    if (imported.ext.get("raw") or {}).get("source"):
        plan.ext.setdefault("raw", {})["source"] = imported.ext["raw"]["source"]
    plan.techs = list(imported.techs)
    plan.tech_counts = dict(imported.tech_counts)
    if imported.map.template == CAMPAIGN:
        # the islands' slots are the campaign map's: the plan plays on it
        plan.map.template = CAMPAIGN
        plan.map.dlc01 = imported.map.dlc01
    if imported.dominant_patron is not None:
        plan.dominant_patron = imported.dominant_patron
    return report


# what a savegame measures beyond the plan (island records of the exchange format, see convert.exchange_record)
MEASURED = ("population", "itemHolders", "moduleAttachments", "appliedEffects", "islandFile")


def _update_island(target: IslandPlan, source: IslandPlan, protected: bool, heroic: set[Any]) -> None:
    target.game_key = source.game_key
    target.game_name = source.game_name
    raw, measured = target.ext.setdefault("raw", {}), source.ext.get("raw") or {}
    for key in MEASURED:
        if key in measured:
            raw[key] = measured[key]
        else:
            raw.pop(key, None)
    planner = target.ext.setdefault("planner", {})
    for key in ("factoriesImported", "moduleProjection"):
        planner[key] = {**(planner.get(key) or {}), **((source.ext.get("planner") or {}).get(key) or {})}
    # heroic effects of the items in the island's villas and officia; festivals and other chosen effects stay
    kept = [e for e in target.island_effects if e not in heroic and e not in source.island_effects]
    target.island_effects = kept + list(source.island_effects)
    target.existing = dict(source.existing)
    # what is built carries its setup from the game; a manual productivity stays
    for factory in set(source.existing) | set(source.factories):
        incoming = source.factories.get(factory) or FactorySettings()
        settings = target.factory(factory)
        settings.items = list(incoming.items)
        settings.aqueduct = incoming.aqueduct
        settings.silo = incoming.silo
        settings.effects = list(incoming.effects)
        settings.building_effects = list(incoming.building_effects)
        settings.shares = dict(incoming.shares)
    target.patron = source.patron
    target.devotion = source.devotion
    target.missing_fertilities = list(source.missing_fertilities)
    target.island_size = source.island_size
    if source.map_slot is not None:
        target.map_slot = source.map_slot
    target.harbour = source.harbour
    target.piers = source.piers
    target.harbour_item = source.harbour_item
    # what reaches the residences in the game, for the tiers the save has (planned tiers keep their shares)
    for level in source.residences:
        target.residence_effects[level] = dict(source.residence_effects.get(level) or {})
        target.public_coverages[level] = dict(source.public_coverages.get(level) or {})
    target.residence_items = list(source.residence_items)
    target.villa_coverage = source.villa_coverage
    if not protected:
        target.residences = dict(source.residences)
