"""The game's own reference of an island: session GUID, island id and area index, and the area key derived from them
(exchange format R21): ``(area index << 13) | (island id << 6) | region code`` with the region codes 1 Latium,
3 Albion, 4 Aegyptus. A savegame names its areas by this key; the live feed by the triple."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from paxplanner.model.project import IslandPlan, Plan

REGION_CODES = {"Roman": 1, "Celtic": 3, "Egyptian": 4}

# how the In-game view links a plan island to game islands (the mode lives in the island's ext["planner"]["liveLink"])
AUTO = ""  # the island's game reference (savegame, exchange file), else its name
ALL_AREAS = "*"  # every island of the session
AREA = "area:"  # one game island, chosen by the player: "area:<session>:<island id>:<area index>:<name>"


def link_mode(island: IslandPlan) -> str:
    return str(island.ext.get("planner", {}).get("liveLink") or AUTO)


def set_link_mode(island: IslandPlan, mode: str) -> None:
    planner = island.ext.setdefault("planner", {})
    if mode:
        planner["liveLink"] = mode
    else:
        planner.pop("liveLink", None)
    if not planner:
        island.ext.pop("planner", None)


def migrate_live_links(plan: Plan, settings: dict[str, Any]) -> bool:
    """Links of older versions lived in the app settings (plan island id -> game island name or mode); they belong to
    the plan now (exchange format R30). Returns whether anything moved."""
    links = settings.get("live_links") or {}
    moved = False
    for island in plan.islands:
        value = links.pop(island.id, None)
        if value is None:
            continue
        moved = True
        if value == ALL_AREAS:
            set_link_mode(island, ALL_AREAS)
        elif value and island.game_key is None:
            island.game_name = str(value)
    if not links:
        settings.pop("live_links", None)
    return moved


def area_key(region: str | None, island_id: int, area_index: int) -> int | None:
    code = REGION_CODES.get(region or "")
    return None if code is None else (area_index << 13) | (island_id << 6) | code


def split_key(key: int) -> tuple[int, int, int]:
    """(island id, area index, region code) of an area key."""
    return (key >> 6) & 127, key >> 13, key & 63


def reference(session: int, key: int | None, name: str | None) -> dict[str, Any] | None:
    """The exchange format's ``gameIsland`` record: the triple and the key when the key is known, else only a name."""
    record: dict[str, Any] = {}
    if key is not None:
        island_id, area_index, _ = split_key(key)
        record = {"sessionGuid": session, "islandId": island_id, "areaIndex": area_index, "areaKey": key}
    if name:
        record["name"] = name
    return record or None


def key_of(record: dict[str, Any], region: str | None) -> int | None:
    """The area key of a ``gameIsland`` record: its ``areaKey``, else derived from island id and area index."""
    if isinstance(record.get("areaKey"), int):
        return int(record["areaKey"])
    if isinstance(record.get("islandId"), int) and isinstance(record.get("areaIndex"), int):
        return area_key(region, int(record["islandId"]), int(record["areaIndex"]))
    return None


def linked_area_keys(island: IslandPlan | None, areas: list[Any]) -> list[tuple[int, int, int]]:
    """Game islands (live areas: ``key``, ``session_guid``, ``island_id``, ``area_index``, ``name``) linked to a plan
    island: every island of the session when the player chose so, else the island's game reference, else its name."""
    if island is None:
        return [a.key for a in areas]
    same_session = [a for a in areas if a.session_guid == island.session]
    if link_mode(island) == ALL_AREAS:
        return [a.key for a in same_session]
    if island.game_key is not None:
        island_id, area_index, _ = split_key(island.game_key)
        found = [a.key for a in same_session if (a.island_id, a.area_index) == (island_id, area_index)]
        if found:
            return found
    name = (island.game_name or island.name).strip().casefold()
    return [a.key for a in areas if a.name.strip().casefold() == name]
