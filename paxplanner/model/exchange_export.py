"""Plan -> exchange document (planner unit P7) and the computed block (P10).

The preserved record of each island and of the document (``ext["raw"]``, see ``exchange_import``) is the base; the
plan writes the fields it models over it, field by field (KTD3): a calculator's ``planned`` count or a note next to a
built count stays, an edit of the plan wins (R15). Within the identifiers the planner models (its authority domains)
an entry the plan no longer has is removed; everything else goes back unchanged (R38). Island data goes with its
island; document-level entries naming a deleted island lose those parts (R14, CP7).
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from paxplanner import __version__
from paxplanner.model.engine import Engine, active_wonder_patrons
from paxplanner.model.exchange import (
    EXT_ID,
    FORMAT,
    FORMAT_VERSION,
    GENERATOR,
    ExchangeReport,
    Json,
    as_float,
    as_int,
    normalize_island,
)
from paxplanner.model.exchange_rules import (
    DIFFICULTY_WRITTEN,
    NILE_HARVEST_EFFECT,
    VOLCANO_REGION,
    Rules,
    deep_copy,
    difficulty_category,
    difficulty_key,
)
from paxplanner.model.game_island import ALL_AREAS, link_mode, linked_area_keys, reference
from paxplanner.model.gamedata import DLCS, GameData
from paxplanner.model.project import (
    EVERYTHING,
    GOVERNOR_PREFIX,
    PLAN_VERSION,
    SURPLUS,
    FactorySettings,
    GovernorSource,
    IslandPlan,
    ItemSlot,
    Plan,
)

TOLERANCE = 0.01  # computed values differ when by more than 1 % or 0.1 units, whichever is larger


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _slot(slot: ItemSlot) -> Json:
    return {"item": slot.item, "boosted": slot.boosted}


def _effect_setup(settings: FactorySettings | Json | None) -> Json:
    """A factory's settings as far as they decide its range effects (what lives in its buildings does not)."""
    raw = asdict(settings) if isinstance(settings, FactorySettings) else dict(settings or asdict(FactorySettings()))
    raw.pop("residents", None)
    return raw


def _set(record: Json, key: str, value: Any) -> None:
    """Write a modelled value; an empty one removes the key."""
    if value is None or value == {} or value == []:
        record.pop(key, None)
    else:
        record[key] = value


def _ghost_slots(route: Json) -> None:
    """Planner 1.6.0 marked ghost cargo in its station ext (``ghostCargo``: the goods of that station's slots); format
    1.0 marks every slot of such a good on the route with ``ghost: true``."""
    stations = [s for s in route.get("stations") or [] if isinstance(s, dict)]
    goods: set[int] = set()
    for station in stations:
        own = _dict(_dict(station.get("ext")).get(EXT_ID))
        goods.update(p for p in (as_int(g) for g in own.pop("ghostCargo", None) or []) if p is not None)
    if not goods:
        return
    for station in stations:
        for slot in station.get("slots") or []:
            if isinstance(slot, dict) and as_int(slot.get("product")) in goods:
                slot["ghost"] = True


class Exporter:
    def __init__(self, plan: Plan, data: GameData, owned_dlcs: list[int] | None = None, language: str = "english", live_store: Any = None):
        self.plan = plan
        self.live_store = live_store  # the Statistics tab's StatisticsStore: the game's latest figures, if connected
        self.data = data
        self.rules = Rules(data)
        self.report = ExchangeReport()
        self.language = language
        self.owned_dlcs = owned_dlcs if owned_dlcs is not None else [d for d in DLCS if d not in data.disabled_dlcs]
        planner = _dict(plan.ext.get("planner"))
        # plan island id -> id in the file (the file's own id where the planner had to replace it, KTD5)
        self.ids = {i.id: str(_dict(i.ext.get("planner")).get("exchangeId") or i.id) for i in plan.islands}
        self.orphans: list[Json] = [deep_copy(o) for o in planner.get("orphans") or [] if isinstance(o, dict)]
        self.file_ids = set(self.ids.values()) | {str(o.get("id")) for o in self.orphans}
        self.engine = Engine(data, plan, round_buildings=False)
        self.results = self.engine.solve()
        self.difficulty_defaults: dict[str, str] = {}  # file key -> choice written only because the plan uses the default
        # "<island>|<product>" -> [[supplier, amount], ...] where islands of governors or traders' islands supply
        self.supplier_order: dict[str, list[list[Any]]] = {}
        # "<island>|<product>" of the entries written with basis "measured" (kept in ext.planner as well, for a reader
        # that drops the basis of an entry)
        self.measured_keys: list[str] = []
        self.fixed_existing: dict[str, dict[str, int]] = {}  # plan island id -> {factory: the planner's built count}

    def run(self) -> tuple[Json, ExchangeReport]:
        plan = self.plan
        doc: Json = deep_copy(_dict(plan.ext.get("raw")))
        doc.pop("computed", None)  # recomputed below
        doc.update({"format": FORMAT, "formatVersion": FORMAT_VERSION})
        doc["generator"] = {**_dict(doc.get("generator")), "name": GENERATOR, "version": __version__}
        doc["name"] = plan.name
        self.settings(doc)
        doc["islands"] = [self.island(i) for i in plan.islands] + self.orphans
        self.trade(doc)
        self.live(doc)
        self.prune_deleted(doc)
        self.planner_ext(doc)
        doc["computed"] = computed(plan, self.data, self.ids, self.results)
        order = ["format", "formatVersion", "generator", "source", "name", "settings", "fleet", "effects", "research", "dominantPatron"]
        return {k: doc[k] for k in order if k in doc} | {k: v for k, v in doc.items() if k not in order}, self.report

    # ------------------------------------------------------------------ document

    def settings(self, doc: Json) -> None:
        plan, data, rules = self.plan, self.data, self.rules
        settings = _dict(doc.get("settings"))
        # every category the planner computes with, also where the plan keeps the default: a reader with another default
        # (the calculator: need consumption Low) would compute something else; keys the planner does not know stay
        difficulty = {k: v for k, v in _dict(settings.get("difficulty")).items() if difficulty_category(data, k) is None}
        for category in [*DIFFICULTY_WRITTEN, *(c for c in plan.difficulty if c not in DIFFICULTY_WRITTEN)]:
            choice = self.engine.difficulty_choice(category)
            if choice:
                difficulty[difficulty_key(category)] = choice
                if category not in plan.difficulty:
                    self.difficulty_defaults[difficulty_key(category)] = choice
        _set(settings, "difficulty", difficulty)
        volcano = asdict(plan.volcano)
        volcano["durations"] = {str(k): v for k, v in plan.volcano.durations.items()}
        settings["volcano"] = volcano
        settings["seasons"] = asdict(plan.seasons)
        settings["map"] = {
            **_dict(settings.get("map")),
            "template": plan.map.template,
            "size": plan.map.size,
            "expansions": ["dlc01"] if plan.map.dlc01 else [],
        }
        settings["dlcs"] = list(self.owned_dlcs)
        doc["settings"] = settings
        research = _dict(doc.get("research"))
        if research.get("basis") == "applied":
            research = {}  # the file's applied lists were settings, not researched state (R44); the plan's are researched
        unknown = [t for t in research.get("researched") or [] if as_int(t) not in data.techs]
        research["researched"] = list(plan.techs) + unknown
        counts = {k: v for k, v in _dict(research.get("counts")).items() if as_int(k) not in data.techs}
        research["counts"] = {**{str(t): n for t, n in plan.tech_counts.items()}, **counts}
        _set(research, "queue", list(plan.research_queue))
        _set(research, "knowledgePerMinute", plan.knowledge_per_minute or None)
        research["basis"] = "researched"
        doc["research"] = research
        _set(doc, "dominantPatron", plan.dominant_patron)
        # effects: the plan's empire-wide effects, the wonders the summed devotion unlocks (CP12), and the volcano and
        # Nile effects per session as the calculator stores them (conversion rules)
        effects = _dict(doc.get("effects"))
        global_ = {k: v for k, v in _dict(effects.get("global")).items() if as_int(k) not in data.effects}
        global_.update({str(e): 1 for e in plan.global_effects})
        wonders = set(active_wonder_patrons(data, plan.islands))
        global_.update({str(e): 1 for e, patron in rules.wonder_effects.items() if patron in wonders})
        effects["global"] = global_
        by_session = {k: dict(_dict(v)) for k, v in _dict(effects.get("bySession")).items()}
        if data.volcano_effects:
            for session in rules.sessions_of(VOLCANO_REGION, meta=True):
                entry = by_session.setdefault(str(session), {})
                for effect in data.volcano_effects:
                    on = plan.volcano.enabled and effect in plan.volcano.effects
                    entry[str(effect)] = plan.volcano.level if on else 0
        if data.seasons:
            for config in data.seasons:
                for session in rules.sessions_of(str(config.get("region"))):
                    by_session.setdefault(str(session), {})[str(NILE_HARVEST_EFFECT)] = int(
                        plan.seasons.enabled and plan.seasons.phase is None
                    )
            if plan.seasons.enabled and plan.seasons.phase is not None:
                self.report.add("approximated", "seasonPhase")  # one season only: no calculator value
        effects["bySession"] = {k: v for k, v in by_session.items() if v}
        doc["effects"] = effects
        fleet = _dict(doc.get("fleet"))
        fleet["effects"] = list(plan.ship_effects)
        fleet["ships"] = [{"type": t.ship, "modules": list(t.modules), "captain": t.captain} for t in plan.ship_templates]
        doc["fleet"] = fleet

    def live(self, doc: Json) -> None:
        """The latest figures of the live link (R28) for the plan islands linked to exactly their game island. A fresh
        snapshot replaces the file's ``live`` block as a whole (one clock and timestamp); without one (no connection,
        a replay, no linked island) the imported block stays as it is. Nothing is derived from the plan."""
        snapshot = live_snapshot(self.plan, self.live_store, self.ids)
        if snapshot is None:
            return
        doc["live"] = snapshot
        self.report.add("carried", "liveRefreshed", count=len(snapshot["islands"]))

    def planner_ext(self, doc: Json) -> None:
        plan = self.plan
        ext = _dict(doc.get("ext"))
        own = {k: v for k, v in _dict(ext.get(EXT_ID)).items() if k not in ("governorResidual", "supplierCaps", "surplusSuppliers")}
        own["planVersion"] = PLAN_VERSION  # (planner 1.5.0 kept the suppliers' modes in those keys: now in the suppliers)
        own["shipTemplates"] = [{"id": t.id, "name": t.name, "boosted": t.boosted} for t in plan.ship_templates]
        own["governorNames"] = {str(g): s.name for g, s in plan.governor_sources.items() if s.name}
        own["map"] = {"detour": plan.map.detour}
        own["liveLinks"] = {self.ids[i.id]: link_mode(i) for i in plan.islands if link_mode(i)}
        own["difficultyDefaults"] = self.difficulty_defaults
        own["supplierOrder"] = self.supplier_order
        own["harbours"] = {
            key: {
                **{k: v for k, v in asdict(source).items() if k not in ("goods", "limits")},
                "goods": {str(p): r for p, r in source.goods.items()},
                "limits": {str(p): r for p, r in source.limits.items()},
            }
            for key, source in plan.harbours.items()
        }
        own["measuredImports"] = sorted(self.measured_keys)
        full = asdict(plan)
        own["passiveTrade"] = {
            "passive_trade": full["passive_trade"],
            "trader_visits": full["trader_visits"],
            "trade_detour": plan.trade_detour,
            "trade_round_islands": plan.trade_round_islands,
        }
        routes = {}
        for key, settings in full["routes"].items():
            routes[">".join(str(self.ids.get(part) or part) for part in key.split(">"))] = settings
        own["shipping"] = {"routes": routes}
        ext[EXT_ID] = {k: v for k, v in own.items() if v not in ({}, [], None)}
        doc["ext"] = ext

    # ------------------------------------------------------------------ islands

    def island(self, island: IslandPlan) -> Json:
        data, rules = self.data, self.rules
        record: Json = normalize_island(deep_copy(_dict(island.ext.get("raw"))))
        planner = _dict(island.ext.get("planner"))
        result = self.results.get(island.id)
        region = rules.region(island.session)
        record["id"] = self.ids[island.id]
        record["name"] = island.name
        record["session"] = island.session
        game = reference(island.session, island.game_key, island.game_name)
        if game is None:
            record.pop("gameIsland", None)
        else:
            stale = {"sessionGuid", "islandId", "areaIndex", "areaKey", "name"}
            record["gameIsland"] = {k: v for k, v in _dict(record.get("gameIsland")).items() if k not in stale} | game
        record["residencesByLevel"] = {str(level): n for level, n in island.residences.items() if n}
        self._buildings(island, record, region)
        record["disabledNeeds"] = {str(level): list(needs) for level, needs in island.disabled_needs.items() if needs}
        self._fertilities(island, record, region)
        _set(record, "patron", island.patron)
        record["devotion"] = island.devotion
        # producers: the plan's choices, and the producer the planner chose itself for every other good it produces
        # (pinned: a reader picking another default producer would compute something else; marked in ext.planner so
        # that reading the file back keeps the planner's default)
        producers: dict[int, int | str] = {p: choice or "none" for p, choice in island.producers.items()}
        pinned: dict[str, int] = {}
        for product, line in (result.lines if result is not None else {}).items():
            if product not in producers and line.factory is not None and not line.imported and not line.deposit:
                producers[product] = pinned[str(product)] = line.factory.guid
        products = {k: dict(_dict(v)) for k, v in _dict(record.get("products")).items()}
        for key, entry in list(products.items()):
            if as_int(key) not in producers:
                entry.pop("producer", None)
            if not entry:
                del products[key]
        for product, choice in producers.items():
            products.setdefault(str(product), {})["producer"] = choice
        _set(record, "products", products)
        inactive = self._factories(island, record, planner)
        effects = {k: v for k, v in _dict(record.get("effects")).items() if as_int(k) not in data.effects}
        effects.update({str(e): 1 for e in island.island_effects})
        # effects the island's wonders grant to buildings so that they emit an area effect (Hippodrome splendour:
        # Chariot and Crew for the Horse Breeders): stated, so a reader knows the factories' area effect has its source
        granted = [e for e in self._granting_effects(island) if str(e) not in effects]
        effects.update({str(e): 1 for e in granted})
        _set(record, "effects", effects)
        _set(record, "islandItems", [_slot(s) for s in island.island_items])
        _set(record, "residenceItems", [_slot(s) for s in island.residence_items])
        _set(record, "residenceEffects", {str(lv): {str(e): v for e, v in s.items()} for lv, s in island.residence_effects.items() if s})
        _set(record, "publicCoverages", {str(lv): {str(b): v for b, v in s.items()} for lv, s in island.public_coverages.items() if s})
        record["villaCoverage"] = {**_dict(record.get("villaCoverage")), "default": island.villa_coverage}
        record["publicCoverage"] = island.public_coverage
        _set(record, "romanization", island.romanization)
        _set(record, "wonders", {str(g): {"rank": w.rank, "coverage": w.coverage} for g, w in island.wonders.items()})
        # deliveries to non-player areas are demand of the island like an extra demand; ext.planner keeps them apart
        demand = dict(island.extra_demand)
        for product, destinations in island.exports.items():
            demand[product] = demand.get(product, 0.0) + sum(destinations.values())
        _set(record, "extraDemand", {str(p): round(t, 6) for p, t in demand.items() if t})
        harbour = {**_dict(record.get("harbour")), "warehouse": island.harbour, "tradingSpots": island.piers}
        _set(harbour, "item", _slot(island.harbour_item) if island.harbour_item else None)
        record["harbour"] = {k: v for k, v in harbour.items() if v is not None}
        record["islandSize"] = island.island_size
        position = {k: v for k, v in _dict(record.get("position")).items() if k != "slot"}
        if island.map_slot is not None:
            position["slot"] = island.map_slot
        _set(record, "position", position)
        ext = _dict(record.get("ext"))
        own = {
            k: v
            for k, v in _dict(ext.get(EXT_ID)).items()
            if k
            not in (
                "materialsExisting",
                "fixedExisting",
                "factoryShares",
                "factoryResidents",
                "itemCoverage",
                "buildingInhabitants",
                "otherInhabitants",
                "pinnedProducers",
                "grantedEffects",
                "inactiveAreaEffects",
                "exports",
            )
        }
        exports = {str(p): {str(g): t for g, t in d.items()} for p, d in island.exports.items() if d}
        _set(own, "exports", exports or None)
        materials_existing = {
            str(f.guid): island.existing[f.guid]
            for m in island.materials
            if (f := rules.end_factory(m, region)) is not None and f.guid in island.existing
        }
        _set(own, "materialsExisting", materials_existing)
        _set(own, "fixedExisting", self.fixed_existing.get(island.id) or None)
        _set(own, "factoryShares", {str(f): dict(s.shares) for f, s in island.factories.items() if s.shares})
        # planner-only settings and measurements the format has no place for: what gives a factory type's buildings
        # residents, the share of a tier's residences per villa item, the people a savegame counted in non-residences
        residents = {str(f): {str(g): v for g, v in s.residents.items()} for f, s in island.factories.items() if s.residents}
        _set(own, "factoryResidents", residents or None)
        coverage = {str(i): {str(lv): v for lv, v in tiers.items()} for i, tiers in island.item_coverage.items() if tiers}
        _set(own, "itemCoverage", coverage or None)
        _set(own, "buildingInhabitants", {str(k): v for k, v in island.building_inhabitants.items()} or None)
        _set(own, "otherInhabitants", {str(k): v for k, v in island.other_inhabitants.items()} or None)
        _set(own, "pinnedProducers", pinned)
        _set(own, "grantedEffects", granted)
        _set(own, "inactiveAreaEffects", inactive)
        _set(ext, EXT_ID, own)
        _set(record, "ext", ext)
        return record

    def _buildings(self, island: IslandPlan, record: Json, region: str | None) -> None:
        """Built counts of production buildings; residences per level only (KTD4); construction materials as the
        built count of the region's end factory, fully utilized (R50, CP6)."""
        rules, data = self.rules, self.data
        buildings: Json = {}
        for key, entry in _dict(record.get("buildings")).items():
            guid = as_int(key)
            if guid in rules.residence_levels:
                continue  # per-level counts are written instead; stale per-building counts would win in a reader (R24)
            entry = dict(_dict(entry))
            if guid in data.factories:
                entry.pop("built", None)
            buildings[key] = entry
        for factory, count in island.existing.items():
            buildings.setdefault(str(factory), {})["built"] = count
        # fixed buildings of a type: its built count, fully utilized (R51); the planner's own built count goes to
        # ext.planner where it differs. Another factory's flag is the plan's: not fixed, not fully utilized
        fixed_existing: dict[str, int] = {}
        for key, entry in buildings.items():
            guid = as_int(key)
            fixed = guid in island.fixed_producers or guid in rules.material_of_factory
            if guid in data.factories and not fixed and entry.get("fullyUtilize") is True:
                entry["fullyUtilize"] = False
        for factory, count in island.fixed_producers.items():
            if factory in rules.material_of_factory or count <= 0:
                continue
            buildings.setdefault(str(factory), {}).update({"built": count, "fullyUtilize": True})
            if island.existing.get(factory, 0) != count:
                fixed_existing[str(factory)] = island.existing.get(factory, 0)
        self.fixed_existing[island.id] = fixed_existing
        for material, count in island.materials.items():
            end = rules.end_factory(material, region)
            if end is None:
                continue
            chosen = island.producers.get(material)
            if chosen and chosen != end.guid:
                self.report.add(
                    "approximated", "materialSubstitution", island=island.name, material=self._name(material), factory=self._name(end.guid)
                )
            entry = buildings.setdefault(str(end.guid), {})
            if island.materials_on:
                entry.update({"built": count, "fullyUtilize": True})
            else:
                entry.update({"built": island.existing.get(end.guid, 0), "fullyUtilize": False})
        # other end factories of materials run for the needs only: an absent flag would read as fully utilized (R50)
        written = {str(e.guid) for m in island.materials if (e := rules.end_factory(m, region)) is not None}
        for key, entry in buildings.items():
            if as_int(key) in rules.material_of_factory and (key not in written or not island.materials_on) and entry.get("built"):
                entry["fullyUtilize"] = False
        buildings = {k: v for k, v in buildings.items() if v}
        _set(record, "buildings", buildings)
        record["materials"] = {"on": island.materials_on, "counts": {str(m): n for m, n in island.materials.items()}}

    def _fertilities(self, island: IslandPlan, record: Json, region: str | None) -> None:
        """R23 / CP18: false for each missing fertility; with a complete set (preserved flag) true for the others."""
        fertilities = dict(_dict(record.get("fertilities")))
        complete = record.get("fertilitiesComplete") is True
        missing = set(island.missing_fertilities)
        for guid in self.rules.region_fertilities(region) | missing:
            if guid in missing:
                fertilities[str(guid)] = False
            elif complete:
                fertilities[str(guid)] = True
            elif fertilities.get(str(guid)) is False:
                del fertilities[str(guid)]
        _set(record, "fertilities", fertilities)
        if not complete:
            record.pop("fertilitiesComplete", None)

    def _granting_effects(self, island: IslandPlan) -> list[int]:
        """Effects of the island's wonder ranks that give buildings an area effect for production."""
        granting = {a["grantedBy"] for a in self.data.area_boosts.values()}
        result: list[int] = []
        for guid, settings in island.wonders.items():
            wonder = self.data.wonders.get(guid)
            if not wonder or settings.rank <= 0:
                continue
            reached = wonder["ranks"][: min(settings.rank, len(wonder["ranks"]))]
            for effect in [*reached[-1]["effects"], *(r.get("additionalEffect") for r in reached)]:
                record = self.data.effects.get(effect or -1)
                if record and granting & set(record["buffs"]) and effect not in result:
                    result.append(effect)
        return result

    def _factories(self, island: IslandPlan, record: Json, planner: Json) -> Json:
        """The factory settings; returns the area effects the plan keeps on a factory but does not apply (their source
        is not active on the island), which go to ext.planner instead of ``effects``."""
        data, rules, report = self.data, self.rules, self.report
        available = self.engine.available_area_boosts(island)
        inactive: Json = {}
        factories = {k: dict(_dict(v)) for k, v in _dict(record.get("factories")).items()}
        modelled = ("items", "aqueduct", "effects", "modules", "manualProductivity")
        for key in list(factories):
            if as_int(key) in data.factories and as_int(key) not in island.factories:
                for name in modelled:
                    factories[key].pop(name, None)
        for factory, settings in island.factories.items():
            entry = factories.setdefault(str(factory), {})
            module = rules.module_of(factory)
            effects = [e for e in settings.effects if e not in data.area_boosts or e in available]
            if len(effects) < len(settings.effects):
                inactive[str(factory)] = [e for e in settings.effects if e not in effects]
            values = {
                "items": [_slot(s) for s in settings.items],
                "aqueduct": settings.aqueduct or None,
                "effects": effects + list(settings.building_effects),
                "modules": {str(module): True} if settings.silo and module is not None else None,
                "manualProductivity": settings.manual_productivity or None,
            }
            for name, value in values.items():
                _set(entry, name, value)
        _set(record, "factories", {k: v for k, v in factories.items() if v})
        # module attachments stay while the type-level flag is the projection of the import (R55, KTD10)
        projection = _dict(planner.get("moduleProjection"))
        attachments = record.get("moduleAttachments")
        if isinstance(attachments, list):
            dropped = {
                f
                for key, silo in projection.items()
                if (f := as_int(key)) is not None and bool((island.factories.get(f) or FactorySettings()).silo) != bool(silo)
            }
            if dropped:
                record["moduleAttachments"] = [a for a in attachments if as_int(_dict(a).get("building")) not in dropped]
                for factory in sorted(dropped):
                    report.add("approximated", "moduleEdited", island=island.name, factory=self._name(factory))
        # measured range effects of a factory the user changed no longer describe its setup
        imported = _dict(planner.get("factoriesImported"))
        applied = record.get("appliedEffects")
        if isinstance(applied, list):
            edited = {
                f
                for f in {as_int(_dict(a).get("type")) for a in applied}
                if f is not None
                and f in data.factories
                and _effect_setup(island.factories.get(f) or FactorySettings()) != _effect_setup(imported.get(str(f)))
            }
            if edited:
                record["appliedEffects"] = [a for a in applied if as_int(_dict(a).get("type")) not in edited]
                for factory in sorted(edited):
                    report.add("approximated", "appliedEdited", island=island.name, factory=self._name(factory))
        # the plan's own shares of items and effects reaching part of a factory type, where no measurement states them:
        # a reader applying factories[].items to every building of the type would overstate them
        kept = [a for a in record.get("appliedEffects") or [] if isinstance(a, dict)]
        covered = {(as_int(a.get("type")), as_int(a.get("effect"))) for a in kept}
        planned: list[Json] = []
        for factory, settings in island.factories.items():
            for key, percent in settings.shares.items():
                kind, _, ident = key.partition(":")
                guid = as_int(ident)
                if (
                    guid is None
                    or kind not in ("item", "effect", "building")
                    or guid in [as_int(e) for e in inactive.get(str(factory), [])]
                ):
                    continue  # module and aqueduct shares are no effects; an inactive area effect is not applied
                effect = (((data.items.get(guid) or {}).get("effect") or {}).get("guid") or guid) if kind == "item" else guid
                if effect is None or (factory, effect) in covered:
                    continue
                source = {"item": "item", "effect": "area", "building": "building"}[kind]
                planned.append(
                    {
                        "type": factory,
                        "effect": effect,
                        "source": source,
                        "share": round(percent / 100.0, 4),
                        "applied": percent > 0,
                        "method": "planner",
                    }
                )
        _set(record, "appliedEffects", kept + planned if (kept or planned) else None)
        return inactive

    # ------------------------------------------------------------------ trade

    def delivered(self, island: IslandPlan, product: int, supplier: str) -> float:
        """What the supplier delivers of the island's import of the product, as the engine splits it."""
        result = self.results.get(island.id)
        imported = result.imports.get(product, 0.0) if result is not None else 0.0
        return self.engine.import_split(island, product, imported).get(supplier, 0.0)

    def trade(self, doc: Json) -> None:
        """``supplied_by`` -> ``trade.imports`` (R54: the "everything" supplier is the default one; entered amounts
        only above 0, CP3); governor harbours; preserved entries the plan does not model go back unchanged."""
        plan, rules = self.plan, self.rules
        trade = _dict(doc.get("trade"))
        mapped = set(_dict(plan.ext.get("planner")).get("mappedImports") or [])
        degraded = _dict(_dict(plan.ext.get("planner")).get("degradedImports"))
        # suppliers as a savegame's routes gave them (see savegame.convert.derive_trade): while unchanged, the entry is
        # "measured" and its amounts are the planner's split of the demand, no minimums
        measured = _dict(_dict(plan.ext.get("planner")).get("measuredImports"))
        preserved: dict[tuple[str, int | None], Json] = {}
        for entry in trade.get("imports") or []:
            if isinstance(entry, dict):
                preserved[(str(entry.get("island")), as_int(entry.get("product")))] = entry
        imports: list[Json] = []
        # a governor's main harbour while the governor has more: the format's {governor} stands for all of them
        governors_with_harbours = {
            f"{GOVERNOR_PREFIX}{h.owner}" for h in plan.harbours.values() if h.kind == "governor" and h.owner is not None
        }
        for island in plan.islands:
            receiver = self.ids[island.id]
            for product, suppliers in island.supplied_by.items():
                old = preserved.pop((receiver, product), {})
                taken = degraded.get(f"{receiver}|{product}")
                if old and isinstance(taken, dict) and taken == {k: float(v) for k, v in suppliers.items()}:
                    # CP4: the suppliers are as imported, so the file's entry goes back with its degraded supplier
                    imports.append(old)
                    continue
                old_suppliers = {
                    str(s.get("island") or f"{GOVERNOR_PREFIX}{s.get('governor')}"): s
                    for s in old.get("suppliers") or []
                    if isinstance(s, dict)
                }
                same_set = set(old_suppliers) == {self.ids.get(s, s) for s in suppliers}
                entry: Json = {k: v for k, v in old.items() if k not in ("island", "product", "suppliers")} if same_set else {}
                entry.update({"island": receiver, "product": product, "suppliers": []})
                derived = _dict(measured.get(f"{island.id}|{product}"))
                is_measured = bool(derived) and {k: float(v) for k, v in derived.items()} == {k: float(v) for k, v in suppliers.items()}
                entry["basis"] = "measured" if is_measured else "planned"
                if is_measured:
                    self.measured_keys.append(f"{receiver}|{product}")
                flagged = False
                if any(s in plan.harbours or s in governors_with_harbours for s in suppliers):
                    # islands of governors and traders' islands (a savegame's routes): the format has a supplier per
                    # governor only and none for traders, the planner keeps its suppliers as they are
                    self.supplier_order[f"{receiver}|{product}"] = [[self.ids.get(s, s), a] for s, a in suppliers.items()]
                # the file's suppliers in the plan's order (the order of supply, informative in the format): several
                # islands of one governor are one supplier, the governor (its rate the sum of its harbours); traders
                # have no supplier in the format (only in ext.planner.supplierOrder)
                grouped: dict[str, list[tuple[str, float]]] = {}
                for supplier, amount in suppliers.items():
                    harbour = plan.harbours.get(supplier)
                    if harbour is not None and harbour.kind == "trader":
                        continue
                    if supplier.startswith(GOVERNOR_PREFIX):
                        governor = harbour.owner if harbour is not None and harbour.owner else int(supplier[len(GOVERNOR_PREFIX) :])
                        key = f"{GOVERNOR_PREFIX}{governor}"
                    else:
                        key = self.ids.get(supplier, supplier)
                    grouped.setdefault(key, []).append((supplier, amount))
                # the supplier covering the rest last (R54: the residual supplier, island or governor)
                for key, members in sorted(grouped.items(), key=lambda kv: any(a == EVERYTHING for _, a in kv[1])):
                    item: Json = {"governor": int(key[len(GOVERNOR_PREFIX) :])} if key.startswith(GOVERNOR_PREFIX) else {"island": key}
                    previous = old_suppliers.get(key, {}) if same_set else {}
                    for kept in ("share", "amount"):
                        if kept in previous:
                            item[kept] = previous[kept]  # a share or an entered minimum of the file
                    amounts = [a for _, a in members]
                    if EVERYTHING in amounts and not flagged:
                        item["default"] = True
                        flagged = True
                    elif SURPLUS in amounts or EVERYTHING in amounts:
                        # up to the supplier's surplus: no minimum
                        item.pop("amount", None)
                        item["mode"] = "surplus"
                    elif sum(amounts) > 0:
                        # the planner's amount is a cap: the format's maximum. As the format's minimum, what the
                        # supplier delivers (the cap or less, trimmed to the demand) for a reader that applies no
                        # maximum; none for a split the planner computed from a savegame's routes
                        item["maximum"] = round(sum(amounts), 6)
                        delivered = 0.0 if is_measured else sum(self.delivered(island, product, s) for s, _ in members)
                        if delivered > 1e-9:
                            item["amount"] = round(min(delivered, item["maximum"]), 6)
                        else:
                            item.pop("amount", None)  # an amount of 0 is no minimum and is not written (CP3)
                    entry["suppliers"].append(item)
                if entry["suppliers"]:
                    imports.append(entry)
        for key, entry in preserved.items():
            if f"{key[0]}|{key[1]}" not in mapped:
                imports.append(entry)  # not modelled by the planner (local production, two defaults, ...): as it was
        _set(trade, "imports", imports)
        # route stations and visits name the plan's islands: their ids in the file
        for route in trade.get("routes") or []:
            _ghost_slots(_dict(route))
            for station in _dict(route).get("stations") or []:
                if isinstance(station, dict) and station.get("island") in self.ids:
                    station["island"] = self.ids[station["island"]]
        for visit in trade.get("visits") or []:
            if isinstance(visit, dict) and visit.get("island") in self.ids:
                visit["island"] = self.ids[visit["island"]]
        # one entry per harbour of a governor (the main harbour of the Trade page, each island of a governor a savegame's
        # routes load at, the harbours added by hand); a supplier {governor} stands for the sum of its entries
        preserved_harbours = [_dict(h) for h in trade.get("governorHarbours") or [] if isinstance(h, dict)]
        written: list[Json] = []
        sources = [(f"{GOVERNOR_PREFIX}{g}", g, s) for g, s in self.plan.governor_sources.items()]
        sources += [(k, s.owner, s) for k, s in self.plan.harbours.items() if s.kind == "governor" and s.owner is not None]
        for key, governor, source in sources:
            entry = self._harbour_entry(preserved_harbours, key, governor, source)
            entry.update({"governor": governor, "session": source.session})
            region = rules.region(source.session)
            _set(entry, "region", (self.data.region_by_id.get(region or "") or {}).get("guid"))
            game = reference(source.session, source.area, None) if source.area is not None else None
            if game is not None:
                entry["gameIsland"] = game
            # goods as the schema's list; unknown keys of a good the file had stay with it
            before = {as_int(_dict(g).get("product")): _dict(g) for g in entry.get("goods") or [] if isinstance(entry.get("goods"), list)}
            entry["goods"] = [{**before.get(p, {}), "product": p, "rate": r} for p, r in source.goods.items()]
            entry.pop("limits", None)  # planner 1.1.0
            _set(entry, "stockLimits", {str(p): r for p, r in source.limits.items() if r is not None})
            # the map slot and the goods without a limit are planner data (position is a coordinate in the schema)
            position = {k: v for k, v in _dict(entry.get("position")).items() if k != "slot"}
            _set(entry, "position", position if "x" in position and "z" in position else None)
            ext = _dict(entry.get("ext"))
            own = {k: v for k, v in _dict(ext.get(EXT_ID)).items() if k not in ("slot", "unlimited", "aggregate", "harbour")}
            own["harbour"] = key
            _set(own, "slot", source.map_slot)
            _set(own, "unlimited", [p for p, r in source.limits.items() if r is None])
            _set(ext, EXT_ID, own)
            _set(entry, "ext", ext)
            written.append(entry)
        _set(trade, "governorHarbours", written)
        _set(doc, "trade", trade)

    @staticmethod
    def _harbour_entry(preserved: list[Json], key: str, governor: int, source: GovernorSource) -> Json:
        """The file's entry of a harbour (taken out of ``preserved``): the one this planner wrote for it, else the
        governor's entry for that island, else - for the main harbour - the governor's first entry without island.
        The sum planner 1.5.0 wrote (``ext.planner.aggregate``) is no harbour's entry."""

        def own(entry: Json) -> Json:
            return _dict(_dict(entry.get("ext")).get(EXT_ID))

        candidates = [e for e in preserved if as_int(e.get("governor")) == governor and own(e).get("aggregate") is not True]
        found = next((e for e in candidates if own(e).get("harbour") == key), None)
        if found is None and source.area is not None:
            found = next(
                (e for e in candidates if _dict(e.get("gameIsland")).get("areaKey") == source.area and not own(e).get("harbour")), None
            )
        if found is None and key == f"{GOVERNOR_PREFIX}{governor}":
            found = next((e for e in candidates if not e.get("gameIsland") and not own(e).get("harbour")), None)
        if found is None:
            return {}
        preserved.remove(found)
        return deep_copy(found)

    def prune_deleted(self, doc: Json) -> None:
        """Document-level entries naming an island the plan deleted lose those parts (R14, CP7). Only islands of the
        imported file count as deleted: a non-player island a supplier or a station names stays."""
        known = {str(i) for i in _dict(self.plan.ext.get("planner")).get("fileIslands") or []}
        deleted = known - self.file_ids
        dropped = 0

        def kept_island(value: Any) -> bool:
            return value is None or str(value) not in deleted

        trade = _dict(doc.get("trade"))
        for route in trade.get("routes") or []:
            stations = _dict(route).get("stations")
            if isinstance(stations, list):
                kept = [s for s in stations if not isinstance(s, dict) or kept_island(s.get("island"))]
                dropped += len(stations) - len(kept)
                route["stations"] = kept
        imports = []
        for entry in trade.get("imports") or []:
            if not kept_island(_dict(entry).get("island")):
                dropped += 1
                continue
            suppliers = _dict(entry).get("suppliers") or []
            kept = [s for s in suppliers if not isinstance(s, dict) or kept_island(s.get("island"))]
            dropped += len(suppliers) - len(kept)
            imports.append({**entry, "suppliers": kept})
        if "imports" in trade:
            trade["imports"] = imports
        for area in ("visits",):
            if isinstance(trade.get(area), list):
                before = len(trade[area])
                trade[area] = [v for v in trade[area] if not isinstance(v, dict) or kept_island(v.get("island"))]
                dropped += before - len(trade[area])
        if isinstance(doc.get("history"), list):
            before = len(doc["history"])
            doc["history"] = [s for s in doc["history"] if not isinstance(s, dict) or kept_island(s.get("island"))]
            dropped += before - len(doc["history"])
        live = doc.get("live")
        if isinstance(live, dict) and isinstance(live.get("islands"), dict):
            for key in [k for k in live["islands"] if not kept_island(k)]:
                del live["islands"][key]
                dropped += 1
        if dropped:
            self.report.add("not_mapped", "deletedIslandData", count=dropped)

    def _name(self, guid: int) -> str:
        return GameData.loca(self.data.asset(guid), self.language, str(guid))


def plan_to_document(
    plan: Plan, data: GameData, owned_dlcs: list[int] | None = None, language: str = "english", live_store: Any = None
) -> tuple[Json, ExchangeReport]:
    """The exchange document of a plan and the report of what was approximated on the way. With the live link's
    store, the game's latest figures are written as the ``live`` snapshot."""
    return Exporter(plan, data, owned_dlcs, language, live_store).run()


def live_snapshot(plan: Plan, store: Any, ids: dict[str, str] | None = None) -> Json | None:
    """The exchange format's ``live`` block from the live link's store: per plan island linked to exactly one game
    island (not to a whole session) and per product the game's generation, consumption, delta, ideal values,
    buildings and productivity (t/min, %); wall clock, timestamp in ms since 1970 of the newest figures. The pipe
    and the feed carry no storage, so ``storage`` is absent. None when the store holds no measured figures."""
    if store is None or not getattr(store, "measured", False) or not store.areas:
        return None
    areas = list(store.areas.values())
    islands: Json = {}
    newest = 0.0
    for island in plan.islands:
        if link_mode(island) == ALL_AREAS:
            continue
        keys = linked_area_keys(island, areas)
        if len(keys) != 1:
            continue
        area = store.areas[keys[0]]
        products: Json = {}
        for product, entry in sorted(area.latest.items()):
            values = {
                "generation": entry.generation,
                "consumption": entry.consumption,
                "delta": entry.delta,
                "idealGeneration": entry.perfect_generation,
                "idealConsumption": entry.perfect_consumption,
                "buildings": entry.buildings,
            }
            if entry.buildings:
                values["productivity"] = entry.average_productivity
            values = {k: v if k == "buildings" else round(float(v), 4) for k, v in values.items() if v}
            if values:
                products[str(product)] = values
        if products:
            islands[(ids or {}).get(island.id, island.id)] = products
            newest = max(newest, area.updated)
    if not islands:
        return None
    return {"clock": "wall", "timestamp": int(newest * 1000), "unit": "t/min", "islands": islands}


# ---------------------------------------------------------------------- computed values (R17)


def computed(plan: Plan, data: GameData, ids: dict[str, str] | None = None, results: dict[str, Any] | None = None) -> Json:
    """Per island: residents per population level, buildings required per factory type (unrounded) and the import
    per good in t/min - informational, compared by a reader with its own results. Residents include the inhabitants
    of production and public buildings (they count in the island's population in the game)."""
    if results is None:
        results = Engine(data, plan, round_buildings=False).solve()
    out: Json = {}
    for island in plan.islands:
        result = results.get(island.id)
        if result is None:
            continue
        out[(ids or {}).get(island.id, island.id)] = {
            "residents": {str(lvl.level): round(lvl.residents, 3) for lvl in result.levels},
            "buildingsRequired": required_buildings(result),
            "imports": {str(p): round(t, 4) for p, t in result.imports.items() if t > 1e-9},
        }
    return {"islands": out}


def required_buildings(result: Any) -> Json:
    """Buildings per factory type (unrounded): the producers' and the fixed buildings of other types."""
    out: dict[str, float] = {}
    for line in result.lines.values():
        if line.factory is not None and line.buildings > 1e-9 and not line.imported:
            out[str(line.factory.guid)] = out.get(str(line.factory.guid), 0.0) + line.buildings
        for entry in line.fixed:
            out[str(entry.factory.guid)] = out.get(str(entry.factory.guid), 0.0) + entry.buildings
    return {k: round(v, 4) for k, v in out.items()}


def compare_computed(file_values: Json, plan: Plan, data: GameData, report: ExchangeReport, language: str = "english") -> None:
    """The file's computed values against the planner's own for the imported plan; differences above the tolerance go
    into the report, the import goes on (R17, AE5)."""
    # the schema's shape {"islands": {id: ...}}; planner 1.1.0 wrote the island map directly
    file_values = _dict(file_values.get("islands")) if "islands" in file_values else file_values
    if not file_values:
        return
    ids = {str(_dict(i.ext.get("planner")).get("exchangeId") or i.id): i for i in plan.islands}
    own = computed(plan, data, {i.id: key for key, i in ids.items()})["islands"]
    for key, values in file_values.items():
        island = ids.get(key)
        if island is None or not isinstance(values, dict):
            continue
        mine = own.get(key) or {}
        for kind in ("residents", "buildingsRequired", "imports"):
            theirs = _dict(values.get(kind)) or (_dict(values.get("buildings")) if kind == "buildingsRequired" else {})
            ours = _dict(mine.get(kind))
            for guid in sorted(set(theirs) | set(ours)):
                a, b = as_float(theirs.get(guid)) or 0.0, as_float(ours.get(guid)) or 0.0
                if abs(a - b) > max(TOLERANCE * max(abs(a), abs(b)), 0.1):
                    name = GameData.loca(data.asset(as_int(guid)), language, guid)
                    report.add(
                        "differences",
                        "computed",
                        island=island.name,
                        kind=kind.removesuffix("Required"),
                        name=name,
                        file=round(a, 2),
                        planner=round(b, 2),
                    )
