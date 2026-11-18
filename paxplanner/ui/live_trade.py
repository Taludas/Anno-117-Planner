"""Statistics tab, pipe protocol 3: the player's trade routes and the items the traders offer, as the game sends them.

Both views stay empty (with a hint) until the game sends the messages; games with protocol 2 never do.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from paxplanner.context import AppContext
from paxplanner.live.protocol import ItemOffer, TradeRoute, TradeStation
from paxplanner.live.store import StatisticsStore
from paxplanner.model.game_island import area_key
from paxplanner.ui import theme
from paxplanner.ui.widgets import Icons, label

HUMAN = 41


def station_name(ctx: AppContext, store: StatisticsStore, station: TradeStation) -> str:
    """The island of a station: the statistics' name of the area, else the plan's island with that game key."""
    state = store.areas.get(station.key)
    if state is not None and state.name.strip():
        return state.name.strip()
    game_key = area_key(ctx.data.session_region(station.session_guid), station.island_id, station.area_index)
    island = next((i for i in ctx.plan.islands if game_key is not None and i.game_key == game_key), None)
    if island is not None:
        return island.name
    return f"{ctx.i18n.loca(ctx.data.sessions.get(station.session_guid), '?')} · {station.island_id}"


class TradeRoutesView(QWidget):
    """The routes by folder: problems, ships (lost ones), stations in circuit order with their goods."""

    def __init__(self, ctx: AppContext, icons: Icons, store: StatisticsStore):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.hint = label("", "dim", wrap=True)
        layout.addWidget(self.hint)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setIconSize(QSize(22, 22))
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.tree, 1)
        self.expanded: set[int] = set()
        self.tree.itemExpanded.connect(lambda item: self._remember(item, True))
        self.tree.itemCollapsed.connect(lambda item: self._remember(item, False))

    def _remember(self, item: QTreeWidgetItem, open_: bool) -> None:
        route = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(route, int):
            (self.expanded.add if open_ else self.expanded.discard)(route)

    def retranslate(self) -> None:
        t = self.ctx.t
        self.tree.setHeaderLabels([t("live.route"), t("live.problems"), t("live.ships"), t("live.lostShips"), t("live.stations")])
        self.refresh()

    def refresh(self) -> None:
        t = self.ctx.t
        routes: list[TradeRoute] = self.store.routes
        self.hint.setText(t("live.routesWaiting") if not routes else "")
        self.hint.setVisible(not routes)
        scroll = self.tree.verticalScrollBar().value()
        self.tree.clear()
        folders: dict[str, QTreeWidgetItem] = {}
        for route in sorted(routes, key=lambda r: (r.folder.lower(), r.name.lower())):
            parent: QTreeWidgetItem | None = None
            if route.folder:
                parent = folders.get(route.folder)
                if parent is None:
                    parent = QTreeWidgetItem([route.folder])
                    font = parent.font(0)
                    font.setBold(True)
                    parent.setFont(0, font)
                    self.tree.addTopLevelItem(parent)
                    parent.setExpanded(True)
                    folders[route.folder] = parent
            item = QTreeWidgetItem([route.name or t("live.unnamedRoute", id=route.id)])
            item.setData(0, Qt.ItemDataRole.UserRole, route.id)
            problems = []
            if route.errors:
                problems.append(t("live.errors", count=route.errors))
            if route.warnings:
                problems.append(t("live.warnings", count=route.warnings))
            item.setText(1, ", ".join(problems) or "✓")
            item.setForeground(1, QColor(theme.RED if route.errors else theme.GOLD if route.warnings else theme.GREEN))
            item.setText(2, str(route.ships))
            item.setText(3, str(route.lost_ships) if route.lost_ships else "")
            if route.lost_ships:
                item.setForeground(3, QColor(theme.RED))
            item.setText(4, " → ".join(station_name(self.ctx, self.store, s) for s in route.stations))
            for station in route.stations:
                child = QTreeWidgetItem([station_name(self.ctx, self.store, station)])
                if station.owner != HUMAN:
                    child.setText(0, child.text(0) + " " + t("live.foreignStation"))
                flags = [
                    t(key)
                    for key, on in (
                        ("live.waitFull", station.wait_until_full),
                        ("live.waitEmpty", station.wait_until_empty),
                        ("live.overboard", station.throw_overboard),
                    )
                    if on
                ]
                child.setText(1, ", ".join(flags))
                goods = [
                    f"{'↑' if good.loading else '↓'} {self.ctx.name(good.product)} {good.amount} t"
                    for good in station.goods
                    if good.product
                ]
                child.setText(4, " · ".join(goods))
                child.setToolTip(4, "\n".join(goods))
                if len(station.goods) == 1 and station.goods[0].product:
                    child.setIcon(4, self.icons.icon(station.goods[0].product, 22))
                item.addChild(child)
            (parent.addChild if parent is not None else self.tree.addTopLevelItem)(item)
            item.setExpanded(route.id in self.expanded)
        self.tree.verticalScrollBar().setValue(scroll)


class ItemOffersView(QWidget):
    """What each trader offers right now: one row per trader, its items below."""

    def __init__(self, ctx: AppContext, icons: Icons, store: StatisticsStore):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.hint = label("", "dim", wrap=True)
        layout.addWidget(self.hint)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(28, 28))
        layout.addWidget(self.tree, 1)

    def retranslate(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        t = self.ctx.t
        offers: list[ItemOffer] = self.store.offers
        self.hint.setText(t("live.offersWaiting") if not offers else "")
        self.hint.setVisible(not offers)
        tops = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        open_traders = {item.data(0, Qt.ItemDataRole.UserRole) for item in tops if item is not None and item.isExpanded()}
        self.tree.clear()
        for offer in sorted(offers, key=lambda o: self.ctx.name(o.trader).lower()):
            item = QTreeWidgetItem([f"{self.ctx.name(offer.trader)} ({len(offer.items)})"])
            item.setData(0, Qt.ItemDataRole.UserRole, offer.trader)
            item.setIcon(0, self.icons.icon(offer.trader, 28))
            for guid in sorted(offer.items, key=lambda g: self.ctx.name(g).lower()):
                child = QTreeWidgetItem([self.ctx.name(guid)])
                child.setIcon(0, self.icons.icon(guid, 28))
                child.setData(0, Qt.ItemDataRole.UserRole, guid)
                item.addChild(child)
            self.tree.addTopLevelItem(item)
            item.setExpanded(offer.trader in open_traders or not open_traders)
