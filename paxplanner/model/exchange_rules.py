"""Mapping rules of the exchange format shared by import and export: which identifiers the planner models (its
authority domains, KTD3), the residence of each population level, the end factory of each construction material, the
derived wonder effects and the sessions of the per-session effects (conversion rules of the specification)."""

from __future__ import annotations

import json
from functools import cached_property
from typing import Any

from paxplanner.model.gamedata import Factory, GameData

VOLCANO_REGION = "Roman"
NILE_HARVEST_EFFECT = 155616  # Aegyptus harvest season: on = seasons in average mode (conversion table)
# difficulty categories the planner computes with: always written (their effective choice), so a reader with another
# default computes the same (``settings.difficulty``; keys in lower camel case, the spec's ``needConsumption``)
DIFFICULTY_WRITTEN = (
    "NeedConsumption", "ResearchSpeed", "Maintenance", "Taxes", "TraderRefillRate", "TraderPassiveTradeStock",
    "TraderPassiveTradeBudget", "TraderTradePrices", "Fertilities", "RawMaterials", "NegativeCityStatusAttributes",
)  # fmt: skip


def difficulty_key(category: str) -> str:
    """The file's key of a difficulty category: NeedConsumption -> needConsumption."""
    return category[:1].lower() + category[1:]


def difficulty_category(data: GameData, key: str) -> str | None:
    """The planner's category of a file key (needConsumption or NeedConsumption)."""
    return next((c["id"] for c in data.difficulty["categories"] if c["id"].lower() == key.lower()), None)


class Rules:
    def __init__(self, data: GameData):
        self.data = data

    @cached_property
    def residence_levels(self) -> dict[int, int]:
        """Residence building -> population level, read before the DLC filter (KTD11): with Aegyptus off its residences
        still sum into their levels, which the plan keeps and the engine skips."""
        path = self.data.directory / "population.json"
        residences: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8")).get("residences", [])
        return {int(r["guid"]): int(r["populationLevel"]) for r in residences if r.get("populationLevel") is not None}

    @cached_property
    def level_residence(self) -> dict[int, int]:
        """Population level -> its residence building (one per level)."""
        result: dict[int, int] = {}
        for residence, level in sorted(self.residence_levels.items()):
            result.setdefault(level, residence)
        return result

    @cached_property
    def wonder_effects(self) -> dict[int, int]:
        """Patron wonders that are effects (Vervactor's Plough, ...) -> patron; exchanged in ``effects.global`` and
        derived by the planner from the summed devotion (CP12). The other wonders are unlocks and not exchanged."""
        return {p["wonder"]: g for g, p in self.data.patrons.items() if p.get("wonder") in self.data.effects}

    def region(self, session: int | None) -> str | None:
        return self.data.session_region(session) if session is not None else None

    def end_factory(self, material: int, region: str | None) -> Factory | None:
        """The end factory of a construction material in a region (the Sawmill of Latium, ...), R50."""
        return next((f for f in self.data.producers_for(material, region) if region is None or region in f.regions), None)

    @cached_property
    def material_of_factory(self) -> dict[int, int]:
        """End factory -> construction material, for every region."""
        result: dict[int, int] = {}
        for material in self.data.construction_materials:
            for factory in self.data.producers.get(material, []):
                result.setdefault(factory.guid, material)
        return result

    def region_fertilities(self, region: str | None) -> set[int]:
        """Fertilities an island of the region can have or lack (the planner's domain of ``fertilities``)."""
        return {f for f in self.data.fertilities if self.data.natural_fertility(f, region)}

    def sessions_of(self, region: str, meta: bool = False) -> list[int]:
        """The playable sessions of a region (and the world map when ``meta``): where the calculator keeps the volcano
        and Nile effects of ``effects.bySession``."""
        result = [g for g, s in self.data.sessions.items() if s.get("regionId") == region and not s.get("isMeta")]
        if meta:
            result += [g for g, s in self.data.sessions.items() if s.get("isMeta")]
        return sorted(result)

    def module_of(self, factory: int) -> int | None:
        record = self.data.factories.get(factory)
        return (record.raw.get("additionalModule") or None) if record is not None else None


def deep_copy(value: Any) -> Any:
    """A copy of a JSON value (dicts, lists, scalars)."""
    return json.loads(json.dumps(value))
