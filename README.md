# Anno 117 Planner

![Thumbnail](thumbnail.jpg)

*[Deutsche Version](README_de.md)*

A desktop planner for **Anno 117: Pax Romana**, including *Prophecies of Ash*, *The Hippodrome* and *Dawn of the Delta*. It runs on Windows and Linux and comes in all 12 languages of the game.

You describe your empire in numbers first: islands, residences, items, discoveries, patrons. The app works out every production chain, building count, attribute, trade route and maintenance costs that follows from it. It can also compare that plan with your running savegame.

| Tab | What it is for | Changes your plan? |
|---|---|---|
| **Statistics** | The production of your savegame, live while you play. | No |
| **Calculator** | Your plan: islands, residences, chains, imports, trade routes, maintenance costs. | This *is* your plan |
| **Workshop** | Tools to test ideas: chains, item setups, tile efficiency, traders, ships, research. | Only Trade and the Research planner can |
| **Wiki** | Reference built from the game files: status, deities, items, fertilities, islands, achievements, Hall of Fame, quests, seasons, festivals, rivals, emperors. | No |

Nearly all data comes straight from the game files, extracted with the [Asset Extractor](https://github.com/anno-mods/asset-extractor). What the files don't hold is transcribed from the game or estimated. Everything of that kind is listed in [Estimates and unknowns](#estimates-and-unknowns).

---

## Contents

1. [Installation](#installation)
2. [Your first plan in five minutes](#your-first-plan-in-five-minutes)
3. [How the parts work together](#how-the-parts-work-together)
4. [The main window](#the-main-window)
5. [Game settings](#game-settings)
6. [Savegame import](#savegame-import)
7. [Exchange files](#exchange-files)
8. [Statistics](#statistics)
9. [Calculator](#calculator)
10. [Trade routes](#trade-routes)
11. [Workshop](#workshop)
12. [Wiki](#wiki)
13. [Estimates and unknowns](#estimates-and-unknowns)
14. [Limitations](#limitations)
15. [For developers](#for-developers)
16. [Credits](#credits)

---

## Installation

1. Unpack the release archive into any folder.
2. Start `Anno117Planner.exe` (Windows) or `Anno117Planner` (Linux).

There is nothing to install, and the game doesn't need to run, except for the live statistics.

Your plan and settings are saved automatically when you close the app:

* Windows: `%APPDATA%\Anno117Planner`
* Linux: `~/.config/Anno117Planner`

**Updates:** at start the planner asks GitHub for a newer release (switch it off with **☰ → Check for updates at start**). A newer one shows an **Update** button at the top: it shows what changed and downloads the archive into your Downloads folder. Close the planner and unpack it into a new folder or over the old one; your plans and settings stay where they are. **☰ → Check for updates…** asks at any time. Nothing but the request for the latest release is sent.

---

## Your first plan in five minutes

1. Open **Settings** (top right). Pick your difficulty preset and untick any DLC you don't own (this needs a restart).
2. In the **Calculator**, click **+ Add island**. Name it, choose its region, and tick the fertilities and deposits it has.
3. Enter the number of residences on the tile of each resident tier. Residents, workforce, attributes, city status, income and needed buildings appear at once.
4. Open the **Production buildings** view. For each good you can now choose its source, and click a **Productivity** button to add items.
5. Mark what you've researched in **Workshop → Research planner**, then set your patron under **Island effects**. Every number recalculates.

---

## How the parts work together

**The plan** is the centre: the islands and everything set on them, the game settings, discoveries, ship templates and sent trades. These inputs change it:

| You change this | ...and this follows |
|---|---|
| **Settings**: difficulty, discoveries, dominant patron, volcano, seasons | Every calculation in the Calculator. The Workshop tools and Wiki pages that use your plan's values follow too. |
| **Research planner**: mark discoveries as researched | The same discovery list as in Settings, so the Calculator, ship values and range bonuses change. |
| **Trade** page: game settings on that page | They *are* the plan's difficulty settings, so the Calculator changes too. |
| **Trade** page: **Send to the calculator** | The goods cover demand on those islands. Buildings, inputs and imports shrink, and the price comes off the balance. |
| **Calculator**: import from another island | The supplier produces more, and a route appears under **Trade routes**. |
| **Calculator**: residents and their needs | **Research planner** can take its knowledge per minute from this. |
| **Statistics**: **Send to calculator** | Adds the **In game (pipe)** view to the Calculator. It changes no calculation. |
| **Building sandbox**: mark a favourite setup | **Production chains** and **Tiles per product** can calculate with it. It never reaches the Calculator. |
| **Wiki → Achievements**: tick as solved | Your fame in **Wiki → Hall of Fame**. |

These change nothing else, by design: the **Building sandbox** (apart from its favourites), the **Fleet sandbox**, ticking rewards in the **Hall of Fame**, and all input fields on Wiki pages (devotion, romanization, attribute value).

Wiki **Festivals** are reference only. To count a festival, tick it under **Island effects → Festivals** in the Calculator.

**What is stored where** matters when you share a plan:

| In the plan file | In the app's settings on your PC |
|---|---|
| Islands, residences, items, imports, buildings built | Language, window layout |
| Difficulty, discoveries, patrons, volcano, seasons | Goods chosen on the Trade page, trader game phases |
| Ship templates, routes, map positions, harbours | Building sandbox and Fleet sandbox |
| Sent passive trades, visit times and governor harbours | Solved achievements, owned Hall of Fame rewards |
| Links between plan islands and game islands | |
| Data of exchange files the planner keeps without using it | |

A plan you pass on still calculates the same, including sent trades. The other person just won't see your sandbox setups or goods choices.

---

## The main window

* **Tabs** run along the top.
* **Language** (top right) switches every text at once. Names of goods, buildings and residents come from the game.
* **Settings** opens the [game settings](#game-settings).
* **☰ menu:** **New plan**, **Open plan…**, **Save plan as…** (a `.json` file, to share or to keep several plans), the [savegame import](#savegame-import), the [exchange files](#exchange-files) and **About** (app version, game data version, export date).

Most values have a tooltip with how they're calculated or where they come from. When a number surprises you, hover it first.

---

## Game settings

These apply to the whole plan.

* **Presets and difficulty:** need consumption, maintenance cost, land taxes, trader restocks, passive trade stock and budgets, trade prices, fertilities and raw materials. Presets match the game's difficulty levels, and each value can also be set alone.
* **Discoveries:** tick what you've researched, with search, **Select all** and **Select none**. Repeatable discoveries also take **Times researched**. The Research planner edits the same list and is usually more comfortable. Only discoveries with an effect on production or residents appear here.
* **Religion:** the **dominant patron** of your empire. Its dominant effect works on every island. **Pyramid Restoration Project finished:** the restored Pyramid gives every island Belief (Aegyptus +1,500, Latium +800, Albion +500, since game 3.0.2), which the devotion to the island's patron rises to; it also fulfils the Pyramid need of the Chanters and Gymnasiarchs on every island in Aegyptus.
* **Volcano (Latium):** include the eruption cycle.
  * **Volcanic Soil level** multiplies the effect.
  * **Calculate with** one phase or the average over the cycle.
  * Phase durations can be matched to your game.
  * It also sets how much of the deposit the eruptions refill.
* **Seasons (Aegyptus):** include the Nile's seasons as an average over the year. The flood changes the output of floodplain buildings.
* **DLCs:** switch off what you don't own. Its goods, buildings, items, discoveries and regions disappear from the whole app after a restart.

---

## Savegame import

Read your game's state from a savegame (`.a8s`) instead of entering it by hand. In the ☰ menu:

* **Import savegame as new plan…** builds a plan from the save and stores it as a new plan file.
* **Merge savegame into this plan…** updates the open plan with what is in the game.

What a savegame brings: your islands with their names, the built buildings with their items, aqueducts, modules and buildings in range, residences, patrons and devotion, fertilities, island size and map position (every island, the governors' and traders' islands too: on a random map the planner tells the map template and island size from the islands' positions and gives each island its slot), harbours and piers, the splendour rank of your Amphitheatres and Hippodromes, the volcano's Volcanic Soil level and its unlocked effects, every producer type you built (the most productive type covers the demand, the others keep their built count as fixed buildings, and where the island also receives the good by route, all of them do and the suppliers bring the rest), the end factories of construction materials as the island's materials, researched discoveries, the dominant patron, the finished Pyramid Restoration Project, switched-off needs, and your trade routes: as suppliers with ship templates, and as they are for the **In game** view of the [trade routes](#6-in-game). A route that loads at a governor's island makes that island a supplier: each island of a governor on its own, with what its own production buildings make (the governor's offer only where none of its islands makes the good). A route loading at a third-party trader's island (Manx, Valeria, …) makes the trader a supplier with what his stock refills, at the trader's prices.

How the routes become suppliers, per good:
* **Order of supply:** an island gets the good from the stops the ship loads at before it, in the order it loads: first those since the last stop that unloaded the good, then the leftovers of those before. Each supplier gives **up to its surplus** (what its built buildings make beyond its own residents' needs and the islands it serves first), the last one covers the rest. So your own residents always come first, and a second producer only steps in when the first has nothing left.
* **Island hopping:** a stop that unloads the good and loads it again keeps what it needs and passes the rest on. The islands after it are supplied through it.
* **Goods a route never ships:** a good put on a route only to send the ship to a certain pier (ghost cargo), or a slot whose loading island never has the good, gives no supply. The savegame records no pier, so the two look the same. The import names such routes when it finishes and marks every slot of such a good on the route with `ghost: true` in the exchange file, as the format defines it. A good counts as ghost cargo when the islands loading it don't make it, no route brings it there, and the route's recorded visits moved other goods but never this one.
* **Governors and traders:** several governor islands or trader islands before the receiver supply in the same order, each up to what it produces or refills. A governor's or trader's island serving several of your islands is shared by them.
* **Exports:** a good your ships unload at a non-player area (a governor's island, a trader's sector project) is demand of the islands that load it, measured from the recorded visits of the route. The Production column shows it as an export.
* **Several goods on one route** each get their own suppliers; several routes to the same island add theirs in route order.

You can change the order and the amounts afterwards with **Import from several islands…**.

**What is in range** is measured from the save, per building type and per tier:

* For production buildings: the share of a type's buildings that each item, radius effect, aqueduct and module reaches (e.g. 62 % of the Oat Farms at the aqueduct). The productivity window shows it under **In range** and lets you change it.
* For residences: the share of each tier's residences in range of each public building, of each building's radius effect (Epicure of Water, shrines, fire stations, …, also the negative ones) and of villas holding items for residences. These go into the tier's coverage and area effects, so the calculated attributes match the game more closely.

**Merging** finds your plan's islands by the game island (after the first merge) or by region and name, and adds islands the plan doesn't have yet. It always takes over the built buildings with their item setups and what is in range, patrons and devotion, fertilities, island size and position, harbours, splendour ranks, the volcano and research. Governor harbours the save's routes use are added if the plan doesn't have them yet, and the save's trade routes replace those of the **In game** view. In **protected mode** (the default) your planned residences, suppliers, export targets and need choices stay as they are. Switch it off in Settings to take the residences from the save too, and the suppliers and export targets of the save's islands as its routes give them, with the ship templates and the ships per island pair: what an earlier save had given that the routes no longer carry is removed, what you set yourself for a good no route carries stays.

**Autosaves:** under **Settings → Savegame import**, tick **Merge new autosaves automatically**, choose your saves folder (`Documents\Anno 117 - Pax Romana\accounts\…`) and an interval. The planner then merges the newest autosave whenever the game has written a new one.

**Tools:** decoding a save needs two free tools of the Anno modding community, RdaConsole and FileDBReader, and the .NET runtime. **The planner does not install .NET for you:** if you don't have it yet, download and run the **.NET Desktop Runtime (x64)** installer from https://dotnet.microsoft.com/download/dotnet (version 6 or newer; .NET 8 or later is recommended; the runtime is enough, you don't need the SDK), then restart the planner. **Settings → Savegame import** shows whether it was found, and its **Get .NET 8** button opens the download page. The first time you import, the planner offers to download the tools from GitHub, or you choose where you keep them; their paths can be changed under **Settings → Savegame import**. A late-game save takes about half a minute. Islands get their names from the game: the ones you gave them, else the game's default names, also those of islands taken over from rivals.

---

## Exchange files

An exchange file carries a plan between tools: this planner, the Anno 117 calculator (anno-117-calculator) and savegame writers. The format is the [Anno 117 savegame exchange format](https://github.com/anno-mods/anno-117-savegame-exchange-format); the planner reads and writes format version 1.0 (release `v1.0.0`) and reads every 1.x file. In the ☰ menu:

* **Import exchange file…** reads a file, names what would be replaced and, once you confirm, replaces the open plan. Your app settings (language, DLCs, sandbox) stay.
* **Export exchange file…** writes the open plan.

**Nothing gets lost on the way.** What the planner doesn't model (the calculator's notes and planned counts, another tool's own data, unknown buildings or regions of a newer game version, trade routes, recorded visits, history) stays with its island in the plan file and is written back on export. Delete an island and its data goes with it; rename it and the data stays. Where you change something in the planner, your change wins.

**What it takes over:** islands with their game island, residences, buildings built, construction materials, items, aqueducts, modules, range shares, need choices, fertilities, patrons and devotion, chosen producers, suppliers, harbours, map positions, coverages, discoveries, difficulty, volcano and seasons, fleet, governor harbours, shipping and passive trade. A file written by the planner gives exactly the same plan back.

**Measurements of a savegame:** after a [savegame import](#savegame-import) the export also carries what the save measured: residents per tier, the items in villas and officia with their position, the module of each farm, the share of each building type a range effect reaches, the complete list of each island's fertilities, your trade routes with their stations, slots and ships, the deliveries the islands recorded, each island's minimum stock, and the save's statistics history: stock, production and consumption of every good per island over the last two hours of game time (12 snapshots). Suppliers as the routes give them are marked *measured*: their amounts are the planner's split of the demand, not minimums. Once you change an island's suppliers, they're marked *planned*. A file of the layout tool's savegame writer brings these as well; the planner turns the measured range shares into the shares of the productivity window.

**History and live values** are measurements and stay as they are: the planner never makes them up from the plan. A savegame import or merge refreshes the history of the islands in the save and keeps the rest. While the [Statistics](#statistics) tab is connected to the game, the export writes the game's latest figures of every island linked to its game island as the file's live values (production, consumption, ideal values, buildings, productivity; the game sends no stock). Without a connection, or with a replay file, the file's live values stay as they came.

**The report** after an import or export lists in six groups what didn't come over exactly:

* *Invalid in the file: repaired or left out:* parts a tolerant reader may accept although the format doesn't allow them, such as a coverage above 100 %, a trading spot count written as text, a history series without its unit, or a supplier that is island and governor at once. The planner repairs them (100 %, the number) or leaves them out, so that its own export is a valid file again.
* *Differs from the file's calculation:* the file's residents, buildings and imports against the planner's (more than 1 % or 0.1 apart).
* *Not used:* for example two default suppliers for one good, deliveries of a good the island also produces (the planner then imports it in full), discoveries a calculator only applies.
* *Approximated:* for example per-building residences that differ from per-tier ones, the module rule (a module counts for a building type when more than half of its buildings have one), suppliers that are no island of the plan (bought from traders).
* *Kept unchanged and written back* and *Not in the file*.

Wonders: the devotion of all islands worshipping a deity counts together, as in the game. Three islands of 1500 unlock a wonder of 4000 like one island of 4500.

---

## Statistics

The production of your savegame while you play, laid out like the game's statistics screen. This tab only reads and calculates nothing of its own.

![The Statistics tab](docs/screenshots/1.0.0/statistics.png)
*Production and consumption of a savegame, here from the bundled demo replay.*

### Connecting to the game

The game can send its statistics to other programs through a *pipe*. You enable it once:

1. Add the launch argument `/pipe`.
   * **Ubisoft Connect:** *Games* → Anno 117 → *Properties* → *Launch arguments* → *Add* → `/pipe`.
   * **Steam:** set it in Steam (*Library* → right-click Anno 117 → *Properties* → *General* → *Launch Options*) **and** in Ubisoft Connect as above, because the Steam version starts through it.
2. Start the game and the planner, in any order.
3. Load a savegame. The tab connects by itself and shows **Connected**.

**Source** (top right) chooses where data comes from:

| Source | Use |
|---|---|
| **Automatic** | The game pipe. If the [anno117-game-connector](https://github.com/anno-mods/anno117-game-connector) is running, its feed instead, because only one program can read the pipe at a time. |
| **Game pipe** / **Game Connector app** | Only that source. The pipe works on Windows only. |
| **Replay file (demo)** | Plays back a recording from **Load replay…**, so you can try the view without the game, also on Linux. |

If it doesn't connect, the status says why. Hover it for details:

| Status | Meaning and fix |
|---|---|
| **Waiting for the game …** | The game isn't running, no savegame is loaded, or `/pipe` didn't reach the game. On Steam, check both places. |
| **Game pipe busy** | Another program reads the pipe, such as the Connector or a second planner. Close it, or keep the Connector and use *Automatic*. |
| **No access to the game pipe** | The game and planner run with different rights, for example one as administrator. Start both the same way. |

### Reading the view

* **Your islands:** click one to show it. Shift+click adds more, clicking a region combines its islands, and **All islands** at the top sums every region.
* **Goods list:** filter buttons pick a group, and the search box finds one good. Each row shows production and consumption bars, the balance (Δ t/min), productivity and income, plus production at 100 % productivity.
* **Detail panel** for the selected good:
  * **Production over time:** a chart. Switch consumption, production and production at 100 % on and off.
  * **Buildings:** every building type with count, workforce and productivity. The game reports workforce per good, so the app splits it by each building's requirement.
* **Trade routes** (tab at the top): your trade routes as the game sends them through pipe protocol 3: problems, ships, lost ships, stations with their goods. A station at a trader's, governor's or rival's island shows its owner with portrait and the session; the Pyramid's site is **Pyramid Dock**, as in the game. The problems are the game's own counts of errors and warnings: the game doesn't send what they are. For the times, cargo and maps of your routes, see [In game](#6-in-game) on the Trade routes page.

### Item offers

What the traders offer right now, as the game sends it through pipe protocol 3 (tab **Item offers** at the top).

* **A tab per region** (Latium, Albion, Aegyptus) gives the number of items on offer and, behind a ★, how many of them you starred. The region's traders stand side by side with their portrait and their items, sorted by rarity and coloured like it, so a whole stock fits without scrolling.
* **Click an item** to see it at the right as in the [Item Inspector](#item-inspector): effects, boost, price and sources.
* **Star an item** with the ☆ in its header, here or in the Item Inspector. When a trader newly offers a starred item (it came in with a restock, or came back after it was sold), a notice appears above the tabs, whichever tab is open, and the item is marked **new** in its trader's list. **Show** opens it here. With **Windows notification** ticked (the default), Windows shows the notice too; clicking it does the same, and the taskbar button flashes. Untick **Notices** to have none at all, neither in the planner nor from Windows; new items are still marked in the list.
* **On connecting or loading a savegame** the planner can't know what was new before: the first list of each trader gives one notice for the starred items **on offer**, not one per item.
* **When the list changes:** the game sends the offers at its own interval, some minutes apart, so a restock or a reroll in the game takes a while to show here. An item that goes and comes back at the same trader within 10 minutes is announced only once, so rerolling doesn't repeat a notice.
* The notices need the planner running and connected while you play. The game sends which trader offers which item, but no prices or stock amounts. While the game runs in full screen, Windows may hold back its notifications, so the notice in the planner is the one to rely on.
* **No Windows notification?** **Test** next to *Windows notification* sends one right away. If the notice above the tabs appears but Windows shows nothing, check *Settings → System → Notifications*: notifications on, *Anno 117 Planner* allowed (it appears in the list after its first notification), and under *Turn on do not disturb automatically* the rules *When playing a game* and *When using an app in full-screen mode* off, as they apply while Anno runs even with *Do not disturb* switched off.

### Comparing with your plan

Tick **Send to calculator**. The Calculator then gains the [In game (pipe)](#the-views) view. Nothing else changes.

---

## Calculator

The core of the app. You plan islands in all three regions, and it works out what follows.

![The Calculator tab](docs/screenshots/1.0.0/calculator.png)
*An island in the Calculator: residents, balance and where each good comes from.*

### Islands

The list on the left holds your islands, grouped by region, with their residents. **All islands** at the top sums up the empire; values you set per island, like Built or Island effects, are only available on a single island.

* **+ Add island:** name, region and the island's fertilities.
* Double-click to rename. The **…** button offers **Fertilities**, **Rename**, **Duplicate** and **Delete**.
* **Fertilities:** tick what the island has. A building whose fertility is missing only produces if a discovery or item grants it, at that share of its productivity. Otherwise its good is imported.

### Island effects

The button at the top right opens the settings of the selected island:

* **Patron and devotion:** local effects scale with the highest devotion milestone reached. When the devotion of all islands worshipping the deity adds up to the wonder's devotion, the wonder works on all islands, which also unlocks modules like silos. The devotion rises over time to the island's Belief (game text): the dialog shows the island's Belief as the plan computes it, frames the milestones it reaches in green and names their effects, and **= island Belief** takes it as the devotion.
* **Island size** (Latium with volcano): how much the deposit holds after each eruption.
* **Festivals:** tick the ones running.
* **Splendour:** the rank of the Amphitheatre and Hippodrome, and the share of buildings in their range.

### Building materials

Residents never need Timber or Concrete, so a normal plan leaves them out. To add them, tick **Building materials** at the top right, then enter how many **end buildings** you want per material under **Set amounts…**.

* The dialog shows the resulting t/min. It uses the productivity set for that end building.
* Input chains are added at their own productivity settings and appear in the normal views, marked *Building materials* under **Used by**.
* The amount comes on top of what else needs that good. Unticking keeps your numbers for later.
* It also reaches the **In game (pipe)** comparison.

### Residents and attributes

Each resident tier has a tile. Enter the number of residences, and the tile shows residents and workforce. Three buttons sit on it:

* **Needs:** untick a need to stop supplying it. Its residents and attributes go too. **In range** sets, per public building, the share of this tier's residences it reaches: those outside get neither its need nor its residents. Production buildings have their own (the Area effects tab of their boost dialog). A separate category lists public buildings the tier doesn't need but which still reach it, like a Temple for Liberti. They start at 100 % if another tier on the island needs them, otherwise at 0 %. Amphitheatre and Hippodrome reach the whole island.
* **Area effects & specialists:** tick what reaches this tier's residences (shrines, Epicure of Water, porridge stands with Thermopolia, deity boons) and set the share in range. Effects from research, festivals or deities list under their own name. **Only effects available on this island** hides the rest.
* **Items:** the island's items in the Governor's Villa (radius 36) and Officia (radius 24) and its heroic effects, each as a card like in the Item Inspector (tick in front of the icon, boost with the condition the game checks). For a villa item, set where it sits and the share of each tier's residences in its radius; items without a value use the share at the top. A savegame import fills in both. The button counts the items reaching this tier.

The **panel on the right** shows:

* the island's attributes and city status, with progress to the next status,
* **Income**, **Maintenance**, **Passive trade** (if you sent any) and the resulting **Balance**,
* **Romanization** (Albion, Aegyptus): the value the game shows. Without it, the app estimates one from your residents and patron. It blends the city status values.

**Below it**, a bar shows population, workforce needed against available per type, and the imports.

### The views

| View | What you see |
|---|---|
| **Needs** | Each need with its consumption, source, attributes gained and users. Expand a row for its chain. Untick a row to stop supplying that good. **Tiles** switches to a grid; click a tile for its consumers and chain. |
| **Production buildings** | Every good produced here, with buildings. This is where you make decisions, see below. |
| **Imports** | Goods from other islands or traders. It also lists what passive trade brings (green) and what this island exports. |
| **Trade routes** | The route planner, see [Trade routes](#trade-routes). |
| **In game (pipe)** | Only with *Send to calculator* on. Per good: planned against built buildings, progress, what's missing, planned against produced t/min, and productivity. Link each plan island to a game island. Islands from a savegame or an exchange file are linked by the game's own island reference, others by the same name. |

### Production buildings

* **Buildings:** how many you need. **Round up buildings** switches to whole buildings.
* **Built / Missing:** enter what you have, and the difference shows as missing (+) or as built beyond the need (−). Both the **Needs** and the **All buildings** views have these columns, and the tiles show the difference too. The built count is per building type for the whole island.
* **Production:** where the good comes from:
  * yourself. Where several building types make the good, the planner starts with the one that makes the most per building on this island (with its productivity), among those the island can build; you can choose another,
  * **Import from** *another island* (the supplier then produces more, and a route appears),
  * **Import from** *a governor's harbour*, once you've added that harbour on the Workshop's Trade page. It gives at most what the governor produces, and the name shows that rate. A route appears, and any remaining demand counts as bought from traders,
  * **Import from several islands…** to split it, including governor harbours. The suppliers deliver in the listed order (▲ / ▼ change it), each with a fixed t/min, **up to its surplus** (what its built buildings make beyond its own needs and the islands it serves first; a governor up to what it produces) or **the rest**,
  * **Import (trade)** from traders, which adds no buildings,
  * **Fixed buildings…** sets a number of buildings per type that run at full output, for example 9 Gold Washers next to your Gold Mines. They supply first; the type chosen above, or the suppliers, cover the rest. That's how you produce part of a good on the island and import the rest. The Buildings column shows them as "+ 9 fixed", and the tooltip shows what each type makes and any surplus.
* **t/min:** the demand. Green means passive trade covers part of it; hover for tons and coins.
* **Productivity:** opens the boost dialog for this building on this island:
  * items, regular or boosted, and their heroic effect,
  * aqueduct or irrigation,
  * modules such as silos or dovecotes, which only work once the deity's wonder exists in your plan,
  * buildings in range, such as Aegyptus granaries,
  * additional productivity by hand.

  Discoveries, patron, festivals, volcano and seasons apply automatically and are listed there.

  The **Residents** tab: people live in production buildings too, when public buildings or area effects reach them (Market +1, Temple +2, a shrine, the Porridge Kitchen research's +1 around it; an Oat Farm gets Liberti). Tick what this building type stands in range of and set the share of its buildings in that range, as for a tier's radius effects. Nothing is ticked by default, since most farms and workshops stand outside the city. After a savegame import the plan uses the people the game counted in each building instead.
* **Workforce:** own, or the whole chain when collapsed.
* **Used by:** which needs, buildings or islands take the good.

Demand is covered in this order: by-products of other buildings, then passive trade, and only then your own buildings or imports. **Deposits** like obsidian are compared with what the eruption cycle yields; any shortfall tells you to import.

---

## Trade routes

Calculator → **Trade routes**. When a plan island or a governor's harbour supplies an island, this works out travel times, ships, tons per trip, harbour load and fleet costs. It has four pages. The route's results don't feed back into production or the balance: this planner tells you what your imports require.

### 1. Create the route

In the receiving island's **Production** column, choose **Import from** *the supplier*: another island or a governor's harbour. Without that, the page says *No trade routes needed*.

### 2. Island positions

Choose your **map template**, **size** and whether you play with **Prophecies of Ash** (larger Latium with Cinis). Pick a region, select an island on the left and click its spot. Governor harbours you've added are listed too, so place them where that governor's island is in your game, as are the governors' and traders' islands a savegame import found. The traders' and raiders' islands are slots of their own (dashed, *Trader 1*, *Raider 1*): only harbours go there, and a savegame import places a trader's or pirate's island on its slot. In Aegyptus a ship reaches them through the water around the island. Aegyptus has one fixed map. **Campaign** is the campaign's map of Latium and Albion: the fixed islands are named after their file (Player 01, Large 01), the random slots are numbered; the size choice doesn't apply. After a savegame import the islands are placed already, on a random map too. Routes with unplaced islands are listed with a warning. **Large map…** opens the list and the map in a window almost the size of your screen.

![Island positions](docs/screenshots/1.0.0/calculator_positions.png)
*Islands and a governor's harbour placed on the Latium map, with their route.*

### 3. Fleet

A **ship template** is a ship with modules and a captain. The captains are listed A to Z as cards with their effects, as in the Item Inspector: the tick in front of the icon picks one, and *Boost met* says whether the captain's condition holds in your game.

**Ship values** compares your template with the bare ship, or, picked under **Compare with**, with the template as saved or another template of the fleet: speed by wind direction, fully loaded and on the Nile, cargo, loading, transfer times, upkeep and build cost. The **wind rose** shows where wind helps or hurts, and Aegyptus adds one for the river current. **Compare …** next to the fleet's buttons puts any two templates side by side. Hover a value for its calculation: a transfer time, for example, depends on speed and transfer buffs added together, so a captain with +15 % speed and +15 % transfer is as fast between the provinces as one with +30 % transfer.

**Effects on all ships** lists what your plan gives every ship. Effects from decisions or quests can be switched on there, because the plan can't know them.

### 4. Harbours

Set each island's **Trading post** level, **Trading piers** and **Item at the harbour**. **Routes here** against **Island capacity** shows the load; red means overloaded.

### 5. Routes

Each route lists its goods, t/min, distance, transfer time and one-way time.

![Trade routes](docs/screenshots/1.0.0/calculator_routes.png)
*A route from Tarragon's harbour to Roma, with goods, times, ship and load.*

* **Ship:** choose a template.
* **Round trip:** shows the calculated time, and hovering splits it into loaded, empty and handling. **Enter the time between trades from the game's statistics screen** to replace it. Ships and tons per trip recalculate from your value. Enter it as one ship's round trip; 0 returns to the calculated time.
* **Ships:** *auto* uses the suggested number. With fewer, the load turns red and warns you.
* **Detour:** sailed distance in % of the straight line. Raise it if the harbour lies far around the island. The default is at the top of the page. It has no effect once you've entered a round trip.
* **Channels** (Aegyptus): the fastest channel between two islands is chosen; pick another if your ships take it.
* **Island hopping…:** goods for one island come via a hub island, which other islands supply (A gets bread from B, and C and D deliver it to B). Tick the goods and choose per good where the hub gets it. The hub's residents use the unloaded goods too, so its own deliveries carry both. Goods a route only passes on show ↪, and the tooltip names where they come from. Chains of any length count; a loop (A from B, B from A) is bought from traders.

**Costs of the Trade Route Fleet** sums ships, upkeep, workforce and build cost per template.

### 6. In game

After a savegame merge, **Planned | In game** at the top of the Routes page switches to your routes as the game has them, read only: all routes in one list, whatever island the Calculator shows. The list has each route's name, stops, ships and round trip; sort it by any column, and the filter finds routes by name, island or good. The selected route shows:

* its stops in circuit order with the sailing time of each leg, and per stop the cargo slots it loads and unloads (good and amount, 1 to 50 t; ghost cargo marked), the loading time and the tons on board when the ship leaves;
* the ships (type, modules, template of the fleet), their slots and cargo, and their upkeep;
* the **round trip** for the whole route, calculated from the map like the planned routes: each leg with the route's ship, wind, river current, province transfer and the load on board, and the loading and unloading at every stop. The load follows the slots: a loading stop fills a slot up to its amount, an unloading stop takes its amount out. With ships of different types the slowest counts;
* the circuit on the map, the stops numbered: a map per province the route calls in, the legs leaving a province drawn to its edge, and between two maps an arrow per leg with its transfer time and the whole leg. On a wide screen (full screen on WQHD) the maps stand beside the route, else below it. The **wheel** zooms a map at the pointer, **dragging** moves it and a **double click** shows all of it (on the Island positions page too).

The next merge refreshes the view. Without map positions for all stops the round trip shows *?*.

**Calculated | Recorded** at the top right switches to the times of the last full cycle the savegame recorded: the round trip, and the time from the trade at one of your islands to the trade at your next one, loading included. The game records a visit only at your own islands and only when a ship trades there, and not which ship it was, so:

* a stop of others (a governor, a trader) records nothing; its time is part of the leg before it;
* with several ships of one type on a route only the round trip is known, not the legs;
* only the latest cycle counts, as routes change often. A route without a full cycle in the save's visits (a route changed shortly before saving, a stop where nothing was traded) shows *–* and says why.

---

## Workshop

Tools for testing ideas. Only **Trade** and the **Research planner** can change your plan, and each says so.

### Production chains

Pick a good to see its chain as a diagram with buildings per step.

![Production chains](docs/screenshots/1.0.0/hub_chains.png)
*A production chain with its perfect ratio and tile needs.*

* Click a step's productivity to change it here only. **Reset boosts** takes it back.
* **Boosts:** calculate with none (game values), your plan's discoveries and patron, the Building sandbox favourites, or everything on one of your islands.
* **Perfect ratio** finds the smallest number of end buildings where every step is nearly fully used.
* **Buildings of a step** fixes one step and recalibrates the others.
* **Supply** below shows how many residences per tier a building or the whole chain supplies, its tiles, and how many residences would fit on those tiles instead.

### Building sandbox

Compare **item setups** side by side, for **Production buildings** and **Residences**.

* Choose a building, chain or tier on the left. Add setups with **+ Setup** and fill their slots. Slot counts follow the game: Officium, governor villa, plus sockets from discoveries and prestige.
* **Suggest** fills setups with the best items for highest output or lowest maintenance.
* Mark one setup per building as **favourite**, so Chains and Tiles per product can use it. In the Calculator, a production building's boost dialog offers its saved setups under **Workshop setups**, the favourite first; choosing one ticks its items, aqueduct, module and buildings in range.
* The sandbox has its own patrons, wonders, volcano, seasons and city status. **Discoveries and empire effects of my plan** pulls those in. Difficulty always comes from the plan.
* Residence cards have the same *Needs* and *In range of* dialogs as the Calculator, and every value has a tooltip with its sources.

### Tiles per product

**Goods:** how efficient is each good's land use? Per good and tier:

* residents and residences per t/min,
* tiles per t/min of the whole chain (buildings, fields, free areas, warehouse share and streets),
* residents per tile, workforce and income per t/min,
* **Net gain:** the residents the need adds per t/min minus the residents houses would hold on the chain's tiles instead. Green: the chain is worth its space.
* **Residences to break even:** how many residences the chain, built in whole buildings, must supply before it adds more residents than those houses. "Never" where it doesn't per t/min, however big the chain.
* **Balanced chain:** the net gain of the smallest chain you'd actually build: whole buildings with at least 90 % of its land in use (weighted by tiles, as a half-empty farm wastes more than a half-empty workshop; up to 40 end buildings, else the best used size). The tooltip lists its buildings per region, the residences it supplies and its tiles. The comparison window shows it for every variant too.
* **Best possible:** the net gain per t/min with every boost the game offers each building, also selectable as **Boosts: Best possible**: every discovery, every patron wonder (Thoth's Library effect, the modules the wonders unlock), the Amphitheatre and Hippodrome at splendour rank X ("Chariot and Crew" near Horse Breeders in Latium), each building's best patron at full devotion, aqueduct, module, every granary in range (Aegyptus; since game 3.0.1 only the largest counts) and the best item setup for a villa with the most item slots. The tooltip lists every building's setup.
* **Items in range…:** tick the items adding residents you actually place next to your residences (most are unique or heroic: one per game, often a small radius), whether their boost is met and whether their heroic effect is active (Gabrias: +2 residents with Standing Lyres while it is). Each item shows its effects as in the Item Inspector. With Best possible, ticked items for a good raise the chain's gain (Baker Augcrusta: +2 for Bread), ticked items for every residence in range raise the houses instead (Acerbas +1, Decimus +10 % / +15 %). With Production sandbox favourites the items of each tier's favourite residence setup count. A ✦ marks goods an item can provide without the good (named, not counted).
* **Tooltips** show how every value is calculated, step by step. Hovering the next cell shows its tooltip at once; click a value to pin its tooltip (scrollable, text selectable) until you click elsewhere. Double-click a good to compare regions, a tier for its houses instead.

**Is a chain worth its space?** The two last columns compare it with housing on the same land:

* **Houses instead…** sets per region what a chain's tiles would hold: a tier and the needs its houses get, ticked in the same dialog as the Building sandbox's residences. By default only public buildings and wonders, so the tier with the most residents per tile is the reference: Patricians in Latium, Nobles in Albion, Chanters in Aegyptus. The splendour ranks of the Amphitheatre and Hippodrome set under **Public buildings** count too. Double-click a tier in the table to change its region.
* Every building's tiles cost the residents houses would hold **in the region it stands in**. Mines, quarries and river buildings stand on fixed slots, harbour buildings (Oyster Bed, Fishing Hut, Salt Ponds, …) on the coast or in the water, and buildings on Aegyptus' floodplain: they cost none. Albion's marsh counts, as drained marsh holds houses.
* **Producer types:** where several building types make a good (Coal Mine or Charcoal Burner, Gold Mine or Gold Washer), every chain takes the one whose tiles cost the fewest residents, including the fuel of buildings that burn coal.
* **Chains built:** *in the tier's region* (what it can't make there is imported and not counted), or *where their tiles cost the fewest residents*: every step, the final building too, stands in the region where its land is worth least, with that region's boosts. Soap is then made in Aegyptus, its lard from the Wild Goose Chasers on the floodplain.
* **Items that swap inputs:** with this option, a building may use an item that swaps one of its inputs for another good (Tiranna: Tyrian Purple → Pigments in the Loom Weavery) where that saves residents. Only the swap counts, not the item's other effects; in the tier's region the chain then takes the producers whose tiles cost the fewest residents.
* **Double-click a good** to compare its chain in the tier's region with its final building in each region (the inputs where they cost the fewest residents): tiles per region, residents lost, net gain, break-even and the buildings with their regions.
* Shipping between regions, the chain's workforce and the public buildings of the extra houses aren't counted.

Set **Streets** and **Production buildings per warehouse**, and choose the same **Boosts** as above. With **Production sandbox favourites**, every building uses its favourite setup in each region.

**Public buildings:** is a building worth its footprint? For each public building, wonder, shrine, production building with a residents boost and building that gets one from an item placed in it (Iphitus of Iolia for the Clothiers; in a public building or shrine an item reaches along the streets like the building), grouped in that order, the page calculates, in an ideal block layout:

* the range and the residences it reaches,
* residents it adds, residents per tile,
* **Houses instead** (residents the same space would hold as housing), **Net gain** and the break-even point.

The controls change the result:

* **Residences per block row** sets the layout.
* **Range bonus** adds a percentage by hand. **Apply range discoveries of my plan** adds your research.
* **Roads:** dirt or paved. Paved multiplies street range by 1.5.
* **Amphitheatre splendour** / **Hippodrome splendour:** the rank's effects on residences in range count for residents and attributes. Tiers differ: Patricians, for example, only get the bonus for supplied residences from Amphitheatre ranks.

Production buildings reach a circle that nothing enlarges. Buildings on a fixed slot show only the break-even point. If only a discovery grants the effect, the row says so with a link to it.

### Trade

Pick an NPC trader, pirate or governor on the left. The pirates (Caeso in Latium, Voada in Albion, Kandis in Aegyptus) trade like the other traders once you have a **Trade Treaty** with them; they start at war, and the treaty can be requested at peace or in a defensive pact. With them, each region has three traders instead of two. The controls at the top set the **Game phase**, and the plan's **Trader restocks**, **Passive trade budgets** and **Passive trade stock**. Those three change your plan.

**Goods on offer** lists the stock with refill rate, stock limit, and what you'd otherwise have to build: buildings, tiles saved and residences that would fit there. Tick the goods you'd really buy. For a trader that only affects the total below the table. For a governor, the ticks also choose what **Deliver ticked goods** sends.

**Unlocked by quests** lists goods a quest adds, whatever the phase, with **Go to** leading to that quest in the Wiki. They're marked *from a quest* and start unticked. If you buy one, the app assumes you've unlocked it.

**Preferred goods** and **Trade budget** show better prices and the budget per phase.

**The trader's fleet** is how passive trade reaches your plan:

1. **Choose goods…** (or double-click a budget row): the tons one ship buys at one docking, within the budget per ship. Too much shrinks to fit.
2. Every ship tours all your islands in the trader's regions, one harbour after the other, returns to the trader and repeats. So an island sees a ship every *round time ÷ ships*.
3. **Round time** is estimated from a measured round: 1 h 2 min 6 s over 23 islands, scaled by **Islands in the round** (auto: your plan's) and **Detour**.
4. **Time between visits:** enter the value from the game's statistics screen. It replaces the estimate entirely and is by far the better number.
5. Each island gets *tons per docking ÷ time between visits*, in t/min.
6. **Passive trade stock:**
   * **Normal:** only the stock's goods. One docking takes at most the stock limit, and all islands together at most the refill rate. Goods this limits are marked red.
   * **Unlimited:** every good, without these limits.
7. **Send to the calculator:** each plan island in the trader's regions gets this. It covers demand before production and other imports. What the island uses comes off its balance at the trader's price. From then on the entry follows this page and your island count. **Remove from the calculator** takes it back.

**Example:** Sturgeon from Diana in the Post game, Extravagant budget, Unlimited stock, 23 islands. 2,000 coins per docking at 54 coins per ton buys 37 t. With 6 ships, one arrives every 10.35 min. That's 3.58 t/min per island, or 82 t/min in total. An island using all of it pays about 193 coins per minute.

**Governors** trade in two ways. The table is titled **What the governor produces on the main island**: t/min = the governor's producers of that good × that building's output at 100 %, for the chosen game phase and **Region**. **Region** only offers where they may settle.

![A governor on the Trade page](docs/screenshots/1.0.0/hub_governor.png)
*What Tarragon produces per minute in the end game, with the goods to collect ticked.*

**1. Their ships visit your harbours.** This uses the same fleet model and **Send to the calculator** as traders, with these differences:

* Their fleet grows with the game phase. Most governors have 1, 1, 2, 3, 4 and 5 ships from early to end game. Licia Ma and Concordia have 1, 2, 3, 5, 6 and 7.
* They only sell the goods they offer, up to what they produce and their stock limit. The **Passive trade stock** setting doesn't remove these limits.

**2. You collect from their main harbour with your own ships.** This is the governor's main benefit, because you can bring all their production to one island:

1. Under **Buy at the governor's harbour with your own ships**, click **Add the governor's harbour**. A governor produces on each of his islands, and your routes may call at several of them: **Add another harbour** adds one more, and **Name and rates…** sets its name, region and what it gives per good (the main harbour's rates follow this page's game phase and region). Choose the harbour to work with in the list next to the buttons.
2. Tick the goods in the table, choose an island and click **Deliver ticked goods to**. Or choose the harbour as the source of a good in the Calculator's **Production** column. Either way, that island stops producing the good.
3. Under Calculator → Trade routes → **Island positions**, place the harbour. The route then appears under **Routes** with the governor as its start, where you pick the ship and see the ships needed.

The section lists what you use of each good, such as *Bread: 5 of 5 t/min used*. If an island needs more than the harbour gives, the rest counts as bought from traders. Goods bought at the harbour come off the island's balance at the governor's price, under **Bought from NPCs**. A route loading more per ship than the harbour's stock limit turns red. The harbour follows the game phase and region chosen on this page. **Remove this harbour** also removes its deliveries.

![The governor's harbour section](docs/screenshots/1.0.0/hub_governor_harbour.png)
*The harbour added to the plan, what you use of each good, and the governor's fleet.*

**Leave an island to this governor?** compares what their supply saves you with the residences the island would hold if you used it yourself.

### Fleet sandbox

Try ship templates without touching your routes. **Copy the plan's fleet** starts from your current ones. Your plan's discoveries and patrons still count. The overview lists per template the base speed, the speed with its buffs, fully loaded, cargo, wind and river speeds, the transfer speed and the time of every province transfer; hover a value for its calculation.

### Research planner

The whole discovery tree. Discoveries marked here are the ones in **Settings**, so they apply to the Calculator.

* **Click:** queue a discovery with the cheapest route to it. Click again to remove.
* **Ctrl+click:** researched or not. **Shift+click:** 10 levels of a repeatable discovery. **Right-click:** more, such as adding 5× or opening a gate.
* **Wheel** zooms, **dragging** moves, and **Show whole tree** fits it.
* **Queue:** order, knowledge cost and time. Reorder with **Earlier** and **Later**. **Knowledge per minute** can come **From plan**.
* **Gates** aren't researched: they open when a condition is met. Click them once you've reached that point.
* **Queue researched ✓** marks the queue as researched. **Export as text** gives a plan to share. **Research everything** and **Reset tree** replace your plan's discoveries, after asking.

---

## Wiki

Reference pages built from the game data. They don't change your plan. Many have **Go to** buttons that jump between pages.

### Item Inspector

Every item, with filters for search, slot, rarity, niche, target, effect, source, source NPC and DLC. The search ignores accents ("e" finds "é") and filters once you pause typing.

* **Effects** read like the game's tooltips, including area and heroic effects and the boost with its condition. Hover or click a blue target pool to list its buildings: one line per building, with region icons where it exists in several regions and land/floodplain icons where it has both versions.
* **Price** in coins, or obsidian at barter traders.
* **★** in the header stars an item, and **★ Starred** next to *Clear all* shows only the starred ones. When a trader newly offers a starred item, the planner tells you (see [Item offers](#item-offers)).
* **Sources** as tabs per kind (festival, trader, contract, ship drop, honoured guests, research, rival, quest, Hall of Fame), each with its chances. A contract NPC's tiers share one line, the best chance is gold, honoured guests show their rarity pool, a quest source has **Open quest line** right behind it, and a research source its chance and **Show in Research Planner**.

### Island Atlas

**Islands:** a card per island, filtered by region and size.

![The Island Atlas](docs/screenshots/1.0.0/wiki_atlas.png)
*The Island Atlas: slots per island size and a card for each island.*

* **Pictures:** arrows switch between game artwork and a tile map (brown rock, sand buildable, blue water). Click to open in full size, where the wheel zooms, Ctrl+C copies and **Save** stores it.
* **Values:** total tiles (Albion: land and swamp; Aegyptus: dry, fertile and riverbank), coasts with coast tiles, buildability from A (easy) to E (hard), and estimated maximum houses. A table above shows slot ranges by raw materials setting. Aegyptus islands with a smaller version have a toggle on the card.
* **Colours:** green is good, red is poor. See [Estimates and unknowns](#estimates-and-unknowns) for where they come from.

**Map templates:** every map type and size, drawn as in the game, with island slots, third parties, raiders and Cinis. Below each map: islands per size and average buildable tiles. The last tab shows the campaign's maps of Latium and Albion.

### Fertilities

The sets the map generator uses per region, island difficulty and the *Fertilities* setting, with chances per slot.

### Religion

Each deity with artwork, local effects per devotion milestone (move the **Devotion** control to see values), dominant effect, wonder, unlocked buildings, and the complete chains it buffs.

### Consumption

What a tier needs: pick the region at the top and the tier on the left. The needs are grouped by category (Food, Public Service, Fashion, Household, Marvels, Culture), with a line between two categories. Per need: when it unlocks (the population of a tier, *from the start*, or the discovery that unlocks it), its weight toward the tier's upgrade (shown as *Upgrade to …* above the tier) and its attributes; for goods the consumption per residence and minute, for a number of residences you enter, and how many residences one ton per minute supplies. Public buildings and wonders are listed too. The need consumption is picked above the table: your plan's Game Setup, or one of the game's options (Low 100 % to Very High 175 %). Items, patrons and other effects that change consumption aren't included.

**Overview** (top of the left list): for every residence of every region, the most residents it can hold when everything is supplied. The columns show the number of needs and split the residents into:
* its needs and the needs that only effects add;
* the radius effects of buildings (Epicure of Water, shrines, a Temple for tiers that don't need it, …);
* research, also where it works through another building (Thermopolia: +1 near Porridge Stands);
* the patron at the highest devotion: its local effects at their last milestone, its effects as dominant patron and its wonder (Ceres: +7; Sobek: +5 per Cistern and Water Channel Sump, so +10 in Aegyptus);
* the splendour of the Amphitheatre and Hippodrome;
* the items you choose.

Above the table, pick the patron (*Best patron*, *No patron* or one deity, to compare for example Ceres and Sobek) and the splendour of each wonder. **Items (n) …** opens the item list: tick the items that count, each with or without its boost (a villa or officium holds only a few), or take over the favourite setup of a residence tier from the building sandbox. The list and the tooltip of the Items column say what each item's residents depend on: the range of its villa, a supplied good (Baker Augcrusta: +2 where Bread is supplied), the building it is placed in (Iphitus of Iolia: around a Spinner) or the whole island (heroic effects). Hover a number for its sources, each with its icon.

### City Status

Every status with its attributes per tier: Roman, regional and mixed values. Enter your **romanization** and **population** to see the value the game actually uses, including interpolation towards the next status.

### Festivals

Grouped by what starts them: attributes, devotion, war or monuments.

* **How it starts:** enter your island's attribute to see the interval per total. A negative attribute starts no festival. Monument festivals need a finished monument event.
* **Effects:** styled like the Item Inspector, with hover on target pools. Some effects are text in the game, with the values under *Effects on recruitment*.
* **The decision:** money or tons per good, per game phase. The game draws one good at random, and you provide only that one.
* **Item rewards:** chances and items. Click an icon to open it in the Item Inspector.

### Rivals and emperors

**Rivals:** favourite patron and where they settle, main quest, alliance effect and the items it boosts, defeat item, how they build per region, passive trade per phase, and likes and dislikes with the value the game checks.

**Emperors:**

* Likes and dislikes from their traits. An arrow opens the decisions behind each one, with what they change and **Go to** to the quest.
* Exclusive requests.
* **Reputation zones** and **imperial titles** (Rebel, Pro-Consul, Consul) side by side, as in the game's infotips.
* **Rebellion waves:** the wait until the next wave, and warships, landing ships and troops, with Σ totals.

### Seasons

The two cycles of the game, on two pages. Everything comes from the game files, and storyline buttons open the quest. The Calculator's settings for both cycles are under *Game settings*.

![The volcano page of the Seasons tab](docs/screenshots/1.0.0/wiki_seasons_volcano.png)
*The volcano's cycle with its timers, the first eruption and each phase's effects.*

**Volcano (Latium):**

| Phase | Base time | Random extra | First time |
|---|---|---|---|
| Dormant Volcano | 7:35 h | 0 to 1:40 h | 1:30 to 2:15 h |
| Awakening | 20 min | 0 to 10 min | |
| Eruption | 8 min | 0 to 2 min | |
| Volcanic Winter | 50 min | 0 to 10 min | |
| Bloom | 1:00 h | 15 to 30 min, plus the extra time of the three phases above | |

* **Cycle:** a timeline with the shortest (10:08 h), longest (12:47 h) and average (about 11:28 h) cycle.
* **First eruption:** if you accept the quest, the timer stops and the eruption waits for the story, then follows about 10 minutes after Awakening starts. If you decline, a running timer is set to 30 minutes.
* **Each phase:** effects with their target pools (hover or click a blue target to list its buildings), tremors, rockfall, festivals blocked or ended, paused incident timers, and the 25 raw materials NPCs can't sell during Eruption and Volcanic Winter.
* **Random return:** Awakening can end without an eruption and return to the dormant phase. The next Awakening is then shorter (×0.55).
* **Volcanic Soil:** effects per level, from level 1 to 5, and the eruption that brings each one. The phases mark the Obsidian and Fertile Soil effects it multiplies, up to ×5.
* **Obsidian:** starting amount, refill per eruption, maximum per island size and the fallback for an empty island.
* **Game Setup:** the choices for volcanic activity, obsidian rockfall and tremors, with their changes in percent. The timers themselves can't be changed.
* **Governor decisions:** the pools drawn during Awakening and Volcanic Winter.
* **How the game explains it:** the game's own explanation popups.

![The Nile page of the Seasons tab](docs/screenshots/1.0.0/wiki_seasons_nile.png)
*The Nile's year: no random parts, but the first harvest season is an hour shorter.*

**Nile (Aegyptus):**

* **The year** lasts 5:00 h: Shemu (harvest) 3:00 h and Akhet (flood) 2:00 h. Nothing is random.
* **First time:** the first Shemu lasts 2:00 h instead of 3:00 h.
* **Effects:** Shemu gives floodplain farms an extra good each cycle. Akhet sets them to ×0.25 and changes Health and Fire Safety. That averages ×1.3 output over the year.
* **Start:** the main story switches the cycle on, and buttons open those storylines.
* **Also:** river height per season, effects on human players only, and Hapyography, which reduces the flood penalty but which nothing currently grants.

### Quests

The **Questline Explorer** shows every storyline, by group, as a **diagram** and a **table**.

![The Questline Explorer](docs/screenshots/1.0.0/wiki_quests.png)
*A storyline as a table and a diagram, with its start conditions and rewards.*

* Click a step for its details: giver, conditions, time limits, rewards, decisions.
* **Decision costs** show per game phase when they scale. Amounts fixed by the quest stay as they are.
* **Hide action steps** declutters the diagram. **Save as PNG** exports it. **Show unused quests** adds cut content. Search covers names, quest givers and internal names.

### Achievements

Every achievement with reward and fame. Tick **solved** to add to your fame. **Show the conditions checked by the game** reveals what's really checked, sometimes stricter than the hint, with jumps to linked quests.

### Hall of Fame

Rewards per region (Latium, Albion, Aegyptus, Empire), laid out as in the game. Click a reward to mark it **owned**, which takes its price off your fame. Fame comes from your ticked achievements and from community challenges: the game gets those from Ubisoft's servers, so enter how many you completed in **Community challenges** at the top right: **Local** ones give 10 fame each, **Global** ones (all players work towards one goal) 50 each. A tier opens once you've spent enough in that region. Rewards that unlock a specialist, deity or discovery link to it.

---

## Estimates and unknowns

This app tries to be exact, but some values aren't in the game files. Here's everything that's estimated, transcribed or unconfirmed.

### Passive trade

| Value | Status | What you can do |
|---|---|---|
| **Trader round time** | Estimated from **one measurement** (1:02:06 on Corners, Large, Latium with Prophecies of Ash, 23 islands settled). It scales linearly with island count, which makes rounds on few islands look short. | Enter **Time between visits** from the game's statistics. |
| **Time between visits** | One value per trader, used for all its islands. The real value differs per island. | Enter a typical value. |
| **Budget per docking** | Assumed: each ship can spend its full budget at *every* docking, not once per round. | Compare the tons per docking with your game. |
| **Refill limit (Normal stock)** | Assumed to be shared by all your islands, so results are low on many islands. It doesn't apply with Unlimited stock. | Check against your passive trade history. |
| **Governor fleets** | Ship counts come from the game files. Each ship type is listed once per culture, and the planner assumes only one culture's ships sail. | Compare with the ships you see in your game. |
| **Governor production** | The rate is producers × 100 % output. It assumes their buildings run fully and ignores what the governor uses themself, so the real surplus can be lower. | Treat it as an upper limit and check their harbour's stock. |
| **Governor stock** | Their ships and your route share one stock in the game, but the planner doesn't subtract one from the other. Your purchases at the harbour aren't limited by their trade budget, which is an assumption. | Don't plan both on the same good at full rate. |
| **Governor harbours** | The position is yours to set, and the harbour is assumed to load at a basic trading post's speed. | Enter the route's time from the game's statistics. |
| **Pirates' phases** | Kandis's two budgets name no game phase, so the second is assumed to start with his second ship (mid game), as Caeso's and Voada's do. Caeso's and Voada's first trade ship sails in the mid game, Kandis's from the start (as the files say). | Compare the budget in the game's trade screen. |
| **Passive trade cost** | Only goods an island uses are paid for, assuming ships leave the rest once storage is full. The balance is treated as coins per minute. Discounts like the Consul's better prices aren't included. | Treat it as a good approximation. |

### Tiles per product: chains against houses

* **Shipping isn't counted.** A chain split over several regions needs trade routes, ships and their time; the comparison only weighs the land.
* **The chain's workforce** and the **public buildings the extra houses would need** aren't counted: only the residents the houses would hold.
* **Tiles of a house** include its share of the streets in blocks of the Public buildings page's block length (11 tiles at 7 houses per row). The goods' tiles use the street percentage set above.
* **Fixed slots and the coast:** mines, quarries and river buildings (Clay Pit, Glass Smelter, Gold Washer, Grain Mill, Sturgeon Hatchery) and buildings the game only lets stand on the coast or in the water (Oyster Bed, Fishing Hut, Salt Ponds, Cockle Picker, …) and buildings on Aegyptus' floodplain (the riverbank farms, Wild Goose Chaser, …) cost no residents, as no house could stand there. Albion's marsh buildings count like other buildings: drained marsh holds houses.
* **Mines and quarries** are assumed to have a free deposit, so the Coal Mine wins over the Charcoal Burner wherever coal is needed.
* **Best possible** gives every building its own best patron and its own villa full of items, and puts every granary in range around it (since game 3.0.1 only the largest counts: +35 %). Repeatable discoveries count once; festivals, city status and the dominant patron aren't included; volcano and seasons follow your plan.
* **Items in range:** a ticked item counts as if every supplied residence and every house instead stood in its range.
* **Patrons:** with sandbox favourites, every building gets its own best patron, as in the sandbox; on one island only one patron is worshipped.

### Trade routes

* **Travel times** are estimates: straight line × detour on the map template, wind averaged over all directions. Transfer times come from the game. In the game, ships steer around islands and the wind turns. Enter the time from the game's statistics to replace them.
* **A manual time is read as one ship's round trip.** If your statistics value is the gap between any two ships on the route, multiply it by the ships.

### Hall of Fame

* The game loads tiers and prices online, so all of them are **transcribed from the game's menu**.
* Tiers: Latium II at 50, III at 160, IV at 320, V at 540, VI at 980. Albion II at 100, III at 240, IV at 500. Aegyptus II at 75, III at 200.
* **Fame per achievement** (Bronze 15, Silver 30, Gold 50) isn't in the files. It was checked in the game.
* **Community challenges** and their fame come from Ubisoft's servers (the files only hold the text "Community: {}"), so you enter how many you completed. **Fame per challenge** (local 10, global 50) isn't in the files either; it was checked in the game.

### Festivals and decisions

* **Interval:** minutes = first total ÷ attribute. This matches the game's tooltip in two readings. **What the later totals are for isn't known**, and the page says so.
* **Decision costs:** amount × (1 + scaling × phase factor), goods then ÷ price, rounded down. This matches three readings (3 Beer early, 96 Amphorae and 25,000 coins at the end). The minimum of 1 t for expensive goods is an assumption.
* **Quest decisions** use the same formula, but it was only checked on festivals.

### Public buildings and city status

* **Paved roads ×1.5** comes from player knowledge. It isn't in the game files.
* **Layouts** are ideal blocks. Real cities reach fewer residences.
* **Shrines adding residents:** the files show Mars, Ceres, Epona and the Sphinx. Isis, Sobek and Thoth give other attributes.
* **Mixed status:** the files have no romanization thresholds, so the planner uses a formula checked against the game.

### Island Atlas

* **Latium and Albion** tiles, coasts, buildability and houses are hand-measured. Hover a value to compare it with the island files.
* **Colours:** Latium and Albion use a hand-rated reference. Aegyptus uses thirds within its size, with a few values rated by hand. **Maximum houses** are estimates.
* **Aegyptus** values come from the island files, with no hand measurements yet.

### Seasons and volcano

* **Awakening's return:** the files have no descriptions for the cycle's fields. How the game uses the return's two values (0.7 and 0.2) isn't known exactly, so the average cycle and the Calculator don't count returns.
* **NPC sales:** NPCs can't sell the 25 listed raw materials during Eruption and Volcanic Winter. The passive trade calculation doesn't apply this block.
* **Season start:** the files show that the main story switches the Nile's cycle on, but not what happens if Story Quest is off in Game Setup.
* **Hapyography:** its text says the flood penalty halves, while its scale in the files gives ×0.75 instead of ×0.25. Nothing currently grants it.

### Rivals, emperors and traders

* **Emperor trait names** have no game text and are the app's own translations.
* **Rebellion:** `CombatStrengthFactor` is 0 for every wave, so strength is shown as unit counts. The last-wave timer, win threshold, defeat percentage and loyalist bonus are listed without explanation because the files don't explain them. Wave 6 uses the landing fleet as escort in the files.
* **Manx's Fur Hats:** the files name this unlock, but no quest grants it. The page says *no quest found*.

---

## Limitations

* **The live pipe** is an experimental game feature on Windows, and an update can break it. On Linux, use a replay file.
* **Game updates:** the data is a snapshot, and a new game version needs a new export.
* **Plans are averages.** The app calculates steady production per minute: no storage levels, ramp-up, or incidents.
* **Passive trade is worked out per good and island,** not simulated. Ships and storage aren't tracked over time.
* **Trade routes don't feed back:** a route without enough ships warns you, but the Calculator still assumes the goods arrive. The same goes for a governor's harbour with a route too small to collect its production.
* **Maintenance** in the balance covers production buildings, not public buildings.

---

## For developers

### Running from source

Requires [uv](https://docs.astral.sh/uv/), which installs Python and PySide6 automatically.

```
uv sync
uv run python -m paxplanner
```

### Updating the game data

After a game update, re-export with the Asset Extractor. The game must be installed and its RDA files extracted.

```
cd "..\Asset Extractor"
extract.cmd
uv run python -m assetextractor.conversion.paxplanner.build_all --game-version "3.0.1733841" --app-dir "..\anno117-paxplanner\paxplanner\data\game"
```

`--no-icons` skips the slow icon conversion when only data changed. The Island Atlas also needs [FileDBReader](https://github.com/anno-mods/FileDBReader) (`filedb_reader` in the Asset Extractor's `config.json`, with its `FileFormats` folder next to it).

Each data set is its own script in `assetextractor/conversion/paxplanner/`. Hand-kept values live next to them: `hall_of_fame_layout.json` and `island_atlas/`.

### Building a release

```
build.bat        # Windows -> dist\Anno117Planner\Anno117Planner.exe
./build.sh       # Linux   -> dist/Anno117Planner/Anno117Planner
```

The update notice reads the latest release of `Taludas/Anno-117-Planner` (`paxplanner/update.py`): tag it with the version (`v1.6.0`), attach the Windows archive as a `.zip` and the Linux archive with `linux` in its name. Drafts and pre-releases are not offered.

### Translations

The exchange format's schema, specification and conformance fixtures of the release the planner follows are copied unchanged into `tests/exchange_format/` (see its README for the tag); `tests/test_exchange_conformance.py` reads every fixture and checks the planner's export against the schema. For a newer release, copy its `schema/`, `fixtures/` and `spec/` over them.

App texts are in `paxplanner/data/i18n/<language>.json`, with `english.json` as the reference. Game words come from the game. `uv run pytest` checks that every language has all keys and placeholders.

### Calculation notes

* **Need consumption per minute** = residences × consumption rate × difficulty factor × (1 + consumption modifiers).
* **Residents per residence** = the sum of the *Population* attribute of the supplied needs.
* **Workforce** = residents × the workforce factor of the tier.
* **Output per building** = amount × 60 / cycle time × (100 + base bonus) × (100 + productivity bonus) / 10,000. Extra output of the same good is free: it needs no inputs.
* **Maintenance:** workforce and money maintenance include the difficulty's maintenance percentage.
* **Patron local effects** scale with the *BuffScaling* of the highest devotion milestone reached.
* **Tiles** = building footprint + field modules + free area (forests, meadows, marsh) + warehouse share, plus a settable street overhead on buildings.
* **Passive trade per island** = min(tons per docking, stock limit) ÷ minutes between visits, at most refill ÷ islands.

---

## Credits

* [Asset Extractor](https://github.com/anno-mods/asset-extractor) by DuxVitae.
* [anno117-game-connector](https://github.com/anno-mods/anno117-game-connector), for the statistics pipe protocol.
* [Anno 117 Seed Finder](https://github.com/Taludas/Anno-117-Seed-Finder), for the island positions of the map templates.
* [Anno 117 savegame exchange format](https://github.com/anno-mods/anno-117-savegame-exchange-format) (MIT): the savegame reader and its conversion to a plan, and the specification of the exchange files.
* Anno 117 Layout Tool: the savegame decoder. [RdaConsole](https://github.com/anno-mods/RdaConsole) and [FileDBReader](https://github.com/anno-mods/FileDBReader), downloaded on request for the savegame import.
* Fonts: Playfair Display SC and Marcellus (SIL Open Font License).

Fan project, not affiliated with Ubisoft. Game data and icons © Ubisoft.
