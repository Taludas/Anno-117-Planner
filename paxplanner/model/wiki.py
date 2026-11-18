"""Data of the wiki tab: item catalogue, achievements and fertility sets (loaded on first use), and a readable,
localized description of the game's condition trees (achievement triggers, item boost conditions).

Condition trees use the format of the quest export: ``{"$type": "ConditionX", "ConditionX": {...}}`` with references
``{"$ref": guid}`` and texts ``{"$text": id}``. A trigger is ``{"TriggerCondition": ..., "SubTriggers": [...]}``,
a precondition list ``{"Condition": ..., "SubConditions": [...]}``; ``SubConditionCompletionOrder`` of the parent
says how the children combine (all, one of them, one after the other).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

Json = dict[str, Any]
Translate = Callable[..., str]


def _load(path: Path) -> Json:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return cast("Json", json.load(f))


class WikiData:
    """The wiki's data sets, read when a page first needs them (the item catalogue is several MB)."""

    def __init__(self, directory: Path):
        self.directory = directory
        self._cache: dict[str, Json] = {}

    def _get(self, name: str) -> Json:
        if name not in self._cache:
            self._cache[name] = _load(self.directory / f"{name}.json")
        return self._cache[name]

    @property
    def items(self) -> Json:
        return self._get("item_catalog")

    @property
    def achievements(self) -> Json:
        return self._get("achievements")

    @property
    def fertility_sets(self) -> Json:
        return self._get("fertility_sets")

    @property
    def hall_of_fame(self) -> Json:
        return self._get("hall_of_fame")

    @property
    def festivals(self) -> Json:
        return self._get("festivals")

    @property
    def season_wiki(self) -> Json:
        return self._get("season_wiki")

    @property
    def rivals(self) -> Json:
        return self._get("rivals")

    @property
    def island_atlas(self) -> Json:
        return self._get("island_atlas")

    @property
    def overflow(self) -> Json:
        return self._get("overflow")


# ---------------------------------------------------------------------- condition description


@dataclass
class ConditionLine:
    depth: int
    text: str
    # pools the line refers to (their members are listed by the view)
    pools: list[int] = field(default_factory=list)


@dataclass
class Describer:
    """Turns condition trees into indented lines. ``name`` resolves GUIDs, ``members`` lists the members of a pool
    (empty for other assets), ``text`` resolves text ids, ``quests_of`` names the quests that set a variable."""

    t: Translate
    name: Callable[[int], str]
    members: Callable[[int], list[int]]
    text: Callable[[int], str] = lambda _: ""
    quests_of: Callable[[str], list[str]] = lambda _: []
    attribute: Callable[[str], str] = lambda literal: literal
    # name of a relation zone with the emperor (EffortZone -> "Supporter")
    zone: Callable[[str], str] = lambda literal: type_label(literal)
    # the catalogue entry of an asset (a matcher's "criterion", a pool's "members", "loca")
    asset: Callable[[int], Json] = lambda _: {}

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _context(node: Any) -> bool:
        """Does a filter use the context object (the item's holder)?"""
        if isinstance(node, dict):
            body = cast("Json", node)
            return bool(body.get("UseContextObjects")) or any(Describer._context(v) for v in body.values())
        if isinstance(node, list):
            return any(Describer._context(v) for v in cast("list[Any]", node))
        return False

    def on_item_island(self, condition: Json) -> bool:
        """The condition counts where the item is: its location filter, or the objects it counts, are placed by the
        context object (the item's holder) -> "on this item's island"."""
        object_filter = cast("Json", condition.get("ObjectFilter") or {})
        return self._context(condition.get("ConditionLocationFilter")) or self._context(object_filter.get("ObjectLocations"))

    @staticmethod
    def on_holder(condition: Json) -> bool:
        """The condition checks the item's holder itself (the ship or building it is socketed in)."""
        return bool(cast("Json", condition.get("ObjectFilter") or {}).get("UseContextObjects"))

    def items(self, value: Any) -> str:
        """Items named by a reference: the asset's name; a pool without a name of its own lists its members (up to 8),
        a larger one reads "items"."""
        guid = self.ref_guid(value)
        if guid is None:
            return self.ref(value)
        entry = self.asset(guid)
        members = self.members(guid)
        if members and not entry.get("loca"):
            return "; ".join(self.name(m) for m in members) if len(members) <= 8 else self.t("cond.anyItems")  # names hold commas
        return self.name(guid)

    def holder_requirement(self, condition: Json) -> str | None:
        """What the holder of the item must be or have (``ObjectFilter.Matcher``): socketed in the flagship, a ship
        with at least n (military) modules. None without a matcher criterion."""
        object_filter = cast("Json", condition.get("ObjectFilter") or {})
        matcher = self.ref_guid(object_filter.get("Matcher"))
        criterion = cast("Json", self.asset(matcher).get("criterion") or {}) if matcher is not None else {}
        inner = cast("Json", criterion.get("Criterion") or {})
        ship = cast("Json", inner.get("MatcherCriterionShipConfiguration") or {})
        if not ship:
            return None
        if ship.get("ShipConfiguration"):
            text = self.t("cond.holderIs", holder=self.ref(object_filter.get("ObjectGUID")))
        elif ship.get("RequiredMilitaryModuleCount"):
            text = self.t("cond.holderMilitaryModules", count=self.ref(ship["RequiredMilitaryModuleCount"]))
        elif ship.get("RequiredModuleCount"):
            text = self.t("cond.holderModules", count=self.ref(ship["RequiredModuleCount"]))
        else:
            return None
        return self.t("cond.not", condition=text) if ship.get("Negate") else text

    def ref(self, value: Any) -> str:
        if isinstance(value, dict):
            body = cast("Json", value)
            if "$ref" in body:
                return self.name(int(body["$ref"]))
            if "$text" in body:
                return self.text(int(body["$text"]))
            inner = [v for k, v in body.items() if k != "$type"]
            return ", ".join(self.ref(v) for v in inner)
        if isinstance(value, list):
            return ", ".join(self.ref(v) for v in cast("list[Any]", value))
        if isinstance(value, float) and value.is_integer():
            return f"{int(value):,}"
        if isinstance(value, int) and not isinstance(value, bool):
            return f"{value:,}"
        return str(value)

    @staticmethod
    def ref_guid(value: Any) -> int | None:
        if isinstance(value, dict) and "$ref" in value:
            return int(cast("Json", value)["$ref"])
        return None

    def op(self, value: Any, default: str = "AtLeast") -> str:
        key = str(value or default)
        text = self.t(f"cond.op.{key}")
        return text if text != f"cond.op.{key}" else key

    def word(self, prefix: str, literal: str) -> str:
        """Translated literal (``prefix.literal``) or the literal split into words."""
        text = self.t(f"{prefix}.{literal}")
        return text if text != f"{prefix}.{literal}" else type_label(literal)

    def counter(self, literal: str) -> str:
        text = self.t(f"cond.counter.{literal}")
        return text if text != f"cond.counter.{literal}" else type_label(literal)

    def pools_in(self, *values: Any) -> list[int]:
        found: list[int] = []
        for value in values:
            guid = self.ref_guid(value)
            if guid is not None and self.members(guid):
                found.append(guid)
        return found

    def location(self, condition: Json, scope: Any = None) -> str:
        """' in Albion' / ' on <island>' / ' on one island' from the location filter or the counter scope."""
        places: list[str] = []
        islands: list[str] = []

        def visit(node: Any) -> None:
            if isinstance(node, dict):
                body = cast("Json", node)
                for item in cast("list[Json]", body.get("FixLocations") or []):
                    if item.get("SessionOrRegion"):
                        places.append(self.ref(item["SessionOrRegion"]))
                for item in cast("list[Json]", body.get("Islands") or []):
                    if item.get("Island"):
                        islands.append(self.ref(item["Island"]))
                for key, inner in body.items():
                    if key not in ("FixLocations", "Islands"):
                        visit(inner)
            elif isinstance(node, list):
                for inner in cast("list[Any]", node):
                    visit(inner)

        visit(condition.get("ConditionLocationFilter") or condition.get("LocationFilter"))
        if islands:
            return " " + self.t("cond.onIsland", island=", ".join(islands))
        if places:
            return " " + self.t("cond.inRegion", region=", ".join(places))
        if scope == "Area":
            return " " + self.t("cond.onOneIsland")
        return ""

    # ------------------------------------------------------------------ trees

    def lines(self, tree: Any, depth: int = 0) -> list[ConditionLine]:
        """A trigger ({TriggerCondition, SubTriggers}), a precondition list ({Condition, SubConditions}) or a single
        condition ({"$type": ...})."""
        if not isinstance(tree, dict):
            return []
        node = cast("Json", tree)
        if "$type" in node and node["$type"] in ("PreConditionList", "AutoCreateTrigger"):
            inner = node.get(str(node["$type"]))
            return self.lines(inner if isinstance(inner, dict) else {k: v for k, v in node.items() if k != "$type"}, depth)
        if "Trigger" in node and "TriggerCondition" not in node:
            return self.lines(node["Trigger"], depth)
        condition = node.get("TriggerCondition", node.get("Condition") if "$type" not in node else None)
        children = node.get("SubTriggers") or node.get("SubConditions") or []
        if condition is None and "$type" in node:
            condition, children = node, []
        result: list[ConditionLine] = []
        order = ""
        sub_depth = depth
        if isinstance(condition, dict):
            cond = cast("Json", condition)
            order = str(cast("Json", cond.get("Condition") or {}).get("SubConditionCompletionOrder") or "")
            line = self.condition(cond, depth)
            if line is not None:
                result.append(line)
        subs = [self._child(c) for c in cast("list[Any]", children)]
        subs = [s for s in subs if s is not None]
        # sub triggers / conditions must all be met as well (listed below the condition), unless the parent says
        # "one of them" or "one after the other"
        grouped = len(subs) > 1 and order in ("MutuallyExclusive", "Linear")
        group: list[ConditionLine] = []
        for sub in subs:
            for line in self.lines(sub, sub_depth + 1 if grouped else sub_depth):
                # the same check for several regions / buildings / variants of a ship reads the same: list it once
                if not any(other.depth == line.depth and other.text == line.text for other in [*result, *group]):
                    group.append(line)
        if grouped and sum(1 for line in group if line.depth == sub_depth + 1) > 1:
            result.append(ConditionLine(sub_depth, self.t("cond.oneOf") if order == "MutuallyExclusive" else self.t("cond.inOrder")))
        elif grouped:
            # the alternatives read the same (e.g. three variants of one ship): no "one of" for a single line
            group = [ConditionLine(line.depth - 1, line.text, line.pools) for line in group]
        result.extend(group)
        return result

    @staticmethod
    def _child(child: Any) -> Any:
        if not isinstance(child, dict):
            return None
        body = cast("Json", child)
        return body.get("SubTrigger") or body.get("SubCondition")

    def condition(self, condition: Json, depth: int) -> ConditionLine | None:
        kind = str(condition.get("$type") or "")
        body = cast("Json", condition.get(kind) or {})
        negate = bool(cast("Json", condition.get("ConditionPropsNegatable") or {}).get("NegateCondition"))
        if kind in ("ConditionAlwaysTrue", ""):
            return None
        text, pools = self._text(kind, body, condition)
        if self.on_item_island(condition):
            text += " " + self.t("cond.onItemIsland")
        if negate:
            text = self.t("cond.not", condition=text)
        return ConditionLine(depth, text, pools)

    def _text(self, kind: str, b: Json, c: Json) -> tuple[str, list[int]]:
        t = self.t
        if kind == "ConditionPlayerCounter":
            literal = str(b.get("PlayerCounter") or "?")
            context = b.get("Context")
            what = self.counter(literal) + (f": {self.ref(context)}" if context else "")
            text = t("cond.counterLine", counter=what, op=self.op(b.get("ComparisonOp")), amount=self.ref(b.get("CounterAmount", 0)))
            return text + self.location(c, b.get("CounterScope")), self.pools_in(context)
        if kind == "ConditionCityStatus":
            return t(
                "cond.cityStatus", op=self.op(b.get("StatusComparisonOperator")), status=self.ref(b.get("TargetCityStatus"))
            ) + self.location(c), []
        if kind == "ConditionModulesCoverage":
            owners = cast("Json", cast("Json", b.get("TargetModuleOwners") or {}).get("ObjectFilter") or {})
            target = owners.get("ObjectGUID")
            return (
                t(
                    "cond.modulesCoverage",
                    op=self.op(b.get("ComparisonOperator")),
                    percent=self.ref(b.get("TargetCoverageRatio", 0)),
                    buildings=self.ref(target),
                ),
                self.pools_in(target),
            )
        if kind == "ConditionItemUsed":
            target = b.get("TargetItem")
            what = self.items(target) if target else self.t(f"cond.itemType.{b.get('ItemType')}") if b.get("ItemType") else "?"
            where = cast("Json", c.get("ObjectFilter") or {}).get("ObjectGUID")
            amount = b.get("ItemAmount", 1)
            calc = str(b.get("ItemCountCalculation") or "")
            text = t("cond.itemUsed", amount=self.ref(amount), items=what)
            if b.get("NeedsAllTargetItems"):
                text = t("cond.itemUsedAll", items=what)
            if self.on_holder(c):
                # the items counted are the ones in the item's own holder (villa, building, ship)
                return t("cond.itemUsedWith", amount=self.ref(amount), items=what), self.pools_in(target)
            if where:
                text += " " + t("cond.inBuilding", building=self.ref(where))
            if calc == "InSameArea":
                text += " " + t("cond.onOneIsland")
            elif calc == "InSameObject" and b.get("SocketLocationCount"):
                text = t("cond.itemOnShips", count=self.ref(b["SocketLocationCount"]), items=what)
            elif calc == "InSameObject":
                text += " " + t("cond.sameBuilding")
            return text, self.pools_in(target, where)
        if kind == "ConditionNeedAttributeCounter":
            attribute = str(b.get("NeedAttributeType") or "?")
            text = t(
                "cond.attribute",
                attribute=self.attribute(attribute),
                op=self.op(b.get("ComparisonOpType")),
                amount=self.ref(b.get("NeedAttributeAmount", 0)),
            )
            if b.get("UseGlobalSum"):
                text += " " + t("cond.inTotal")
            return text + self.location(c), []
        if kind == "ConditionCompareVariable":
            variable = str(b.get("VariableToCheck") or "?")
            quests = self.quests_of(variable)
            if quests:
                return t("cond.setByQuest", quests=", ".join(quests)), []
            return t("cond.variable", variable=variable), []
        if kind == "ConditionTradeRouteCount":
            text = t("cond.tradeRoutes", op=self.op(b.get("CountComparisonOp")), count=self.ref(b.get("TradeRouteCount", 1)))
            if b.get("FilterTradeRouteStationCount"):
                text += " " + t("cond.withStops", count=self.ref(b["FilterTradeRouteStationCount"]))
            stations = [
                self.ref(s.get("Province")) for s in cast("list[Json]", b.get("FilterTradeRouteStations") or []) if s.get("Province")
            ]
            if stations:
                text += " " + t("cond.between", places=", ".join(stations))
            return text, []
        if kind == "ConditionEmperorRelation":
            names = [self.zone(str(z)) for z in cast("list[str]", b.get("AllowedZones") or [])]
            names += [self.zone(str(s)) for s in cast("list[str]", b.get("AllowedSpecialStates") or [])]
            return t("cond.emperorRank", rank=", ".join(names) or "?"), []
        if kind == "ConditionUnlocked":
            return t("cond.unlocked", what=self.ref(b.get("UnlockNeeded"))), []
        if kind == "ConditionTechResearched":
            return t("cond.techResearched", tech=self.ref(b.get("TechGuid"))), []
        if kind == "ConditionDiplomacyState":
            state = str(b.get("DesiredSubState") or b.get("DesiredState") or "?")
            return t(
                "cond.diplomacy",
                party=self.ref(b.get("Profile2")),
                state=self.t(f"cond.diplo.{state}") if self.t(f"cond.diplo.{state}") != f"cond.diplo.{state}" else state,
            ), self.pools_in(b.get("Profile2"))
        if kind == "ConditionDiplomacyActionResolved":
            return t("cond.diplomacyAction", action=self.ref(b.get("ActionGUID"))), []
        if kind == "ConditionIsCampaign":
            return t("cond.campaign"), []
        if kind == "ConditionOwnedInHallOfFame":
            return t("cond.hallOfFame", what=self.ref(b.get("Asset"))), self.pools_in(b.get("Asset"))
        if kind == "ConditionNotificationTriggered":
            return t("cond.notification", count=self.ref(b.get("Count", 1)), notification=self.ref(b.get("Notification"))), []
        if kind == "ConditionInfocornersRead":
            return t("cond.infocorners", count=self.ref(b.get("Count", 1))), []
        if kind == "ConditionObjectSelected":
            matcher = cast("Json", c.get("ObjectFilter") or {})
            what = matcher.get("ObjectGUID") or matcher.get("Matcher")
            return t(
                "cond.selected", count=self.ref(b.get("RequiredSelectedObjectCount", 1)), what=self.ref(what) if what else "?"
            ), self.pools_in(what)
        if kind == "ConditionNeedFulfillment":
            return (
                t(
                    "cond.needFulfillment",
                    needs=self.ref(b.get("Needs")),
                    population=self.ref(b.get("PopulationLevels")),
                    op=self.op(b.get("TargetComparisonOp")),
                    percent=self.ref(b.get("TargetValue", 0)),
                )
                + self.location(c),
                self.pools_in(b.get("Needs"), b.get("PopulationLevels")),
            )
        if kind == "ConditionMapRevealed":
            return t(
                "cond.mapRevealed",
                op=self.op(b.get("ComparisonOperator")),
                percent=self.ref(b.get("TargetPercentage", 0)),
                region=self.ref(b.get("Session")),
            ), []
        if kind == "ConditionIrrigationPercentage":
            return t(
                "cond.irrigation", op=self.op(b.get("PercentageComparisonOperator")), percent=self.ref(b.get("Percentage", 0))
            ) + self.location(c), []
        if kind == "ConditionIslandName":
            return t("cond.islandName", name=str(b.get("CustomIslandName") or "?")), []
        if kind == "ConditionRoadQuality":
            roads = [r.get("RoadGUID") for r in cast("list[Json]", b.get("RoadTypes") or [])]
            counted = [self.ref(r.get("RoadGUID")) for r in cast("list[Json]", b.get("RoadTypes") or []) if r.get("AddToPercentage")]
            return t(
                "cond.roads", percent=self.ref(b.get("MinimalPercentage", 0)), roads=", ".join(counted) or self.ref(roads)
            ) + self.location(c), []
        if kind == "ConditionAreaOwnedByHuman":
            return t("cond.areaOwned") + self.location(c), []
        if kind == "ConditionBuildingsInBlueprintmode":
            return t("cond.blueprints", count=self.ref(b.get("BuildingCount", 1))), []
        if kind == "ConditionFactoryProductivity":
            what = cast("Json", c.get("ObjectFilter") or {}).get("ObjectGUID")
            return t(
                "cond.productivity",
                building=self.ref(what),
                op=self.op(b.get("ProductivityComparison")),
                percent=self.ref(b.get("ProductivityThreshold", 0)),
            ), self.pools_in(what)
        if kind == "ConditionIsPaused":
            what = cast("Json", c.get("ObjectFilter") or {}).get("ObjectGUID")
            return t("cond.paused", building=self.ref(what)), self.pools_in(what)
        if kind == "ConditionActiveTrade":
            return t("cond.fullInventory") if b.get("CheckFullInventoryPurchase") else type_label(kind), []
        if kind == "ConditionIsDLCActive":
            dlcs = [self.ref(d.get("DLCAsset")) for d in cast("list[Json]", b.get("DLCAssetList") or [])]
            return t("cond.dlc", dlc=", ".join(dlcs)), []
        if kind == "ConditionObjectCount":
            what = cast("Json", c.get("ObjectFilter") or {}).get("ObjectGUID")
            if self.on_holder(c):
                # the object counted is the item's holder: its matcher says what it must be or have
                requirement = self.holder_requirement(c)
                return requirement or t("cond.holderIs", holder=self.ref(what)), []
            return t(
                "cond.objectCount", op=self.op(b.get("ComparisonOp")), amount=self.ref(b.get("Amount", 1)), what=self.ref(what)
            ) + self.location(c), self.pools_in(what)
        if kind == "ConditionDominantPatron":
            return t("cond.dominantPatron", patron=self.ref(b.get("PatronGUID"))), []
        if kind == "ConditionReligion":
            patron = b.get("ReligionAsset") or b.get("Patron")
            return t("cond.patron", patron=self.ref(patron)) + self.location(c), []
        if kind == "ConditionActiveEmperor":
            return t("cond.emperor", emperor=self.ref(b.get("EmperorParticipant"))), []
        if kind == "ConditionTimer":
            return t("cond.timer", time=duration(b.get("TimeLimit"))), []
        if kind == "ConditionTimePassed":
            return t("cond.timePassed", op=self.op(b.get("TimePassedComp")), time=duration(b.get("TimePassed"))), []
        if kind == "ConditionMaintenance":
            category = str(b.get("MaintenanceCategory") or "?")
            return (
                t(
                    "cond.maintenance",
                    op=self.op(b.get("ComparisonOperator")),
                    percent=self.ref(b.get("TargetPercentage", 0)),
                    category=self.word("cond.maintenanceCategory", category),
                )
                + self.location(c),
                [],
            )
        if kind == "ConditionVolcanoPhaseActive":
            return t("cond.volcanoPhase", phase=self.ref(b.get("VolcanoPhase"))) + self.location(c), []
        if kind == "ConditionGoodProduction":
            text = t(
                "cond.goodProduction",
                good=self.ref(b.get("Good")),
                op=self.op(b.get("ComparisonOperator")),
                amount=self.ref(b.get("AmountPerHour", 0)),
            )
            return text + (" " + t("cond.inTotal") if b.get("UseGlobalSum") else self.location(c)), self.pools_in(b.get("Good"))
        if kind == "ConditionRaceOutcome":
            return t(
                "cond.raceOutcome",
                op=self.op(b.get("CompareRaceFinishPositionOperator"), "Equals"),
                place=self.ref(b.get("CompareRaceFinishPosition", 1)),
            ), []
        if kind == "ConditionItemRacerAttribute":
            what = t("cond.allRacerAttributes") if b.get("CheckAllAttributes") else str(b.get("ItemRacerAttribute") or "?")
            return t("cond.racerMaximum", attribute=what), []
        if kind == "ConditionBuildingRank":
            what = cast("Json", c.get("ObjectFilter") or {}).get("ObjectGUID")
            return t("cond.buildingRankMax", building=self.ref(what)), self.pools_in(what)
        if kind == "ConditionMonumentEventActive":
            events = cast("Json", c.get("ConditionMonumentEventsActive") or b)
            names = [self.ref(e.get("MonumentEventGUID")) for e in cast("list[Json]", events.get("MonumentEventsActive") or [])]
            where = cast("Json", c.get("ObjectFilter") or {}).get("ObjectGUID")
            if not where:
                return t("cond.monumentEventAny", events=", ".join(names) or "?"), []
            return t("cond.monumentEvent", events=", ".join(names) or "?", building=self.ref(where)), []
        if kind == "ConditionNeedCategoryFulfillment":
            categories = ", ".join(self.word("cond.needCat", str(x)) for x in cast("list[Any]", b.get("Categories") or []))
            return (
                t(
                    "cond.needCategory",
                    population=self.ref(b.get("PopulationLevels")),
                    categories=categories,
                    op=self.op(b.get("TargetComparisonOp")),
                    percent=self.ref(b.get("TargetValue", 0)),
                )
                + self.location(c),
                [],
            )
        if kind == "ConditionSectorProjectPhaseActive":
            return t("cond.sectorProject", trader=self.ref(b.get("SectorProjectTrader"))) + self.location(c), []
        if kind == "ConditionHasOverflow":
            return t("cond.overflow") + self.location(c), []
        if kind == "ConditionWarState":
            states = ", ".join(self.word("cond.war", str(x)) for x in cast("list[Any]", b.get("WarStates") or []))
            return t("cond.warState", states=states), []
        if kind == "ConditionInStorage":
            goods = ", ".join(
                f"{self.ref(g.get('Amount', 0))} t {self.ref(g.get('Product'))}" for g in cast("list[Json]", b.get("InStorageGoods") or [])
            )
            return t("cond.inStorage", op=self.op(b.get("InStorageCompareOp")), goods=goods), []
        if kind == "ConditionFestivalActive":
            return t("cond.festival"), []
        if kind == "ConditionRomanization":
            return t("cond.romanization", op=self.op(b.get("ComparisonOperator")), percent=self.ref(b.get("TargetValue", 0))), []
        details = ", ".join(f"{type_label(k)}: {self.ref(v)}" for k, v in b.items()) if b else ""
        return type_label(kind) + (f" ({details})" if details else ""), []


POOL_KINDS = {"Item": "items", "ItemWithBoost": "items", "Tech": "techs"}


def unnamed_pool(t: Translate, members: list[int], template: Callable[[int], str]) -> str:
    """A pool the game gives no name ("AssetPool All Items"): "any of 452 items" by its members' kind."""
    kinds = {
        POOL_KINDS.get(template(g), "buildings" if "Building" in template(g) or template(g) in ("Factory7", "FarmBuilding") else "other")
        for g in members
    }
    kind = kinds.pop() if len(kinds) == 1 else "other"
    return t("wiki.anyOf", count=len(members), kind=t(f"wiki.poolKind.{kind}"))


def zone_text(t: Translate, zones: Json, literal: str, loca: Callable[[Any, str], str]) -> str:
    """A relation zone or special state with the emperor (EffortZone -> "Supporter", RebellionPending -> "Rebellion
    (imminent)") from the exported ``reputationZones``."""
    pending = literal.endswith("Pending")
    base = literal[: -len("Pending")] if pending else literal
    entry = cast("Json", zones.get(base) or {})
    if entry.get("loca"):
        name = loca(entry["loca"], base)
    else:
        key = f"cond.rank.{base}"
        name = t(key) if t(key) != key else type_label(base)
    return t("cond.pendingState", state=name) if pending else name


def duration(value: Any) -> str:
    """{"$time": seconds} -> '17 min' / '24 h'."""
    seconds = float(cast("Json", value).get("$time") or 0) if isinstance(value, dict) else float(value or 0)
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds / 3600:.0f} h"
    if seconds >= 60:
        return f"{seconds / 60:.0f} min"
    return f"{seconds:.0f} s"


def festival_interval(total: float, attribute: float) -> float | None:
    """Minutes until an attribute adds up to a festival's total (the game adds the island's attribute once a minute: its
    tooltip showed ~4 h 14 min for 250,000 at Belief 981 and ~19 h for 100,000 at Happiness 86). A negative attribute
    starts no festival."""
    return total / attribute if attribute > 0 else None


def decision_cost(amount: float, scaling: float, factor: float) -> float:
    """What a decision costs in a game phase (``QuestConfig.GovernorDecisionCostScaling``): 2,500 coins x (1 + 1 x 9) at
    the end of the game, 75 x (1 + 5 x 7) worth of goods."""
    return amount * (1.0 + scaling * factor)


def goods_amount(cost: float, price: float) -> int:
    """Whole tons of a good: the cost divided by its price, rounded down, at least one (the game asked for 3 Beer early,
    75 / 20, and 96 Amphorae at the end, 2,700 / 28)."""
    return max(1, math.floor(cost / price))


def interval_text(minutes: float) -> str:
    """254.8 -> '4 h 14 min', 3000 -> '2 d 2 h' (from two days on)."""
    hours, rest = divmod(int(minutes), 60)
    if hours >= 48:
        days, hours = divmod(hours, 24)
        return f"{days} d {hours} h" if hours else f"{days} d"
    return f"{hours} h {rest} min" if hours and rest else f"{hours} h" if hours else f"{rest} min"


def type_label(name: str) -> str:
    """'ConditionModulesCoverage' -> 'Modules coverage', 'MoneySpentOnRerolls' -> 'Money spent on rerolls'."""
    core = re.sub(r"^Condition", "", name)
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", core).split()
    if not words:
        return name
    return " ".join([words[0], *(w.lower() if not w.isupper() else w for w in words[1:])])


def variable_quests(quests: list[Json]) -> dict[str, list[int]]:
    """Variable name -> the quests whose steps set it (achievements check variables set at the end of a quest line)."""
    result: dict[str, list[int]] = {}
    for quest in quests:
        for node in cast("list[Json]", quest.get("nodes") or []):
            for action in cast("list[Json]", node.get("actions") or []):
                props = cast("Json", action.get("props") or {})
                body = cast("Json", props.get(str(action.get("type") or "")) or {})
                name = body.get("VariableName") or body.get("Variable")
                if isinstance(name, str) and quest["guid"] not in result.setdefault(name, []):
                    result[name].append(quest["guid"])
    return result
