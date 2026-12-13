# The reader is kept close to the original: FileDB XML is untyped, missing elements are handled where they matter.
# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportArgumentType=false, reportOptionalIterable=false
"""Read an Anno 117 savegame's decoded XML and build a Planner plan: islands, built buildings, residences, patrons and
devotion, fertilities, items and range effects on production buildings, harbours, island sizes and map positions,
research, the dominant patron, switched-off needs, ship templates and the supplies of the player's trade routes.

Adapted from ``savegame_to_planner.py`` of the Anno 117 savegame exchange format project
(https://github.com/anno-mods/anno-117-savegame-exchange-format, MIT licence), which builds on the decoder of the
Anno 117 Layout Tool. Changes: the decoding lives in ``decode.py``; ``build_plan`` takes the game data, the plan name and
the island names and returns the plan with its report instead of writing files; no command line.
"""

from __future__ import annotations

import heapq
import math
import re
import struct
from collections.abc import Callable, Collection, Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

from paxplanner.model.exchange import savegame_id

# Region of a session -> prefix of the placeholder island name
REGION_NAME = {"Roman": "Latium", "Celtic": "Albion", "Egyptian": "Aegyptus"}
SIZE_WORD = {"small": "Small", "medium": "Medium", "large": "Large", "extralarge": "XL", "continental": "Continental"}
CAMPAIGN_SLOT_REACH = 160.0  # farthest a random island lies from its campaign slot's corner (measured: up to 92)
# random maps: farthest an island's corner lies from its slot's corner (measured: up to 72), and what a slot of another
# size adds to the distance (the template puts an island of the slot's size there; a wrong size is a worse match)
SANDBOX_SLOT_REACH = 200.0
SANDBOX_SIZE_PENALTY = 150.0
VILLA_TEMPLATES = {"VillaUrban", "GuestHouse"}
HUMAN_PROFILE = 41


# --------------------------------------------------------------------------- tiny XML tree


class Node:
    """One element of the FileDBReader XML (one tag or leaf per line)."""

    __slots__ = ("kids", "tag", "text")

    def __init__(self, tag: str, text: str | None = None):
        self.tag = tag
        self.text = text
        self.kids: list[Node] = []

    def get(self, tag: str) -> Node | None:
        for kid in self.kids:
            if kid.tag == tag:
                return kid
        return None

    def all(self, tag: str) -> list[Node]:
        return [kid for kid in self.kids if kid.tag == tag]

    def find(self, path: str) -> Node | None:
        node: Node | None = self
        for part in path.split("/"):
            node = node.get(part) if node is not None else None
        return node


_RE_LEAF = re.compile(r"^<([^>/ ]+)>(.*)</\1>$")
_RE_OPEN = re.compile(r"^<([^>/ ]+)>$")
_RE_EMPTY = re.compile(r"^<([^>/ ]+) ?/>$")


def stream(xml_path: Path, want: Callable[[list[str]], bool]) -> Iterator[tuple[list[str], Node]]:
    """Yield (tag path, subtree) for every element whose path satisfies ``want`` (not nested inside another capture)."""
    stack: list[Node] = []
    path: list[str] = []
    root: Node | None = None
    with open(xml_path, encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("</"):
                node = stack.pop()
                path.pop()
                if node is root:
                    root = None
                    yield list(path), node
                continue
            match = _RE_LEAF.match(line)
            if match:
                if root is not None:
                    stack[-1].kids.append(Node(match.group(1), match.group(2)))
                continue
            match = _RE_OPEN.match(line)
            if match:
                node = Node(match.group(1))
                if root is not None:
                    stack[-1].kids.append(node)
                stack.append(node)
                path.append(match.group(1))
                if root is None and want(path):
                    root = node
                continue
            match = _RE_EMPTY.match(line)
            if match and root is not None:
                stack[-1].kids.append(Node(match.group(1), ""))


def leaf(node: Node | None, tag: str) -> str | None:
    """The text of the child ``tag``; None when the save leaves it out (saves differ by DLC and game version)."""
    kid = node.get(tag) if node is not None else None
    return kid.text if kid is not None else None


def children(node: Node | None, tag: str) -> list[Node]:
    """The children of the child ``tag``; empty when the save leaves it out."""
    kid = node.get(tag) if node is not None else None
    return kid.kids if kid is not None else []


def pairs(node: Node) -> list[tuple[Node, Node]]:
    """FileDB maps are written as alternating key leaf / value element."""
    kids = node.kids
    return [(kids[i], kids[i + 1]) for i in range(0, len(kids) - 1, 2)]


def u32(hex_text: str | None) -> int:
    return int.from_bytes(bytes.fromhex(hex_text), "little") if hex_text else 0


def f32(hex_text: str | None) -> float:
    return struct.unpack("<f", bytes.fromhex(hex_text))[0] if hex_text else 0.0


def i32(hex_text: str) -> int:
    return int.from_bytes(bytes.fromhex(hex_text), "little", signed=True)


def utf16(hex_text: str | None) -> str:
    return bytes.fromhex(hex_text).decode("utf-16-le", errors="replace").rstrip("\x00") if hex_text else ""


# --------------------------------------------------------------------------- extraction


def read_empire(outer_xml: Path) -> dict[str, Any]:
    """Dominant patron and researched techs of the human participant (outer XML)."""
    empire: dict[str, Any] = {"dominant_patron": None, "techs": [], "tech_counts": {}, "queue": []}
    for _path, node in stream(outer_xml, lambda p: p[-1] == "ParticipantPatronInfos"):
        data = node.get("Data")
        for key, value in pairs(data) if data is not None else []:
            if u32(key.text) == HUMAN_PROFILE:
                active = value.get("ActiveDominantPatronGuid")
                empire["dominant_patron"] = u32(active.text) if active is not None and active.text else None
        break
    # the tech handler with research progress belongs to the human; the others hold only completed techs
    for _path, node in stream(outer_xml, lambda p: p[-1] == "MetaTechHandler"):
        progress = node.get("TechProgress")
        if progress is not None and progress.kids:
            empire["techs"] = [u32(c.text) for c in children(node, "TechCompleted")]
            repeat = children(node, "TechRepeatables")
            empire["tech_counts"] = {u32(repeat[i].text): u32(repeat[i + 1].text) for i in range(0, len(repeat) - 1, 2)}
            empire["queue"] = [u32(c.text) for c in children(node, "ResearchQueue")]
            break
    # effects the meta layer applies to the human participant (decisions, quests, discoveries)
    empire["meta_effects"] = set()
    for _path, node in stream(outer_xml, lambda p: p[-1] == "MetaEffectManager"):
        effects = node.get("Effects")
        for rec in effects.kids if effects is not None else []:
            target, guid = rec.get("TargetParticipant"), rec.get("Guid")
            if target is not None and guid is not None and u32(target.text) == HUMAN_PROFILE:
                empire["meta_effects"].add(u32(guid.text))
        break
    # boost conditions of the player's items: "ItemBoost_<item GUID>_<item instance id>", IsResolved only when met;
    # keyed by the instance id as the ItemMap writes it (FileDB hex, 8 bytes little endian)
    empire["boost_conditions"] = {}
    for _path, node in stream(outer_xml, lambda p: p[-1] == "ConditionManager"):
        for rec in node.find("Conditions").kids if node.find("Conditions") is not None else []:
            key = rec.get("conditionKey")
            text = bytes.fromhex(key.text).decode("ascii", errors="replace") if key is not None and key.text else ""
            parts = text.split("_")
            if len(parts) == 3 and parts[0] == "ItemBoost" and parts[2].isdigit():
                resolved = rec.get("IsResolved")
                ref = int(parts[2]).to_bytes(8, "little").hex().upper()
                empire["boost_conditions"][ref] = resolved is not None and resolved.text == "01"
        break
    # the player's trade routes: stations in file (circuit) order with their cargo slots, and the ship count
    empire["routes"] = {}
    for _path, node in stream(outer_xml, lambda p: p[-1] == "RouteMap"):
        for _key, rec in pairs(node):
            if u32(leaf(rec, "Owner")) != HUMAN_PROFILE:
                continue
            stations = []
            for station in children(rec, "Stations"):
                slots = []
                for info in children(station, "GoodInfos"):
                    amount, index, loading = info.get("Amount"), info.get("Index"), info.get("IsLoading")
                    if not leaf(info, "ProductGUID"):
                        continue  # a cargo slot without a good
                    slots.append(
                        {
                            "product": u32(leaf(info, "ProductGUID")),
                            "amount": u32(amount.text) if amount is not None else None,
                            "load": loading is None or loading.text not in ("00",),
                            "index": u32(index.text) if index is not None else 0,
                        }
                    )
                stations.append({"area": u32(leaf(station, "AreaID")), "owner": u32(leaf(station, "AreaOwner")), "slots": slots})
            ships = rec.get("Ships")
            empire["routes"][u32(leaf(rec, "ID"))] = {
                "name": utf16(leaf(rec, "Name")),
                "ships": len(ships.text) // 16 if ships is not None and ships.text else 0,
                "stations": stations,
                "manual": leaf(rec, "ManuallySaved") not in (None, "", "00"),  # the route entry carries ManuallySaved
            }
        break
    return empire


def read_history(outer_xml: Path) -> dict[int, list[dict[str, Any]]]:
    """The economy statistics' period snapshots per area key (outer XML,
    ``MetaGameManager/EconomyStatisticManager/History/areaHistory``), oldest first: game time in ms (``time``), stock
    per product (``storage``, tons) and generation and consumption per product (``production``, ``consumption``)."""
    history: dict[int, list[dict[str, Any]]] = {}
    for _path, node in stream(outer_xml, lambda p: p[-1] == "History" and len(p) >= 2 and p[-2] == "EconomyStatisticManager"):
        areas = node.get("areaHistory")
        for key, value in pairs(areas) if areas is not None else []:
            snapshots = value.get("Snapshots")
            result = []
            for snapshot in snapshots.kids if snapshots is not None else []:
                created = snapshot.get("CreationTime")
                if created is None or not created.text:
                    continue
                record: dict[str, Any] = {"time": u32(created.text)}
                for kind, tag, convert in (
                    ("storage", "AmountPerProduct", u32),
                    ("production", "GenerationPerProduct", f32),
                    ("consumption", "ConsumptionPerProduct", f32),
                ):
                    values = snapshot.get(tag)
                    record[kind] = {u32(k.text): convert(v.text) for k, v in pairs(values)} if values is not None else {}
                result.append(record)
            if result:
                history[u32(key.text)] = sorted(result, key=lambda r: r["time"])
        break
    return history


# units of the snapshot values (exchange format R28); generation and consumption match the statistics menu's tons per
# minute (checked against the built factories of the sample saves)
HISTORY_UNITS = {"storage": "t", "production": "t/min", "consumption": "t/min"}


def history_series(history: dict[int, list[dict[str, Any]]], islands: dict[int, str]) -> list[dict[str, Any]]:
    """The exchange format's ``history[]`` series of the plan's islands (area key -> island id): one series per island,
    product and kind (storage, production, consumption) over the save's snapshots, game clock, times in ms. A series
    whose values are all zero is left out (nothing stored, made or used in the recorded period); the values are the
    save's, nothing is derived from the plan."""
    series: list[dict[str, Any]] = []
    for key, island in islands.items():
        snapshots = history.get(key) or []
        if not snapshots:
            continue
        times = [s["time"] for s in snapshots]
        steps = {b - a for a, b in pairwise(times)}
        for kind, unit in HISTORY_UNITS.items():
            products = sorted({p for s in snapshots for p in s[kind]})
            for product in products:
                values = [s[kind].get(product, 0) for s in snapshots]
                if not any(values):
                    continue
                if kind != "storage":
                    values = [round(v, 4) for v in values]
                entry: dict[str, Any] = {"island": island, "product": product, "kind": kind, "clock": "game", "unit": unit}
                if len(steps) <= 1:
                    entry |= {"start": times[0], "step": next(iter(steps), 0), "values": values}
                else:
                    entry["points"] = [{"t": t, "v": v} for t, v in zip(times, values, strict=True)]
                series.append(entry)
    return series


def read_session(xml_path: Path, others: Collection[int] = ()) -> list[dict[str, Any]]:
    """Player areas of one session: fertilities, name hash/text, patron, devotion, building counts, residents, sockets.
    Areas of the participants in ``others`` (governors) follow with their owner and building counts only."""
    human: dict[int, dict[str, Any]] = {}
    foreign: dict[int, dict[str, Any]] = {}
    items: dict[str, dict[str, Any]] = {}

    def want(path: list[str]) -> bool:
        if path[-1] == "AreaInfo" and len(path) == 3:
            return True
        if path[-1] == "ItemMap" and len(path) == 4:
            return True
        if (
            len(path) == 5
            and path[-2].startswith("AreaManager_")
            and path[-1]
            in ("AreaObjectManager", "AreaReligionManager", "AreaEffectManager", "AreaStreetManager", "AreaResidenceConsumptionManager")
        ):
            key = int(path[-2].split("_")[1])
            return key in human or (key in foreign and path[-1] == "AreaObjectManager")
        return False

    for path, node in stream(xml_path, want):
        if node.tag == "AreaInfo":
            for key, value in pairs(node):
                owner = value.get("OwnerProfile")
                if owner is not None and u32(owner.text) in others:
                    name_guid = value.get("CityNameGuid")
                    foreign[u32(key.text)] = {
                        "key": u32(key.text),
                        "owner": u32(owner.text),
                        "counts": {},
                        "cityNameGuid": int.from_bytes(bytes.fromhex(name_guid.text), "little", signed=True)
                        if name_guid is not None and name_guid.text
                        else None,
                    }
                if owner is None or u32(owner.text) != HUMAN_PROFILE:
                    continue
                fert = value.get("Fertility")
                lode = value.find("LimitedLodeComponent/LimitedLodeFertilities")
                guid = value.get("CityNameGuid")
                custom = value.get("CityName")  # a name typed by the player (Anno 1800 style), if the save has one
                history = value.find("PassiveTrade/History/TradeRouteEntries")
                visits: dict[int, list[int]] = {}  # route id -> game times of the ships' visits at this island
                recorded: list[dict[str, Any]] = []  # every visit: trader, ship type, time, net goods (+ unloaded)
                for route_key, entries in pairs(history) if history is not None else []:
                    visits[u32(route_key.text)] = sorted(
                        {u32(leaf(e, "ExecutionTime")) for e in entries.kids if e.get("ExecutionTime") is not None}
                    )
                    for entry in entries.kids:
                        time, trader, ship = entry.get("ExecutionTime"), entry.get("Trader"), entry.get("TraderShip")
                        traded = entry.get("TradedGoods")
                        goods: dict[int, int] = {}
                        for good in traded.kids if traded is not None else []:
                            product, amount = good.get("GoodGuid"), good.get("GoodAmount")
                            if product is not None and amount is not None and amount.text and i32(amount.text[:8]):
                                goods[u32(product.text)] = goods.get(u32(product.text), 0) + i32(amount.text[:8])
                        recorded.append(
                            {
                                "route": u32(route_key.text),
                                "trader": u32(trader.text) if trader is not None and trader.text else None,
                                "ship": u32(ship.text) if ship is not None and ship.text else None,
                                "time": u32(time.text) if time is not None and time.text else None,
                                "goods": goods,
                            }
                        )
                # the stock an island keeps of a good: loading stops take only what is above it (shared by all routes)
                minimum = value.find("PassiveTrade/MinimumStock")
                minimum_stock = {u32(p.text): u32(v.text) for p, v in pairs(minimum) if u32(v.text)} if minimum is not None else {}
                human[u32(key.text)] = {
                    "owner": HUMAN_PROFILE,
                    "visits": visits,
                    "recorded": recorded,
                    "minimum_stock": minimum_stock,
                    "key": u32(key.text),
                    "fertilities": sorted(u32(c.text) for c in fert.kids) if fert is not None else [],
                    "lode": sorted(u32(c.text) for c in lode.kids) if lode is not None else [],
                    "cityNameGuid": int.from_bytes(bytes.fromhex(guid.text), "little", signed=True)
                    if guid is not None and guid.text
                    else None,
                    "cityName": utf16(custom.text) if custom is not None and custom.text else None,
                }
        elif node.tag == "ItemMap":
            for key, value in pairs(node):
                guid, boosted = value.get("GUID"), value.get("IsBoosted")
                items[key.text] = {
                    "guid": u32(guid.text) if guid is not None else None,
                    "boosted": bool(boosted is not None and boosted.text == "01"),
                }
        elif node.tag == "AreaReligionManager":
            area = human[int(path[-1].split("_")[1])]
            patron, devotion = node.get("PatronGuid"), node.get("Devotion")
            area["patron"] = u32(patron.text) if patron is not None and patron.text else None
            area["devotion"] = u32(devotion.text) if devotion is not None and devotion.text else 0
        elif node.tag == "AreaResidenceConsumptionManager":
            area = human[int(path[-1].split("_")[1])]
            product_data = node.get("ProductData")
            area["paused"] = []  # (product, population level) pairs the player stopped supplying
            for key, value in pairs(product_data) if product_data is not None else []:
                info = value.get("PopulationPauseInfo")
                for level, flag in pairs(info) if info is not None else []:
                    if flag.text not in (None, "", "00"):
                        area["paused"].append((u32(key.text), u32(level.text)))
        elif node.tag == "AreaStreetManager":
            area = human[int(path[-1].split("_")[1])]
            edges = node.find("Graph/Edges")
            area["roads"] = []
            for rec in edges.kids if edges is not None else []:
                guid, edge = rec.get("guid"), rec.get("Edge")
                low, high = (edge.get("PosMin"), edge.get("PosMax")) if edge is not None else (None, None)
                if guid is not None and low is not None and high is not None and len(low.text or "") == 16 and len(high.text or "") == 16:
                    area["roads"].append((u32(guid.text), u32(low.text[:8]), u32(low.text[8:]), u32(high.text[:8]), u32(high.text[8:])))
        elif node.tag == "AreaEffectManager":
            area = human[int(path[-1].split("_")[1])]
            effects = node.get("Effects")
            area["effects"] = []
            # range bonus per building type, in percent (the pair holds 0 and the percent)
            buffs = node.get("RadiusEffectRangeBuffs")
            area["range_buffs"] = {
                u32(building.text): u32(value.kids[-1].text)
                for building, value in (pairs(buffs) if buffs is not None else [])
                if value.kids and u32(value.kids[-1].text)
            }
            for rec in effects.kids if effects is not None else []:
                if not leaf(rec, "Guid"):
                    continue
                scope, source, distance, owner = (
                    rec.find("Scope/value/id"),
                    rec.find("Source/ObjectID"),
                    rec.get("Distance"),
                    rec.get("ModuleOwner"),
                )
                area["effects"].append(
                    {
                        "guid": u32(leaf(rec, "Guid")),
                        "scope": u32(scope.text) if scope is not None else None,
                        "source": source.text if source is not None else None,
                        "distance": u32(distance.text) if distance is not None and distance.text else None,
                        "owner": owner.text if owner is not None else None,
                    }
                )
        elif node.tag == "AreaObjectManager":
            key = int(path[-1].split("_")[1])
            objects = node.find("GameObject/objects")
            counts: dict[int, int] = {}
            if key in foreign:
                for obj in objects.kids if objects is not None else []:
                    guid, owner = obj.get("guid"), obj.get("OwnerProfile")
                    if guid is not None and (owner is None or u32(owner.text) == foreign[key]["owner"]):
                        counts[u32(guid.text)] = counts.get(u32(guid.text), 0) + 1
                foreign[key]["counts"] = counts
                continue
            area = human[key]
            sockets: list[dict[str, Any]] = []
            placed: list[dict[str, Any]] = []
            for obj in objects.kids if objects is not None else []:
                guid = obj.get("guid")
                owner = obj.get("OwnerProfile")
                if guid is None or (owner is not None and u32(owner.text) != HUMAN_PROFILE):
                    continue
                building = u32(guid.text)
                counts[building] = counts.get(building, 0) + 1
                position, ident = obj.get("Position"), obj.get("ID")
                if position is not None and position.text and len(position.text) == 24 and ident is not None:
                    aqueduct = obj.find("AqueductConsumer/DistributorsInRange")
                    angle = obj.get("Direction")
                    placed.append(
                        {
                            "id": ident.text,
                            "building": building,
                            "x": f32(position.text[:8]),
                            "z": f32(position.text[16:]),
                            "angle": f32(angle.text) if angle is not None and angle.text else 0.0,
                            "water": len(aqueduct.kids) if aqueduct is not None else 0,
                        }
                    )
                    residents = obj.find("Residence7/ResidentCount")
                    if residents is not None and residents.text:
                        placed[-1]["residents"] = f32(residents.text)
                    # the workforce of the people living in a non-residence (inhabitants x the tier's workforce
                    # factor): Population from public buildings, area effects and items in range
                    workforce = obj.find("AttributeProvider/LastRegisteredWorkforceAmount")
                    if workforce is not None and workforce.text:
                        placed[-1]["workforce"] = f32(workforce.text)
                socket_items = obj.find("ItemContainer/SocketContainer/SocketItems")
                enabled = obj.find("ItemContainer/SocketContainer/CurrentlyEnabledItemSocketCount")
                if socket_items is not None and socket_items.kids:
                    sockets.append(
                        {
                            "building": building,
                            "enabled": u32(enabled.text) if enabled is not None and enabled.text else None,
                            "id": ident.text if ident is not None else None,
                            "items": [
                                {
                                    "item": u32(leaf(s, "GUID")),
                                    "ref": leaf(s.get("ItemReference"), "ID"),
                                }
                                for s in socket_items.kids
                                if s.get("GUID") is not None
                            ],
                        }
                    )
            area["counts"] = counts
            area["sockets"] = sockets
            area["placed"] = placed
    result = list(human.values())
    for area in result:
        area["itemMap"] = items
    return result + list(foreign.values())


def read_session_extra(xml_path: Path) -> dict[str, Any]:
    """Session-wide data: the map template (file, elements), the ships on trade routes and the session's effects per
    participant (the volcano's eruption effects, whose scaling factor is the Volcanic Soil level)."""
    result: dict[str, Any] = {"map_file": "", "elements": [], "ships": [], "session_effects": [], "file_version": None}
    with open(xml_path, encoding="utf-8", errors="replace") as handle:
        head = "".join(handle.readline() for _ in range(3))
    version = re.search(r"<SessionFileVersion>([0-9A-Fa-f]+)</SessionFileVersion>", head)
    result["file_version"] = u32(version.group(1)) if version else None

    def want(path: list[str]) -> bool:
        if path[-1] in ("MapTemplate", "SessionEffectManager") and len(path) == 3:
            return True
        return len(path) == 8 and path[-5].startswith("AreaManager_") and path[-3] == "GameObject" and path[-1] == "None"

    for path, node in stream(xml_path, want):
        if node.tag == "MapTemplate":
            name = node.get("Filename")
            result["map_file"] = utf16(name.text) if name is not None and name.text else ""
            for element in node.all("TemplateElement"):
                inner = element.get("Element")
                position, map_path = (inner.get("Position"), inner.get("MapFilePath")) if inner is not None else (None, None)
                if position is None or not position.text:
                    result["elements"].append(None)
                    continue
                stem = (
                    utf16(map_path.text).replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
                    if map_path is not None and map_path.text
                    else ""
                )
                result["elements"].append({"x": i32(position.text[:8]), "z": i32(position.text[8:]), "stem": stem})
            continue
        if node.tag == "SessionEffectManager":
            effects = node.get("Effects")
            for rec in effects.kids if effects is not None else []:
                guid, scale, target = rec.get("Guid"), rec.get("ScalingFactor"), rec.get("TargetParticipant")
                if guid is not None and target is not None:
                    result["session_effects"].append(
                        {
                            "guid": u32(guid.text),
                            "scale": f32(scale.text) if scale is not None and scale.text else 1.0,
                            "participant": u32(target.text),
                        }
                    )
            continue
        vehicle = node.get("PropertyTradeRouteVehicle")
        if vehicle is None or vehicle.get("TradeRouteID") is None:
            continue
        modules = node.find("ShipModuleOwner/InstalledShipModules")
        sockets = node.find("ItemContainer/SocketContainer/SocketItems")
        owner = node.get("OwnerProfile")
        result["ships"].append(
            {
                "type": u32(leaf(node, "guid")),
                "route": u32(leaf(vehicle, "TradeRouteID")),
                "owner": u32(owner.text) if owner is not None else HUMAN_PROFILE,
                "modules": [u32(leaf(m, "ShipModuleGuid")) for m in modules.kids if m.get("ShipModuleGuid") is not None]
                if modules is not None
                else [],
                "items": [
                    {
                        "item": u32(leaf(s, "GUID")),
                        "ref": leaf(s.get("ItemReference"), "ID"),
                    }
                    for s in sockets.kids
                    if s.get("GUID") is not None
                ]
                if sockets is not None
                else [],
            }
        )
    return result


def load_texts(texts_xml: Path) -> dict[int, str]:
    """LineId (signed 64 bit) -> text from the game's texts_<language>.xml."""
    content = texts_xml.read_text(encoding="utf-8", errors="replace")
    return {int(a): b.strip() for a, b in re.findall(r"<LineId>(-?\d+)</LineId>\s*<Text>([^<]*)</Text>", content)}


# --------------------------------------------------------------------------- production effects and modules

SCOPE_MODULE_OWNER = 1  # AreaEffectManager scope id: effect is attached to ModuleOwner
SCOPE_RADIUS = 2  # AreaEffectManager scope id of circle effects
SCOPE_STREET = 6  # AreaEffectManager scope id of street-distance effects
# FactorySettings.shares key of a decision kind
SHARE_KEYS: dict[str, Callable[[int], str]] = {
    "item": lambda guid: f"item:{guid}",
    "effect": lambda guid: f"effect:{guid}",
    "building_effect": lambda guid: f"building:{guid}",
    "module": lambda _: "silo",
    "aqueduct": lambda _: "aqueduct",
}
NEAR_TIE = 0.1  # decisions within 10 % of the total (at least one building) of an exact half are reported as near ties
STREET_TOUCH = 1.0  # a road tile (centre) touches a building when it is within this distance of the footprint (adjacent tiles: 0.5)


class StreetNet:
    """Road network of one area: unit tiles along the save's street edges.

    Edge positions are in half tiles. Mode "euclid" (default) measures the walked distance in tiles, a diagonal step
    is 1.414, and starts at 0 on the source's road tiles. Mode "layout" is the layout tool's model: every step is one
    hop, diagonals included, and the first tile already costs. Both use 1/1.5 per unit on paved and marble roads
    (ROAD_STREET_DISTANCE_MULTIPLIER).
    """

    def __init__(self, area: dict[str, Any], data: Any, mode: str = "euclid"):
        self.euclid = mode == "euclid"
        self.cost: dict[tuple[int, int], float] = {}
        self.link: dict[tuple[int, int], set[tuple[int, int]]] = {}
        for guid, x1, z1, x2, z2 in area.get("roads", []):
            name = str((data.buildings.get(guid) or {}).get("name") or "")
            step = 1.0 / 1.5 if ("Paved" in name or "Marble" in name) else 1.0
            count = max(abs(x2 - x1), abs(z2 - z1)) // 2
            previous = None
            for i in range(count + 1 if count else 0):
                point = (round(x1 + (x2 - x1) * i / count), round(z1 + (z2 - z1) * i / count))
                self.cost[point] = min(self.cost.get(point, step), step)
                if previous is not None and previous != point:
                    self.link.setdefault(previous, set()).add(point)
                    self.link.setdefault(point, set()).add(previous)
                previous = point
        self.cells: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for point in self.cost:
            self.cells.setdefault((point[0] // 32, point[1] // 32), []).append(point)

    def touching(self, building: dict, width: float, height: float) -> set[tuple[int, int]]:
        """Road tiles touching the oriented footprint of a building."""
        reach = math.hypot(width, height) / 2 + 2
        cos, sin = math.cos(building["angle"]), math.sin(building["angle"])
        found: set[tuple[int, int]] = set()
        for cx in range(int((building["x"] - reach) * 2) // 32, int((building["x"] + reach) * 2) // 32 + 1):
            for cz in range(int((building["z"] - reach) * 2) // 32, int((building["z"] + reach) * 2) // 32 + 1):
                for point in self.cells.get((cx, cz), ()):
                    dx, dz = point[0] / 2 - building["x"], point[1] / 2 - building["z"]
                    lx, lz = dx * cos + dz * sin, -dx * sin + dz * cos
                    if math.hypot(max(abs(lx) - width / 2, 0.0), max(abs(lz) - height / 2, 0.0)) <= STREET_TOUCH:
                        found.add(point)
        return found

    def reach(self, start: set[tuple[int, int]], budget: float) -> set[tuple[int, int]]:
        """Road tiles reachable within the budget (weighted shortest path, the layout tool's _street_distance_bfs)."""
        best: dict[tuple[int, int], float] = {}
        heap: list[tuple[float, tuple[int, int]]] = []
        for point in start:
            first = 0.0 if self.euclid else self.cost[point]
            if first <= budget:
                best[point] = first
                heapq.heappush(heap, (first, point))
        while heap:
            spent, point = heapq.heappop(heap)
            if spent > best.get(point, math.inf):
                continue
            for other in self.link.get(point, ()):
                length = math.hypot(other[0] - point[0], other[1] - point[1]) / 2 if self.euclid else 1.0
                total = spent + length * self.cost[other]
                if total <= budget and total < best.get(other, math.inf):
                    best[other] = total
                    heapq.heappush(heap, (total, other))
        return set(best)


def derive_production(
    area: dict[str, Any], data: Any, item_boosted: Callable[[str | None], bool], street_mode: str = "euclid"
) -> tuple[dict[int, Any], list[dict], list[str]]:
    """Derive type-level planner settings from per-instance savegame data.

    Range effects and module attachments are separate sources. Range effects are measured geometrically; module-owner
    records identify the exact production-building instances carrying an attached module. The planner stores one setting
    per factory type with the share of its buildings reached (``FactorySettings.shares``): whatever reaches at least one
    building is applied with that share. The report lists the module attachments' instance ids. Returns (settings per
    factory GUID, decisions, notes).
    """
    from paxplanner.model.project import FactorySettings, ItemSlot

    placed = area.get("placed", [])
    by_id = {p["id"]: p for p in placed}
    types: dict[int, list[dict]] = {}
    for p in placed:
        if p["building"] in data.factories:
            types.setdefault(p["building"], []).append(p)
    effects = area.get("effects", [])
    radius_of: dict[str, int] = {}
    street_of: dict[str, int] = {}
    for rec in effects:
        if rec["source"] and rec["distance"] and rec["scope"] == SCOPE_RADIUS:
            radius_of[rec["source"]] = max(radius_of.get(rec["source"], 0), rec["distance"])
        elif rec["source"] and rec["distance"] and rec["scope"] == SCOPE_STREET:
            street_of[rec["source"]] = max(street_of.get(rec["source"], 0), rec["distance"])

    settings: dict[int, Any] = {}
    decisions: list[dict] = []
    notes: list[str] = []
    network: list[StreetNet] = []
    touch_cache: dict[str, set[tuple[int, int]]] = {}
    reach_cache: dict[tuple[str, float], set[tuple[int, int]]] = {}

    def in_range(source: dict, radius: float, factory: int) -> set[str]:
        limit = radius * radius
        return {p["id"] for p in types.get(factory, []) if (p["x"] - source["x"]) ** 2 + (p["z"] - source["z"]) ** 2 <= limit}

    def footprint(guid: int) -> tuple[float, float] | None:
        factory = data.factories.get(guid)
        dims = data.buildings.get(guid) or (factory.raw if factory else {})
        return (dims["width"], dims["height"]) if dims.get("width") and dims.get("height") else None

    def in_street(source: dict, budget: float, factory: int) -> set[str]:
        if not network:
            network.append(StreetNet(area, data, street_mode))
        net = network[0]

        def tiles_of(obj: dict) -> set[tuple[int, int]]:
            if obj["id"] not in touch_cache:
                dims = footprint(obj["building"])
                touch_cache[obj["id"]] = net.touching(obj, *dims) if dims else set()
            return touch_cache[obj["id"]]

        if footprint(factory) is None or footprint(source["building"]) is None:
            note = f"building {factory}: footprint unknown, street reach replaced by the circle of the same distance"
            if note not in notes:
                notes.append(note)
            return in_range(source, budget, factory)

        if (source["id"], budget) not in reach_cache:
            reach_cache[(source["id"], budget)] = net.reach(tiles_of(source), budget)
        reached = reach_cache[(source["id"], budget)]
        return {p["id"] for p in types.get(factory, []) if tiles_of(p) & reached}

    def decide(
        factory: int,
        kind: str,
        ident: int,
        affected: set[str],
        apply: Callable[[Any], None],
        circle: set[str] | None = None,
        method: str | None = None,
        instance_ids: set[str] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> None:
        total = len(types[factory])
        applied = len(affected) > 0
        decision = {
            "factory": factory,
            "kind": kind,
            "id": ident,
            "affected": len(affected),
            "total": total,
            "applied": applied,
            "near_tie": total >= 2 and abs(len(affected) - total / 2) <= max(1.0, NEAR_TIE * total),
        }
        if method is not None:
            decision["method"] = method
        if instance_ids is not None:
            decision["affected_instances"] = sorted(instance_ids)
            decision["attachments"] = attachments or []
            decision["projection"] = "factory_type_majority"
        if circle is not None:
            decision.update({"method": "street", "circle_affected": len(circle), "circle_applied": len(circle) * 2 > total})
        decision["share"] = round(100.0 * len(affected) / total, 1) if total else 0.0
        decisions.append(decision)
        if applied:
            target = settings.setdefault(factory, FactorySettings())
            apply(target)
            key = SHARE_KEYS[kind](ident)
            if decision["share"] < 100.0:
                target.shares[key] = decision["share"]

    # (1) items in villas, officia and other buildings with sockets, by circle
    item_hits: dict[tuple[int, int, bool], set[str]] = {}
    item_circle: dict[tuple[int, int, bool], set[str]] = {}
    for socket in area["sockets"]:
        holder = by_id.get(socket["id"])
        building = data.buildings.get(socket["building"]) or {}
        radius = radius_of.get(socket["id"]) or building.get("effectRadius")
        for entry in socket["items"]:
            rec = data.items.get(entry["item"])
            effect = (rec or {}).get("effect") or {}
            targets = set(effect.get("targets") or []) & set(types)
            if not rec or not effect.get("buffs") or not targets or holder is None:
                continue
            boosted = item_boosted(entry["ref"])
            if effect.get("scope") == "StreetDistance":
                budget = street_of.get(socket["id"]) or (building.get("radius") or {}).get("value")
                if not budget:
                    notes.append(f"item {entry['item']} in building {socket['building']}: street scope without a distance, not computed")
                    continue
                for factory in targets:
                    key = (factory, entry["item"], boosted)
                    item_hits.setdefault(key, set()).update(in_street(holder, budget, factory))
                    item_circle.setdefault(key, set()).update(in_range(holder, budget, factory))
            elif effect.get("scope") == "Radius" and radius:
                for factory in targets:
                    item_hits.setdefault((factory, entry["item"], boosted), set()).update(in_range(holder, radius, factory))
            else:
                notes.append(
                    f"item {entry['item']} in building {socket['building']}: scope {effect.get('scope')} / radius {radius}, not computed"
                )
    for (factory, item, boosted), hits in item_hits.items():
        decide(
            factory,
            "item",
            item,
            hits,
            lambda s, i=item, b=boosted: s.items.append(ItemSlot(i, b)),
            item_circle.get((factory, item, boosted)),
        )

    # (2) radius effects of buildings: granaries (building_effects) and Hippodrome splendour (effects)
    effect_hits: dict[tuple[int, int], set[str]] = {}
    effect_circle: dict[tuple[int, int], set[str]] = {}
    for rec in effects:
        if rec["scope"] == SCOPE_MODULE_OWNER:
            continue  # attached modules are handled from ModuleOwner below, not as radius effects
        known = rec["guid"] in data.building_boosts or rec["guid"] in data.area_boosts
        source = by_id.get(rec["source"]) if rec["source"] else None
        if not known or source is None:
            continue
        if rec["scope"] not in (SCOPE_RADIUS, SCOPE_STREET) or not rec["distance"]:
            notes.append(f"effect {rec['guid']} from building {source['building']}: scope {rec['scope']}, not computed")
            continue
        for factory in set(data.effects[rec["guid"]]["targets"]) & set(types):
            key = (factory, rec["guid"])
            if rec["scope"] == SCOPE_RADIUS:
                effect_hits.setdefault(key, set()).update(in_range(source, rec["distance"], factory))
            else:
                effect_hits.setdefault(key, set()).update(in_street(source, rec["distance"], factory))
                effect_circle.setdefault(key, set()).update(in_range(source, rec["distance"], factory))
    for (factory, guid), hits in effect_hits.items():
        if guid in data.building_boosts:
            decide(
                factory, "building_effect", guid, hits, lambda s, g=guid: s.building_effects.append(g), effect_circle.get((factory, guid))
            )
        else:
            decide(factory, "effect", guid, hits, lambda s, g=guid: s.effects.append(g), effect_circle.get((factory, guid)))

    # (3) attached production modules: scope 1 records the owning farm instance in ModuleOwner.
    # Asset metadata links each farm type to the only valid additionalModule GUID and its functional buff.
    module_data_by_guid = {m["guid"]: m for m in data.silo_modules}
    owners: dict[int, set[str]] = {}
    attachments: dict[int, list[dict[str, Any]]] = {}
    for rec in effects:
        if rec["scope"] != SCOPE_MODULE_OWNER:
            continue
        source = by_id.get(rec["source"]) if rec["source"] else None
        owner = by_id.get(rec["owner"]) if rec["owner"] else None
        if source is None or owner is None or source["building"] not in module_data_by_guid or owner["building"] not in types:
            continue
        expected_module = data.factories[owner["building"]].raw.get("additionalModule")
        module_data = module_data_by_guid[source["building"]]
        if expected_module != source["building"]:
            notes.append(f"module {source['building']} owner {owner['id']}: does not match factory additionalModule {expected_module}")
            continue
        # the record names the module's effect (Effect Silo Roman 77958), the module data its buffs (77960)
        buffs = set((data.effects.get(rec["guid"]) or {}).get("buffs") or []) | {rec["guid"]}
        if module_data is None or not buffs & set(module_data.get("functionalBuffs", [])):
            notes.append(f"module {source['building']} owner {owner['id']}: effect {rec['guid']} is not a configured functional buff")
            continue
        owners.setdefault(owner["building"], set()).add(owner["id"])
        attachments.setdefault(owner["building"], []).append(
            {"instance": owner["id"], "module": source["building"], "module_instance": source["id"]}
        )
    for factory in types:
        module = data.factories[factory].raw.get("additionalModule")
        if module:
            attached = owners.get(factory, set())
            decide(
                factory,
                "module",
                module,
                attached,
                lambda s: setattr(s, "silo", True),
                method="attached",
                instance_ids=attached,
                attachments=attachments.get(factory, []),
            )

    # (4) water: buildings with a distributor (aqueduct / irrigation) in range, for types with an optional water buff
    for factory, instances in types.items():
        if data.factories[factory].raw.get("aqueduct"):
            decide(factory, "aqueduct", 0, {p["id"] for p in instances if p["water"] > 0}, lambda s: setattr(s, "aqueduct", True))
    return settings, decisions, notes


# --------------------------------------------------------------------------- effects reaching residences


def derive_residences(
    area: dict[str, Any], data: Any, street_mode: str = "euclid"
) -> tuple[dict[int, dict[int, float]], dict[int, dict[int, float]], float | None, dict[int, dict[int, float]]]:
    """Share (%) of each tier's residences in range of what reaches residences, measured like the production buildings'
    effects (circle / street distance from the save's AreaEffectManager records):

    - radius effects of buildings (production buildings, shrines, institutions, the radius effects items give their
      building) -> ``residence_effects`` {level: {effect: %}}
    - public buildings (market, tavern, ...) -> ``public_coverages`` {level: {public building: %}}
    - villas and officia holding items for residences -> ``villa_coverage`` (% of all residences; None: no such items)
      and per item the share of each tier's residences in the radius of its villa / officium -> ``item_coverage``
      {item: {level: %}}
    """
    placed = area.get("placed", [])
    by_id = {p["id"]: p for p in placed}
    homes: dict[int, list[dict]] = {}
    for p in placed:
        level = (data.residences.get(p["building"]) or {}).get("populationLevel")
        if level is not None:
            homes.setdefault(level, []).append(p)
    if not homes:
        return {}, {}, None, {}
    every_home = [p for objs in homes.values() for p in objs]
    public_dims = {s["guid"]: s for s in data.infrastructure.get("publicServices", [])}
    network: list[StreetNet] = []
    touch: dict[str, set[tuple[int, int]]] = {}
    reach: dict[tuple[str, int, int], set[str]] = {}

    def dims(guid: int) -> tuple[float, float] | None:
        factory = data.factories.get(guid)
        rec = data.buildings.get(guid) or public_dims.get(guid) or (factory.raw if factory else {})
        return (rec["width"], rec["height"]) if rec.get("width") and rec.get("height") else None

    def circle(source: dict, radius: float) -> set[str]:
        limit = radius * radius
        return {p["id"] for p in every_home if (p["x"] - source["x"]) ** 2 + (p["z"] - source["z"]) ** 2 <= limit}

    def tiles(obj: dict) -> set[tuple[int, int]]:
        if obj["id"] not in touch:
            size = dims(obj["building"])
            touch[obj["id"]] = network[0].touching(obj, *size) if size else set()
        return touch[obj["id"]]

    def reached(source: dict, scope: int, distance: int) -> set[str]:
        key = (source["id"], scope, distance)
        if key not in reach:
            if scope == SCOPE_STREET and dims(source["building"]) is not None:
                if not network:
                    network.append(StreetNet(area, data, street_mode))
                roads = network[0].reach(tiles(source), distance)
                reach[key] = {p["id"] for p in every_home if tiles(p) & roads}
            else:
                reach[key] = circle(source, distance)
        return reach[key]

    residence_types = set(data.residences)
    public_buildings = set(public_dims)
    effect_hits: dict[int, set[str]] = {}
    public_hits: dict[int, set[str]] = {}
    radius_of: dict[str, int] = {}
    for rec in area.get("effects", []):
        source = by_id.get(rec["source"]) if rec["source"] else None
        if source is None or rec["scope"] not in (SCOPE_RADIUS, SCOPE_STREET) or not rec["distance"]:
            continue
        if rec["scope"] == SCOPE_RADIUS:
            radius_of[rec["source"]] = max(radius_of.get(rec["source"], 0), rec["distance"])
        effect = data.effects.get(rec["guid"]) or {}
        targets = set(effect.get("targets") or []) & residence_types
        if not targets:
            continue
        hits = {i for i in reached(source, rec["scope"], rec["distance"]) if by_id[i]["building"] in targets}
        if rec["guid"] in data.residence_area_effects:
            effect_hits.setdefault(rec["guid"], set()).update(hits)
        elif source["building"] in public_buildings:
            public_hits.setdefault(source["building"], set()).update(hits)

    def shares(hits_of: dict[int, set[str]], every: Callable[[int], set[int]] = lambda _: set()) -> dict[int, dict[int, float]]:
        """{level: {guid: %}}; ``every(level)`` names guids to list also at 0 % (else the plan's default share applies)."""
        result: dict[int, dict[int, float]] = {}
        for level, objs in homes.items():
            for guid in set(hits_of) | every(level):
                count = sum(1 for p in objs if p["id"] in hits_of.get(guid, ()))
                if count or guid in every(level):
                    result.setdefault(level, {})[guid] = round(100.0 * count / len(objs), 1)
        return result

    def serving(level: int) -> set[int]:
        """The public buildings of a tier's needs."""
        residence = data.residence_by_level.get(level) or {}
        needs = {entry["need"] for entry in residence.get("needs", [])}
        return {guid for guid, service in public_dims.items() if needs & set(service.get("providedNeeds") or [])}

    # villas and officia with items for residences: the residences in the radius of any of them
    villa_hits: set[str] = set()
    item_hits: dict[int, set[str]] = {}
    holders = 0
    for socket in area.get("sockets", []):
        holder = by_id.get(socket["id"]) if socket.get("id") else None
        building = data.buildings.get(socket["building"]) or {}
        if holder is None or building.get("template") not in VILLA_TEMPLATES:
            continue
        radius = radius_of.get(socket["id"]) or building.get("effectRadius")
        counted = False
        for entry in socket["items"]:
            rec = data.items.get(entry["item"]) or {}
            if rec.get("allocation") != "Villa" or not residence_types & set((rec.get("effect") or {}).get("targets") or []):
                continue
            if radius:
                hits = circle(holder, radius)
                item_hits.setdefault(entry["item"], set()).update(hits)
                villa_hits |= hits
                counted = True
        holders += counted
    villa = round(100.0 * len(villa_hits) / len(every_home), 1) if holders else None
    item_coverage = {
        item: {level: round(100.0 * sum(1 for p in objs if p["id"] in hits) / len(objs), 1) for level, objs in homes.items()}
        for item, hits in item_hits.items()
    }
    return shares(effect_hits), shares(public_hits, serving), villa, item_coverage


def derive_inhabitants(area: dict[str, Any], data: Any) -> tuple[dict[int, float], dict[int, float]]:
    """People living in the island's non-residences as the game registered them (``AttributeProvider``: their workforce
    / the tier's workforce factor): per production building type the inhabitants per building (all of its buildings,
    also those without anyone), per tier those of the other buildings (warehouses, institutions, public buildings)."""
    per_type: dict[int, list[float]] = {}
    others: dict[int, float] = {}
    if not any("workforce" in obj for obj in area.get("placed", [])):
        return {}, {}  # a save without the registered inhabitants: the plan estimates them
    for obj in area.get("placed", []):
        guid = obj["building"]
        if guid in data.residences:
            continue
        factory = data.factories.get(guid)
        tier = factory.raw.get("populationLevel") if factory is not None else (data.buildings.get(guid) or {}).get("populationLevel")
        level = data.levels.get(tier) if tier is not None else None
        if level is None:
            continue
        factor = level.get("populationToWorkforceFactor") or 0.0
        inhabitants = obj.get("workforce", 0.0) / factor if factor else 0.0
        if factory is not None:
            per_type.setdefault(guid, []).append(inhabitants)
        elif inhabitants and tier is not None:
            others[int(tier)] = others.get(int(tier), 0.0) + inhabitants
    building = {guid: round(sum(values) / len(values), 3) for guid, values in per_type.items()}
    return building, {tier: round(value, 1) for tier, value in others.items()}


def derive_heroic_effects(area: dict[str, Any], data: Any, residence_items: list[Any], factories: dict[int, Any]) -> list[int]:
    """Island-wide (heroic) effects of items in villas and officia the plan holds nowhere else: items for other
    buildings, e.g. Specialist Mythic 13 for the Grammaticus, whose heroic effect makes Grammatici and Libraries give
    their residences a radius effect. Items placed for residences or production buildings bring theirs already."""
    placed = {slot.item for slot in residence_items} | {slot.item for s in factories.values() for slot in s.items}
    effects: list[int] = []
    for socket in area.get("sockets", []):
        if (data.buildings.get(socket["building"]) or {}).get("template") not in VILLA_TEMPLATES:
            continue
        for entry in socket["items"]:
            heroic = ((data.items.get(entry["item"]) or {}).get("heroicEffect") or {}).get("guid")
            if heroic and entry["item"] not in placed and heroic in data.effects and heroic not in effects:
                effects.append(heroic)
    return effects


# --------------------------------------------------------------------------- exchange format measurements


def map_position(extra: dict[str, Any], key: int, data: Any) -> dict[str, Any]:
    """The game keys of an island's ``position`` (spec, Maps): the session's map template file and its asset, the
    island's 1-based element in the template (the island id of the area key) and the element's coordinates."""
    position: dict[str, Any] = {}
    map_file = str(extra.get("map_file") or "").replace("\\", "/")
    if map_file:
        position["mapFile"] = map_file
        asset = data.map_template_files.get(map_file.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower())
        if asset is not None:
            position["mapAsset"] = asset
    elements = extra.get("elements", [])
    island_id = (key >> 6) & 127
    element = elements[island_id - 1] if 0 < island_id <= len(elements) else None
    if element is not None:
        position.update({"element": island_id, "x": element["x"], "z": element["z"]})
    return position


def exchange_record(
    area: dict[str, Any],
    data: Any,
    decisions: list[dict],
    stem: str,
    factories: dict[int, Any],
    position: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What the save measures beyond the plan, as an exchange island record (``IslandPlan.ext``): resident counts
    per level (informational), item holders with position and slots (R25), module attachments per owner instance
    (R55), the range effects on production buildings with their share (R26) and the map file of the island (R31).
    An exchange export writes them; the planner's own values come from the plan."""
    from dataclasses import asdict

    record: dict[str, Any] = {}
    population: dict[str, float] = {}
    for obj in area.get("placed", []):
        level = (data.residences.get(obj["building"]) or {}).get("populationLevel")
        if level is not None and "residents" in obj:
            population[str(level)] = round(population.get(str(level), 0.0) + obj["residents"], 2)
    if population:
        record["population"] = population
    by_id = {p["id"]: p for p in area.get("placed", [])}
    conditions = area.get("boost_conditions") or {}

    seen: set[Any] = set()  # an item instance is in one place of the file only (R56)

    def item_records(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # item instance ids exceed 2^53: written as decimal strings then (the schema takes integers and strings)
        items = []
        for slot, entry in enumerate(entries):
            item: dict[str, Any] = {"item": entry["item"], "slot": slot}
            instance = savegame_id(entry.get("ref"))
            if instance is not None and instance != entry.get("ref") and instance not in seen:  # (no FileDB id: none)
                item["instance"] = instance
                seen.add(instance)
            mapped = area.get("itemMap", {}).get(entry["ref"])
            if mapped is not None:
                item["boosted"] = bool(mapped.get("boosted"))
            if entry.get("ref") in conditions:
                item["boostConditionMet"] = conditions[entry["ref"]]
            items.append(item)
        return items

    holders = []
    for socket in area.get("sockets", []):
        obj = by_id.get(socket.get("id"))
        holder: dict[str, Any] = {
            "guid": socket["building"],
            "instance": savegame_id(socket.get("id")),
            "items": item_records(socket["items"]),
        }
        if obj is not None:
            holder["position"] = {"x": obj["x"], "z": obj["z"]}
            if obj.get("angle"):
                holder["rotation"] = obj["angle"]
        if socket.get("enabled") is not None:
            holder["enabledSockets"] = socket["enabled"]
        holders.append(holder)
    if holders:
        record["itemHolders"] = holders
    if area.get("minimum_stock"):
        record["minimumStock"] = {str(p): v for p, v in sorted(area["minimum_stock"].items())}
    if area.get("range_buffs"):
        record["rangeBuffs"] = {str(b): v for b, v in sorted(area["range_buffs"].items())}
    attachments = [
        {
            "building": d["factory"],
            "instance": savegame_id(a["instance"]),
            "module": a["module"],
            "moduleInstance": savegame_id(a["module_instance"]),
        }
        for d in decisions
        if d["kind"] == "module"
        for a in d.get("attachments") or []
    ]
    if attachments:
        record["moduleAttachments"] = attachments
    applied = []
    for d in decisions:
        if d["kind"] not in ("item", "effect", "building_effect") or not d["total"]:
            continue
        effect = d["id"]
        if d["kind"] == "item":
            effect = ((data.items.get(d["id"]) or {}).get("effect") or {}).get("guid") or d["id"]
        applied.append(
            {
                "type": d["factory"],
                "effect": effect,
                "source": {"item": "item", "effect": "area", "building_effect": "building"}[d["kind"]],
                "share": round(d["affected"] / d["total"], 4),
                "applied": d["applied"],
                "method": d.get("method") or "circle",
            }
        )
    if applied:
        record["appliedEffects"] = applied
    if stem:
        record["islandFile"] = stem
    if position:
        record["position"] = dict(position)
    # the save lists every fertility the island has: a complete set, so a reader knows that an absent one is missing
    present = sorted({f for f in [*area.get("fertilities", []), *area.get("lode", [])] if f in data.fertilities})
    record["fertilities"] = {str(f): True for f in present}
    record["fertilitiesComplete"] = True
    planner = {
        # the setups as the save gave them: the export keeps the measurements above while they still describe them
        "factoriesImported": {str(f): asdict(s) for f, s in factories.items()},
        "moduleProjection": {str(d["factory"]): bool(d["applied"]) for d in decisions if d["kind"] == "module"},
    }
    return {"raw": record, "planner": planner}


# --------------------------------------------------------------------------- harbours, position, needs


def derive_harbour(
    area: dict[str, Any], data: Any, region: str | None, item_boosted: Callable[[str | None], bool]
) -> tuple[int | None, int, Any]:
    """(trading post GUID or None for the region's basic post, number of trading piers, harbour item) of an island.

    The harbour item is an item from the game data's harbour items (Julia Publica) in a villa or officium whose circle
    (the radius of its effect records, else the building's effectRadius) covers the trading post.
    """
    from paxplanner.model.project import ItemSlot

    harbours = [h for h in data.ships.get("harbours", []) if h.get("region") == region]
    posts = [h["guid"] for h in harbours if "Pier" not in str(h.get("name"))]
    piers = {h["guid"] for h in harbours if "Pier" in str(h.get("name"))}
    placed = area.get("placed", [])
    post = next((p for p in placed if p["building"] in posts), None)
    count = sum(1 for p in placed if p["building"] in piers)
    if post is None:
        return None, count, None
    radius_of: dict[str, int] = {}
    for rec in area.get("effects", []):
        if rec["source"] and rec["scope"] == SCOPE_RADIUS and rec["distance"]:
            radius_of[rec["source"]] = max(radius_of.get(rec["source"], 0), rec["distance"])
    by_id = {p["id"]: p for p in placed}
    wanted = {i["guid"] for i in data.ships.get("harbourItems", [])}
    item = None
    for socket in area.get("sockets", []):
        holder = by_id.get(socket["id"])
        radius = radius_of.get(socket["id"]) or (data.buildings.get(socket["building"]) or {}).get("effectRadius")
        for entry in socket["items"]:
            if (
                holder is not None
                and radius
                and entry["item"] in wanted
                and math.hypot(holder["x"] - post["x"], holder["z"] - post["z"]) <= radius
            ):
                item = ItemSlot(entry["item"], item_boosted(entry["ref"]))
    return (None if post["building"] == posts[0] else post["building"]), count, item


def derive_disabled_needs(area: dict[str, Any], data: Any) -> dict[int, list[int]]:
    """Needs the player stopped supplying (AreaResidenceConsumptionManager PopulationPauseInfo), per population level."""
    result: dict[int, set[int]] = {}
    for product, level in area.get("paused", []):
        residence = data.residence_by_level.get(level) or {}
        for need in residence.get("needs", []):
            if (data.needs.get(need["need"]) or {}).get("product") == product:
                result.setdefault(level, set()).add(need["need"])
    return {level: sorted(needs) for level, needs in result.items()}


def derive_fixed(island: Any, engine: Any, region: str | None) -> tuple[dict[int, int], list[str]]:
    """The buildings as the save has them: the island's producer of a good is the most productive type it can build
    (the planner's default); every other type built for the good keeps its built count as fixed buildings (Gold
    Washers next to Gold Mines, field farms next to riverbank farms). Returns the fixed counts and notes."""
    by_product: dict[int, dict[int, int]] = {}
    for guid, count in island.existing.items():
        factory = engine.data.factories.get(guid)
        if factory is not None and factory.output and count > 0:
            by_product.setdefault(factory.output, {})[guid] = count
    fixed: dict[int, int] = {}
    notes: list[str] = []
    for product, built in sorted(by_product.items()):
        main = engine.chosen_factory(island, product, region)
        others = {g: c for g, c in built.items() if main is None or g != main.guid}
        fixed.update(others)
        if others:
            notes.append(f"product {product}: producer {main.guid if main else None}, fixed {others}")
    return fixed, notes


def derive_wonders(area: dict[str, Any], data: Any) -> dict[int, Any]:
    """Splendour rank of the wonders on an island (Amphitheatre, Hippodrome): the highest rank whose splendour effect
    or rank reward is among the island's effect records (scope 4, island-wide). Each rank has its own splendour
    effects ("Hippodrome Splendour X"); a built wonder without any is at rank 1."""
    from paxplanner.model.project import WonderSettings

    present = {rec["guid"] for rec in area.get("effects", [])}
    result: dict[int, Any] = {}
    for guid, wonder in data.wonders.items():
        rank = 0
        for index, entry in enumerate(wonder.get("ranks") or []):
            if present & set(entry.get("effects") or []) or entry.get("additionalEffect") in present:
                rank = index + 1
        if not rank and area.get("counts", {}).get(guid):
            rank = 1
        if rank:
            result[guid] = WonderSettings(rank=rank)
    return result


def derive_volcano(extras: list[dict[str, Any]], guids: list[int], data: Any) -> tuple[int, list[int]] | None:
    """(level, unlocked effects) of the volcano: the session's effect records of the human participant for the
    eruption effects. All of them carry the same scaling factor, the Volcanic Soil level (1 + overdrive factor); an
    effect is unlocked when the player has a record of it. None: no record (the save has no volcano)."""
    level, effects = 0, set()
    for index, extra in enumerate(extras):
        region = data.session_region(guids[index]) if index < len(guids) else None
        for rec in extra.get("session_effects", []):
            config = data.volcano_effects.get(rec["guid"])
            if config is None or rec["participant"] != HUMAN_PROFILE or config.get("region") != region:
                continue
            effects.add(rec["guid"])
            level = max(level, round(rec["scale"]))
    return (max(level, 1), sorted(effects)) if effects else None


def derive_project_effects(extras: list[dict[str, Any]], data: Any) -> list[int]:
    """The effects of the finished sector projects (restored Pyramid): a project counts as finished when the session
    effects of the human participant hold one of its finished effects (``SessionEffectManager``; the Pyramid's of
    Aegyptus also in saves of before 3.0.2, which had no Latium and Albion effect). Gives all of the project's effects,
    as the plan keeps them (Game settings -> Religion)."""
    found = {
        rec["guid"]
        for extra in extras
        for rec in extra.get("session_effects", [])
        if rec["participant"] == HUMAN_PROFILE and rec["guid"] in data.project_area_effects
    }
    projects = {data.project_area_effects[guid]["project"] for guid in found}
    return sorted(guid for guid, entry in data.project_area_effects.items() if entry["project"] in projects)


def is_campaign_map(map_file: str) -> bool:
    return "/campaign/" in map_file.replace("\\", "/").lower()


def campaign_slot(extra: dict[str, Any], element: dict[str, Any], data: Any, region: str | None) -> dict[str, Any] | None:
    """The campaign map slot of a save's island: a fixed island by its file, a random island by the nearest slot (the
    game places it inside its slot, a few dozen units from the slot's corner)."""
    from paxplanner.model.routes import campaign_slots

    template = data.campaign_maps.get(region or "")
    if template is None:
        return None
    if "dlc01" in extra.get("map_file", "").lower() and template.get("dlc01"):
        template = template["dlc01"]
    slots = campaign_slots(template)
    if element.get("stem") in {e.get("file") for e in template.get("elements", []) if e.get("file")}:
        # a fixed island: its own slot, none for third parties, raiders and decoration
        return next((s for s in slots if s["file"] == element.get("stem")), None)
    near = [(math.hypot(s["corner"][0] - element["x"], s["corner"][1] - element["z"]), s) for s in slots if not s["file"]]
    distance, slot = min(near, key=lambda p: p[0], default=(math.inf, None))
    return slot if distance <= CAMPAIGN_SLOT_REACH else None


SPECIAL_REACH = 400.0  # map units between a third party's island in the save and the map's trader / raider position


def special_slot(extra: dict[str, Any], key: int, data: Any, plan: Any, region: str | None, kind: str) -> str | None:
    """The map position (``routes.special_slots``: "trader_1", "raider_1", ...) of a third party's or raider's island
    of the save: the nearest one of its kind, from the island's corner plus half a small island."""
    from paxplanner.model.routes import special_slots

    elements = extra.get("elements", [])
    island_id = (key >> 6) & 127
    element = elements[island_id - 1] if 0 < island_id <= len(elements) else None
    if element is None:
        return None
    x, z = element["x"] + 128.0, element["z"] + 128.0
    near = [(math.hypot(s["x"] - x, s["y"] - z), s["slot"]) for s in special_slots(data, plan, region) if s["special"] == kind]
    distance, slot = min(near, default=(math.inf, None))
    return slot if distance <= SPECIAL_REACH else None


def sandbox_template(extras: list[dict[str, Any]]) -> tuple[str, bool] | None:
    """The random map of the save's Latium and Albion (its file names the template: roman_province_corners_01_easy_
    dlc01expanded = Corners with Prophecies of Ash), None on the campaign or when no file names one."""
    from paxplanner.model.routes import TEMPLATES

    for extra in extras:
        map_file = str(extra.get("map_file") or "").replace("\\", "/").lower()
        stem = map_file.rsplit("/", 1)[-1]
        if not stem or is_campaign_map(map_file) or not stem.startswith(("roman_province", "celtic_province")):
            continue
        name = stem.replace("_", "")
        for template in TEMPLATES:
            if template.lower() in name:
                return template, any("dlc01" in str(e.get("map_file") or "").lower() for e in extras)
    return None


def sandbox_slots(
    extra: dict[str, Any], data: Any, template: str, size: str, dlc01: bool, region: str | None
) -> tuple[dict[int, str], float]:
    """The random map's slot of every island of a session (island id of the area key -> slot), and how badly they fit
    (the sum of the distances, every island without a slot counting double the reach): each island takes the nearest
    free slot, a slot of its own size first. The save has an island's corner; the slots are listed by their centre
    (by their corner for the slots Prophecies of Ash adds): the nearer of both counts."""
    from paxplanner.model.routes import REGION_MAP, SLOT_HALF

    profile = (data.maps.get("profiles") or {}).get(f"{template}|{size}|{1 if dlc01 else 0}")
    kind = REGION_MAP.get(region or "")
    if profile is None or kind not in ("latium", "albion"):
        return {}, math.inf
    slots = profile.get(kind) or []
    islands: list[int] = []
    pairs: list[tuple[float, float, int, str]] = []  # (distance with size penalty, distance, island id, slot)
    for island_id, element in enumerate(extra.get("elements", []), start=1):
        if element is None:
            continue
        word = re.search(r"island_(small|medium|large|extralarge)", element.get("stem", ""))
        if not word:
            continue  # the continental island (Cinis), third parties' islands, decoration
        islands.append(island_id)
        own = SIZE_WORD[word.group(1)]
        for slot in slots:
            half = SLOT_HALF.get(slot["size"], 160)
            distance = min(
                math.hypot(slot["x"] - half - element["x"], slot["y"] - half - element["z"]),
                math.hypot(slot["x"] - element["x"], slot["y"] - element["z"]),
            )
            if distance <= SANDBOX_SLOT_REACH:
                penalty = 0.0 if slot["size"] == own else SANDBOX_SIZE_PENALTY
                pairs.append((distance + penalty, distance, island_id, str(slot["index"])))
    result: dict[int, str] = {}
    taken: set[str] = set()
    score = 0.0
    for weighted, _, island_id, slot in sorted(pairs):
        if island_id not in result and slot not in taken:
            result[island_id] = slot
            taken.add(slot)
            score += weighted
    score += (len(islands) - len(result)) * 2 * SANDBOX_SLOT_REACH
    return result, score


def sandbox_map(extras: list[dict[str, Any]], guids: list[int], data: Any) -> tuple[str, str, bool, dict[int, dict[int, str]]] | None:
    """The random map the save plays on (template, island size option, Prophecies of Ash) and the slots of its islands
    per session index: the size option whose slots fit the islands of Latium and Albion best."""
    found = sandbox_template(extras)
    if found is None:
        return None
    template, dlc01 = found
    best: tuple[float, str, dict[int, dict[int, str]]] | None = None
    for size in ("Large", "Medium", "Small"):
        total, slots = 0.0, {}
        for index, extra in enumerate(extras):
            region = data.session_region(guids[index]) if index < len(guids) else None
            if region not in ("Roman", "Celtic"):
                continue
            slots[index], score = sandbox_slots(extra, data, template, size, dlc01, region)
            total += score
        if best is None or total < best[0]:
            best = (total, size, slots)
    if best is None or not math.isfinite(best[0]):
        return None
    return template, best[1], dlc01, best[2]


def derive_position(extra: dict[str, Any], key: int, data: Any, region: str | None = None) -> tuple[str | None, str, str]:
    """(map slot, island size, map file stem) of an area.

    The island id of the area key is the 1-based index of the island file in the session's map template. Aegyptus slots
    are the Planner's island names (large_01 ...), Prophecies of Ash continental island is "Cinis". On the campaign
    maps of Latium and Albion the island is matched to the campaign template's slot; on a random map ``sandbox_map``
    gives the slots.
    """
    elements = extra.get("elements", [])
    island_id = (key >> 6) & 127
    element = elements[island_id - 1] if 0 < island_id <= len(elements) else None
    stem = (element or {}).get("stem", "")
    word = re.search(r"(?:island|valley)_(small|medium|large|extralarge|continental)", stem)
    size = SIZE_WORD.get(word.group(1), "Large") if word else "Large"
    slot = None
    if element is not None and is_campaign_map(extra.get("map_file", "")):
        found = campaign_slot(extra, element, data, region)
        if found is not None:
            slot = found["slot"]
            size = size if word else found["size"]  # the campaign's own player islands: the size of their file
    elif "valley_" in stem and (valley := re.sub(r"_layer\d+$", "", stem.split("valley_")[1])) in {
        i["name"] for i in (data.maps.get("egypt") or {}).get("islands", [])
    }:
        slot = valley  # since 3.0.2 some valley files carry a layer (egypt_dlc_03_valley_large_10_layer01)
    elif "continental" in stem:
        slot = "Cinis"
    return slot, size, stem


# --------------------------------------------------------------------------- trade routes and fleet


def governor_rate(data: Any, governor: int, sessions: list[int], product: int, others: dict[int, dict[str, Any]]) -> tuple[float, str]:
    """t/min a governor produces of a good in the given sessions: its production buildings there at 100 % (measured),
    else the game's end-game offer of that governor (its producers, or the fixed rate) in the first session. Returns
    (rate, "measured" | "offer")."""
    measured = 0.0
    for area in others.values():
        if area["owner"] != governor or area.get("session") not in sessions:
            continue
        for guid, count in area.get("counts", {}).items():
            factory = data.factories.get(guid)
            if factory is not None and factory.output == product:
                measured += count * factory.per_minute
    if measured > 0:
        return measured, "measured"
    record = next((g for g in data.governors if g["guid"] == governor), {})
    phases = record.get("passiveTrades") or {}
    offers = (phases[list(phases)[-1]].get("offers") or []) if phases else []
    offer = next((o for o in offers if o.get("product") == product), None)
    if offer is None:
        return 0.0, "offer"
    if offer.get("balancing") == "ByDelta" and offer.get("deltaPerMinute"):
        return float(offer["deltaPerMinute"]), "offer"
    region = data.session_region(sessions[0]) if sessions else None
    producers = data.producers.get(product, [])
    factory = next((f for f in producers if region in (f.raw.get("regions") or [])), next(iter(producers), None))
    return (float(offer.get("producers") or 0.0) * factory.per_minute if factory else 0.0), "offer"


def trader_refill(data: Any, plan: Any) -> float:
    """The factor the plan's difficulty (TraderRefillRate) gives the refill of a trader's stock."""
    from paxplanner.model.engine import Engine

    choice = Engine(data, plan).difficulty_choice("TraderRefillRate") or ""
    return float(((data.option("TraderRefillRate", choice) or {}).get("values") or {}).get("RefillRatePercent", 100.0)) / 100.0


def trader_stock(trader: dict[str, Any]) -> dict[int, tuple[float, float | None]]:
    """product -> (t/min the stock refills, the most it holds) of a third-party trader: the latest game phase that
    lists the good (a save doesn't tell the phase; routes load at a trader in the late game mostly)."""
    stock: dict[int, tuple[float, float | None]] = {}
    for phase in trader.get("offeredGoods") or []:
        for good in phase.get("goods") or []:
            if good.get("product"):
                stock[int(good["product"])] = (float(good.get("perMinute") or 0.0), good.get("limit"))
    return stock


def derive_trade(
    plan: Any,
    data: Any,
    empire: dict[str, Any],
    areas: dict[int, dict[str, Any]],
    ships: list[dict[str, Any]],
    others: dict[int, dict[str, Any]] | None = None,
    language: str = "english",
    texts: dict[int, str] | None = None,
) -> dict[str, Any]:
    """Ship templates, supplied_by, non-player harbours, exports and route settings from the game's trade routes
    (requirement R37), and the routes themselves as the exchange format's ``trade.routes``.

    Roles per route and good follow from the slot modes: a stop that only loads the good is a source, one that only
    unloads it a sink, one that unloads and loads it again a hop (island hopping: it keeps what it needs above its
    minimum stock and passes the rest on), unless its recorded deliveries show it gives more than it gets (then a
    source). A stop loading the good on a governor's island or a third-party trader's island (``others``: their areas
    with their session) makes that island a harbour of the plan (``Plan.harbours``): each governor island on its own
    with what its own production buildings make, a trader's island with what his stock refills. Unloading at any
    non-player area (a governor, a trader, a sector project) is an export.

    A receiver (sink or hop) gets the good from the sources the ship calls at before it, in the order the ship loads:
    first those since the last stop that unloaded the good, then (their leftovers) those before, back to the last hop,
    which comes last as it passes on everything its own suppliers bring. Each supplier gives up to its surplus
    (``SURPLUS``: what its built buildings make beyond its own needs), the last one covers the rest (``EVERYTHING``).
    Several routes to the same receiver add their suppliers in route order.

    Exports are measured: what the player's stops of the route loaded minus what they unloaded, per minute over the
    recorded visits, as demand of the loading islands (``IslandPlan.exports``).
    """
    from collections import Counter

    from paxplanner.model.exchange import EXT_ID
    from paxplanner.model.exchange_rules import Rules
    from paxplanner.model.gamedata import GameData
    from paxplanner.model.project import (
        EVERYTHING,
        GOVERNOR_PREFIX,
        SURPLUS,
        TRADER_PREFIX,
        GovernorSource,
        RouteSettings,
        ShipTemplate,
    )

    material_rules = Rules(data)

    others = others or {}
    texts = texts or {}
    ids = {i.id: i for i in plan.islands}
    governors = {g["guid"]: g for g in data.governors}
    traders = {t["guid"]: t for t in data.trade.get("traders", [])}
    ship_names = {s["guid"]: str((s.get("loca") or {}).get("english") or s["guid"]) for s in data.ships.get("ships", [])}
    ship_slots = {s["guid"]: s.get("slots") for s in data.ships.get("ships", [])}
    captains = {c["guid"] for c in data.ships.get("captains", [])}
    report: dict[str, Any] = {"templates": [], "imports": [], "pairs": [], "notes": [], "governors": []}

    def node(station: dict[str, Any]) -> str | None:
        """The plan's id of a station: a plan island, an island of a governor ("governor:<GUID>@<area>"), a trader's
        island ("trader:<GUID>"), else None (another participant: a sector project, ...)."""
        if f"a{station['area']}" in ids:
            return f"a{station['area']}"
        if station["owner"] in governors and station["area"] in others:
            return f"{GOVERNOR_PREFIX}{station['owner']}@{station['area']}"
        if station["owner"] in traders and station["area"] in others:
            return f"{TRADER_PREFIX}{station['owner']}"
        return None

    # ship configurations in use, and the template of every route
    templates: dict[tuple, ShipTemplate] = {}
    route_template: dict[int, list[Any]] = {}
    for ship in ships:
        if ship["owner"] != HUMAN_PROFILE or ship["route"] not in empire["routes"] or ship["type"] not in ship_names:
            continue
        captain = next((i["item"] for i in ship["items"] if i["item"] in captains), None)
        boosted = bool(captain and ship["itemMap"].get(next(i["ref"] for i in ship["items"] if i["item"] == captain), {}).get("boosted"))
        config = (ship["type"], tuple(ship["modules"]), captain, boosted)
        if config not in templates:
            templates[config] = ShipTemplate(
                name=f"{ship_names[ship['type']]} {len(templates) + 1}",
                ship=ship["type"],
                id=f"t{len(templates) + 1}",
                modules=list(ship["modules"]),
                captain=captain,
                boosted=boosted,
            )
        route_template.setdefault(ship["route"], []).append(templates[config])
    plan.ship_templates = list(templates.values())
    report["templates"] = [
        {"id": t.id, "name": t.name, "ship": t.ship, "modules": t.modules, "captain": t.captain, "boosted": t.boosted}
        for t in plan.ship_templates
    ]

    # net tons the player's ships moved per route, island and good (recorded visits; negative: the island gave)
    nets: dict[int, dict[int, dict[int, int]]] = {}
    for key, area in areas.items():
        for visit in area.get("recorded", []):
            if visit["trader"] == HUMAN_PROFILE:
                for product, amount in visit["goods"].items():
                    per_area = nets.setdefault(visit["route"], {}).setdefault(key, {})
                    per_area[product] = per_area.get(product, 0) + amount

    chains: dict[tuple[str, int], list[str]] = {}  # (receiver, product) -> suppliers in the order the ships load
    hops: dict[tuple[str, int], set[str]] = {}  # suppliers passing on what they get (listed last)
    per_route: dict[int, dict[tuple[str, str], float]] = {}
    harbours: dict[str, dict[str, Any]] = {}  # non-player supplier -> its station and the goods loaded there
    exported: list[tuple[int, int, list[int]]] = []  # (route, product, participants the route unloads at)

    # ghost cargo: a good on a route only to send the ship to a certain pier. The islands loading it never have it
    # (they don't make it and no route brings it), so it never moves: no supply, only noted (routes keep the slot)
    unloaded_at = {
        (station["area"], slot["product"])
        for route in empire["routes"].values()
        for station in route["stations"]
        for slot in station["slots"]
        if not slot["load"]
    }
    made_by = {i.id: {data.factories[g].output for g, n in i.existing.items() if n and g in data.factories} for i in plan.islands}
    ghosts: dict[int, set[int]] = {}  # route -> ghost goods
    report["ghosts"] = []

    def ghost(rid: int, stations: list[dict[str, Any]], product: int) -> bool:
        loading = [st for st in stations if any(s["product"] == product and s["load"] for s in st["slots"])]
        if not loading:
            return False
        for station in loading:
            target = node(station)
            if target not in ids or product in made_by.get(target, set()) or (station["area"], product) in unloaded_at:
                return False
        # confirmed by the recorded visits: the route moved other goods, never this one (an island can hold a good it
        # doesn't make - bought, an item's extra output, a quest - which would show up here)
        moved = nets.get(rid, {}).values()
        return any(any(per_area.values()) for per_area in moved) and not any(per_area.get(product) for per_area in moved)

    for rid, route in empire["routes"].items():
        stations = route["stations"]
        if not route["ships"]:
            report["notes"].append(f"route {rid} {route['name']}: no ships, no flow")  # R37: a route without ships moves nothing
            continue
        count = len(stations)
        for product in sorted({slot["product"] for station in stations for slot in station["slots"]}):
            if ghost(rid, stations, product):
                ghosts.setdefault(rid, set()).add(product)
                loaders = [node(st) for st in stations if any(s["product"] == product and s["load"] for s in st["slots"])]
                unloaders = [node(st) for st in stations if any(s["product"] == product and not s["load"] for s in st["slots"])]
                report["ghosts"].append(
                    {"route": rid, "name": route["name"], "product": product, "loadedAt": loaders, "unloadedAt": unloaders}
                )
                report["notes"].append(
                    f"route {rid} {route['name']}: product {product} is ghost cargo (loaded at {loaders}, which never have it): no supply"
                )
                continue
            roles: list[set[str]] = []
            for station in stations:
                slots = [s for s in station["slots"] if s["product"] == product]
                loads, unloads = any(s["load"] for s in slots), any(not s["load"] for s in slots)
                target = node(station)
                role: set[str] = set()
                if target is None or target not in ids:
                    if unloads:
                        role.add("export")
                    if loads and target is not None:
                        role.add("source")
                    elif loads:
                        report["notes"].append(f"route {rid}: station of a non-player area {station['area']} skipped")
                elif loads and unloads:
                    net = nets.get(rid, {}).get(station["area"], {}).get(product)
                    if net is not None and net < 0:
                        role.add("source")  # gives more than it gets: its own production goes on board
                        report["notes"].append(
                            f"route {rid} {route['name']}: role of product {product} at {target} from the recorded net amounts"
                        )
                    else:
                        role.add("hop")
                elif loads:
                    role.add("source")
                elif unloads:
                    role.add("sink")
                roles.append(role)
            if any("export" in r for r in roles):
                owners = sorted({stations[i]["owner"] for i, r in enumerate(roles) if "export" in r})
                exported.append((rid, product, owners))
            # the circuit walked once from the first source in file order: hops pass goods forward only, so no stop
            # earlier in this walk gets the good from a hop (the result does not depend on the stops' ids)
            start = next((i for i, r in enumerate(roles) if "source" in r), None)
            if start is None:
                if any("hop" in r for r in roles):
                    report["notes"].append(f"route {rid} {route['name']}: product {product} has hops and no source, no flow")
                continue

            def walk(i: int, start: int = start, count: int = count) -> int:
                return (i - start) % count

            for index, station in enumerate(stations):
                if not roles[index] & {"sink", "hop"}:
                    continue
                receiver = node(station)
                assert receiver is not None
                # back along the circuit: the sources since the last unloading stop first, then those before it
                segments: list[list[int]] = [[]]
                hop: int | None = None
                for step in range(1, count):
                    before = (index - step) % count
                    if "hop" in roles[before]:
                        hop = before  # the ship leaves it with what it passes on: nothing older is left on board
                        break
                    if "source" in roles[before]:
                        segments[-1].insert(0, before)
                    if roles[before] & {"sink", "export"}:
                        segments.append([])
                if hop is not None and walk(hop) > walk(index):
                    hop = None  # the hop comes after the receiver in the walk: it passes nothing back
                order = [i for segment in segments for i in segment] + ([hop] if hop is not None else [])
                chain = chains.setdefault((receiver, product), [])
                for i in order:
                    supplier = node(stations[i])
                    if supplier is None or supplier == receiver:
                        continue
                    if i == hop:
                        hops.setdefault((receiver, product), set()).add(supplier)
                    if supplier not in chain:
                        chain.append(supplier)
                    pairs = per_route.setdefault(rid, {})
                    pairs[(supplier, receiver)] = pairs.get((supplier, receiver), 0.0) + 1.0
                    if supplier not in ids:
                        harbour = harbours.setdefault(supplier, {"station": stations[i], "goods": set()})
                        harbour["goods"].add(product)

    # the non-player islands the routes load at, each a harbour of its own: a governor's island gives what its own
    # production buildings make at 100 % (where none of the governor's islands makes the good: the governor's end-game
    # offer, once); a trader's island what his stock refills
    refill = trader_refill(data, plan)
    offered: set[tuple[int, int]] = set()  # (governor, product) whose offer a harbour already gives
    for supplier, harbour in sorted(harbours.items()):
        station = harbour["station"]
        owner, area = station["owner"], others[station["area"]]
        goods: dict[int, float] = {}
        limits: dict[int, float | None] = {}
        if supplier.startswith(GOVERNOR_PREFIX):
            kind, name = "governor", GameData.loca(governors[owner], language, str(owner))
            region = data.session_region(area["session"])
            city = texts.get(area.get("cityNameGuid") or 0) or f"{REGION_NAME.get(region, str(region))} {(area['key'] >> 6) & 127}"
            name = f"{name} – {city}"
            loaded_at = [h["station"]["area"] for s, h in harbours.items() if s.startswith(f"{GOVERNOR_PREFIX}{owner}@")]
            for product in sorted(harbour["goods"]):
                rate, basis = governor_rate(data, owner, [area["session"]], product, {area["key"]: area})
                if basis == "offer":
                    # the island makes none of it: the governor's offer, given by one harbour only and only where none
                    # of the governor's islands the routes load at makes the good
                    makes = any(
                        governor_rate(data, owner, [others[a]["session"]], product, {a: others[a]})[1] == "measured" for a in loaded_at
                    )
                    if makes or (owner, product) in offered:
                        rate = 0.0
                    else:
                        offered.add((owner, product))
                if rate > 0:
                    goods[product] = round(rate, 4)
                report["governors"].append(
                    {"governor": owner, "harbour": supplier, "product": product, "rate": round(rate, 4), "basis": basis}
                )
        else:
            kind, name = "trader", GameData.loca(traders[owner], language, str(owner))
            stock = trader_stock(traders[owner])
            for product in sorted(harbour["goods"]):
                rate, limit = stock.get(product, (0.0, None))
                if rate * refill > 0:
                    goods[product] = round(rate * refill, 4)
                    limits[product] = limit
                else:
                    report["notes"].append(f"{supplier}: product {product} is not in the trader's stock, nothing to load")
        before = plan.harbours.get(supplier)
        plan.harbours[supplier] = GovernorSource(
            session=area["session"],
            name=name,
            map_slot=area.get("slot") or (before.map_slot if before is not None else None),
            goods=goods,
            limits=limits,
            kind=kind,
            owner=owner,
            area=area["key"],
        )

    def feeds(supplier: str, receiver: str, product: int) -> bool:
        """Does the supplier get the good (over any number of hops) from the receiver?"""
        seen: set[str] = set()
        todo = [supplier]
        while todo:
            current = todo.pop()
            if current == receiver:
                return True
            if current not in seen:
                seen.add(current)
                todo.extend(chains.get((current, product), []))
        return False

    measured: dict[str, dict[str, float]] = {}
    for (receiver, product), chain in sorted(chains.items()):
        island = ids[receiver]
        if island.materials.get(product):
            # a construction material the island makes itself: deliveries serve construction, which the plan does
            # not model (its material count is its own end buildings)
            report["notes"].append(f"{receiver} product {product}: own construction material, deliveries not written")
            chains[(receiver, product)] = []
            continue
        passing = hops.get((receiver, product), set())
        # a hop passes on whatever it gets: it comes after the sources; a loop (A from B, B from A) is left out
        ordered = [s for s in chain if s not in passing] + [s for s in chain if s in passing]
        chains[(receiver, product)] = [s for s in ordered if s not in ids or not feeds(s, receiver, product)]
    for (receiver, product), chain in sorted(chains.items()):
        if not chain:
            continue
        island = ids[receiver]
        # an island producing a good it also receives: its producers run at full output, the suppliers bring the rest (R51)
        local = {
            g: c
            for g, c in island.existing.items()
            if g in data.factories and data.factories[g].output == product and g not in material_rules.material_of_factory
        }
        if local:
            island.fixed_producers.update(local)
            report["notes"].append(f"{receiver} product {product}: local production {local} fixed, the suppliers bring the rest")
        entry = {supplier: SURPLUS for supplier in chain}
        entry[chain[-1]] = EVERYTHING
        island.supplied_by[product] = entry
        measured[f"{receiver}|{product}"] = dict(entry)
        report["imports"].append({"island": receiver, "product": product, "suppliers": list(chain)})

    # deliveries to non-player areas: demand of the islands loading the good on that route, measured from the visits
    measured_exports: dict[str, dict[int, float]] = {}
    for rid, product, owners in exported:
        loaded: dict[int, float] = {}
        unloaded = 0.0
        times: dict[int, list[int]] = {}
        for key, area in areas.items():
            for visit in area.get("recorded", []):
                if visit["route"] != rid or visit["trader"] != HUMAN_PROFILE:
                    continue
                if visit.get("time") is not None:
                    times.setdefault(key, []).append(visit["time"])
                net = visit["goods"].get(product, 0)
                if net < 0:
                    loaded[key] = loaded.get(key, 0.0) - net
                else:
                    unloaded += net
        total = sum(loaded.values())
        left = total - unloaded
        if left <= 0:
            report["notes"].append(f"route {rid}: export of product {product} not measurable (no recorded surplus)")
            continue
        for key, tons in sorted(loaded.items()):
            stamps = sorted(times.get(key, []))
            if f"a{key}" not in ids or len(stamps) < 2 or stamps[-1] <= stamps[0]:
                report["notes"].append(f"route {rid}: export of product {product} from area {key} not measurable (too few visits)")
                continue
            minutes = (stamps[-1] - stamps[0]) / 60000.0 * len(stamps) / (len(stamps) - 1)
            rate = tons / minutes * left / total
            destinations = ids[f"a{key}"].exports.setdefault(product, {})
            measured_exports[f"a{key}|{product}"] = destinations
            for owner in owners:
                destinations[owner] = round(destinations.get(owner, 0.0) + rate / len(owners), 4)
            report.setdefault("exports", []).append(
                {"island": f"a{key}", "product": product, "route": rid, "to": owners, "rate": round(rate, 4)}
            )

    # ship settings per supplier>receiver pair: the route's ships split by the pair's share of its flow
    pair_ships: dict[str, float] = {}
    pair_templates: dict[str, dict[str, float]] = {}
    for rid, pairs_ in per_route.items():
        total = sum(pairs_.values()) or 1.0
        for (supplier, receiver), weight in pairs_.items():
            key = f"{supplier}>{receiver}"
            share = empire["routes"][rid]["ships"] * weight / total
            pair_ships[key] = pair_ships.get(key, 0.0) + share
            for template in route_template.get(rid, [])[:1]:
                pair_templates.setdefault(key, {})
                pair_templates[key][template.id] = pair_templates[key].get(template.id, 0.0) + share
    used = {
        f"{s}>{island.id}"
        for island in plan.islands
        for suppliers in island.supplied_by.values()
        for s in suppliers
        if s in ids or s in plan.harbours or s.startswith(GOVERNOR_PREFIX)
    }
    for key in sorted(used):
        best = max(pair_templates.get(key, {}).items(), key=lambda kv: kv[1], default=(None, 0))[0]
        count = max(1, round(pair_ships.get(key, 0.0)))
        plan.routes[key] = RouteSettings(template=best, ships=count)
        report["pairs"].append({"pair": key, "ships": count, "template": best, "exact_share": round(pair_ships.get(key, 0.0), 2)})

    # the routes as the save has them (trade.routes): stations in circuit order, slots, and the ships sailing them
    exchange_routes: list[dict[str, Any]] = []
    for rid, route in empire["routes"].items():
        stations_out = []
        for station in route["stations"]:
            target = node(station)
            entry_out: dict[str, Any] = {}
            if target is not None and target in ids:
                entry_out["island"] = target
            # ghost cargo (format 1.0): every slot of the good on this route carries ghost: true, else as the game has it
            entry_out["slots"] = [
                {"product": slot["product"], "mode": "load" if slot["load"] else "unload", "slot": slot["index"]}
                | ({"amount": slot["amount"]} if slot["amount"] is not None else {})
                | ({"ghost": True} if slot["product"] in ghosts.get(rid, set()) else {})
                for slot in station["slots"]
            ]
            own: dict[str, Any] = {"area": station["area"], "owner": station["owner"]}
            if target is not None and target.startswith(GOVERNOR_PREFIX):
                own["governor"] = station["owner"]
            if target is not None and target not in ids:
                own["harbour"] = target
            entry_out["ext"] = {EXT_ID: own}
            stations_out.append(entry_out)
        fleet = Counter((s["type"], tuple(s["modules"])) for s in ships if s["route"] == rid and s["owner"] == HUMAN_PROFILE)
        exchange_routes.append(
            {
                "id": rid,
                **({"name": route["name"]} if route["name"] else {}),  # a route the player never renamed has none
                **({"manual": True} if route.get("manual") else {}),
                "stations": stations_out,
                "ships": [
                    {"type": t, **({"slots": ship_slots[t]} if ship_slots.get(t) is not None else {}), "count": n, "modules": list(m)}
                    for (t, m), n in sorted(fleet.items())
                ],
            }
        )
    # the visits the islands recorded (trade.visits): every trader's, game time in milliseconds, net tons per good
    exchange_visits: list[dict[str, Any]] = []
    for key, area in sorted(areas.items()):
        for visit in area.get("recorded", []):
            visit_out = {
                "route": visit["route"],
                "island": f"a{key}",
                "trader": visit["trader"],
                "time": visit["time"],
                "clock": "game",
                "shipType": visit["ship"],
                "goods": {str(p): n for p, n in sorted(visit["goods"].items())},
            }
            exchange_visits.append({k: v for k, v in visit_out.items() if v is not None})
    exchange_visits.sort(key=lambda v: (v.get("time") or 0, v["island"]))
    raw = plan.ext.setdefault("raw", {})
    if exchange_routes:
        raw.setdefault("trade", {})["routes"] = exchange_routes
    if exchange_visits:
        raw.setdefault("trade", {})["visits"] = exchange_visits
    own_ext = plan.ext.setdefault("planner", {})
    own_ext["measuredImports"] = measured  # supplied_by as derived from the routes: exported with basis "measured"
    # export targets as derived from the routes (a merge without protected mode replaces them, see importer)
    own_ext["measuredExports"] = {key: {str(owner): rate for owner, rate in targets.items()} for key, targets in measured_exports.items()}
    own_ext["fileIslands"] = sorted(ids)  # stations of an island the plan later deletes go with it (R14)
    if report["ghosts"]:
        own_ext["ghostCargo"] = report["ghosts"]  # route goods that only choose a pier (no supply derived from them)
    return report


# --------------------------------------------------------------------------- plan


def build_plan(
    data: Any,
    name: str,
    empire: dict[str, Any],
    sessions: list[list[dict]],
    extras: list[dict[str, Any]],
    guids: list[int],
    texts: dict[int, str],
    street_mode: str = "euclid",
    language: str = "english",
) -> tuple[Any, dict[str, Any]]:
    from paxplanner.model.project import IslandPlan, ItemSlot, Plan
    from paxplanner.model.routes import CAMPAIGN, optional_ship_effects

    plan = Plan(name=name)
    plan.techs = sorted({t for t in empire["techs"] if t in data.techs} | {t for t in empire["tech_counts"] if t in data.techs})
    plan.tech_counts = {t: c for t, c in empire["tech_counts"].items() if t in data.techs}
    plan.research_queue = [t for t in empire["queue"] if t in data.techs]
    plan.dominant_patron = empire["dominant_patron"] if empire["dominant_patron"] in data.patrons else None
    # effects on all ships the plan cannot derive itself (decisions, quests): the optional ship effects the meta layer applies to the player
    plan.ship_effects = sorted(e["guid"] for e in optional_ship_effects(data) if e["guid"] in empire["meta_effects"])
    plan.map.dlc01 = any("dlc01" in extra["map_file"].lower() for extra in extras)
    volcano = derive_volcano(extras, guids, data)
    if volcano is not None:
        plan.volcano.enabled = True
        plan.volcano.level, plan.volcano.effects = volcano
    if any(is_campaign_map(extra["map_file"]) for extra in extras):
        plan.map.template = CAMPAIGN
    # a random map: its template and island size from the islands' positions, and every island's slot
    sandbox: dict[int, dict[int, str]] = {}
    if plan.map.template != CAMPAIGN and (found := sandbox_map(extras, guids, data)) is not None:
        plan.map.template, plan.map.size, plan.map.dlc01, sandbox = found
        plan.ext.setdefault("planner", {})["mapDetected"] = True
    plan.global_effects = derive_project_effects(extras, data)

    from paxplanner.model.engine import Engine
    from paxplanner.model.exchange_rules import Rules

    producer_engine = Engine(data, plan, True)  # the default producer of a good: the most productive type
    material_rules = Rules(data)
    resolved = 0
    report: list[dict] = []
    positions: dict[str, Any] = {}
    all_areas: dict[int, dict[str, Any]] = {}
    others: dict[int, dict[str, Any]] = {}  # the governors' and traders' areas, with their session and map slot
    # third parties' and raiders' islands sit on the map's trader / raider positions
    specials = {t["guid"]: "Raider" if t.get("pirate") else "Trader" for t in data.trade.get("traders", [])}
    for index, areas in enumerate(sessions):
        session = guids[index]
        region = data.session_region(session)
        for area in areas:
            if area.get("owner", HUMAN_PROFILE) != HUMAN_PROFILE:
                slot = derive_position(extras[index], area["key"], data, region)[0] or sandbox.get(index, {}).get((area["key"] >> 6) & 127)
                if slot is None and area.get("owner") in specials:
                    slot = special_slot(extras[index], area["key"], data, plan, region, specials[area["owner"]])
                others[area["key"]] = {**area, "session": session, "slot": slot}
        for area in sorted((a for a in areas if a.get("owner", HUMAN_PROFILE) == HUMAN_PROFILE), key=lambda a: a["key"]):
            all_areas[area["key"]] = area
            key = area["key"]
            area["boost_conditions"] = empire.get("boost_conditions") or {}
            island_id, area_index = (key >> 6) & 127, key >> 13
            counts = area["counts"]
            residences: dict[int, int] = {}
            for guid, count in counts.items():
                if guid in data.residences:
                    level = data.residences[guid]["populationLevel"]
                    residences[level] = residences.get(level, 0) + count
            present = set(area["fertilities"]) | set(area["lode"])
            missing = sorted(
                f for f, rec in data.fertilities.items() if rec.get("regions") and data.natural_fertility(f, region) and f not in present
            )
            patron = area.get("patron")
            residence_items = []
            for socket in area["sockets"]:
                template = (data.buildings.get(socket["building"]) or {}).get("template")
                for entry in socket["items"]:
                    rec = data.items.get(entry["item"])
                    if rec is None or template not in VILLA_TEMPLATES or rec.get("allocation") != "Villa":
                        continue  # items acting on factories need building positions: not mapped
                    if set(data.residences) & set((rec.get("effect") or {}).get("targets") or []):
                        boosted = bool((area["itemMap"].get(entry["ref"]) or {}).get("boosted"))
                        residence_items.append(ItemSlot(entry["item"], boosted, holder=socket["building"]))
            boosted_of = lambda ref, m=area["itemMap"]: bool((m.get(ref) or {}).get("boosted"))
            factories, decisions, notes = derive_production(area, data, boosted_of, street_mode)
            existing = {g: c for g, c in counts.items() if g in data.factories}
            harbour, piers, harbour_item = derive_harbour(area, data, region, boosted_of)
            residence_effects, public_coverages, villa_coverage, item_coverage = derive_residences(area, data, street_mode)
            building_inhabitants, other_inhabitants = derive_inhabitants(area, data)
            island_effects = derive_heroic_effects(area, data, residence_items, factories)
            disabled = derive_disabled_needs(area, data)
            wonders = derive_wonders(area, data)
            slot, size, stem = derive_position(extras[index], key, data, region)
            slot = slot or sandbox.get(index, {}).get(island_id)
            placeholder = f"{REGION_NAME.get(region, str(region))} {island_id}" + (f".{area_index}" if area_index != 1 else "")
            island_name = area.get("cityName") or texts.get(area.get("cityNameGuid") or 0) or placeholder
            resolved += island_name != placeholder
            island = IslandPlan(
                name=island_name,
                session=session,
                id=f"a{key}",
                residences=residences,
                disabled_needs=disabled,
                existing=existing,
                patron=patron if patron in data.patrons else None,
                devotion=float(area.get("devotion") or 0),
                factories=factories,
                missing_fertilities=missing,
                residence_items=residence_items,
                island_effects=island_effects,
                residence_effects=residence_effects,
                public_coverages=public_coverages,
                villa_coverage=villa_coverage if villa_coverage is not None else 100.0,
                item_coverage=item_coverage,
                building_inhabitants=building_inhabitants,
                other_inhabitants=other_inhabitants,
                island_size=size,
                map_slot=slot,
                harbour=harbour,
                piers=piers,
                harbour_item=harbour_item,
                wonders=wonders,
            )
            island.fixed_producers, fixed_notes = derive_fixed(island, producer_engine, region)
            notes += fixed_notes
            # construction materials (R50): the built end factories of a material are its count of end buildings
            for guid, count in island.existing.items():
                material = material_rules.material_of_factory.get(guid)
                if material is not None and count > 0:
                    island.materials[material] = island.materials.get(material, 0) + count
                    island.fixed_producers.pop(guid, None)
            island.materials_on = bool(island.materials)
            island.ext = exchange_record(area, data, decisions, stem, factories, map_position(extras[index], key, data))
            plan.islands.append(island)
            positions[island.id] = {"stem": stem, "slot": slot, "size": size}
            report.append(
                {
                    "key": key,
                    "name": island_name,
                    "decisions": decisions,
                    "notes": notes,
                    "harbour": harbour,
                    "piers": piers,
                    "harbour_item": harbour_item.item if harbour_item else None,
                    "disabled_needs": {
                        str(level): [{"need": n, "name": data.needs[n]["name"]} for n in needs] for level, needs in disabled.items()
                    },
                }
            )
    ships = [
        dict(ship, itemMap=next((a["itemMap"] for a in sessions[index] if "itemMap" in a), {}))
        for index, extra in enumerate(extras)
        for ship in extra["ships"]
    ]
    trade = derive_trade(plan, data, empire, all_areas, ships, others, language, texts)
    applied = sum(d["applied"] for entry in report for d in entry["decisions"])
    return plan, {
        "islands": report,
        "positions": positions,
        "trade": trade,
        "ship_effects": plan.ship_effects,
        "resolved": resolved,
        "applied": applied,
        "savegame_format_version": next((e["file_version"] for e in extras if e.get("file_version") is not None), None),
    }
