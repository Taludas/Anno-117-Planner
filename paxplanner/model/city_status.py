"""City status values the game applies to every residence of an island.

Each status has three attribute sets: Regional, Mixed and Roman (in Latium all three are the same). The island's
romanization picks the blend: 0 % = Regional, 50 % = Mixed, 100 % = Roman, linear in between. Between two statuses
the game adds the progress towards the next one: value + progress x (value of the next status - value).

Checked against the game (Aegyptus): status XII, 21,471 inhabitants, 26 % romanization and status XI, 18,816
inhabitants, 55 % romanization - every attribute within 0.1 (models that stay Mixed above 50 % or blend Regional
straight to Roman are off by 0.5 to 4.6).

The romanization of an island: the points of its Roman residences, buildings and patron devotion against those of the
regional ones (Mercator 2 points per residence, Smith 2, patrons 0.1 per devotion, ...).
"""

from __future__ import annotations

from typing import Any


def set_weights(romanization: float) -> dict[str, float]:
    """Weights of the three sets for a romanization share (0..1)."""
    r = max(0.0, min(1.0, romanization))
    if r <= 0.5:
        return {"Regional": 1.0 - 2.0 * r, "Mixed": 2.0 * r}
    return {"Mixed": 2.0 - 2.0 * r, "Roman": 2.0 * r - 1.0}


def blended(status: dict[str, Any] | None, region: str | None, romanization: float) -> dict[str, float]:
    """Attribute values of a status for the island's romanization (Latium: its one set)."""
    if not status:
        return {}
    sets: dict[str, dict[str, float]] = status.get("attributes") or {}
    if region == "Roman":
        return dict(sets.get("Roman") or {})
    result: dict[str, float] = {}
    for key, weight in set_weights(romanization).items():
        if weight <= 0.0:
            continue
        for attribute, value in (sets.get(key) or {}).items():
            result[attribute] = result.get(attribute, 0.0) + weight * float(value)
    return result


def game_values(
    status: dict[str, Any] | None,
    upcoming: dict[str, Any] | None,
    progress: float,
    region: str | None,
    romanization: float,
) -> dict[str, float]:
    """What the game shows per residence: the blended status plus the progress towards the next status."""
    current = blended(status, region, romanization)
    if not upcoming or progress <= 0.0:
        return current
    following = blended(upcoming, region, romanization)
    return {
        attribute: current.get(attribute, 0.0) + progress * (following.get(attribute, 0.0) - current.get(attribute, 0.0))
        for attribute in {*current, *following}
    }


def progress(status: dict[str, Any] | None, upcoming: dict[str, Any] | None, population: float) -> float:
    """Progress (0..1) from the current status towards the next one by the population of the region's group."""
    if not status or not upcoming:
        return 0.0
    low = sum(r["population"] for r in status.get("required") or [])
    high = sum(r["population"] for r in upcoming.get("required") or [])
    return max(0.0, min(1.0, (population - low) / (high - low))) if high > low else 0.0
