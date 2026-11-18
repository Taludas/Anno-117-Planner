"""Keeps the latest statistics and a short history per island (area) and product."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from paxplanner.live.protocol import AreaStatistics, ItemOffer, Message, MessageType, ProductionEntry, TradeRoute

HISTORY_LENGTH = 120  # samples per product and island


def restore_name(live: str, known: Iterable[str]) -> str:
    """The game sends island names with every character outside ASCII replaced by "_" ("K_ln" for "Köln"). Where
    exactly one known name (from the plan: the savegame import's game name, the island's own name) fits that pattern,
    it is the real name; otherwise the name stays as sent."""
    if "_" not in live:
        return live
    fits = {
        name
        for name in known
        if len(name) == len(live) and all(a == b or (a == "_" and ord(b) > 127) for a, b in zip(live, name, strict=True))
    }
    return fits.pop() if len(fits) == 1 else live


@dataclass
class Sample:
    time: float
    generation: float
    consumption: float
    perfect_generation: float
    perfect_consumption: float


@dataclass
class AreaState:
    key: tuple[int, int, int]
    name: str
    session_guid: int
    latest: dict[int, ProductionEntry] = field(default_factory=dict)
    history: dict[int, deque[Sample]] = field(default_factory=dict)
    updated: float = 0.0

    @property
    def island_id(self) -> int:
        return self.key[1]

    @property
    def area_index(self) -> int:
        return self.key[2]


class StatisticsStore:
    def __init__(self) -> None:
        self.areas: dict[tuple[int, int, int], AreaState] = {}
        # whether the areas are the game's own figures (pipe, feed); a replay adds movement to its recorded values
        self.measured = True
        self.session_name: str | None = None
        self.known_names: Callable[[], Iterable[str]] = lambda: ()  # names to restore the game's "K_ln" from
        # protocol 3: the latest list of the player's trade routes and of the traders' item offers (each message
        # replaces the previous one)
        self.routes: list[TradeRoute] = []
        self.offers: list[ItemOffer] = []

    def clear(self) -> None:
        self.areas.clear()
        self.routes = []
        self.offers = []

    def add_data(self, message: Message) -> None:
        if message.type == MessageType.TRADE_ROUTES and message.routes is not None:
            self.routes = message.routes
        elif message.type == MessageType.ITEM_OFFERS and message.offers is not None:
            self.offers = message.offers

    def add(self, area: AreaStatistics) -> AreaState:
        name = restore_name(area.area_name, self.known_names())
        state = self.areas.get(area.key)
        if state is None:
            state = AreaState(area.key, name, area.session_guid)
            self.areas[area.key] = state
        state.name = name or state.name
        now = time.time()
        state.updated = now
        state.latest = {e.product: e for e in area.entries}
        for entry in area.entries:
            history = state.history.setdefault(entry.product, deque(maxlen=HISTORY_LENGTH))
            history.append(Sample(now, entry.generation, entry.consumption, entry.perfect_generation, entry.perfect_consumption))
        return state

    def sessions(self) -> dict[int, list[AreaState]]:
        result: dict[int, list[AreaState]] = {}
        for state in self.areas.values():
            result.setdefault(state.session_guid, []).append(state)
        for areas in result.values():
            areas.sort(key=lambda a: a.name.lower())
        return result

    def combined(self, keys: list[tuple[int, int, int]]) -> dict[int, ProductionEntry]:
        """Sum entries of several areas (productivity is averaged weighted by buildings)."""
        result: dict[int, ProductionEntry] = {}
        for key in keys:
            state = self.areas.get(key)
            if not state:
                continue
            for product, e in state.latest.items():
                agg = result.get(product)
                if agg is None:
                    agg = ProductionEntry(product)
                    result[product] = agg
                agg.generation += e.generation
                agg.consumption += e.consumption
                agg.delta += e.delta
                agg.perfect_generation += e.perfect_generation
                agg.perfect_consumption += e.perfect_consumption
                agg.buildings += e.buildings
                agg.maintenance += e.maintenance
                agg.income += e.income
                agg.profit += e.profit
                agg.summed_productivity += e.summed_productivity
                for k, v in e.workforce.items():
                    agg.workforce[k] = agg.workforce.get(k, 0) + v
                for k, v in e.buildings_by_guid.items():
                    agg.buildings_by_guid[k] = agg.buildings_by_guid.get(k, 0) + v
        for agg in result.values():
            agg.average_productivity = 100.0 * agg.summed_productivity / agg.buildings if agg.buildings else 0.0
        return result

    def combined_history(self, keys: list[tuple[int, int, int]], product: int) -> list[Sample]:
        """Element-wise sum of the newest samples of several areas (aligned from the end)."""
        series = [list(self.areas[k].history.get(product, ())) for k in keys if k in self.areas]
        series = [s for s in series if s]
        if not series:
            return []
        length = max(len(s) for s in series)
        result: list[Sample] = []
        for i in range(length):
            parts = [s[len(s) - length + i] for s in series if len(s) - length + i >= 0]
            result.append(
                Sample(
                    parts[-1].time,
                    sum(p.generation for p in parts),
                    sum(p.consumption for p in parts),
                    sum(p.perfect_generation for p in parts),
                    sum(p.perfect_consumption for p in parts),
                )
            )
        return result
