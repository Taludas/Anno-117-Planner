"""Starred items on offer: which of the items the player starred a trader newly offers (pipe protocol 3, ItemOffers).

Each ItemOffers message lists, per trader, the items the trader offers right now. ``OfferWatch`` remembers the last list
per trader and compares the next one with it: a starred item a trader did not offer before is *new* (it came in with a
restock, or came back after it was sold). A trader seen for the first time since the connection (or the savegame)
started has nothing to compare with: its starred items are *present*, reported once as "on offer now" and not as new.
A trader missing from a message keeps its last list, so its items don't count as new when it shows up again unchanged.

An item that leaves a trader's list and comes back soon after (rerolls in the game) is announced at most once per
``COOLDOWN`` seconds per trader. The game sends the offers (rerolls included) at its own interval, some minutes apart.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from paxplanner.live.protocol import ItemOffer

Pair = tuple[int, int]  # (trader, item)
COOLDOWN = 600.0  # s: the same item at the same trader is announced at most once in this time


@dataclass
class OfferHits:
    new: list[Pair] = field(default_factory=list)  # starred items a known trader newly offers
    present: list[Pair] = field(default_factory=list)  # starred items of traders seen for the first time

    def __bool__(self) -> bool:
        return bool(self.new or self.present)


class OfferWatch:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.seen: dict[int, set[int]] = {}
        self.announced: dict[Pair, float] = {}  # when an offer was last announced
        self.clock = clock

    def reset(self) -> None:
        """A new connection or savegame: the next lists are compared with nothing."""
        self.seen.clear()
        self.announced.clear()

    def update(self, offers: Iterable[ItemOffer], starred: set[int]) -> OfferHits:
        hits = OfferHits()
        now = self.clock()
        for offer in offers:
            items = set(offer.items)
            before = self.seen.get(offer.trader)
            for item in sorted(items & starred):
                pair = (offer.trader, item)
                if before is not None and item in before:
                    continue
                last = self.announced.get(pair)
                if last is not None and now - last < COOLDOWN:
                    continue  # back again soon after its notice
                self.announced[pair] = now
                (hits.present if before is None else hits.new).append(pair)
            self.seen[offer.trader] = items
        return hits
