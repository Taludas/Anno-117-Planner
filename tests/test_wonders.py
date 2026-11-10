"""Wonder unlock from the devotion of a patron summed over all islands (exchange format R45)."""

import pytest

from paxplanner.model.engine import Engine, active_wonder_patrons
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import IslandPlan, Plan
from paxplanner.model.routes import automatic_effects


@pytest.fixture(scope="module")
def data() -> GameData:
    return GameData()


def _session(data: GameData) -> int:
    return next(g for g, s in data.sessions.items() if s.get("regionId") == "Roman" and not s["isMeta"])


def _ceres(data: GameData) -> dict:
    return next(p for p in data.patrons.values() if p.get("wonder") and data.effects.get(p["wonder"]))


def test_summed_devotion_unlocks_the_wonder(data: GameData) -> None:
    patron = _ceres(data)
    islands = [IslandPlan(f"I{i}", _session(data), patron=patron["guid"], devotion=1500.0) for i in range(3)]
    plan = Plan(islands=islands)
    engine = Engine(data, plan)
    assert patron["guid"] in engine.active_wonder_patrons()
    assert automatic_effects(data, plan).get(patron["wonder"]) == "patron"
    wonder_buffs = set(data.effects[patron["wonder"]]["buffs"])
    assert any(wonder_buffs <= set(s.buffs) for s in engine.patron_wonder_sources())
    # two islands are not enough; another patron's devotion does not count
    other = next(p["guid"] for p in data.patrons.values() if p["guid"] != patron["guid"])
    islands[2].patron = other
    assert patron["guid"] not in Engine(data, plan).active_wonder_patrons()
    assert patron["wonder"] not in automatic_effects(data, plan)


def test_one_island_at_the_threshold_and_edited_values(data: GameData) -> None:
    patron = _ceres(data)
    threshold = data.religion_balancing.get("wonderThreshold", 4000)
    single = IslandPlan("A", _session(data), patron=patron["guid"], devotion=float(threshold))
    assert active_wonder_patrons(data, [single]) == [patron["guid"]]
    # an unsaved edit of one island's devotion (the patron dialog) counts instead of its stored value
    low = IslandPlan("B", _session(data), patron=patron["guid"], devotion=1000.0)
    other = IslandPlan("C", _session(data), patron=patron["guid"], devotion=1000.0)
    assert active_wonder_patrons(data, [low, other]) == []
    assert active_wonder_patrons(data, [low, other], (low, patron["guid"], float(threshold) - 1000.0)) == [patron["guid"]]


def test_local_effects_keep_the_island_devotion(data: GameData) -> None:
    patron = next(p for p in data.patrons.values() if p["localEffects"])
    entry = patron["localEffects"][0]
    first = min(m["devotion"] for m in entry["milestones"] if m["devotion"] > 0)
    islands = [IslandPlan(f"I{i}", _session(data), patron=patron["guid"], devotion=first / 2) for i in range(3)]
    engine = Engine(data, Plan(islands=islands))
    # the sum is above the first milestone, each island alone is not: no local effect
    assert engine.patron_scale(entry["milestones"], islands[0].devotion) == 0
