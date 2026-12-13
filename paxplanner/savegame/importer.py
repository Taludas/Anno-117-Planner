"""A savegame as a plan (decode, read, convert) and the merge of a savegame into an open plan.

Merge: islands of the save are matched to the plan's islands by their game island (``IslandPlan.game_key``, the area
key of the save), else by region and name. A matched island takes from the save what is built and set in the game: the
built production buildings with their items, aqueduct, modules and buildings in range (each with the share of the
buildings it reaches), the splendour rank of its wonders, the share of each tier's residences in range of public buildings, radius effects and villa
items, the patron and devotion, the fertilities, island size and map position, and the harbour. Islands the plan doesn't have are added. The plan takes the
researched discoveries, the dominant patron, the volcano's level and unlocked effects, the finished sector projects (restored Pyramid), the
random map the save plays on (template and island size, found from the islands' positions) and the save's trade routes (the In game view of
the trade routes). Protected mode (the default) keeps the plan's own planning: residences, suppliers, export targets and need choices.
Without it the residences come from the save as well, and so do the suppliers and export targets of the save's islands as its routes give
them: the ship templates and the ship settings per island pair with them. Suppliers and targets an earlier save had given that the routes no
longer carry are removed; those of goods no route carries that the plan set itself stay.
"""

from __future__ import annotations

import shutil
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from paxplanner.model.gamedata import GameData
from paxplanner.model.project import FactorySettings, IslandPlan, Plan, WonderSettings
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
        # the islands of governors and third-party traders: routes may load there
        others = {g["guid"] for g in data.governors} | {t["guid"] for t in data.trade.get("traders", [])}
        areas = [convert.read_session(xml, others) for xml in sessions]
        extras = [convert.read_session_extra(xml) for xml in sessions]
        plan, report = convert.build_plan(data, save.stem, empire, areas, extras, guids, city_names(data, language), language=language)
        history = convert.read_history(outer)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for island in plan.islands:
        island.game_key = int(island.id[1:]) if island.id.startswith("a") and island.id[1:].isdigit() else None
        island.game_name = island.name
    # where the plan came from (exchange format R22); the game version is not stored readably in the save
    saved = datetime.fromtimestamp(save.stat().st_mtime, tz=UTC).isoformat(timespec="seconds")
    source = {"kind": "savegame", "file": save.name, "savegameFormatVersion": report.get("savegame_format_version"), "saveTime": saved}
    plan.ext.setdefault("raw", {})["source"] = {k: v for k, v in source.items() if v is not None}
    # the save's period snapshots of the plan's islands (exchange format R28): measured, never derived from the plan
    series = convert.history_series(history, {i.game_key: i.id for i in plan.islands if i.game_key is not None})
    if series:
        plan.ext["raw"]["history"] = series
    report["history_series"] = len(series)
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
    planner_before = plan.ext.get("planner") or {}
    previous_imports = dict(planner_before.get("measuredImports") or {})
    previous_exports = dict(planner_before.get("measuredExports") or {})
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
        _update_island(target, source, protected, heroic, data.factories if data is not None else None)
        report.updated.append(target.name)
    for source in added:
        island = replace(source)
        # supplies between the save's islands point at the plan's islands
        island.supplied_by = {
            product: {
                ids.get(s, s): amount
                for s, amount in suppliers.items()
                if ids.get(s, s) in ids.values() or s.startswith(("governor", "trader"))
            }
            for product, suppliers in source.supplied_by.items()
        }
        island.supplied_by = {p: s for p, s in island.supplied_by.items() if s}
        plan.islands.append(island)
        report.added.append(island.name)
    if (imported.ext.get("raw") or {}).get("source"):
        plan.ext.setdefault("raw", {})["source"] = imported.ext["raw"]["source"]
    if not protected:
        updated = {ids[s.id] for s in imported.islands} - {i.id for i in added}
        _rebuild_supplies(plan, imported, ids, updated, previous_imports, previous_exports)
    _merge_trade(plan, imported, ids)
    _merge_history(plan, imported, ids)
    plan.techs = list(imported.techs)
    plan.tech_counts = dict(imported.tech_counts)
    if imported.map.template == CAMPAIGN:
        # the islands' slots are the campaign map's: the plan plays on it
        plan.map.template = CAMPAIGN
        plan.map.dlc01 = imported.map.dlc01
    elif (imported.ext.get("planner") or {}).get("mapDetected"):
        # a random map the islands' positions told: its slots are the islands' slots
        plan.map.template, plan.map.size, plan.map.dlc01 = imported.map.template, imported.map.size, imported.map.dlc01
    if imported.dominant_patron is not None:
        plan.dominant_patron = imported.dominant_patron
    # finished sector projects (restored Pyramid) as the game has them: ticked when finished, unticked when not
    if data is not None:
        projects = set(data.project_area_effects)
        plan.global_effects = [e for e in plan.global_effects if e not in projects] + [e for e in imported.global_effects if e in projects]
    if imported.volcano.enabled:
        # the level and the unlocked effects are the game's; the chosen phase and durations stay
        plan.volcano.enabled = True
        plan.volcano.level = imported.volcano.level
        plan.volcano.effects = list(imported.volcano.effects)
    return report


def _rebuild_supplies(
    plan: Plan,
    imported: Plan,
    ids: dict[str, str],
    updated: set[str],
    previous_imports: dict[str, Any],
    previous_exports: dict[str, Any],
) -> None:
    """Without protected mode: the suppliers and export targets of the plan's islands the save holds as its routes give
    them, the save's ship templates (added where the plan has none of that ship, modules and captain) and the ship
    settings of the save's island pairs."""

    def mapped(supplier: str) -> str | None:
        target = ids.get(supplier, supplier)
        return target if target in ids.values() or supplier.startswith(("governor", "trader")) else None

    for source in imported.islands:
        target = plan.island(ids.get(source.id, source.id))
        if target is None or target.id not in updated:
            continue
        incoming = {
            product: {m: amount for s, amount in suppliers.items() if (m := mapped(s)) is not None}
            for product, suppliers in source.supplied_by.items()
        }
        incoming = {p: s for p, s in incoming.items() if s}
        kept = {
            product: suppliers
            for product, suppliers in target.supplied_by.items()
            if product not in incoming and previous_imports.get(f"{target.id}|{product}") != suppliers
        }
        target.supplied_by = {**kept, **incoming}
        exports = {
            product: destinations
            for product, destinations in target.exports.items()
            if product not in source.exports
            and {str(k): v for k, v in destinations.items()} != previous_exports.get(f"{target.id}|{product}")
        }
        target.exports = {**exports, **{p: dict(d) for p, d in source.exports.items()}}
    # the ship templates of the save's routes and the ship settings of its island pairs (detour and channels stay)
    template_ids: dict[str, str] = {}
    for template in imported.ship_templates:
        same = next(
            (
                t
                for t in plan.ship_templates
                if t.ship == template.ship
                and sorted(t.modules) == sorted(template.modules)
                and t.captain == template.captain
                and t.boosted == template.boosted
            ),
            None,
        )
        if same is None:
            same = replace(template, modules=list(template.modules), id=uuid.uuid4().hex[:10])
            plan.ship_templates.append(same)
        template_ids[template.id] = same.id
    for key, settings in imported.routes.items():
        supplier, _, receiver = key.partition(">")
        a, b = mapped(supplier), mapped(receiver)
        if a is None or b is None:
            continue
        current = plan.routes.get(f"{a}>{b}")
        template = template_ids.get(settings.template or "", settings.template)
        if current is None:
            plan.routes[f"{a}>{b}"] = replace(settings, template=template)
        else:
            current.template, current.ships = template, settings.ships


def _merge_trade(plan: Plan, imported: Plan, ids: dict[str, str]) -> None:
    """The save's trade: the governor harbours its routes load at (a harbour the plan has stays as set), its routes and
    recorded visits (``trade.routes`` and ``trade.visits`` of an exchange export, island ids of the plan), and which
    suppliers still are as the save's routes give them (exported with basis "measured")."""
    for guid, source in imported.governor_sources.items():
        plan.governor_sources.setdefault(guid, source)
    # the governors' and traders' islands the routes load at: what the save gives now; a map slot set by hand stays
    for key, source in imported.harbours.items():
        before = plan.harbours.get(key)
        if before is not None and before.map_slot and not source.map_slot:
            source.map_slot = before.map_slot
        plan.harbours[key] = source
    trade = (imported.ext.get("raw") or {}).get("trade") or {}
    raw = plan.ext.setdefault("raw", {})
    if trade.get("routes"):
        for route in trade["routes"]:
            for station in route.get("stations") or []:
                if station.get("island") in ids:
                    station["island"] = ids[station["island"]]
        raw.setdefault("trade", {})["routes"] = trade["routes"]
    if trade.get("visits"):
        for visit in trade["visits"]:
            if visit.get("island") in ids:
                visit["island"] = ids[visit["island"]]
        raw.setdefault("trade", {})["visits"] = trade["visits"]
    planner = plan.ext.setdefault("planner", {})
    measured: dict[str, dict[str, float]] = {}
    for key, suppliers in ((imported.ext.get("planner") or {}).get("measuredImports") or {}).items():
        receiver, product = key.split("|")
        island = plan.island(str(ids.get(receiver, receiver)))
        entry = {str(ids.get(s, s)): float(amount) for s, amount in suppliers.items()}
        if island is not None and island.supplied_by.get(int(product)) == entry:
            measured[f"{island.id}|{product}"] = entry
    planner["measuredImports"] = measured
    # export targets as the save's routes give them, where the plan still has them so
    exports: dict[str, dict[str, float]] = {}
    for key, targets in ((imported.ext.get("planner") or {}).get("measuredExports") or {}).items():
        island_id, product = key.split("|")
        island = plan.island(str(ids.get(island_id, island_id)))
        if island is not None and {str(k): v for k, v in island.exports.get(int(product), {}).items()} == targets:
            exports[f"{island.id}|{product}"] = targets
    planner["measuredExports"] = exports
    # route goods that only choose a pier, as the latest save has them
    ghosts = [
        {**g, "loadedAt": [ids.get(i, i) for i in g["loadedAt"]], "unloadedAt": [ids.get(i, i) for i in g["unloadedAt"]]}
        for g in (imported.ext.get("planner") or {}).get("ghostCargo") or []
    ]
    if ghosts:
        planner["ghostCargo"] = ghosts
    else:
        planner.pop("ghostCargo", None)
    # an island's id in an exchange file (its own where an import had to replace it)
    file_ids = {str((i.ext.get("planner") or {}).get("exchangeId") or i.id) for i in plan.islands if i.id in ids.values()}
    planner["fileIslands"] = sorted({*planner.get("fileIslands", []), *file_ids})


def _merge_history(plan: Plan, imported: Plan, ids: dict[str, str]) -> None:
    """The save's history series replace those of the islands it holds; the series of other islands (from an earlier
    save or an exchange file) are kept, since the planner cannot refresh them."""
    series = (imported.ext.get("raw") or {}).get("history")
    if not series:
        return
    raw = plan.ext.setdefault("raw", {})
    # an island's series name its id in an exchange file where an import had to replace it
    file_id = {i.id: str((i.ext.get("planner") or {}).get("exchangeId") or i.id) for i in plan.islands}

    def island_of(save_id: Any) -> str:
        target = ids.get(str(save_id), str(save_id))
        return file_id.get(target, target)

    incoming = [{**s, "island": island_of(s["island"])} for s in series]
    refreshed = {s["island"] for s in incoming}
    kept = [s for s in raw.get("history") or [] if not isinstance(s, dict) or str(s.get("island")) not in refreshed]
    raw["history"] = kept + incoming


# what a savegame measures beyond the plan (island records of the exchange format, see convert.exchange_record)
MEASURED = (
    "population", "itemHolders", "moduleAttachments", "appliedEffects", "islandFile", "fertilities", "fertilitiesComplete",
    "minimumStock", "rangeBuffs",
)  # fmt: skip


MAP_KEYS = ("mapFile", "mapAsset", "element", "x", "z", "height")  # position keys a savegame gives (spec, Maps)


def _update_island(
    target: IslandPlan, source: IslandPlan, protected: bool, heroic: set[Any], data_factories: dict[int, Any] | None = None
) -> None:
    target.game_key = source.game_key
    target.game_name = source.game_name
    raw, measured = target.ext.setdefault("raw", {}), source.ext.get("raw") or {}
    for key in MEASURED:
        if key in measured:
            raw[key] = measured[key]
        else:
            raw.pop(key, None)
    # the island's place on the save's map (game keys); a slot and other keys of the plan stay
    position = {k: v for k, v in (raw.get("position") or {}).items() if k not in MAP_KEYS}
    position.update(measured.get("position") or {})
    if position:
        raw["position"] = position
    planner = target.ext.setdefault("planner", {})
    for key in ("factoriesImported", "moduleProjection"):
        planner[key] = {**(planner.get(key) or {}), **((source.ext.get("planner") or {}).get(key) or {})}
    # heroic effects of the items in the island's villas and officia; festivals and other chosen effects stay
    kept = [e for e in target.island_effects if e not in heroic and e not in source.island_effects]
    target.island_effects = kept + list(source.island_effects)
    target.existing = dict(source.existing)
    # construction materials as built in the game (R50)
    target.materials = dict(source.materials)
    target.materials_on = source.materials_on
    # fixed buildings of other producer types as built in the game; in protected mode a good the plan fixes itself
    # keeps the plan's numbers
    if not protected:
        target.fixed_producers = dict(source.fixed_producers)
    else:
        own = {f.output for g in target.fixed_producers if (f := data_factories.get(g)) is not None} if data_factories else set()
        for guid, count in source.fixed_producers.items():
            factory = data_factories.get(guid) if data_factories else None
            if factory is None or factory.output not in own:
                target.fixed_producers[guid] = count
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
    # the splendour rank of the wonders built in the game; the coverage stays the plan's
    for guid, wonder in source.wonders.items():
        current = target.wonders.get(guid)
        target.wonders[guid] = WonderSettings(rank=wonder.rank, coverage=current.coverage if current else wonder.coverage)
    # what reaches the residences in the game, for the tiers the save has (planned tiers keep their shares)
    for level in source.residences:
        target.residence_effects[level] = dict(source.residence_effects.get(level) or {})
        target.public_coverages[level] = dict(source.public_coverages.get(level) or {})
    target.residence_items = list(source.residence_items)
    target.villa_coverage = source.villa_coverage
    target.item_coverage = {item: dict(tiers) for item, tiers in source.item_coverage.items()}
    # the people living in non-residences as the game registered them (a save without them keeps the plan's)
    if source.building_inhabitants or source.other_inhabitants:
        target.building_inhabitants = dict(source.building_inhabitants)
        target.other_inhabitants = dict(source.other_inhabitants)
    if not protected:
        target.residences = dict(source.residences)
