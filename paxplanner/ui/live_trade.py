"""Statistics tab, pipe protocol 3: the player's trade routes and the items the traders offer, as the game sends them.

Both views stay empty (with a hint) until the game sends the messages; games with protocol 2 never do.

Item offers: a tab per region, the region's traders side by side (portrait, name, their items in a column, the
starred ones marked, the newly offered starred ones highlighted) and the chosen item's details as the Item Inspector
shows them, with its star. Names and portraits come from the Item Inspector's catalogue, which also knows the
captains, the traders and the items the calculator's data leaves out.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.live.protocol import ItemOffer, TradeRoute, TradeStation
from paxplanner.live.store import StatisticsStore
from paxplanner.model.game_island import area_key
from paxplanner.ui import theme
from paxplanner.ui.item_card import catalog_entry, item_catalog
from paxplanner.ui.widgets import Icons, TabStrip, fmt, label, remember_splitter

Pair = tuple[int, int]  # (trader, item)
OTHER = "other"  # traders of no known region
RARITY_RANK = {r: i for i, r in enumerate(("Common", "Uncommon", "Rare", "Epic", "Legendary", "Unique", "Mythic"))}
STAR = "★"

HUMAN = 41


def station_name(ctx: AppContext, store: StatisticsStore, station: TradeStation) -> str:
    """The island of a station: the statistics' name of the area, else the plan's island with that game key; at
    another participant's island (trader, governor, rival) its owner and the session."""
    session = ctx.i18n.loca(ctx.data.sessions.get(station.session_guid), "?")
    pier = (sector_project(ctx, station.owner).get("pier") or {}).get("loca")
    if pier:  # a project's own site (Heron's Pyramid Restoration Project): its pier, "Pyramid Dock"
        return ctx.i18n.loca(pier, session)
    if station.owner != HUMAN:
        owner = offer_name(ctx, station.owner)
        if owner and not owner.isdigit():
            return f"{owner} · {session}"
    state = store.areas.get(station.key)
    if state is not None and state.name.strip():
        return state.name.strip()
    game_key = area_key(ctx.data.session_region(station.session_guid), station.island_id, station.area_index)
    island = next((i for i in ctx.plan.islands if game_key is not None and i.game_key == game_key), None)
    if island is not None:
        return island.name
    return f"{session} · {station.island_id}"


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
        # name, problems (a stop's flags), ships, lost ships: as wide as their texts; the stations take the rest
        for column in range(4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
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
                    child.setIcon(0, self.icons.icon(offer_icon(self.ctx, station.owner), 22))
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


def _asset(ctx: AppContext, guid: int) -> dict[str, Any]:
    return (item_catalog(ctx).items.get("assets") or {}).get(str(guid)) or {}


def sector_project(ctx: AppContext, guid: int) -> dict[str, Any]:
    """The participant of a sector project (Heron's for the Pyramid: another GUID than Heron the trader), or {}."""
    return next((p for p in ctx.data.sector_projects if p.get("guid") == guid), {})


def offer_name(ctx: AppContext, guid: int) -> str:
    """A trader's, a project participant's or an item's name: the catalogue's (traders, captains), else the game
    data's."""
    entry = catalog_entry(ctx, guid) or _asset(ctx, guid) or sector_project(ctx, guid)
    return ctx.i18n.loca(entry["loca"], ctx.name(guid)) if entry.get("loca") else ctx.name(guid)


def offer_icon(ctx: AppContext, guid: int) -> int | str:
    """The portrait or item icon: the catalogue's path, else the game data's icon of the GUID."""
    entry = catalog_entry(ctx, guid) or _asset(ctx, guid) or sector_project(ctx, guid)
    return entry.get("icon") or guid


def trader_regions(ctx: AppContext, trader: int) -> list[str]:
    return list(_asset(ctx, trader).get("regions") or []) or [OTHER]


class TraderColumn(QFrame):
    """One trader: portrait and name on top, the items below, as high as they need (the page does not scroll them)."""

    def __init__(self, view: ItemOffersView, trader: int, items: list[int]):
        super().__init__()
        self.setObjectName("panel")
        self.view = view
        self.trader = trader
        ctx = view.ctx
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 6, 8, 8)
        box.setSpacing(4)
        head = QHBoxLayout()
        portrait = QLabel()
        portrait.setPixmap(view.icons.pixmap(offer_icon(ctx, trader), 48))
        head.addWidget(portrait)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(offer_name(ctx, trader), "subtitle"))
        names.addWidget(label(ctx.t("offers.itemCount", count=len(items)), "dim"))
        head.addLayout(names, 1)
        box.addLayout(head)
        self.list = QListWidget()
        self.list.setIconSize(QSize(32, 32))
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setUniformItemSizes(True)
        starred = ctx.starred_items()

        def order(guid: int) -> tuple[int, str]:
            rarity = catalog_entry(ctx, guid).get("rarity") or ""
            return -RARITY_RANK.get(rarity, -1), offer_name(ctx, guid).lower()

        for guid in sorted(items, key=order):
            entry = catalog_entry(ctx, guid)
            new = (trader, guid) in view.new
            text = offer_name(ctx, guid)
            if guid in starred:
                text += f"  {STAR}"
            if new:
                text += f"  · {ctx.t('offers.new')}"
            row = QListWidgetItem(view.icons.icon(offer_icon(ctx, guid), 32), text)
            row.setData(Qt.ItemDataRole.UserRole, guid)
            rarity = entry.get("rarity") or ""
            color = theme.RARITY_COLORS.get(rarity)
            if color:
                row.setForeground(QColor(color).lighter(150))
            if new:
                row.setBackground(QBrush(QColor(theme.GOLD).darker(260)))
            tip = [ctx.i18n.loca(entry["loca"], "") if entry.get("loca") else text]
            if entry.get("tradePrice"):
                tip.append(f"{ctx.t('wiki.price')}: {fmt(entry['tradePrice'], 0)}")
            row.setToolTip("\n".join(tip))
            self.list.addItem(row)
        rows = self.list.count()
        self.list.setFixedHeight(max(1, rows) * max(36, self.list.sizeHintForRow(0)) + 2 * self.list.frameWidth() + 2)
        self.list.setMinimumWidth(min(380, max(200, self.list.sizeHintForColumn(0) + 12)))  # longer names: tooltip
        self.list.currentItemChanged.connect(self._current_changed)
        box.addWidget(self.list)
        box.addStretch(1)

    def _current_changed(self, current: QListWidgetItem | None, _previous: Any = None) -> None:
        if current is not None:
            self.view.choose(self.trader, int(current.data(Qt.ItemDataRole.UserRole)))

    def select(self, item: int | None) -> None:
        """Mark ``item`` (None: nothing) without telling the view."""
        self.list.blockSignals(True)
        self.list.clearSelection()
        self.list.setCurrentRow(-1)
        for row in range(self.list.count()):
            entry = self.list.item(row)
            if entry is not None and entry.data(Qt.ItemDataRole.UserRole) == item:
                self.list.setCurrentRow(row)
        self.list.blockSignals(False)


class ItemOffersView(QWidget):
    """What the traders offer right now: a tab per region, its traders side by side, the chosen item's details at the
    right (the Item Inspector's, with its star)."""

    testRequested = Signal()  # "Test": send a notice now (does Windows show it?)

    def __init__(self, ctx: AppContext, icons: Icons, store: StatisticsStore):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.store = store
        self.new: set[Pair] = set()  # starred items newly on offer (highlighted until chosen or gone)
        self.current: Pair | None = None
        self.quest_data: Callable[[], Any] = lambda: None  # the wiki's quests (set by the main window)
        self.inspector: Any = None  # the Item Inspector's details, built when the first item is chosen
        self.columns: list[TraderColumn] = []
        self.regions: list[dict[str, Any]] = [r for r in ctx.data.regions.values() if r.get("id") and ctx.data.levels_for_region(r["id"])]
        self.region_ids = [str(r["id"]) for r in self.regions] + [OTHER]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.hint = label("", "dim", wrap=True)
        layout.addWidget(self.hint)
        bar = QHBoxLayout()
        self.region_strip = TabStrip([""] * len(self.region_ids), stretch=False)
        for button, region in zip(self.region_strip.buttons, self.regions):
            button.setIcon(icons.icon(region.get("icon"), 20))
            button.setIconSize(QSize(20, 20))
        self.region_strip.currentChanged.connect(lambda _: self._fill_columns())
        bar.addWidget(self.region_strip)
        bar.addStretch(1)
        self.notices_box = QCheckBox()
        self.notices_box.setChecked(bool(ctx.settings.get("offer_notices", True)))
        self.notices_box.toggled.connect(self._notices_toggled)
        bar.addWidget(self.notices_box)
        self.notify_box = QCheckBox()
        self.notify_box.setChecked(bool(ctx.settings.get("offer_notifications", True)))
        self.notify_box.setEnabled(self.notices_box.isChecked())
        self.notify_box.toggled.connect(self._notify_toggled)
        bar.addWidget(self.notify_box)
        self.test_button = QPushButton()
        self.test_button.clicked.connect(self.testRequested.emit)
        bar.addWidget(self.test_button)
        layout.addLayout(bar)
        self.legend = label("", "dim", wrap=True)
        layout.addWidget(self.legend)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.columns_area = QScrollArea()
        self.columns_area.setWidgetResizable(True)
        self.columns_area.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self.columns_layout = QHBoxLayout(holder)
        self.columns_layout.setContentsMargins(0, 4, 6, 0)
        self.columns_layout.setSpacing(8)
        self.columns_area.setWidget(holder)
        splitter.addWidget(self.columns_area)
        self.right = QStackedWidget()
        self.placeholder = label("", "dim", wrap=True)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.right.addWidget(self.placeholder)
        splitter.addWidget(self.right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        remember_splitter(ctx, splitter, "item_offers", [820, 900])
        layout.addWidget(splitter, 1)
        ctx.starredChanged.connect(self.refresh)

    # ------------------------------------------------------------------ state

    def _notices_toggled(self, on: bool) -> None:
        self.ctx.settings["offer_notices"] = on
        self.ctx.save_settings()
        self.notify_box.setEnabled(on)

    def _notify_toggled(self, on: bool) -> None:
        self.ctx.settings["offer_notifications"] = on
        self.ctx.save_settings()

    def by_region(self) -> dict[str, list[ItemOffer]]:
        """The offers per region tab; a trader in two regions in both."""
        found: dict[str, list[ItemOffer]] = {key: [] for key in self.region_ids}
        for offer in self.store.offers:
            for region in trader_regions(self.ctx, offer.trader):
                found.get(region, found[OTHER]).append(offer)
        return found

    def region_key(self) -> str:
        return self.region_ids[max(0, self.region_strip.current())]

    # ------------------------------------------------------------------ view

    def retranslate(self) -> None:
        t = self.ctx.t
        self.notices_box.setText(t("offers.notices"))
        self.notices_box.setToolTip(t("offers.noticesTip"))
        self.notify_box.setText(t("offers.notify"))
        self.notify_box.setToolTip(t("offers.notifyTip"))
        self.test_button.setText(t("offers.notifyTest"))
        self.test_button.setToolTip(t("offers.notifyTestTip"))
        self.legend.setText(t("offers.legend", star=STAR))
        self.placeholder.setText(t("offers.choose"))
        self.refresh()

    def refresh(self) -> None:
        t = self.ctx.t
        offers: list[ItemOffer] = self.store.offers
        self.hint.setText(t("live.offersWaiting") if not offers else "")
        self.hint.setVisible(not offers)
        # the highlights of items no longer on offer go
        on_offer = {(o.trader, g) for o in offers for g in o.items}
        self.new &= on_offer
        groups = self.by_region()
        starred = self.ctx.starred_items()
        for index, key in enumerate(self.region_ids):
            button = self.region_strip.buttons[index]
            region = self.regions[index] if index < len(self.regions) else None
            name = self.ctx.i18n.loca(region) if region is not None else t("offers.otherRegion")
            items = sum(len(o.items) for o in groups[key])
            hits = sum(1 for o in groups[key] for g in o.items if g in starred)
            button.setText(f"{name} ({items})" + (f"  {STAR}{hits}" if hits else ""))
            button.setVisible(key != OTHER or bool(groups[key]))
        # a region without offers shown while another has some: the first with offers
        if offers and not groups[self.region_key()]:
            first = next(i for i, key in enumerate(self.region_ids) if groups[key])
            self.region_strip.buttons[first].setChecked(True)
        self._fill_columns()

    def _fill_columns(self) -> None:
        while self.columns_layout.count():
            entry = self.columns_layout.takeAt(0)
            widget = entry.widget() if entry is not None else None
            if widget is not None:
                widget.hide()  # gone at once: several refreshes can come before the deletion
                widget.deleteLater()
        self.columns = []
        offers = sorted(self.by_region()[self.region_key()], key=lambda o: offer_name(self.ctx, o.trader).lower())
        for offer in offers:
            column = TraderColumn(self, offer.trader, offer.items)
            self.columns_layout.addWidget(column, 0, Qt.AlignmentFlag.AlignTop)
            self.columns.append(column)
        self.columns_layout.addStretch(1)
        for column in self.columns:
            column.select(self.current[1] if self.current and self.current[0] == column.trader else None)

    def choose(self, trader: int, item: int) -> None:
        """An item chosen in a trader's column: its details at the right; its highlight goes."""
        self.current = (trader, item)
        for column in self.columns:
            column.select(item if column.trader == trader else None)
        if (trader, item) in self.new:
            self.new.discard((trader, item))
            self.refresh()
        if self.inspector is None:
            from paxplanner.ui.wiki_items import ItemInspector

            ctx = self.ctx
            self.inspector = ItemInspector(
                ctx,
                self.icons,
                item_catalog(ctx),
                lambda: self.quest_data(),
                ctx.openQuest.emit,
                ctx.openResearchTech.emit,
                details_only=True,
            )
            self.right.addWidget(self.inspector)
        self.inspector.show_guid(item)
        self.right.setCurrentWidget(self.inspector)

    def show_offer(self, trader: int, item: int) -> None:
        """Show an offer (from a notice): its region's tab, the item chosen."""
        regions = trader_regions(self.ctx, trader)
        if self.region_key() not in regions and regions[0] in self.region_ids:
            self.region_strip.set_current(self.region_ids.index(regions[0]))
        self.choose(trader, item)
