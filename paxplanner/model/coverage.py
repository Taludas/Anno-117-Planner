"""How many residences a single building covers in an ideal street grid.

Layout: blocks of 2 rows x ``block_length`` residences, separated by 1-tile streets (horizontal streets
between every block row, vertical streets after every block). The public building sits in the middle of
the grid, touching a street crossing with its top-left corner. A residence is supplied when one of the
street tiles next to it is reachable from the building within the building's street distance (counted in
street tiles, like the in-game street range). Production buildings and granaries reach a circle around their centre
instead (``radius``): a residence counts when its centre lies in the circle. A building that is not square can stand
in two ways (``best_coverage``: turned by 180 degrees it covers the same).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache


@dataclass
class Coverage:
    houses: int
    house_tiles: int
    street_tiles: int
    building_tiles: int
    bounds: tuple[int, int, int, int]  # min x, min y, max x, max y (tiles, inclusive)
    house_rects: list[tuple[int, int, int, int, bool]] = field(default_factory=list)  # x, y, w, h, supplied
    streets: dict[tuple[int, int], int] = field(default_factory=dict)  # street tile -> distance
    building: tuple[int, int, int, int] = (0, 0, 0, 0)
    radius: float | None = None  # circle around the building's centre (instead of the street range)

    @property
    def tiles(self) -> int:
        return self.house_tiles + self.street_tiles + self.building_tiles


@lru_cache(maxsize=512)
def coverage(
    street_distance: float, house_w: int, house_h: int, block_length: int, building_w: int, building_h: int, radius: float | None = None
) -> Coverage:
    """The residences a building reaches: along the streets, or with ``radius`` in a circle around its centre."""
    distance = max(0, int(street_distance if radius is None else radius + 1))
    house_w, house_h = max(1, house_w), max(1, house_h)
    block_length = max(1, block_length)
    period_x = block_length * house_w + 1
    period_y = 2 * house_h + 1
    reach = distance + max(period_x, period_y) * 2 + max(building_w, building_h)
    lo, hi = -reach, reach + max(building_w, building_h)

    def is_street(x: int, y: int) -> bool:
        return x % period_x == 0 or y % period_y == 0

    building = (1, 1, building_w, building_h)

    def in_building(x: int, y: int) -> bool:
        return 1 <= x <= building_w and 1 <= y <= building_h

    # start: street tiles touching the building
    start: list[tuple[int, int]] = []
    for x in range(building_w + 2):
        for y in range(building_h + 2):
            if in_building(x, y) or not is_street(x, y):
                continue
            if any(in_building(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                start.append((x, y))

    dist: dict[tuple[int, int], int] = {}
    queue: deque[tuple[int, int]] = deque()
    for tile in start:
        dist[tile] = 0
        queue.append(tile)
    centre_x, centre_y = 1 + building_w / 2, 1 + building_h / 2

    def in_circle(x0: int, y0: int) -> bool:
        """The residence's centre lies in the circle."""
        return (x0 + house_w / 2 - centre_x) ** 2 + (y0 + house_h / 2 - centre_y) ** 2 <= (radius or 0.0) ** 2

    while queue:
        x, y = queue.popleft()
        d = dist[(x, y)]
        if d >= distance:
            continue
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if lo <= nx <= hi and lo <= ny <= hi and is_street(nx, ny) and not in_building(nx, ny) and (nx, ny) not in dist:
                dist[(nx, ny)] = d + 1
                queue.append((nx, ny))

    houses: list[tuple[int, int, int, int, bool]] = []
    block_lo_x, block_hi_x = lo // period_x, hi // period_x
    block_lo_y, block_hi_y = lo // period_y, hi // period_y
    for bx in range(block_lo_x, block_hi_x + 1):
        for by in range(block_lo_y, block_hi_y + 1):
            for row in range(2):
                for k in range(block_length):
                    x0 = bx * period_x + 1 + k * house_w
                    y0 = by * period_y + 1 + row * house_h
                    if any(in_building(x, y) for x in range(x0, x0 + house_w) for y in range(y0, y0 + house_h)):
                        continue
                    neighbours = (
                        [(x, y0 - 1) for x in range(x0, x0 + house_w)]
                        + [(x, y0 + house_h) for x in range(x0, x0 + house_w)]
                        + [(x0 - 1, y) for y in range(y0, y0 + house_h)]
                        + [(x0 + house_w, y) for y in range(y0, y0 + house_h)]
                    )
                    supplied = in_circle(x0, y0) if radius is not None else any(n in dist for n in neighbours)
                    houses.append((x0, y0, house_w, house_h, supplied))

    supplied_houses = [h for h in houses if h[4]]
    if supplied_houses:
        min_x = min(min(h[0] for h in supplied_houses), building[0]) - 1
        min_y = min(min(h[1] for h in supplied_houses), building[1]) - 1
        max_x = max(max(h[0] + h[2] - 1 for h in supplied_houses), building[0] + building_w - 1) + 1
        max_y = max(max(h[1] + h[3] - 1 for h in supplied_houses), building[1] + building_h - 1) + 1
    else:
        min_x, min_y, max_x, max_y = 0, 0, building_w + 1, building_h + 1
    street_tiles = sum(1 for x in range(min_x, max_x + 1) for y in range(min_y, max_y + 1) if is_street(x, y) and not in_building(x, y))
    if radius is not None:  # all streets of the picture (the BFS above only matters for the street range)
        dist = {(x, y): 0 for x in range(min_x, max_x + 1) for y in range(min_y, max_y + 1) if is_street(x, y) and not in_building(x, y)}
    visible = [
        h
        for h in houses
        if h[0] + h[2] >= min_x - period_x and h[0] <= max_x + period_x and h[1] + h[3] >= min_y - period_y and h[1] <= max_y + period_y
    ]
    return Coverage(
        houses=len(supplied_houses),
        house_tiles=len(supplied_houses) * house_w * house_h,
        street_tiles=street_tiles,
        building_tiles=building_w * building_h,
        bounds=(min_x, min_y, max_x, max_y),
        house_rects=visible,
        streets=dist,
        building=building,
        radius=radius,
    )


def best_coverage(
    street_distance: float, house_w: int, house_h: int, block_length: int, building_w: int, building_h: int, radius: float | None = None
) -> Coverage:
    """The building's rotation that reaches the most residences (the grid is not square: it can matter)."""
    result = coverage(street_distance, house_w, house_h, block_length, building_w, building_h, radius)
    if building_w != building_h:
        turned = coverage(street_distance, house_w, house_h, block_length, building_h, building_w, radius)
        if turned.houses > result.houses:
            return turned
    return result
