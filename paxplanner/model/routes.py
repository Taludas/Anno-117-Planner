"""Trade routes between the plan's islands: which routes the imports need, how long a ship travels on them and how
many ships of a ship template carry the goods.

Travel model (an estimate - the game steers around islands and the wind turns):
- Positions are the island slots of the map template (``data/maps.json``, from the Anno 117 Seed Finder; the
  campaign's maps of Latium and Albion from the island atlas, read from the game's template files); a voyage
  within a province is the straight line between the two islands times the detour factor (the plan's default
  or the route's own).
- Between provinces a ship sails to the map edge in the direction of the other province (``Session.TransferData``),
  is in transit for the transfer duration and enters the other map from its edge
  towards the province it came from. The map's corner (0, 0) is the bottom vertex; north-west is the upper left edge.
- Speed = base speed x (environment factor + speed buffs): the game adds the percentages (measured: +20 % speed with
  the x1.4 tailwind of the world map gives x1.6, not x1.68). On open water the wind decides (``ShipStats.wind_factor``): from astern
  x1.4 (Nile ships x0.5), fading linearly to neutral at the edge of the favourable wind angle (90 degrees to each
  side), from there growing linearly to x0.7 / x0.1 against the wind. The wind turns: a voyage is
  averaged over all wind directions. In Aegyptus the ships follow the channels of
  the Nile delta (path finding, ``navigation.py``): on the river the current decides (sea ships x0.75 downstream / x0.3
  upstream, Nile ships x1.4 / x0.7). Buffs shrink or amplify these effects. A load above the cargo threshold (50 %)
  slows the ship down (x0.7 when full) - the way back is empty.
- Loading at the supplier's and unloading at the receiver's harbour: tons / (harbour loading speed x harbour
  buffs x ship loading factor x ship loading buffs).
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from typing import TYPE_CHECKING, Any

from paxplanner.model.navigation import PathResult, navigation
from paxplanner.model.project import IslandPlan, Plan, ShipTemplate

if TYPE_CHECKING:
    from paxplanner.model.engine import Engine, IslandResult
    from paxplanner.model.gamedata import GameData

EPS = 1e-9
REGION_MAP = {"Roman": "latium", "Celtic": "albion", "Egyptian": "egypt"}
CAMPAIGN = "Campaign"  # map template of the campaign: fixed maps of Latium and Albion (from the island atlas)
TEMPLATES = ("Archipelago", "Atoll", "Corners", "IslandChains", "Rift")  # the random maps of a new game
# half the side of an island slot in map units (the slot squares of the templates)
SLOT_HALF = {"Small": 128, "Medium": 160, "Large": 216, "XL": 256, "Continental": 384}
SETTLED_KINDS = ("normal", "starter", "volcanic", "continental")  # template islands a player can settle


# ---------------------------------------------------------------------- map


def map_profile(data: GameData, plan: Plan) -> dict[str, Any] | None:
    settings = plan.map
    return (data.maps.get("profiles") or {}).get(f"{settings.template}|{settings.size}|{1 if settings.dlc01 else 0}")


def campaign_template(data: GameData, plan: Plan, region: str | None) -> dict[str, Any] | None:
    """The campaign's map of Latium / Albion when the plan plays the campaign (Latium: the enlarged one with Prophecies
    of Ash), else None."""
    if plan.map.template != CAMPAIGN:
        return None
    template = data.campaign_maps.get(region or "")
    if template is not None and plan.map.dlc01 and template.get("dlc01"):
        return template["dlc01"]
    return template


def campaign_slots(template: dict[str, Any]) -> list[dict[str, Any]]:
    """The islands a player can settle on a campaign map, as map positions plus the template element's corner and
    file (for the savegame import). Fixed islands are named by their file (roman_island_large_01 -> large_01,
    celtic_island_campaign_player_02 -> player_02, the continental island -> Cinis), random slots are numbered
    (#0 ...) in template order: the enlarged Latium map only appends slots, so the numbers stay the same."""
    result: list[dict[str, Any]] = []
    number = 0
    for element in template.get("elements", []):
        if element["type"] != "island" or element.get("kind") not in SETTLED_KINDS:
            continue
        file = str(element.get("file") or "")
        if element.get("kind") == "continental":
            key = label = "Cinis"
        elif file:
            key = re.sub(r"^(roman|celtic)_island_(campaign_)?", "", file)
            label = key.replace("_", " ").title()
        else:
            key = label = f"#{number}"
            number += 1
        half = float(element.get("w", 256)) / 2.0
        result.append(
            {
                "slot": key,
                "label": label,
                "x": element["x"] + half,
                "y": element["y"] + half,
                "size": element.get("size", "Small"),
                "starter": element.get("kind") == "starter",
                "corner": (element["x"], element["y"]),
                "file": file,
            }
        )
    return result


def map_positions(data: GameData, plan: Plan, region: str | None) -> list[dict[str, Any]]:
    """Island positions of a province's map: {"slot": key, "label", "x", "y", "size", "starter"}."""
    kind = REGION_MAP.get(region or "")
    if kind == "egypt":
        egypt = data.maps.get("egypt") or {}
        return [
            {"slot": i["name"], "label": i["name"].replace("_", " ").title(), "x": i["x"], "y": i["y"], "size": i["size"], "starter": False}
            for i in egypt.get("islands", [])
        ]
    campaign = campaign_template(data, plan, region)
    if campaign is not None:
        return campaign_slots(campaign)
    profile = map_profile(data, plan)
    if profile is None or kind is None:
        return []
    result = [
        {"slot": str(s["index"]), "label": f"#{s['index']}", "x": s["x"], "y": s["y"], "size": s["size"], "starter": s["starter"]}
        for s in profile[kind]
    ]
    if kind == "latium" and plan.map.dlc01 and data.maps.get("cinis"):
        cinis = data.maps["cinis"]
        result.append({"slot": "Cinis", "label": "Cinis", "x": cinis["x"], "y": cinis["y"], "size": "Continental", "starter": False})
    return result


def map_specials(data: GameData, plan: Plan, region: str | None) -> list[dict[str, Any]]:
    kind = REGION_MAP.get(region or "")
    # Aegyptus: its map template knows every third party (Valeria's village, Heron's island and his sector project's
    # dock) and the pirate; the Seed Finder's map only one trader
    campaign = data.egypt_template if kind == "egypt" else campaign_template(data, plan, region)
    if kind == "egypt" and campaign is None:
        return list((data.maps.get("egypt") or {}).get("specials", []))
    if campaign is not None:
        # third parties (Calidus among them) and raiders, at the middle of their island
        return [
            {
                "kind": "Raider" if e["kind"] == "raider" else "Trader",
                "x": e["x"] + float(e.get("w", 256)) / 2.0,
                "y": e["y"] + float(e.get("w", 256)) / 2.0,
            }
            for e in campaign.get("elements", [])
            if e["type"] == "island" and e.get("kind") in ("trader", "raider")
        ]
    profile = map_profile(data, plan)
    return list(profile.get(f"{kind}Specials", [])) if profile and kind else []


def special_slots(data: GameData, plan: Plan, region: str | None) -> list[dict[str, Any]]:
    """The third parties' and raiders' islands of a province's map as positions a harbour can take (a trader's or a
    pirate's island a savegame's routes load at): "trader_1", "trader_2", "raider_1", ... in map order."""
    counts: dict[str, int] = {}
    result: list[dict[str, Any]] = []
    for special in map_specials(data, plan, region):
        kind = str(special.get("kind") or "Trader")
        counts[kind] = counts.get(kind, 0) + 1
        result.append(
            {
                "slot": f"{kind.lower()}_{counts[kind]}",
                "label": f"{kind} {counts[kind]}",
                "x": special["x"],
                "y": special["y"],
                "size": "Small",
                "starter": False,
                "special": kind,
            }
        )
    return result


def all_positions(data: GameData, plan: Plan, region: str | None) -> list[dict[str, Any]]:
    """Every position of a province's map: the islands a player settles and the third parties' and raiders' islands."""
    return map_positions(data, plan, region) + special_slots(data, plan, region)


def map_bounds(data: GameData, plan: Plan, region: str | None) -> tuple[float, float]:
    """(lowest, highest) coordinate of the province's map on both axes."""
    kind = REGION_MAP.get(region or "")
    if kind == "egypt":
        egypt = data.maps.get("egypt") or {}
        return float(egypt.get("origin", 20)), float(egypt.get("size", 1890))
    campaign = campaign_template(data, plan, region)
    if campaign is not None:
        return 0.0, float((campaign.get("size") or [2048])[0])
    profile = map_profile(data, plan)
    if profile is None:
        return 0.0, 2048.0
    return 0.0, float(profile["latiumSize"] if kind == "latium" else profile.get("albionSize", 2048))


def island_position(data: GameData, plan: Plan, island: IslandPlan) -> tuple[float, float] | None:
    if island.map_slot is None:
        return None
    region = data.session_region(island.session)
    slot = next((p for p in all_positions(data, plan, region) if p["slot"] == island.map_slot), None)
    return (float(slot["x"]), float(slot["y"])) if slot else None


def edge_distance(position: tuple[float, float], direction: str | None, bounds: tuple[float, float]) -> float:
    """Distance from a position to the map edge a ship leaves by (NorthWest = upper left edge, y = max). With
    Prophecies of Ash the whole north-west and north-east edges of Latium move out (measured in game)."""
    low, high = bounds
    x, y = position
    return {
        "NorthWest": high - y,
        "NorthEast": high - x,
        "SouthEast": y - low,
        "SouthWest": x - low,
        "North": min(high - x, high - y),
        "South": min(x - low, y - low),
        "East": min(high - x, y - low),
        "West": min(x - low, high - y),
    }.get(direction or "", min(x - low, y - low, high - x, high - y))


# ---------------------------------------------------------------------- ships


@dataclass
class ShipStats:
    ship: dict[str, Any]
    speed: float  # map units per second at no wind, empty (base speed x (1 + speed buffs))
    slots: int
    stack: float
    transfer: float  # factor on the speed between the provinces (1.4 = +40 %, captains like Marinus of Sidon)
    world_speed: float  # speed on the world map: base speed and speed buffs at favourable wind; load and wind don't count
    loading: float  # factor on the harbour's loading speed
    good_factor: float  # speed factor with the wind from dead astern
    bad_factor: float  # speed factor with the wind from dead ahead
    along_factor: float  # speed factor downstream on a river (Aegyptus)
    against_factor: float  # speed factor upstream
    cargo_threshold: float
    cargo_full: float  # speed factor when fully loaded
    wind_angle: float = 90.0  # favourable wind angle: degrees to each side of dead astern with a tailwind bonus
    base_speed: float = 0.0  # the ship type's base speed (no buffs)
    bonus: float = 0.0  # speed buffs as a fraction (+20 % = 0.2), added to the wind / current / world map factor
    buffs: dict[str, float] = field(default_factory=dict)  # summed buff values (for display)

    def transfer_seconds(self, duration: float, reference: float) -> float:
        """Time between two provinces: the game's transfer durations hold for a ship of the reference speed (5.348 =
        a quinquireme with favourable wind); faster ships need less (measured: a trireme 13:20 instead of 15:00).
        Speed and transfer buffs add to the favourable wind factor (measured: Penteconter 12:00, with Shuemsaf +20 %
        10:30 = x1.6 / x1.4, with Marinus boosted +15 % / +50 % 8:12 = x2.05 / x1.4)."""
        if duration <= 0:
            return 0.0
        factor = reference / self.world_speed if reference > 0 and self.world_speed > 0 else 1.0
        return duration * factor

    def speed_at(self, factor: float) -> float:
        """Speed with an environment factor (wind, river current): base speed x (factor + speed buffs)."""
        return self.base_speed * max(0.01, factor + self.bonus)

    @property
    def along_speed(self) -> float:
        """Speed relative to the base speed downstream (river current + speed buffs)."""
        return max(0.01, self.along_factor + self.bonus)

    @property
    def against_speed(self) -> float:
        """Speed relative to the base speed upstream (river current + speed buffs)."""
        return max(0.01, self.against_factor + self.bonus)

    @property
    def capacity(self) -> float:
        return self.slots * self.stack

    def cargo_factor(self, load: float) -> float:
        """Speed factor at ``load`` (0..1 of the capacity)."""
        if load <= self.cargo_threshold or self.cargo_threshold >= 1:
            return 1.0
        share = (min(1.0, load) - self.cargo_threshold) / (1.0 - self.cargo_threshold)
        return 1.0 - (1.0 - self.cargo_full) * share

    @property
    def headwind_angle(self) -> float:
        """Degrees to each side of dead ahead with a headwind effect: everything outside the favourable wind angle
        (measured: a Nile Skiff 45 degrees off the bow is still at about x0.55 of a Penteconter; the Reddit curve rises
        in a straight line from the edge of the favourable angle to dead ahead)."""
        return max(0.0, 180.0 - self.tail_angle)

    @property
    def tail_angle(self) -> float:
        return max(0.0, min(180.0, self.wind_angle))

    def wind_factor(self, angle: float) -> float:
        """Speed factor with the wind ``angle`` degrees off dead astern (0 = tailwind, 180 = headwind). The bonus and
        the headwind effect fade out linearly towards the edge of the favourable wind angle (measured in game; the linear
        shape fits the side-by-side Nile Skiff runs with the smallest aiming errors)."""
        angle = abs(angle) % 360.0
        angle = 360.0 - angle if angle > 180.0 else angle
        tail, head = self.tail_angle, self.headwind_angle
        if angle < tail:
            return 1.0 + (self.good_factor - 1.0) * (1.0 - angle / tail)
        if head > 0 and angle > 180.0 - head:
            return 1.0 + (self.bad_factor - 1.0) * (1.0 - (180.0 - angle) / head)
        return 1.0

    @cached_property
    def sea_time_factor(self) -> float:
        """Seconds per map unit at a base speed of 1 on open water (wind + speed buffs), averaged over all wind
        directions (the wind turns)."""
        steps = 360
        return sum(1.0 / max(0.01, self.wind_factor((i + 0.5) * 180.0 / steps) + self.bonus) for i in range(steps)) / steps

    @property
    def average_speed(self) -> float:
        """Speed on open water averaged over all wind directions (by time, as a voyage takes it), empty."""
        return self.base_speed / self.sea_time_factor if self.base_speed > 0 else 0.0

    @property
    def average_wind_factor(self) -> float:
        """The average speed relative to the speed without wind."""
        return self.average_speed / self.speed if self.speed > 0 else 1.0

    def path_seconds(self, path: PathResult | None, load: float) -> float:
        """Time for a path found on the Aegyptus grid (its time is for a speed of 1)."""
        if path is None or self.base_speed <= 0:
            return 0.0
        return path.time / (self.base_speed * self.cargo_factor(load))

    def seconds(self, distance: float, load: float) -> float:
        """Travel time over ``distance`` on open water (wind averaged over all directions)."""
        if distance <= 0 or self.base_speed <= 0:
            return 0.0
        return distance * self.sea_time_factor / (self.base_speed * self.cargo_factor(load))


def ship_buffs(data: GameData, plan: Plan, template: ShipTemplate) -> list[int]:
    """Ship buffs of the template: modules, captain and the researched discoveries / empire effects for this ship."""
    return [buff for _, _, buffs in ship_buff_sources(data, plan, template) for buff in buffs]


def ship_buff_sources(data: GameData, plan: Plan, template: ShipTemplate) -> list[tuple[str, int, list[int]]]:
    """Where the ship buffs come from: (kind, GUID, buffs) per module ("module"), the captain ("captain") and each
    effect reaching the ship - with its source: "tech" (the discovery's GUID), "patron", "island", "global" or
    "switched" (switched on by the player; the effect's GUID)."""
    ships = data.ships
    result: list[tuple[str, int, list[int]]] = []
    for module in template.modules:
        buffs = (ships.get("modules") or {}).get(str(module), {}).get("buffs", [])
        if buffs:
            result.append(("module", module, list(buffs)))
    captain = next((c for c in ships.get("captains", []) if c["guid"] == template.captain), None)
    if captain:
        result.append(
            ("captain", captain["guid"], list(captain["boostBuffs"] if template.boosted and captain["boostBuffs"] else captain["buffs"]))
        )
    effects = ships.get("effects") or {}
    automatic = automatic_effects(data, plan)
    for effect in active_effects(data, plan):
        entry = effects.get(str(effect))
        if not entry or template.ship not in entry["targets"]:
            continue
        kind = automatic.get(effect, "switched")
        guid = effect
        if kind == "tech":
            guid = next((t for t in plan.techs if effect in (data.techs.get(t) or {}).get("effects", [])), effect)
        result.append((kind, guid, list(entry["buffs"])))
    return result


def automatic_effects(data: GameData, plan: Plan) -> dict[int, str]:
    """Effects the plan grants by itself -> source kind: researched discoveries, the dominant patron (Neptune:
    Triton's Conch), the wonders of patrons worshipped on an island (devotion threshold), empire-wide effects and
    island effects (festivals)."""
    result: dict[int, str] = {}
    for tech in plan.techs:
        for effect in (data.techs.get(tech) or {}).get("effects", []):
            result.setdefault(effect, "tech")
    patron = data.patrons.get(plan.dominant_patron or -1)
    for entry in (patron or {}).get("dominantEffects", []):
        result.setdefault(entry["effect"], "patron")
    from paxplanner.model.engine import active_wonder_patrons  # (the engine module imports this one's types)

    for patron in active_wonder_patrons(data, plan.islands):
        wonder = (data.patrons.get(patron) or {}).get("wonder")
        if wonder:
            result.setdefault(wonder, "patron")
    for island in plan.islands:
        for effect in island.island_effects:
            result.setdefault(effect, "island")
    for effect in plan.global_effects:
        result.setdefault(effect, "global")
    return result


def active_effects(data: GameData, plan: Plan) -> list[int]:
    """Every effect reaching ships or harbours: the plan's own and the ones the player switched on."""
    return [*automatic_effects(data, plan), *(e for e in plan.ship_effects)]


def optional_ship_effects(data: GameData) -> list[dict[str, Any]]:
    """Ship effects the plan cannot derive (decisions, quests) - one per name and value."""
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    buffs = data.ships.get("buffs") or {}
    for guid, effect in (data.ships.get("effects") or {}).items():
        if effect["sources"] or effect.get("scope") == "Local" or not effect.get("loca"):
            continue
        values = repr(sorted((k, v) for b in effect["buffs"] for k, v in (buffs.get(str(b)) or {}).items()))
        key = (str(effect["loca"].get("english")), values)
        if key in seen:
            continue
        seen.add(key)
        result.append({**effect, "guid": int(guid)})
    return result


def round_half_up(value: float) -> int:
    """Commercial rounding (2.5 -> 3), as the game rounds a ship's workforce - not Python's round half to even."""
    return math.floor(round(value, 6) + 0.5)  # round(…, 6): 15 x (1 - 0.9) is 1.4999… in floating point


def template_upkeep(data: GameData, template: ShipTemplate, plan: Plan | None = None) -> tuple[dict[int, float], dict[int, float]]:
    """Upkeep of one ship with its modules (product -> amount: money and workforce) and its build costs.

    Upkeep buffs of the captain and of effects reaching the ship (``plan``) scale the money and the workforce, e.g.
    Connmhach: workforce -80 %. The game rounds the workforce of each ship to a whole number (commercial rounding), so
    a Penteconter (3 x 0.2 = 0.6 -> 1) needs as many workers as a Trireme (7 x 0.2 = 1.4 -> 1)."""
    ship = next((s for s in data.ships.get("ships", []) if s["guid"] == template.ship), None)
    parts = [ship] if ship else []
    parts += [m for m in ((data.ships.get("modules") or {}).get(str(g)) for g in template.modules) if m]
    maintenance: dict[int, float] = defaultdict(float)
    costs: dict[int, float] = defaultdict(float)
    for part in parts:
        for entry in part.get("maintenance", []):
            maintenance[entry["product"]] += entry["amount"]
        for entry in part.get("costs", []):
            costs[entry["product"]] += entry["amount"]
    total: dict[str, float] = defaultdict(float)
    for buff in ship_buffs(data, plan or Plan(), template):
        for key, value in ((data.ships.get("buffs") or {}).get(str(buff)) or {}).items():
            total[key] += value
    money_factor = max(0.0, 1.0 + total.get("maintenance", 0.0) / 100.0)
    workforce_factor = max(0.0, 1.0 + total.get("workforce", 0.0) / 100.0)
    upkeep: dict[int, float] = {}
    for product, amount in maintenance.items():
        if data.is_workforce(product):
            upkeep[product] = float(round_half_up(amount * workforce_factor))
        else:
            upkeep[product] = amount * money_factor
    return upkeep, dict(costs)


def ship_stats(data: GameData, plan: Plan, template: ShipTemplate) -> ShipStats | None:
    ship = next((s for s in data.ships.get("ships", []) if s["guid"] == template.ship), None)
    if ship is None:
        return None
    total: dict[str, float] = defaultdict(float)
    for buff in ship_buffs(data, plan, template):
        for key, value in ((data.ships.get("buffs") or {}).get(str(buff)) or {}).items():
            total[key] += value
    good, bad = ship["wind"]["favorable"], ship["wind"]["unfavorable"]
    # the extra sail amplifies the favourable wind (negative reduction), oars and captains reduce the headwind penalty;
    # beyond 100 % the penalty turns into a bonus (oars + Windbreaker = 150 %: x1.15 against the wind, measured)
    good_factor = 1.0 + (good - 1.0) * (1.0 - total.get("tailwind", 0.0) / 100.0)
    bad_factor = max(0.05, 1.0 - (1.0 - bad) * (1.0 - total.get("headwind", 0.0) / 100.0))
    along = ship["current"]["along"]
    against = max(0.05, 1.0 - (1.0 - ship["current"]["against"]) * max(0.0, 1.0 - total.get("current", 0.0) / 100.0))
    cargo_full = 1.0 - (1.0 - ship["cargo"]["atFullLoad"]) * max(0.0, 1.0 - total.get("cargoImpact", 0.0) / 100.0)
    bonus = total.get("speed", 0.0) / 100.0
    return ShipStats(
        ship=ship,
        speed=ship["speed"] * max(0.0, 1.0 + bonus),
        # every module takes one cargo slot (50 t)
        slots=max(0, int(ship["slots"] + total.get("slots", 0.0)) - len(template.modules)),
        stack=float(ship.get("stack") or 50.0),
        transfer=max(0.1, (100.0 + total.get("transfer", 0.0)) / 100.0),
        # on the world map a ship sails at its favourable-wind factor plus speed and transfer buffs (measured; wind buffs
        # and load do not count): the Nile ships (x0.5) are much slower between the provinces than the sea ships (x1.4)
        world_speed=ship["speed"] * max(0.05, ship["wind"]["favorable"] + bonus + total.get("transfer", 0.0) / 100.0),
        loading=ship.get("loadingFactor", 1.0) * max(0.1, (100.0 + total.get("loading", 0.0)) / 100.0),
        good_factor=good_factor,
        bad_factor=bad_factor,
        along_factor=along,
        against_factor=against,
        cargo_threshold=ship["cargo"]["threshold"] if ship["cargo"]["affected"] else 1.0,
        cargo_full=cargo_full,
        wind_angle=ship["wind"].get("angle", 90.0) + total.get("windAngle", 0.0),
        base_speed=ship["speed"],
        bonus=bonus,
        buffs=dict(total),
    )


def transfer_reference(data: GameData) -> float:
    """Ship speed the province transfer durations are made for (``SessionTransferFeature.ReferenceUnitSpeed``)."""
    return float((data.ships.get("transferBalancing") or {}).get("referenceSpeed") or 0.0)


def harbours_of(data: GameData, region: str | None) -> list[dict[str, Any]]:
    """The buildings of a region that load trade ships: the trading post levels and the trading pier (an extra pier
    the player builds to load at 2 t/s)."""
    return [h for h in data.ships.get("harbours", []) if h.get("region") == region]


def is_pier(harbour: dict[str, Any]) -> bool:
    return "Pier" in str(harbour.get("name") or "")


def trading_posts(data: GameData, region: str | None) -> list[dict[str, Any]]:
    """The trading post levels of a region (every island has exactly one)."""
    return [h for h in harbours_of(data, region) if not is_pier(h)]


def trading_pier(data: GameData, region: str | None) -> dict[str, Any] | None:
    return next((h for h in harbours_of(data, region) if is_pier(h)), None)


def island_harbour(data: GameData, island: IslandPlan) -> dict[str, Any] | None:
    """The island's trading post (an old plan that chose the trading pier as its harbour: the basic trading post)."""
    posts = trading_posts(data, data.session_region(island.session))
    return next((h for h in posts if h["guid"] == island.harbour), None) or (posts[0] if posts else None)


def island_piers(data: GameData, island: IslandPlan) -> int:
    """Trading piers of the island (an old plan that chose the trading pier as its harbour: one)."""
    pier = trading_pier(data, data.session_region(island.session))
    legacy = pier is not None and island.harbour == pier["guid"]
    return max(island.piers, 1 if legacy else 0)


def island_harbour_buildings(data: GameData, island: IslandPlan) -> list[tuple[dict[str, Any], int]]:
    """(building, number) of everything loading ships on the island: the trading post and the trading piers."""
    result: list[tuple[dict[str, Any], int]] = []
    post = island_harbour(data, island)
    if post is not None:
        result.append((post, 1))
    pier = trading_pier(data, data.session_region(island.session))
    piers = island_piers(data, island)
    if pier is not None and piers > 0:
        result.append((pier, piers))
    return result


def harbour_bonus(data: GameData, plan: Plan, island: IslandPlan, harbour: dict[str, Any] | None = None) -> float:
    """Loading speed bonus (%) of a harbour building of the island (default: its trading post): effects reaching it
    (Mercury: Storecraft) and the item in a villa whose radius covers the harbour (Julia Publica; assumed to reach
    the trading piers as well)."""
    harbour = harbour or island_harbour(data, island)
    if harbour is None:
        return 0.0
    buffs = data.ships.get("harbourBuffs") or {}
    effects = data.ships.get("harbourEffects") or {}
    bonus = 0.0
    for effect in active_effects(data, plan):
        entry = effects.get(str(effect))
        if entry and harbour["guid"] in entry["targets"]:
            bonus += sum(buffs.get(str(b), 0.0) for b in entry["buffs"])
    slot = island.harbour_item
    item = next((i for i in data.ships.get("harbourItems", []) if slot and i["guid"] == slot.item), None)
    if item and slot:
        bonus += sum(buffs.get(str(b), 0.0) for b in (item["boostBuffs"] if slot.boosted and item["boostBuffs"] else item["buffs"]))
    return bonus


def building_speed(data: GameData, plan: Plan, island: IslandPlan, harbour: dict[str, Any]) -> float:
    """Tons per second one berth of a harbour building loads onto a ship, with the island's bonuses."""
    return float(harbour["loadingSpeed"]) * max(0.1, 1.0 + harbour_bonus(data, plan, island, harbour) / 100.0)


def harbour_speed(data: GameData, plan: Plan, island: IslandPlan) -> float:
    """Tons per second the island loads onto one ship: a ship docks at one berth, the fastest one (the trading post
    from the second level on, else as fast as a trading pier)."""
    speeds = [building_speed(data, plan, island, h) for h, _ in island_harbour_buildings(data, island)]
    return max(speeds) if speeds else 2.0


def harbour_capacity(data: GameData, plan: Plan, island: IslandPlan) -> float:
    """Tons per minute the trading post and the trading piers of the island can load and unload together: each
    building serves one ship at a time (``LoadingPier.NumOfPiers`` = 2 in the data is a relic of Anno 1800 - in game a
    loading building has one berth)."""
    return 60.0 * sum(count * building_speed(data, plan, island, h) for h, count in island_harbour_buildings(data, island))


def harbour_demand(routes: list[Route], island: IslandPlan) -> float:
    """Tons per minute the routes load (as supplier) and unload (as receiver) at the island."""
    return sum(r.rate for r in routes if island.id in (r.source.id, r.target.id))


# ---------------------------------------------------------------------- routes


@dataclass
class Voyage:
    """One way from the supplier to the receiver (seconds and map units)."""

    sea_out: float = 0.0  # straight distance in the supplier's province (to the other island or to the map edge)
    sea_in: float = 0.0  # straight distance in the receiver's province (only between provinces)
    # Aegyptus: legs found on the navigation grid (start cells, end cells), out and back (the current differs)
    paths_out: list[tuple[list[int], list[int]]] = field(default_factory=list)
    paths_back: list[tuple[list[int], list[int]]] = field(default_factory=list)
    transfer: float = 0.0  # seconds between the provinces for the reference ship (the game's transfer duration)
    missing: list[str] = field(default_factory=list)  # island ids without a map position
    detour: float = 110.0  # % of the straight line applied to the distances


@dataclass
class Route:
    key: str
    source: IslandPlan
    target: IslandPlan
    goods: dict[int, float]  # product -> t/min
    voyage: Voyage
    template: ShipTemplate | None = None
    stats: ShipStats | None = None
    outbound: float = 0.0  # seconds loaded
    back: float = 0.0  # seconds empty
    handling: float = 0.0  # seconds loading + unloading per trip
    round_trip: float = 0.0  # seconds (the time from the game's statistics, if entered)
    computed_round_trip: float = 0.0  # seconds from the distances and speeds
    stock_limited: list[int] = field(default_factory=list)  # goods a ship loads more of than a governor's harbour holds
    ships: int = 0  # ships on the route (suggested or set)
    suggested: int = 0
    loads: dict[int, float] = field(default_factory=dict)  # product -> tons per ship and trip
    slots_used: int = 0
    enough: bool = True  # the ships can carry the goods
    distance: float = 0.0  # map units sailed one way (straight legs with detour, Aegyptus along the channels)
    paths: list[PathResult] = field(default_factory=list)  # the Aegyptus legs of the way out (for the map)
    paths_back: list[PathResult] = field(default_factory=list)  # ... and of the way back

    @property
    def rate(self) -> float:
        return sum(self.goods.values())

    @property
    def utilization(self) -> float:
        capacity = self.stats.capacity if self.stats else 0.0
        return sum(self.loads.values()) / capacity if capacity else 0.0


def route_key(source: str, target: str) -> str:
    return f"{source}>{target}"


def supplier_island(plan: Plan, supplier: str) -> IslandPlan | None:
    """The island a route starts at: one of the plan, or a governor's harbour standing in for one."""
    island = plan.island(supplier)
    if island is not None:
        return island
    source = plan.governor_source(supplier)
    return IslandPlan(source.name, source.session, id=supplier, map_slot=source.map_slot) if source else None


def needed_routes(engine: Engine, results: dict[str, IslandResult]) -> list[Route]:
    """Routes the imports of the plan need: per (supplier island, receiving island) the goods in t/min."""
    plan = engine.plan
    goods: dict[tuple[str, str], dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for island in plan.islands:
        result = results.get(island.id)
        if result is None:
            continue
        for product in island.supplied_by:
            amount = result.imports.get(product, 0.0)
            for supplier, tons in engine.import_split(island, product, amount).items():
                if supplier != "trade" and tons > EPS and supplier_island(plan, supplier) is not None:
                    goods[(supplier, island.id)][product] += tons
    routes: list[Route] = []
    for (source_id, target_id), products in goods.items():
        source, target = supplier_island(plan, source_id), plan.island(target_id)
        if source is None or target is None:
            continue
        key = route_key(source_id, target_id)
        settings = plan.routes.get(key)
        detour = settings.detour if settings and settings.detour else None
        trip = voyage(engine.data, plan, source, target, detour)
        routes.append(Route(key, source, target, dict(products), trip, distance=trip.sea_out + trip.sea_in))
    order = {island.id: index for index, island in enumerate(plan.islands)}
    routes.sort(key=lambda r: (order.get(r.source.id, -1), order.get(r.target.id, -1)))
    return routes


def _harbour_cells(data: GameData, island: IslandPlan, plan: Plan | None = None) -> list[int] | None:
    """Aegyptus: the water cells at the island's harbour stretches (None outside Aegyptus or without a grid); a third
    party's or raider's island: the water around it."""
    nav = navigation(data)
    region = data.session_region(island.session)
    if nav is None or REGION_MAP.get(region or "") != "egypt":
        return None
    cells = nav.harbours.get(island.map_slot or "")
    if cells:
        return cells
    special = next((s for s in special_slots(data, plan or Plan(), region) if s["slot"] == island.map_slot), None)
    return nav.water_near(float(special["x"]), float(special["y"])) if special else []


def voyage(data: GameData, plan: Plan, source: IslandPlan, target: IslandPlan, detour_percent: float | None = None) -> Voyage:
    result = Voyage()
    result.detour = detour_percent or plan.map.detour
    start = island_position(data, plan, source)
    end = island_position(data, plan, target)
    result.missing = [i.id for i, pos in ((source, start), (target, end)) if pos is None]
    detour = result.detour / 100.0
    nav = navigation(data)
    start_cells, end_cells = _harbour_cells(data, source, plan), _harbour_cells(data, target, plan)
    if source.session == target.session:
        if start_cells is not None and end_cells is not None:  # Aegyptus: along the channels, no detour factor
            if start_cells and end_cells:
                result.paths_out = [(start_cells, end_cells)]
                result.paths_back = [(end_cells, start_cells)]
        elif start and end:
            result.sea_out = math.dist(start, end) * detour
        return result
    transfers = data.ships.get("transfers") or {}
    out = (transfers.get(str(source.session)) or {}).get(str(target.session)) or {}
    back = (transfers.get(str(target.session)) or {}).get(str(source.session)) or {}
    result.transfer = float(out.get("seconds") or back.get("seconds") or 0.0)
    # Aegyptus: to / from a border point along the channels, then the ship sails on beyond the edge before it vanishes
    leave = float((data.ships.get("transferBalancing") or {}).get("maxLeaveDistance") or 0.0)
    if start_cells is not None and nav is not None:
        edge = nav.exit_cells(out.get("direction"), *map_bounds(data, plan, data.session_region(source.session)), start_cells)
        if start_cells and edge:
            result.paths_out.append((start_cells, edge))
            result.paths_back.append((edge, start_cells))
            result.sea_out = leave
    elif start:
        bounds = map_bounds(data, plan, data.session_region(source.session))
        result.sea_out = edge_distance(start, out.get("direction"), bounds) * detour
    if end_cells is not None and nav is not None:
        edge = nav.exit_cells(back.get("direction"), *map_bounds(data, plan, data.session_region(target.session)), end_cells)
        if end_cells and edge:
            result.paths_out.append((edge, end_cells))
            result.paths_back.insert(0, (end_cells, edge))
            result.sea_in = leave
    elif end:
        bounds = map_bounds(data, plan, data.session_region(target.session))
        result.sea_in = edge_distance(end, back.get("direction"), bounds) * detour
    return result


def short_island(name: str) -> str:
    """large_07 -> L07 (as the Seed Finder labels the Aegyptus islands)."""
    kind, _, number = name.partition("_")
    return f"{kind[:1].upper()}{number}" if number else name


@dataclass
class ChannelOption:
    via: int | None  # None = the fastest path
    path: PathResult
    islands: list[str]  # the islands along its own stretch (L07, S03)


def channel_options(data: GameData, plan: Plan, route: Route, back: bool, stats: ShipStats, count: int = 3) -> list[ChannelOption]:
    """Aegyptus: the fastest path of a route direction and clearly different ones through other channels, each named
    after the islands along the stretch only it uses - the player picks the one seen in game."""
    nav = navigation(data)
    legs = route.voyage.paths_back if back else route.voyage.paths_out
    if nav is None or not legs:
        return []
    start, end = legs[0]
    found = nav.alternatives(start, end, stats.along_speed, stats.against_speed, stats.sea_time_factor, count)
    islands = [(i["name"], i["x"], i["y"]) for i in (data.maps.get("egypt") or {}).get("islands", [])]
    options: list[ChannelOption] = []
    for index, (via, path) in enumerate(found):
        others = {c for k, (_, p) in enumerate(found) if k != index for c in p.cells}
        own = [c for c in path.cells if c not in others] or path.cells
        counts: dict[str, int] = defaultdict(int)
        for cell in own:
            x, y = (cell % nav.size + 0.5) * nav.cell, (cell // nav.size + 0.5) * nav.cell
            name = min(islands, key=lambda i: (i[1] - x) ** 2 + (i[2] - y) ** 2)[0] if islands else ""
            counts[name] += 1
        names = [short_island(n) for n, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:2] if n]
        options.append(ChannelOption(via, path, names))
    return options


def plan_route(data: GameData, plan: Plan, route: Route, template: ShipTemplate | None, ships: int | None = None) -> Route:
    """Travel times with the template's ship and the ships needed to carry the route's goods (or the given number)."""
    route.template = template
    route.stats = ship_stats(data, plan, template) if template else None
    stats = route.stats
    if stats is None or stats.capacity <= 0 or route.rate <= EPS:
        return route
    load_speed = harbour_speed(data, plan, route.source) * stats.loading
    unload_speed = harbour_speed(data, plan, route.target) * stats.loading
    transfer = stats.transfer_seconds(route.voyage.transfer, transfer_reference(data))
    distance = route.voyage.sea_out + route.voyage.sea_in
    # Aegyptus legs: the fastest path for this ship (river current and wind), out and back
    nav = navigation(data)
    sea = stats.sea_time_factor

    settings = plan.routes.get(route.key)
    manual = settings.manual_minutes * 60.0 if settings and settings.manual_minutes else None

    def find(legs: list[tuple[list[int], list[int]]], via: int | None) -> list[PathResult]:
        """The legs of one direction (at most one in Aegyptus) through the channel the player chose."""
        found = [nav.path(a, b, stats.along_speed, stats.against_speed, sea, via) for a, b in legs] if nav else []
        return [f for f in found if f is not None]

    paths_out = find(route.voyage.paths_out, settings.via_out if settings else None)
    paths_back = find(route.voyage.paths_back, settings.via_back if settings else None)
    route.paths_back = paths_back
    route.paths = paths_out
    route.distance = distance + sum(p.length for p in paths_out)

    def trip(load_tons: float) -> tuple[float, float, float]:
        load = load_tons / stats.capacity
        out = stats.seconds(distance, load) + sum(stats.path_seconds(p, load) for p in paths_out) + transfer
        back = stats.seconds(distance, 0.0) + sum(stats.path_seconds(p, 0.0) for p in paths_back) + transfer
        handling = load_tons / load_speed + load_tons / unload_speed if load_speed > 0 and unload_speed > 0 else 0.0
        return out, back, handling

    def carry(count: int) -> tuple[dict[int, float], float, tuple[float, float, float]]:
        """Loads per ship and trip for ``count`` ships (fixed point: the round trip depends on the load)."""
        times = trip(0.0)
        for _ in range(50):
            round_trip = sum(times)
            loads = {p: rate * round_trip / 60.0 / count for p, rate in route.goods.items()}
            new = trip(min(sum(loads.values()), stats.capacity))
            converged = abs(sum(new) - round_trip) < 1e-6
            times = new
            if converged:
                break
        round_trip = manual if manual else sum(times)
        return {p: rate * round_trip / 60.0 / count for p, rate in route.goods.items()}, round_trip, times

    def slots(loads: dict[int, float]) -> int:
        return sum(math.ceil(tons / stats.stack - 1e-9) for tons in loads.values())

    suggested = 1
    while suggested < 999:
        loads, _, _ = carry(suggested)
        if slots(loads) <= stats.slots:
            break
        suggested += 1
    count = ships if ships and ships > 0 else suggested
    loads, round_trip, (out, back, handling) = carry(count)
    route.suggested = suggested
    route.ships = count
    route.loads = loads
    route.slots_used = slots(loads)
    route.enough = route.slots_used <= stats.slots
    route.outbound, route.back, route.handling, route.round_trip = out, back, handling, round_trip
    route.computed_round_trip = out + back + handling
    source = plan.governor_source(route.source.id)
    if source is not None:
        route.stock_limited = [p for p, tons in loads.items() if (limit := source.limits.get(p)) is not None and tons > limit]
    return route


def template_for(plan: Plan, route_key_: str) -> ShipTemplate | None:
    settings = plan.routes.get(route_key_)
    chosen = settings.template if settings else None
    template = next((t for t in plan.ship_templates if t.id == chosen), None)
    return template or (plan.ship_templates[0] if plan.ship_templates else None)


def plan_routes(engine: Engine, results: dict[str, IslandResult]) -> list[Route]:
    plan = engine.plan
    routes = needed_routes(engine, results)
    for route in routes:
        settings = plan.routes.get(route.key)
        plan_route(engine.data, plan, route, template_for(plan, route.key), settings.ships if settings else None)
    return routes
