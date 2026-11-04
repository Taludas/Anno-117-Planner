import pytest

from paxplanner.model.gamedata import GameData
from paxplanner.model.research import ResearchTree, format_minutes, neighbor_cells


@pytest.fixture(scope="module")
def tree() -> ResearchTree:
    return ResearchTree(GameData())


def test_hex_neighbours_are_symmetric() -> None:
    for x in range(-3, 4):
        for y in range(-3, 4):
            for nx, ny in neighbor_cells(x, y):
                assert (x, y) in neighbor_cells(nx, ny)


def test_every_tech_can_be_reached_from_its_category_start(tree: ResearchTree) -> None:
    for tech in tree.techs:
        route = tree.route(tech, set())
        assert route and route[-1] == tech
        assert all(entry.valid for entry in tree.evaluate(route, set(), {})), tree.techs[tech]["name"]


def test_route_skips_researched_techs(tree: ResearchTree) -> None:
    deep = max(tree.techs, key=lambda t: len(tree.route(t, set())))
    full = tree.route(deep, set())
    researched = set(full[:-1])
    assert tree.route(deep, researched) == [deep]


def test_queue_validity_and_repeatable_costs(tree: ResearchTree) -> None:
    repeatable = next(t for t, data in tree.techs.items() if data["repeatable"] and data["repeatFactor"] > 1.1)
    path = tree.route(repeatable, set())
    entries = tree.evaluate([*path, repeatable, repeatable], set(), {})
    base = tree.techs[repeatable]["knowledge"]
    factor = tree.techs[repeatable]["repeatFactor"]
    assert [e.cost for e in entries[-3:]] == pytest.approx([base, base * factor, base * factor**2])
    assert entries[-1].total == pytest.approx(sum(e.cost for e in entries))
    # researched twice already: the next one costs factor^2
    assert tree.evaluate([repeatable], set(path), {repeatable: 2})[0].cost == pytest.approx(base * factor**2)
    # a tech without a researched / queued neighbour is flagged
    lonely = path[-1]
    assert not tree.evaluate([lonely], set(), {})[0].valid or tree.is_start(lonely)


def test_format_minutes() -> None:
    assert format_minutes(20) == "20m"
    assert format_minutes(200) == "3h 20m"
    assert format_minutes(26 * 60 + 5) == "1d 2h 05m"


def test_gates_are_conditions_not_queue_entries(tree: ResearchTree) -> None:
    # a discovery behind a gate: the gate is not queued but listed as condition of the plan
    target = next(
        t for t in tree.techs if not tree.is_gate(t) and any(tree.is_gate(s) and not tree.is_start(s) for s in tree.route(t, set()))
    )
    route = tree.route(target, set())
    queue = [t for t in route if not tree.is_gate(t)]
    entries = tree.evaluate(queue, set(), {})
    assert all(entry.valid for entry in entries)
    gates = tree.requirements(entries, tree.techs)
    assert gates and all(g in route for g in gates if tree.is_gate(g))
    # once the gates are open nothing is left to achieve (except conditions of the discoveries themselves)
    opened = {g for g in route if tree.is_gate(g)}
    left = tree.requirements(tree.evaluate(queue, opened, {}), tree.techs)
    assert not any(tree.is_gate(g) for g in left)


def test_research_speed_scales_costs(tree: ResearchTree) -> None:
    tech = next(t for t in tree.techs if not tree.is_gate(t) and tree.techs[t]["knowledge"])
    base = tree.cost(tech)
    tree.speed = 2.0
    try:
        assert tree.cost(tech) == pytest.approx(2 * base)
    finally:
        tree.speed = 1.0
