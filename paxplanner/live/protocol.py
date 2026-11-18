"""Anno 117 statistics pipe protocol (``\\\\.\\pipe\\anno117``, launch the game with ``/pipe``).

Messages are little endian: ``[int32 size][uint8 type][payload]``. The first message is ``Version``.
Reference implementation: https://github.com/anno-mods/anno117-game-connector (src/pipe.cpp).
Strings are length-prefixed with a single byte; the connector passes their bytes on without saying their encoding
(see ``decode_text``).

Protocol version 3 (Ubisoft's anno117_pipe_example, "v3, add abstract trade route data and item offers") adds the
player's trade routes (``TradeRoutes``: problems, ships, stations with their goods) and the items the traders offer
(``ItemOffers``). Older games send version 2 and never these messages; types the planner does not know are skipped.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

PIPE_NAME = r"\\.\pipe\anno117"
PROTOCOL_VERSION = 3
MAX_MESSAGE_SIZE = 1024 * 1024


def decode_text(raw: bytes) -> str:
    """Text from the game: UTF-8, else the Windows code page (an island named "Köln" with ö as a single byte)."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


class MessageType(IntEnum):
    VERSION = 0
    SESSION_START = 1
    SESSION_END = 2
    AREA_PRODUCTION_STATISTICS = 3
    TRADE_ROUTES = 4
    ITEM_OFFERS = 5


@dataclass
class ProductionEntry:
    product: int
    generation: float = 0.0
    consumption: float = 0.0
    delta: float = 0.0
    perfect_generation: float = 0.0
    perfect_consumption: float = 0.0
    buildings: int = 0
    maintenance: int = 0
    income: float = 0.0
    profit: int = 0
    summed_productivity: float = 0.0
    average_productivity: float = 0.0
    workforce: dict[int, int] = field(default_factory=dict)
    buildings_by_guid: dict[int, int] = field(default_factory=dict)

    @staticmethod
    def from_json(data: dict[str, Any]) -> ProductionEntry:
        """Entry in the JSON format of the game connector's /statistics SSE feed."""
        return ProductionEntry(
            product=int(data["productGuid"]),
            generation=float(data.get("generation", 0.0)),
            consumption=float(data.get("consumption", 0.0)),
            delta=float(data.get("delta", 0.0)),
            perfect_generation=float(data.get("perfectGeneration", 0.0)),
            perfect_consumption=float(data.get("perfectConsumption", 0.0)),
            buildings=int(data.get("buildings", 0)),
            maintenance=int(data.get("totalMaintenance", 0)),
            income=float(data.get("totalIncome", 0.0)),
            profit=int(data.get("totalProfit", 0)),
            summed_productivity=float(data.get("summedProductivity", 0.0)),
            average_productivity=float(data.get("averageProductivity", 0.0)),
            workforce={int(k): int(v) for k, v in (data.get("workforce") or {}).items()},
            buildings_by_guid={int(k): int(v) for k, v in (data.get("buildingsByGuid") or {}).items()},
        )


@dataclass
class AreaStatistics:
    session_id: int
    island_id: int
    area_index: int
    session_guid: int
    area_name: str
    timestamp: int
    entries: list[ProductionEntry]

    @property
    def key(self) -> tuple[int, int, int]:
        # islandID repeats across sessions, so the session GUID must be part of the identity.
        return (self.session_guid, self.island_id, self.area_index)

    @staticmethod
    def from_json(data: dict[str, Any]) -> AreaStatistics:
        return AreaStatistics(
            session_id=int(data.get("sessionId", 0)),
            island_id=int(data.get("islandId", 0)),
            area_index=int(data.get("areaIndex", 0)),
            session_guid=int(data.get("sessionGuid", data.get("sessionGUID", 0)) or 0),
            area_name=str(data.get("areaName", "")),
            timestamp=int(data.get("timeStamp", data.get("timestamp", 0)) or 0),
            entries=[ProductionEntry.from_json(e) for e in data.get("entries", [])],
        )


@dataclass
class TradeGood:
    product: int
    amount: int  # the slot's amount (t)
    loading: bool


@dataclass
class TradeStation:
    id: int
    session_id: int
    island_id: int
    area_index: int
    session_guid: int
    owner: int  # participant (the player: 41)
    throw_overboard: bool = False
    wait_until_full: bool = False
    wait_until_empty: bool = False
    goods: list[TradeGood] = field(default_factory=list)

    @property
    def key(self) -> tuple[int, int, int]:
        """The area like ``AreaStatistics.key``."""
        return (self.session_guid, self.island_id, self.area_index)


@dataclass
class TradeRoute:
    id: int
    name: str
    folder: str
    errors: int  # major problems the route reports
    warnings: int  # minor problems
    ships: int
    lost_ships: int
    stations: list[TradeStation] = field(default_factory=list)


@dataclass
class ItemOffer:
    trader: int  # the trader's participant GUID
    items: list[int] = field(default_factory=list)


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def _unpack(self, fmt: str, size: int, default: Any) -> Any:
        if self.pos + size > len(self.data):
            self.pos = len(self.data)
            return default
        value = struct.unpack_from(fmt, self.data, self.pos)[0]
        self.pos += size
        return value

    @property
    def exhausted(self) -> bool:
        return self.pos >= len(self.data)

    def u8(self) -> int:
        return self._unpack("<B", 1, 0)

    def i32(self) -> int:
        return self._unpack("<i", 4, 0)

    def i64(self) -> int:
        return self._unpack("<q", 8, 0)

    def f32(self) -> float:
        return self._unpack("<f", 4, 0.0)

    def string(self) -> str:
        length = self.u8()
        if self.pos + length > len(self.data):
            self.pos = len(self.data)
            return ""
        raw = self.data[self.pos : self.pos + length]
        self.pos += length
        return decode_text(raw)


def _read_entry(r: Reader) -> ProductionEntry:
    entry = ProductionEntry(
        product=r.i32(),
        generation=r.f32(),
        consumption=r.f32(),
        delta=r.f32(),
        perfect_generation=r.f32(),
        perfect_consumption=r.f32(),
        buildings=r.i32(),
        maintenance=r.i32(),
        income=r.f32(),
        profit=r.i32(),
        summed_productivity=r.f32(),
        average_productivity=r.f32(),
    )
    for _ in range(max(0, r.i32())):
        guid, amount = r.i32(), r.i32()
        entry.workforce[guid] = entry.workforce.get(guid, 0) + amount
    for _ in range(max(0, r.i32())):
        guid, amount = r.i32(), r.i32()
        entry.buildings_by_guid[guid] = entry.buildings_by_guid.get(guid, 0) + amount
    return entry


def _read_route(r: Reader, route_id: int) -> TradeRoute:
    route = TradeRoute(route_id, r.string(), r.string(), r.i32(), r.i32(), r.i32(), r.i32())
    for _ in range(max(0, r.i32())):
        if r.exhausted:
            break
        station = TradeStation(r.i32(), r.u8(), r.u8(), r.u8(), r.i32(), r.i32())
        flags = r.u8()
        station.throw_overboard, station.wait_until_full, station.wait_until_empty = bool(flags & 1), bool(flags & 2), bool(flags & 4)
        for _ in range(max(0, r.i32())):
            if r.exhausted:
                break
            product, amount = r.i32(), r.i32()
            station.goods.append(TradeGood(product, amount, bool(r.u8() & 1)))
        route.stations.append(station)
    return route


@dataclass
class Message:
    type: MessageType
    version: int | None = None
    session_name: str | None = None
    area: AreaStatistics | None = None
    routes: list[TradeRoute] | None = None
    offers: list[ItemOffer] | None = None


def parse_message(payload: bytes) -> Message | None:
    """Parse one message payload (without the leading int32 size)."""
    if not payload:
        return None
    r = Reader(payload)
    try:
        kind = MessageType(r.u8())
    except ValueError:
        return None
    if kind == MessageType.VERSION:
        return Message(kind, version=r.i32())
    if kind == MessageType.SESSION_START:
        return Message(kind, session_name=r.string())
    if kind == MessageType.SESSION_END:
        return Message(kind)
    if kind == MessageType.TRADE_ROUTES:
        routes: list[TradeRoute] = []
        for _ in range(max(0, r.i32())):
            if r.exhausted:
                break
            routes.append(_read_route(r, r.i32()))
        return Message(kind, routes=routes)
    if kind == MessageType.ITEM_OFFERS:
        offers: list[ItemOffer] = []
        for _ in range(max(0, r.i32())):
            if r.exhausted:
                break
            trader = r.i32()
            offers.append(ItemOffer(trader, [r.i32() for _ in range(max(0, r.i32()))]))
        return Message(kind, offers=offers)
    session_id, island_id, area_index = r.u8(), r.u8(), r.u8()
    session_guid = r.i32()
    name = r.string()
    timestamp = r.i64()
    count = r.i32()
    entries = [_read_entry(r) for _ in range(max(0, count))]
    return Message(kind, area=AreaStatistics(session_id, island_id, area_index, session_guid, name, timestamp, entries))


def encode_area(area: AreaStatistics) -> bytes:
    """Inverse of parse_message for AreaProductionStatistics (used by tests and the replay writer)."""
    out = bytearray()
    out += struct.pack("<B", MessageType.AREA_PRODUCTION_STATISTICS)
    out += struct.pack("<BBB", area.session_id, area.island_id, area.area_index)
    out += struct.pack("<i", area.session_guid)
    name = area.area_name.encode("utf-8")[:255]
    out += struct.pack("<B", len(name)) + name
    out += struct.pack("<q", area.timestamp)
    out += struct.pack("<i", len(area.entries))
    for e in area.entries:
        out += struct.pack(
            "<ifffffiififf",
            e.product,
            e.generation,
            e.consumption,
            e.delta,
            e.perfect_generation,
            e.perfect_consumption,
            e.buildings,
            e.maintenance,
            e.income,
            e.profit,
            e.summed_productivity,
            e.average_productivity,
        )
        out += struct.pack("<i", len(e.workforce))
        for k, v in e.workforce.items():
            out += struct.pack("<ii", k, v)
        out += struct.pack("<i", len(e.buildings_by_guid))
        for k, v in e.buildings_by_guid.items():
            out += struct.pack("<ii", k, v)
    return struct.pack("<i", len(out)) + bytes(out)


def _string(text: str) -> bytes:
    raw = text.encode("utf-8")[:255]
    return struct.pack("<B", len(raw)) + raw


def encode_routes(routes: list[TradeRoute]) -> bytes:
    """A TradeRoutes message (protocol 3), for tests and the replay writer."""
    out = bytearray(struct.pack("<B", MessageType.TRADE_ROUTES))
    out += struct.pack("<i", len(routes))
    for route in routes:
        out += struct.pack("<i", route.id) + _string(route.name) + _string(route.folder)
        out += struct.pack("<iiiii", route.errors, route.warnings, route.ships, route.lost_ships, len(route.stations))
        for st in route.stations:
            out += struct.pack("<iBBBii", st.id, st.session_id, st.island_id, st.area_index, st.session_guid, st.owner)
            out += struct.pack("<B", int(st.throw_overboard) | int(st.wait_until_full) << 1 | int(st.wait_until_empty) << 2)
            out += struct.pack("<i", len(st.goods))
            for good in st.goods:
                out += struct.pack("<iiB", good.product, good.amount, int(good.loading))
    return struct.pack("<i", len(out)) + bytes(out)


def encode_offers(offers: list[ItemOffer]) -> bytes:
    """An ItemOffers message (protocol 3)."""
    out = bytearray(struct.pack("<B", MessageType.ITEM_OFFERS))
    out += struct.pack("<i", len(offers))
    for offer in offers:
        out += struct.pack("<ii", offer.trader, len(offer.items))
        for item in offer.items:
            out += struct.pack("<i", item)
    return struct.pack("<i", len(out)) + bytes(out)
