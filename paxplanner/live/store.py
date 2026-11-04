"""Keeps the latest statistics and a short history per island (area) and product."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

from paxplanner.live.protocol import AreaStatistics, ProductionEntry

HISTORY_LENGTH = 120  # samples per product and island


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


class StatisticsStore:
    def __init__(self) -> None:
        self.areas: dict[tuple[int, int, int], AreaState] = {}
        self.session_name: str | None = None

    def clear(self) -> None:
        self.areas.clear()

    def add(self, area: AreaStatistics) -> AreaState:
        state = self.areas.get(area.key)
        if state is None:
            state = AreaState(area.key, area.area_name, area.session_guid)
            self.areas[area.key] = state
        state.name = area.area_name or state.name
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
