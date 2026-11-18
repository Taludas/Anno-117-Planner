"""Questline Explorer model: quest data, texts and placeholders, summaries, graph levels and their layout."""

import pytest

from paxplanner.model import quests as Q
from paxplanner.paths import GAME_DATA_DIR

SICK_GOATS = 99740
LAW_OF_MAJESTY = 141169
FAMINE_REQUEST = 72090

pytestmark = pytest.mark.skipif(not Q.QuestData.available(GAME_DATA_DIR), reason="no quest export")


@pytest.fixture(scope="module")
def data() -> Q.QuestData:
    return Q.QuestData(GAME_DATA_DIR)


def test_titles_and_summaries_per_language(data: Q.QuestData) -> None:
    goats = data.by_guid[SICK_GOATS]
    assert data.title(goats, "english") == "Sick Goats"
    assert data.title(goats, "german") == "Kranke Ziegen"
    assert "goat" in data.summary(goats, "english")
    # storylines without journal entry fall back to a readable internal name
    assert Q.pretty_name("WL SPQL 035 Sick Goats") == "Sick Goats"


def test_disabled_dlc_hides_its_quests() -> None:
    without = Q.QuestData(GAME_DATA_DIR, {3})
    assert all(q.get("region") != "Egyptian" and q.get("dlc") != 3 for q in without.quests)


def test_start_conditions_as_lines(data: Q.QuestData) -> None:
    lines = Q.condition_lines(data.by_guid[SICK_GOATS]["condition"], data.namer("english"))
    assert lines[0] == (0, "unlocked: ReligionFeature")
    assert all(depth == 1 for depth, _ in lines[1:]) and len(lines) == 3


def test_alternative_sub_conditions(data: Q.QuestData) -> None:
    # MutuallyExclusive: one of 50 Plebeians / Mercators / Smiths, so the decision comes in Latium and Albion
    lines = Q.condition_lines(data.by_guid[LAW_OF_MAJESTY]["condition"], data.namer("english"))
    assert [text for _, text in lines[:2]] == ["not in the campaign", "one of:"]
    assert [depth for depth, _ in lines] == [0, 1, 2, 2, 2]


def test_objective_placeholders(data: Q.QuestData) -> None:
    goats = data.by_guid[SICK_GOATS]
    objective = next(n for n in goats["nodes"] if n["name"] == "Build Fanum")
    assert data.node_title(objective, "english", goats) == "Build 0/1 Fanum"
    # variables the request sets at run time (random good, amount by progress) are shown by name
    famine = data.by_guid[FAMINE_REQUEST]
    delivery = next(n for n in famine["nodes"] if (n.get("objective") or {}).get("type") == "DeliveryObjective")
    text = data.fill(data.text(delivery["objective"]["text"], "english"), delivery["objective"]["vars"], "english", famine)
    assert "[DeliveryAmount]" in text and "[DeliveryGoods]" in text
    assert {"DeliveryGoods", "DeliveryAmount"} <= set(data.set_variables(famine))


def test_decision_options_costs_and_edge_labels(data: Q.QuestData) -> None:
    quest = data.by_guid[LAW_OF_MAJESTY]
    nodes = data.nodes(quest)
    screen = next(n for n in nodes.values() if len((n.get("decision") or {}).get("options", [])) == 4)
    assert Q.costs_of(screen) == [(1, {"asset": 1010017, "amount": 10000})]
    edge = next(Q.Edge(screen["id"], e["to"], e["kind"], e.get("index")) for e in screen["edges"] if e.get("index") == 2)
    assert Q.edge_label(edge, nodes, lambda text_id: data.text(text_id, "english")) == "Execute her"


def test_simplified_level_bridges_technical_steps(data: Q.QuestData) -> None:
    goats = data.by_guid[SICK_GOATS]
    nodes = data.nodes(goats)
    full = Q.build_level(goats, nodes, SICK_GOATS)
    simple = Q.build_level(goats, nodes, SICK_GOATS, simplify=True)
    assert simple.hidden == len(full.nodes) - len(simple.nodes) > 0
    tag = next(g for g, n in nodes.items() if n["name"] == "Tag Island")
    starter = next(g for g, n in nodes.items() if n["kind"] == "Starter")
    assert tag not in simple.nodes
    # the storyline now starts the starter directly
    assert any(e.source == SICK_GOATS and e.target == starter for e in simple.edges)


def test_every_level_has_a_layout(data: Q.QuestData) -> None:
    for quest in data.quests:
        nodes = data.nodes(quest)
        for container in Q.containers(quest, nodes):
            level = Q.build_level(quest, nodes, container, simplify=True)
            placed = Q.layout(level)
            assert placed[container].layer == 0
            assert set(level.nodes) <= set(placed)
            positions = {(p.x, p.y) for p in placed.values()}
            assert len(positions) == len(placed), quest["name"]


def test_action_summaries(data: Q.QuestData) -> None:
    famine = data.by_guid[FAMINE_REQUEST]
    setup = next(n for n in famine["nodes"] if n["name"] == "Variable Setup")
    texts = [Q.action_text(a, data.namer("english")) for a in setup["actions"]]
    assert texts[0].startswith("DeliveryGoods := random from")
    assert texts[1] == "DeliveryAmount := random 55-70"


SEEKING_GNOSIS = 154855
RITUAL_ROOT = 154937
TEST_OF_FAITH = 156770


def test_decision_root_outputs_belong_to_the_last_screen(data: Q.QuestData) -> None:
    # 'Take part in the ritual' shows 'Nod and sit' -> 'Continue' -> 'A Test of Faith'; its outputs are the herbs
    quest = data.by_guid[SEEKING_GNOSIS]
    nodes = data.nodes(quest)
    assert Q.decision_leaves(nodes[RITUAL_ROOT], nodes) == [(TEST_OF_FAITH, 0), (TEST_OF_FAITH, 1), (TEST_OF_FAITH, 2)]
    edge = next(Q.Edge(RITUAL_ROOT, e["to"], e["kind"], e["index"]) for e in nodes[RITUAL_ROOT]["edges"] if e.get("index") == 1)
    assert "mint" in Q.edge_label(edge, nodes, lambda text_id: data.text(text_id, "english"))


def test_option_nodes_carry_the_consequences(data: Q.QuestData) -> None:
    quest = data.by_guid[SEEKING_GNOSIS]
    nodes = data.nodes(quest)
    level = Q.build_level(quest, nodes, SEEKING_GNOSIS)
    mint = Q.option_id(TEST_OF_FAITH, 1)
    assert level.options[mint] == (TEST_OF_FAITH, 1) and Q.option_of(mint) == (TEST_OF_FAITH, 1)
    assert any(e.source == TEST_OF_FAITH and e.target == mint and e.kind == "choice" for e in level.edges)
    targets = {nodes[e.target]["name"] for e in level.edges if e.source == mint}
    assert targets == {"Post Ritual Notification 3", "Update Entry VI"}
    # the simplified graph leaves out the quest log update, the message stays
    simple = Q.build_level(quest, nodes, SEEKING_GNOSIS, simplify=True)
    assert {nodes[e.target]["name"] for e in simple.edges if e.source == mint} == {"Post Ritual Notification 3"}


def test_outline_has_every_component_once(data: Q.QuestData) -> None:
    for quest in data.quests:
        nodes = data.nodes(quest)
        for container in Q.containers(quest, nodes):
            level = Q.build_level(quest, nodes, container)
            rows = Q.outline(level, Q.layout(level))
            ids = [guid for guid, _, _ in rows]
            assert sorted(ids) == sorted(level.nodes), quest["name"]
            position = {guid: i for i, guid in enumerate(ids)}
            assert all(under is None or position[under] < position[guid] for guid, under, _ in rows)


def test_outline_puts_joins_after_the_branches(data: Q.QuestData) -> None:
    # 'Pure Theory': pay for the rods or bring wood (delivery); both end in 'Wait for rods', after the options
    quest = data.by_guid[154858]
    nodes = data.nodes(quest)
    level = Q.build_level(quest, nodes, quest["guid"])
    rows = {guid: under for guid, under, _ in Q.outline(level, Q.layout(level))}
    screen = next(g for g, n in nodes.items() if n["name"] == "NewDecision")
    wait = next(g for g, n in nodes.items() if n["name"] == "Wait for rods")
    deliver = next(g for g, n in nodes.items() if n["name"] == "Deliver for rods")
    assert rows[Q.option_id(screen, 0)] == screen and rows[deliver] == Q.option_id(screen, 1)
    assert rows[wait] == rows[screen]


def test_placeholders_from_the_objective_condition(data: Q.QuestData) -> None:
    titles = {}
    for quest in data.quests:
        for node in quest["nodes"]:
            if node["id"] in (154986, 126530, 31114, 140139):
                titles[node["id"]] = data.node_title(node, "english", quest)
    assert titles[154986] == "Build 0/25 Threshers"  # amount (50 until game 3.0.1) and context of the player counter
    assert titles[126530] == "Destroy 0/1 [VoadaForcesAxe]"  # one tagged object
    assert titles[31114] == "Rescue 0/3 Crates"
    assert titles[140139].startswith("Declare War on Dorian")


POTION_SELLER = 99564
OPEN_MARKETS = 152867


def test_decision_outputs_follow_the_outcome_screens(data: Q.QuestData) -> None:
    # 'Potion Seller': drink -> 'struggles' -> 'invigorated' ends the decision with output 0 (the potion effect),
    # do not drink -> 'suggests selling' with output 1
    quest = data.by_guid[POTION_SELLER]
    nodes = data.nodes(quest)
    assert Q.decision_leaves(nodes[106296], nodes) == [(106322, 0), (106320, 0)]
    tree = Q.build_tree(quest, nodes)
    assert any(e.source == 106322 and e.target == 141178 for e in tree.edges)  # potion effect


def test_decision_outputs_count_the_ending_options(data: Q.QuestData) -> None:
    # 'A Feast of Honour': 'Cut the wine supply' is output 0; 'Make a speech!' leads to two screens with two answers
    # each: outputs 1-4 (praise the Honoratas / yourself, alternating)
    quest = data.by_guid[82618]
    nodes = data.nodes(quest)
    assert Q.decision_leaves(nodes[83516], nodes) == [(83517, 0), (83522, 0), (83522, 1), (83523, 0), (83523, 1)]
    tree = Q.build_tree(quest, nodes, simplify=True)
    for screen in (83522, 83523):  # both 'One Too Many' screens open into their answers
        assert {tree.options[o] for o in tree.options if tree.options[o][0] == screen} == {(screen, 0), (screen, 1)}
    labels = {
        Q.edge_label(Q.Edge(83516, e["to"], "option", e["index"]), nodes, lambda i: data.text(i, "english"))
        for e in nodes[83516]["edges"]
        if e["kind"] == "option"
    }
    assert not any(label.startswith("#") for label in labels)
    # side steps join the next step instead of finishing the quest; only end components lead to 'quest finished'
    end = Q.option_id(82618, Q.LINE_END)
    assert {nodes[e.source]["kind"] for e in tree.edges if e.target == end} <= {"Exit", "DenyAndExit"}
    assert data.node_title(nodes[83530], "english", quest) == "Find 0/3 Barrels of Wine"
    assert data.node_title(nodes[82884], "english", quest) == "Sail to your Trading Post"
    # the barrels: success reaches the end through Diana's thanks, not straight through the hidden quest log steps
    assert not any(e.source == 83530 and nodes.get(e.target, {}).get("kind") == "Exit" for e in tree.edges)


def test_tree_finishes_quest_lines_and_states(data: Q.QuestData) -> None:
    quest = data.by_guid[POTION_SELLER]
    tree = Q.build_tree(quest, data.nodes(quest), simplify=True)
    line_end = Q.option_id(106323, Q.LINE_END)
    assert tree.ends[line_end] == (106323, None)
    finishing = {e.source for e in tree.edges if e.target == line_end}
    assert {106283, 141178} <= finishing  # the exit after declining, the potion effect after drinking
    # 'Open Markets': the alive state's outputs (reward, delete quest) follow the delivery and the fight
    quest = data.by_guid[OPEN_MARKETS]
    tree = Q.build_tree(quest, data.nodes(quest))
    state_end = Q.option_id(153455, Q.STATE_END)
    assert any(e.source == 153460 and e.target == state_end for e in tree.edges)  # reward notification
    assert any(e.source == state_end and e.target == 153448 for e in tree.edges)  # delete diplomat
    assert any(e.source == 153455 and e.target == 153461 for e in tree.edges)  # dead: abandon right away


def test_every_tree_has_a_layout_and_outline(data: Q.QuestData) -> None:
    for quest in data.quests:
        nodes = data.nodes(quest)
        lines = {g for g, n in nodes.items() if n["kind"] == "QuestLine"}
        for simplify in (False, True):
            tree = Q.build_tree(quest, nodes, simplify)
            placed = Q.layout(tree)
            assert len({(p.x, p.y) for p in placed.values()}) == len(placed), quest["name"]
            rows = Q.outline(tree, placed, lines)
            assert sorted(g for g, _, _ in rows) == sorted(tree.nodes), quest["name"]


def test_delivery_of_several_goods_and_speech_bubbles(data: Q.QuestData) -> None:
    quest = data.by_guid[POTION_SELLER]
    nodes = data.nodes(quest)
    text = data.objective_text(nodes[106293]["objective"], "english", quest)
    assert text == "Deliver to [037 Smithy]:\n5t Aurochs\n10t Coal\n10t Herbs"
    assert data.node_title(nodes[106287], "english", quest).startswith("Vulcan himself")
    assert data.title(data.by_guid[106595], "english") == "Holy Stones"  # the game text ends in a line break


def test_side_steps_join_the_next_step(data: Q.QuestData) -> None:
    # 'Holy Stones': taking the stones shows the Wader's message and grants them at the same time; the message leads
    # on, so the grant joins the step after the message instead of ending the quest line
    quest = data.by_guid[106595]
    nodes = data.nodes(quest)
    tree = Q.build_tree(quest, nodes, simplify=True)
    grant = next(g for g, n in nodes.items() if n["name"] == "Grant Holy Stones")
    before = {e.source for e in tree.edges if e.target == grant}
    message = next(e.target for e in tree.edges if e.source in before and e.target != grant)
    after_message = {e.target for e in tree.edges if e.source == message}
    joins = [e for e in tree.edges if e.source == grant]
    assert [e.kind for e in joins] == ["join"] and joins[0].target in after_message
    assert not any(e.source == grant and e.target in tree.ends for e in tree.edges)


def test_check_outcomes_are_siblings(data: Q.QuestData) -> None:
    # 'Share a Drink': 'Player has or not police?' - yes: restore order right away, no: build Custodes first
    quest = data.by_guid[116945]
    nodes = data.nodes(quest)
    for tree in (Q.build_tree(quest, nodes), Q.build_tree(quest, nodes, simplify=True)):
        yes, no = Q.option_id(125688, Q.CHECK_YES), Q.option_id(125688, Q.CHECK_YES + 1)
        assert tree.results[yes] == (125688, True) and tree.results[no] == (125688, False)
        assert {e.target for e in tree.edges if e.source == 125688} == {yes, no}
        assert {nodes[e.target]["name"] for e in tree.edges if e.source == yes} == {"Resolve Unrest"}
        assert {nodes[e.target]["name"] for e in tree.edges if e.source == no} == {"Build Police"}
        placed = Q.layout(tree)
        assert placed[yes].layer == placed[no].layer == placed[125688].layer + 1


def test_storyline_finishes_without_quest_line(data: Q.QuestData) -> None:
    # 'Share a Drink' has no quest line: both reward paths and the declines end in the 'quest finished' node, and the
    # reference of 'Give items' to the delivery (where the goods come from) is not drawn as a line back up
    quest = data.by_guid[116945]
    nodes = data.nodes(quest)
    tree = Q.build_tree(quest, nodes, simplify=True)
    end = Q.option_id(116945, Q.LINE_END)
    assert tree.ends[end] == (116945, None)
    into = {nodes[e.source]["name"]: e.kind for e in tree.edges if e.target == end}
    assert into == {"NewDenyAndExit": "exit", "NewDenyAndExit1": "exit", "Add Specialist 1": "done", "Give items": "done"}
    assert not any(e.dashed for e in tree.edges)


def test_loops_lead_back_to_their_quest_line(data: Q.QuestData) -> None:
    # 'The Gift of Good Governance': 'Ask the official to wait' ends in a loop that starts the 'Looped Decision'
    # quest line (and so the same decision) again
    quest = data.by_guid[147178]
    nodes = data.nodes(quest)
    tree = Q.build_tree(quest, nodes, simplify=True)
    assert [(e.target, e.kind) for e in tree.edges if e.source == 147716] == [(147723, "loop")]
    placed = Q.layout(tree)
    assert placed[147716].layer > placed[147723].layer  # drawn as a way back up, not as a new step below


def test_parallel_false_leads_just_end(data: Q.QuestData) -> None:
    # 'The Missing Shipment': three harbours are searched at the same time; the two false leads end in a message,
    # the search goes on at Valeria's Marina, which ends the other two searches
    quest = data.by_guid[50951]
    nodes = data.nodes(quest)
    tree = Q.build_tree(quest, nodes, simplify=True)
    assert {nodes[g]["name"] for g in tree.dead_ends} == {"Civilian Speech Bubble", "Civilian Speech Bubble 2"}
    assert not any(e.source in tree.dead_ends for e in tree.edges if not e.dashed)
    ended = {nodes[e.target]["name"] for e in tree.edges if e.kind == "ends" and e.source == 50961}
    assert ended == {"Go To Diana Harbor", "Go To Syracus Harbor"}
    # exclusive alternatives are no parallel branches: 'do not drink' still finishes 'Potion Seller'
    quest = data.by_guid[99564]
    tree = Q.build_tree(quest, data.nodes(quest), simplify=True)
    assert 106320 not in tree.dead_ends
    assert any(e.source == 106320 and e.kind == "done" for e in tree.edges)


def test_state_finished_in_both_views(data: Q.QuestData) -> None:
    # 'Burning Fever': the 'sanctuary built' state starts the delivery; once it has ended the state's exit finishes
    # the quest line and the decision follows. In the full view the state's last step is a quest log update.
    quest = data.by_guid[106848]
    nodes = data.nodes(quest)
    state_end = Q.option_id(122598, Q.STATE_END)
    line_end = Q.option_id(122692, Q.LINE_END)
    for simplify in (False, True):
        tree = Q.build_tree(quest, nodes, simplify)
        into_state = [e.source for e in tree.edges if e.target == state_end]
        assert into_state, simplify
        assert not any(e.source in into_state and e.target == line_end for e in tree.edges)
        assert any(e.source == state_end and e.target == 122602 for e in tree.edges)  # -> the exit
        assert any(e.source == line_end and e.target == 122693 for e in tree.edges)  # -> the decision
        placed = Q.layout(tree)
        assert placed[state_end].layer > placed[122598].layer


def test_objects_handed_over_are_rewards(data: Q.QuestData) -> None:
    # 'Neptune's Salvation': the ship spawned with the tag 'HL SPQL 39 Cornucopia', named 'Phaeacia', becomes yours
    quest = data.by_guid[82828]
    nodes = data.nodes(quest)
    rewards = Q.rewards_of(nodes[82970])
    assert [(r.kind, r.asset, r.tag) for r in rewards] == [("ownership", 141368, "HL SPQL 39 Cornucopia")]
    assert data.node_title(nodes[82970], "english", quest) == "Phaeacia"


def test_story_chains_name_the_previous_quest(data: Q.QuestData) -> None:
    # Valeria's trader quests in Latium: each starts once a step of the previous one has ended
    dice, lily, peril, business = (data.by_guid[g] for g in (93902, 94142, 93904, 93906))
    assert data.required_quests(lily) == [93902] and data.required_quests(peril) == [94142]
    assert data.unlocked_quests(peril) == [93906] and data.required_quests(business) == [93904]
    lines = [text for _, text in Q.condition_lines(lily["condition"], data.namer("english", lily))]
    assert any(text.endswith("(As The Dice Fall) >= 1") for text in lines)
    assert dice["guid"] in data.required_quests(lily)


def test_unlock_reward_opens_trade_goods() -> None:
    """Manx's quest line: the Roman ending's unlock opens goods at his harbour (not just an internal name)."""
    import json

    from paxplanner.paths import DATA_DIR

    data = json.loads((DATA_DIR / "game" / "quests.json").read_text(encoding="utf-8"))
    opens = data["assets"]["107426"]["opens"]
    assert opens and opens[0]["kind"] == "trade" and 2162 in opens[0]["offered"]
    assert any(o["kind"] == "diplomacy" for o in data["assets"]["107428"]["opens"])
