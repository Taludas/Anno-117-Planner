"""Exchange document -> plan (planner units P4-P6 of the specification repo's planner plan).

Every island keeps its record of the file in ``IslandPlan.ext["raw"]`` and the document keeps the rest in
``Plan.ext["raw"]``: the export writes the plan's values over that record field by field, so whatever the planner does
not model (notes, other tools' extension blocks, savegame measurements, unknown GUIDs and keys) goes back unchanged
(R13, R38). The planner's own bookkeeping lives in ``ext["planner"]``.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict
from typing import Any

from paxplanner.model.engine import active_wonder_patrons
from paxplanner.model.exchange import EXT_ID, GENERATOR, ExchangeReport, Json, as_float, as_int, normalize_island
from paxplanner.model.exchange_repair import repair
from paxplanner.model.exchange_rules import NILE_HARVEST_EFFECT, Rules, deep_copy, difficulty_category
from paxplanner.model.game_island import ALL_AREAS, key_of, set_link_mode
from paxplanner.model.gamedata import GameData
from paxplanner.model.project import (
    EVERYTHING,
    GOVERNOR_PREFIX,
    SURPLUS,
    FactorySettings,
    GovernorSource,
    IslandPlan,
    ItemSlot,
    MapSettings,
    Plan,
    SeasonSettings,
    ShipTemplate,
    VolcanoSettings,
    WonderSettings,
    load_harbour,
)

# keys of the catalog the planner reads at island and document scope; others are reported as carried through
ISLAND_KEYS = {
    "id", "name", "session", "gameIsland", "islandFile", "islandSize", "fertilities", "fertilitiesComplete", "patron",
    "devotion", "buildings", "residencesByLevel", "population", "disabledNeeds", "needNotes", "products", "factories",
    "itemHolders", "moduleAttachments", "effects", "appliedEffects", "rangeBuffs", "residenceItems", "residenceEffects",
    "villaCoverage", "publicCoverages", "notes", "harbour", "position", "islandItems", "materials", "publicCoverage",
    "romanization", "wonders", "extraDemand", "minimumStock", "layout", "ext",
}  # fmt: skip
DOCUMENT_KEYS = {
    "format", "formatVersion", "generator", "source", "name", "settings", "fleet", "effects", "research",
    "dominantPatron", "islands", "trade", "history", "live", "computed", "ext",
}  # fmt: skip
# optional areas named in the report when no island (or the document) carries them (AE6)
ISLAND_AREAS = ("buildings", "fertilities", "patron", "disabledNeeds", "products", "factories", "gameIsland")
DOCUMENT_AREAS = ("settings", "research", "effects", "dominantPatron", "fleet", "trade")


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _ints(values: Any) -> list[int]:
    return [i for i in (as_int(v) for v in _list(values)) if i is not None]


def _slot(entry: Any) -> ItemSlot | None:
    item = as_int(_dict(entry).get("item"))
    return ItemSlot(item, bool(_dict(entry).get("boosted", False))) if item is not None else None


class Importer:
    def __init__(self, doc: Json, data: GameData, language: str = "english"):
        self.doc = doc
        self.data = data
        self.language = language
        self.rules = Rules(data)
        self.report = ExchangeReport()
        self.ext_planner = _dict(_dict(doc.get("ext")).get(EXT_ID))
        self.id_map: dict[str, str] = {}  # file island id -> plan island id
        self.records: dict[str, Json] = {}  # plan island id -> the file's record
        self.orphans: list[Json] = []
        self.mapped: list[str] = []  # "<file island id>|<product>" of the trade.imports entries taken into supplied_by
        # entries with a supplier the planner cannot hold (CP4): "<file island id>|<product>" -> the suppliers taken over;
        # while the plan keeps exactly these, the export writes the file's entry back with the degraded supplier
        self.degraded: dict[str, dict[str, float]] = {}
        self.measured: dict[str, dict[str, float]] = {}  # imports with basis "measured": the suppliers as read
        # (plan island id, product, planner supplier id, amount): a supplier's amount read as the planner's cap, while
        # the format means a minimum; checked against the demand once the plan is complete
        self.minimums: list[tuple[str, int, str, float]] = []

    # ------------------------------------------------------------------ document

    def run(self) -> tuple[Plan, ExchangeReport]:
        doc = self.doc
        plan = Plan(name=str(doc.get("name") or _dict(doc.get("generator")).get("name") or "Imperium"))
        used: set[str] = set()
        for record in _list(doc.get("islands")):
            island = self.island(record, used)
            if island is not None:
                plan.islands.append(island)
        self.settings(plan)
        self.trade(plan)
        for key in sorted(set(doc) - DOCUMENT_KEYS):
            self.report.add("carried", "unknownKey", scope="document", key=key)
        for generator in sorted(set(_dict(doc.get("ext"))) - {EXT_ID}):
            self.report.add("carried", "extension", scope="document", generator=generator)
        for area in ("history", "live"):
            if doc.get(area):
                self.report.add("carried", "kept", area=area)
        for area in DOCUMENT_AREAS:
            if area not in doc:
                self.report.add("not_provided", "area", area=area)
        for area in ISLAND_AREAS:
            if not any(area in r for r in _list(doc.get("islands"))):
                self.report.add("not_provided", "area", area=area)
        raw = {k: deep_copy(v) for k, v in doc.items() if k != "islands"}
        planner: Json = {}
        if self.orphans:
            planner["orphans"] = self.orphans
        if self.mapped:
            planner["mappedImports"] = self.mapped
        if self.degraded:
            planner["degradedImports"] = self.degraded
        if self.measured:
            planner["measuredImports"] = self.measured
        # the file's islands: an id among them that the plan later deletes is a deleted island (R14, CP7); any other
        # unknown id (a non-player island, a station of another participant) is no island of the plan and stays
        planner["fileIslands"] = sorted({str(_dict(r).get("id")) for r in _list(doc.get("islands")) if _dict(r).get("id") is not None})
        plan.ext = {"raw": raw, "planner": planner}
        return plan, self.report

    # ------------------------------------------------------------------ islands

    def _session(self, record: Json) -> int | None:
        """The island's session: ``session``, the game reference's, else the region of its buildings (P4)."""
        session = as_int(record.get("session"))
        if session is None:
            session = as_int(_dict(record.get("gameIsland")).get("sessionGuid"))
        if session is not None:
            return session
        for key in _dict(record.get("buildings")):
            guid = as_int(key)
            factory = self.data.factories.get(guid or -1)
            level = self.rules.residence_levels.get(guid or -1)
            region = (factory.regions[0] if factory and factory.regions else None) or (
                (self.data.levels.get(level or -1) or {}).get("regions") or [None]
            )[0]
            if region is not None:
                sessions = self.rules.sessions_of(region)
                if sessions:
                    return sessions[0]
        return None

    def _plan_id(self, file_id: str, used: set[str]) -> tuple[str, str | None]:
        """KTD5: the file id when it can be a plan id (no ">", no governor prefix, unique), else a new one."""
        if file_id and ">" not in file_id and not file_id.startswith(GOVERNOR_PREFIX) and file_id not in used:
            return file_id, None
        return uuid.uuid4().hex[:10], file_id

    def island(self, record: Json, used: set[str]) -> IslandPlan | None:
        data, rules, report = self.data, self.rules, self.report
        record = normalize_island(deep_copy(record))
        file_id = str(record["id"])
        name = str(record.get("name") or file_id)
        session = self._session(record)
        if session is None or session not in data.sessions:
            # a region the planner does not know (a later DLC) or none at all: kept as it is (PD9, R38)
            self.orphans.append(deep_copy(record))
            report.add("carried", "orphan", island=name, reason="noRegion" if session is None else "unknownRegion")
            return None
        plan_id, exchange_id = self._plan_id(file_id, used)
        used.add(plan_id)
        self.id_map[file_id] = plan_id
        self.records[plan_id] = record
        region = rules.region(session)
        island = IslandPlan(name=name, session=session, id=plan_id)
        planner: Json = {}
        if exchange_id is not None:
            planner["exchangeId"] = exchange_id
        ext_planner = _dict(_dict(record.get("ext")).get(EXT_ID))

        reference = _dict(record.get("gameIsland"))
        island.game_key = key_of(reference, region)
        island.game_name = str(reference["name"]) if reference.get("name") else None

        self._buildings(island, record, ext_planner, region)
        island.disabled_needs = {
            level: _ints(needs) for key, needs in _dict(record.get("disabledNeeds")).items() if (level := as_int(key)) is not None
        }
        self._fertilities(island, record, region)
        patron = as_int(record.get("patron"))
        if patron is not None:
            if patron in data.patrons:
                island.patron = patron
            else:
                report.add("carried", "unknownIds", island=name, kind="patron", ids=str(patron))
        devotion = as_float(record.get("devotion"))
        if devotion is not None:
            island.devotion = devotion
        self._products(island, record, region)
        projection = self._factories(island, record, ext_planner)
        if projection:
            planner["moduleProjection"] = projection
        planner["factoriesImported"] = {str(f): asdict(s) for f, s in island.factories.items()}
        self._island_effects(island, record, ext_planner)
        island.island_items = [s for s in map(_slot, _list(record.get("islandItems"))) if s is not None]
        island.residence_items = [s for s in map(_slot, _list(record.get("residenceItems"))) if s is not None]
        island.residence_effects = {
            level: {e: share for k, v in _dict(shares).items() if (e := as_int(k)) is not None and (share := as_float(v)) is not None}
            for key, shares in _dict(record.get("residenceEffects")).items()
            if (level := as_int(key)) is not None
        }
        island.public_coverages = {
            level: {b: share for k, v in _dict(shares).items() if (b := as_int(k)) is not None and (share := as_float(v)) is not None}
            for key, shares in _dict(record.get("publicCoverages")).items()
            if (level := as_int(key)) is not None
        }
        villa = as_float(_dict(record.get("villaCoverage")).get("default"))
        if villa is not None:
            island.villa_coverage = villa
        # the planner's own (ext.planner): villa coverage per item and tier, inhabitants a savegame measured
        island.item_coverage = {
            item: {lv: v for k, raw in _dict(tiers).items() if (lv := as_int(k)) is not None and (v := as_float(raw)) is not None}
            for key, tiers in _dict(ext_planner.get("itemCoverage")).items()
            if (item := as_int(key)) is not None
        }
        for field_name, key in (("building_inhabitants", "buildingInhabitants"), ("other_inhabitants", "otherInhabitants")):
            setattr(
                island,
                field_name,
                {
                    g: v
                    for k, raw in _dict(ext_planner.get(key)).items()
                    if (g := as_int(k)) is not None and (v := as_float(raw)) is not None
                },
            )
        public = as_float(record.get("publicCoverage"))
        if public is not None:
            island.public_coverage = public
        romanization = as_float(record.get("romanization"))
        island.romanization = romanization
        island.wonders = {
            guid: WonderSettings(rank=int(as_int(_dict(v).get("rank")) or 0), coverage=float(as_float(_dict(v).get("coverage")) or 100.0))
            for k, v in _dict(record.get("wonders")).items()
            if (guid := as_int(k)) is not None
        }
        island.extra_demand = {
            p: t for k, v in _dict(record.get("extraDemand")).items() if (p := as_int(k)) is not None and (t := as_float(v)) is not None
        }
        # deliveries to non-player areas this planner wrote into the extra demand: apart again
        for key, destinations in _dict(ext_planner.get("exports")).items():
            product = as_int(key)
            amounts = {g: t for k, v in _dict(destinations).items() if (g := as_int(k)) is not None and (t := as_float(v))}
            if product is None or not amounts:
                continue
            island.exports[product] = amounts
            rest = island.extra_demand.get(product, 0.0) - sum(amounts.values())
            if rest > 1e-6:
                island.extra_demand[product] = rest
            else:
                island.extra_demand.pop(product, None)
        harbour = _dict(record.get("harbour"))
        if harbour:
            island.harbour = as_int(harbour.get("warehouse"))
            island.piers = int(as_int(harbour.get("tradingSpots")) or 0)
            island.harbour_item = _slot(harbour.get("item"))
        if isinstance(record.get("islandSize"), str):
            island.island_size = record["islandSize"]
        slot = _dict(record.get("position")).get("slot")
        if slot is not None:
            island.map_slot = str(slot)
        elif record.get("position"):
            report.add("carried", "kept", area="position", island=name)
        for key in sorted(set(record) - ISLAND_KEYS):
            report.add("carried", "unknownKey", scope=name, key=key)
        for generator in sorted(set(_dict(record.get("ext"))) - {EXT_ID}):
            report.add("carried", "extension", scope=name, generator=generator)
        island.ext = {"raw": deep_copy(record), "planner": planner}
        return island

    def _buildings(self, island: IslandPlan, record: Json, ext_planner: Json, region: str | None) -> None:
        data, rules, report = self.data, self.rules, self.report
        by_building: dict[int, int] = defaultdict(int)
        material_counts: dict[int, int] = defaultdict(int)
        material_on: bool | None = None
        materials_existing = {as_int(k): as_int(v) for k, v in _dict(ext_planner.get("materialsExisting")).items()}
        # the planner's own built count of a type it fixed (the file's built count is then the fixed number)
        fixed_existing = {as_int(k): as_int(v) for k, v in _dict(ext_planner.get("fixedExisting")).items()}
        unknown: list[str] = []
        for key, entry in _dict(record.get("buildings")).items():
            guid = as_int(key)
            built = as_int(_dict(entry).get("built"))
            if guid is None:
                continue
            if guid in rules.residence_levels:
                if built:
                    by_building[rules.residence_levels[guid]] += built
            elif guid in data.factories:
                if guid in rules.material_of_factory:
                    # R50: a construction material's end factory, fully utilized (absent = on), counts as the material
                    material = rules.material_of_factory[guid]
                    if _dict(entry).get("fullyUtilize", True) is not False:
                        if built:
                            material_counts[material] += built
                            material_on = True
                    elif material_on is None:
                        material_on = False
                    own = materials_existing.get(guid)
                    if own is not None or built:
                        island.existing[guid] = own if own is not None else int(built or 0)
                elif _dict(entry).get("fullyUtilize") is True and built:
                    # R51: a fully utilized producer runs at its built capacity, the rest of the good comes from
                    # the island's producer or its suppliers: a fixed number of buildings in the planner
                    island.fixed_producers[guid] = built
                    own = fixed_existing.get(guid)
                    island.existing[guid] = own if own is not None else built
                elif built:
                    island.existing[guid] = built
            elif guid not in data.buildings:
                unknown.append(str(guid))
        if unknown:
            report.add("carried", "unknownIds", island=island.name, kind="buildings", ids=", ".join(sorted(unknown)))
        island.existing = {g: n for g, n in island.existing.items() if n}
        # residences: per building wins over per level (R24)
        island.residences = dict(by_building)
        for key, value in _dict(record.get("residencesByLevel")).items():
            level, count = as_int(key), as_int(value)
            if level is None or count is None:
                continue
            if level in by_building:
                if by_building[level] != count:
                    report.add(
                        "approximated",
                        "residenceDiff",
                        island=island.name,
                        level=self._name(level),
                        buildings=by_building[level],
                        levels=count,
                    )
            elif count:
                island.residences[level] = count
        # construction materials: the end factories' counts win over the materials key (R50)
        materials = _dict(record.get("materials"))
        counts = {p: n for k, v in _dict(materials.get("counts")).items() if (p := as_int(k)) is not None and (n := as_int(v)) is not None}
        for material, count in counts.items():
            if material not in material_counts:
                material_counts[material] = count
            elif material_counts[material] != count:
                report.add(
                    "approximated",
                    "materialDiff",
                    island=island.name,
                    material=self._name(material),
                    buildings=material_counts[material],
                    file=count,
                )
        island.materials = {m: n for m, n in material_counts.items() if n}
        island.materials_on = bool(material_on) if material_on is not None else bool(materials.get("on", bool(island.materials)))

    def _fertilities(self, island: IslandPlan, record: Json, region: str | None) -> None:
        """R23: false = missing, true = not missing, absent = not missing unless the file says its set is complete."""
        fertilities = _dict(record.get("fertilities"))
        if not fertilities and not record.get("fertilitiesComplete"):
            return
        missing = {g for k, v in fertilities.items() if v is False and (g := as_int(k)) is not None and g in self.data.fertilities}
        if record.get("fertilitiesComplete") is True:
            stated = {as_int(k) for k in fertilities}
            missing |= {g for g in self.rules.region_fertilities(region) if g not in stated}
        island.missing_fertilities = sorted(missing)

    def _products(self, island: IslandPlan, record: Json, region: str | None) -> None:
        data, report = self.data, self.report
        # producers the planner wrote only to pin its own default choice: unchanged, they stay the default
        pinned = _dict(_dict(_dict(record.get("ext")).get(EXT_ID)).get("pinnedProducers"))
        for key, entry in _dict(record.get("products")).items():
            product = as_int(key)
            if product is None or "producer" not in _dict(entry):
                continue
            if key in pinned and pinned[key] == entry["producer"]:
                continue
            producer = as_int(entry["producer"])
            if producer is None:
                island.producers[product] = 0  # imported
            elif producer in data.factories:
                island.producers[product] = producer
            else:
                report.add("carried", "unknownIds", island=island.name, kind="producer", ids=str(producer))
        # the producer a file does not state (spec, products): the type with the most buildings of the good on the
        # island, the lower GUID on a tie; with none built the planner's default. Several types built: that producer
        # covers the demand, the other types run with their built count as fixed buildings
        by_product: dict[int, list[int]] = defaultdict(list)
        for factory in island.existing:
            record_ = data.factories.get(factory)
            if record_ is not None and factory not in self.rules.material_of_factory:
                by_product[record_.output].append(factory)
        named = {as_int(k): as_int(_dict(v).get("producer")) for k, v in _dict(record.get("products")).items()}
        own_file = _dict(self.doc.get("generator")).get("name") == GENERATOR  # the planner's own files state them already
        for product, types in by_product.items():
            if own_file:
                continue
            main = island.producers.get(product) or named.get(product)
            if not main and product not in island.producers:
                main = max(types, key=lambda f: (island.existing[f], -f))
                island.producers[product] = main
            if len(types) < 2 or not main:
                continue
            fixed = [f for f in types if f != main and f not in island.fixed_producers]
            for factory in fixed:
                island.fixed_producers[factory] = island.existing[factory]
            if fixed:
                others = ", ".join(self._name(f) for f in fixed)
                report.add(
                    "approximated", "producerTypes", island=island.name, product=self._name(product), kept=self._name(main), others=others
                )

    def _factories(self, island: IslandPlan, record: Json, ext_planner: Json) -> dict[str, bool]:
        """Factory settings; module attachments projected by strict majority (R55); applied range effects of the file
        (a savegame writer's measurement) give the share of a type's buildings an effect reaches."""
        data, rules, report = self.data, self.rules, self.report
        stated = _dict(record.get("factories"))
        for key, entry in stated.items():
            factory = as_int(key)
            entry = _dict(entry)
            if factory is None or factory not in data.factories:
                continue
            settings = island.factory(factory)
            if "items" in entry:
                settings.items = [s for s in map(_slot, _list(entry["items"])) if s is not None and s.item in data.items]
            settings.aqueduct = bool(entry.get("aqueduct", False))
            for effect in _ints(entry.get("effects")):
                if effect in data.building_boosts:
                    settings.building_effects.append(effect)
                elif effect in data.effects:
                    settings.effects.append(effect)
            module = rules.module_of(factory)
            if "modules" in entry:
                settings.silo = module is not None and _dict(entry["modules"]).get(str(module)) is True
            settings.manual_productivity = float(as_float(entry.get("manualProductivity")) or 0.0)
        # module attachments: the type's flag where the file states none
        projection: dict[str, bool] = {}
        attached: dict[int, set[str]] = defaultdict(set)
        for entry in _list(record.get("moduleAttachments")):
            owner = as_int(_dict(entry).get("building"))
            if owner is not None and _dict(entry).get("instance") is not None:
                attached[owner].add(str(entry["instance"]))
        for factory, instances in attached.items():
            if factory not in data.factories or rules.module_of(factory) is None:
                continue
            silo = len(instances) * 2 > island.existing.get(factory, 0)
            projection[str(factory)] = silo
            if "modules" not in _dict(stated.get(str(factory))):
                island.factory(factory).silo = silo
                report.add(
                    "approximated", "moduleProjection", island=island.name, factory=self._name(factory),
                    attached=len(instances), built=island.existing.get(factory, 0), applied=silo,
                )  # fmt: skip
        # applied range effects: shares (R26: the reader applies its own threshold - the planner: any reached share)
        for entry in _list(record.get("appliedEffects")):
            entry = _dict(entry)
            factory, effect, share = as_int(entry.get("type")), as_int(entry.get("effect")), as_float(entry.get("share"))
            if factory is None or effect is None or share is None or factory not in data.factories:
                continue
            percent = round(share * 100.0 if share <= 1.0 else share, 1)
            explicit = _dict(stated.get(str(factory)))
            settings = island.factory(factory)
            # an item's effect is part of the item: the record names the item (source "item")
            item = (
                effect
                if effect in data.items
                else next((i["guid"] for i in data.items.values() if (i.get("effect") or {}).get("guid") == effect), None)
            )
            if item is not None:
                key, listed = f"item:{item}", any(s.item == item for s in settings.items)
                if not listed and "items" not in explicit and percent > 0:
                    settings.items.append(ItemSlot(item, False))
                    listed = True
            elif effect in data.building_boosts:
                key, listed = f"building:{effect}", effect in settings.building_effects
                if not listed and "effects" not in explicit and percent > 0:
                    settings.building_effects.append(effect)
                    listed = True
            elif effect in data.effects:
                key, listed = f"effect:{effect}", effect in settings.effects
                if not listed and "effects" not in explicit and percent > 0:
                    settings.effects.append(effect)
                    listed = True
            else:
                continue
            if listed and percent < 100.0:
                settings.shares[key] = percent
        # area effects the planner kept but did not apply (their source was not active on the island): not written
        # into factories[].effects, where a reader would apply them, so they come back from ext.planner
        for key, effects in _dict(ext_planner.get("inactiveAreaEffects")).items():
            factory = as_int(key)
            if factory is not None and factory in data.factories:
                settings = island.factory(factory)
                settings.effects += [e for e in _ints(effects) if e in data.effects and e not in settings.effects]
        # the planner's own shares (written by this planner, ext.planner.factoryShares) win
        for key, shares in _dict(ext_planner.get("factoryShares")).items():
            factory = as_int(key)
            if factory is not None and factory in island.factories:
                island.factories[factory].shares = {str(k): float(v) for k, v in _dict(shares).items() if as_float(v) is not None}
        for key, shares in _dict(ext_planner.get("factoryResidents")).items():
            factory = as_int(key)
            if factory is not None and factory in data.factories:
                island.factory(factory).residents = {
                    g: float(v) for k, v in _dict(shares).items() if (g := as_int(k)) is not None and as_float(v) is not None
                }
        for factory in [f for f, s in island.factories.items() if s == FactorySettings()]:
            del island.factories[factory]
        return projection

    def _island_effects(self, island: IslandPlan, record: Json, ext_planner: Json) -> None:
        """Island effect GUID -> scale: the effects the planner models on an island. Patron effects come from patron
        and devotion (conversion rules), not from stored scales; effects the planner wrote because the island's wonders
        grant them (``ext.planner.grantedEffects``) come from the wonders again. The planner switches an effect on or
        off: a scale other than 0 or 1 is applied as on and reported."""
        patron_effects = {e["effect"] for p in self.data.patrons.values() for e in p.get("localEffects", [])}
        granted = set(_ints(ext_planner.get("grantedEffects")))
        unknown: list[str] = []
        for key, scale in _dict(record.get("effects")).items():
            effect = as_int(key)
            value = as_float(scale) or 0.0
            if effect is None or not value > 0:
                continue
            if effect in patron_effects or effect in granted:
                continue
            if effect in self.data.effects:
                island.island_effects.append(effect)
                if value != 1.0:
                    self.report.add("approximated", "effectScale", island=island.name, effect=self._name(effect), scale=value)
            else:
                unknown.append(str(effect))
        if unknown:
            self.report.add("carried", "unknownIds", island=island.name, kind="effects", ids=", ".join(sorted(unknown)))

    # ------------------------------------------------------------------ document settings

    def settings(self, plan: Plan) -> None:
        data, rules, report, doc = self.data, self.rules, self.report, self.doc
        settings = _dict(doc.get("settings"))
        plan.difficulty = {}
        defaults = _dict(self.ext_planner.get("difficultyDefaults"))  # written by the planner for a default choice
        for key, value in _dict(settings.get("difficulty")).items():
            category = difficulty_category(data, str(key))
            if defaults.get(key) == value:
                continue
            if category is not None and isinstance(value, str) and data.option(category, value) is not None:
                plan.difficulty[category] = value
        research = _dict(doc.get("research"))
        if research.get("basis") == "applied":
            # what the calculator applies (a discovery whose effects are all on), not necessarily what the player
            # researched (R44); the planner computes with its researched discoveries, so it takes them as such
            report.add("approximated", "basisApplied")
        plan.techs = [t for t in _ints(research.get("researched")) if t in data.techs]
        plan.tech_counts = {
            t: n for k, v in _dict(research.get("counts")).items() if (t := as_int(k)) in data.techs and (n := as_int(v)) is not None and t
        }
        unknown = [str(t) for t in _ints(research.get("researched")) if t not in data.techs]
        if unknown:
            report.add("carried", "unknownIds", island="", kind="research", ids=", ".join(unknown))
        plan.research_queue = [t for t in _ints(research.get("queue")) if t in data.techs]
        plan.knowledge_per_minute = float(as_float(research.get("knowledgePerMinute")) or 0.0)
        dominant = as_int(doc.get("dominantPatron"))
        plan.dominant_patron = dominant if dominant in data.patrons else None
        # empire-wide effects; the patron wonders are derived from the summed devotion (CP12) and not stored
        effects = _dict(doc.get("effects"))
        derived = {p for p in active_wonder_patrons(data, plan.islands)}
        # the calculator keeps a discovery as its effects (a repeatable one scaled by its count) and writes them here
        # next to research.researched: the researched discovery applies them already, a second time would double them
        researched = {e for t in plan.techs for e in (data.techs.get(t) or {}).get("relevantEffects", [])}
        for key, scale in _dict(effects.get("global")).items():
            effect = as_int(key)
            if effect is None or effect in researched:
                continue
            on = (as_float(scale) or 0.0) > 0
            if effect in rules.wonder_effects:
                if on != (rules.wonder_effects[effect] in derived):
                    report.add("approximated", "wonderDiff", effect=self._name(effect), file=on)
            elif on and effect in data.effects:
                plan.global_effects.append(effect)
                if as_float(scale) != 1.0:
                    report.add("approximated", "effectScale", island="", effect=self._name(effect), scale=as_float(scale))
        by_session = {as_int(k): _dict(v) for k, v in _dict(effects.get("bySession")).items()}
        self._volcano(plan, settings, by_session)
        self._seasons(plan, settings, by_session)
        map_settings = _dict(settings.get("map"))
        detour = as_float(_dict(self.ext_planner.get("map")).get("detour"))
        if map_settings or detour is not None:
            plan.map = MapSettings(
                template=str(map_settings.get("template") or MapSettings.template),
                size=str(map_settings.get("size") or MapSettings.size),
                dlc01="dlc01" in _list(map_settings.get("expansions")) if "expansions" in map_settings else MapSettings.dlc01,
                detour=detour if detour is not None else MapSettings.detour,
            )
        dlcs = set(_ints(settings.get("dlcs")))
        for dlc in sorted(dlcs & data.disabled_dlcs):
            report.add("not_mapped", "dlcOff", dlc=dlc)  # the app's DLC switches stay as they are (PD3)
        self._fleet(plan)
        self._planner_ext(plan)

    def _volcano(self, plan: Plan, settings: Json, by_session: dict[int | None, Json]) -> None:
        stored = _dict(settings.get("volcano"))
        scales: dict[int, list[float]] = defaultdict(list)
        for effects in by_session.values():
            for key, value in effects.items():
                effect = as_int(key)
                if effect in self.data.volcano_effects and (scale := as_float(value)) is not None:
                    scales[effect].append(scale)
        derived = max((max(v) for v in scales.values()), default=0.0)
        if stored:
            # a writer that states only the switch and the phase (the calculator: enabled, Dormant Volcano) has its
            # level and unlocked effects in the volcano effects' scales (conversion rules)
            plan.volcano = VolcanoSettings(
                enabled=bool(stored.get("enabled", False)),
                level=int(as_int(stored.get("level")) or (derived if derived > 0 else 1)),
                effects=_ints(stored.get("effects")) if "effects" in stored else sorted(e for e, v in scales.items() if max(v) > 0),
                phase=as_int(stored.get("phase")),
                durations={
                    p: d
                    for k, v in _dict(stored.get("durations")).items()
                    if (p := as_int(k)) is not None and (d := as_float(v)) is not None
                },
            )
            if scales:
                derived_level = int(max(max(v) for v in scales.values()))
                if derived_level and derived_level != plan.volcano.level:
                    self.report.add("approximated", "volcanoDiff", settings=plan.volcano.level, effects=derived_level)
        elif scales:
            # conversion rule: the level is the largest scale, unlocked effects those above 0
            level = max(max(v) for v in scales.values())
            if any(len(set(v)) > 1 for v in scales.values()) or len({max(v) for v in scales.values() if max(v) > 0}) > 1:
                self.report.add("approximated", "volcanoScales", level=int(level))
            plan.volcano = VolcanoSettings(
                enabled=level > 0, level=max(1, int(level)), effects=sorted(e for e, v in scales.items() if max(v) > 0)
            )

    def _seasons(self, plan: Plan, settings: Json, by_session: dict[int | None, Json]) -> None:
        stored = _dict(settings.get("seasons"))
        harvest = [s for effects in by_session.values() if (s := as_float(effects.get(str(NILE_HARVEST_EFFECT)))) is not None]
        if stored:
            plan.seasons = SeasonSettings(
                enabled=bool(stored.get("enabled", True)), phase=as_int(stored.get("phase")), unlocks=_ints(stored.get("unlocks"))
            )
            if harvest and (max(harvest) > 0) != (plan.seasons.enabled and plan.seasons.phase is None):
                self.report.add("approximated", "seasonsDiff")
        elif harvest:
            plan.seasons = SeasonSettings(enabled=max(harvest) > 0)

    def _fleet(self, plan: Plan) -> None:
        fleet = _dict(self.doc.get("fleet"))
        plan.ship_effects = [e for e in _ints(fleet.get("effects")) if e in self.data.effects]
        own = _list(self.ext_planner.get("shipTemplates"))
        for index, ship in enumerate(_list(fleet.get("ships"))):
            ship = _dict(ship)
            ship_type = as_int(ship.get("type"))
            if ship_type is None:
                continue
            extra = _dict(own[index]) if index < len(own) else {}
            plan.ship_templates.append(
                ShipTemplate(
                    name=str(extra.get("name") or self._name(ship_type)),
                    ship=ship_type,
                    id=str(extra.get("id") or uuid.uuid4().hex[:10]),
                    modules=_ints(ship.get("modules")),
                    captain=as_int(ship.get("captain")),
                    boosted=bool(extra.get("boosted", False)),
                )
            )

    def _planner_ext(self, plan: Plan) -> None:
        """The planner's own blocks (``ext.planner``): passive trade, shipping, live-link modes - island ids remapped."""
        ext = self.ext_planner
        passive = _dict(ext.get("passiveTrade"))
        routes = {}
        for key, value in _dict(_dict(ext.get("shipping")).get("routes")).items():
            ends = [self.id_map.get(part, part) for part in str(key).split(">")]
            routes[">".join(ends)] = value
        partial = Plan.from_json(
            {
                "passive_trade": passive.get("passive_trade") or {},
                "trader_visits": passive.get("trader_visits") or {},
                "trade_detour": passive.get("trade_detour", 100.0),
                "trade_round_islands": passive.get("trade_round_islands", 0),
                "routes": routes,
            }
        )
        plan.passive_trade, plan.trader_visits = partial.passive_trade, partial.trader_visits
        plan.trade_detour, plan.trade_round_islands, plan.routes = partial.trade_detour, partial.trade_round_islands, partial.routes
        for file_id, mode in _dict(ext.get("liveLinks")).items():
            island = plan.island(self.id_map.get(file_id, ""))
            if island is not None and mode == ALL_AREAS:
                set_link_mode(island, ALL_AREAS)

    # ------------------------------------------------------------------ trade

    def trade(self, plan: Plan) -> None:
        """``trade.imports`` -> ``supplied_by`` with the residual-supplier contract (R54); governor harbours."""
        rules, report = self.rules, self.report
        trade = _dict(self.doc.get("trade"))
        names = _dict(self.ext_planner.get("governorNames"))
        # this planner's own: the islands of governors and traders' islands a savegame's routes load at
        for key, raw in _dict(self.ext_planner.get("harbours")).items():
            try:
                plan.harbours[str(key)] = load_harbour(_dict(raw))
            except (KeyError, TypeError, ValueError):
                continue  # not a harbour this planner wrote
        manual = 0  # harbours of a file without this planner's keys: "governor:<g>@m<n>"
        for entry in _list(trade.get("governorHarbours")):
            entry = _dict(entry)
            own = _dict(_dict(entry.get("ext")).get(EXT_ID))
            if own.get("aggregate") is True and plan.harbours:
                continue  # the sum of a governor's islands planner 1.5.0 wrote: its islands are in ext.planner.harbours
            governor = as_int(entry.get("governor"))
            region = entry.get("region")  # the region GUID (planner 1.1.0: its id, "Roman")
            region_id = (self.data.regions.get(region) or {}).get("id") if isinstance(region, int) else region
            sessions = rules.sessions_of(str(region_id)) if isinstance(region_id, str) else []
            reference = _dict(entry.get("gameIsland"))
            session = as_int(entry.get("session")) or as_int(reference.get("sessionGuid")) or (sessions[0] if sessions else None)
            if governor is None or session is None:
                continue
            slot = own.get("slot", _dict(entry.get("position")).get("slot"))
            goods_entry = entry.get("goods")
            if isinstance(goods_entry, list):
                pairs = [(_dict(g).get("product"), _dict(g).get("rate")) for g in goods_entry]
            else:
                pairs = list(_dict(goods_entry).items())
            limits: dict[int, float | None] = {
                p: as_float(v) for k, v in _dict(entry.get("stockLimits") or entry.get("limits")).items() if (p := as_int(k)) is not None
            }
            limits.update({p: None for p in _ints(own.get("unlimited"))})
            goods = {p: r for k, v in pairs if (p := as_int(k)) is not None and (r := as_float(v)) is not None}
            main = f"{GOVERNOR_PREFIX}{governor}"
            area = key_of(reference, rules.region(session))
            key = str(own.get("harbour") or "")
            if not key:
                # another writer's entry: the governor's first entry without island is its main harbour, an island's
                # entry a harbour of that island, any other a harbour of its own (several entries: the sum, R54 note)
                if area is not None:
                    key = f"{main}@{area}"
                elif governor not in plan.governor_sources:
                    key = main
                else:
                    manual += 1
                    key = f"{main}@m{manual}"
            if key == main:
                plan.governor_sources[governor] = GovernorSource(
                    session=session,
                    name=str(names.get(str(governor)) or ""),
                    map_slot=None if slot is None else str(slot),
                    goods=goods,
                    limits=limits,
                )
                continue
            before = plan.harbours.get(key)
            plan.harbours[key] = GovernorSource(
                session=session,
                name=before.name if before is not None else str(names.get(str(governor)) or ""),
                map_slot=None if slot is None else str(slot),
                goods=goods,
                limits=limits,
                kind="governor",
                owner=governor,
                area=area if area is not None else (before.area if before is not None else None),
            )
        imports = _list(trade.get("imports"))
        if trade.get("routes") and not imports:
            report.add("carried", "routesOnly")  # R49: the planner does not derive imports from routes
        elif trade.get("routes"):
            report.add("carried", "kept", area="trade.routes")
        if trade.get("visits"):
            report.add("carried", "kept", area="trade.visits")
        for entry in imports:
            self._import_entry(plan, _dict(entry))
        self._supplier_order(plan)

    def _supplier_order(self, plan: Plan) -> None:
        """This planner's own suppliers where islands of governors or traders' islands supply (the format has one
        supplier per governor and none for traders): taken back while the file's suppliers still match them."""
        for key, stored in _dict(self.ext_planner.get("supplierOrder")).items():
            file_island, _, product_text = str(key).partition("|")
            receiver = plan.island(self.id_map.get(file_island, ""))
            product = as_int(product_text)
            if receiver is None or product is None or not isinstance(stored, list):
                continue
            order: dict[str, float] = {}
            for pair in stored:
                if not isinstance(pair, list) or len(pair) != 2 or as_float(pair[1]) is None:
                    continue
                supplier = str(pair[0])
                supplier = self.id_map.get(supplier, supplier)
                if plan.island(supplier) is None and plan.governor_source(supplier) is None:
                    break  # an island or harbour that is gone: the file's suppliers stay
                order[supplier] = float(as_float(pair[1]) or 0.0)
            else:
                current = receiver.supplied_by.get(product) or {}

                def owners(suppliers: Iterable[str]) -> set[str]:
                    """Plan islands and governors (an island of a governor as the governor) of a supplier list."""
                    result: set[str] = set()
                    for s in suppliers:
                        harbour = plan.harbours.get(s)
                        if harbour is not None and harbour.kind == "trader":
                            continue
                        result.add(f"{GOVERNOR_PREFIX}{harbour.owner}" if harbour is not None else s)
                    return result

                if order and owners(order) == owners(current):
                    receiver.supplied_by[product] = order
                    measured = f"{receiver.id}|{product}"
                    # traders only: the file has no entry to carry basis "measured", the planner's list does
                    traders_only = not owners(order) and not current
                    if measured in self.measured or (traders_only and key in _list(self.ext_planner.get("measuredImports"))):
                        self.measured[measured] = dict(order)

    def _import_entry(self, plan: Plan, entry: Json) -> None:
        report = self.report
        receiver = plan.island(self.id_map.get(str(entry.get("island")), ""))
        product = as_int(entry.get("product"))
        if receiver is None or product is None:
            return
        product_name = self._name(product)
        # R52: the planner cannot hold local production and deliveries of one good at once (its own files hold what it
        # had: deliveries make the good imported in full)
        own_file = _dict(self.doc.get("generator")).get("name") == GENERATOR
        local = [g for g in receiver.existing if (f := self.data.factories.get(g)) is not None and f.output == product]
        if not own_file and local and not any(g in receiver.fixed_producers for g in local):
            # local production and deliveries of one good (R51): the island's built producers run at full output, the
            # suppliers bring the rest
            for guid in local:
                receiver.fixed_producers[guid] = receiver.existing[guid]
            report.add("approximated", "localFixed", island=receiver.name, product=product_name)
        suppliers: list[tuple[str, Json]] = []  # (planner supplier id, entry)
        degraded = False
        for supplier in _list(entry.get("suppliers")):
            supplier = _dict(supplier)
            if supplier.get("governor") is not None:
                governor = as_int(supplier["governor"])
                if governor is not None:
                    suppliers.append((f"{GOVERNOR_PREFIX}{governor}", supplier))
                continue
            target = self.id_map.get(str(supplier.get("island")))
            if target is None or plan.island(target) is None:
                report.add(
                    "approximated", "supplierToTrade", island=receiver.name, product=product_name, supplier=str(supplier.get("island"))
                )
                degraded = True
                continue
            suppliers.append((target, supplier))
        flagged = [i for i, s in suppliers if s.get("default") is True]
        if len(flagged) > 1:
            report.add("not_mapped", "multipleDefaults", island=receiver.name, product=product_name)
            return
        residual = flagged[0] if flagged else None
        if residual is None:
            # CP2: the island supplier with the largest share; a tie goes to the lexically smallest island id of the file
            shared = [
                (as_float(s.get("share")) or 0.0, str(s.get("island")), i)
                for i, s in suppliers
                if not i.startswith(GOVERNOR_PREFIX) and as_float(s.get("share")) is not None
            ]
            if shared:
                residual = min(shared, key=lambda p: (-p[0], p[1]))[2]
        delivered: dict[str, float] = {}
        # planner 1.5.0 kept a governor covering the rest, its caps behind a delivered amount and the suppliers up to
        # their surplus in ext.planner; now the suppliers' default, maximum and mode say so
        everything = set(_list(self.ext_planner.get("governorResidual")))
        caps = _dict(self.ext_planner.get("supplierCaps"))
        surplus = set(_list(self.ext_planner.get("surplusSuppliers")))
        for supplier_id, supplier in suppliers:
            file_key = supplier_id if supplier_id.startswith(GOVERNOR_PREFIX) else str(supplier.get("island"))
            legacy = f"{entry.get('island')}|{product}|{file_key}"
            maximum = as_float(supplier.get("maximum"))
            if supplier_id == residual or (
                supplier_id.startswith(GOVERNOR_PREFIX)
                and f"{entry.get('island')}|{product}|{file_key[len(GOVERNOR_PREFIX) :]}" in everything
            ):
                amount = EVERYTHING
            elif supplier.get("mode") == "surplus" or (legacy in surplus and not supplier.get("amount")):
                amount = SURPLUS
            elif maximum is not None:
                amount = maximum  # the most the supplier ships: the planner's cap
                minimum = float(as_float(supplier.get("amount")) or 0.0)
                if minimum > 0:
                    self.minimums.append((receiver.id, product, supplier_id, minimum))  # reported where not delivered
            else:
                amount = float(as_float(supplier.get("amount")) or 0.0)
                cap = _dict(caps.get(legacy))
                if as_float(cap.get("cap")) and abs(amount - float(as_float(cap.get("written")) or 0.0)) <= 1e-6:
                    amount = float(as_float(cap["cap"]) or 0.0)  # the amount is as the planner wrote it: its cap again
                elif amount > 0:
                    self.minimums.append((receiver.id, product, supplier_id, amount))
            for member, value in self._governor_members(plan, supplier_id, product, amount):
                delivered[member] = value
        if residual is not None:
            amount = as_float(next(s for i, s in suppliers if i == residual).get("amount"))
            if amount:
                report.add("approximated", "residualMinimum", island=receiver.name, product=product_name, amount=amount)
        if delivered:
            receiver.supplied_by[product] = delivered
            self.mapped.append(f"{entry.get('island')}|{product}")
            # derived from a savegame's routes: written so again. Listed by this planner in ext.planner as well, for a
            # file whose writer dropped the basis; such an entry without basis and amounts is unchanged
            listed = f"{entry.get('island')}|{product}" in set(_list(self.ext_planner.get("measuredImports")))
            unchanged = entry.get("basis") is None and not any(_dict(s).get("amount") for s in _list(entry.get("suppliers")))
            if entry.get("basis") == "measured" or (listed and unchanged):
                self.measured[f"{receiver.id}|{product}"] = dict(delivered)
            if degraded:
                self.degraded[f"{entry.get('island')}|{product}"] = dict(delivered)

    @staticmethod
    def _governor_members(plan: Plan, supplier: str, product: int, amount: float) -> list[tuple[str, float]]:
        """The plan's suppliers behind a file supplier: an island as it is; a governor with several harbours (main
        harbour and islands) is the sum of them (spec, Governor harbours): each gives up to its surplus and the last
        covers the rest where the governor does, a maximum is split by the harbours' rates of the good."""
        if not supplier.startswith(GOVERNOR_PREFIX):
            return [(supplier, amount)]
        governor = int(supplier[len(GOVERNOR_PREFIX) :])
        members = [supplier] if governor in plan.governor_sources else []
        members += [k for k, h in plan.harbours.items() if h.kind == "governor" and h.owner == governor]
        if len(members) <= 1:
            return [(members[0] if members else supplier, amount)]
        if amount == EVERYTHING:
            return [(m, SURPLUS) for m in members[:-1]] + [(members[-1], EVERYTHING)]
        if amount == SURPLUS or amount <= 0:
            return [(m, amount) for m in members]
        rates = [float((plan.governor_source(m) or GovernorSource(session=0)).goods.get(product, 0.0)) for m in members]
        total = sum(rates)
        return [(m, round(amount * (r / total if total > 0 else 1.0 / len(members)), 6)) for m, r in zip(members, rates, strict=True)]

    # ------------------------------------------------------------------ helpers

    def _name(self, guid: int) -> str:
        return GameData.loca(self.data.asset(guid), self.language, str(guid))


def import_plan(doc: Json, data: GameData, language: str = "english") -> tuple[Plan, ExchangeReport]:
    """The plan of an exchange document (checked by ``parse_exchange``) and the report of what was not taken over;
    names in the report in ``language``. Invalid parts a tolerant reader may accept are repaired or left out first, so
    that the plan's export satisfies the schema (``exchange_repair``)."""
    doc = deep_copy(doc)
    repairs = repair(doc)
    importer = Importer(doc, data, language)
    plan, report = importer.run()
    for code, params in repairs:
        report.add("repaired", code, **params)
    report_inactive_area_effects(plan, data, report, language)
    report_supplier_minimums(plan, data, report, importer.minimums, language)
    if isinstance(doc.get("computed"), dict):
        from paxplanner.model.exchange_export import compare_computed  # (the export module imports this one's rules)

        compare_computed(doc["computed"], plan, data, report, language)
    return plan, report


def report_supplier_minimums(
    plan: Plan, data: GameData, report: ExchangeReport, minimums: list[tuple[str, int, str, float]], language: str = "english"
) -> None:
    """A supplier's amount is a minimum in the format (it ships at least that much); the planner reads it as a cap and
    delivers only what the island needs. Where that is less, the report names both amounts."""
    if not minimums:
        return
    from paxplanner.model.engine import Engine

    engine = Engine(data, plan, round_buildings=False)
    results = engine.solve()
    name = lambda guid: GameData.loca(data.asset(guid), language, str(guid))
    for island_id, product, supplier_id, amount in minimums:
        island, result = plan.island(island_id), results.get(island_id)
        if island is None or result is None:
            continue
        delivered = engine.import_split(island, product, result.imports.get(product, 0.0)).get(supplier_id, 0.0)
        if delivered < amount - 1e-6:
            source = plan.island(supplier_id)
            governor = (
                plan.governor_sources.get(int(supplier_id[len(GOVERNOR_PREFIX) :])) if supplier_id.startswith(GOVERNOR_PREFIX) else None
            )
            supplier = source.name if source is not None else (governor.name if governor is not None and governor.name else supplier_id)
            report.add(
                "approximated", "supplierMinimum", island=island.name, product=name(product), supplier=supplier,
                amount=round(amount, 2), delivered=round(delivered, 2),
            )  # fmt: skip


def report_inactive_area_effects(plan: Plan, data: GameData, report: ExchangeReport, language: str = "english") -> None:
    """An area effect stated on a factory (Chariot and Crew on farms, ...) needs its source on the island: the
    building that emits it gets it from another effect (Hippodrome splendour, Thoth's wonder). Without that source the
    planner does not apply it; the report names the effect and its source instead of dropping it silently."""
    from paxplanner.model.engine import Engine

    engine = Engine(data, plan)
    name = lambda guid: GameData.loca(data.asset(guid), language, str(guid))
    for island in plan.islands:
        kept = _dict(_dict(_dict(_dict(island.ext.get("raw")).get("ext")).get(EXT_ID)).get("inactiveAreaEffects"))
        stated = [
            (factory, effect)
            for factory, settings in island.factories.items()
            for effect in settings.effects
            if effect in data.area_boosts and effect not in _ints(kept.get(str(factory)))
        ]
        if not stated:
            continue
        available = engine.available_area_boosts(island)
        for factory, effect in stated:
            if effect not in available:
                boost = data.area_boosts[effect]
                report.add(
                    "approximated", "areaEffectInactive", island=island.name, factory=name(factory), effect=name(effect),
                    source=name(boost["grantedBy"]), holders=", ".join(dict.fromkeys(name(h) for h in boost["holders"])),
                )  # fmt: skip
