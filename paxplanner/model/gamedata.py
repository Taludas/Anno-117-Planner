"""Read-only access to the game data exported by the Asset Extractor (``data/game/*.json``).

All lookups are keyed by GUID (int). Localized names are resolved through ``GameData.name()``.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from paxplanner.paths import DATA_DIR, GAME_DATA_DIR

MONEY = 1010017

# DLC 1 Prophecies of Ash (volcano, obsidian goods, ...), 2 The Hippodrome, 3 Dawn of the Delta (Aegyptus)
DLCS = (1, 2, 3)
DLC_REGIONS = {3: "Egyptian"}
_DLC_TAG = re.compile(r"(?:^|[^a-z])dlc0?([123])(?![0-9])", re.IGNORECASE)


def dlc_of(entry: dict[str, Any] | None) -> int | None:
    """DLC of an exported asset: its icon path (``.../dlc03/...``) or internal name (``Tech DLC01 ...``) tells, else
    the region (goods, buildings and residents only found in Aegyptus belong to Dawn of the Delta)."""
    if not entry:
        return None
    for text in (entry.get("icon") or "", entry.get("name") or ""):
        match = _DLC_TAG.search(str(text))
        if match:
            return int(match.group(1))
    regions = entry.get("productionRegions") or entry.get("regions")
    if regions:
        dlcs = {dlc for dlc, region in DLC_REGIONS.items() if region in regions}
        if dlcs and all(r in DLC_REGIONS.values() for r in regions):
            return next(iter(dlcs))
    return None


def _load(directory: Path, name: str, default: Any = None) -> Any:
    path = directory / f"{name}.json"
    if default is not None and not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


@dataclass
class Factory:
    raw: dict[str, Any]
    guid: int
    output: int
    output_amount: float
    cycle_time: float
    inputs: list[tuple[int, float]]
    regions: list[str]
    workforce: int | None
    workforce_amount: float
    money: float
    in_build_menu: bool
    extra_outputs: list[tuple[int, float]] = field(default_factory=list)

    @property
    def per_minute(self) -> float:
        """Output per building and minute at 100 % productivity."""
        return self.output_amount * 60.0 / self.cycle_time if self.cycle_time else 0.0


class GameData:
    def __init__(self, directory: Path = GAME_DATA_DIR, disabled_dlcs: frozenset[int] | set[int] = frozenset()):
        self.directory = directory
        self.disabled_dlcs = frozenset(disabled_dlcs)
        self.disabled_regions = {DLC_REGIONS[d] for d in self.disabled_dlcs if d in DLC_REGIONS}
        self.manifest = _load(directory, "manifest")
        self.languages: list[str] = self.manifest["languages"]
        self.icon_files: dict[str, str] = self.manifest["icons"]

        regions = _load(directory, "regions")
        self.regions: dict[int, dict[str, Any]] = {r["guid"]: r for r in regions["regions"]}
        self.region_by_id: dict[str, dict[str, Any]] = {r["id"]: r for r in regions["regions"] if r.get("id")}
        self.sessions: dict[int, dict[str, Any]] = {s["guid"]: s for s in regions["sessions"]}
        # island names of the game by text line: the regions' default names, rival cities, names set by quests
        self.island_names: dict[str, dict[str, str]] = regions.get("islandNames") or {}

        population = _load(directory, "population")
        self.population_groups = population["populationGroups"]
        self.levels: dict[int, dict[str, Any]] = {lvl["guid"]: lvl for lvl in population["populationLevels"]}
        self.residences: dict[int, dict[str, Any]] = {r["guid"]: r for r in population["residences"]}
        self.workforce: dict[int, dict[str, Any]] = {w["guid"]: w for w in population["workforce"]}
        self.residence_by_level: dict[int, dict[str, Any]] = {r["populationLevel"]: r for r in population["residences"]}

        needs = _load(directory, "needs")
        self.needs: dict[int, dict[str, Any]] = {n["guid"]: n for n in needs["needs"]}
        self.need_attributes = {a["id"]: a for a in needs["needAttributes"]}
        self.need_categories = {c["id"]: c for c in needs["needCategories"]}

        products = _load(directory, "products")
        self.products: dict[int, dict[str, Any]] = {p["guid"]: p for p in products["products"]}
        self.product_filters = products["productFilters"]

        self.buildings: dict[int, dict[str, Any]] = {int(k): v for k, v in _load(directory, "buildings").items()}

        production = _load(directory, "production")
        self.fuel = production.get("fuel")
        self.field_modules: dict[int, dict[str, Any]] = {m["guid"]: m for m in production["fieldModules"]}
        self.silo_modules = production["modules"]
        self.factories: dict[int, Factory] = {}
        self.producers: dict[int, list[Factory]] = {}
        for raw in production["factories"]:
            factory = Factory(
                raw=raw,
                guid=raw["guid"],
                output=raw["outputs"][0]["product"],
                output_amount=raw["outputs"][0]["amount"] or 1.0,
                cycle_time=raw["cycleTime"],
                inputs=[(i["product"], i["amount"]) for i in raw["inputs"]],
                regions=raw["regions"],
                workforce=raw["workforce"],
                workforce_amount=raw["workforceAmount"],
                money=raw["money"],
                in_build_menu=raw["inBuildMenu"],
                extra_outputs=[(o["product"], o["amount"]) for o in raw["outputs"][1:]],
            )
            self.factories[factory.guid] = factory
            self.producers.setdefault(factory.output, []).append(factory)
        for producers in self.producers.values():
            producers.sort(key=lambda f: (not f.in_build_menu, f.guid))

        self.buffs: dict[int, dict[str, Any]] = {int(k): v for k, v in _load(directory, "buffs").items()}
        self.effects: dict[int, dict[str, Any]] = {int(k): v for k, v in _load(directory, "effects").items()}
        self.items: dict[int, dict[str, Any]] = {i["guid"]: i for i in _load(directory, "items")}
        techs = _load(directory, "techs")
        self.techs: dict[int, dict[str, Any]] = {t["guid"]: t for t in techs["techs"]}
        self.tech_layout: dict[str, Any] = techs.get("layout") or {}
        self.tech_categories = {c["guid"]: c for c in techs["techCategories"]}
        religion = _load(directory, "religion")
        self.religion_balancing = religion["balancing"]
        self.patrons: dict[int, dict[str, Any]] = {p["guid"]: p for p in religion["patrons"]}
        # the game's infotip lines of every patron effect (effect GUID -> lines), for the wiki
        self.patron_effect_lines: dict[int, list[dict[str, Any]]] = {int(k): v for k, v in religion.get("effectLines", {}).items()}
        # assets a patron's wonder unlocks (Epona: every silo module, Sobek: the dovecote) -> that patron
        self.wonder_unlocks: dict[int, int] = {a: p["guid"] for p in religion["patrons"] for a in p.get("wonderUnlocks") or []}
        self.difficulty = _load(directory, "difficulty")
        self.trade = _load(directory, "trade")
        self.infrastructure = _load(directory, "infrastructure")
        # trade routes: ships, modules, captains, ship buffs, harbours, travel between the provinces
        self.ships: dict[str, Any] = _load(directory, "ships", {})
        # island slots of the map templates (imported from the Anno 117 Seed Finder)
        maps_file = DATA_DIR / "maps.json"
        self.maps: dict[str, Any] = json.loads(maps_file.read_text(encoding="utf-8")) if maps_file.exists() else {}
        self.ui_texts: dict[str, dict[str, str]] = _load(directory, "ui_texts")
        self.ui_icons: dict[str, str] = _load(directory, "ui_icons", {})
        self.city_status: dict[str, list[dict[str, Any]]] = _load(directory, "city_status", {})
        # volcano eruption cycles (Latium): phases with durations and effects, effects that need an unlock
        self.volcanoes: list[dict[str, Any]] = [] if 1 in self.disabled_dlcs else _load(directory, "volcano", [])
        self.volcano_effects: dict[int, dict[str, Any]] = {}
        for config in self.volcanoes:
            max_level = 1 + int(config["defaultMaximumFactor"])
            for entry in config["effects"]:
                self.volcano_effects[entry["effect"]] = {
                    **entry,
                    "region": config["region"],
                    "maxLevel": max_level,
                    "maxLevelWithTech": max_level + int(config["increasePerTech"]),
                    "maximumIncreaseTech": config["maximumIncreaseTech"],
                }
        self.seasons: list[dict[str, Any]] = [c for c in _load(directory, "seasons", []) if c.get("region") not in self.disabled_regions]
        self.wonders: dict[int, dict[str, Any]] = {w["guid"]: w for w in self.infrastructure.get("wonders", [])}
        if self.disabled_dlcs:
            self._remove_dlc_content()
        self.governors: list[dict[str, Any]] = self.trade.get("governors", [])
        # non-player participants the player delivers to for a construction project (Heron's Pyramid Restoration
        # Project): their project's name, for a savegame's exports
        self.sector_projects: list[dict[str, Any]] = _load(directory, "sector_projects", [])
        # values the engine derives from the game data once (difficulty tables, ...)
        self.engine_cache: dict[str, Any] = {}
        # effects a finished sector project gives every island of a region (restored Pyramid: Belief, game 3.0.2):
        # effect GUID -> {"project", "region", "attributes"}; the plan has them in ``global_effects`` once finished
        self.project_area_effects: dict[int, dict[str, Any]] = {}
        for project in self.sector_projects:
            if any(r in self.disabled_regions for r in project.get("regions") or []):
                continue  # the project's DLC is not owned: none of its effects exist, the other regions' neither
            for entry in project.get("finishedEffects") or []:
                region = self.session_region(entry["session"]) if entry.get("session") else next(iter(project.get("regions") or []), None)
                attributes: dict[str, float] = defaultdict(float)
                fulfilled: list[int] = []
                effect = self.effects.get(entry["effect"]) or {}
                for buff_guid in effect.get("allBuffs") or effect.get("buffs") or []:
                    buff = self.buffs.get(buff_guid) or {}
                    for attribute, value in ((buff.get("calc") or {}).get("areaAttributes") or {}).items():
                        attributes[attribute] += value
                    # public needs it fulfils on every island of the region (restored Pyramid: the Chanters' Pyramid)
                    for item in ((buff.get("properties") or {}).get("AreaBuff") or {}).get("AreaWidePublicNeedsFulfilled") or []:
                        if isinstance(item, dict) and item.get("Need") in self.needs:
                            fulfilled.append(item["Need"])
                if region and region not in self.disabled_regions:
                    self.project_area_effects[entry["effect"]] = {
                        "project": project["guid"],
                        "region": region,
                        "attributes": dict(attributes),
                        "needs": fulfilled,
                    }
        # needs only a finished sector project supplies (no building provides them)
        self.project_needs: set[int] = {n for entry in self.project_area_effects.values() for n in entry["needs"]}
        self.group_by_level: dict[int, int] = {lvl: g["guid"] for g in self.population_groups for lvl in g["populationLevels"]}
        self.region_group: dict[str, int] = {g["region"]: g["guid"] for g in self.population_groups if g.get("region")}
        self.construction_materials: set[int] = set()
        for flt in self.product_filters:
            if (flt.get("loca") or {}).get("english") == "Construction Materials":
                self.construction_materials = set(flt["products"])
        self.input_products: set[int] = {p for f in self.factories.values() for p, _ in f.inputs}
        # Aegyptus farms exist twice with the same name: on fertile land and in the floodplain (riverbank) - the
        # floodplain variant gets a suffix to tell them apart
        names: dict[tuple[str, tuple[str, ...]], list[Factory]] = defaultdict(list)
        for factory in self.factories.values():
            names[(str((factory.raw.get("loca") or {}).get("english")), tuple(factory.regions))].append(factory)
        self.floodplain_factories: set[int] = {
            f.guid for same in names.values() if len(same) > 1 for f in same if "riverbank" in str(f.raw.get("name") or "").lower()
        }
        self.fertilities: dict[int, dict[str, Any]] = {f["guid"]: f for f in production.get("fertilities", [])}
        # goods no building produces, gained as by-product from a limited island deposit (e.g. obsidian from volcanoes)
        self.deposit_products: set[int] = {
            extra["product"]
            for buff in self.buffs.values()
            for extra in buff.get("calc", {}).get("additionalOutputs", [])
            if extra.get("product") and extra["product"] not in self.producers
        } & set(self.input_products)
        self.need_products: set[int] = {n["product"] for n in self.needs.values() if n.get("product")}
        # buffs that give buildings an area effect for production (Hippodrome splendour X: Stables +20 % productivity
        # in their radius, Thoth's wonder: Libraries +20 %): area effect -> granting buff and the granting buildings
        production_keys = {"productivity", "productivityFactor", "additionalOutputs", "moduleLimitPercent", "inputAmount"}
        holders_of_buff: dict[int, set[int]] = defaultdict(set)
        for effect in self.effects.values():
            for buff in effect["buffs"]:
                holders_of_buff[buff].update(effect["targets"])
        self.area_boosts: dict[int, dict[str, Any]] = {}
        for guid, buff in self.buffs.items():
            area = self.effects.get(buff.get("calc", {}).get("functionalEffect") or -1)
            if not area:
                continue
            calcs = [(self.buffs.get(b) or {}).get("calc") or {} for b in area["buffs"]]
            if any(c.get(k) for c in calcs for k in production_keys):
                self.area_boosts[area["guid"]] = {"effect": area, "grantedBy": guid, "holders": sorted(holders_of_buff[guid])}
        # radius effects of buildings themselves on production (the Aegyptus granaries: farms +15 / +25 / +35 %
        # productivity): the player decides per factory which share of its buildings is in range
        self.building_boosts: dict[int, dict[str, Any]] = {}
        for effect in self.effects.values():
            emitters = [src["guid"] for src in effect.get("sources") or [] if src.get("type") == "building"]
            if not emitters or effect.get("scope") not in ("Radius", "StreetDistance"):
                continue
            calcs = [(self.buffs.get(b) or {}).get("calc") or {} for b in effect["buffs"]]
            if any(c.get(k) for c in calcs for k in production_keys) and set(effect["targets"]) & set(self.factories):
                self.building_boosts[effect["guid"]] = {"effect": effect, "emitters": emitters}

        # area effects reaching residences besides the public services and wonders: from buildings (shrines, Epicure of
        # Water, Replica Sphinx Shrine, ...) or granted to buildings by a buff (Thermopolia -> porridge stands, patron
        # boons, ...); the player decides per tier which residences are in range
        residence_guids = set(self.residences)
        handled = {s["guid"] for s in self.infrastructure.get("publicServices", [])} | set(self.wonders)
        residence_keys = ("attributes", "needAttributes", "consumptionModifier", "goodConsumption")

        def residential(effect: dict[str, Any]) -> bool:
            internal = (effect.get("name") or "").lower()
            if not residence_guids & set(effect["targets"]) or "deprecated" in internal or "dummy" in internal:
                return False
            calcs = [(self.buffs.get(b) or {}).get("calc") or {} for b in effect["buffs"]]
            return any(c.get(k) for c in calcs for k in residence_keys)

        self.residence_area_effects: dict[int, dict[str, Any]] = {}
        for effect in self.effects.values():
            emitters = [src["guid"] for src in effect.get("sources") or [] if src.get("type") == "building"]
            if emitters and not set(emitters) & handled and residential(effect):
                self.residence_area_effects[effect["guid"]] = {"effect": effect, "grantedBy": None, "emitters": emitters}
        # granted by research, patrons and festivals (items with area effects are placed in the villa tab / factories)
        granting = {
            buff
            for effect in self.effects.values()
            if any(
                src.get("type") in ("tech", "patron-local", "patron-dominant", "patron-wonder", "festival")
                for src in effect.get("sources") or []
            )
            for buff in effect["buffs"]
        }
        for guid, buff in self.buffs.items():
            area = self.effects.get(buff.get("calc", {}).get("functionalEffect") or -1)
            if area and guid in granting and residential(area):
                self.residence_area_effects.setdefault(
                    area["guid"], {"effect": area, "grantedBy": guid, "emitters": sorted(holders_of_buff[guid] - handled)}
                )
        # items whose buff gives their buildings a radius effect on residences (Iphitus of Iolia: +2 Prestige around
        # the Spinner, heroic: +1 residents and +1 income around every clothier) - available while the item is active
        for item in self.items.values():
            effect = item.get("effect") or {}
            heroic = item.get("heroicEffect") or {}
            for buffs, targets in (
                (effect.get("buffs") or [], effect.get("targets") or []),
                ((item.get("boost") or {}).get("buffs") or [], effect.get("targets") or []),
                (heroic.get("buffs") or [], heroic.get("targets") or []),
            ):
                for buff in buffs:
                    area = self.effects.get(((self.buffs.get(buff) or {}).get("calc") or {}).get("functionalEffect") or -1)
                    if not area or not residential(area):
                        continue
                    entry = self.residence_area_effects.setdefault(
                        area["guid"],
                        {"effect": area, "grantedBy": buff, "emitters": sorted(set(targets) - handled), "item": item["guid"]},
                    )
                    entry.setdefault("granters", [])
                    if buff not in entry["granters"]:
                        entry["granters"].append(buff)

        self.festivals = self._festival_effects()

    # ------------------------------------------------------------------ names

    @staticmethod
    def loca(entry: dict[str, Any] | None, language: str, fallback: str = "?") -> str:
        if not entry:
            return fallback
        loca = entry.get("loca") if isinstance(entry, dict) and "loca" in entry else entry
        if isinstance(loca, dict):
            text = loca.get(language) or loca.get("english")
            if text:
                return text.replace("\u200b", "")
        return str(entry.get("name") or fallback) if isinstance(entry, dict) else fallback

    def asset(self, guid: int | None) -> dict[str, Any] | None:
        if guid is None:
            return None
        for table in (
            self.products,
            self.workforce,
            self.needs,
            self.levels,
            self.residences,
            self.buildings,
            self.items,
            self.techs,
            self.patrons,
            self.fertilities,
        ):
            if guid in table:
                return table[guid]
        factory = self.factories.get(guid)
        if factory:
            return factory.raw
        return self.effects.get(guid) or self.buffs.get(guid) or self.regions.get(guid) or self.sessions.get(guid)

    def name(self, guid: int | None, language: str) -> str:
        return self.loca(self.asset(guid), language, fallback=str(guid))

    def icon_path(self, identifier: str | None) -> Path | None:
        if not identifier:
            return None
        file = self.icon_files.get(identifier)
        if not file:
            return None
        path = self.directory / "icons" / file
        return path if path.exists() else None

    def icon_of(self, guid: int | None) -> Path | None:
        entry = self.asset(guid)
        return self.icon_path(entry.get("icon")) if entry else None

    # ------------------------------------------------------------------ helpers

    def product_order(self, guid: int) -> int:
        """Position of a good in the in-game lists (unlock order)."""
        product = self.products.get(guid)
        return int(product.get("order", 100000)) if product else 100000 + guid % 100000

    def ui_icon(self, key: str) -> Path | None:
        return self.icon_path(self.ui_icons.get(key))

    def session_region(self, session_guid: int) -> str | None:
        session = self.sessions.get(session_guid)
        return session.get("regionId") if session else None

    @cached_property
    def campaign_maps(self) -> dict[str, dict[str, Any]]:
        """The campaign's map templates (region id -> template; Latium with its Prophecies of Ash version under
        ``"dlc01"``) from the island atlas: fixed islands and random slots, read from the game's template files."""
        atlas = _load(self.directory, "island_atlas", {})
        return {t["region"]: t for t in atlas.get("templates", []) if t.get("campaign")}

    @cached_property
    def map_template_files(self) -> dict[str, int]:
        """Template file name without extension (lower case) -> GUID of its ``MapTemplate`` asset, the Prophecies of
        Ash version of a map under the same asset. A savegame records the file (``GameSessionManager/MapTemplate``)."""
        atlas = _load(self.directory, "island_atlas", {})
        files: dict[str, int] = {}
        for template in atlas.get("templates", []):
            for path in (template.get("file"), (template.get("dlc01") or {}).get("file")):
                if path:
                    files[str(path).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()] = int(template["guid"])
        return files

    @cached_property
    def egypt_template(self) -> dict[str, Any] | None:
        """Aegyptus' map template from the island atlas (it has only one): where its traders, the sector project's
        dock and the pirate lie."""
        atlas = _load(self.directory, "island_atlas", {})
        return next((t for t in atlas.get("templates", []) if t.get("region") == "Egyptian"), None)

    def natural_fertility(self, fertility: int, region: str | None) -> bool:
        """Can islands of ``region`` have the fertility at all (e.g. grapes never grow in Albion)? Fertilities the
        map generator's sets do not list (wheat, oats, clay, ...) count as available everywhere."""
        regions = (self.fertilities.get(fertility) or {}).get("regions") or []
        return not region or not regions or region in regions

    def levels_for_region(self, region_id: str) -> list[dict[str, Any]]:
        return [lvl for lvl in self.levels.values() if region_id in lvl["regions"]]

    def is_disabled(self, entry: dict[str, Any] | None) -> bool:
        return bool(self.disabled_dlcs) and dlc_of(entry) in self.disabled_dlcs

    def _remove_dlc_content(self) -> None:
        """Drop everything of the switched off DLCs: goods, buildings, needs, residents, items, patrons, wonders,
        discoveries (the derived lookups are built afterwards from what is left)."""
        off = self.is_disabled
        regions = self.disabled_regions

        def regional(entry: dict[str, Any]) -> bool:
            own = entry.get("regions") or []
            return bool(own) and all(r in regions for r in own)

        self.products = {g: p for g, p in self.products.items() if not off(p)}
        self.factories = {
            g: f
            for g, f in self.factories.items()
            if not off(f.raw)
            and not (f.regions and all(r in regions for r in f.regions))
            and f.output in self.products
            and all(p in self.products for p, _ in f.inputs)
        }
        self.producers = {}
        for factory in self.factories.values():
            self.producers.setdefault(factory.output, []).append(factory)
        for producers in self.producers.values():
            producers.sort(key=lambda f: (not f.in_build_menu, f.guid))
        self.needs = {g: n for g, n in self.needs.items() if not off(n) and (not n.get("product") or n["product"] in self.products)}
        self.levels = {g: lvl for g, lvl in self.levels.items() if not regional(lvl)}
        self.residences = {g: r for g, r in self.residences.items() if r.get("populationLevel") in self.levels}
        self.residence_by_level = {lvl: r for lvl, r in self.residence_by_level.items() if lvl in self.levels}
        self.items = {g: i for g, i in self.items.items() if not off(i)}
        self.patrons = {g: p for g, p in self.patrons.items() if not off(p)}
        self.wonders = {g: w for g, w in self.wonders.items() if not off(w)}
        services = self.infrastructure.get("publicServices", [])
        self.infrastructure = {**self.infrastructure, "publicServices": [s for s in services if not off(s) and not regional(s)]}
        categories = {g for g, c in self.tech_categories.items() if off(c)}
        self.tech_categories = {g: c for g, c in self.tech_categories.items() if g not in categories}
        self.techs = {g: t for g, t in self.techs.items() if t.get("category") not in categories and not off(t)}
        # ships of the DLC (the Egyptian ships and the Nile ships)
        if self.ships:
            egypt_off = 3 in self.disabled_dlcs
            self.ships = {
                **self.ships,
                "ships": [x for x in self.ships.get("ships", []) if not off(x) and not (egypt_off and "Egyptian" in x["name"])],
                "captains": [x for x in self.ships.get("captains", []) if not off(x)],
            }
        # NPC traders of the DLC region and the DLC's rivals (Decimus)
        self.trade = {
            **self.trade,
            "traders": [x for x in self.trade.get("traders", []) if not off(x) and not regional(x)],
            "governors": [x for x in self.trade.get("governors", []) if not off(x)],
        }

    def playable_sessions(self) -> list[dict[str, Any]]:
        return [s for s in self.sessions.values() if not s.get("isMeta") and self.levels_for_region(s.get("regionId") or "")]

    def producers_for(self, product: int, region_id: str | None) -> list[Factory]:
        """Factories producing ``product``, factories of ``region_id`` first."""
        producers = self.producers.get(product, [])
        if region_id is None:
            return producers
        return sorted(producers, key=lambda f: (region_id not in f.regions, not f.in_build_menu, f.guid))

    def is_workforce(self, guid: int) -> bool:
        return guid in self.workforce

    def option(self, category: str, option_id: str) -> dict[str, Any] | None:
        for cat in self.difficulty["categories"]:
            if cat["id"] == category:
                return next((o for o in cat["options"] if o["id"] == option_id), None)
        return None

    def difficulty_category(self, category: str) -> dict[str, Any] | None:
        return next((c for c in self.difficulty["categories"] if c["id"] == category), None)

    def _festival_effects(self) -> list[dict[str, Any]]:
        return [e for e in self.effects.values() if any(s["type"] == "festival" for s in e["sources"])]

    def effects_from(self, source_type: str) -> list[dict[str, Any]]:
        return [e for e in self.effects.values() if any(s["type"] == source_type for s in e["sources"])]
