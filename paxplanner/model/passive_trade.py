"""What the passive trade of an NPC trader or governor brings each island.

How the game works: a trader has a fleet that grows with the game phase. Every ship tours all of the player's islands
in the trader's regions, one harbour after the other, then returns to the trader's harbour and starts again. At every
docking a ship spends up to its budget on the goods set in the budget screen. So an island sees a ship of the trader
every (round time / ships) minutes and receives the goods of one budget each time.

The round is measured (Corners, Large, Latium, Prophecies of Ash, every island settled, a good on buy everywhere): from a
trader's first docking at a harbour to its return took 1 h 2 min 6 s. Other rounds scale with the islands and a detour
(harbours on far coasts). The game's statistics show the real time between visits: a value entered from there replaces
the estimate.

The trader's stock limits this: one docking takes at most what the stock holds, and all dockings together at most what
refills.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from paxplanner.model.project import PassiveTrade

REFERENCE_ROUND_MINUTES = 62.1  # 1:02:06
REFERENCE_ISLANDS = 23  # Corners, Large, Latium with Prophecies of Ash: 14 + 4 starting + 4 volcanic islands + Cinis


@dataclass
class GoodEstimate:
    product: int
    per_visit: float  # tons at one docking
    per_minute: float  # t/min per island
    limited: bool  # the trader's stock gives less than the budget would buy


def round_minutes(islands: int, detour: float = 100.0) -> float:
    """One ship's round over ``islands`` harbours; 100 % detour = as measured."""
    return REFERENCE_ROUND_MINUTES / REFERENCE_ISLANDS * max(1, islands) * detour / 100.0


def visit_minutes(ships: int, islands: int, detour: float = 100.0) -> float:
    """Minutes between two ships of the trader at one island."""
    return round_minutes(islands, detour) / max(1, ships)


def estimate(
    tons: dict[int, float],
    refill: dict[int, float | None],
    limits: dict[int, float | None],
    islands: int,
    minutes: float,
) -> list[GoodEstimate]:
    """Per good: ``tons`` a ship buys at a docking; ``refill``: t/min the trader's stock refills (None: no limit, missing:
    not on offer); ``limits``: the most the stock holds (None: no limit); ``minutes`` between two visits at an island."""
    islands = max(1, islands)
    result: list[GoodEstimate] = []
    for product, wanted in tons.items():
        if product not in refill:
            result.append(GoodEstimate(product, 0.0, 0.0, True))
            continue
        per_visit = wanted
        limit = limits.get(product)
        if limit is not None:
            per_visit = min(per_visit, limit)
        per_minute = per_visit / minutes if minutes > 0 else 0.0
        rate = refill[product]
        if rate is not None:
            per_minute = min(per_minute, rate / islands)
        visit = per_minute * minutes
        result.append(GoodEstimate(product, visit, per_minute, visit < wanted - 1e-9))
    return result


def trade_rates(entry: PassiveTrade, islands: int, detour: float, manual: float | None) -> list[GoodEstimate]:
    """What a sent trade brings one island of ``islands``: with the time between visits entered from the game's
    statistics, else the round the fleet sails."""
    minutes = manual or visit_minutes(entry.ships, islands, detour)
    return estimate(entry.tons, entry.refill, entry.limits, islands, minutes)
