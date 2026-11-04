"""Discovery tree (research) planning: layout of the in-game tree, unlock rules, routes and queue costs.

The game places every category at its position and its techs on a hex grid of flat-top tiles (odd columns half a
row lower). A tech can be researched once a neighbouring tech of its category is researched; the first techs of a
category (``toCategory``, e.g. the entry gate) need no neighbour. Gates are not researched: they open once their
condition is met (the player marks them as unlocked). Repeatable techs get more expensive with every research:
cost = knowledge * repeatFactor ** (times researched) * research speed (difficulty setting).
"""

from __future__ import annotations

import heapq
import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from paxplanner.model.gamedata import GameData


def neighbor_cells(x: int, y: int) -> list[tuple[int, int]]:
    """The six neighbours of a flat-top hex cell (odd columns shifted down by half a row)."""
    if x % 2:
        offsets = [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, 1), (1, 1)]
    else:
        offsets = [(0, -1), (0, 1), (-1, -1), (1, -1), (-1, 0), (1, 0)]
    return [(x + dx, y + dy) for dx, dy in offsets]


@dataclass
class QueueEntry:
    tech: int
    repeat: int  # how often the tech was researched before this entry (repeatable techs)
    cost: float
    total: float  # knowledge needed up to and including this entry
    valid: bool  # a neighbour is researched / queued before (or the tech starts its category)
    gates: list[int] = field(default_factory=list)  # locked gates this entry needs to be opened first


class ResearchTree:
    def __init__(self, data: GameData):
        self.data = data
        self.speed = 1.0  # research speed of the difficulty settings (cost factor)
        self.techs: dict[int, dict[str, Any]] = {g: t for g, t in data.techs.items() if "x" in t and t.get("category")}
        # first gate of every category: always open (its condition is shown on the category), not drawn
        self.entry_gates: set[int] = {g for g, t in self.techs.items() if t.get("entry")}
        layout = data.tech_layout
        self.tile_width = float(layout.get("tileWidth", 134.0))
        self.tile_height = float(layout.get("tileHeight", 155.0))
        cells: dict[tuple[int, int, int], int] = {(t["category"], t["x"], t["y"]): g for g, t in self.techs.items()}
        self.neighbors: dict[int, list[int]] = {
            g: [cells[(t["category"], *cell)] for cell in neighbor_cells(t["x"], t["y"]) if (t["category"], *cell) in cells]
            for g, t in self.techs.items()
        }

    # ------------------------------------------------------------------ layout

    def position(self, tech: int) -> tuple[float, float]:
        """Centre of a tech in tree pixels (category position + hex grid)."""
        t = self.techs[tech]
        category = self.data.tech_categories.get(t["category"]) or {}
        x = float(category.get("x", 0.0)) + t["x"] * self.tile_width
        y = float(category.get("y", 0.0)) + (t["y"] + (0.5 if t["x"] % 2 else 0.0)) * self.tile_height
        return x, y

    def edges(self) -> list[tuple[int, int]]:
        return [(a, b) for a, others in self.neighbors.items() for b in others if a < b]

    # ------------------------------------------------------------------ rules

    def is_gate(self, tech: int) -> bool:
        return bool(self.techs[tech].get("gate"))

    def is_start(self, tech: int) -> bool:
        """First techs of a category: researchable / openable without a researched neighbour."""
        return bool(self.techs[tech].get("toCategory"))

    def reachable(self, tech: int, have: set[int]) -> bool:
        return self.is_start(tech) or any(n in have or n in self.entry_gates for n in self.neighbors.get(tech, []))

    def entry_gate(self, category: int) -> dict[str, Any] | None:
        return next((self.techs[g] for g in self.entry_gates if self.techs[g]["category"] == category), None)

    def cost(self, tech: int, repeat: int = 0) -> float:
        t = self.techs[tech]
        if t.get("gate"):
            return 0.0
        factor = float(t.get("repeatFactor") or 1.0) if t.get("repeatable") else 1.0
        return float(t.get("knowledge") or 0.0) * factor**repeat * self.speed

    def _step(self, tech: int) -> float:
        """Route weight: the knowledge, slightly more for discoveries with an extra condition (equally cheap
        routes without conditions win)."""
        cost = self.cost(tech)
        return cost * 1.001 + 1.0 if self.techs[tech].get("condition") else cost

    def route(self, target: int, have: set[int]) -> list[int]:
        """Cheapest chain of techs (by knowledge) that makes ``target`` researchable, ending with ``target``.
        Gates on the way are part of the route (they cost nothing but have to be opened)."""
        if target in have and not self.techs[target].get("repeatable"):
            return []
        if target in have:  # repeatable, already researched: just once more
            return [target]
        category = self.techs[target]["category"]
        best: dict[int, float] = {}
        previous: dict[int, int | None] = {}
        heap: list[tuple[float, int]] = []
        for tech, t in self.techs.items():
            if t["category"] == category and tech not in have and tech not in self.entry_gates and self.reachable(tech, have):
                best[tech] = self._step(tech)
                previous[tech] = None
                heapq.heappush(heap, (best[tech], tech))
        while heap:
            cost, tech = heapq.heappop(heap)
            if cost > best.get(tech, math.inf):
                continue
            if tech == target:
                break
            for neighbor in self.neighbors.get(tech, []):
                if neighbor in have or neighbor in self.entry_gates:
                    continue
                total = cost + self._step(neighbor)
                if total < best.get(neighbor, math.inf):
                    best[neighbor] = total
                    previous[neighbor] = tech
                    heapq.heappush(heap, (total, neighbor))
        if target not in previous:
            return [target]
        path = [target]
        while previous[path[-1]] is not None:
            path.append(previous[path[-1]])  # type: ignore[arg-type]
        return list(reversed(path))

    def _gate_on_the_way(self, tech: int, have: set[int]) -> int | None:
        """A locked gate next to ``tech`` that could be opened (it is reachable itself)."""
        for neighbor in self.neighbors.get(tech, []):
            if self.is_gate(neighbor) and neighbor not in have and neighbor not in self.entry_gates and self.reachable(neighbor, have):
                return neighbor
        return None

    def evaluate(self, queue: list[int], researched: set[int], counts: dict[int, int]) -> list[QueueEntry]:
        """Cost, running total and validity of every queue entry (repeatables get more expensive each time).
        Locked gates the queue passes are assumed open (they are listed as conditions of the entry)."""
        have = set(researched)
        times: Counter[int] = Counter({t: max(1, counts.get(t, 1)) for t in researched if self.techs.get(t, {}).get("repeatable")})
        total = 0.0
        entries: list[QueueEntry] = []
        for tech in queue:
            if tech not in self.techs or self.is_gate(tech):
                continue
            gates: list[int] = []
            valid = self.reachable(tech, have)
            if not valid:
                gate = self._gate_on_the_way(tech, have)
                if gate is not None:
                    gates.append(gate)
                    have.add(gate)
                    valid = True
            repeat = times[tech]
            cost = self.cost(tech, repeat)
            total += cost
            entries.append(QueueEntry(tech, repeat, cost, total, valid, gates))
            have.add(tech)
            times[tech] += 1
        return entries

    @staticmethod
    def requirements(entries: list[QueueEntry], techs: dict[int, dict[str, Any]]) -> list[int]:
        """Gates to open and queued techs with an extra condition, in queue order (no duplicates)."""
        result: list[int] = []
        for entry in entries:
            for gate in entry.gates:
                if gate not in result:
                    result.append(gate)
            if techs[entry.tech].get("condition") and entry.tech not in result:
                result.append(entry.tech)
        return result


def format_minutes(minutes: float) -> str:
    """1d 3h 20m / 3h 20m / 20m."""
    if not math.isfinite(minutes):
        return "∞"
    total = round(minutes)
    days, rest = divmod(total, 24 * 60)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h {mins:02d}m"
    if hours:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"
