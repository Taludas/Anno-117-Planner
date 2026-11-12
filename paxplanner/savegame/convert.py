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
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from paxplanner.model.exchange import object_id

# Region of a session -> prefix of the placeholder island name
REGION_NAME = {"Roman": "Latium", "Celtic": "Albion", "Egyptian": "Aegyptus"}
SIZE_WORD = {"small": "Small", "medium": "Medium", "large": "Large", "extralarge": "XL", "continental": "Continental"}
CAMPAIGN_SLOT_REACH = 160.0  # farthest a random island lies from its campaign slot's corner (measured: up to 92)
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
            empire["techs"] = [u32(c.text) for c in node.get("TechCompleted").kids]
            repeat = node.get("TechRepeatables").kids
            empire["tech_counts"] = {u32(repeat[i].text): u32(repeat[i + 1].text) for i in range(0, len(repeat) - 1, 2)}
            empire["queue"] = [u32(c.text) for c in node.get("ResearchQueue").kids]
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
    # the player's trade routes: stations in file (circuit) order with their cargo slots, and the ship count
    empire["routes"] = {}
    for _path, node in stream(outer_xml, lambda p: p[-1] == "RouteMap"):
        for _key, rec in pairs(node):
            if u32(rec.get("Owner").text) != HUMAN_PROFILE:
                continue
            stations = []
            for station in rec.get("Stations").kids:
                slots = []
                for info in station.get("GoodInfos").kids:
                    amount, index, loading = info.get("Amount"), info.get("Index"), info.get("IsLoading")
                    slots.append(
                        {
                            "product": u32(info.get("ProductGUID").text),
                            "amount": u32(amount.text) if amount is not None else None,
                            "load": loading is None or loading.text not in ("00",),
                            "index": u32(index.text) if index is not None else 0,
                        }
                    )
                stations.append({"area": u32(station.get("AreaID").text), "owner": u32(station.get("AreaOwner").text), "slots": slots})
            ships = rec.get("Ships")
            empire["routes"][u32(rec.get("ID").text)] = {
                "name": utf16(rec.get("Name").text),
                "ships": len(ships.text) // 16 if ships is not None and ships.text else 0,
                "stations": stations,
            }
        break
    return empire


def read_session(xml_path: Path) -> list[dict[str, Any]]:
    """Player areas of one session: fertilities, name hash/text, patron, devotion, building counts, residents, sockets."""
    human: dict[int, dict[str, Any]] = {}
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
            return int(path[-2].split("_")[1]) in human
        return False

    for path, node in stream(xml_path, want):
        if node.tag == "AreaInfo":
            for key, value in pairs(node):
                owner = value.get("OwnerProfile")
                if owner is None or u32(owner.text) != HUMAN_PROFILE:
                    continue
                fert = value.get("Fertility")
                lode = value.find("LimitedLodeComponent/LimitedLodeFertilities")
                guid = value.get("CityNameGuid")
                custom = value.get("CityName")  # a name typed by the player (Anno 1800 style), if the save has one
                history = value.find("PassiveTrade/History/TradeRouteEntries")
                visits: dict[int, list[int]] = {}  # route id -> game times of the ships' visits at this island
                for route_key, entries in pairs(history) if history is not None else []:
                    visits[u32(route_key.text)] = sorted(
                        {u32(e.get("ExecutionTime").text) for e in entries.kids if e.get("ExecutionTime") is not None}
                    )
                human[u32(key.text)] = {
                    "visits": visits,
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
                if guid is not None and low is not None and high is not None and len(low.text) == 16 and len(high.text) == 16:
                    area["roads"].append((u32(guid.text), u32(low.text[:8]), u32(low.text[8:]), u32(high.text[:8]), u32(high.text[8:])))
        elif node.tag == "AreaEffectManager":
            area = human[int(path[-1].split("_")[1])]
            effects = node.get("Effects")
            area["effects"] = []
            for rec in effects.kids if effects is not None else []:
                scope, source, distance, owner = (
                    rec.find("Scope/value/id"),
                    rec.find("Source/ObjectID"),
                    rec.get("Distance"),
                    rec.get("ModuleOwner"),
                )
                area["effects"].append(
                    {
                        "guid": u32(rec.get("Guid").text),
                        "scope": u32(scope.text) if scope is not None else None,
                        "source": source.text if source is not None else None,
                        "distance": u32(distance.text) if distance is not None and distance.text else None,
                        "owner": owner.text if owner is not None else None,
                    }
                )
        elif node.tag == "AreaObjectManager":
            area = human[int(path[-1].split("_")[1])]
            objects = node.find("GameObject/objects")
            counts: dict[int, int] = {}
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
                socket_items = obj.find("ItemContainer/SocketContainer/SocketItems")
                if socket_items is not None and socket_items.kids:
                    sockets.append(
                        {
                            "building": building,
                            "id": ident.text if ident is not None else None,
                            "items": [
                                {
                                    "item": u32(s.get("GUID").text),
                                    "ref": (s.find("ItemReference/ID").text if s.find("ItemReference/ID") is not None else None),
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
    return result


def read_session_extra(xml_path: Path) -> dict[str, Any]:
    """Session-wide data: the map template (file, elements) and the ships on trade routes."""
    result: dict[str, Any] = {"map_file": "", "elements": [], "ships": []}

    def want(path: list[str]) -> bool:
        if path[-1] == "MapTemplate" and len(path) == 3:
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
        vehicle = node.get("PropertyTradeRouteVehicle")
        if vehicle is None or vehicle.get("TradeRouteID") is None:
            continue
        modules = node.find("ShipModuleOwner/InstalledShipModules")
        sockets = node.find("ItemContainer/SocketContainer/SocketItems")
        owner = node.get("OwnerProfile")
        result["ships"].append(
            {
                "type": u32(node.get("guid").text),
                "route": u32(vehicle.get("TradeRouteID").text),
                "owner": u32(owner.text) if owner is not None else HUMAN_PROFILE,
                "modules": [u32(m.get("ShipModuleGuid").text) for m in modules.kids if m.get("ShipModuleGuid") is not None]
                if modules is not None
                else [],
                "items": [
                    {
                        "item": u32(s.get("GUID").text),
                        "ref": (s.find("ItemReference/ID").text if s.find("ItemReference/ID") is not None else None),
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
        if module_data is None or rec["guid"] not in module_data.get("functionalBuffs", []):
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
) -> tuple[dict[int, dict[int, float]], dict[int, dict[int, float]], float | None]:
    """Share (%) of each tier's residences in range of what reaches residences, measured like the production buildings'
    effects (circle / street distance from the save's AreaEffectManager records):

    - radius effects of buildings (production buildings, shrines, institutions, the radius effects items give their
      building) -> ``residence_effects`` {level: {effect: %}}
    - public buildings (market, tavern, ...) -> ``public_coverages`` {level: {public building: %}}
    - villas and officia holding items for residences -> ``villa_coverage`` (% of all residences; None: no such items)
    """
    placed = area.get("placed", [])
    by_id = {p["id"]: p for p in placed}
    homes: dict[int, list[dict]] = {}
    for p in placed:
        level = (data.residences.get(p["building"]) or {}).get("populationLevel")
        if level is not None:
            homes.setdefault(level, []).append(p)
    if not homes:
        return {}, {}, None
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
    holders = 0
    for socket in area.get("sockets", []):
        holder = by_id.get(socket["id"]) if socket.get("id") else None
        building = data.buildings.get(socket["building"]) or {}
        if holder is None or building.get("template") not in VILLA_TEMPLATES:
            continue
        for entry in socket["items"]:
            rec = data.items.get(entry["item"]) or {}
            if rec.get("allocation") != "Villa" or not residence_types & set((rec.get("effect") or {}).get("targets") or []):
                continue
            radius = radius_of.get(socket["id"]) or building.get("effectRadius")
            if radius:
                villa_hits |= circle(holder, radius)
                holders += 1
            break
    villa = round(100.0 * len(villa_hits) / len(every_home), 1) if holders else None
    return shares(effect_hits), shares(public_hits, serving), villa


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


def exchange_record(area: dict[str, Any], data: Any, decisions: list[dict], stem: str, factories: dict[int, Any]) -> dict[str, Any]:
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
    holders = []
    for socket in area.get("sockets", []):
        obj = by_id.get(socket.get("id"))
        items = []
        for slot, entry in enumerate(socket["items"]):
            item: dict[str, Any] = {"item": entry["item"], "slot": slot}
            mapped = area.get("itemMap", {}).get(entry["ref"])
            if mapped is not None:
                item["boosted"] = bool(mapped.get("boosted"))
            items.append(item)
        holder: dict[str, Any] = {"guid": socket["building"], "instance": object_id(socket.get("id")), "items": items}
        if obj is not None:
            holder["position"] = {"x": obj["x"], "z": obj["z"]}
            if obj.get("angle"):
                holder["rotation"] = obj["angle"]
        holders.append(holder)
    if holders:
        record["itemHolders"] = holders
    attachments = [
        {
            "building": d["factory"],
            "instance": object_id(a["instance"]),
            "module": a["module"],
            "moduleInstance": object_id(a["module_instance"]),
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


def derive_position(extra: dict[str, Any], key: int, data: Any, region: str | None = None) -> tuple[str | None, str, str]:
    """(map slot, island size, map file stem) of an area.

    The island id of the area key is the 1-based index of the island file in the session's map template. Aegyptus slots
    are the Planner's island names (large_01 ...), Prophecies of Ash continental island is "Cinis". On the campaign
    maps of Latium and Albion the island is matched to the campaign template's slot; the random sandbox templates
    can't be told from the save, so their slots stay unset.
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
    elif "valley_" in stem and stem.split("valley_")[1] in {i["name"] for i in (data.maps.get("egypt") or {}).get("islands", [])}:
        slot = stem.split("valley_")[1]
    elif "continental" in stem:
        slot = "Cinis"
    return slot, size, stem


# --------------------------------------------------------------------------- trade routes and fleet


def derive_trade(
    plan: Any, data: Any, empire: dict[str, Any], areas: dict[int, dict[str, Any]], ships: list[dict[str, Any]]
) -> dict[str, Any]:
    """Ship templates, supplied_by and route settings from the game's trade routes (requirement R37).

    Roles per product follow from the slot modes: a station with only load slots is a source, a station with unload
    slots receives (a relay passes nothing on). Each receiver is served by the nearest source before it in the circuit
    (cyclic). An island served by several sources splits by weight = visits at the island x configured unload amount.
    The largest weight is listed last with -1, every other supplier gets its share of the island's demand in t/min.
    """
    from paxplanner.model.engine import Engine
    from paxplanner.model.project import RouteSettings, ShipTemplate

    ids = {i.id: i for i in plan.islands}
    ship_names = {s["guid"]: str((s.get("loca") or {}).get("english") or s["guid"]) for s in data.ships.get("ships", [])}
    captains = {c["guid"] for c in data.ships.get("captains", [])}
    report: dict[str, Any] = {"templates": [], "imports": [], "pairs": [], "notes": []}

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

    # flow edges from the route configurations
    demand_engine = Engine(data, plan, True)
    weights: dict[tuple[str, int], dict[str, float]] = {}
    per_route: dict[int, dict[tuple[str, str], float]] = {}
    for rid, route in empire["routes"].items():
        stations = route["stations"]
        roles: list[dict[int, dict[str, float]]] = []
        for station in stations:
            products: dict[int, dict[str, float]] = {}
            for slot in station["slots"]:
                entry = products.setdefault(slot["product"], {"load": 0, "unload": 0, "amount": 0.0})
                if slot["load"]:
                    entry["load"] += 1
                else:
                    entry["unload"] += 1
                    entry["amount"] += slot["amount"] or 0
            roles.append(products)
        for product in {p for products in roles for p in products}:
            sources = [
                i
                for i, products in enumerate(roles)
                if product in products and products[product]["load"] and not products[product]["unload"]
            ]
            if not sources:
                report["notes"].append(f"route {rid} {route['name']}: no source for product {product}")
                continue
            for r, products in enumerate(roles):
                if product not in products or not products[product]["unload"]:
                    continue
                supplier = stations[max((s for s in sources if s < r), default=sources[-1])]["area"]
                receiver = stations[r]["area"]
                if supplier == receiver:
                    continue
                if f"a{supplier}" not in ids or f"a{receiver}" not in ids:
                    report["notes"].append(
                        f"route {rid}: station of a non-player area {supplier if f'a{supplier}' not in ids else receiver} skipped"
                    )
                    continue
                visits = max(1, len((areas.get(receiver) or {}).get("visits", {}).get(rid, [])))
                weight = visits * products[product]["amount"]
                weights.setdefault((f"a{receiver}", product), {}).setdefault(f"a{supplier}", 0.0)
                weights[(f"a{receiver}", product)][f"a{supplier}"] += weight
                per_route.setdefault(rid, {}).setdefault((f"a{supplier}", f"a{receiver}"), 0.0)
                per_route[rid][(f"a{supplier}", f"a{receiver}")] += weight

    results = {i.id: demand_engine.solve_island(i) for i in plan.islands}
    for (receiver, product), suppliers in sorted(weights.items()):
        island = ids[receiver]
        if any(data.factories[g].output == product for g in island.existing if g in data.factories):
            # the planner imports the whole demand of a listed good and builds no producers for it; an island that
            # also produces the good in the save keeps its producers, the partial import is not expressible
            report["notes"].append(f"{receiver} product {product}: local production, import not written")
            report["skipped"] = report.get("skipped", 0) + 1
            continue
        line = results[receiver].lines.get(product)
        demand = float(line.amount) if line is not None else 0.0
        order = sorted(suppliers.items(), key=lambda kv: (kv[1], kv[0]))
        total = sum(w for _, w in order) or 1.0
        entry: dict[str, float] = {}
        for supplier, weight in order[:-1]:
            if demand > 0:
                entry[supplier] = round(demand * weight / total, 4)
        entry[order[-1][0]] = -1.0
        island.supplied_by[product] = entry
        report["imports"].append(
            {"island": receiver, "product": product, "demand": round(demand, 4), "weights": {s: w for s, w in order}, "supplied_by": entry}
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
        f"{s}>{r}"
        for island in plan.islands
        for suppliers in island.supplied_by.values()
        for s in suppliers
        for r in [island.id]
        if s in ids
    }
    for key in sorted(used):
        best = max(pair_templates.get(key, {}).items(), key=lambda kv: kv[1], default=(None, 0))[0]
        count = max(1, round(pair_ships.get(key, 0.0)))
        plan.routes[key] = RouteSettings(template=best, ships=count)
        report["pairs"].append({"pair": key, "ships": count, "template": best, "exact_share": round(pair_ships.get(key, 0.0), 2)})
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
    if any(is_campaign_map(extra["map_file"]) for extra in extras):
        plan.map.template = CAMPAIGN

    resolved = 0
    report: list[dict] = []
    positions: dict[str, Any] = {}
    all_areas: dict[int, dict[str, Any]] = {}
    for index, areas in enumerate(sessions):
        session = guids[index]
        region = data.session_region(session)
        for area in sorted(areas, key=lambda a: a["key"]):
            all_areas[area["key"]] = area
            key = area["key"]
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
                        residence_items.append(ItemSlot(entry["item"], boosted))
            boosted_of = lambda ref, m=area["itemMap"]: bool((m.get(ref) or {}).get("boosted"))
            factories, decisions, notes = derive_production(area, data, boosted_of, street_mode)
            harbour, piers, harbour_item = derive_harbour(area, data, region, boosted_of)
            residence_effects, public_coverages, villa_coverage = derive_residences(area, data, street_mode)
            island_effects = derive_heroic_effects(area, data, residence_items, factories)
            disabled = derive_disabled_needs(area, data)
            slot, size, stem = derive_position(extras[index], key, data, region)
            placeholder = f"{REGION_NAME.get(region, str(region))} {island_id}" + (f".{area_index}" if area_index != 1 else "")
            island_name = area.get("cityName") or texts.get(area.get("cityNameGuid") or 0) or placeholder
            resolved += island_name != placeholder
            island = IslandPlan(
                name=island_name,
                session=session,
                id=f"a{key}",
                residences=residences,
                disabled_needs=disabled,
                existing={g: c for g, c in counts.items() if g in data.factories},
                patron=patron if patron in data.patrons else None,
                devotion=float(area.get("devotion") or 0),
                factories=factories,
                missing_fertilities=missing,
                residence_items=residence_items,
                island_effects=island_effects,
                residence_effects=residence_effects,
                public_coverages=public_coverages,
                villa_coverage=villa_coverage if villa_coverage is not None else 100.0,
                island_size=size,
                map_slot=slot,
                harbour=harbour,
                piers=piers,
                harbour_item=harbour_item,
            )
            island.ext = exchange_record(area, data, decisions, stem, factories)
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
        dict(ship, itemMap=sessions[index][0]["itemMap"] if sessions[index] else {})
        for index, extra in enumerate(extras)
        for ship in extra["ships"]
    ]
    trade = derive_trade(plan, data, empire, all_areas, ships)
    applied = sum(d["applied"] for entry in report for d in entry["decisions"])
    return plan, {
        "islands": report,
        "positions": positions,
        "trade": trade,
        "ship_effects": plan.ship_effects,
        "resolved": resolved,
        "applied": applied,
    }
