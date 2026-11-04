"""Quest data for the Questline Explorer (``data/game/quests.json`` + ``quest_texts_<language>.json``).

A quest is a storyline: a graph of quest components (starter, objectives, decisions, sequences of actions, checks)
connected by typed edges. Components are nested in containers: the storyline itself and its quest lines (sub graphs
started by the quest line's start connector). The explorer shows one container level at a time.

Everything here is plain data and functions (no Qt), so it can be tested: texts and placeholders, short summaries
of conditions / actions / rewards, the graph of a container level (optionally without technical steps) and its
layered layout.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

Json = dict[str, Any]
Namer = Callable[[int], str]

# sections of the quest list in their order; the regional ones are split by province
GROUPS = (
    "residents",
    "traders",
    "pirates",
    "rivals",
    "emperor",
    "decisions",
    "dlcStory",
    "campaign",
    "diplomacy",
    "incidents",
    "tutorials",
    "contracts",
    "other",
)
REGIONAL_GROUPS = ("residents", "traders", "pirates", "rivals", "dlcStory")
FAMILIES = (
    "governor",
    "colosseum",
    "incidents",
    "volcano",
    "hippodrome",
    "aegyptus",
    "sectorProject",
    "finances",
    "unlocks",
    "other",
)
REGIONS = ("Roman", "Celtic", "Egyptian")

# kinds of components, for colours and labels
KIND_CLASS = {
    "StoryLine": "container",
    "QuestLine": "container",
    "Starter": "starter",
    "DecisionRoot": "decision",
    "Decision": "decision",
    "Function": "check",
    "FunctionImmediate": "check",
    "StateChecker": "check",
    "ComplexCombination": "check",
    "Exit": "end",
    "DenyAndExit": "end",
    "Failure": "end",
    "Success": "success",
    "Loop": "loop",
    "Sequence": "sequence",
    "SequenceCharNotif": "message",
    "SequenceSpeechBubble": "message",
}

# actions a player does not notice (tags, objects, camera, variables): steps with only these are hidden when the
# graph is simplified, their predecessors connect directly to their successors
TECHNICAL_ACTIONS = {
    "ActionTagLocation",
    "ActionTagObject",
    "ActionDeleteObjects",
    "ActionSetObjectVisibility",
    "ActionSetObjectSelectability",
    "ActionSetCamera",
    "ActionPlaySound",
    "ActionSetObjectStance",
    "ActionMoveObject",
    "ActionStopObjectMovement",
    "ActionSetObjectPosition",
    "ActionSetSelection",
    "ActionSetObjectVariation",
    "ActionSetObjectName",
    "ActionSetObjectHitpoints",
    "ActionLinkObjectLifetimeToStoryline",
    "ActionSetAudioState",
    "ActionStartCameraShake",
    "ActionPlayCameraSequence",
    "ActionSpawnObjects",
    "ActionRegisterTrigger",
    "ActionModifyVariable",
    "ActionSetVariable",
    "ActionTimerPause",
    "ActionEndSpeechBubble",
    "ActionStopSequenceComponent",
    "ActionChangeParticipant",
    "ActionSetObjectGUID",
    "ActionChangeSkin",
}

# edge kinds with a positive / negative meaning (colours in the diagram)
GOOD_EDGES = {"accept", "success", "true"}
BAD_EDGES = {"decline", "timeout", "failure", "false", "optionFailed"}

_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
_TAGS = re.compile(r"<[^>]+>")


def kind_class(kind: str) -> str:
    if kind in KIND_CLASS:
        return KIND_CLASS[kind]
    if kind.endswith("ObjectiveComponent") or kind == "Objective":
        return "objective"
    return "sequence"


def pretty_name(name: str) -> str:
    """Readable fallback for internal names: 'WL SPQL 035 Sick Goats' -> 'Sick Goats'."""
    cleaned = re.sub(r"^(?:[A-Z]{1,4}[_ ])?(?:SPQL|RHL|RWL)(?: W| SYS)?\s*\d*\s*", "", name)
    cleaned = re.sub(r"^DLC0?\d_?(?:Resident|Pirate|Trader|Rival|Main)?_?\d*_?\s*", "", cleaned)
    cleaned = cleaned.replace("_", " ").strip()
    return cleaned or name


def seconds_text(seconds: float | None) -> str:
    if not seconds:
        return ""
    seconds = round(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d} h"
    return f"{minutes}:{secs:02d} min"


# ---------------------------------------------------------------------- data


class QuestData:
    """The exported quests with lazily loaded texts per language."""

    def __init__(self, directory: Path, disabled_dlcs: frozenset[int] | set[int] = frozenset()):
        self.directory = directory
        with (directory / "quests.json").open(encoding="utf-8") as f:
            raw: Json = json.load(f)
        self.disabled_dlcs = frozenset(disabled_dlcs)
        self.quests: list[Json] = [q for q in raw["quests"] if not self._disabled(q)]
        self.by_guid: dict[int, Json] = {q["guid"]: q for q in self.quests}
        self.pools: dict[int, Json] = {p["guid"]: p for p in raw.get("pools", [])}
        self.entries: dict[int, Json] = {int(k): v for k, v in raw.get("entries", {}).items()}
        self.assets: dict[int, Json] = {int(k): v for k, v in raw.get("assets", {}).items()}
        self.categories: Json = raw.get("categories", {})
        self.cost_factors: dict[str, dict[str, float]] = raw.get("costFactors", {})
        self._texts: dict[str, dict[str, str]] = {}
        self._nodes: dict[int, dict[int, Json]] = {}
        self._set_vars: dict[int, dict[str, list[Json]]] = {}
        self._owner: dict[int, int] | None = None

    def _disabled(self, quest: Json) -> bool:
        if not self.disabled_dlcs:
            return False
        return quest.get("dlc") in self.disabled_dlcs or (3 in self.disabled_dlcs and quest.get("region") == "Egyptian")

    @classmethod
    def available(cls, directory: Path) -> bool:
        return (directory / "quests.json").exists()

    # ------------------------------------------------------------------ texts

    def texts(self, language: str) -> dict[str, str]:
        if language not in self._texts:
            path = self.directory / f"quest_texts_{language}.json"
            try:
                with path.open(encoding="utf-8") as f:
                    self._texts[language] = json.load(f)
            except OSError:
                self._texts[language] = {}
        return self._texts[language]

    def text(self, text_id: int | str | None, language: str) -> str:
        if text_id in (None, "", 0):
            return ""
        key = str(text_id)
        value = self.texts(language).get(key) or self.texts("english").get(key) or ""
        return value.replace("\u200b", "")

    def asset_name(self, guid: int | None, language: str) -> str:
        entry = self.assets.get(guid or 0)
        if not entry:
            return str(guid) if guid else ""
        loca = entry.get("loca") or {}
        return str(loca.get(language) or loca.get("english") or entry.get("name") or guid).replace("\u200b", "")

    def namer(self, language: str, quest: Json | None = None) -> Namer:
        """Names for references: assets by their name; components of other quests with the quest's title behind them
        (the start conditions of story chains count how often a component of the previous quest ended)."""

        def name(guid: int) -> str:
            owner = self.component_owner().get(guid)
            if owner is None:
                return self.asset_name(guid, language)
            other = self.by_guid[owner]
            title = self.node_title(self.nodes(other)[guid], language, other)
            return title if quest is not None and owner == quest["guid"] else f"{title} ({self.title(other, language)})"

        return name

    def component_owner(self) -> dict[int, int]:
        """Component -> the quest it belongs to."""
        if self._owner is None:
            self._owner = {}
            for quest in self.quests:
                for node in quest["nodes"]:
                    if node["id"] != quest["guid"]:
                        self._owner.setdefault(node["id"], quest["guid"])
        return self._owner

    def required_quests(self, quest: Json) -> list[int]:
        """Quests whose components the start condition of ``quest`` refers to (e.g. 'the previous quest ended')."""
        owners = self.component_owner()
        found: list[int] = []

        def scan(value: Any) -> None:
            if isinstance(value, dict):
                body = cast("Json", value)
                ref = body.get("$ref")
                if isinstance(ref, int) and owners.get(ref) not in (None, quest["guid"]) and owners[ref] not in found:
                    found.append(owners[ref])
                for inner in body.values():
                    scan(inner)
            elif isinstance(value, list):
                for inner in cast("list[Any]", value):
                    scan(inner)

        scan(quest.get("condition"))
        return found

    def unlocked_quests(self, quest: Json) -> list[int]:
        """Quests whose start condition refers to components of ``quest``."""
        return [other["guid"] for other in self.quests if quest["guid"] in self.required_quests(other)]

    def title(self, quest: Json, language: str) -> str:
        return " ".join(self.text(quest.get("title"), language).split()) or pretty_name(quest["name"])

    def summary(self, quest: Json, language: str) -> str:
        entry = self.entries.get(quest.get("entry") or 0) or {}
        return self.text(entry.get("summary"), language)

    # ------------------------------------------------------------------ nodes

    def nodes(self, quest: Json) -> dict[int, Json]:
        guid = quest["guid"]
        if guid not in self._nodes:
            self._nodes[guid] = {n["id"]: n for n in quest["nodes"]}
            _add_ownership_rewards(quest)
        return self._nodes[guid]

    def set_variables(self, quest: Json) -> dict[str, list[Json]]:
        """Variables the quest sets or changes at run time (name -> the actions), e.g. a random good."""
        guid = quest["guid"]
        if guid not in self._set_vars:
            found: dict[str, list[Json]] = defaultdict(list)

            def visit(action: Json) -> None:
                if action.get("type") in ("ActionSetVariable", "ActionModifyVariable"):
                    body: Json = (action.get("props") or {}).get(action["type"]) or {}
                    if body.get("VariableName"):
                        found[str(body["VariableName"])].append(action)
                for inner in action.get("actions", []):
                    visit(inner)

            for node in quest["nodes"]:
                for action in node.get("actions", []):
                    visit(action)
            self._set_vars[guid] = dict(found)
        return self._set_vars[guid]

    def node_title(self, node: Json, language: str, quest: Json | None = None) -> str:
        """Short readable label of a component: the text the player sees, else its internal name."""
        text = ""
        objective = node.get("objective") or {}
        decision = node.get("decision") or {}
        starter = node.get("starter") or {}
        request = node.get("request") or {}
        if objective:
            text = self.objective_text(objective, language, quest, headline=True)
        elif decision:
            text = self.text(decision.get("headline"), language)
            # outcome screens (one option "Continue") repeat the headline: their text tells them apart
            if len(decision.get("options") or []) <= 1 and decision.get("text"):
                body = plain(self.text(decision.get("text"), language))
                if body:
                    text = body if len(body) <= 90 else body[:87].rsplit(" ", 1)[0] + " ..."

        elif starter:
            text = self.text(starter.get("text"), language)
        elif request:
            text = self.text(request.get("description"), language)
        elif node.get("notifications"):
            first = node["notifications"][0]
            text = self.text(first.get("text"), language)
        elif bubbles := speech_bubbles(node):
            text = self.text(bubbles[0], language)
        else:  # a hand-over: the name of the object
            gained = next((r for r in node.get("rewards", []) if r.get("kind") == "ownership"), None)
            if gained:
                text = self.text(gained.get("name"), language) or self.asset_name(gained.get("asset"), language)
        text = plain(text)
        return text or node["name"]

    # ------------------------------------------------------------------ placeholders

    def objective_text(self, objective: Json, language: str, quest: Json | None = None, headline: bool = False) -> str:
        """The (headline or full) text of an objective with its placeholders filled."""
        keys = ("headline", "text") if headline else ("text", "headline")
        raw = self.text(objective.get(keys[0]) or objective.get(keys[1]), language)
        values: Json = objective.get("vars") or {}
        props: Json = objective.get("props") or {}
        goods = _find(props, {"DeliveryGood"})
        segment = _PER_GOOD.search(raw)
        if isinstance(goods, list) and len(cast("list[Any]", goods)) > 1 and segment is not None:
            # the text names one good ('{GetAmount(ObjectiveIndex)}t {GetDeliveryObject(ObjectiveIndex)}'); the game
            # shows it once per good
            shared = {k: v for k, v in values.items() if "ObjectiveIndex" not in k}
            parts = [self.fill(segment.group(0), shared, language, quest, {"DeliveryGood": [good]}) for good in cast("list[Json]", goods)]
            before = self.fill(raw[: segment.start()], values, language, quest, props)
            after = self.fill(raw[segment.end() :], values, language, quest, props)
            return before + (", " if headline else "\n").join(parts) + after
        text = self.fill(raw, values, language, quest, props)
        if "..." in text and "..." not in raw:
            # placeholders that do not fit the objective (a delivery headline on a 'go to' objective): the other text
            other = self.text(objective.get(keys[1]), language)
            filled = self.fill(other, values, language, quest, props) if other else ""
            if filled and "..." not in filled:
                return filled
        return text

    def fill(self, text: str, values: Json, language: str, quest: Json | None = None, props: Json | None = None) -> str:
        """Replace the placeholders of objective texts (amounts, goods, places) with the known values: the exported
        ones, else the matching field of the objective's condition (``props``). Variables show their start value;
        the ones the quest sets at run time (random goods, amounts by progress) show their name in brackets."""
        if not text:
            return ""
        changed = self.set_variables(quest) if quest else {}

        def resolve(value: Any) -> str | None:
            if isinstance(value, dict) and "$ref" in value:
                return self.asset_name(value["$ref"], language)
            if isinstance(value, str) and value.startswith("$"):
                name = value[1:]
                variable = ((quest or {}).get("variables") or {}).get(name)
                if name in changed or variable is None:
                    return f"[{name}]"
                start = variable.get("start")
                shown = resolve(start) if start is not None else None
                return shown if shown is not None else f"[{name}]"
            if isinstance(value, float) and value.is_integer():
                return str(int(value))
            return None if value is None else str(value)

        def shown(value: Any) -> str | None:
            """A condition field as text: references by name, objects by their asset or tag, lists by their first."""
            if isinstance(value, list):
                items = cast("list[Any]", value)
                if items and all(isinstance(v, str) and not v.startswith("$") for v in items):
                    return ", ".join(str(v) for v in items)
                return next((s for v in items if (s := shown(v)) is not None), None)
            if isinstance(value, dict):
                body = cast("Json", value)
                if "$ref" in body or "$text" in body:
                    return resolve(body) if "$ref" in body else self.text(body["$text"], language)
                if body.get("$type") == "ConditionObjectAnywhere":
                    return None
                prebuilt = body.get("ConditionObjectPrebuiltObject")
                if isinstance(prebuilt, dict):
                    inner = cast("Json", prebuilt)
                    if inner.get("PrebuiltObject"):
                        return shown(inner["PrebuiltObject"])
                    tag = inner.get("ReadPrebuiltObjectLabelOrTag")
                    return f"[{tag}]" if tag else None
                if body.get("ReadObjectLabelOrTag") and not body.get("ObjectGUID"):
                    return f"[{body['ReadObjectLabelOrTag']}]"  # objects with a tag set earlier in the quest
                for key in ("ObjectFilter", "ObjectList", "ObjectGUID", "Object", "PrebuiltObject", "Asset"):
                    if key in body:
                        found = shown(body[key])
                        if found is not None:
                            return found
                return None
            return resolve(value)

        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            bare = re.sub(r"\s*~\w+$", "", key)
            for candidate in (key, bare):
                if candidate in values:
                    found = resolve(values[candidate])
                    if found is not None:
                        return found
            if props:
                found = _condition_field(bare, props, shown)
                if found is not None:
                    return found
            return "..." if ":" in key or "(" in key else match.group(0)

        return _PLACEHOLDER.sub(replace, text)


def _add_ownership_rewards(quest: Json) -> None:
    """Objects handed over to the player (``ActionChangeParticipant`` to the player, e.g. the ship 'Phaeacia' in
    *Neptune's Salvation*) as rewards of kind 'ownership': the object (the asset spawned with the same tag), its name
    (set with ``ActionSetObjectName``) and its tag."""
    spawned: dict[str, int] = {}
    names: dict[str, Any] = {}
    actions = [(node, action) for node in quest["nodes"] for action in node.get("actions", [])]
    for _, action in actions:
        props: Json = action.get("props") or {}
        spawn = props.get("ActionSpawnObjects") or {}
        tag = spawn.get("WriteSpawnObjectGroupTag")
        if tag and isinstance(spawn.get("SpawnObjectGUID"), dict):
            spawned[str(tag)] = int(spawn["SpawnObjectGUID"]["$ref"])
        rename = props.get("ActionSetObjectName") or {}
        tag = (props.get("ObjectFilter") or {}).get("ReadObjectLabelOrTag")
        if tag and isinstance(rename.get("Name"), dict):
            names[str(tag)] = rename["Name"].get("$text")
    for node, action in actions:
        props = action.get("props") or {}
        change = props.get("ActionChangeParticipant") or {}
        to_player = change.get("ChangeToProcessingParticipant") or (change.get("NewOwnerParticipant") or {}).get("$ref") == 41
        if not (change.get("SetOwnerParticipant") and to_player):
            continue
        objects: Json = props.get("ObjectFilter") or {}
        tag = objects.get("ReadObjectLabelOrTag")
        asset = (objects.get("ObjectGUID") or {}).get("$ref") or (spawned.get(str(tag)) if tag else None)
        reward = {"kind": "ownership", "asset": asset, "name": names.get(str(tag)) if tag else None, "tag": tag}
        if reward not in node.setdefault("rewards", []):
            node["rewards"].append(reward)


# the part of a delivery text that names one good (from its first to its last per good placeholder on a line)
_PER_GOOD = re.compile(r"\{[^{}\n]*ObjectiveIndex[^{}\n]*\}(?:[^\n]*\{[^{}\n]*ObjectiveIndex[^{}\n]*\})?")


def speech_bubbles(node: Json) -> list[Any]:
    """Text ids of the speech bubbles a step shows (their hint text)."""
    found: list[Any] = []
    for action in node.get("actions") or []:
        if action.get("type") == "ActionSpeechBubble":
            text = _find(action.get("props"), {"HintText"})
            if isinstance(text, dict) and "$text" in text:
                found.append(cast("Json", text)["$text"])
    return found


# placeholder field of an objective text -> the fields of the objective's condition that hold it (first found wins,
# in the order of the asset)
_FIELDS: dict[str, tuple[str, ...]] = {
    "Amount": ("CounterAmount", "Amount", "SellAmount", "NeededPickups", "NeededEvacuations", "MaxAmount"),
    "Context": ("Context", "Item", "Object", "Participant", "DestroyObject", "PickupObject", "EscortObject", "ObjectGUID"),
    "Object": ("Object", "ObjectGUID", "PrebuiltObject"),
    "ExecutionObject": ("DeliveryExecutionPlace", "BringToObject", "ExecutionPlace", "PrebuiltObject"),
    "EscortTarget": ("Destinations",),
    "Survivors": ("MinSurvivors",),
    "TargetValue": ("TargetValue",),
    "NeedCategory": ("Categories",),
    "PopulationLevel": ("PopulationLevels",),
    "TechGUID": ("TechGuid",),
    "ShipHull": ("ShipHull",),
    "FirstModule": ("FirstModule",),
    "TargetParticipant": ("TargetParticipant", "BuyerParticipant"),
    "RightParticipant": ("OtherParticipant", "Participant"),
}
# progress values: zero when the objective starts
_PROGRESS = ("CurrentAmount", "CurrentValue", "CurrentSurvivors")
_SKIPPED_PROPS = {"ConditionQuestObjective", "SignsAndFeedback", "AdditionalContext"}


def _condition_field(key: str, props: Json, shown: Callable[[Any], str | None]) -> str | None:
    """Value of an objective text placeholder ('AssetData(Conditions:QuestCondition.Context).Text') read from the
    objective's condition."""
    if "GetTechProgress" in key:
        return "0 %"
    match = re.search(r"Condition[.:](\w+)", key) or re.search(r"Participant\.(\w+)", key)
    if match is None:
        return None
    field_name = match.group(1)
    if field_name in _PROGRESS:
        return "0"
    if field_name in ("GetDeliveryObject", "GetAmount"):
        goods = cast("list[Json]", _find(props, {"DeliveryGood"}) or [])
        first = goods[0] if goods else {}
        return shown(first.get("Asset" if field_name == "GetDeliveryObject" else "Amount"))
    listed = _find(props, {"PicturePuzzleObjects", "PickupObjects", "SelectObjects"})
    if isinstance(listed, list) and len(cast("list[Any]", listed)) > 1 and field_name in ("Amount", "Context", "Object"):
        # several objects to find / pick up / select: the total and the (different) objects
        objects = cast("list[Any]", listed)
        if field_name == "Amount":
            amounts = [_find(item, {"Amount", "MaxAmount"}) for item in objects]
            return str(int(sum(a if isinstance(a, (int, float)) else 1 for a in amounts)))
        shown_names = [_find(item, {"Object", "PickupObject", "ObjectGUID"}, shown) for item in objects]
        unique = list(dict.fromkeys(n for n in shown_names if isinstance(n, str)))
        if unique:
            return ", ".join(unique)
    names = _FIELDS.get(field_name)
    if names is None:
        return None
    found = _find(props, set(names), shown)
    if found is None and field_name == "Amount":
        # destroy / escort lists: the number of objects
        listed = _find(props, {"DestroyObjectsPrebuilt", "EscortObjectsPrebuilt"})
        if isinstance(listed, list):
            return str(len(cast("list[Any]", listed)))
    return found if isinstance(found, str) else None


def _find(value: Any, names: set[str], shown: Callable[[Any], str | None] | None = None) -> Any:
    """First field (in the order of the asset) with one of ``names``; with ``shown`` the first one that can be shown,
    as text."""
    if isinstance(value, dict):
        body = cast("Json", value)
        for key, inner in body.items():
            if key in _SKIPPED_PROPS:
                continue
            if key in names:
                if shown is None:
                    return inner
                text = shown(inner)
                if text is not None:
                    return text
            found = _find(inner, names, shown)
            if found is not None:
                return found
    elif isinstance(value, list):
        for inner in cast("list[Any]", value):
            found = _find(inner, names, shown)
            if found is not None:
                return found
    return None


_LOCATION = re.compile(r'\{Static\.Tags\.LocationName\("([^"]+)"[^}]*\)\}')


def tidy(text: str) -> str:
    """Game placeholders that only the running game can fill: '{Static.Tags.LocationName("TargetIsle", ...)}' ->
    '[TargetIsle]'."""
    return _LOCATION.sub(lambda match: f"[{match.group(1)}]", text)


def plain(text: str) -> str:
    """Game text without markup, on one line."""
    return " ".join(_TAGS.sub("", tidy(text)).split())


# ---------------------------------------------------------------------- summaries


# plain ASCII: the game font has no mathematical symbols
_COMPARE = {"AtLeast": ">=", "AtMost": "<=", "Equals": "=", "Equal": "=", "LessThan": "<", "GreaterThan": ">", "NotEqual": "!="}


def value_text(value: Any, name: Namer) -> str:
    if isinstance(value, dict):
        if "$ref" in value:
            return name(value["$ref"])
        if "$time" in value:
            return seconds_text(value["$time"])
        if "$text" in value:
            return "(text)"
        inner = {k: v for k, v in value.items() if k != "$type"}
        if len(inner) == 1:
            return value_text(next(iter(inner.values())), name)
        return ", ".join(f"{k}={value_text(v, name)}" for k, v in inner.items())
    if isinstance(value, list):
        return ", ".join(value_text(v, name) for v in value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def type_label(type_name: str) -> str:
    """'ConditionPlayerCounter' -> 'Player counter', 'ActionAddGoodsToItemContainer' -> 'Add goods to item container'."""
    core = re.sub(r"^(Condition|Action)", "", type_name)
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", core).split()
    if not words:
        return type_name
    return " ".join([words[0], *(w.lower() if not w.isupper() else w for w in words[1:])])


def condition_lines(condition: Any, name: Namer, depth: int = 0) -> list[tuple[int, str]]:
    """A precondition list as indented lines: the condition and its sub conditions (all must be met)."""
    if not isinstance(condition, dict):
        return []
    inner: Json = condition.get("PreConditionList", condition)
    lines: list[tuple[int, str]] = []
    first = inner.get("Condition")
    order = ""
    if isinstance(first, dict):
        order = str((first.get("Condition") or {}).get("SubConditionCompletionOrder") or "")
        text = condition_text(first, name)
        if text:
            lines.append((depth, text))
    subs = inner.get("SubConditions") or []
    sub_depth = depth + (1 if lines else 0)
    # how the sub conditions combine: all (default), one of them, or one after the other
    if subs and order in ("MutuallyExclusive", "Linear"):
        lines.append((sub_depth, "one of:" if order == "MutuallyExclusive" else "one after the other:"))
        sub_depth += 1
    for sub in subs:
        lines.extend(condition_lines((sub or {}).get("SubCondition"), name, sub_depth))
    return lines


def condition_text(condition: Json, name: Namer) -> str:
    """One condition in a short form; unknown types list their values."""
    kind = str(condition.get("$type") or "")
    body: Json = condition.get(kind) or {}
    negate = bool((condition.get("ConditionPropsNegatable") or {}).get("NegateCondition"))
    prefix = "NOT " if negate else ""
    if kind == "ConditionAlwaysTrue":
        return "" if not negate else "never"
    if kind == "ConditionPlayerCounter":
        counter = body.get("PlayerCounter", "?")
        context = value_text(body["Context"], name) if body.get("Context") else ""
        op = _COMPARE.get(str(body.get("ComparisonOp", "AtLeast")), str(body.get("ComparisonOp")))
        amount = value_text(body.get("CounterAmount", 0), name)
        scope = body.get("CounterScope")
        tail = f" ({scope})" if scope and scope != "Global" else ""
        return f"{prefix}{counter}{': ' + context if context else ''} {op} {amount}{tail}"
    if kind == "ConditionTimer":
        return f"{prefix}wait {value_text(body.get('TimeLimit'), name)}"
    if kind == "ConditionUnlocked":
        return f"{prefix}unlocked: {value_text(body.get('UnlockNeeded'), name)}"
    if kind == "ConditionCompareVariable":
        op = _COMPARE.get(str(body.get("ComparisonOperation", "Equals")), str(body.get("ComparisonOperation")))
        second = body.get("SecondVariable")
        return f"{prefix}{body.get('VariableToCheck', '?')} {op} {value_text(second, name) if second is not None else 'true'}"
    if kind == "ConditionIsCampaign":
        return "campaign" if not negate else "not in the campaign"
    if kind == "ConditionTechResearched":
        return f"{prefix}researched: {value_text(body, name)}"
    details = value_text(body, name) if body else ""
    return f"{prefix}{type_label(kind)}{': ' + details if details else ''}"


def action_text(action: Json, name: Namer) -> str:
    """One action in a short form."""
    kind = str(action.get("type") or "")
    props: Json = action.get("props") or {}
    body: Json = props.get(kind) or {}
    if kind == "ActionNotification":
        notification: Json = body.get("Notification") or {}
        character = (notification.get("CharacterNotification") or {}).get("Profile")
        sort = str(notification.get("$type") or "Notification")
        return f"{type_label(sort)}{': ' + value_text(character, name) if character else ''}"
    if kind == "ActionUpdateQuestEntry":
        parts = [f"quest log: {value_text(body.get('QuestEntry'), name)}"]
        if body.get("QuestSummary"):
            parts.append("new summary")
        if (body.get("ArchivedState") or {}).get("IsArchived"):
            parts.append("archived")
        if body.get("DeleteQuestEntry"):
            parts.append("removed")
        return ", ".join(parts)
    if kind == "ActionChangeReputation":
        return f"reputation {value_text(body.get('Amount', 0), name)}"
    if kind == "ActionAddGoodsToItemContainer":
        goods = []
        for good in body.get("Goods") or []:
            values = [value_text(v, name) for v in good.values()]
            goods.append(" x".join(reversed(values)) if len(values) == 2 else " ".join(values))
        return "add goods: " + ", ".join(goods)
    if kind == "ActionTagLocation":
        return f"tag location: {body.get('WriteTag', '')}"
    if kind == "ActionTagObject":
        return f"tag objects: {body.get('WriteTag') or body.get('WriteObjectGroupTag') or ''}"
    if kind == "ActionDeleteObjects":
        tag = ((props.get("ObjectFilter") or {}).get("ReadObjectLabelOrTag")) or ""
        return f"remove objects{': ' + tag if tag else ''}"
    if kind == "ActionStartNarrativeSequence":
        return f"dialogue ({len(body.get('DialogeSequence') or [])} lines)"
    if kind == "ActionTriggerParticipantMessage":
        return f"message: {body.get('Trigger', '')}"
    if kind == "ActionEndQuestObjective":
        return f"end objective {value_text(body.get('ObjectiveComponent'), name)}: {body.get('ObjectiveOutput', '')}"
    if kind == "ActionStartStoryline":
        return f"start storyline: {value_text(body.get('StorylineAsset'), name)}"
    if kind == "ActionUnlockAsset":
        return "unlock: " + ", ".join(value_text(i.get("Asset"), name) for i in body.get("UnlockAssets") or [])
    if kind == "ActionLockAsset":
        return "lock: " + ", ".join(value_text(i.get("Asset"), name) for i in body.get("LockAssets") or [])
    if kind == "ActionEffect":
        verb = "start effect" if body.get("StartEffect") else "stop effect"
        return f"{verb}: {value_text(body.get('EffectAsset'), name)}"
    if kind == "ActionSetVariable":
        target = body.get("SetVariableTo")
        return f"{body.get('VariableName', '?')} := {set_value_text(target, name)}"
    if kind == "ActionModifyVariable":
        return f"{body.get('VariableName', '?')} {body.get('Modifier', '')} {value_text(body.get('ModifierVariable'), name)}".strip()
    if kind == "ActionDelayedActions":
        delay = seconds_text(action.get("delay"))
        inner = "; ".join(action_text(a, name) for a in action.get("actions", []))
        return f"after {delay}: {inner}" if delay else inner
    details = value_text(body, name) if body else ""
    if len(details) > 160:
        details = details[:157] + "..."
    return f"{type_label(kind)}{': ' + details if details else ''}"


def variable_change_text(action: Json, name: Namer) -> str:
    """How an action changes a variable: ':= random 55-70', '+ 1', '= true'."""
    kind = str(action.get("type") or "")
    body: Json = (action.get("props") or {}).get(kind) or {}
    if kind == "ActionSetVariable":
        return f":= {set_value_text(body.get('SetVariableTo'), name)}"
    modifier = str(body.get("Modifier") or "Set")
    value = body.get("ModifierVariable")
    shown = value_text(value, name) if value is not None else ""
    symbol = {"Set": ":=", "Add": "+", "Subtract": "-", "Multiply": "x", "Divide": "/"}.get(modifier, modifier)
    return f"{symbol} {shown}".strip() if shown and shown != "None" else symbol


def set_value_text(value: Any, name: Namer) -> str:
    """Right side of an ``ActionSetVariable``: random pool entry, random number, scaling by progress, ..."""
    if not isinstance(value, dict):
        return value_text(value, name)
    kind = str(value.get("$type") or "")
    body: Json = value.get(kind) or {}
    if kind == "SetAssetVariableToRandomPoolEntry":
        return f"random from {value_text(body.get('Pool'), name)}"
    if kind == "SetIntVariableToRandom":
        return f"random {value_text(body.get('Min', 0), name)}-{value_text(body.get('Max', 0), name)}"
    if kind == "SetIntVariableByProgressLevel":
        factors = body.get("ModifierByProgressLevel") or {}
        values = [value_text((v or {}).get("Factor", 1), name) for v in factors.values()] if isinstance(factors, dict) else []
        return f"{value_text(body.get('StartValue'), name)} × progress level ({' / '.join(values)})"
    return f"{type_label(kind.replace('Set', '', 1))}: {value_text(body, name)}" if body else type_label(kind)


@dataclass
class Reward:
    kind: str  # goods, item, effect, reputation, unlock, lock, removeItem, incident, racer
    asset: int | None = None
    amount: Any = None
    stop: bool = False
    trait: str | None = None
    name: Any = None  # ownership: the text id of the object's name
    tag: str | None = None  # ownership: the tag of the object


def rewards_of(node: Json) -> list[Reward]:
    result: list[Reward] = []
    for raw in node.get("rewards", []):
        result.append(
            Reward(
                kind=str(raw.get("kind")),
                asset=raw.get("asset"),
                amount=raw.get("amount"),
                stop=bool(raw.get("stop")),
                trait=raw.get("trait"),
                name=raw.get("name"),
                tag=raw.get("tag"),
            )
        )
    return result


def costs_of(node: Json) -> list[tuple[int, Any]]:
    """Costs of the options of a decision screen: (option index, cost entry)."""
    result: list[tuple[int, Any]] = []
    for index, option in enumerate((node.get("decision") or {}).get("options", [])):
        for cost in option.get("costs", []):
            result.append((index, cost))
    return result


# ---------------------------------------------------------------------- graph levels


@dataclass
class Edge:
    source: int
    target: int
    kind: str
    index: int | None = None
    dashed: bool = False


@dataclass
class Level:
    """The components of one container (storyline or quest line) with the edges between them."""

    container: int
    nodes: list[int]
    edges: list[Edge]
    outside: dict[int, int] = field(default_factory=dict)  # target outside this level -> its container
    hidden: int = 0  # technical steps left out
    options: dict[int, tuple[int, int]] = field(default_factory=dict)  # option node -> (decision screen, option index)
    # end nodes: quest line or state finished -> (quest line / state checker, state index or None)
    ends: dict[int, tuple[int, int | None]] = field(default_factory=dict)
    results: dict[int, tuple[int, bool]] = field(default_factory=dict)  # yes / no node of a check -> (check, yes)
    dead_ends: set[int] = field(default_factory=set)  # branches that end while a parallel branch goes on


def container_of(node: Json, quest: Json) -> int:
    return int(node.get("parent") or quest["guid"])


def containers(quest: Json, nodes: dict[int, Json]) -> list[int]:
    return [quest["guid"], *(g for g, n in nodes.items() if n["kind"] == "QuestLine")]


def is_technical(node: Json) -> bool:
    """A step without anything the player sees or gets: only technical actions."""
    if kind_class(node["kind"]) not in ("sequence",) or node.get("links") or node.get("storylines"):
        return False
    if node.get("notifications") or node.get("dialogue") or node.get("journal") or node.get("rewards"):
        return False
    actions = node.get("actions") or []

    def technical(action: Json) -> bool:
        if action.get("type") == "ActionDelayedActions":
            return all(technical(a) for a in action.get("actions", []))
        return action.get("type") in TECHNICAL_ACTIONS

    return all(technical(a) for a in actions)


def is_hidden_step(node: Json) -> bool:
    """Steps the simplified graph leaves out: action steps (quest log updates, tags, objects, variables, ...)
    unless they give rewards or start another quest."""
    if kind_class(node["kind"]) != "sequence":
        return False
    return not (node.get("rewards") or node.get("storylines") or node.get("notifications") or node.get("dialogue"))


# ---------------------------------------------------------------------- decisions


def _next_screens(guid: int, nodes: dict[int, Json], index: int | None = None) -> list[int]:
    return [
        e["to"]
        for e in nodes[guid].get("edges", [])
        if e["kind"] == "option" and (index is None or e.get("index") == index) and nodes.get(e["to"], {}).get("kind") == "Decision"
    ]


def decision_leaves(root: Json, nodes: dict[int, Json]) -> list[tuple[int, int]]:
    """The options that end a decision, in order: (screen, option index). A root opens a tree of screens; an option
    either shows another screen or ends the decision. Counted depth first, the ending options are the root's
    outputs: output *i* belongs to the *i*-th of them. E.g. *A Feast of Honour*: 'Cut the wine supply' is output 0,
    'Make a speech!' shows a screen with two options, each showing a screen with two answers: outputs 1-4. (The
    options carry no output index; this order is read from the data and fits 375 of 411 decisions, the others have
    fewer outputs than ending options.)"""
    start = next((e["to"] for e in root.get("edges", []) if e["kind"] == "screen"), None)
    found: list[tuple[int, int]] = []
    seen: set[int] = set()

    def visit(screen: int) -> None:
        if screen in seen or nodes.get(screen, {}).get("kind") != "Decision":
            return
        seen.add(screen)
        for index in range(max(len(decision_options(nodes[screen])), 1)):
            following = _next_screens(screen, nodes, index)
            if not following:
                found.append((screen, index))
            for other in following:
                visit(other)

    if start is not None:
        visit(start)
    return found


def decision_outputs(nodes: dict[int, Json]) -> dict[tuple[int, int], tuple[int, int]]:
    """Ending option (screen, option index) -> (decision root, output index)."""
    result: dict[tuple[int, int], tuple[int, int]] = {}
    for guid, node in nodes.items():
        if node["kind"] == "DecisionRoot":
            for output, leaf in enumerate(decision_leaves(node, nodes)):
                result.setdefault(leaf, (guid, output))
    return result


def option_id(screen: int, index: int) -> int:
    """Id of the diagram node of a decision option (negative: no component has it)."""
    return -(screen * 100 + index + 1)


LINE_END = 99  # option index of the 'quest line finished' node
STATE_END = 60  # option index of the 'state finished' nodes: + the state
CHECK_YES = 90  # option index of the 'yes' node of a check, + 1 for 'no'
# actions whose reference to another component is drawn in the tree (they end / stop it)
ENDING_ACTIONS = ("ActionEndQuestObjective", "ActionStopSequenceComponent", "ActionEndSpeechBubble")


def option_of(node_id: int) -> tuple[int, int] | None:
    """(decision screen, option index) of an option node id (also the end nodes: (quest line, LINE_END),
    (state checker, STATE_END + state)), None for components."""
    if node_id >= 0:
        return None
    screen, index = divmod(-node_id - 1, 100)
    return screen, index


def decision_options(node: Json | None) -> list[Json]:
    return list(((node or {}).get("decision") or {}).get("options") or [])


def build_level(quest: Json, nodes: dict[int, Json], container: int, simplify: bool = False) -> Level:
    """Graph of one container: the container node on top, its members, and the edges among them. Edges to
    components of other containers end in ``outside`` stubs. The outputs of a decision root leave from its outcome
    screen, through one node per option. With ``simplify`` action steps are bridged."""
    members = [g for g, n in nodes.items() if g != container and container_of(n, quest) == container]
    member_set = {container, *members}
    edges: list[Edge] = []
    outside: dict[int, int] = {}
    for guid in [container, *members]:
        node = nodes[guid]
        for edge in node.get("edges", []):
            target = edge["to"]
            if guid == container and edge["kind"] != "start":
                if target not in member_set:  # a quest line's output continues on the parent level
                    outside[target] = container_of(nodes[target], quest) if target in nodes else quest["guid"]
                    edges.append(Edge(guid, target, edge["kind"], edge.get("index")))
                continue
            if guid != container and nodes[guid]["kind"] in ("QuestLine",) and edge["kind"] == "start":
                continue  # the inside of a nested quest line
            if target in member_set:
                edges.append(Edge(guid, target, edge["kind"], edge.get("index")))
            elif target in nodes:
                outside[target] = container_of(nodes[target], quest)
                edges.append(Edge(guid, target, edge["kind"], edge.get("index")))
        for link in node.get("links", []):
            if link["to"] in member_set:
                edges.append(Edge(guid, link["to"], "ref", dashed=True))
    level = Level(container, members, edges, outside)
    _decision_flow(level, nodes, member_set)
    _check_results(level, nodes)
    if simplify:
        _bridge_technical(level, nodes)
    return level


def _decision_flow(level: Level, nodes: dict[int, Json], members: set[int]) -> None:
    """A root's outputs leave from the option that ends the decision (see ``decision_leaves``); screens with a real
    choice get a node per option, so the consequences of one option sit below it."""
    by_output = {output: leaf for leaf, output in decision_outputs(nodes).items()}
    for edge in level.edges:
        if edge.kind not in ("option", "optionFailed") or edge.index is None or edge.source not in members:
            continue
        if nodes.get(edge.source, {}).get("kind") != "DecisionRoot":
            continue
        leaf = by_output.get((edge.source, edge.index))
        if leaf is not None and leaf[0] in members:
            edge.source, edge.index = leaf
    by_screen: dict[int, list[Edge]] = defaultdict(list)
    for edge in level.edges:
        if edge.kind in ("option", "optionFailed") and edge.index is not None and nodes.get(edge.source, {}).get("kind") == "Decision":
            by_screen[edge.source].append(edge)
    for screen, edges in by_screen.items():
        options = decision_options(nodes[screen])
        per_option: dict[int, list[Edge]] = defaultdict(list)
        for edge in edges:
            per_option[edge.index or 0].append(edge)
        if len(options) < 2 and all(len(e) < 2 for e in per_option.values()):
            continue  # 'Continue': a labelled edge is enough
        for index in range(max(len(options), max(per_option) + 1)):
            node_id = option_id(screen, index)
            level.options[node_id] = (screen, index)
            level.nodes.append(node_id)
            level.edges.append(Edge(screen, node_id, "choice", index))
            for edge in per_option.get(index, []):
                edge.source = node_id


def build_tree(quest: Json, nodes: dict[int, Json], simplify: bool = False) -> Level:
    """The whole storyline as one graph: quest lines are opened in place (the quest line node leads to its first
    steps). Where the game continues after something has finished, a 'finished' node stands in between:

    * a quest line continues when it is finished: when one of its exits is reached, or when all its branches have
      ended (their last steps lead to the node with dotted lines);
    * a state of a state checker that starts steps fires its outputs when these steps have ended (states without
      own steps fire them as soon as the state is reached).

    The second rule is read from the assets (e.g. 'Is diplomat alive?' in 'Open Markets': the reward follows the
    delivery and fight the alive state starts), the game code is not known."""
    root = quest["guid"]
    lines = {g for g, n in nodes.items() if n["kind"] == "QuestLine"}
    members = [g for g in nodes if g != root]
    edges: list[Edge] = []
    ends: dict[int, tuple[int, int | None]] = {}
    for guid in [root, *members]:
        node = nodes[guid]
        started = {e.get("index") for e in node.get("edges", []) if e["kind"] == "stateStart"}
        for edge in node.get("edges", []):
            if edge["to"] not in nodes:
                continue
            source = guid
            if guid in lines and edge["kind"] != "start":
                source = option_id(guid, LINE_END)
                ends[source] = (guid, None)
            elif edge["kind"] == "state" and edge.get("index") is not None and edge.get("index") in started:
                source = option_id(guid, STATE_END + int(edge["index"]))
                ends[source] = (guid, int(edge["index"]))
            edges.append(Edge(source, edge["to"], edge["kind"], edge.get("index")))
        for link in node.get("links", []):
            # only references that act on the other step (end an objective, stop a sequence); data references
            # (where goods come from, which object to check) are listed in the details only
            if link["to"] in nodes and any(action in link.get("path", "") for action in ENDING_ACTIONS):
                edges.append(Edge(guid, link["to"], "ends", dashed=True))
    # the storyline is finished as well when its exits are reached or all its branches have ended
    ends.setdefault(option_id(root, LINE_END), (root, None))
    for guid, node in nodes.items():  # a loop starts its quest line (or the storyline) again: back to it
        if node["kind"] == "Loop":
            edges.append(Edge(guid, int(node.get("parent") or root), "loop"))
    for guid, node in nodes.items():  # the exits of a quest line (or of the storyline) finish it
        line = int(node.get("parent") or root)
        if guid != root and (line in lines or line == root) and kind_class(node["kind"]) in ("end", "success"):
            end = option_id(line, LINE_END)
            ends.setdefault(end, (line, None))
            edges.append(Edge(guid, end, "exit"))
    level = Level(root, [*members, *ends], edges, ends=ends)
    _decision_flow(level, nodes, set(nodes))
    _check_results(level, nodes)
    if simplify:
        _bridge_technical(level, nodes)
        _drop_end_shortcuts(level, nodes)
    _connect_ends(level, nodes)
    return level


def _connect_ends(level: Level, nodes: dict[int, Json]) -> None:
    """Where steps without a successor lead:

    * a side step that happens together with a step that goes on (an objective leads to a message and to an action
      step; the message goes on) joins the steps after its sibling: the quest goes on after both;
    * otherwise the last steps of a quest line / of the steps a state starts lead to its 'finished' node."""
    flow = [e for e in level.edges if not e.dashed]
    has_output = {e.source for e in flow}
    following: dict[int, list[Edge]] = defaultdict(list)
    preceding: dict[int, list[int]] = defaultdict(list)
    for edge in flow:
        following[edge.source].append(edge)
        preceding[edge.target].append(edge.source)
    visible = set(level.nodes)

    def last_step(guid: int, own_end: int | None = None) -> bool:
        if guid in has_output or guid == own_end or guid not in visible:
            return False
        if guid in level.ends:
            return own_end is not None  # a quest line finished without anything after it: the storyline goes on
        node = nodes.get(guid)
        return node is None or kind_class(node["kind"]) not in ("end", "success", "loop")

    def join_targets(guid: int) -> list[int]:
        """The next steps of the siblings that leave the same step through the same output (they run at the same
        time; a declined offer or another option is no sibling). Next to a decision: its screen."""
        targets: list[int] = []
        for before in preceding.get(guid, []):
            ways = {(e.kind, e.index) for e in following.get(before, []) if e.target == guid}
            for edge in following.get(before, []):
                sibling = edge.target
                if sibling == guid or (edge.kind, edge.index) not in ways:
                    continue
                if sibling in level.ends or sibling not in has_output:
                    continue
                outputs = following.get(sibling, [])
                if any(o.kind == "choice" for o in outputs):
                    continue  # a screen with options: its options are not the next step of the side step
                screens = [o.target for o in outputs if o.kind == "screen"]
                for target in screens or [o.target for o in outputs if o.kind != "loop"]:
                    if target != guid and target not in preceding.get(guid, []) and target not in targets:
                        targets.append(target)
        return targets

    def depth_below(guid: int, limit: int) -> int:
        """How many steps the flow goes on below ``guid`` (breadth first, at most ``limit``)."""
        seen = {guid}
        frontier = [guid]
        depth = 0
        while frontier and depth < limit:
            frontier = [e.target for g in frontier for e in following.get(g, []) if e.kind != "loop" and e.target not in seen]
            seen.update(frontier)
            depth += 1 if frontier else 0
        return depth

    def outlived(guid: int) -> bool:
        """A parallel branch (the same output of a step above, e.g. three 'next') goes on further than this one:
        the branch just ends, the quest goes on."""
        seen = {guid}
        frontier = [(guid, 0)]
        while frontier:
            child, distance = frontier.pop(0)
            for before in preceding.get(child, []):
                for edge in following.get(before, []):
                    if edge.target != child or edge.kind == "loop":
                        continue
                    siblings = [
                        e.target
                        for e in following.get(before, [])
                        if e.target != child and (e.kind, e.index) == (edge.kind, edge.index) and e.target not in level.ends
                    ]
                    if any(1 + depth_below(s, distance + 2) > distance + 1 for s in siblings):
                        return True
                if before not in seen:
                    seen.add(before)
                    frontier.append((before, distance + 1))
        return False

    joined: set[int] = set()
    for guid in list(level.nodes):
        if last_step(guid):
            targets = join_targets(guid)
            level.edges.extend(Edge(guid, target, "join") for target in targets)
            if targets:
                joined.add(guid)
            elif outlived(guid):
                level.dead_ends.add(guid)
                joined.add(guid)

    # states first: a step that finishes a state does not finish the quest line around it as well
    for end, (owner, state) in sorted(level.ends.items(), key=lambda item: item[1][1] is None):
        if state is None:

            def inside(guid: int, owner: int = owner) -> bool:
                return int(nodes[guid].get("parent") or level.container) == owner and guid != level.container

            scope = [g for g in level.nodes if g in nodes and inside(g)]
            scope += [o for o, (screen, _) in level.options.items() if inside(screen)]
            scope += [r for r, (check, _) in level.results.items() if inside(check)]
            scope += [e for e, (line, st) in level.ends.items() if st is None and line != owner and inside(line)]
        else:
            queue = [e.target for e in flow if e.source == owner and e.kind == "stateStart" and e.index == state]
            scope = []
            while queue:
                guid = queue.pop(0)
                if guid in scope or guid == end or guid in level.ends:
                    continue
                scope.append(guid)
                queue.extend(e.target for e in following.get(guid, []))
        for guid in scope:
            if guid not in joined and last_step(guid, end):
                level.edges.append(Edge(guid, end, "done"))
                joined.add(guid)
    # 'finished' nodes nothing leads to and nothing follows (a storyline whose steps all go on elsewhere)
    used = {e.source for e in level.edges} | {e.target for e in level.edges}
    for end in [e for e in level.ends if e not in used]:
        del level.ends[end]
        level.nodes.remove(end)


def _check_results(level: Level, nodes: dict[int, Json]) -> None:
    """A check with a 'yes' and a 'no' output gets a node for each, side by side right below it, so its two
    outcomes read as alternatives (without them the shorter branch ran straight through the longer one)."""
    by_check: dict[int, list[Edge]] = defaultdict(list)
    for edge in level.edges:
        if edge.kind in ("true", "false") and edge.source in nodes and not edge.dashed:
            by_check[edge.source].append(edge)
    for check, edges in by_check.items():
        if {e.kind for e in edges} != {"true", "false"}:
            continue  # only one outcome leads on: a plain edge is enough
        for yes in (True, False):
            node_id = option_id(check, CHECK_YES + (0 if yes else 1))
            level.results[node_id] = (check, yes)
            level.nodes.append(node_id)
            level.edges.append(Edge(check, node_id, "resultYes" if yes else "resultNo"))
            for edge in edges:
                if (edge.kind == "true") == yes:
                    edge.source = node_id


def _drop_end_shortcuts(level: Level, nodes: dict[int, Json]) -> None:
    """An output that leads straight to an end component (through hidden quest log steps) while the same output
    reaches it through visible steps as well (a message, a reward): only the visible way is drawn. E.g. 'Find
    the barrels of wine' -> (archive the quest log) -> End, and -> Diana's thanks -> reward -> End."""
    following: dict[int, list[Edge]] = defaultdict(list)
    for edge in level.edges:
        if not edge.dashed:
            following[edge.source].append(edge)

    def reaches(start: int, goal: int) -> bool:
        seen = {start}
        queue = [start]
        while queue:
            guid = queue.pop()
            if guid == goal:
                return True
            for edge in following.get(guid, []):
                if edge.kind != "loop" and edge.target not in seen:
                    seen.add(edge.target)
                    queue.append(edge.target)
        return False

    dropped: list[Edge] = []
    for edge in level.edges:
        if edge.dashed or kind_class(nodes.get(edge.target, {}).get("kind", "")) not in ("end", "success"):
            continue
        others = [e for e in following.get(edge.source, []) if e is not edge and (e.kind, e.index) == (edge.kind, edge.index)]
        if any(reaches(o.target, edge.target) for o in others):
            dropped.append(edge)
    level.edges = [e for e in level.edges if all(e is not d for d in dropped)]


def _bridge_technical(level: Level, nodes: dict[int, Json]) -> None:
    hidden = [g for g in level.nodes if g in nodes and is_hidden_step(nodes[g])]
    for guid in hidden:
        incoming = [e for e in level.edges if e.target == guid and not e.dashed]
        outgoing = [e for e in level.edges if e.source == guid and not e.dashed]
        ending = [e for e in level.edges if e.source == guid and e.dashed and e.kind == "ends"]
        kept = [e for e in level.edges if e.source != guid and e.target != guid]
        for into in incoming:
            for out in outgoing:
                if out.target != into.source:
                    kept.append(Edge(into.source, out.target, into.kind, into.index, into.dashed))
            # what the hidden step ends (other objectives) is ended by the step before it
            kept.extend(Edge(into.source, e.target, "ends", dashed=True) for e in ending if e.target != into.source)
        level.edges = kept
    level.nodes = [g for g in level.nodes if g not in set(hidden)]
    level.hidden = len(hidden)
    # the same connection twice after bridging (two technical steps in parallel)
    unique: dict[tuple[int, int, str, int | None, bool], Edge] = {}
    for edge in level.edges:
        unique.setdefault((edge.source, edge.target, edge.kind, edge.index, edge.dashed), edge)
    level.edges = list(unique.values())


@dataclass
class Placed:
    guid: int
    layer: int
    order: int
    x: float = 0.0
    y: float = 0.0


def layout(
    level: Level, node_width: float = 190.0, node_height: float = 64.0, gap_x: float = 34.0, gap_y: float = 56.0
) -> dict[int, Placed]:
    """Layered top-down layout: the container on top, each component below its predecessors (longest path),
    the order within a layer by the mean position of the predecessors. Outside stubs sit below their source."""
    ids = [level.container, *level.nodes, *level.outside]
    known = set(ids)
    flow = [e for e in level.edges if not e.dashed and e.source in known and e.target in known]
    successors: dict[int, list[int]] = defaultdict(list)
    for edge in flow:
        if edge.target not in successors[edge.source]:
            successors[edge.source].append(edge.target)
    # remove cycles: edges back to a node on the current depth first path are ignored for the layering
    back: set[tuple[int, int]] = set()
    state: dict[int, int] = {}
    roots = [level.container, *(g for g in ids if g != level.container)]
    for root in roots:
        if root in state:
            continue
        stack: list[tuple[int, int]] = [(root, 0)]
        state[root] = 1
        while stack:
            guid, index = stack[-1]
            children = successors.get(guid, [])
            if index < len(children):
                stack[-1] = (guid, index + 1)
                child = children[index]
                if state.get(child) == 1:
                    back.add((guid, child))
                elif child not in state:
                    state[child] = 1
                    stack.append((child, 0))
            else:
                state[guid] = 2
                stack.pop()
    forward = [(e.source, e.target) for e in flow if (e.source, e.target) not in back and e.source != e.target]
    predecessors: dict[int, list[int]] = defaultdict(list)
    for source, target in forward:
        predecessors[target].append(source)
    # longest path layering in topological order
    indegree = {g: 0 for g in ids}
    for _, target in forward:
        indegree[target] += 1
    ready = [g for g in ids if indegree[g] == 0]
    ready.sort(key=lambda g: (g != level.container, ids.index(g)))
    layer: dict[int, int] = {g: 0 for g in ids}
    topo: list[int] = []
    out_edges: dict[int, list[int]] = defaultdict(list)
    for source, target in forward:
        out_edges[source].append(target)
    while ready:
        guid = ready.pop(0)
        topo.append(guid)
        for target in out_edges[guid]:
            layer[target] = max(layer[target], layer[guid] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    for guid in ids:  # unreachable rest (cycles only): below the container
        if guid not in topo:
            topo.append(guid)
            layer[guid] = max(layer[guid], 1)
    if level.container in layer:
        layer[level.container] = 0
        for guid in ids:
            if guid != level.container and layer[guid] == 0:
                layer[guid] = 1
    layers: dict[int, list[int]] = defaultdict(list)
    for guid in topo:
        layers[layer[guid]].append(guid)
    # barycenter ordering, a few sweeps top-down
    position: dict[int, float] = {}
    for depth in sorted(layers):
        row = layers[depth]
        if depth > 0:
            row.sort(
                key=lambda g: (
                    sum(position.get(p, 0.0) for p in predecessors[g]) / len(predecessors[g])
                    if predecessors[g] and any(p in position for p in predecessors[g])
                    else 1e9
                )
            )
        for index, guid in enumerate(row):
            position[guid] = float(index)
    placed: dict[int, Placed] = {}
    widest = max((len(r) for r in layers.values()), default=1)
    for depth, row in layers.items():
        offset = (widest - len(row)) * (node_width + gap_x) / 2
        for index, guid in enumerate(row):
            placed[guid] = Placed(guid, depth, index, x=offset + index * (node_width + gap_x), y=depth * (node_height + gap_y))
    return placed


def edge_label(edge: Edge, nodes: dict[int, Json], text: Callable[[Any], str]) -> str:
    """Label of an edge: the decision option, else the kind (accept, success, true, ...)."""
    if edge.kind in ("option", "optionFailed") and edge.index is not None:
        source = nodes.get(edge.source) or {}
        index = edge.index
        if source.get("kind") == "DecisionRoot":
            leaves = decision_leaves(source, nodes)
            if index < len(leaves):
                screen, index = leaves[index]
                source = nodes.get(screen) or {}
        options = decision_options(source)
        if index < len(options):
            label = plain(text(options[index].get("text")))
            if label:
                return label
        return f"#{index + 1}"
    return edge.kind


def outline(
    level: Level, placed: dict[int, Placed], always_nest: frozenset[int] | set[int] = frozenset()
) -> list[tuple[int, int | None, Edge | None]]:
    """Rows of the component table as an outline of the flow: (component, the row it is nested under or None for
    the container, the edge it is reached by or None after a join).

    A chain stays on one level. Where the flow branches, each branch is nested under the step it leaves from (the
    options of a decision always), side steps that end right away stay on the level. A step several branches lead
    to follows the branches on the level of the step they split at. The steps after ``always_nest`` components (quest lines) are always nested."""

    def order(guid: int) -> tuple[int, int]:
        return (placed[guid].layer, placed[guid].order) if guid in placed else (9999, 0)

    members = set(level.nodes)
    incoming: dict[int, list[Edge]] = defaultdict(list)
    for edge in level.edges:
        if edge.dashed or edge.target not in members or edge.source not in placed or edge.target not in placed:
            continue
        if placed[edge.source].layer < placed[edge.target].layer:
            incoming[edge.target].append(edge)
    parent: dict[int, int] = {}
    via: dict[int, Edge | None] = {}
    kids: dict[int, list[int]] = defaultdict(list)  # reached by a direct edge
    joins: dict[int, list[int]] = defaultdict(list)  # reached from several branches that split here

    def ancestors(guid: int) -> list[int]:
        chain = [guid]
        while guid in parent:
            guid = parent[guid]
            chain.append(guid)
        return chain

    for guid in sorted(members, key=order):
        edges = incoming.get(guid, [])
        sources = list(dict.fromkeys(e.source for e in edges))
        if not sources:
            continue
        common: int | None = sources[0]
        if len(sources) > 1:
            chains = [ancestors(s) for s in sources]
            common = next((a for a in chains[0] if all(a in c for c in chains[1:])), None)
        if len(sources) == 1 or common is None:
            first = min(edges, key=lambda e: order(e.source))
            parent[guid] = first.source
            via[guid] = first
            kids[first.source].append(guid)
        else:
            parent[guid] = common
            via[guid] = None
            joins[common].append(guid)

    def has_more(guid: int) -> bool:
        return bool(kids.get(guid) or joins.get(guid))

    rows: list[tuple[int, int | None, Edge | None]] = []

    def emit(guid: int, holder: int | None) -> None:
        while True:
            direct = sorted(kids.get(guid, []), key=order)
            later = sorted(joins.get(guid, []), key=order)
            options = guid in always_nest or any(g in level.options or g in level.results for g in direct)
            if not options and not later and len(direct) <= 1:
                if not direct:
                    return
                rows.append((direct[0], holder, via[direct[0]]))  # a chain
                guid = direct[0]
                continue
            deep = [g for g in direct if has_more(g)]
            if not options and not later and len(deep) <= 1:
                for leaf in (g for g in direct if not has_more(g)):  # side steps, then the chain goes on
                    rows.append((leaf, holder, via[leaf]))
                if not deep:
                    return
                rows.append((deep[0], holder, via[deep[0]]))
                guid = deep[0]
                continue
            under = None if guid == level.container else guid
            for kid in direct:
                rows.append((kid, under, via[kid]))
                emit(kid, kid)
            for join in later[:-1]:
                rows.append((join, holder, None))
                emit(join, holder)
            if not later:
                return
            rows.append((later[-1], holder, None))
            guid = later[-1]

    emit(level.container, None)
    seen = {row[0] for row in rows}
    for guid in sorted(members, key=order):  # not reached from the container (cycles)
        if guid not in seen and guid not in parent:
            rows.append((guid, None, None))
            emit(guid, None)
            seen = {row[0] for row in rows}
    return rows
