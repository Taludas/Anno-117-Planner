"""Statistics pipe protocol 3 (Ubisoft's anno117_pipe_example v3): the player's trade routes and the traders' item
offers, and the Statistics tab's master entry for the islands of all regions."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from paxplanner.live.protocol import (
    AreaStatistics,
    ItemOffer,
    MessageType,
    ProductionEntry,
    TradeGood,
    TradeRoute,
    TradeStation,
    encode_offers,
    encode_routes,
    parse_message,
)
from paxplanner.live.store import StatisticsStore

LATIUM, ALBION = 3245, 6627


def _route() -> TradeRoute:
    return TradeRoute(
        7,
        "Bread to Roma",
        "Food",
        errors=0,
        warnings=1,
        ships=2,
        lost_ships=1,
        stations=[
            TradeStation(1, 1, 5, 1, LATIUM, 41, wait_until_full=True, goods=[TradeGood(2077, 30, True)]),
            TradeStation(2, 1, 9, 1, LATIUM, 41, throw_overboard=True, goods=[TradeGood(2077, 30, False), TradeGood(2088, 10, False)]),
        ],
    )


def test_trade_routes_round_trip() -> None:
    message = parse_message(encode_routes([_route()])[4:])
    assert message is not None and message.type == MessageType.TRADE_ROUTES
    assert message.routes == [_route()]
    station = _route().stations[0]
    assert station.key == (LATIUM, 5, 1) and station.wait_until_full and not station.throw_overboard


def test_item_offers_round_trip() -> None:
    offers = [ItemOffer(81414, [41350, 71550]), ItemOffer(9000, [])]
    message = parse_message(encode_offers(offers)[4:])
    assert message is not None and message.type == MessageType.ITEM_OFFERS and message.offers == offers


def test_unknown_and_truncated_messages() -> None:
    """Types after protocol 3 are skipped; a cut-off message does not raise."""
    assert parse_message(bytes([9, 1, 2, 3])) is None
    payload = encode_routes([_route()])[4:]
    message = parse_message(payload[: len(payload) // 2])
    assert message is not None and message.type == MessageType.TRADE_ROUTES


def test_store_keeps_the_latest_lists() -> None:
    store = StatisticsStore()
    store.add_data(parse_message(encode_routes([_route()])[4:]))  # type: ignore[arg-type]
    store.add_data(parse_message(encode_offers([ItemOffer(1, [2])])[4:]))  # type: ignore[arg-type]
    assert len(store.routes) == 1 and store.offers[0].items == [2]
    store.add_data(parse_message(encode_routes([])[4:]))  # type: ignore[arg-type]
    assert store.routes == []
    store.clear()
    assert store.offers == []


@pytest.fixture(scope="module")
def tab():
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.statistics_tab import StatisticsTab
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    widget = StatisticsTab(ctx, Icons(ctx.data))
    widget.live.stop()
    yield widget
    widget.live.stop()
    widget.deleteLater()


def test_statistics_tab_shows_routes_and_offers(tab) -> None:
    for area in (AreaStatistics(1, 5, 1, LATIUM, "Roma", 0, [ProductionEntry(2077, 1.0)]),):
        tab._on_area(area)
    tab._on_data(parse_message(encode_routes([_route()])[4:]))
    tab._on_data(parse_message(encode_offers([ItemOffer(81414, [41350, 71550])])[4:]))
    routes = tab.routes_view.tree
    assert routes.topLevelItemCount() == 1  # the folder
    route = routes.topLevelItem(0).child(0)
    assert route.text(0) == "Bread to Roma" and route.text(2) == "2" and route.text(3) == "1"
    assert route.childCount() == 2 and route.child(0).text(0) == "Roma"  # the station named like its statistics area
    assert "30 t" in route.child(1).text(4)
    # a trader of no known region: the "Other" tab, chosen as the only one with offers
    offers = tab.offers_view
    assert offers.region_key() == "other" and len(offers.columns) == 1 and offers.columns[0].list.count() == 2
    assert not tab.routes_view.hint.isVisible()


def test_all_islands_master_entry(tab) -> None:
    tab._on_area(AreaStatistics(2, 3, 1, ALBION, "Londinium", 0, [ProductionEntry(2077, 2.0)]))
    tab._rebuild_tree()
    master = tab.island_tree.topLevelItem(0)
    kind, keys = master.data(0, 0x0100)
    assert kind == "all" and set(keys) == set(tab.store.areas)
    tab._island_clicked(master, 0)
    assert tab.checked == set(tab.store.areas)
    combined = tab.store.combined(sorted(tab.checked))
    assert combined[2077].generation == pytest.approx(3.0)  # both regions together
