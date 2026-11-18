"""People living in non-residences (production buildings, warehouses, institutions): Population that public buildings,
area effects and items give the buildings in their range counts for the building's tier (AttributeProvider.Population).
A savegame measures them per building; without one, the share of production buildings in range is the player's."""

import pytest

from paxplanner.model.engine import Engine
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import IslandPlan, Plan
from paxplanner.savegame.convert import derive_inhabitants

LATIUM, LIBERTI = 3245, 1499
OATS, PORRIDGE, WAREHOUSE, PEASANT_HOUSE = 2200, 3171, 3310, 3087
PORRIDGE_TECH, PORRIDGE_EFFECT = 151419, 151414  # research: Porridge Kitchens give +1 Population around them


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _solve(data: GameData, island: IslandPlan, built: dict[int, float], techs: list[int] | None = None) -> float:
    engine = Engine(data, Plan(islands=[island], techs=techs or []))
    engine.built_counts = lambda lines: dict(built)  # type: ignore[method-assign]
    result = engine.solve_island(island)
    return sum(level.building_residents for level in result.levels if level.level == LIBERTI)


def test_production_buildings_tier(data: GameData) -> None:
    """The Oat Farm's inhabitants are Liberti (its AttributeProvider), so are a warehouse's."""
    assert data.factories[OATS].raw["populationLevel"] == LIBERTI
    assert data.buildings[WAREHOUSE]["populationLevel"] == LIBERTI


def test_savegame_measures_the_inhabitants(data: GameData) -> None:
    placed = [
        {"id": "1", "building": OATS, "workforce": 2.0},  # 4 Liberti (workforce factor 0.5)
        {"id": "2", "building": OATS, "workforce": 0.0},
        {"id": "3", "building": WAREHOUSE, "workforce": 1.5},  # 3 Liberti
        {"id": "4", "building": PEASANT_HOUSE, "workforce": 4.0},  # residences are counted per house elsewhere
    ]
    building, others = derive_inhabitants({"placed": placed}, data)
    assert building == {OATS: 2.0}  # per building, the empty one included
    assert others == {LIBERTI: 3.0}
    assert derive_inhabitants({"placed": [{"id": "1", "building": OATS}]}, data) == ({}, {})  # no measurement


def test_measured_inhabitants_scale_with_the_buildings(data: GameData) -> None:
    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 50})
    island.building_inhabitants = {OATS: 2.0}
    island.other_inhabitants = {LIBERTI: 3.0}
    assert _solve(data, island, {OATS: 10}) == pytest.approx(10 * 2.0 + 3.0)


def test_area_effects_reach_the_production_buildings_put_in_range(data: GameData) -> None:
    """The Porridge research gives every building around a Porridge Kitchen +1 Population: a production building type
    gets it only where the player puts it in range, with the share of its buildings in range (none by default: farms
    stand outside the city)."""
    from paxplanner.model.project import FactorySettings

    assert PORRIDGE_EFFECT in data.residence_area_effects
    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 50})
    without = _solve(data, island, {OATS: 10}, [PORRIDGE_TECH])
    island.factories[OATS] = FactorySettings(residents={PORRIDGE_EFFECT: 50.0})
    half = _solve(data, island, {OATS: 10}, [PORRIDGE_TECH])
    assert half - without == pytest.approx(10 * 0.5 * 1.0)
    # without the research the Porridge effect is not there
    assert _solve(data, island, {OATS: 10}) == pytest.approx(without)
    # offered for the Oat Farm, available only with the research
    engine = Engine(data, Plan(islands=[island]))
    offered = {guid: available for guid, _, available in engine.resident_sources(island, OATS)}
    assert offered.get(PORRIDGE_EFFECT) is False
    # a measurement replaces the settings
    island.building_inhabitants = {OATS: 2.0}
    assert _solve(data, island, {OATS: 10}, [PORRIDGE_TECH]) == pytest.approx(without + 20.0)  # + public buildings' own


def test_other_attributes_of_area_effects_count_for_the_island(data: GameData) -> None:
    """Area effects in range of a production building give it more than residents (happiness, health, prestige, ...):
    those count for the island like the attributes of residences, with the share of the buildings in range."""
    from paxplanner.model.project import FactorySettings

    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 50})
    engine = Engine(data, Plan(islands=[island]))
    services = {s["guid"] for s in data.infrastructure["publicServices"]}

    def solve(attribute: str) -> float:
        engine = Engine(data, Plan(islands=[island]))
        engine.built_counts = lambda lines: {OATS: 10}  # type: ignore[method-assign]
        return engine.solve_island(island).attributes.get(attribute, 0.0)

    def pick(public: bool) -> tuple[int, str, float]:
        guid, attributes = next(
            (g, a)
            for g, a, available in engine.area_sources(island, OATS)
            if available and (g in services) == public and any(k != "Population" for k in a)
        )
        return guid, *next((k, v) for k, v in attributes.items() if k != "Population")

    # an area effect (shrine, workshop nearby, ...): added with the share in range
    guid, attribute, value = pick(public=False)
    without = solve(attribute)
    island.factories[OATS] = FactorySettings(residents={guid: 50.0})
    assert solve(attribute) - without == pytest.approx(10 * 0.5 * value)
    # a public building counts for production buildings only where it is ticked there (a tier's coverage is that of
    # its residences)
    island.factories.pop(OATS)
    guid, attribute, value = pick(public=True)
    none = solve(attribute)
    island.factories[OATS] = FactorySettings(residents={guid: 0.0})
    assert solve(attribute) == pytest.approx(none)
    island.factories[OATS] = FactorySettings(residents={guid: 50.0})
    assert solve(attribute) - none == pytest.approx(10 * 0.5 * value)
