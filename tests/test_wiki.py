# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
"""The wiki tab: data sets, the condition describer and the pages (built offscreen)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from paxplanner.model.gamedata import GameData
from paxplanner.model.wiki import Describer, WikiData, duration, variable_quests


@pytest.fixture(scope="module")
def wiki() -> WikiData:
    return WikiData(GameData().directory)


def _describer(data: dict) -> Describer:
    assets = data.get("assets", {})

    def name(guid: int) -> str:
        entry = assets.get(str(guid)) or {}
        return (entry.get("loca") or {}).get("english") or entry.get("name") or str(guid)

    def members(guid: int) -> list[int]:
        return list((assets.get(str(guid)) or {}).get("members") or [])

    return Describer(lambda key, **kw: key + str(sorted(kw.items())), name, members)


def test_item_catalogue(wiki: WikiData) -> None:
    items = {i["guid"]: i for i in wiki.items["items"]}
    assert len(items) > 500
    dorian = items[41350]
    # the buff's percent flag: +25 % health, not +25
    assert ("Health", "+25%") in [(line["text"]["english"], line["value"]) for line in dorian["effect"]["buffs"][0]["lines"]]
    assert [s["kind"] for s in dorian["sources"]] == ["rival"]
    kinds = {s["kind"] for i in items.values() for s in i["sources"]}
    assert {"trader", "contract", "festival", "shipDrop", "visitors", "research", "quest", "hallOfFame"} <= kinds


def test_item_boost_conditions_on_the_holder_and_its_island(wiki: WikiData) -> None:
    """Conditions on the item's holder (the ship it is in, via the matcher) and on its island (context objects)."""
    data = wiki.items
    assets = data["assets"]
    describer = _describer(data)
    describer.asset = lambda guid: assets.get(str(guid)) or {}
    items = {i["guid"]: i for i in data["items"]}

    def text(item: int) -> str:
        return " | ".join(line.text for line in describer.lines(items[item]["boost"]["condition"]))

    assert text(71550) == "cond.holderIs[('holder', 'Flagship')]"  # Paullus Julius Frigoris
    assert text(42617) == "cond.holderModules[('count', '3')]"  # Connmhach
    assert text(71585) == "cond.holderMilitaryModules[('count', '2')]"  # Calydon Deiranira
    assert text(91417) == "cond.itemUsedWith[('amount', '4'), ('items', 'cond.anyItems[]')]"  # Arruns: any 4 items
    # Ciara Tógáil: the three racing specialists, all of them on her island
    ciara = text(156717)
    assert ciara.startswith("cond.itemUsedAll") and ciara.endswith("cond.onItemIsland[]")
    assert ciara.count(";") == 2 and "159708" not in ciara
    assert text(41350).endswith("cond.onItemIsland[]")  # Dorian: Health on his island


def test_achievement_conditions(wiki: WikiData) -> None:
    data = wiki.achievements
    assert len(data["sets"]) >= 14
    by_guid = {a["guid"]: a for a in data["achievements"]}
    lines = _describer(data).lines(by_guid[80641]["trigger"])  # "Cover 70 % of an island with farm fields"
    assert len(lines) == 1 and lines[0].pools, "the farm field coverage only counts the farms of a pool"
    pool = lines[0].pools[0]
    assert len(data["assets"][str(pool)]["members"]) >= 10
    # sub triggers (all) and "one of" groups
    first = _describer(data).lines(by_guid[43806]["trigger"])
    assert any(line.text.startswith("cond.oneOf") for line in first)


def test_variable_quests() -> None:
    quests = [
        {
            "guid": 1,
            "nodes": [
                {"actions": [{"type": "ActionModifyVariable", "props": {"ActionModifyVariable": {"VariableName": "Achievement_X"}}}]}
            ],
        }
    ]
    assert variable_quests(quests) == {"Achievement_X": [1]}
    assert duration({"$time": 1020.0}) == "17 min" and duration({"$time": 86400.0}) == "24 h"


def test_fertility_sets(wiki: WikiData) -> None:
    sets = wiki.fertility_sets["sets"]
    starters = [s for s in sets if s["slot"] == "1" and "Roman" in s["regions"] and "High" in s["resourceAmounts"]]
    assert len(starters) == 1
    assert all(str(g) in wiki.fertility_sets["pools"] or str(g) in wiki.fertility_sets["fertilities"] for g in starters[0]["entries"])


def test_pages_build() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from paxplanner.i18n import fold

    app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    wiki = WikiTab(ctx, Icons(ctx.data))
    for key in WikiTab.PAGES:
        assert wiki.page(key) is not None
    items = wiki.page("items")
    items.search.setText("54025")
    app.processEvents()
    assert items.search_timer.isActive(), "typing doesn't filter on every key press"
    items.search_timer.timeout.emit()
    assert items.table.rowCount() == 1 and items.current == 54025
    items.search.setText("41350")
    items.search_timer.timeout.emit()
    assert items.current == 41350, "the details follow the filtered list"
    # the search ignores accents: the folded form of a name finds it
    accented = next(i for i in items.items if fold(ctx.i18n.loca(i)) != ctx.i18n.loca(i).casefold())
    items.search.setText(fold(ctx.i18n.loca(accented)))
    items.search_timer.timeout.emit()
    assert any(items.table.item(r, 0).data(Qt.ItemDataRole.UserRole + 1) == accented["guid"] for r in range(items.table.rowCount()))


def test_city_status_game_value() -> None:
    """The romanization blends the sets (0 % regional, 50 % mixed, 100 % Roman), plus the progress to the next status.
    Checked against two Aegyptus islands in the game (the user's readings, values rounded to one decimal)."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.model import city_status as cs
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_city_status import CityStatusView

    assert cs.set_weights(0.26) == {"Regional": 0.48, "Mixed": 0.52}
    weights = cs.set_weights(0.55)
    assert abs(weights["Mixed"] - 0.9) < 1e-9 and abs(weights["Roman"] - 0.1) < 1e-9
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    statuses = ctx.data.city_status["Egyptian"]
    readings = [
        # status index, inhabitants, romanization, values shown in the game
        (11, 21471, 0.26, {"Happiness": -12.9, "Health": -5.0, "FireSafety": -2.3, "Belief": 15.6, "Knowledge": 11.8, "Prestige": 8.4}),
        (10, 18816, 0.55, {"Happiness": -14.7, "Health": -4.9, "FireSafety": -3.5, "Belief": 14.1, "Knowledge": 13.0, "Prestige": 7.7}),
    ]
    for index, inhabitants, romanization, shown in readings:
        status, upcoming = statuses[index], statuses[index + 1]
        values = cs.game_values(status, upcoming, cs.progress(status, upcoming, inhabitants), "Egyptian", romanization)
        for attribute, value in shown.items():
            assert abs(values[attribute] - value) < 0.1, (index, attribute, values[attribute], value)

    # the wiki page shows the same in its "in game" columns (row of the current status)
    view = CityStatusView(ctx, Icons(ctx.data))
    egypt = next(i for i, r in enumerate(view.regions) if r["id"] == "Egyptian")
    view.region_tabs.set_current(egypt)
    view.difficulty.setCurrentIndex(max(0, view.difficulty.findData(ctx.engine().difficulty_choice("NegativeCityStatusAttributes"))))
    view.romanization.setValue(55)
    view.population.setValue(18816)
    current, _ = view.current(statuses)
    assert current == 10
    cell = view.table.item(2 + current, view.table.columnCount() - 5)  # in-game group, Knowledge
    assert cell is not None and cell.text() == "13"


def test_item_catalogue_details(wiki: WikiData) -> None:
    items = {i["guid"]: i for i in wiki.items["items"]}
    assert 182642 not in items, "helper items (NonSocketable) are left out"
    grapes = items[144850]
    assert grapes["barterPrice"]["amount"] == round(grapes["tradePrice"] * 0.25 / 42)
    assert any(line["text"]["english"].startswith("Additional fertility: Grape") for line in grapes["effect"]["buffs"][0]["lines"])
    assert all(s.get("chance") is None or s["chance"] > 0 for i in items.values() for s in i["sources"])


def test_round3_data(wiki: WikiData) -> None:
    """Item origins, area effects once, fertility lines of DLC items, the emperor's relation zones."""
    items = {i["guid"]: i for i in wiki.items["items"]}
    ui = wiki.items["uiTexts"]
    assert ui["origins"]["base"]["loca"]["english"] == "Base Game"
    assert all(ui["origins"][f"DLC0{n}"]["icon"] for n in (1, 2, 3))
    assert ui["keywords"]["areaEffect"]["english"] == "Area Effect"
    assert ui["reputationZones"]["EffortZone"]["loca"]["english"] == "Supporter"
    # the area effect is listed once (as the functional effect), not again among the buff's own lines
    lupus = items[71438]["effect"]["buffs"][0]
    assert lupus["functional"] and not any("Area Effect" in line["text"]["english"] for line in lupus["lines"])
    # DLC01 specialists with an added fertility but no explicit percentage
    shells = items[145260]["effect"]["buffs"][0]["lines"]
    assert [line["kind"] for line in shells] == ["AddedFertility"]
    # extra goods name their product
    assert any(line.get("product") for b in items[156677]["effect"]["buffs"] for line in b["lines"])
    # the condition of an emperor's-favour boost names the game's relation zones
    describer = Describer(lambda key, **kw: f"{key}:{kw}", str, lambda _: [], zone=lambda z: ui["reputationZones"][z]["loca"]["english"])
    lines = describer.lines(items[175089]["boost"]["condition"])
    assert "Supporter" in lines[0].text and "Favourite" in lines[0].text


def test_one_of_with_equal_lines(wiki: WikiData) -> None:
    """Crook and Flail: the three Aba variants of the "one of" group read the same - one line, no "one of"."""
    data = wiki.achievements
    trigger = next(a for a in data["achievements"] if a["guid"] == 175004)["trigger"]
    lines = _describer(data).lines(trigger)
    assert not any(line.text.startswith("cond.oneOf") for line in lines)
    assert sum("Aba" in line.text for line in lines) == 1
    assert len({line.depth for line in lines}) == 1


def test_religion_data() -> None:
    data = GameData()
    lines = data.patron_effect_lines
    thoth = [line["text"]["english"] for line in lines[153812]]
    assert thoth == ["This island gains Income based on its Knowledge", "This island gains Prestige based on its Knowledge"]
    assert [(line["text"]["english"], line["value"]) for line in lines[43620]][-1] == ("Base Productivity", "+50%")
    isis = data.patrons[153578]["unlockDetails"]["153592"]
    assert {line["kind"] for effect in isis["effects"] for line in lines[effect]} >= {"Attribute.Population", "Attribute.Prestige"}
    silo = data.patrons[80861]["unlockDetails"]["77954"]
    assert silo["inputs"] and silo["cycleTime"] > 0


def test_religion_and_fertility_pages() -> None:
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_fertility import FertilityView
    from paxplanner.ui.wiki_religion import ReligionView

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    religion = ReligionView(ctx, Icons(ctx.data))
    sobek = ctx.data.effects[ctx.data.patrons[153802]["localEffects"][0]["effect"]]
    chains, rest = religion.chains({g for g in sobek["targets"] if g in ctx.data.factories})
    beer = next(c for c in chains if any(ctx.name(p) == "Beer" for p in c[0]))
    assert [ctx.name(g) for g in beer[1]] == ["Barley Farm", "Malthouse", "Brewery"], "raw material first"
    # only complete chains: every building buffed (apart from the coal)
    assert all(g in sobek["targets"] for _, chain, _ in chains for g in chain)
    assert "Barley Farm (Floodplain)" not in [ctx.name(g) for g in rest], "alternative producers belong to their chain"
    vulcan = ctx.data.effects[ctx.data.patrons[144800]["localEffects"][0]["effect"]]
    vulcan_chains, vulcan_rest = religion.chains({g for g in vulcan["targets"] if g in ctx.data.factories})
    assert vulcan_chains == [] and "Iron Mine" in [ctx.name(g) for g in vulcan_rest]
    fertility = FertilityView(ctx, Icons(ctx.data), WikiData(ctx.data.directory))
    assert [fertility.fertility_name(g) for g in fertility.normal_only("Egyptian")] == ["Gold Ore Deposit"]
    assert fertility.normal_only("Roman") == []


def test_round5_lines(wiki: WikiData) -> None:
    """Lines that name a product / need / fertility carry it (icon in front of its name); new buff types arrive."""
    from paxplanner.context import AppContext
    from paxplanner.ui.wiki_common import line_html

    items = {i["guid"]: i for i in wiki.items["items"]}

    def lines(guid: int) -> list[dict]:
        found: list[dict] = []

        def walk(effect: dict | None) -> None:
            for buff in (effect or {}).get("buffs") or []:
                found.extend(buff.get("lines") or [])
                walk(buff.get("functional"))

        walk(items[guid]["effect"])
        walk(items[guid].get("heroic"))
        return found

    kinds = {line.get("kind") for line in lines(160063)}
    assert {"BuffFestivalDuration", "Attribute.Prestige"} <= kinds
    request = next(line for line in lines(160534) if line.get("kind") == "BuffResidenceAdditionalNeedDemand")
    assert request["productLoca"]["english"] == "Roast Beef"
    consumption = next(line for line in lines(160084) if line.get("kind") == "BuffConsumptionModifier")
    ctx = AppContext()
    ctx.set_language("english")
    assert "Bread" in line_html(ctx, consumption) and "-20%" in line_html(ctx, consumption)
    assert any(line.get("kind") == "BuffFactoryInput" for line in lines(160057))


def test_epona_single_buildings() -> None:
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_religion import ReligionView

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    religion = ReligionView(ctx, Icons(ctx.data))
    epona = ctx.data.effects[ctx.data.patrons[80861]["localEffects"][0]["effect"]]
    chains, rest = religion.chains({g for g in epona["targets"] if g in ctx.data.factories})
    assert chains == [] and rest, "single buildings are no production chains"


def test_hall_of_fame_page() -> None:
    """Fame from solved achievements, spent on owned rewards; a tier opens after its tier cost was spent."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_hall_of_fame import HallOfFameView

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    data = WikiData(ctx.data.directory)
    gold = next(a["guid"] for a in data.achievements["achievements"] if a.get("difficulty") == "Gold")
    ctx.settings["wiki_achievements_solved"] = [gold]
    ctx.settings["hall_of_fame_owned"] = []
    view = HallOfFameView(ctx, Icons(ctx.data), data)
    assert view.earned() == 50 and view.spent() == 0
    assert view.regions[0] == "Roman" and not view.unlocked(1)
    view._toggle(90950)  # Shipboard Scorpiones, 20
    view._toggle(69427)  # Statue Fountain, 15
    view._toggle(69429)  # Cobbled Mosaic, 15
    assert view.spent() == 50 and view.unlocked(1)
    # community challenges (served online, not in the game files): completed local ones give 10 fame, global ones 50
    view.community["local"].setValue(3)
    view.community["global"].setValue(1)
    assert ctx.settings["hall_of_fame_community"] == {"local": 3, "global": 1}
    assert view.community_fame() == 80 and view.achievement_fame() == 50 and view.earned() == 130
    ctx.settings["hall_of_fame_community"] = {"local": "junk", "global": 2}
    assert view.earned() == 150
    ctx.settings["hall_of_fame_community"] = 40  # not counts: nothing
    assert view.earned() == 50


def test_island_atlas(wiki: WikiData) -> None:
    """Island atlas and map templates: every island has its values, the template averages match the atlas sheets."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_atlas import AtlasView, MapTemplatesPage, size_averages, terciles, total_tiles

    data = wiki.island_atlas
    islands = data["islands"]
    regions = {i["region"] for i in islands}
    assert regions == {"Roman", "Celtic", "Egyptian"}
    assert all(i["manual"] for i in islands if i["region"] != "Egyptian"), "every Latium / Albion island has atlas values"
    small = next(i for i in islands if i["file"] == "roman_island_small_01")
    assert small["auto"]["coasts"] == 1 and small["manual"]["coasts"] == 1
    assert sum(small["auto"]["slots"]["mountain"].values()) == 3
    colours = terciles(islands, total_tiles)
    assert len({colours[i["file"]] for i in islands if i["region"] == "Roman" and i["size"] == "Large"}) == 3
    # the atlas sheets: Corners Large (Latium, base game) and Archipelago Large (Albion)
    averages = size_averages(islands, with_dlc01=False)
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    page = MapTemplatesPage(ctx, Icons(ctx.data), data)
    corners = next(t for t in data["templates"] if t["region"] == "Roman" and "Corners" in t["name"] and t["islandSize"] == "Large")
    assert round(page.average_tiles("Roman", page.counts(corners), False)) == 417508
    archipelago = next(t for t in data["templates"] if t["region"] == "Celtic" and "Default" in t["name"] and t["islandSize"] == "Large")
    assert round(page.average_tiles("Celtic", page.counts(archipelago), False)) == 244463
    assert averages[("Roman", "XL")] > averages[("Roman", "Large")]
    egypt = next(t for t in data["templates"] if t["region"] == "Egyptian")
    assert sum(page.counts(egypt).values()) == 18, "the 18 fertile Aegyptus islands"
    assert page.egypt_tiles("Small") < page.egypt_tiles("Large"), "smaller island sizes use the smaller versions"
    # the campaign's maps: the last tab, without the island size option; Latium with and without Prophecies of Ash
    page.type_tabs.set_current(len(page.types))
    assert page.is_campaign() and page.size_tabs.isHidden()
    latium = page.columns["Roman"]
    assert [template.get("campaign") for _, template in latium.variants] == [None, True]  # the enlarged one first
    # 13 random slots and the three player islands (one large, two medium)
    assert page.counts(page.campaign["Celtic"]) == {"Large": 5, "Medium": 7, "Small": 4}
    page.type_tabs.set_current(0)
    assert not page.is_campaign() and not any(t.get("campaign") for _, t in latium.variants)
    AtlasView(ctx, Icons(ctx.data), data)


def test_coverage_radius_and_break_even() -> None:
    """Production buildings reach a circle around their centre; the table says how many residences pay for the footprint."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.model.coverage import coverage
    from paxplanner.ui.hub_tab import region_combo
    from paxplanner.ui.public_view import PublicBuildingsView
    from paxplanner.ui.widgets import Icons

    small, large = coverage(0, 3, 3, 7, 4, 4, 10.0), coverage(0, 3, 3, 7, 4, 4, 28.0)
    assert 0 < small.houses < large.houses and large.radius == 28.0
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    icons = Icons(ctx.data)
    view = PublicBuildingsView(ctx, icons, lambda: region_combo(ctx, icons))
    view.refresh()  # hidden, the page computes only when shown
    rows = {row.name: row for row in view._rows if row is not None and row.item is None}
    assert view.tier.currentData() is not None
    circles = [row for row in rows.values() if row.circle]
    assert circles and all(row.bonus == 0 for row in circles), "nothing enlarges a production building's circle"
    assert any(not row.circle and row.residents > 0 and "Shrine" in row.name for row in rows.values()), "shrines are listed"
    column = 8
    for index, row in enumerate(view._rows):
        item = view.table.item(index, column)
        if row is None:
            continue  # a group's title
        assert item is not None
        if row.residents > 0:
            instead = row.width * row.height / 9 * view._residents_per_house(view.tier.currentData())
            needed = int(item.text())
            assert (needed - 1) * row.residents <= instead < needed * row.residents
        else:
            assert item.text() == "–"


def test_coverage_centre_rule_and_rotation() -> None:
    """A radius counts residences whose centre lies in the circle; the better rotation of a building is reported."""
    from paxplanner.model.coverage import best_coverage, coverage

    result = coverage(0, 3, 3, 7, 4, 4, 6.0)
    cx, cy = 1 + 4 / 2, 1 + 4 / 2
    for x, y, w, h, supplied in result.house_rects:
        assert supplied == ((x + w / 2 - cx) ** 2 + (y + h / 2 - cy) ** 2 <= 36.0)
    # the grid is not square: 4 x 20 and 20 x 4 can differ, the best one is taken
    one, other = coverage(12, 3, 3, 7, 4, 20), coverage(12, 3, 3, 7, 20, 4)
    assert one.houses != other.houses
    best = best_coverage(12, 3, 3, 7, 4, 20)
    assert best.houses == max(one.houses, other.houses) == best_coverage(12, 3, 3, 7, 20, 4).houses
    assert best.building[2:] == ((4, 20) if one.houses > other.houses else (20, 4))


def test_coast_rating_is_the_plain_number_of_tiles() -> None:
    from paxplanner.ui.wiki_atlas import coast_score

    auto = {"coastLine": 50}
    assert coast_score({"auto": auto, "manual": {"coastTiles": 100, "deadTiles": True, "diagonal": True}}) == 100
    assert coast_score({"auto": auto}) == 50


def test_festivals_and_rivals_data() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData

    ctx = AppContext()
    wiki = WikiData(ctx.data.directory)
    festivals = wiki.festivals["festivals"]
    assert festivals and all(f["loca"] and f["seconds"] > 0 for f in festivals)
    kinds = {f["trigger"]["kind"] for f in festivals}
    assert {"attribute", "deity", "war", "monument"} <= kinds and "other" not in kinds
    assert all(f["options"] and f["rewards"] for f in festivals)
    data = wiki.rivals
    assert len(data["emperors"]) >= 3 and len(data["rivals"]) >= 7
    for rival in data["rivals"]:
        assert rival["portrait"] and rival["defeatItem"] and rival["trades"]
        assert any(r["value"] > 0 for r in rival["reasons"]) and any(r["value"] < 0 for r in rival["reasons"])
        for direction in rival["romanization"].values():
            assert ctx.t(f"rival.romanization.{direction}") != f"rival.romanization.{direction}"
    assert sum(1 for rival in data["rivals"] if rival["alliance"]) >= 7
    for emperor in data["emperors"]:
        assert {z["zone"] for z in emperor["zones"]} <= set(data["zones"])
        # a reputation consequence names what it changes, with its value
        assert any(line["value"] for zone in emperor["zones"] for line in zone["effects"])


def test_public_buildings_slot_and_research_rows() -> None:
    """A building on a fixed slot only shows its break-even; an effect that comes from research leads there."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.ui.hub_tab import region_combo
    from paxplanner.ui.public_view import PublicBuildingsView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    icons = Icons(ctx.data)
    view = PublicBuildingsView(ctx, icons, lambda: region_combo(ctx, icons))
    view.tier.setCurrentIndex(view.tier.count() - 1)
    view.refresh()  # hidden, the page computes only when shown
    rows = {row.name: (i, row) for i, row in enumerate(view._rows) if row is not None and row.item is None}
    index, glass = rows["Glass Smelter"]
    assert glass.slot and view.table.item(index, 2).text() == "–" and view.table.item(index, 8).text() != "–"
    assert view.tier.minimumWidth() > view.tier.fontMetrics().horizontalAdvance(view.tier.currentText())
    _, porridge = rows["Porridge Stand"]
    assert porridge.tech in ctx.data.techs and not porridge.slot
    emitted: list[int] = []
    ctx.openResearchTech.connect(emitted.append)
    index, _ = rows["Porridge Stand"]
    from PySide6.QtWidgets import QPushButton

    holder = view.table.cellWidget(index, view.STATS_COLUMN)
    holder.findChild(QPushButton).click()
    assert emitted == [porridge.tech]
    # grouped: public buildings, wonders, shrines, production buildings, through items, further buildings; each group
    # under its title
    from paxplanner.ui.public_view import ITEMS, PRODUCTION, PUBLIC, SHRINES, WONDERS

    groups = [row.group for row in view._rows if row is not None]
    assert groups == sorted(groups) and {PUBLIC, WONDERS, SHRINES, PRODUCTION, ITEMS} <= set(groups)
    titles = [i for i, row in enumerate(view._rows) if row is None]
    assert len(titles) == len(set(groups)) and view._rows[0] is None
    assert view.table.item(titles[0], 0).text() == ctx.t("public.groupPublic")
    by_guid = {row.guid: row for row in view._rows if row is not None and row.item is None}
    assert by_guid[3621].group == WONDERS and by_guid[3527].group == PUBLIC  # Amphitheatre, Market
    # items that give the buildings they sit in a residents radius: Iphitus of Iolia for the Clothiers
    spinner = next(row for row in view._rows if row is not None and row.item == 160048 and row.guid == 3187)
    assert spinner.group == ITEMS and spinner.residents == 1.0 and spinner.circle
    # an item in a public building or shrine reaches along the streets like the building (Semias in a Tavern)
    tavern = next(row for row in view._rows if row is not None and row.item == 160534)
    assert not tavern.circle and tavern.bonus >= 0
    # a deity's effect leads to its Religion page (Vulcan: Furnace, Goldsmith)
    assert any(row is not None and row.patron in ctx.data.patrons for row in view._rows)


def test_production_chains_boost_choice() -> None:
    """The chains' boost choice: what is changed there stays on a copy, the plan's island keeps its values."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.model.project import IslandPlan
    from paxplanner.ui.hub_tab import ChainView, session_for_region
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    island = IslandPlan(name="mine", session=session_for_region(ctx, "Roman"))
    ctx.plan.islands.append(island)
    view = ChainView(ctx, Icons(ctx.data))
    assert view.boosts.findData(f"island:{island.id}") >= 0
    view.boosts.setCurrentIndex(view.boosts.findData(f"island:{island.id}"))
    assert view.island() is not island and view.island().name == "mine"
    factory = next(iter(ctx.data.factories))
    view.island().factory(factory).manual_productivity = 50.0
    assert factory not in island.factories
    view._reset_boosts()
    assert factory not in view.island().factories
    view.boosts.setCurrentIndex(view.boosts.findData("none"))
    assert view.island().name == "hub" and view.engine().plan.techs == []


def test_game_text_keeps_tags_and_escapes_ampersands() -> None:
    from paxplanner.ui.wiki_common import game_text

    assert game_text("<i>Rome</i> & more") == "<i>Rome</i> &amp; more"
    assert game_text("one   two\n   \nthree &amp; four") == "one two<br>three &amp; four"


def test_festival_costs_and_rival_details() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData

    ctx = AppContext()
    wiki = WikiData(ctx.data.directory)
    festival = next(f for f in wiki.festivals["festivals"] if f["guid"] == 99767)
    pay, goods, postpone = festival["options"]
    assert pay["amount"] == 2500 and not pay["perPrice"]
    assert goods["amount"] == 75 and goods["scaling"] == 5 and goods["perPrice"]
    factors = wiki.festivals["costFactors"]
    assert factors["EndGame"] == {"goods": 7, "money": 9} and factors["EarlyGame"]["goods"] == 0
    assert postpone["amount"] == 0
    assert festival["effects"][0]["targets"] and festival["effects"][0]["buffs"][0]["lines"]
    data = wiki.rivals
    rivals = {r["name"]: r for r in data["rivals"]}
    tarragon = next(r for r in data["rivals"] if r["guid"] == 31100)
    assert tarragon["patron"]["loca"]["english"] == "Ceres"
    assert any(i["loca"]["english"].startswith("Zeno Salvia") for i in tarragon["allianceItems"])
    assert rivals and sum(1 for reason in tarragon["reasons"] if reason["conditions"]) > len(tarragon["reasons"]) / 2
    calidus = next(e for e in data["emperors"] if e["guid"] == 31637)
    julia = next(e for e in data["emperors"] if e["guid"] == 31722)
    assert calidus["traits"]["Ruthless"] == 5 and julia["traits"]["Ruthless"] == -5
    assert calidus["exclusiveRequests"] and not set(calidus["exclusiveRequests"]) & set(julia["requests"])
    for trait in {*calidus["traits"], *julia["traits"]}:
        assert ctx.t(f"rival.trait.{trait}") != f"rival.trait.{trait}"


def test_festival_interval_and_cost_match_the_game() -> None:
    """The game's tooltips: ~4 h 14 min at Belief 981, ~19 h at Happiness 86; a Cerealia asked for 3 Beer."""
    from paxplanner.model.wiki import decision_cost, festival_interval, interval_text
    from paxplanner.ui.wiki_festivals import goods_amount

    belief = festival_interval(250_000, 981)
    happiness = festival_interval(100_000, 86)
    assert belief is not None and interval_text(belief) == "4 h 14 min"
    assert happiness is not None and interval_text(happiness).startswith("19 h")
    assert interval_text(3000) == "2 d 2 h"
    assert festival_interval(100_000, -5) is None and festival_interval(100_000, 0) is None
    assert goods_amount(decision_cost(75, 5, 0), 20) == 3  # Cerealia, early: 3 Beer
    assert goods_amount(decision_cost(75, 5, 7), 28) == 96  # Stata Mater, end of the game: 96 Amphorae
    assert decision_cost(2500, 1, 9) == 25_000  # ... or 25k coins
    assert goods_amount(75, 88) == 1  # at least one


def test_festival_targets_link_their_pools() -> None:
    from PySide6.QtWidgets import QApplication, QLabel

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("festivals")
    for row in range(page.list.count()):
        if page.list.item(row).data(256) == 99960:  # Cerealia
            page.list.setCurrentRow(row)
    bread = 50235
    links = [lb for lb in page.findChildren(QLabel) if f"pool:{bread}" in lb.text()]
    assert links
    entries = page.pools.entries(bread)
    # the bakeries of the three regions in one line, each region with its icon
    assert len(entries) == 1 and entries[0].count("icon_2d_region") >= 3 and "Asset Pool" not in links[0].text()


def test_emperor_titles_and_decisions() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QToolButton

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("rivals")
    calidus = next(e for e in page.emperors if e["guid"] == 31637)
    shown = {t["state"] for t in calidus["titles"] if (page.zones.get(t["state"]) or {}).get("loca")}
    assert shown == {"Rebellion", "ProConsul", "Consul"}
    for row in range(page.list.count()):
        if page.list.item(row).data(256) == 31637:
            page.list.setCurrentRow(row)
    texts = [lb.text() for lb in page.findChildren(QLabel)]
    assert any("Exemption from Island Settlement fees" in text for text in texts)
    assert any("cannot be granted" in text for text in texts)
    assert any("Island Settlement Costs" in text for text in texts) and not any("Decrease Settling Cost" in text for text in texts)
    # an arrow opens a trait's decisions, those of a quest with a button to it
    arrow = next(b for b in page.findChildren(QToolButton) if b.isEnabled())
    before = len(page.findChildren(QPushButton))
    arrow.click()
    assert arrow.arrowType() == Qt.ArrowType.DownArrow and len(page.findChildren(QPushButton)) > before
    # the region limits
    rivals = {r["guid"]: r for r in page.rivals}
    assert rivals[31099]["forbiddenRegions"] == ["Celtic"] and set(rivals[31102]["forbiddenRegions"]) == {"Roman", "Egyptian"}
    for row in range(page.list.count()):
        if page.list.item(row).data(256) == 31102:
            page.list.setCurrentRow(row)
    assert any("Settles only in" in lb.text() and "Albion" in lb.text() for lb in page.findChildren(QLabel))


def test_rival_page_lists_main_quests() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("rivals")
    for rival in page.rivals:
        assert page.main_quests(rival["guid"]), rival["name"]
    # every person can be shown (reasons with their conditions, traits, zones)
    for row in range(page.list.count()):
        page.list.setCurrentRow(row)
    # a click on a festival's reward opens the item
    festivals = wiki.page("festivals")
    item = next(i for r in festivals.festivals[0]["rewards"] for i in r["items"])
    festivals.open_item(item["guid"])
    assert wiki.page("items").current == item["guid"]


def test_aegyptus_tiles_rated_by_hand() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_atlas import GOOD, MIDDLE
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    wiki = WikiTab(ctx, Icons(ctx.data))
    colours = wiki.page("atlas").stack.widget(0).tile_colours
    prefix = "egypt_dlc_03_valley_large_"
    assert colours[prefix + "03"] == MIDDLE and colours[prefix + "09"] == MIDDLE
    assert colours[prefix + "06"] == GOOD and colours[prefix + "07"] == GOOD


def test_atlas_uses_the_reference_colours() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData
    from paxplanner.ui.wiki_atlas import BAD, GOOD, MIDDLE, rated

    ctx = AppContext()
    islands = WikiData(ctx.data.directory).island_atlas["islands"]
    by = {(i["region"], i["short"]): i for i in islands}
    large = by[("Roman", "large_05")]
    assert rated(large, "total", GOOD) == BAD and rated(large, "coast", GOOD) == MIDDLE and rated(large, "build", GOOD) == BAD
    swampless = by[("Celtic", "small_02")]
    assert rated(swampless, "land", BAD) == GOOD and rated(swampless, "swamp", BAD) is None
    # islands the reference does not rate keep the computed colour
    assert rated(by[("Egyptian", "large_01")], "total", MIDDLE) == MIDDLE


def test_festival_targets_keep_each_building_once() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData

    ctx = AppContext()
    source = WikiData(ctx.data.directory).festivals
    festivals = {f["guid"]: f for f in source["festivals"]}
    assert len(festivals[99964]["effects"][0]["targets"]) == 4  # Cernunnalia: three chains and the charcoal burners
    assert len(festivals[99965]["effects"][0]["targets"]) == 3  # Quinquatria: two chains and the limestone quarry
    mars = festivals[99916]
    assert mars["effects"][0]["buffs"][0]["lines"][0]["text"]["english"].startswith("Increases Melee Attack")


def test_emperor_rebellion_waves() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData

    ctx = AppContext()
    emperor = next(e for e in WikiData(ctx.data.directory).rivals["emperors"] if e["guid"] == 31637)
    waves = emperor["rebellion"]["waves"]
    assert len(waves) == 9 and waves[0]["seconds"] == 1500
    assert sum(u["amount"] for u in waves[0]["troops"]) == 21 and sum(u["amount"] for u in waves[8]["troops"]) == 45
    assert all(u["loca"] for wave in waves for u in wave["warships"] + wave["landing"])


def test_hall_of_fame_has_aegyptus() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData

    ctx = AppContext()
    data = WikiData(ctx.data.directory).hall_of_fame
    region = next(r for r in data["layout"]["regions"] if r["id"] == "Egyptian")
    assert [sum(t["cost"] for t in tier["tiles"]) for tier in region["tiers"]] == [180, 270, 360]
    assert region["unlocks"][:2] == [75, 200]
    for tier in region["tiers"]:
        cells = [(t["col"] + x, t["row"] + y) for t in tier["tiles"] for x in range(t["w"]) for y in range(t["h"])]
        assert len(cells) == len(set(cells)) and all(0 <= c < 5 and 0 <= r < 3 for c, r in cells)
        assert all(str(t["card"]) in data["cards"] for t in tier["tiles"])


def test_building_materials_reach_the_in_game_comparison() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.model.project import IslandPlan
    from paxplanner.ui.progress_view import COL_GOOD, COL_PLANNED, ProgressView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Roman")
    concrete = next(p for p in ctx.data.construction_materials if ctx.name(p) == "Concrete")
    island = IslandPlan("Quarry", session, materials={concrete: 3}, materials_on=True)
    ctx.plan.islands.append(island)
    view = ProgressView(ctx, Icons(ctx.data))
    view.fill(island, ctx.engine().solve()[island.id])
    rows = {
        view.tree.topLevelItem(i).text(COL_GOOD): view.tree.topLevelItem(i).text(COL_PLANNED) for i in range(view.tree.topLevelItemCount())
    }
    assert rows["Concrete"] == "3" and len(rows) > 1


def test_atlas_ratings_of_the_rest_of_latium_and_aegyptus() -> None:
    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData
    from paxplanner.ui.wiki_atlas import BAD, EGYPT_RATED, GOOD, MIDDLE, rated, with_copies

    ctx = AppContext()
    by = {(i["region"], i["short"]): i for i in WikiData(ctx.data.directory).island_atlas["islands"]}
    assert rated(by[("Roman", "extralarge_01")], "total", GOOD) == BAD
    assert rated(by[("Roman", "extralarge_04")], "build", GOOD) == MIDDLE
    assert rated(by[("Roman", "dlc01_continental_01")], "coast", BAD) == GOOD
    assert EGYPT_RATED["riverbank"]["egypt_dlc_03_valley_large_04"] == MIDDLE
    assert EGYPT_RATED["coast"]["egypt_dlc_03_valley_medium_04"] == BAD
    assert EGYPT_RATED["coast"]["egypt_dlc_03_valley_medium_02"] == GOOD  # second coast since game update 3.0.1
    small = {"egypt_dlc_03_valley_small_04": MIDDLE}
    assert with_copies(small)["egypt_dlc_03_valley_small_04_layer01"] == MIDDLE


def test_public_view_splendour_and_paved_roads() -> None:
    from PySide6.QtWidgets import QApplication, QComboBox

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.ui.hub_tab import region_combo
    from paxplanner.ui.public_view import PAVED_RANGE, PublicBuildingsView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    icons = Icons(ctx.data)
    view = PublicBuildingsView(ctx, icons, lambda: region_combo(ctx, icons))
    assert isinstance(view.roads, QComboBox)
    region = "Roman"
    view.region.setCurrentIndex(view.region.findData(region))
    level = view.tier.itemData(view.tier.count() - 1)
    residence = ctx.data.residence_by_level[level]
    amphitheatre = 3621
    rows = {r.guid: r for r in view._rows_for(region, level, residence, 3, 3) if r.item is None}
    base = rows[amphitheatre]
    view.splendour[amphitheatre].setValue(10)
    rows = {r.guid: r for r in view._rows_for(region, level, residence, 3, 3) if r.item is None}
    assert rows[amphitheatre].residents > base.residents  # rank X: +4 for everything in range, +1 for the supplied
    view.splendour[amphitheatre].setValue(0)
    view.roads.setCurrentIndex(1)
    rows = {r.guid: r for r in view._rows_for(region, level, residence, 3, 3) if r.item is None}
    assert rows[amphitheatre].distance == pytest.approx(base.distance * PAVED_RANGE)
    view.roads.setCurrentIndex(0)


def test_public_view_controls_layout() -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.ui import theme
    from paxplanner.ui.hub_tab import region_combo
    from paxplanner.ui.public_view import PublicBuildingsView
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    icons = Icons(ctx.data)
    view = PublicBuildingsView(ctx, icons, lambda: region_combo(ctx, icons))
    view.setStyleSheet(theme.stylesheet())
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    view.resize(1900, 900)
    view.show()
    view.region.setCurrentIndex(view.region.findData("Roman"))
    app.processEvents()

    def middle(widget: QWidget) -> int:
        return widget.mapTo(view, QPoint(0, 0)).y() + widget.height() // 2

    # the discoveries' checkbox sits at the height of the dropdowns
    assert abs(middle(view.use_techs) - middle(view.roads)) <= 1
    # all splendour boxes share a line of their own, below the other controls
    shown = [spin for guid, spin in view.splendour.items() if view.splendour_groups[guid].isVisible()]
    assert len(shown) == 2
    assert len({middle(spin) for spin in shown}) == 1
    assert middle(shown[0]) > middle(view.roads) + view.roads.height()
    view.close()


def test_quest_decisions_scale_unless_fixed() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None

    from paxplanner.context import AppContext
    from paxplanner.model.gamedata import MONEY
    from paxplanner.ui.quest_view import QuestExplorer
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    view = QuestExplorer(ctx, Icons(ctx.data))
    view._load()
    assert view.data is not None and view.data.cost_factors["EndGame"]["money"] == 9
    scaled = {"costScaling": 1.0, "costs": [{"asset": MONEY, "amount": 2500}]}
    assert view._cost_text(scaled, scaled["costs"][0]).endswith("25,000")
    fixed = {"costs": [{"asset": MONEY, "amount": 2500}]}
    assert view._cost_phases(fixed, fixed["costs"][0]) == {}
    variable = {"costScaling": 1.0, "costs": [{"asset": MONEY, "amount": "$Amount"}]}
    assert view._cost_phases(variable, variable["costs"][0]) == {}


def test_wiki_tab_order() -> None:
    from paxplanner.ui.wiki_tab import WikiTab

    assert WikiTab.PAGES == (
        "items",
        "atlas",
        "fertility",
        "religion",
        "cityStatus",
        "consumption",
        "festivals",
        "rivals",
        "seasons",
        "overflow",
        "quests",
        "achievements",
        "hallOfFame",
    )


def test_seasons_tables_fit_their_columns_with_the_theme_and_show_the_wanted_texts() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel

    from paxplanner.context import AppContext
    from paxplanner.ui import theme
    from paxplanner.ui.widgets import AutoRowsTable, Icons
    from paxplanner.ui.wiki_tab import WikiTab

    app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("seasons")
    theme.load_fonts()
    # the theme's fonts widen the columns only after the tables were built
    page.setStyleSheet(theme.stylesheet())
    page.setFont(theme.body_font(11))
    page.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    page.resize(1400, 900)
    page.show()
    app.processEvents()
    tables = page.findChildren(AutoRowsTable)
    for index in (0, 1):
        page.strip.set_current(index)
        app.processEvents()
        for table in tables:
            assert table.width() == table.horizontalHeader().length() + 2 * table.frameWidth(), table.horizontalHeaderItem(0).text()

    cells = {table.horizontalHeaderItem(0).text(): table for table in tables}
    soil = cells["Level"]
    assert [soil.item(row, 1).text().split(",")[0] for row in range(soil.rowCount())] == [
        "After the first eruption",
        "After the second eruption",
        "After the third eruption",
        "After the fourth eruption",
        "After the fifth eruption",
    ]
    assert "," not in soil.item(2, 1).text() and "," in soil.item(3, 1).text()  # the research opens levels 4 and 5
    setup = cells["Setting"]
    values = {setup.item(row, 1).text(): setup.item(row, 2).text() for row in range(setup.rowCount())}
    assert values["Regular"] == "Obsidian drops -50%"
    assert values["Easy"] == "Incident amount -50%"
    assert values["Hard"] == "Interval between tremors -75%, Intensity +125%"

    texts = [label.text() for label in page.findChildren(QLabel)]
    # a phase's or season's name isn't repeated above its effects
    assert not any(">Shemu (Harvest Season)</b>" in text or ">Akhet (Flood Season)</b>" in text for text in texts)
    for name in ("Obsidian Gathering", "Obsidian Mining", "Fertile Soil"):
        assert any(name in text and "Multiplied by the Volcanic Soil level, up to ×5" in text for text in texts), name
    assert not any("Ashfall" in text and "Multiplied" in text for text in texts)
    page.close()
    wiki.deleteLater()


def test_seasons_page_shows_timers_and_first_time_differences() -> None:
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import AutoRowsTable, Icons
    from paxplanner.ui.wiki_tab import WikiTab

    _app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("seasons")
    volcano, nile = ctx.data.volcanoes[0], ctx.data.seasons[0]
    dormant = volcano["phases"][0]
    assert dormant["duration"] == 455 and dormant["firstDuration"] == [90, 135] and dormant["maxAdded"] == 100
    assert volcano["firstRun"]["declinedMinutes"] == 30 and volcano["firstRun"]["eruptionTimerMinutes"] == 10
    assert volcano["phases"][1]["abort"]["phase"] == dormant["guid"]
    assert len(volcano["phases"][2]["unsellable"]) == 25
    assert nile["startDuration"] == 120 and [s["duration"] for s in nile["seasons"]] == [180, 120]
    texts = "\n".join(label.text() for label in page.findChildren(QLabel))
    assert "1:30 h" in texts and "2:15 h" in texts  # the first dormant phase
    assert "2:00 h" in texts and "×1.3" in texts  # the short first harvest, a farm's year
    assert "Missing" not in texts
    # effects name their target pools; hovering one lists its members
    assert "pool:" in texts
    pool = next(int(g) for g, entry in page.pools.assets.items() if entry.get("members"))
    assert page.pools.entries(pool)
    # the tables are as wide as their contents
    for table in page.findChildren(AutoRowsTable):
        assert table.width() == table.horizontalHeader().length() + 2 * table.frameWidth()
    # a storyline's button opens it
    opened: list[int] = []
    page.open_quest = opened.append
    page.rebuild()
    buttons = [b for b in page.findChildren(QPushButton) if b.text() and b not in page.strip.buttons]
    assert len(buttons) >= 16  # decision pools, first eruption, the Nile's story
    buttons[0].click()
    assert opened
    page.strip.set_current(1)
    assert page.stack.currentIndex() == 1
    wiki.deleteLater()


def test_bloom_counts_the_carried_over_time_in_the_calculator() -> None:
    from paxplanner.model.engine import Engine
    from paxplanner.model.gamedata import GameData
    from paxplanner.model.project import Plan

    data = GameData()
    config = data.volcanoes[0]
    phases = config["phases"]
    bloom = next(p for p in phases if p.get("addsOvertime"))
    # 60 + 22.5 of its own + (5 + 1 + 5) from Awakening, Eruption and Volcanic Winter
    assert Engine.default_phase_minutes(bloom, phases) == 93.5
    engine = Engine(data, Plan())
    assert engine.volcano_cycle_minutes(config) == 687.5
    assert engine.volcano_phase_weights(config)[bloom["guid"]] == 93.5 / 687.5


def test_consumption_page() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons, fmt
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("consumption")
    page.region_tabs.set_current(next(i for i, r in enumerate(page.regions) if r["id"] == "Roman"))
    factor = ctx.engine().consumption_factor
    tiers = {level["guid"]: needs for level, needs in page.rows("Roman")}
    sardines = next(row for row in tiers[1499] if row.need["guid"] == 2665)
    assert sardines.rate == pytest.approx(0.01785 * factor)
    # public buildings are listed too (they consume nothing), and the needs follow the game's categories
    market = next(row for row in tiers[1499] if row.need["guid"] == 2750)
    assert market.rate is None
    from paxplanner.ui.wiki_consumption import CATEGORY_ORDER, population_sources

    # Food first, then Public, Fashion, Household, Marvels, Culture
    categories = [CATEGORY_ORDER.index(row.need["category"]) for row in tiers[1496]]
    assert categories == sorted(categories) and categories[0] == 0
    assert any(row.buff_only for row in tiers[1499])
    assert "Plebeians" in page.upgrade_text(ctx.data.levels[1499])
    # when the needs unlock: the starting goods, the market at 20 Liberti; Plebeians carry them over
    assert sardines.unlock == {"level": 1499, "amount": 0.0} and market.unlock == {"level": 1499, "amount": 20.0}
    assert page.unlock_text(sardines)[0] == ctx.t("consumption.fromStart")
    assert page.unlock_text(market)[0].startswith("20 ")
    assert next(row for row in tiers[1496] if row.need["guid"] == 2750).unlock == market.unlock
    # through what provides the need: the Cistern with the aqueduct (150 Equites), item needs link their items and the
    # Pyramid project its quest
    assert next(row for row in tiers[1497] if row.need["guid"] == 68747).unlock == {"level": 1497, "amount": 150.0}
    roast_beef = next(row for row in tiers[1497] if row.need["guid"] == 173172)
    links = page.unlock_links(roast_beef)
    assert links and all(kind == "item" for kind, _ in links)
    priests = {level["guid"]: needs for level, needs in page.rows("Egyptian")}[150511]
    pyramid = next(row for row in priests if row.need["guid"] == 155858)
    # finishing the Egypt Sector Project (its storyline in the Quests page); the story's reward item is not repeated
    assert page.unlock_links(pyramid) == [("project", 152976)]
    assert "quest:154921" in page.unlock_html(pyramid) and "Pyramid Restorations" in page.unlock_html(pyramid)
    assert "item:175090" not in page.unlock_html(pyramid)

    def choose(guid: int) -> None:
        page.tiers.setCurrentRow(next(i for i in range(page.tiers.count()) if page.tiers.item(i).data(Qt.ItemDataRole.UserRole) == guid))

    # the chosen tier alone is shown
    choose(1499)
    page.houses.setValue(200)
    texts = [page.table.item(r, 0).text() for r in range(page.table.rowCount())]
    # the tier's needs, no other tier, a separator between two categories; its name above the column headers
    groups = len({row.need["category"] for row in tiers[1499]})
    assert len(texts) == len(tiers[1499]) + groups - 1 and len(page._separators) == groups - 1
    assert all(texts[r] == "" for r in page._separators) and ctx.i18n.loca(ctx.data.levels[1499]) in page.title.text()
    row = texts.index(ctx.i18n.loca(sardines.need))
    assert page.table.item(row, 2).text() == ctx.t("consumption.fromStart")
    assert page.table.item(row, 5).textAlignment() == int(Qt.AlignmentFlag.AlignCenter)
    assert page.table.item(row, 5).text() == fmt(0.01785 * factor * 200, 2)
    assert page.table.item(row, 6).text() == fmt(1 / (0.01785 * factor), 1)
    assert "icon" in page.table.cellWidget(row, 7).text()  # the attributes with their icons
    # the need consumption: the plan's setting first, then the game's options (Low = the base values)
    assert page.consumption.itemData(0) == "plan" and page.consumption.count() == 5
    page.consumption.setCurrentIndex(page.consumption.findData("Low"))
    assert page.table.item(row, 4).text() == fmt(0.01785, 4)
    # long unlock links (items with their quest) are not cut off
    choose(1497)
    widths = [page.table.cellWidget(r, 2).sizeHint().width() for r in range(page.table.rowCount()) if page.table.cellWidget(r, 2)]
    assert widths and page.table.columnWidth(2) >= max(widths)
    choose(1496)
    assert ctx.i18n.loca(ctx.data.levels[1496]) in page.title.text()
    # the overview: the most residents per residence of every region, from needs, buildings, research, patron,
    # splendour and (if ticked) items
    choose(0)
    assert page.table.columnCount() == 10 and page.overview_bar.isVisibleTo(page) and not page.tier_bar.isVisibleTo(page)
    names = [page.table.item(r, 0).text() if page.table.item(r, 0) else "" for r in range(page.table.rowCount())]
    patricians = names.index(ctx.i18n.loca(ctx.data.levels[1498]))
    assert int(page.table.item(patricians, 1).text()) == len(ctx.data.residence_by_level[1498]["needs"])
    assert "<img" in page.table.item(patricians, 1).toolTip()  # the needs, each with its icon
    needs = float(page.table.item(patricians, 2).text())
    most = float(page.table.item(patricians, 9).text())
    assert most > needs > 0
    assert "<img" in page.table.item(patricians, 4).toolTip()  # the buildings whose radius gives residents
    assert "Thermopolia" in page.table.item(patricians, 5).toolTip()  # +1 through the Porridge Stands
    residence = ctx.data.residence_by_level[1498]
    sources = population_sources(ctx.data, residence, "english")
    # every patron at the highest devotion: Ceres' Confarreatio at its last milestone
    assert sum(v for _, _, v in sources.patrons[43594]) == 7.0
    page.patron.setCurrentIndex(page.patron.findData(0))  # no patron
    assert float(page.table.item(patricians, 9).text()) == most - sources.patron()[1][0][2]
    page.patron.setCurrentIndex(page.patron.findData(-1))
    # the Amphitheatre's splendour counts once chosen, items only when ticked (each at its best)
    page.ranks[3621].setCurrentIndex(10)
    assert page.table.item(patricians, 7).text() == fmt(sources.splendour[3621][9][2], 0)
    assert float(page.table.item(patricians, 9).text()) == most + sources.splendour[3621][9][2]
    page.ranks[3621].setCurrentIndex(0)
    # Sobek: Cisterns and Water Sumps give +1 per milestone point, +5 at the highest devotion, each of them (Aegyptus
    # has both: +10)
    assert sum(v for _, _, v in sources.patrons[153802]) == 5.0
    egyptian = population_sources(ctx.data, ctx.data.residence_by_level[150511], "english")
    assert sum(v for _, _, v in egyptian.patrons[153802]) == 10.0
    # items count only when chosen, with or without their boost
    assert sources.items[51835].plain == 2.0  # Baker Augcrusta: +2 with Bread
    assert 180653 not in sources.items  # no test items
    ancharia = sources.items[149292]
    assert ancharia.boosted > ancharia.plain > 0
    for boosted in (False, True):
        page.items = {149292: boosted}
        page.refresh()
        added = ancharia.boosted if boosted else ancharia.plain
        assert float(page.table.item(patricians, 8).text()) == added
        assert float(page.table.item(patricians, 9).text()) == most + added
    # the dialog takes over a residence tier's favourite of the building sandbox
    from paxplanner.ui.wiki_consumption import ItemChoiceDialog

    ctx.settings["hub_production"] = {"residences": {"1498": {"setups": [{"items": [[149292, False]]}], "favourite": 0}}}
    dialog = ItemChoiceDialog(page, page.item_residents(), {51835: False})
    (title, slots), *_ = dialog.favourites()
    assert ctx.i18n.loca(ctx.data.levels[1498]) in title
    dialog.take(slots)
    assert dialog.chosen() == {149292: False}
    # each item says what its residents depend on: a supplied good, the building it sits in, an island-wide effect
    assert page.item_effect(sources.items[51835].plain_parts) == ctx.t("consumption.itemNeed", value="+2", needs="Bread")
    iphitus = page.item_effect(sources.items[160048].plain_parts)
    assert "Spinner" in iphitus and iphitus.startswith("+1")
    page.items = {51835: False}
    page.refresh()
    assert "Bread" in page.table.item(patricians, 8).toolTip()
    page.items = {}
    page.refresh()


def test_item_inspector_targets_and_research_sources() -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.set_language("english")
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("items")
    # a single target that the game also has in another region gets its region icon (Albion's tin mine)
    assert "icon_2d_region" in page.pools.target_html(5291)
    # a pool of the horse breeders of all regions: one line, three buildings counted
    horses = next(int(g) for g, a in page.assets.items() if a.get("members") and {2794, 15514, 152259} <= set(a["members"]))
    assert page.pools.count(horses) >= 3
    # floodplain farms: (land|floodplain) behind the region
    farms = next(int(g) for g, a in page.assets.items() if a.get("members") and {152143, 155407} <= set(a["members"]))
    wheat = next(line for line in page.pools.entries(farms) if "Wheat Farm" in line)
    assert "(<img" in wheat and "icon_2d_harvest" in wheat and "|" in wheat
    # the target filter: regions apart, no wall dummies, ships as their pools
    combo = page.combos["target"]
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert "Tin Mine (Albion)" in texts and "Tin Mine (Aegyptus)" in texts
    assert not any("Dummy" in text for text in texts) and "Raider I" not in texts and "Ships" in texts
    # the target filter keeps an item's main targets only: a building its area effect reaches does not list the item
    item = page.by_guid[71438]  # works on one building, its functional effect reaches the residences around it
    area = next(g for b in item["effect"]["buffs"] if b.get("functional") for g in b["functional"]["targets"])
    main = page._main_targets[71438]
    reached = {area} | set(page.members(area))
    area_key = next(k for k, guids in page.target_names.items() if guids & reached and not guids & main)
    main_key = next(k for k, guids in page.target_names.items() if guids & main)
    combo.setCurrentIndex(combo.findData(main_key))
    assert page.matches(item)
    combo.setCurrentIndex(combo.findData(area_key))
    assert not page.matches(item)
    assert any(page.matches(i) for i in page.items)  # items that work on that building itself still pass
    combo.setCurrentIndex(0)
    # the search as well: the item's own building finds it, a building its area effect reaches does not
    from paxplanner.i18n import fold

    haystack = page.haystack(item)
    assert fold(page.name(next(iter(page.target_names[main_key])))) in haystack
    assert fold(page.name(next(iter(page.target_names[area_key])))) not in haystack
    # research: its chance and a button to the discovery
    opened: list[int] = []
    page.open_tech = opened.append
    item = next(i for i in page.items if any(s["kind"] == "research" for s in i.get("sources", [])))
    entries = page._source_entries("research", item["sources"])
    assert entries and entries[0][1] and entries[0][2] is not None and entries[0][2][0] == "tech"
    page._tech_button(entries[0][2][1]).click()
    assert opened == [entries[0][2][1]]


def test_atlas_island_card_shows_the_dlc_logo() -> None:
    """An island of a DLC (Prophecies of Ash) carries the DLC's logo, its name in the tooltip, instead of a text tag."""
    from PySide6.QtWidgets import QApplication, QLabel

    _app = QApplication.instance() or QApplication([])

    from paxplanner.context import AppContext
    from paxplanner.model.wiki import WikiData
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_atlas import IslandAtlasPage, IslandCard

    ctx = AppContext()
    ctx.set_language("english")
    data = WikiData(ctx.data.directory).island_atlas
    page = IslandAtlasPage(ctx, Icons(ctx.data), data)
    island = next(i for i in data["islands"] if i.get("dlc") == "DLC01")
    card = IslandCard(page, island)
    logos = [w for w in card.findChildren(QLabel) if w.toolTip() == "Prophecies of Ash"]
    assert logos and not logos[0].pixmap().isNull()
    assert not any(w.text() == ctx.t("atlas.withDlc01") for w in card.findChildren(QLabel))
