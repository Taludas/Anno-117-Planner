# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
"""Trade page: the budget of the chosen game phase, the passive trade stock setting and residences instead of
residents."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

from paxplanner.context import AppContext
from paxplanner.model.project import IslandPlan
from paxplanner.ui.hub_tab import BundleDialog, ResourceHubTab, product_price
from paxplanner.ui.widgets import Icons


def _trade(stock: str):
    app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]  # keep the user's settings untouched
    ctx.settings.pop("trade_bundles", None)
    ctx.plan.difficulty["TraderPassiveTradeBudget"] = "VeryHigh"
    ctx.plan.difficulty["TraderPassiveTradeStock"] = stock
    hub = ResourceHubTab(ctx, Icons(ctx.data))
    trade = hub.trade
    row = next(i for i in range(trade.list.count()) if trade.list.item(i).text().startswith("Diana"))
    trade.list.setCurrentRow(row)
    app.processEvents()
    return ctx, hub, trade


def test_budget_follows_the_game_phase() -> None:
    _ctx, _hub, trade = _trade("Normal")
    budgets = [b["sell"] for b in trade._budget_rows()]
    assert budgets[-1] > budgets[0]  # the post game budget is the highest
    seen = []
    for index in range(trade.phase.count()):
        trade.phase.setCurrentIndex(index)
        seen.append(trade._current_budget())
    assert seen == sorted(seen) and seen[-1] > seen[0]  # rises with the offered goods' phases
    # the planner offers every game phase, each with the budget reached then
    offered = [p.budget for p in trade._bundle_phases()]
    assert offered == sorted(offered) and set(offered) == set(budgets)
    assert len(offered) == len(trade.trader_phases())


def test_normal_stock_sells_only_the_traders_goods() -> None:
    ctx, _hub, trade = _trade("Normal")
    phases = trade._bundle_phases()
    offered = {g["product"] for phase in trade.trader["offeredGoods"] for g in phase["goods"]}
    for phase in phases:
        assert set(phase.goods) <= offered
        assert all(limit is not None and limit > 0 for limit in phase.goods.values())  # at most what the stock holds
        assert all((phase.refill[p] or 0) > 0 for p in phase.goods)
    ctx.plan.difficulty["TraderPassiveTradeStock"] = "AllGoods"
    every = trade._bundle_phases()
    assert len(every[0].goods) > len(phases[-1].goods)
    assert all(limit is None for limit in every[0].goods.values())


def test_residences_instead_of_residents() -> None:
    _ctx, _hub, trade = _trade("Normal")
    _top, houses_per_tile = trade._top_tier_houses("Roman")
    assert 0 < houses_per_tile < 0.2  # a residence with its street share needs more than five tiles
    per_ton = trade._residences_per_ton({next(iter(trade._bundle_phases()[0].goods))})
    assert all(v > 0 for v in per_ton.values())


def test_fleet_and_max_button() -> None:
    ctx, _hub, trade = _trade("Normal")
    phases = trade._bundle_phases()
    ships = [p.ships for p in phases]
    assert ships == sorted(ships) and ships[-1] > ships[0]  # the fleet grows with the game phases
    dialog = BundleDialog(ctx, Icons(ctx.data), "t", "ThirdParty", phases, len(phases) - 1, {}, {}, trade.visit_minutes(), "x")
    product, spin = next(iter(dialog.spins.items()))
    dialog._max(product)
    assert spin.value() == pytest.approx(
        min(
            spin.maximum(),
            phases[-1].budget / product_price(ctx, product, "ThirdParty"),
        ),
        abs=0.05,
    )
    dialog.deleteLater()


def test_sent_trade_follows_the_page_and_the_statistics_time() -> None:
    ctx, _hub, trade = _trade("Normal")
    region = "Roman"
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == region)
    ctx.plan.islands.append(IslandPlan(name="a", session=session))
    trade.refresh()
    product = next(iter(trade._bundle_phases()[-1].goods))
    trade._bundles()[str(trade.trader["guid"])] = {str(product): 5.0}
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    trade.refresh()
    guid = trade.trader["guid"]
    trade.send_button.click()
    sent = ctx.plan.passive_trade[guid]
    assert sent.tons == {product: 5.0} and sent.ships == trade._current_trade().ships
    # the time from the game's statistics
    trade.round_visit.setValue(20.0)
    assert ctx.plan.trader_visits[guid] == 20.0
    assert trade.visit_minutes() == 20.0
    assert 0 < trade._round_estimate()[0].per_visit <= 5.0
    trade.round_visit.setValue(0.0)
    assert guid not in ctx.plan.trader_visits
    # the phase changes what was sent
    trade.phase.setCurrentIndex(0)
    assert ctx.plan.passive_trade[guid].ships == trade._current_trade().ships
    trade.unsend_button.click()
    assert guid not in ctx.plan.passive_trade


def test_governor_regions_respect_the_game_rules() -> None:
    _ctx, _hub, trade = _trade("Normal")
    for name, expected in (("Dorian", {"Roman", "Egyptian"}), ("Athr", {"Celtic"})):
        row = next(i for i in range(trade.list.count()) if trade.list.item(i).text().startswith(name))
        trade.list.setCurrentRow(row)
        shown = {trade.governor_region.itemData(i) for i in range(trade.governor_region.count())}
        assert shown == expected, name
        assert set(trade.allowed_regions()) == expected


def test_a_docking_cannot_spend_more_than_the_budget() -> None:
    ctx, _hub, trade = _trade("Normal")
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    phases = trade._bundle_phases()
    budget = phases[trade._bundle_row()].budget
    product = next(iter(phases[trade._bundle_row()].goods))
    price = product_price(ctx, product, "ThirdParty")
    trade._bundles()[str(trade.trader["guid"])] = {str(product): budget / price * 2.0}
    assert trade._current_trade().tons[product] == pytest.approx(budget / price)
    trade._bundles()[str(trade.trader["guid"])] = {str(product): budget / price / 2.0}
    assert trade._current_trade().tons[product] == pytest.approx(budget / price / 2.0)


def test_every_budget_phase_can_be_chosen_and_unlimited_stock_has_no_limit() -> None:
    """Sturgeon from Diana on the Extravagant budget and Unlimited stock, 23 islands: 2,000 coins per ship and docking."""
    ctx, _hub, trade = _trade("AllGoods")
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Roman")
    ctx.plan.islands[:] = [IslandPlan(name=str(n), session=session) for n in range(23)]
    trade.refresh()
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    phase = trade._bundle_phases()[trade._bundle_row()]
    assert phase.budget == 2000 and phase.ships == 6
    sturgeon = 2087
    tons = phase.budget / product_price(ctx, sturgeon, "ThirdParty")
    trade._bundles()[str(trade.trader["guid"])] = {str(sturgeon): tons}
    good = trade._round_estimate()[0]
    assert not good.limited and good.per_visit == pytest.approx(tons)
    assert trade.visit_minutes() == pytest.approx(62.1 / 6)
    assert good.per_minute == pytest.approx(tons / (62.1 / 6))


def test_every_trader_names_his_phases() -> None:
    ctx, _hub, trade = _trade("Normal")
    for trader in ctx.data.trade["traders"]:
        trade.select_trader(trader["guid"])
        names = [trade.phase.itemText(i) for i in range(trade.phase.count())]
        # the pirates' files name fewer phases (Kandis: start, his second and third ship)
        assert len(names) >= (3 if trader.get("pirate") else 5) and len(set(names)) == len(names), trader["name"]
        assert not any(n.startswith("Campaign") for n in names), trader["name"]
        assert not any(re.search(r"\d{4,}", text) for text in trade._phase_texts()), trader["name"]  # no raw GUIDs
        budgets = [trade._budget_rank(r) for r in range(len(trade._budget_rows()))]
        trade.phase.setCurrentIndex(trade.phase.count() - 1)
        assert trade._default_budget_row() == len(budgets) - 1, trader["name"]


def test_the_fleet_follows_the_chosen_phase_in_aegyptus() -> None:
    _ctx, _hub, trade = _trade("Normal")
    trade.select_trader(153067)
    fleets = []
    for index in range(trade.phase.count()):
        trade.phase.setCurrentIndex(index)
        fleets.append(trade._current_trade().ships)
    assert fleets == sorted(fleets) and fleets[-1] == 6


def test_quest_goods_are_no_phase_and_lead_to_their_quest() -> None:
    """Manx: Handmirrors come from the quest "Manx Party"; they join her stock instead of replacing it."""
    ctx, _hub, trade = _trade("Normal")
    trade.select_trader(27079)
    names = [trade.phase.itemText(i) for i in range(trade.phase.count())]
    assert not any("Ending" in n for n in names)
    handmirrors = 2162
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    goods = trade._bundle_phases()[trade._bundle_row()].goods
    assert handmirrors in goods and len(goods) > 3  # the regular stock is still there
    assert trade.quest_rows.count() >= 2
    opened: list[int] = []
    ctx.openQuest.connect(opened.append)
    buttons = [b for i in range(trade.quest_rows.count()) for b in trade.quest_rows.itemAt(i).widget().findChildren(QPushButton)]
    assert buttons
    buttons[0].click()
    assert opened == [97899]


def test_governor_fleet_grows_and_the_harbour_reaches_the_plan() -> None:
    ctx, _hub, trade = _trade("Normal")
    trade.select_trader(31100)  # Tarragon
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Roman")
    island = IslandPlan(name="a", session=session)
    ctx.plan.islands[:] = [island]
    fleets = []
    for index in range(trade.phase.count()):
        trade.phase.setCurrentIndex(index)
        fleets.append(trade._current_trade().ships)
    assert fleets == [1, 1, 2, 3, 4, 5]
    trade.refresh()
    assert trade._current_trade().profile == "SecondParty"
    assert all((rate or 0) > 0 for rate in trade._current_trade().refill.values())  # their production is the refill
    # production per good: producers x the building's output
    trade.harbour_button.click()
    source = ctx.plan.governor_sources[31100]
    assert source.goods and source.session == session
    trade.phase.setCurrentIndex(0)
    assert len(ctx.plan.governor_sources[31100].goods) < len(source.goods)  # it follows the page
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    # deliver a ticked good
    item = trade.offered.item(0, 0)
    item.setCheckState(Qt.CheckState.Checked)
    product = item.data(Qt.ItemDataRole.UserRole)
    trade.harbour_target.setCurrentIndex(0)
    trade.harbour_deliver.click()
    assert island.supplied_by[product] == {"governor:31100": -1.0}
    trade.harbour_remove.click()
    assert 31100 not in ctx.plan.governor_sources and product not in island.supplied_by


def test_a_governor_can_have_several_harbours() -> None:
    """Besides the main harbour (it follows the page), any number of others: each with its own name, region and t/min
    per good, chosen in the list for deliveries; removing one leaves the others."""
    from paxplanner.ui.hub_tab import HarbourDialog

    ctx, _hub, trade = _trade("Normal")
    trade.select_trader(31100)  # Tarragon
    session = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Roman")
    island = IslandPlan(name="a", session=session)
    ctx.plan.islands[:] = [island]
    ctx.plan.governor_sources.clear()
    ctx.plan.harbours.clear()
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    trade.refresh()
    trade.harbour_button.click()  # the main harbour
    trade.harbour_button.click()  # a second one, with the same rates to start with
    trade.harbour_button.click()  # a third one
    assert set(ctx.plan.harbours) == {"governor:31100@m2", "governor:31100@m3"} and 31100 in ctx.plan.governor_sources
    assert trade.harbour_pick.count() == 3 and trade.harbour_pick.currentData() == "governor:31100@m3"
    second = ctx.plan.harbours["governor:31100@m2"]
    assert second.owner == 31100 and second.kind == "governor" and second.name.endswith("2")
    # name and rates of the second harbour: one good only, at 1.5 t/min
    product = next(iter(second.goods))
    dialog = HarbourDialog(ctx, trade.icons, second, dict(second.goods))
    dialog.name.setText("Tarragon – Lusitania")
    for good, spin in dialog.spins.items():
        spin.setValue(1.5 if good == product else 0.0)
    dialog.apply()
    assert second.name == "Tarragon – Lusitania" and second.goods == {product: 1.5}
    # deliver from the chosen harbour
    trade.refresh()
    trade.harbour_pick.setCurrentIndex(trade.harbour_pick.findData("governor:31100@m2"))
    row = next(r for r in range(trade.offered.rowCount()) if trade.offered.item(r, 0).data(Qt.ItemDataRole.UserRole) == product)
    trade.offered.item(row, 0).setCheckState(Qt.CheckState.Checked)
    trade.harbour_target.setCurrentIndex(0)
    trade.harbour_deliver.click()
    assert island.supplied_by[product] == {"governor:31100@m2": -1.0}
    assert ctx.engine().import_split(island, product, 100.0)["governor:31100@m2"] == pytest.approx(1.5)  # at most its rate
    trade.harbour_pick.setCurrentIndex(trade.harbour_pick.findData("governor:31100@m2"))
    trade.harbour_remove.click()
    assert set(ctx.plan.harbours) == {"governor:31100@m3"} and product not in island.supplied_by
    assert 31100 in ctx.plan.governor_sources


def test_pirates_trade_under_a_treaty() -> None:
    """Caeso, Voada and Kandis: one pirate per region, listed under their own heading, with goods, budgets and a fleet
    like the other traders and the game's Trade Treaty they need."""
    ctx, _hub, trade = _trade("Normal")
    pirates = [x for x in ctx.data.trade["traders"] if x.get("pirate")]
    assert {(p["guid"], tuple(p["regions"])) for p in pirates} == {
        (37495, ("Roman",)),
        (37494, ("Celtic",)),
        (153069, ("Egyptian",)),
    }
    texts = [trade.list.item(i).text() for i in range(trade.list.count())]
    heading = texts.index(ctx.t("trade.pirates"))
    assert texts[heading + 1].startswith("Caeso") and heading > texts.index(ctx.t("trade.traders"))
    trade.select_trader(37495)
    assert trade.alliance.isVisible() or not trade.isVisible()
    assert "Trade Treaty" in trade.alliance.text() and "Peace" in trade.alliance.text()
    assert trade._budget_rows() and trade._bundle_phases()
    trade.phase.setCurrentIndex(trade.phase.count() - 1)
    assert trade._current_trade().ships == 3  # three trade ships once the fleet is complete
    togas = 2145
    assert any(togas in phase.goods for phase in trade._bundle_phases())
    trade.select_trader(32777)  # Diana: no treaty note
    assert "Trade Treaty" not in trade.alliance.text()
