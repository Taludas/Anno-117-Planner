"""Item offers (pipe protocol 3): names from the item catalogue, region tabs, the chosen item's details, starred items
and the notices when a trader newly offers one."""

from __future__ import annotations

import pytest

from paxplanner.live.offer_watch import COOLDOWN, OfferWatch
from paxplanner.live.protocol import ItemOffer, encode_offers, parse_message

DIANA, MANX = 32777, 27079  # traders of Latium and Albion
DUCTUARIUS, VISION_CAPTAIN, WAREHOUSE_SPECIALIST = 106397, 42618, 106549  # items the calculator's data leaves out


class Clock:
    """A clock the test moves on: past the cooldown unless told otherwise."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += COOLDOWN + 1
        return self.now


def test_watch_reports_new_and_present_items() -> None:
    watch = OfferWatch(Clock())
    starred = {DUCTUARIUS, VISION_CAPTAIN}
    # first list of a trader: its starred items are on offer, not new
    hits = watch.update([ItemOffer(DIANA, [DUCTUARIUS, 1])], starred)
    assert hits.present == [(DIANA, DUCTUARIUS)] and hits.new == []
    # unchanged: nothing
    assert not watch.update([ItemOffer(DIANA, [DUCTUARIUS, 1])], starred)
    # a starred item comes in with a restock
    hits = watch.update([ItemOffer(DIANA, [DUCTUARIUS, VISION_CAPTAIN])], starred)
    assert hits.new == [(DIANA, VISION_CAPTAIN)] and hits.present == []
    # sold, then back: new again
    assert not watch.update([ItemOffer(DIANA, [VISION_CAPTAIN])], starred)
    assert watch.update([ItemOffer(DIANA, [VISION_CAPTAIN, DUCTUARIUS])], starred).new == [(DIANA, DUCTUARIUS)]
    # a trader missing from a message keeps its list; a new trader's items are present
    hits = watch.update([ItemOffer(MANX, [VISION_CAPTAIN])], starred)
    assert hits.present == [(MANX, VISION_CAPTAIN)] and hits.new == []
    assert not watch.update([ItemOffer(DIANA, [VISION_CAPTAIN, DUCTUARIUS])], starred)
    # unstarred items never count; a reset compares with nothing again
    assert not watch.update([ItemOffer(DIANA, [WAREHOUSE_SPECIALIST])], starred)
    watch.reset()
    assert watch.update([ItemOffer(DIANA, [DUCTUARIUS])], starred).present == [(DIANA, DUCTUARIUS)]


def test_watch_announces_an_offer_once_per_cooldown() -> None:
    """Rerolls in the game: an item that goes and comes back soon after its notice is not announced again."""
    now = [0.0]
    watch = OfferWatch(lambda: now[0])
    starred = {DUCTUARIUS}
    watch.update([ItemOffer(DIANA, [1])], starred)
    assert watch.update([ItemOffer(DIANA, [DUCTUARIUS])], starred).new == [(DIANA, DUCTUARIUS)]
    now[0] = COOLDOWN / 2
    assert not watch.update([ItemOffer(DIANA, [2])], starred)
    assert not watch.update([ItemOffer(DIANA, [DUCTUARIUS])], starred)  # back within the cooldown
    now[0] = COOLDOWN * 2
    assert not watch.update([ItemOffer(DIANA, [3])], starred)
    assert watch.update([ItemOffer(DIANA, [DUCTUARIUS])], starred).new == [(DIANA, DUCTUARIUS)]


@pytest.fixture()
def tab():
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.statistics_tab import StatisticsTab
    from paxplanner.ui.widgets import Icons

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.settings["starred_items"] = []
    widget = StatisticsTab(ctx, Icons(ctx.data))
    widget.live.stop()
    widget.offer_notifier.watch.clock = Clock()
    yield widget
    widget.live.stop()
    widget.close()
    widget.deleteLater()


def _offers(tab, offers: list[ItemOffer]) -> None:
    tab._on_data(parse_message(encode_offers(offers)[4:]))


def test_offers_by_region_with_names_and_details(tab) -> None:
    view = tab.offers_view
    ctx = tab.ctx
    _offers(tab, [ItemOffer(DIANA, [DUCTUARIUS, VISION_CAPTAIN]), ItemOffer(MANX, [WAREHOUSE_SPECIALIST])])
    assert not view.hint.isVisible()
    # a tab per region with its item count, the traders of the chosen region side by side
    texts = [b.text() for b in view.region_strip.buttons if b.isVisibleTo(view)]
    assert texts[0].startswith("Latium (2)") and texts[1].startswith("Albion (1)")
    assert view.region_key() == "Roman" and [c.trader for c in view.columns] == [DIANA]
    # names from the catalogue, not GUIDs: the trader and the captain the game data lacks
    column = view.columns[0]
    names = [column.list.item(r).text() for r in range(column.list.count())]
    assert "Ductuarius" in names and not any(name.isdigit() for name in names)
    assert all(str(DIANA) not in label.text() for label in column.findChildren(type(view.hint)))
    # the list is as high as its items: no scroll bar
    assert column.list.height() >= column.list.count() * 32
    # Albion
    view.region_strip.set_current(1)
    assert [c.trader for c in view.columns] == [MANX]
    # choosing an item shows the Item Inspector's details with the star
    view.show_offer(DIANA, DUCTUARIUS)
    assert view.region_key() == "Roman" and view.inspector is not None
    assert view.right.currentWidget() is view.inspector and view.inspector.current == DUCTUARIUS
    star = view.inspector.star_button
    assert star is not None and not star.isChecked()
    star.click()
    assert DUCTUARIUS in ctx.starred_items()
    # the star shows in the list and in the region tab
    column = view.columns[0]
    assert any("★" in column.list.item(r).text() for r in range(column.list.count()))
    assert "★1" in view.region_strip.buttons[0].text()


def test_notice_when_a_starred_item_is_newly_offered(tab) -> None:
    ctx = tab.ctx
    ctx.set_starred(VISION_CAPTAIN, True)
    notices: list[tuple[str, str, int, int]] = []
    tab.offer_notifier.notice.connect(lambda *args: notices.append(args))
    _offers(tab, [ItemOffer(DIANA, [DUCTUARIUS, VISION_CAPTAIN])])
    # the first list: on offer now
    assert len(notices) == 1 and notices[0][0] == "Starred items on offer" and notices[0][2:] == (DIANA, VISION_CAPTAIN)
    assert "at Diana" in notices[0][1]
    assert not tab.offers_view.new
    _offers(tab, [ItemOffer(DIANA, [DUCTUARIUS])])
    assert len(notices) == 1
    _offers(tab, [ItemOffer(DIANA, [DUCTUARIUS, VISION_CAPTAIN])])
    assert len(notices) == 2 and notices[1][0] == "Starred item newly on offer"
    # highlighted in the list until chosen
    view = tab.offers_view
    assert view.new == {(DIANA, VISION_CAPTAIN)}
    column = view.columns[0]
    assert any("· new" in column.list.item(r).text() for r in range(column.list.count()))
    view.choose(DIANA, VISION_CAPTAIN)
    assert not view.new
    # another savegame: compared with nothing again
    tab._on_session("other")
    _offers(tab, [ItemOffer(DIANA, [VISION_CAPTAIN])])
    assert notices[-1][0] == "Starred items on offer"


def test_notice_bar_and_main_window_opens_the_offer() -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.main_window import MainWindow

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.save_plan = lambda: None  # type: ignore[method-assign]
    ctx.settings["offer_notifications"] = False  # no Windows notification from a test
    window = MainWindow(ctx)
    window.statistics.live.stop()
    try:
        ctx.set_starred(DUCTUARIUS, True)
        _offers(window.statistics, [ItemOffer(MANX, [WAREHOUSE_SPECIALIST]), ItemOffer(DIANA, [DUCTUARIUS])])
        bar = window.notice_bar
        assert not bar.isHidden() and "Ductuarius at Diana" in bar.text.text()
        bar.show_button.click()
        assert bar.isHidden() and window.tabs.current() == 0 and window.statistics.page_strip.current() == 2
        view = window.statistics.offers_view
        assert view.current == (DIANA, DUCTUARIUS) and view.region_key() == "Roman"
        # Test: a notice at once (offscreen there is no tray: the bar says so)
        view.test_button.click()
        assert not bar.isHidden() and "Test notice" in bar.text.text()
        bar.show_button.click()
        assert bar.isHidden() and view.current == (DIANA, DUCTUARIUS)
        # notices off: no bar (the Windows tick greys out), the item still highlighted; Test still works
        view.notices_box.setChecked(False)
        assert not view.notify_box.isEnabled() and ctx.settings["offer_notices"] is False
        window.statistics.offer_notifier.reset()
        view.new.clear()
        _offers(window.statistics, [ItemOffer(DIANA, [])])
        _offers(window.statistics, [ItemOffer(DIANA, [DUCTUARIUS])])  # newly on offer
        assert bar.isHidden() and (DIANA, DUCTUARIUS) in view.new
        view.test_button.click()
        assert not bar.isHidden()
        view.notices_box.setChecked(True)
        assert view.notify_box.isEnabled()
    finally:
        window.statistics.live.stop()
        window.close()
        window.deleteLater()


def test_item_inspector_starred_filter() -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.item_card import item_catalog
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_items import ItemInspector

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.settings["starred_items"] = []
    inspector = ItemInspector(ctx, Icons(ctx.data), item_catalog(ctx), lambda: None)
    inspector.show_guid(DUCTUARIUS)
    assert inspector.current == DUCTUARIUS and inspector.star_button is not None
    inspector.star_button.click()
    assert ctx.starred_items() == {DUCTUARIUS}
    inspector.clear_filters()
    inspector.starred_only.setChecked(True)
    assert inspector.table.rowCount() == 1
    cell = inspector.table.item(0, 0)
    assert cell is not None and cell.text().endswith("★")
    ctx.set_starred(DUCTUARIUS, False)  # from elsewhere: the list follows
    assert inspector.table.rowCount() == 0
    inspector.deleteLater()


def test_station_of_a_trader_is_named_by_its_owner(tab) -> None:
    from paxplanner.live.protocol import TradeRoute, TradeStation, encode_routes

    latium = next(g for g, s in tab.ctx.data.sessions.items() if tab.ctx.i18n.loca(s) == "Latium")
    route = TradeRoute(1, "To Diana", "", 0, 0, 1, 0, [TradeStation(1, 1, 7, 0, latium, DIANA)])
    tab._on_data(parse_message(encode_routes([route])[4:]))
    station = tab.routes_view.tree.topLevelItem(0).child(0)
    assert station.text(0).startswith("Diana · Latium")


def test_station_at_the_pyramid_is_named_by_its_pier(tab) -> None:
    """The Pyramid site belongs to Heron's sector project participant (not Heron the trader): its pier's name."""
    from paxplanner.live.protocol import TradeRoute, TradeStation, encode_routes

    project = next(p for p in tab.ctx.data.sector_projects if p.get("pier"))
    aegyptus = next(g for g, s in tab.ctx.data.sessions.items() if tab.ctx.i18n.loca(s) == "Aegyptus")
    route = TradeRoute(2, "Pyramid", "", 3, 1, 1, 0, [TradeStation(1, 1, 39, 0, aegyptus, project["guid"])])
    tab._on_data(parse_message(encode_routes([route])[4:]))
    item = tab.routes_view.tree.topLevelItem(0)
    assert item.text(4) == "Pyramid Dock"
    assert item.child(0).text(0).startswith("Pyramid Dock") and not item.child(0).icon(0).isNull()
