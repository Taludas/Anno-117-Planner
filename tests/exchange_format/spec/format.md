# Anno 117 exchange format, version 1.0

The wire contract consists of this specification and the schema.
The machine-readable contract is
`schema/anno117-exchange.schema.json` (JSON Schema draft 2020-12); the examples are in `fixtures/`.
`R<n>` and `AE<n>` refer to the [requirements document](../docs/spec/exchange-format-requirements.md).

## Principles

- A file is a JSON object. Required keys: `format` (the string `anno117-exchange`), `formatVersion`
  (`"<major>.<minor>"`), `generator.name`, and `islands[].id`. Other top-level areas are optional (R18);
  when present, their records must satisfy the schema, including required nested keys.
- A missing optional key states nothing (absence means unknown). Two exceptions: `disabledNeeds` (a need not listed is on)
  and `fullyUtilize` of construction-material factories and module buildings (absent means on), R43 and R50.
- Readers ignore unknown keys, unknown generators and newer minor versions, keep what they do not understand
  and write it back (R13, R19). The schema defines no closed list of regions, building kinds, effect kinds, source kinds or
  DLC names. Record objects accept additional keys. Typed maps constrain their entries: GUID-keyed maps use decimal
  GUID strings and the value type specified by the schema.
- A reader rejects a file whose major version is higher than it supports, and a file without the marker, and leaves its
  own state unchanged (R4).
- Identifiers are game GUIDs (integers). Island ids are opaque strings, unique in the file.
- Inputs are inputs, measurements are measurements: `computed`, `history`, `live` and `trade.visits` are informational and
  never turn into plan inputs.

## Placements

- **core**: required keys (`format`, `formatVersion`, `generator.name`, `islands[].id`).
- **core-optional**: defined by the format; any tool may produce or consume them without a format change.
- **extension**: `ext.<generator>` at document, island and route-station scope (and per item record). `<generator>` is the
  extension id a tool chooses, independent of `generator.name`. A tool reads and writes only its own id and preserves the others (R11).

Moving a field from extension to core-optional to core (R12): a minor revision defines the field in core-optional and
names the `ext` location writers used before. A reader of the newer revision reads the core location first; when it is absent
it falls back to the `ext.<generator>` location it knows, and writes the core location on export. The old `ext` content
stays untouched for tools that still read it. A field becomes core (required) only in a major revision, because a new required
key makes older files invalid.

## Catalog: document scope

| Key | Meaning | Placement |
|---|---|---|
| `format`, `formatVersion` | Marker and revision | core, required |
| `generator.name`, `.version` | Writing tool and its version | core, required name |
| `source` | `kind` (savegame, tool, manual; open), `file`, `savegameFormatVersion`, `gameVersion`, `saveTime` | core-optional |
| `name` | Plan name | core-optional |
| `settings.dlcs` | Owned DLC numbers: 1 Prophecies of Ash (calculator key `DLC01_Prophecies_of_Ash`, GUID 67902), 2 The Hippodrome (`DLC02_The_Hippodrome`, 67903), 3 Dawn of the Delta (`DLC03_Dawn_of_Delta`, 67904). A number not in the list is kept. A DLC absent from the list is not owned; absent `settings.dlcs` states nothing | core-optional |
| `settings.difficulty`, `.volcano`, `.seasons`, `.map` | Difficulty options (`needConsumption` option id), eruption cycle, Nile season assumptions, map (see Maps). Absent difficulty means the reader's default; writers state the options they compute with | core-optional |
| `fleet.effects`, `fleet.ships` | Effects on all ships that a plan cannot derive; ship configurations | core-optional |
| `effects.global` | Effect GUID -> scale, empire-wide. It does not repeat the effects of discoveries listed in `research` (see Effects and discoveries) | core-optional |
| `effects.bySession` | Session GUID -> effect GUID -> scale (Nile flood, obsidian gathering, volcano effects) | core-optional |
| `research.researched`, `.counts`, `.queue`, `.knowledgePerMinute` | Researched discoveries, repeat counts per GUID, planned order, research speed | core-optional |
| `research.basis` | `"researched"` (what the player has done) or `"applied"` (what the calculator applies, R44); absent means researched; other values are kept | core-optional |
| `dominantPatron` | Empire-wide dominant patron GUID | core-optional |
| `trade.routes[]` | Route configuration (see Trade) | core-optional |
| `trade.imports[]` | Derived good flow (see Trade) | core-optional |
| `trade.governorHarbours[]` | Governor harbour: `governor`, `region` (region asset GUID, Latium 3225), `session` (session GUID), `position`, `goods[]` `{product, rate}`, `stockLimits` | core-optional |
| `trade.visits[]` | Recorded visits: `route`, `island`, `trader`, `time`, `clock`, `shipType`, `goods` (product -> net amount, zero nets absent) | core-optional, informational |
| `history[]` | Series: `island`, `product`, `kind` (storage, production, consumption; open), `clock` (game or wall), `unit`, `start` + `step` + `values[]`, or `points[]` of `{t, v}` | core-optional, informational |
| `live` | Latest values: `clock`, `timestamp`, `unit`, `islands` (island id -> product GUID -> `generation`, `consumption`, `delta`, `idealGeneration`, `idealConsumption`, `buildings`, `productivity`, `storage`) | core-optional, informational |
| `account.items[]` | Item records in the account storage (see Item locations) | core-optional |
| `account.transferItems[]` | Item GUIDs of the account transfer list | core-optional |
| `account.racers[]`, `account.race` | Hippodrome racers `{item, appearance, trainings: {attribute id: level}}`; `{wins, losses}` | core-optional |
| `unlocatedItems[]` | Item records the save lists but places nowhere | core-optional, informational |
| `computed` | `computed.islands.<island id>` with `residents` (level -> number), `buildingsRequired` (factory GUID -> unrounded number), `imports` (product -> t/min), written at export time. A difference counts when it exceeds 1 % of the value or 0.1 units, whichever is larger (R17) | core-optional, informational |
| `ext.<generator>` | Private data | extension |

## Catalog: island scope (`islands[]`)

| Key | Meaning | Placement |
|---|---|---|
| `id` | Opaque id, unique in the file | core, required |
| `name` | Display text; never identity. A reader shows the id when there is none | core-optional |
| `session` | Region/session GUID. Any value is valid | core-optional |
| `gameIsland` | `{sessionGuid, islandId, areaIndex, areaKey, name?}`; the preferred match key between files (R21) | core-optional |
| `islandFile`, `islandSize` | Map file stem and size word | core-optional |
| `fertilities`, `fertilitiesComplete` | Fertility/deposit GUID -> boolean (present or missing); with `fertilitiesComplete: true` an absent fertility is missing, otherwise unknown (R23) | core-optional |
| `patron`, `devotion` | Patron GUID, devotion as entered | core-optional |
| `buildings` | Building GUID -> `{built, planned, fullyUtilize}`; residences included. Primary input (R24) | core-optional |
| `residencesByLevel` | Population level GUID -> residence count; derivable. When `buildings` has the per-building count it wins and the reader reports the difference; a reader that models per-building counts maps a per-level count to the level's single residence building when no per-building count exists | core-optional |
| `population` | Population level GUID -> resident count (informational) | core-optional |
| `disabledNeeds` | Population level GUID -> list of disabled need GUIDs; an object (empty when none) for every writer that models needs; unlisted needs are on (R43) | core-optional |
| `needNotes` | Level GUID -> need GUID -> text | core-optional |
| `products` | Product GUID -> `{producer: factory GUID or "none", notes}`. A writer states `producer` when its choice differs from the fallback: without it the producer is the factory type with the most buildings of the good on the island (lower GUID on a tie), and the reader's default when none is built | core-optional |
| `factories` | Factory GUID -> `items[]` `{item, boosted}` (off = not listed), `effects[]` (per-target effects switched on), `aqueduct`, `modules` (module GUID -> boolean, type level), `manualProductivity` | core-optional |
| `itemHolders[]`, `itemStorage[]` | See Item locations | core-optional |
| `moduleAttachments[]` | `{building, instance, module, moduleInstance}`: owner building GUID, owner object id, module GUID, module object id (R55). Object ids are integers or strings | core-optional |
| `effects` | Island effect GUID -> scale | core-optional |
| `appliedEffects[]` | Range effects per building type `{type, effect, source, share, applied, method, scale}` (R26) | core-optional |
| `rangeBuffs` | Building type GUID -> range bonus in percent | core-optional |
| `residenceItems[]`, `islandItems[]` | `{item, boosted}` lists | core-optional |
| `villaCoverage` | Percent coverage: `default?`, `byLevel?` (level GUID -> percent), `byResidence?` (residence building GUID -> percent) | core-optional |
| `residenceEffects` | Population level GUID -> effect GUID -> percent of the level's residences in range; unlisted effects are not in range | core-optional |
| `publicCoverages` | Population level GUID -> public building GUID -> percent of the level's residences in range | core-optional |
| `publicCoverage` | Percent of residences in range of a public building that `publicCoverages` does not list | core-optional |
| `notes` | Residence building GUID -> text | core-optional |
| `harbour` | `{warehouse, tradingSpots, item}` | core-optional |
| `position` | The island's place on its map (see Maps) | core-optional |
| `materials`, `romanization`, `wonders` | Planner-side island inputs | core-optional |
| `extraDemand` | Product GUID -> nonnegative finite demand in t/min without a consumer or trade route; zero means no extra demand | core-optional |
| `minimumStock` | Product GUID -> minimum stock level in tons, an island attribute per good shared by all routes (R34); semantics below | core-optional |
| `layout` | Reserved for building positions, rotations, roads and fields (R31) | reserved |
| `ext.<generator>` | Private island data | extension |

`factories[guid].manualProductivity` adds signed percentage points to the productivity-upgrade sum for that factory type on the island. It does not replace patron bonuses. An omitted value defaults to 0; a writer may omit zero.

`extraDemand` is island/product data, independent of route endpoints and route amounts. A writer may omit zero values. Readers preserve unknown products and unmodeled leaves through their normal preservation mechanism.

All coverage values are 0 to 100. `villaCoverage` is looked up in the order `byResidence`, `byLevel`, `default`.

## Effects and discoveries

- **Scale.** An effect's scale multiplies its buff values: 0 is off, 1 applies them once, n applies them n times or
  stands for level n. Coverage is not part of the scale; it has its own keys. A reader that models an effect only as
  on or off treats a scale above 0 as on and reports a value other than 1.
- **Discoveries.** `effects.global` does not repeat the effects of a discovery listed in `research.researched` (repeat
  count in `research.counts`), whatever `research.basis` says. A reader derives those scales from `research` and ignores
  a repeated entry. A writer whose value for such an effect differs from the one `research` implies leaves the discovery
  out of `researched` and states its effects.
- **Wonders.** A writer states the wonder effects in `effects.global` when the devotion to their patron, summed over
  all islands, reaches the threshold of 4000. A reader may derive them from devotion and reports a mismatch.
- **Area effects.** A writer that lists an area effect in `factories[f].effects` also states the effect that grants it
  in `islands[].effects`. A reader may drop a factory effect without its granting effect and reports it.
- **Blocked buffs.** Effect keys state what is switched on, including an effect whose buffs another one blocks on the same
  target (a larger granary over a smaller one). A reader derives the blocking from its game data; a writer does not
  remove or zero the blocked entry.

**`minimumStock` semantics.** The level limits only what a route loads at that island. The island's own consumers and production buildings ignore it and use the stock down to zero. A route loads a good at the island only as long as storage stays at or above the level; a stop that only unloads the good is not limited by its own island's level. The stock above a level is one pool shared by all routes that load the good there, so a route that finds the pool already taken by another route loads, and therefore unloads at its destinations, less than configured. At a relay stop that unloads and loads the same good the effect shows in the net visit amount: with a level of 50 t, 40 t in storage, an unload slot of 100 t and a load slot of 100 t, the ship unloads 100 t, loads 90 t (storage 140 t down to 50 t) and the visit records a net of +10 t. After such a visit storage equals the level; the level becomes a supply risk only when consumption before the next visit exceeds it. A level is stored once per island and good and is never a property of a route station. Consumers must not read a recorded net visit amount as the configured unload amount.

Each history series requires `clock`, `unit`, and either `start`, `step`, `values` or timestamped `points`.
A savegame writer may omit a `kind: storage` history series when every recorded value is zero. This is lossy: an
omitted series remains unknown under the general absence rule; readers must not infer historical zero from its absence.
Other tools preserve a provided series unchanged. A live snapshot requires `clock`, `unit` and `timestamp` (R28), and
keeps `storage: 0` when zero is the known latest value.

## Validation and fixture scope

`fixtures/MANIFEST.json` distinguishes envelope rejection, schema errors and semantic defects. Island-id and
item-instance uniqueness are semantic checks outside JSON Schema. Duplicate item instances are writer defects;
reader recovery preserves the records and reports the defect, as specified in `conversion-rules.md`.
Two kinds of reader conform. A strict reader rejects every invalid fixture in the class the manifest names. A tolerant
reader checks the format semantically and may accept an invalid fixture whose manifest entry states
`"tolerantReader": "accept"`; it rejects the others. The mark does not make a file valid: writers conform to the schema.
Schema validation proves structure, not consumer behavior. The fixture runner checks validity and manifest coverage;
the pytest suite also checks rename/deletion pairs. Consumer suites must check passthrough, conversion and derived
results. Trade derivation fixtures show the results of the source-to-sink derivation.

## Area key layout

`areaKey = (areaIndex << 13) | (islandId << 6) | regionCode`

`regionCode` occupies the low 6 bits (1 Latium, 3 Albion, 4 Aegyptus), `islandId` the next 7 bits (bits 6 to 12), `areaIndex`
the bits from 13 up. Example: area index 1, island id 5, Latium: `8192 + 320 + 1 = 8513`. A reader compares games by the
triple `{sessionGuid, islandId, areaIndex}`; `areaKey` is derived and redundant. A region code other than 1, 3 and 4 is valid
(later game versions).

## Maps

The savegame, the game's assets and its map template files are the sources of map data. Every key is optional.

| Key | Meaning | Source |
|---|---|---|
| `islands[].position.mapFile` | Map template file of the island's session | savegame (`GameSessionManager/MapTemplate`, `Filename`); `TemplateFilename` or `EnlargedTemplateFilename` of a `MapTemplate` asset |
| `islands[].position.mapAsset` | GUID of that `MapTemplate` asset (35677 campaign Latium, 38598 campaign Albion) | assets |
| `islands[].position.element` | 1-based index of the island in the template's element list | savegame |
| `islands[].position.x`, `.z` | Coordinates of the element | savegame, template file |
| `islands[].position.slot` | Planner slot key (see Slot keys) | template file, Anno 117 Seed Finder |
| `settings.map.template` | Planner map name (see Map names); other values are kept | planner, after the game's map types |
| `settings.map.size` | `Small`, `Medium` or `Large`; no meaning for `Campaign`. The asset key `IslandSize` takes the same values | planner |
| `settings.map.expansions` | Expansions of the map. `dlc01` is Prophecies of Ash (DLC 67902), which enlarges the Latium map and adds the continental island Cinis | planner; asset keys `EnlargeDLC`, `EnlargedTemplateFilename` |

A writer states what it knows. A reader that knows both the game keys and a planner name takes the game keys. A reader
compares map files by their file name without extension.

### Template files

The `MapTemplate` assets name the template files:

| Maps | Files |
|---|---|
| Campaign Latium, Albion | `data/base/provinces/{roman,celtic}/templates/campaign/...` |
| Campaign Latium with Prophecies of Ash | `data/dlc01/provinces/roman/templates/campaign/roman_province_campaign_01_dlc01expanded/...` |
| Sandbox Latium, Albion (one per map type and difficulty) | `data/base/provinces/{roman,celtic}/templates/pool/...`, with Prophecies of Ash `data/dlc01/provinces/roman/templates/pool/..._dlc01expanded/...` |
| Aegyptus | `data/dlc03/provinces/egypt/templates/pool/egypt_province_default_01/...` |

### Map names

| `settings.map.template` | Map type asset (`MapTemplateType`) |
|---|---|
| `Archipelago` | 43182 (`MapType Default`) |
| `Atoll` | 43183 (`MapType Donut`) |
| `Rift` | 43184 |
| `Corners` | 89065 |
| `IslandChains` | 90702 (`MapType Chain`) |
| `Campaign` | none: the planner's name for a `MapTemplate` asset with the `Campaign` flag (these have type 43182) |

### Slot keys

| Case | Key |
|---|---|
| Fixed campaign island | Its island file name without the prefix `roman_island_` or `celtic_island_` and without `campaign_`: `roman_island_large_01` is `large_01`, `celtic_island_campaign_player_02` is `player_02` |
| Continental island (Prophecies of Ash) | `Cinis` |
| Random campaign slot | `#0`, `#1`, ... in template order, counted over the islands a player can settle that have no fixed file. The enlarged Latium map appends slots, so the numbers agree with the base map |
| Aegyptus | The part of the island file name after `valley_`, for example `large_01` |
| Sandbox Latium and Albion | The slot index of the Anno 117 Seed Finder map profile as a string (`0`, `1`, ...) |

Reliability when derived from a savegame: fixed campaign islands, Aegyptus islands and Cinis follow from the island file
name. A random campaign island is matched to the nearest slot within 160 map units (planner 1.5.0; measured distances
reach 92). A sandbox save records the pool template file (for example
`.../pool/roman_province_corners_01_easy/roman_province_corners_01_easy.a7tinfo`), whose asset gives map type and
`IslandSize`. In one sandbox save (`Corners`, `Large`) the nearest slot of the Seed Finder profile is distinct for all
16 settled islands of Latium and of Albion, with a median distance of 45 and 29 map units and a maximum of 124 and 138,
measured from the element position plus half the island size (small 96, medium 128, large 160, extra large 192). Planner
1.5.0 derives no slot for sandbox maps of Latium and Albion.

## Coordinate system

Positions are in game tile units: `{x, z}` on the ground plane, optional `height`. `rotation` is in radians and an absent
rotation means 0. A writer states a position only when it knows it.

## Item locations (R25, R56)

An item record is `{item: GUID, instance?, slot?, count?, boosted?, boostConditionMet?, mythicEffect?: effect GUID, ext?}`,
each field only when the writer knows it. A record without `instance` stands for `count` (default 1) items of that GUID.
The place of a record is its location in the file; an instance appears in exactly one place and its id is unique in the
file. An `instance` is an integer or a string, because game ids can exceed 2^53; the same holds for the `instance`
of a holder. The same item GUID may appear in any number of records. Fields of the save that no key names (`EffectID`, `QuestID`)
go to the record's `ext.<generator>`.

| Place in the save | Key |
|---|---|
| Socket container of a building (officium, villa, hippodrome, military camp) | `islands[].itemHolders[].items`; the holder carries `guid`, `instance`, `position`, `rotation`, `enabledSockets`; a camp with free sockets is a holder with no items |
| Socket container of a ship | `itemHolders[]` with `kind: "ship"`, `route` (route id), `items` (captain and equipped items) |
| Item slots (stack kind 2) of a ship | `itemHolders[].carried` |
| `AreaItemManager/AreaSlotContainer` | `islands[].itemStorage`; one stack can hold several instances of one GUID, which share a `slot`; a `count` record stands for a stack without instance ids |
| `MetaItemTransfer/GlobalItemContainer` | `account.items` |
| `MetaItemTransfer/MetaItems` | `account.transferItems` (GUIDs only) |
| `MythicEffectsVector` | `mythicEffect` on the socketed item |
| `MetaParticipant/ItemRacerAttributes` | `account.racers`, `account.race` |
| An item no container or socket references | `unlocatedItems` |

Items of other participants, trader offers and quest rewards are not the player's items and are not recorded.
`UniqueItemExists` is derivable and has no key. Uniqueness of `instance` is checked outside the JSON Schema (class
`semantic` in `fixtures/MANIFEST.json`). Possession is not application: item records say where an item is, the
`factories[].items` choice says what a plan applies. A reader never derives one from the other.

## Trade

`trade.routes[]`: `id`, `name`, `manual` (true when the savegame's route entry carries `ManuallySaved`), `stations[]` in circuit order (the file order is the order), `ships[]`
`{type, slots, count, modules}`. A station has `island` (absent on a non-player area), `slots[]`
`{product, mode: load|unload, slot, amount, ghost?}` (a stop that does both has slots of both modes; `amount` is a
stored quantity, never assumed to be a full slot; `ghost` true marks ghost cargo, see Trade derivation) and `ext`.

`trade.imports[]`: `{island, product, amount?, basis?, suppliers[]}`. `basis` is planned, measured or entered. A supplier is
`{island}` or `{governor}` with `share?`, `amount?` (a minimum the user entered, t/min), `maximum?` (the most the
supplier ships, t/min), `mode?` (`surplus`: the supplier gives up to what it produces beyond its other uses and
carries no minimum; other values are kept) and `default?` (the residual supplier of R54, island or governor). A writer
never states a quantity it computed as `amount`: a capped supplier carries `maximum`, and `amount` only for a minimum
the user entered. When `routes`, `imports` and `visits` disagree, `imports` is the plan input; `routes` is configuration
and a reader may derive imports from it only when `imports` is absent; `visits` never override either (R49). A writer that
writes `routes` also writes `imports` for every flow it derives.

The order of `suppliers[]` is the order of supply where the writer knows one. It is information: the residual supplier
follows R54, and a reader may ignore the order.

### Residual supplier (R54)

For a receiving island and product: the supplier flagged `default` is the residual supplier; with no flag and at least
one `share`, the island supplier with the largest share (ties: lexically smallest island id); with neither there is none.
More than one flagged default is ambiguous: the reader reports it and keeps the source data. Other suppliers are ordinary
routes with their entered `amount` (zero when none was entered).

### Governor harbours

A governor may have several `governorHarbours[]` entries, one per island, each with its `gameIsland` reference and
rates. A supplier `{governor}` names the governor, whose rate for a good is the sum over its entries.

### Trade derivation (R37, R51)

How suppliers follow from route data is the writer's choice; readers take `imports` as given. A derived result is an
estimate (`basis` planned or measured). Readers that model imports take the supplier set from the entry and compute
amounts from their own demand and local supply (demand minus the output of fully utilized local production); they
never take an amount from a share.

Every derivation follows three rules: a route without ships (`ships` empty or all counts 0) moves no goods and gets no
entry, the suppliers one route gives for one good contain no cycle, and ghost cargo gets no supply from the route.

**Ghost cargo.** Players put a good on a route only to send the ship to a certain pier; the good never moves. A good is
ghost cargo on a route when one of its slots on the route has `ghost: true`, or when all of the following hold:

1. A station of the route loads it.
2. Every station that loads it is an island of the file that builds no factory of the good (no `buildings[]` entry with
   `built` above 0 for a factory type with the good as an output) and at which no route of the file unloads it.
3. The recorded visits of the route name a net amount of another good and none of this one.

The third condition keeps goods an island holds without building a factory for them (bought, an item's extra output, a
quest). Without recorded movement on the route the conditions do not hold. A writer that detects ghost cargo sets
`ghost: true` on every slot of the good on that route and otherwise writes the route as the game has it.

Two derivations are in use.

**Hop chain.** A stop that loads and unloads a good is a hop: it keeps what it needs above its minimum stock and
passes the rest on, so it supplies the stops after it. A hop whose recorded visits show that it gives more than it
gets is a source. Walking the circuit once, starting at the first source in file order, hops pass goods
forward only: a supplier entry from a hop to a stop that comes earlier in this walk is not written. A good with hops
and no source has no flow.

**Source to sink.** Hops supply nothing:

1. Per product, a station is a source when it has a load slot of the product and no unload slot of it on the route; a
   station with an unload slot of the product is a sink. A station that loads and unloads the same product is a hop:
   here it is a sink and never a supplier. When the recorded visits of a hop name no net amount of the product
   (zero nets are absent), the hop gets no entry. A station without island id (non-player area) is dropped
   as sink and as source; a route with only such stations has no flow.
2. Every unload slot of a sink is served by every source of the product on the route, except a source on the sink's own
   island. The sources that load the same slot index serve the slot; when none does, all sources of the product serve it.
   A source visited at several stops is one supplier. With no source for the product, the slot is unserved and no entry exists.
   A sink visited twice in one lap is evaluated per visit. The order in which a ship fills its slots after an unload is not
   in the file and does not enter the derivation.
3. The weight of a (sink, supplier) pair is the sum, over the unload slots it serves, of the slot amount divided by the
   number of sources serving that slot, multiplied by the ship count of
   the route (the stand-in for visits per time, which the file does not carry). Across all routes and visits that serve the
   same island and product, the share of a supplier is its weight divided by the sum of weights. One entry per island and product.
4. Roles that cannot be read from slot modes (every stop of a route both loads and unloads a good) come from the signs of the
   recorded net amounts: a station with a positive net of the product is a sink, a station with a negative net is a source.
Tool-specific supplier mappings are in [conversion-rules.md](conversion-rules.md). Measured errors and their
workload belong to [the trade analysis](https://github.com/anno-mods/anno-117-savegame-exchange-format/blob/evidence/docs/analysis/derived-trade-flow-accuracy/analysis.md); they measure
neither derivation.

The cases of R35 are `fixtures/valid/trade-*.json`; each holds routes and source-to-sink `trade.imports` outputs:
point to point, distribution circuit with relays (AE13), relay net zero, manual one-slot route, distribution across
sessions, multi-source collection, non-player station, same sink twice, loaded never unloaded, bidirectional circuit,
shared supply, no ships, ghost cargo.

## Construction materials (R50)

The end factory of a construction material is the factory whose `built` count with `fullyUtilize` on is the material's
count. The Sawmill (Timber) has one GUID per region: 3089 Latium, 5945 Albion, 152803 Aegyptus. The full list of the 13
materials and their end factories per region is part of the `materials` convention of the planner and the calculator's
`associatedRegions` data. An absent `fullyUtilize` on a construction-material factory or a module building means on;
writers state it explicitly. Example (AE21): Cinis, 4 sawmills (3089), each 2 t/min from a 30 s cycle, require 8 t/min of
Wood (2077) (`fixtures/valid/cinis-sawmill.json`).

## Versions

`formatVersion` is `major.minor`. Minor revisions only add optional keys and may extend value sets that the schema leaves open. A major revision may change meaning. This document describes 1.0.
