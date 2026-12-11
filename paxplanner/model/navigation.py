"""Path finding for ships in Aegyptus: the Nile delta is a maze of channels, so a straight line between two islands is
useless there. The navigation grid (``maps.json`` -> ``egypt.navigation``, built from the Seed Finder's island tiles) holds
water / land and the open sea in 8 unit cells; the river flows from the Nile's entry in the south-west to the sea in the
north-east (downstream = growing distance along the water from the entry).

A path's time is found with Dijkstra on the grid (8 directions). On river cells the current decides the speed: moving
downstream the ship gets its "along the current" factor, upstream its "against" factor, across the current neither. On the
open sea the wind decides, as everywhere else (averaged over all wind directions, see ``ShipStats.wind_factor``).
"""

from __future__ import annotations

import base64
import heapq
import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

SQRT2 = math.sqrt(2.0)
# Calibrated with timed runs in the delta (L03 <-> L09, Nile Skiff / Nile Galley / Trireme, up and down the river, and a
# Trireme from the border point up to Thebes): the channels rarely run straight along the flow, so the current works
# with ~83 % of its nominal effect downstream and ~88 % upstream, and turns and narrows cost ~12 % of the speed on the
# river. With these all timings match within 6 %.
CURRENT_ALIGNMENT = 0.835
CURRENT_ALIGNMENT_UPSTREAM = 0.88
RIVER_EFFICIENCY = 0.876
# Ships leave and enter Aegyptus only at fixed border points (seen in game, the y of the point on the north-east edge),
# taking the one nearest along the water. A loaded Trireme from Thebes to the point east of M03 needed 7:50 in game.
EXIT_POINTS = {"NorthEast": (585, 1120, 1657)}
EXIT_WIDTH = 24  # map units around a border point
# alternative channels: the cells of a found path (and CHANNEL_WIDTH cells around them) cost CHANNEL_PENALTY times
# more, except near the start and the end; another path counts when it has CHANNEL_MIN_NEW cells of its own
CHANNEL_PENALTY = 4.0
CHANNEL_WIDTH = 5
CHANNEL_FREE = 10
CHANNEL_MIN_NEW = 25
_STEPS = (
    (1, 0, 1.0, 1),
    (-1, 0, 1.0, 1),
    (0, 1, 1.0, 1),
    (0, -1, 1.0, 1),
    (1, 1, SQRT2, 2),
    (1, -1, SQRT2, 2),
    (-1, 1, SQRT2, 2),
    (-1, -1, SQRT2, 2),
)


def _bits(text: str, count: int) -> list[bool]:
    data = base64.b64decode(text)
    return [bool(data[i // 8] & (1 << (i % 8))) for i in range(count)]


@dataclass
class PathResult:
    time: float  # seconds at a speed of 1 map unit per second (divide by the ship's speed)
    length: float  # map units
    cells: list[int] = field(default_factory=list)  # from start to end

    def points(self, cell: int, size: int) -> list[tuple[float, float]]:
        """Map coordinates of the path (cell centres)."""
        return [((c % size + 0.5) * cell, (c // size + 0.5) * cell) for c in self.cells]


class Navigation:
    def __init__(self, nav: dict[str, Any]):
        self.cell = int(nav["cell"])
        self.size = int(nav["size"])
        count = self.size * self.size
        self.water = _bits(nav["water"], count)
        self.sea = _bits(nav["sea"], count)
        self.harbours = {name: [y * self.size + x for x, y in cells] for name, cells in (nav.get("harbours") or {}).items()}
        self.flow = self._flow(nav.get("source") or {"x": [0, 600], "y": [0, 600]})
        self._cache: dict[tuple[Any, ...], PathResult | None] = {}

    def _flow(self, source: dict[str, list[int]]) -> list[int]:
        """Distance along the water from the Nile's entry (border cells in the source area) - downstream grows."""
        n = self.size
        flow = [-1] * (n * n)
        queue: deque[int] = deque()
        for y in range(n):
            for x in range(n):
                i = y * n + x
                if (
                    self.water[i]
                    and (x == 0 or y == 0)
                    and source["x"][0] <= x * self.cell <= source["x"][1]
                    and source["y"][0] <= y * self.cell <= source["y"][1]
                ):
                    flow[i] = 0
                    queue.append(i)
        while queue:
            i = queue.popleft()
            x, y = i % n, i // n
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < n and 0 <= ny < n:
                    j = ny * n + nx
                    if self.water[j] and flow[j] < 0:
                        flow[j] = flow[i] + 1
                        queue.append(j)
        return flow

    def edge_cells(self, direction: str | None, low: float, high: float) -> list[int]:
        """Water cells at the map edge ships leave by (NorthEast = x at its maximum, NorthWest = y, ...)."""
        n = self.size
        top = min(n - 1, int(high // self.cell) - 1)
        bottom = max(0, int(low // self.cell))
        lines = {
            "NorthEast": [(top, y) for y in range(n)],
            "NorthWest": [(x, top) for x in range(n)],
            "SouthEast": [(x, bottom) for x in range(n)],
            "SouthWest": [(bottom, y) for y in range(n)],
        }.get(direction or "", [])
        return [y * n + x for x, y in lines if self.water[y * n + x]]

    def water_near(self, x: float, y: float, reach: float = 160.0) -> list[int]:
        """Water cells around a map position (a third party's or raider's island without harbour stretches): those
        within ``reach`` map units, the reach doubled until some are found (at most four times)."""
        n = self.size
        for _ in range(4):
            radius = int(reach // self.cell) + 1
            cx, cy = int(x // self.cell), int(y // self.cell)
            cells = [
                yy * n + xx
                for yy in range(max(0, cy - radius), min(n, cy + radius + 1))
                for xx in range(max(0, cx - radius), min(n, cx + radius + 1))
                if self.water[yy * n + xx] and math.hypot((xx + 0.5) * self.cell - x, (yy + 0.5) * self.cell - y) <= reach
            ]
            if cells:
                return cells
            reach *= 2
        return []

    def exit_cells(self, direction: str | None, low: float, high: float, start: list[int]) -> list[int]:
        """Edge cells the ships use to leave / enter by ``direction``: the border point nearest along the water from
        ``start`` (all edge water cells for directions without known points)."""
        edge = self.edge_cells(direction, low, high)
        points = EXIT_POINTS.get(direction or "")
        if not points or not start:
            return edge
        best: tuple[float, list[int]] | None = None
        for point in points:
            cells = [c for c in edge if abs((c // self.size + 0.5) * self.cell - point) <= EXIT_WIDTH]
            found = self.path(start, cells, 1.0, 1.0, 1.0 / RIVER_EFFICIENCY) if cells else None  # plain length
            if found is not None and (best is None or found.length < best[0]):
                best = (found.length, cells)
        return best[1] if best else edge

    def path(
        self, sources: list[int], targets: list[int], along: float, against: float, sea: float, via: int | None = None
    ) -> PathResult | None:
        """Fastest path; ``along`` / ``against``: speed factors with / against the river current, ``sea``: time factor
        per unit on the open sea (wind); ``via``: a water cell the path has to pass (the channel the player saw the
        ships take). Cached per input."""
        if not sources or not targets:
            return None
        if via is not None:
            if not (0 <= via < len(self.water)) or not self.water[via]:
                return self.path(sources, targets, along, against, sea)
            first = self.path(sources, [via], along, against, sea)
            second = self.path([via], targets, along, against, sea)
            if first is None or second is None:
                return None
            return PathResult(first.time + second.time, first.length + second.length, first.cells + second.cells[1:])
        key = (tuple(sorted(sources)), tuple(sorted(targets)), round(along, 4), round(against, 4), round(sea, 4))
        if key not in self._cache:
            self._cache[key] = self._dijkstra(sources, set(targets), along, against, sea)
        return self._cache[key]

    def alternatives(
        self, sources: list[int], targets: list[int], along: float, against: float, sea: float, count: int = 3
    ) -> list[tuple[int | None, PathResult]]:
        """The fastest path (via None) and up to ``count`` - 1 clearly different ones through other channels, each with
        the cell it passes (``via``) - fastest first. Found by making the channels already used expensive."""
        best = self.path(sources, targets, along, against, sea)
        if best is None:
            return []
        n = self.size
        found: list[tuple[int | None, PathResult]] = [(None, best)]
        ends = {best.cells[0], best.cells[-1]}

        def near(cells: list[int], reach: int) -> set[int]:
            result: set[int] = set()
            for c in cells:
                x, y = c % n, c // n
                for dx in range(-reach, reach + 1):
                    for dy in range(-reach, reach + 1):
                        if 0 <= x + dx < n and 0 <= y + dy < n:
                            result.add((y + dy) * n + x + dx)
            return result

        # the stretches at the harbours and the border points are the same for every channel
        free = near(list(ends), CHANNEL_FREE)
        used = near(best.cells, CHANNEL_WIDTH)
        for _ in range(count * 2):
            if len(found) >= count:
                break
            penalty = frozenset(used - free)
            other = self._dijkstra(sources, set(targets), along, against, sea, penalty)
            if other is None:
                break
            new = [c for c in other.cells if c not in used and c not in free]
            if len(new) < CHANNEL_MIN_NEW:
                break
            via = new[len(new) // 2]
            route = self.path(sources, targets, along, against, sea, via)
            if route is not None:
                found.append((via, route))
            used |= near(other.cells, CHANNEL_WIDTH)
        return sorted(found, key=lambda entry: entry[1].time)

    def _dijkstra(
        self,
        sources: list[int],
        targets: set[int],
        along: float,
        against: float,
        sea: float,
        penalty: frozenset[int] | None = None,
    ) -> PathResult | None:
        n = self.size
        cell = self.cell
        # A*: the straight distance to the box around the targets at the cheapest time per map unit any water cell can
        # have (open sea or the fastest river stretch) never overestimates, so the fastest time is the same as a plain
        # Dijkstra's, found while searching far fewer cells
        fastest = max(1.0, 1.0 + (along - 1.0) * CURRENT_ALIGNMENT, 1.0 + (against - 1.0) * CURRENT_ALIGNMENT_UPSTREAM)
        per_unit = min(sea, 1.0 / (max(fastest, 0.05) * RIVER_EFFICIENCY)) * cell
        tx = [t % n for t in targets]
        ty = [t // n for t in targets]
        if not tx:
            return None
        x0, x1, y0, y1 = min(tx), max(tx), min(ty), max(ty)

        def estimate(c: int) -> float:
            x, y = c % n, c // n
            dx = x0 - x if x < x0 else x - x1 if x > x1 else 0
            dy = y0 - y if y < y0 else y - y1 if y > y1 else 0
            return math.hypot(dx, dy) * per_unit

        best: dict[int, float] = {}
        previous: dict[int, int] = {}
        length: dict[int, float] = {}
        done: set[int] = set()
        heap: list[tuple[float, int]] = []
        for s in sources:
            if self.water[s]:
                best[s] = 0.0
                length[s] = 0.0
                heap.append((estimate(s), s))
        heapq.heapify(heap)
        while heap:
            _, i = heapq.heappop(heap)
            if i in done:
                continue
            done.add(i)
            time = best[i]
            if i in targets:
                cells = [i]
                while cells[-1] in previous:
                    cells.append(previous[cells[-1]])
                return PathResult(time, length[i], cells[::-1])
            x, y = i % n, i // n
            for dx, dy, distance, flow_steps in _STEPS:
                nx, ny = x + dx, y + dy
                if not (0 <= nx < n and 0 <= ny < n):
                    continue
                j = ny * n + nx
                if not self.water[j]:
                    continue
                if flow_steps == 2 and not (self.water[y * n + nx] and self.water[ny * n + x]):
                    continue  # no corner cutting through land
                step = distance * cell
                if self.sea[j] or self.flow[j] < 0 or self.flow[i] < 0:
                    cost = step * sea
                else:
                    c = max(-1.0, min(1.0, (self.flow[j] - self.flow[i]) / flow_steps))
                    c *= CURRENT_ALIGNMENT if c >= 0 else CURRENT_ALIGNMENT_UPSTREAM
                    factor = 1.0 + (along - 1.0) * c if c >= 0 else 1.0 + (against - 1.0) * -c
                    cost = step / (max(factor, 0.05) * RIVER_EFFICIENCY)
                if penalty and j in penalty:
                    cost *= CHANNEL_PENALTY
                total = time + cost
                if total < best.get(j, math.inf):
                    best[j] = total
                    previous[j] = i
                    length[j] = length[i] + step
                    heapq.heappush(heap, (total + estimate(j), j))
        return None


_NAVIGATION: dict[int, Navigation | None] = {}


def navigation(data: Any) -> Navigation | None:
    """The Aegyptus navigation grid of the game data (None without the grid)."""
    key = id(data.maps)
    if key not in _NAVIGATION:
        nav = (data.maps.get("egypt") or {}).get("navigation")
        _NAVIGATION[key] = Navigation(nav) if nav else None
    return _NAVIGATION[key]
