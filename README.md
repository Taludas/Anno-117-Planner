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
6. [Statistics](#statistics)
7. [Calculator](#calculator)
8. [Trade routes](#trade-routes)
9. [Workshop](#workshop)
10. [Wiki](#wiki)
11. [Estimates and unknowns](#estimates-and-unknowns)
12. [Limitations](#limitations)
13. [For developers](#for-developers)
14. [Credits](#credits)

---

## Installation

1. Unpack the release archive into any folder.
2. Start `Anno117Planner.exe` (Windows) or `Anno117Planner` (Linux).

There is nothing to install, and the game doesn't need to run, except for the live statistics.

Your plan and settings are saved automatically when you close the app:

* Windows: `%APPDATA%\Anno117Planner`
* Linux: `~/.config/Anno117Planner`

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
| | Links between plan islands and savegame islands |

A plan you pass on still calculates the same, including sent trades. The other person just won't see your sandbox setups or goods choices.

---

## The main window

* **Tabs** run along the top.
* **Language** (top right) switches every text at once. Names of goods, buildings and residents come from the game.
* **Settings** opens the [game settings](#game-settings).
* **☰ menu:** **New plan**, **Open plan…**, **Save plan as…** (a `.json` file, to share or to keep several plans) and **About** (app version, game data version, export date).

Most values have a tooltip with how they're calculated or where they come from. When a number surprises you, hover it first.

---

## Game settings

These apply to the whole plan.

* **Presets and difficulty:** need consumption, maintenance cost, land taxes, trader restocks, passive trade stock and budgets, trade prices, fertilities and raw materials. Presets match the game's difficulty levels, and each value can also be set alone.
* **Discoveries:** tick what you've researched, with search, **Select all** and **Select none**. Repeatable discoveries also take **Times researched**. The Research planner edits the same list and is usually more comfortable. Only discoveries with an effect on production or residents appear here.
* **Religion:** the **dominant patron** of your empire. Its dominant effect works on every island.
* **Volcano (Latium):** include the eruption cycle.
  * **Volcanic Soil level** multiplies the effect.
  * **Calculate with** one phase or the average over the cycle.
  * Phase durations can be matched to your game.
  * It also sets how much of the deposit the eruptions refill.
* **Seasons (Aegyptus):** include the Nile's seasons as an average over the year. The flood changes the output of floodplain buildings.
* **DLCs:** switch off what you don't own. Its goods, buildings, items, discoveries and regions disappear from the whole app after a restart.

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

* **Your islands:** click one to show it. Shift+click adds more, and clicking a region combines its islands.
* **Goods list:** filter buttons pick a group, and the search box finds one good. Each row shows production and consumption bars, the balance (Δ t/min), productivity and income, plus production at 100 % productivity.
* **Detail panel** for the selected good:
  * **Production over time:** a chart. Switch consumption, production and production at 100 % on and off.
  * **Buildings:** every building type with count, workforce and productivity. The game reports workforce per good, so the app splits it by each building's requirement.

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

* **Patron and devotion:** local effects scale with the highest devotion milestone reached. Reaching the wonder's devotion activates the wonder for all islands, which also unlocks modules like silos.
* **Island size** (Latium with volcano): how much the deposit holds after each eruption.
* **Romanization** (Albion, Aegyptus): the value the game shows. Without it, the app estimates one from your residents and patron. It blends the city status values.
* **Heroic items:** effects on the whole island. Items placed on a building add theirs automatically.
* **Festivals:** tick the ones running.
* **Villa / Officium:** items that act on residences. They count for the share set as villa coverage.
* **Splendour:** the rank of the Amphitheatre and Hippodrome, and the share of buildings in their range.

### Building materials

Residents never need Timber or Concrete, so a normal plan leaves them out. To add them, tick **Building materials** at the top right, then enter how many **end buildings** you want per material under **Set amounts…**.

* The dialog shows the resulting t/min. It uses the productivity set for that end building.
* Input chains are added at their own productivity settings and appear in the normal views, marked *Building materials* under **Used by**.
* The amount comes on top of what else needs that good. Unticking keeps your numbers for later.
* It also reaches the **In game (pipe)** comparison.

### Residents and attributes

Each resident tier has a tile. Enter the number of residences, and the tile shows residents and workforce. Two buttons sit on it:

* **Needs:** untick a need to stop supplying it. Its residents and attributes go too. **In range** sets, per public building, the share of this tier's residences it reaches: those outside get neither its need nor its residents, and this tier's production buildings count with the same share. A separate category lists public buildings the tier doesn't need but which still reach it, like a Temple for Liberti. They start at 100 % if another tier on the island needs them, otherwise at 0 %. Amphitheatre and Hippodrome reach the whole island.
* **Area effects & specialists:** tick what reaches this tier's residences (shrines, Epicure of Water, porridge stands with Thermopolia, deity boons) and set the share in range. Effects from research, festivals or deities list under their own name. **Only effects available on this island** hides the rest.

The **panel on the right** shows:

* the island's attributes and city status, with progress to the next status,
* **Income**, **Maintenance**, **Passive trade** (if you sent any) and the resulting **Balance**,
* **Villa / officium coverage:** the share of residences in range of villa items.

**Below it**, a bar shows population, workforce needed against available per type, and the imports.

### The views

| View | What you see |
|---|---|
| **Needs** | Each need with its consumption, source, attributes gained and users. Expand a row for its chain. Untick a row to stop supplying that good. **Tiles** switches to a grid; click a tile for its consumers and chain. |
| **Production buildings** | Every good produced here, with buildings. This is where you make decisions, see below. |
| **Imports** | Goods from other islands or traders. It also lists what passive trade brings (green) and what this island exports. |
| **Trade routes** | The route planner, see [Trade routes](#trade-routes). |
| **In game (pipe)** | Only with *Send to calculator* on. Per good: planned against built buildings, progress, what's missing, planned against produced t/min, and productivity. Link each plan island to a savegame island; the same name links automatically. |

### Production buildings

* **Buildings:** how many you need. **Round up buildings** switches to whole buildings.
* **Built / Missing:** enter what you have, and the rest shows as missing.
* **Production:** where the good comes from:
  * yourself, choosing the producer if there are several,
  * **Import from** *another island* (the supplier then produces more, and a route appears),
  * **Import from** *a governor's harbour*, once you've added that harbour on the Workshop's Trade page. It gives at most what the governor produces, and the name shows that rate. A route appears, and any remaining demand counts as bought from traders,
  * **Import from several islands…** to split it, including governor harbours,
  * **Import (trade)** from traders, which adds no buildings.
* **t/min:** the demand. Green means passive trade covers part of it; hover for tons and coins.
* **Productivity:** opens the boost dialog for this building on this island:
  * items, regular or boosted, and their heroic effect,
  * aqueduct or irrigation,
  * modules such as silos or dovecotes, which only work once the deity's wonder exists in your plan,
  * buildings in range, such as Aegyptus granaries,
  * additional productivity by hand.

  Discoveries, patron, festivals, volcano and seasons apply automatically and are listed there.
* **Workforce:** own, or the whole chain when collapsed.
* **Used by:** which needs, buildings or islands take the good.

Demand is covered in this order: by-products of other buildings, then passive trade, and only then your own buildings or imports. **Deposits** like obsidian are compared with what the eruption cycle yields; any shortfall tells you to import.

---

## Trade routes

Calculator → **Trade routes**. When a plan island or a governor's harbour supplies an island, this works out travel times, ships, tons per trip, harbour load and fleet costs. It has four pages. The route's results don't feed back into production or the balance: this planner tells you what your imports require.

### 1. Create the route

In the receiving island's **Production** column, choose **Import from** *the supplier*: another island or a governor's harbour. Without that, the page says *No trade routes needed*.

### 2. Island positions

Choose your **map template**, **size** and whether you play with **Prophecies of Ash** (larger Latium with Cinis). Pick a region, select an island on the left and click its spot. Governor harbours you've added are listed too, so place them where that governor's main island is in your game. Aegyptus has one fixed map. Routes with unplaced islands are listed with a warning.

![Island positions](docs/screenshots/1.0.0/calculator_positions.png)
*Islands and a governor's harbour placed on the Latium map, with their route.*

### 3. Fleet

A **ship template** is a ship with modules and a captain. Tick *boosted* if the captain's condition holds in your game.

**Ship values** compares the bare ship with your template: speed by wind direction, fully loaded and on the Nile, cargo, loading, transfer times, upkeep and build cost. The **wind rose** shows where wind helps or hurts, and Aegyptus adds one for the river current.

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

**Costs of the Trade Route Fleet** sums ships, upkeep, workforce and build cost per template.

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
* Mark one setup per building as **favourite**, so Chains and Tiles per product can use it.
* The sandbox has its own patrons, wonders, volcano, seasons and city status. **Discoveries and empire effects of my plan** pulls those in. Difficulty always comes from the plan.
* Residence cards have the same *Needs* and *In range of* dialogs as the Calculator, and every value has a tooltip with its sources.

### Tiles per product

**Goods:** how efficient is each good's land use? Per good and tier:

* residents and residences per t/min,
* tiles per t/min of the whole chain (buildings, fields, free areas, warehouse share and streets),
* residents per tile, workforce and income per t/min.

Set **Streets** and **Production buildings per warehouse**, and choose the same **Boosts** as above.

**Public buildings:** is a building worth its footprint? For each public building, shrine, and production building with a residents boost, the page calculates, in an ideal block layout:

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

Pick an NPC trader or governor on the left. The controls at the top set the **Game phase**, and the plan's **Trader restocks**, **Passive trade budgets** and **Passive trade stock**. Those three change your plan.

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

1. Under **Buy at the governor's harbour with your own ships**, click **Add this harbour to the plan**.
2. Tick the goods in the table, choose an island and click **Deliver ticked goods to**. Or choose the harbour as the source of a good in the Calculator's **Production** column. Either way, that island stops producing the good.
3. Under Calculator → Trade routes → **Island positions**, place the harbour. The route then appears under **Routes** with the governor as its start, where you pick the ship and see the ships needed.

The section lists what you use of each good, such as *Bread: 5 of 5 t/min used*. If an island needs more than the harbour gives, the rest counts as bought from traders. Goods bought at the harbour come off the island's balance at the governor's price, under **Bought from NPCs**. A route loading more per ship than the harbour's stock limit turns red. The harbour follows the game phase and region chosen on this page. **Remove this harbour from the plan** also removes its deliveries.

![The governor's harbour section](docs/screenshots/1.0.0/hub_governor_harbour.png)
*The harbour added to the plan, what you use of each good, and the governor's fleet.*

**Leave an island to this governor?** compares what their supply saves you with the residences the island would hold if you used it yourself.

### Fleet sandbox

Try ship templates without touching your routes. **Copy the plan's fleet** starts from your current ones. Your plan's discoveries and patrons still count.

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

Every item, with filters for search, slot, rarity, niche, target, effect, source, source NPC and DLC.

* **Effects** read like the game's tooltips, including area and heroic effects and the boost with its condition. Hover or click a blue target pool to list its buildings.
* **Price** in coins, or obsidian at barter traders.
* **Sources** with chances: traders, research, quests, festivals, ship drops, rivals and more. A button lists everything in the same pool, and quest sources jump to the quest.

### Island Atlas

**Islands:** a card per island, filtered by region and size.

![The Island Atlas](docs/screenshots/1.0.0/wiki_atlas.png)
*The Island Atlas: slots per island size and a card for each island.*

* **Pictures:** arrows switch between game artwork and a tile map (brown rock, sand buildable, blue water). Click to open in full size, where the wheel zooms, Ctrl+C copies and **Save** stores it.
* **Values:** total tiles (Albion: land and swamp; Aegyptus: dry, fertile and riverbank), coasts with coast tiles, buildability from A (easy) to E (hard), and estimated maximum houses. A table above shows slot ranges by raw materials setting. Aegyptus islands with a smaller version have a toggle on the card.
* **Colours:** green is good, red is poor. See [Estimates and unknowns](#estimates-and-unknowns) for where they come from.

**Map templates:** every map type and size, drawn as in the game, with island slots, third parties, raiders and Cinis. Below each map: islands per size and average buildable tiles.

### Fertilities

The sets the map generator uses per region, island difficulty and the *Fertilities* setting, with chances per slot.

### Religion

Each deity with artwork, local effects per devotion milestone (move the **Devotion** control to see values), dominant effect, wonder, unlocked buildings, and the complete chains it buffs.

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

Rewards per region (Latium, Albion, Aegyptus, Empire), laid out as in the game. Click a reward to mark it **owned**, which takes its price off your fame. Fame comes from your ticked achievements. A tier opens once you've spent enough in that region. Rewards that unlock a specialist, deity or discovery link to it.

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
| **Passive trade cost** | Only goods an island uses are paid for, assuming ships leave the rest once storage is full. The balance is treated as coins per minute. Discounts like the Consul's better prices aren't included. | Treat it as a good approximation. |

### Trade routes

* **Travel times** are estimates: straight line × detour on the map template, wind averaged over all directions. Transfer times come from the game. In the game, ships steer around islands and the wind turns. Enter the time from the game's statistics to replace them.
* **A manual time is read as one ship's round trip.** If your statistics value is the gap between any two ships on the route, multiply it by the ships.

### Hall of Fame

* The game loads tiers and prices online, so all of them are **transcribed from the game's menu**.
* **Aegyptus: the fame that opens tier III is missing.** Tier II opens at 75. Until the value is known, tier III counts as open.
* **Aegyptus tile assignments:** two music cards and two ship skins have identical pictures, so those pairs could be swapped.
* Other tiers: Latium II at 50, III at 160, IV at 320, V at 540, VI at 980. Albion II at 100, III at 240, IV at 500.
* **Fame per achievement** (Bronze 15, Silver 30, Gold 50) isn't in the files. It was checked in the game.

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

### Translations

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
* Fonts: Playfair Display SC and Marcellus (SIL Open Font License).

Fan project, not affiliated with Ubisoft. Game data and icons © Ubisoft.
