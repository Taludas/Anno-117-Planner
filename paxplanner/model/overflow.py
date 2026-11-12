"""Goods overflow and rats in Aegyptus (DLC03): the overflow of an island and its risk of rats.

Granaries and the Aegyptian depot store agricultural goods above the Kontor's storage. Everything above the Kontor's
storage is the base overflow; the game weighs it with the mean risk multiplier of the island's overflow storages
(Capacious Granary 0.2, Large Granary 0.75, Granary and depot 1). Pest Control (-1 % per research) and the cat
specialists lower the multiplier of the granaries they reach; the depot keeps 1.

    overflow = sum over the goods of max(0, stock - Kontor storage) x mean multiplier
    risk     = chance of the threat level the overflow reached x mean multiplier

Checked in the game (1.5 beta, Easy): 3,688 t above a Grand River Post, 8 Capacious Granaries + 1 depot -> mean
(8 x 0.2 + 1) / 9 = 0.289 -> overflow 1,065, risk 50 % x 0.289 = 14 %. Reductions of research and items add up
(percent of the building's multiplier, never below 0).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field


@dataclass
class StorageGroup:
    """Overflow storages of one kind that share the same reductions."""

    multiplier: float  # the building's own risk multiplier (1 for the depot)
    count: int
    reduction: float = 0.0  # percent from research and items (only for buildings they reach)
    storage: float = 0.0  # tons per good

    @property
    def effective(self) -> float:
        return max(0.0, self.multiplier * (1.0 - self.reduction / 100.0))


@dataclass
class Level:
    threshold: float
    chance: float  # percent


@dataclass
class Result:
    base: float  # tons above the Kontor's storage
    factor: float  # mean multiplier of the overflow storages
    overflow: float
    level: int  # 0: no threat, 1..: the levels reached
    chance: float  # percent of the level reached
    risk: float  # percent: chance x factor
    over_capacity: list[int] = field(default_factory=list)  # goods (indices) above what the island can store


def base_overflow(stocks: Iterable[float], regular: float) -> float:
    return sum(max(0.0, stock - regular) for stock in stocks)


def storage_factor(groups: Sequence[StorageGroup]) -> float:
    """Mean multiplier of all overflow storages (1 without any: then nothing can overflow)."""
    total = sum(g.count for g in groups)
    if total <= 0:
        return 1.0
    return sum(g.count * g.effective for g in groups) / total


def threat_level(overflow: float, levels: Sequence[Level]) -> int:
    return sum(1 for level in levels if overflow >= level.threshold)


def capacity(regular: float, groups: Sequence[StorageGroup]) -> float:
    """Tons per overflowing good the island can store."""
    return regular + sum(g.count * g.storage for g in groups)


def evaluate(stocks: Sequence[float], regular: float, groups: Sequence[StorageGroup], levels: Sequence[Level]) -> Result:
    base = base_overflow(stocks, regular)
    factor = storage_factor(groups)
    overflow = base * factor
    level = threat_level(overflow, levels)
    chance = levels[level - 1].chance if level else 0.0
    limit = capacity(regular, groups)
    over = [index for index, stock in enumerate(stocks) if stock > limit]
    return Result(base, factor, overflow, level, chance, chance * factor, over)


def base_until(threshold: float, factor: float) -> float | None:
    """Base overflow (tons above the Kontor) at which the overflow reaches ``threshold``."""
    return threshold / factor if factor > 0 else None


def extra_needed(base: float, groups: Sequence[StorageGroup], extra: StorageGroup, threshold: float, limit: int = 200) -> int | None:
    """How many more buildings like ``extra`` bring the overflow below ``threshold`` (None: not within ``limit``)."""
    for count in range(limit + 1):
        added = [*groups, StorageGroup(extra.multiplier, count, extra.reduction, extra.storage)]
        if base * storage_factor(added) < threshold:
            return count
    return None
