"""Ship templates compared with each other: in the template dialog (game values, the template as saved or another
template) and two templates side by side on the fleet page."""

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QTableWidgetItem

from paxplanner.context import AppContext
from paxplanner.model.project import Plan, ShipTemplate
from paxplanner.ui.routes_view import SAVED, ShipCompareDialog, ShipTemplateDialog, stat_rows, transfer_pairs
from paxplanner.ui.widgets import Icons


@pytest.fixture
def ctx() -> AppContext:
    _app = QApplication.instance() or QApplication([])
    context = AppContext()
    context.save_settings = lambda: None  # type: ignore[method-assign]
    context.set_language("english")
    return context


def _texts(grid) -> list[list[str]]:
    rows: dict[int, list[str]] = {}
    for index in range(grid.count()):
        row, column, _, _ = grid.getItemPosition(index)
        widget = grid.itemAt(index).widget()
        if isinstance(widget, QLabel):
            rows.setdefault(row, ["", "", ""])[column] = widget.text()
    return [rows[r] for r in sorted(rows)]


def test_template_dialog_compares_with_another_template(ctx: AppContext) -> None:
    ships = ctx.data.ships["ships"]
    small = ShipTemplate("Small", ships[0]["guid"], id="a")
    large = ShipTemplate("Large", ships[-1]["guid"], id="b")
    plan = Plan(ship_templates=[small, large])
    dialog = ShipTemplateDialog(ctx, Icons(ctx.data), small, plan=plan)
    choices = [dialog.compare.itemData(i) for i in range(dialog.compare.count())]
    assert choices == [None, SAVED, "b"]  # game values, as saved, the other template (not itself)
    dialog.compare.setCurrentIndex(choices.index("b"))
    texts = _texts(dialog.stats_grid)
    assert "Large" in texts[0][1]
    found = stat_rows(ctx, large, plan, dialog.result_template(), plan)
    assert found is not None
    assert [row[1] for row in found[0]][:3] == [t[1] for t in texts[1:4]]  # the other template's values on the left
    dialog.compare.setCurrentIndex(choices.index(SAVED))
    assert ctx.t("routes.compareSaved") in _texts(dialog.stats_grid)[0][1]


def test_fleet_overview_values_with_their_calculation(ctx: AppContext) -> None:
    from paxplanner.model.routes import ship_stats, transfer_reference
    from paxplanner.ui.routes_view import FleetPage, duration
    from paxplanner.ui.widgets import fmt

    ships = ctx.data.ships["ships"]
    captain = next(c for c in ctx.data.ships["captains"] if c["buffs"])
    template = ShipTemplate("Fast", ships[0]["guid"], id="a", captain=captain["guid"])
    plan = Plan(ship_templates=[template])
    page = FleetPage(ctx, Icons(ctx.data), lambda: plan, lambda: None)
    page.retranslate()
    page.fill()
    pairs = transfer_pairs(ctx)
    table = page.fleet

    def cell(column: int) -> QTableWidgetItem:
        item = table.item(0, column)
        assert item is not None
        return item

    def header(column: int) -> str:
        item = table.horizontalHeaderItem(column)
        assert item is not None
        return item.text().replace("\n", " ")  # long titles take two lines

    # base speed, speed, fully loaded, cargo, wind, river, transfer speed, one column per province transfer, upkeep
    assert table.columnCount() == FleetPage.FIXED_COLUMNS + len(pairs) + 1 and len(pairs) == 3
    headers = [header(c) for c in range(table.columnCount())]
    assert ctx.t("routes.baseSpeed") in headers and ctx.t("routes.fullSpeed") in headers
    stats = ship_stats(ctx.data, plan, template)
    assert stats is not None
    assert cell(4).text() == fmt(stats.base_speed, 2)
    assert cell(5).text() == fmt(stats.speed, 2) and fmt(stats.base_speed, 2) in cell(5).toolTip()
    full = stats.average_speed * stats.cargo_full
    assert cell(6).text() == fmt(full, 2) and fmt(stats.cargo_full, 2) in cell(6).toolTip()
    first, second, seconds = pairs[0]
    # a transfer column shows the two regions' icons; its tooltip names them
    title = table.horizontalHeaderItem(FleetPage.FIXED_COLUMNS)
    assert title is not None and title.text() == "" and title.toolTip() == ctx.t("routes.statTransfer", a=first, b=second)
    assert len(page.header.pictures[FleetPage.FIXED_COLUMNS]) == 2
    river = table.horizontalHeaderItem(9)
    assert river is not None and river.text().split(chr(10))[0].endswith(":")  # downstream - upstream on a line of its own
    time = cell(FleetPage.FIXED_COLUMNS)
    assert time.text() == duration(stats.transfer_seconds(seconds, transfer_reference(ctx.data)))
    assert duration(seconds) in time.toolTip() and fmt(stats.world_speed, 3) in time.toolTip()
    # every calculated value explains itself
    assert all(cell(c).toolTip() for c in range(4, FleetPage.FIXED_COLUMNS + len(pairs)))


def test_dialog_values_show_their_calculation(ctx: AppContext) -> None:
    """Two captains with the same sum of speed and transfer buffs reach the other provinces equally fast; the
    tooltips show why (the world map speed adds both)."""
    buffs = ctx.data.ships["buffs"]

    def summed(captain: dict) -> tuple[float, float]:
        total: dict[str, float] = {}
        for buff in captain["buffs"]:
            for key, value in (buffs.get(str(buff)) or {}).items():
                total[key] = total.get(key, 0.0) + value
        return total.get("speed", 0.0), total.get("transfer", 0.0)

    by_sum: dict[float, list[dict]] = {}
    for captain in ctx.data.ships["captains"]:
        speed, transfer = summed(captain)
        if transfer:
            by_sum.setdefault(speed + transfer, []).append(captain)
    pair = next(c for c in by_sum.values() if len({summed(x) for x in c}) > 1)
    ship = ctx.data.ships["ships"][0]["guid"]
    one, two = (ShipTemplate(str(c["guid"]), ship, id=str(c["guid"]), captain=c["guid"]) for c in pair[:2])
    plan = Plan(ship_templates=[one, two])
    dialog = ShipCompareDialog(ctx, plan, one)
    rows = {r[0]: r for r in _rows_with_tips(dialog.grid)}
    first, second, _ = transfer_pairs(ctx)[0]
    _, left, right, tip_left, tip_right = rows[ctx.t("routes.statTransfer", a=first, b=second)]
    assert left == right and tip_left != tip_right  # the same time, different buffs in the formula
    assert "÷" in tip_left and "÷" in tip_right
    assert rows[ctx.t("routes.statSpeed")][3]  # every speed value explains itself


def _rows_with_tips(grid) -> list[tuple[str, str, str, str, str]]:
    """Per grid row: name, reference value, value and the tooltips of both values."""
    cells: dict[int, dict[int, QLabel]] = {}
    for index in range(grid.count()):
        row, column, _, _ = grid.getItemPosition(index)
        widget = grid.itemAt(index).widget()
        if isinstance(widget, QLabel) and row > 0:
            cells.setdefault(row, {})[column] = widget
    return [(c[0].text(), c[1].text(), c[2].text(), c[1].toolTip(), c[2].toolTip()) for _, c in sorted(cells.items())]


def test_tooltips_name_the_buff_sources_and_the_captain_condition(ctx: AppContext) -> None:
    """The speed tooltip lists each buff with its source (Tacking researched: +5 %); the template dialog shows the
    condition the game checks for a captain's boost next to its hint."""
    from paxplanner.model.routes import ship_stats
    from paxplanner.ui.routes_view import calculation_tips

    tacking = next(g for g, t in ctx.data.techs.items() if "Tacking" == (t.get("loca") or {}).get("english"))
    captain = next(c for c in ctx.data.ships["captains"] if c["boostBuffs"] and c.get("boostHint"))
    template = ShipTemplate("T", ctx.data.ships["ships"][0]["guid"], id="t", captain=captain["guid"], boosted=True)
    plan = Plan(techs=[tacking], ship_templates=[template])
    stats = ship_stats(ctx.data, plan, template)
    assert stats is not None
    tip = calculation_tips(ctx, stats, template, plan)["speed"]
    assert "Tacking" in tip and ctx.t("routes.source.tech") in tip and "+5%" in tip
    assert ctx.i18n.loca(captain) + " ★" in tip
    dialog = ShipTemplateDialog(ctx, Icons(ctx.data), template, plan=plan)
    card = dialog.captain_card
    assert card is not None and card.boost_box is not None and card.boosted  # the template is boosted
    texts = " ".join(label.text() for label in card.findChildren(QLabel))
    assert ctx.t("item.checks") in texts
    card.boost_box.setChecked(False)
    assert not dialog.result_template().boosted


def test_captains_sorted_a_to_z(ctx: AppContext) -> None:
    from paxplanner.i18n import sort_key

    template = ShipTemplate("T", ctx.data.ships["ships"][0]["guid"], id="t")
    dialog = ShipTemplateDialog(ctx, Icons(ctx.data), template, plan=Plan(ship_templates=[template]))
    captains = {c["guid"]: c for c in ctx.data.ships["captains"]}
    names = [ctx.i18n.loca(captains[guid]) for guid in dialog.captain_cards]
    key = sort_key(ctx.i18n.language)
    assert names == sorted(names, key=key) and len(names) > 10
    assert dialog.captain_card is None  # no captain chosen
    # every captain as a card before choosing; ticking one picks it, ticking another replaces it
    first, second = list(dialog.captain_cards.values())[:2]
    assert first.use_box is not None and second.use_box is not None
    first.use_box.setChecked(True)
    assert dialog.result_template().captain == first.item
    second.use_box.setChecked(True)
    assert not first.used and dialog.result_template().captain == second.item
    second.use_box.setChecked(False)
    assert dialog.result_template().captain is None
    # the ships a captain reaches: plain names with the ship symbol, no pool popup
    links = [lbl.text() for card in dialog.captain_cards.values() for lbl in card.findChildren(QLabel) if "<a " in lbl.text()]
    assert not links


def test_compare_two_templates(ctx: AppContext) -> None:
    ships = ctx.data.ships["ships"]
    plan = Plan(ship_templates=[ShipTemplate("One", ships[0]["guid"], id="a"), ShipTemplate("Two", ships[-1]["guid"], id="b")])
    dialog = ShipCompareDialog(ctx, plan, plan.ship_templates[1])
    assert dialog.left.currentData() == "b" and dialog.right.currentData() == "a"
    texts = _texts(dialog.grid)
    assert "Two" in texts[0][1] and "One" in texts[0][2] and len(texts) > 5
