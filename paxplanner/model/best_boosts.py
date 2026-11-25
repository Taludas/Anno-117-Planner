"""The best possible boosts of every production building, per region (Tiles per product → "Best possible").

Each building gets everything the game offers it, whatever it would take to arrange:

- every discovery researched, every patron wonder built (Thoth's Library effect, the modules the wonders unlock);
- the island's Amphitheatre and Hippodrome at their highest splendour rank (Horse Breeders' "Chariot and Crew");
- its own best patron at full devotion (on a real island only one patron is worshipped);
- aqueduct, module (silo, dovecote), every area effect that reaches it and the largest granary (since game 3.0.1 it
  blocks the smaller ones' buffs, so only it is listed);
- the best item setup the sandbox suggests for a villa with the most item slots (one villa per building).

Of these, the combination with the fewest tiles per t/min wins. Boosts are worked out when a chain first asks for a
building (``BestBoosts.get``)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from paxplanner.model.engine import Boost, Engine, blocked_buffs
from paxplanner.model.gamedata import Factory, GameData
from paxplanner.model.project import FactorySettings, IslandPlan, Plan, WonderSettings
from paxplanner.model.sandbox import SandboxEngine, patrons_for, suggest_setups, villa_slots

BuildingTiles = Callable[[Factory, Boost], float]


@dataclass
class BestSetup:
    """What makes a building's best boost (for its tooltip)."""

    boost: Boost
    patron: int | None = None
    settings: FactorySettings = field(default_factory=FactorySettings)


def best_engine(data: GameData, plan: Plan) -> SandboxEngine:
    """Every discovery and every patron wonder; the difficulty, volcano and seasons of the plan."""
    best = Plan(
        name="best",
        techs=list(data.techs),
        difficulty=dict(plan.difficulty),
        volcano=plan.volcano,
        seasons=plan.seasons,
        global_effects=list(plan.global_effects),
    )
    return SandboxEngine(data, best, set(data.patrons))


def best_island(data: GameData, region: str) -> IslandPlan:
    """An island of the region with its wonders at their highest splendour rank."""
    session = next((s["guid"] for s in data.playable_sessions() if s.get("regionId") == region), next(iter(data.sessions)))
    wonders = {guid: WonderSettings(rank=len(w["ranks"])) for guid, w in data.wonders.items() if region in (w.get("regions") or [])}
    return IslandPlan(name=f"best {region}", session=session, wonders=wonders)


def full_devotion(data: GameData) -> float:
    return max((m["devotion"] for p in data.patrons.values() for e in p["localEffects"] for m in e["milestones"]), default=0.0)


class BestBoosts(dict[int, Boost]):
    """Factory GUID -> its best boost in one region, worked out on first use."""

    def __init__(self, engine: Engine, island: IslandPlan, building_tiles: BuildingTiles, items: bool = True):
        super().__init__()
        self.engine = engine
        self.data = engine.data
        self.island = island
        self.region = self.data.session_region(island.session) or ""
        self.building_tiles = building_tiles
        self.with_items = items
        self.devotion = full_devotion(self.data)
        self.setups: dict[int, BestSetup] = {}

    def get(self, key: int, default: Boost | None = None) -> Boost | None:  # type: ignore[override]
        setup = self.setup(key)
        return setup.boost if setup is not None else default

    def __bool__(self) -> bool:  # filled on demand: never empty for ``boosts or {}``
        return True

    def __contains__(self, key: object) -> bool:
        return isinstance(key, int) and key in self.data.factories

    def tiles_per_ton(self, factory: Factory, boost: Boost) -> float:
        output = factory.per_minute * boost.factor * (1.0 + boost.extra_same)
        return self.building_tiles(factory, boost) / output if output > 0 and boost.fertility > 0 else float("inf")

    def base_settings(self, factory: Factory) -> FactorySettings:
        """Aqueduct, module, every area effect reaching it and every granary in range (only the largest counts since game 3.0.1)."""
        data = self.data
        module = self.engine.silo_for(factory)
        reaching = [g for g, b in data.building_boosts.items() if factory.guid in b["effect"]["targets"]]
        # a granary whose buffs another one in range blocks adds nothing (and would be listed in the tooltip)
        blocked = {x for g in reaching for buff in data.building_boosts[g]["effect"]["buffs"] for x in blocked_buffs(data, buff)}
        return FactorySettings(
            aqueduct=bool(factory.raw.get("aqueduct")),
            silo=module is not None and self.engine.unlocked(module["guid"]),
            effects=[g for g, area in data.area_boosts.items() if factory.guid in area["effect"]["targets"]],
            building_effects=[g for g in reaching if not set(data.building_boosts[g]["effect"]["buffs"]) <= blocked],
        )

    def setup(self, guid: int) -> BestSetup | None:
        if guid in self.setups:
            return self.setups[guid]
        factory = self.data.factories.get(guid)
        if factory is None:
            return None
        settings = self.base_settings(factory)
        best: tuple[float, BestSetup] | None = None
        for patron in [None, *patrons_for(self.data, guid)]:
            island = replace(self.island, patron=patron, devotion=self.devotion if patron else 0.0, factories={guid: settings})
            boost = self.engine.boost(island, factory, settings)
            key = self.tiles_per_ton(factory, boost)
            if best is None or key < best[0] - 1e-9:
                best = (key, BestSetup(boost, patron, settings))
        assert best is not None
        if self.with_items:
            patron = best[1].patron
            island = replace(self.island, patron=patron, devotion=self.devotion if patron else 0.0)
            slots = villa_slots(self.data, self.region, 1e12)[0]
            for _, items in suggest_setups(self.engine, island, factory, settings, slots):
                trial = replace(settings, items=items)
                boost = self.engine.boost(replace(island, factories={guid: trial}), factory, trial)
                key = self.tiles_per_ton(factory, boost)
                if key < best[0] - 1e-9:
                    best = (key, BestSetup(boost, patron, trial))
        self.setups[guid] = best[1]
        return best[1]


class BestContext:
    """Per region the island and the best boosts (the ``context`` of the Tiles view), cached between refreshes."""

    def __init__(self, data: GameData, plan: Plan, building_tiles: BuildingTiles):
        self.engine = best_engine(data, plan)
        self.data = data
        self.building_tiles = building_tiles
        self.regions: dict[str, tuple[IslandPlan, BestBoosts]] = {}

    def __call__(self, region: str) -> tuple[IslandPlan, BestBoosts]:
        if region not in self.regions:
            island = best_island(self.data, region)
            self.regions[region] = (island, BestBoosts(self.engine, island, self.building_tiles))
        return self.regions[region]
