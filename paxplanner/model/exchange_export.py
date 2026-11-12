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
from paxplanner.model.game_island import link_mode, reference
from paxplanner.model.gamedata import DLCS, GameData
from paxplanner.model.project import GOVERNOR_PREFIX, PLAN_VERSION, FactorySettings, IslandPlan, ItemSlot, Plan

TOLERANCE = 0.01  # computed values differ when by more than 1 % or 0.1 units, whichever is larger


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _slot(slot: ItemSlot) -> Json:
    return {"item": slot.item, "boosted": slot.boosted}


def _set(record: Json, key: str, value: Any) -> None:
    """Write a modelled value; an empty one removes the key."""
    if value is None or value == {} or value == []:
        record.pop(key, None)
    else:
        record[key] = value


class Exporter:
    def __init__(self, plan: Plan, data: GameData, owned_dlcs: list[int] | None = None, language: str = "english"):
        self.plan = plan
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
        self.governor_residual: list[str] = []  # "<island>|<product>|<governor>": a governor covering the rest
        self.engine = Engine(data, plan, round_buildings=False)
        self.results = self.engine.solve()
        self.difficulty_defaults: dict[str, str] = {}  # file key -> choice written only because the plan uses the default
        # "<island>|<product>|<supplier>" -> the planner's cap and the delivered amount written as the file's minimum
        self.supplier_caps: dict[str, dict[str, float]] = {}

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

    def planner_ext(self, doc: Json) -> None:
        plan = self.plan
        ext = _dict(doc.get("ext"))
        own = _dict(ext.get(EXT_ID))
        own["planVersion"] = PLAN_VERSION
        own["shipTemplates"] = [{"id": t.id, "name": t.name, "boosted": t.boosted} for t in plan.ship_templates]
        own["governorNames"] = {str(g): s.name for g, s in plan.governor_sources.items() if s.name}
        own["map"] = {"detour": plan.map.detour}
        own["liveLinks"] = {self.ids[i.id]: link_mode(i) for i in plan.islands if link_mode(i)}
        own["governorResidual"] = self.governor_residual
        own["difficultyDefaults"] = self.difficulty_defaults
        own["supplierCaps"] = self.supplier_caps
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
        _set(record, "extraDemand", {str(p): t for p, t in island.extra_demand.items()})
        harbour = {**_dict(record.get("harbour")), "warehouse": island.harbour, "spots": island.piers}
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
            if k not in ("materialsExisting", "factoryShares", "pinnedProducers", "grantedEffects", "inactiveAreaEffects")
        }
        materials_existing = {
            str(f.guid): island.existing[f.guid]
            for m in island.materials
            if (f := rules.end_factory(m, region)) is not None and f.guid in island.existing
        }
        _set(own, "materialsExisting", materials_existing)
        _set(own, "factoryShares", {str(f): dict(s.shares) for f, s in island.factories.items() if s.shares})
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
                and asdict(island.factories.get(f) or FactorySettings()) != imported.get(str(f), asdict(FactorySettings()))
            }
            if edited:
                record["appliedEffects"] = [a for a in applied if as_int(_dict(a).get("type")) not in edited]
                for factory in sorted(edited):
                    report.add("approximated", "appliedEdited", island=island.name, factory=self._name(factory))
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
        preserved: dict[tuple[str, int | None], Json] = {}
        for entry in trade.get("imports") or []:
            if isinstance(entry, dict):
                preserved[(str(entry.get("island")), as_int(entry.get("product")))] = entry
        imports: list[Json] = []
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
                flagged = False
                for supplier, amount in sorted(suppliers.items(), key=lambda kv: kv[1] < 0):
                    if supplier.startswith(GOVERNOR_PREFIX):
                        item: Json = {"governor": int(supplier[len(GOVERNOR_PREFIX) :])}
                        key = supplier
                    else:
                        key = self.ids.get(supplier, supplier)
                        item = {"island": key}
                    previous = old_suppliers.get(key, {}) if same_set else {}
                    for kept in ("share", "amount"):
                        if kept in previous:
                            item[kept] = previous[kept]  # a share or an entered minimum of the file
                    if amount < 0 and supplier.startswith(GOVERNOR_PREFIX):
                        # a governor is never the default supplier (R54); the planner keeps its "everything" itself
                        self.governor_residual.append(f"{receiver}|{product}|{supplier[len(GOVERNOR_PREFIX) :]}")
                    elif amount < 0 and not flagged:
                        item["default"] = True
                        flagged = True
                    elif amount > 0:
                        # the planner's amount is a cap, the format's a minimum: write what the supplier delivers (the
                        # cap or less, trimmed to the demand) and keep the cap for the planner
                        delivered = self.delivered(island, product, supplier)
                        written = amount
                        if delivered < amount - 1e-9:
                            written = round(delivered, 6)
                            self.supplier_caps[f"{receiver}|{product}|{key}"] = {"cap": amount, "written": written}
                        if written > 0:
                            item["amount"] = written  # an amount of 0 is no minimum and is not written (CP3)
                        else:
                            item.pop("amount", None)
                    entry["suppliers"].append(item)
                imports.append(entry)
        for key, entry in preserved.items():
            if f"{key[0]}|{key[1]}" not in mapped:
                imports.append(entry)  # not modelled by the planner (local production, two defaults, ...): as it was
        _set(trade, "imports", imports)
        harbours = {as_int(_dict(h).get("governor")): h for h in trade.get("governorHarbours") or [] if isinstance(h, dict)}
        written: list[Json] = []
        for governor, source in self.plan.governor_sources.items():
            entry = {**_dict(harbours.pop(governor, {})), "governor": governor, "session": source.session}
            region = rules.region(source.session)
            _set(entry, "region", (self.data.region_by_id.get(region or "") or {}).get("guid"))
            # goods as the schema's list; unknown keys of a good the file had stay with it
            before = {as_int(_dict(g).get("product")): _dict(g) for g in entry.get("goods") or [] if isinstance(entry.get("goods"), list)}
            entry["goods"] = [{**before.get(p, {}), "product": p, "rate": r} for p, r in source.goods.items()]
            entry.pop("limits", None)  # planner 1.1.0
            _set(entry, "stockLimits", {str(p): r for p, r in source.limits.items() if r is not None})
            # the map slot and the goods without a limit are planner data (position is a coordinate in the schema)
            position = {k: v for k, v in _dict(entry.get("position")).items() if k != "slot"}
            _set(entry, "position", position if "x" in position and "z" in position else None)
            ext = _dict(entry.get("ext"))
            own = {k: v for k, v in _dict(ext.get(EXT_ID)).items() if k not in ("slot", "unlimited")}
            _set(own, "slot", source.map_slot)
            _set(own, "unlimited", [p for p, r in source.limits.items() if r is None])
            _set(ext, EXT_ID, own)
            _set(entry, "ext", ext)
            written.append(entry)
        _set(trade, "governorHarbours", written)
        _set(doc, "trade", trade)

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
    plan: Plan, data: GameData, owned_dlcs: list[int] | None = None, language: str = "english"
) -> tuple[Json, ExchangeReport]:
    """The exchange document of a plan and the report of what was approximated on the way."""
    return Exporter(plan, data, owned_dlcs, language).run()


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
            "buildingsRequired": {
                str(line.factory.guid): round(line.buildings, 4)
                for line in result.lines.values()
                if line.factory is not None and line.buildings > 1e-9
            },
            "imports": {str(p): round(t, 4) for p, t in result.imports.items() if t > 1e-9},
        }
    return {"islands": out}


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
