"""Trade routes, In game: the routes as the game has them (from the last savegame merge or an exchange file), read
only. The list of all routes on the left, the selected route on the right: its stops in circuit order with the time of
each leg, the cargo slots of every stop, the ships, their upkeep and the circuit on the map. The times are either
calculated from the map or those of the last full cycle the savegame recorded (see ``model.game_routes``)."""

from __future__ import annotations

from datetime import datetime
from itertools import pairwise
from typing import Any

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.game_routes import GameRoute, GameShips, GameStop, LegCache, game_routes
from paxplanner.model.navigation import navigation
from paxplanner.model.routes import REGION_MAP, map_bounds, map_positions, map_specials, special_slots, transfer_reference
from paxplanner.ui import theme
from paxplanner.ui.widgets import FlowLayout, Icons, TabStrip, fmt, icon_html, label, participant_name, supplier_name

NAME, STOPS, SHIPS, ROUND_TRIP = range(4)
SORT_ROLE = Qt.ItemDataRole.UserRole + 1


def circled(index: int) -> str:
    """The stop's number as rich text (the app's fonts have no circled digits or triangles)."""
    return f"<b style='color:{theme.GOLD}'>{index + 1}</b>"


class _RouteItem(QTreeWidgetItem):
    def __lt__(self, other: QTreeWidgetItem) -> bool:
        column = self.treeWidget().sortColumn() if self.treeWidget() else 0
        mine, theirs = self.data(column, SORT_ROLE), other.data(column, SORT_ROLE)
        if mine is not None and theirs is not None:
            return mine < theirs
        return super().__lt__(other)


class GameRoutesView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.routes: list[GameRoute] = []
        self.cache = LegCache()
        self._stale = True  # the plan changed since the routes were read
        ctx.planChanged.connect(self._mark_stale)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.summary = label("", "subtitle", wrap=True)
        top.addWidget(self.summary, 1)
        # the times: calculated from the map or the last full cycle the save recorded
        self.times_strip = TabStrip(["", ""], "subTab", stretch=False)
        self.times_strip.set_current(1 if ctx.settings.get("game_routes_times") == "recorded" else 0)
        self.times_strip.currentChanged.connect(self._times_changed)
        top.addWidget(self.times_strip)
        root.addLayout(top)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        ll.addWidget(self.filter)
        self.list = QTreeWidget()
        self.list.setColumnCount(4)
        self.list.setRootIsDecorated(False)
        self.list.setAlternatingRowColors(True)
        self.list.setSortingEnabled(True)
        self.list.sortByColumn(NAME, Qt.SortOrder.AscendingOrder)
        self.list.setIconSize(QSize(20, 20))
        header = self.list.header()
        header.setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        for column in (STOPS, SHIPS, ROUND_TRIP):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.list.currentItemChanged.connect(lambda *_: self._show_selected())
        ll.addWidget(self.list, 1)
        splitter.addWidget(left)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.details_scroll = scroll
        detail = QWidget()
        self.detail_widget = detail
        self.detail = QVBoxLayout(detail)
        self.title = label("", "title", wrap=True)
        self.detail.addWidget(self.title)
        self.circuit = label("", wrap=True)
        self.circuit.setTextFormat(Qt.TextFormat.RichText)
        self.detail.addWidget(self.circuit)
        self.cards_box = QWidget()
        self.cards = FlowLayout(self.cards_box, h_spacing=10, v_spacing=10)
        self.detail.addWidget(self.cards_box)
        self.ships = label("", wrap=True)
        self.detail.addWidget(self.ships)
        self.upkeep = label("", wrap=True)
        self.detail.addWidget(self.upkeep)
        self.notes = label("", "dim", wrap=True)
        self.detail.addWidget(self.notes)
        self.detail.addStretch(1)
        scroll.setWidget(detail)
        # the details and the maps: side by side when there is room (a wide screen), else one page with the details in
        # full and the maps below them (scroll down to the maps)
        self.right = QStackedWidget()
        self.wide_split = QSplitter(Qt.Orientation.Horizontal)
        self.wide_split.setChildrenCollapsible(False)
        self.wide_split.addWidget(scroll)
        self.maps = MapsPanel()
        self.wide_split.addWidget(self.maps)
        self.right.addWidget(self.wide_split)
        self.page = QScrollArea()
        self.page.setWidgetResizable(True)
        self.page.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        self.page_layout = QVBoxLayout(page)
        self.page_layout.setContentsMargins(0, 0, 0, 0)
        self.page.setWidget(page)
        self.right.addWidget(self.page)
        self.wide = True
        self.right.installEventFilter(self)  # its width decides where the maps go
        splitter.addWidget(self.right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([560, 1000])
        root.addWidget(splitter, 1)
        self.retranslate()

    WIDE = 1400  # pixels of the right side from which the maps stand beside the details

    def eventFilter(self, watched: Any, event: Any) -> bool:
        if watched is self.right and event.type() == QEvent.Type.Resize:
            self._arrange()
        return super().eventFilter(watched, event)

    def _arrange(self) -> None:
        wide = self.right.width() >= self.WIDE
        if wide != self.wide:
            self.wide = wide
            if wide:  # details | maps
                self.page_layout.removeWidget(self.detail_widget)
                self.page_layout.removeWidget(self.maps)
                self.details_scroll.setWidget(self.detail_widget)
                self.wide_split.insertWidget(1, self.maps)
                self.maps.setMinimumHeight(180)
                self.maps.setMaximumHeight(QWIDGETSIZE_MAX)
                self.right.setCurrentWidget(self.wide_split)
            else:  # one page: the details in full, the maps below
                detail = self.details_scroll.takeWidget()
                self.page_layout.addWidget(detail)
                self.page_layout.addWidget(self.maps)
                detail.show()
                self.right.setCurrentWidget(self.page)
        self._fit_details()

    MAPS_MIN_HEIGHT = 420  # the maps below the details: at least this high, else as high as the page shows

    def _fit_details(self) -> None:
        """Maps beside the route: a route of up to four stops gets its stop cards in one row, the maps the rest. Maps
        below the route: as high as the page (scroll down to them)."""
        if not self.wide:
            height = max(self.MAPS_MIN_HEIGHT, self.page.viewport().height() - 8)
            self.maps.setMinimumHeight(height)
            self.maps.setMaximumHeight(height)
            return
        total = self.wide_split.width()
        route = self.selected()
        width = int(total * 0.4)
        if route is not None and 0 < len(route.stops) <= 4:
            cards = [w for i in range(self.cards.count()) if (item := self.cards.itemAt(i)) and (w := item.widget())]
            margins = self.detail.contentsMargins()
            row = sum(c.sizeHint().width() for c in cards) + 10 * max(0, len(cards) - 1)
            # the margins, a scroll bar, the splitter handle and the frame
            row += margins.left() + margins.right() + self.details_scroll.verticalScrollBar().sizeHint().width() + 40
            width = max(width, row)
        width = min(width, total - 600)  # the maps keep a usable width
        self.wide_split.setSizes([width, max(0, total - width)])

    # ------------------------------------------------------------------ texts

    def retranslate(self) -> None:
        t = self.ctx.t
        self.filter.setPlaceholderText(t("gameRoutes.filter"))
        self.list.setHeaderLabels([t("gameRoutes.route"), t("gameRoutes.stops"), t("routes.ships"), t("routes.roundTrip")])
        self.list.headerItem().setToolTip(ROUND_TRIP, self._trip_tip())
        self.times_strip.set_labels([t("gameRoutes.calculated"), t("gameRoutes.recorded")])
        self.times_strip.buttons[0].setToolTip(t("gameRoutes.calculatedTip"))
        self.times_strip.buttons[1].setToolTip(t("gameRoutes.recordedTip"))

    def recorded(self) -> bool:
        """The times of the last full cycle the save recorded instead of those calculated from the map."""
        return self.times_strip.current() == 1

    def _times_changed(self, index: int) -> None:
        self.ctx.settings["game_routes_times"] = "recorded" if index == 1 else "calculated"
        self.list.headerItem().setToolTip(ROUND_TRIP, self._trip_tip())
        if self.routes or not self._stale:
            self.refresh()

    def _trip_tip(self) -> str:
        return self.ctx.t("gameRoutes.recordedTip" if self.recorded() else "gameRoutes.roundTripTip")

    def trip(self, route: GameRoute) -> float | None:
        """The route's round trip in the chosen times."""
        return route.recorded_round_trip if self.recorded() else route.round_trip

    def _shown(self, route: GameRoute) -> GameShips | None:
        """The ships whose times are shown: the slowest."""
        if self.recorded():
            return route.recorded_slowest or (route.ships[0] if route.ships else None)
        return route.slowest

    def route_name(self, route: GameRoute) -> str:
        return route.name or self.ctx.t("gameRoutes.unnamed", id=route.id)

    def stop_name(self, stop: GameStop) -> str:
        if stop.place is not None:
            return supplier_name(self.ctx, stop.place)
        if stop.owner is not None:
            return participant_name(self.ctx, stop.owner)
        return self.ctx.t("gameRoutes.unknownStop")

    def _duration(self, seconds: float | None) -> str:
        from paxplanner.ui.routes_view import duration

        return duration(seconds) if seconds is not None else "?"

    # ------------------------------------------------------------------ fill

    def _mark_stale(self) -> None:
        self._stale = True

    def refresh(self) -> None:
        """Fills the list; the routes are read again after a change of the plan (positions, ship templates and effects
        count for the times)."""
        t = self.ctx.t
        if self._stale:
            self.cache = LegCache()
            self.routes = game_routes(self.ctx.data, self.ctx.plan, self.cache)
            self._stale = False
        source = (self.ctx.plan.ext.get("raw") or {}).get("source") or {}
        parts: list[str] = []
        if source.get("file"):
            saved = source.get("saveTime")
            try:
                when = datetime.fromisoformat(str(saved)).astimezone().strftime("%d.%m.%Y %H:%M") if saved else ""
            except ValueError:
                when = str(saved)
            parts.append(t("gameRoutes.source", file=source["file"], time=when) if when else str(source["file"]))
        parts.append(t("gameRoutes.summary", routes=len(self.routes), ships=sum(r.ship_count for r in self.routes)))
        if self.recorded():
            parts.append(t("gameRoutes.recordedCount", count=sum(1 for r in self.routes if r.recorded_round_trip is not None)))
        self.summary.setText(" · ".join(parts))
        chosen = self.list.currentItem()
        selected = chosen.data(NAME, Qt.ItemDataRole.UserRole) if chosen is not None else None
        self.list.setSortingEnabled(False)
        self.list.blockSignals(True)
        self.list.clear()
        current: QTreeWidgetItem | None = None
        for order, route in enumerate(self.routes):
            item = _RouteItem()
            item.setText(NAME, self.route_name(route))
            item.setData(NAME, Qt.ItemDataRole.UserRole, order)
            item.setData(NAME, SORT_ROLE, (self.route_name(route).casefold(), order))
            item.setText(STOPS, str(len(route.stops)))
            item.setData(STOPS, SORT_ROLE, len(route.stops))
            item.setText(SHIPS, str(route.ship_count) if route.ships else t("gameRoutes.noShips"))
            item.setData(SHIPS, SORT_ROLE, route.ship_count)
            trip = self.trip(route)
            if self.recorded() and route.ships and trip is None:
                item.setText(ROUND_TRIP, "–")
                item.setToolTip(ROUND_TRIP, t("gameRoutes.recordedNone"))
            else:
                item.setText(ROUND_TRIP, self._duration(trip) if route.ships else "–")
            item.setData(ROUND_TRIP, SORT_ROLE, trip if trip is not None else 1e12)
            for column in (STOPS, SHIPS, ROUND_TRIP):
                item.setTextAlignment(column, Qt.AlignmentFlag.AlignCenter)
            ship = self._ship(route)
            if ship is not None:
                item.setIcon(NAME, self.icons.icon(ship.get("icon"), 20))
            if not route.ships:
                for column in range(4):
                    item.setForeground(column, Qt.GlobalColor.gray)
            item.setToolTip(NAME, " → ".join(self.stop_name(s) for s in route.stops))
            self.list.addTopLevelItem(item)
            if order == selected:
                current = item
        self.list.setSortingEnabled(True)
        self._apply_filter()
        if current is None:
            current = next((item for item in self._items() if not item.isHidden()), None)
        if current is not None:
            self.list.setCurrentItem(current)
        self.list.blockSignals(False)
        self._show_selected()

    def _ship(self, route: GameRoute) -> dict[str, Any] | None:
        if not route.ships:
            return None
        guid = route.ships[0].template.ship
        return next((s for s in self.ctx.data.ships.get("ships", []) if s["guid"] == guid), None)

    def _items(self) -> list[QTreeWidgetItem]:
        return [item for i in range(self.list.topLevelItemCount()) if (item := self.list.topLevelItem(i)) is not None]

    def _apply_filter(self) -> None:
        """Route names, the names of its stops and its goods."""
        text = self.filter.text().strip().casefold()
        for item in self._items():
            route = self.routes[item.data(NAME, Qt.ItemDataRole.UserRole)]
            if not text:
                item.setHidden(False)
                continue
            words = [self.route_name(route)] + [self.stop_name(s) for s in route.stops]
            words += [self.ctx.name(slot.product) for s in route.stops for slot in s.slots]
            item.setHidden(not any(text in w.casefold() for w in words))

    def selected(self) -> GameRoute | None:
        item = self.list.currentItem()
        return self.routes[item.data(NAME, Qt.ItemDataRole.UserRole)] if item is not None else None

    # ------------------------------------------------------------------ the selected route

    def _clear_cards(self) -> None:
        while self.cards.count():
            child = self.cards.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                widget.hide()  # deleted later: until then it would still show behind the new cards
                widget.deleteLater()

    def _show_selected(self) -> None:
        t = self.ctx.t
        route = self.selected()
        self._clear_cards()
        if route is None:
            self.title.setText(t("gameRoutes.none") if not self.routes else t("gameRoutes.select"))
            for widget in (self.circuit, self.ships, self.upkeep, self.notes):
                widget.setText("")
            self.maps.show_maps([], [])
            return
        recorded = self.recorded()
        ships = self._shown(route)
        cycle = ships.recorded if ships is not None and recorded else None
        if not route.ships:
            trip = "–"
        elif recorded and cycle is None:
            trip = t("gameRoutes.recordedNone")
        else:
            trip = self._duration(self.trip(route))
        self.title.setText(f"{self.route_name(route)} &nbsp;·&nbsp; {t('routes.roundTrip')}: <b>{trip}</b>")
        self.title.setToolTip(self._trip_tip())
        # the circuit: ① A —3:10→ ② B —2:40→ ③ C —4:30→ ①
        parts: list[str] = []
        for index, stop in enumerate(route.stops):
            name = self.stop_name(stop)
            colour = theme.FG_MAIN if stop.place is not None else theme.FG_DIM
            parts.append(f"<span style='color:{colour}'>{circled(index)}&nbsp;{name}</span>")
            if recorded:
                leg = cycle.legs[index] if cycle is not None and index < len(cycle.legs) else None
                arrow = f"&nbsp;— {self._duration(leg)} →&nbsp;" if leg is not None else "&nbsp;→&nbsp;"
            else:
                leg = ships.legs[index] if ships is not None and index < len(ships.legs) else None
                arrow = f"&nbsp;— {self._duration(leg)} →&nbsp;" if ships is not None else "&nbsp;→&nbsp;"
            parts.append(f"<span style='color:{theme.GOLD_SOFT}'>{arrow}</span>")
        if route.stops:
            parts.append(circled(0))
        self.circuit.setText("".join(parts))
        for index, stop in enumerate(route.stops):
            self.cards.addWidget(self._card(route, index, stop))
        self._fill_ships(route)
        notes: list[str] = []
        if recorded:
            if route.ships and cycle is None and ships is not None:
                notes.append(t(f"gameRoutes.{ships.unrecorded or 'noCycle'}"))
            if cycle is not None and cycle.ships > 1:
                notes.append(t("gameRoutes.recordedShips", count=cycle.ships))
        elif route.ships and route.round_trip is None:
            notes.append(t("gameRoutes.missingPosition"))
        if any(s.place is None and s.owner is None for s in route.stops):
            notes.append(t("gameRoutes.removedStop"))
        if len({id(s.template) for s in route.ships}) > 1:
            notes.append(t("gameRoutes.slowest"))
        if not recorded:
            notes.append(t("gameRoutes.estimateNote"))
        elif cycle is not None:
            notes.append(t("gameRoutes.recordedNote", age=self._duration(cycle.age) if cycle.age >= 1 else "0:00 min"))
        self.notes.setText("<br>".join(notes))
        self._fill_map(route)
        QTimer.singleShot(0, self._fit_details)  # once the new cards are laid out

    def _card(self, route: GameRoute, index: int, stop: GameStop) -> QWidget:
        t = self.ctx.t
        card = QFrame()
        card.setObjectName("card")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setStyleSheet(f"QFrame#card {{ border: 1px solid {theme.GOLD_SOFT}; border-radius: 6px; }}")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)
        title = label(f"<b>{circled(index)} {self.stop_name(stop)}</b>")
        if stop.place is None and stop.owner is None:
            title.setToolTip(t("gameRoutes.removedStop"))
        layout.addWidget(title)
        # the slots in the ship's order, the loading ones first, as the game lists them
        ordered = sorted(stop.slots, key=lambda s: (not s.load, s.slot))
        for number, slot in enumerate(ordered):
            if number == 0 or slot.load != ordered[number - 1].load:
                colour = theme.GREEN if slot.load else theme.GOLD
                heading = t("gameRoutes.load" if slot.load else "gameRoutes.unload")
                layout.addWidget(label(f"<span style='color:{colour}'>{heading[:1].upper() + heading[1:]}</span>"))
            ghost = f" <span style='color:{theme.FG_DIM}'>({t('gameRoutes.ghost')})</span>" if slot.ghost else ""
            line = label(f"&nbsp;&nbsp;{icon_html(self.ctx.data.icon_of(slot.product), 20)}&nbsp;{fmt(slot.amount, 0)}&nbsp;t{ghost}")
            tip = t(
                "gameRoutes.slotTip",
                good=self.ctx.name(slot.product),
                mode=t("gameRoutes.load" if slot.load else "gameRoutes.unload"),
                amount=fmt(slot.amount, 0),
                slot=slot.slot + 1,
            )
            if slot.ghost:
                tip += "\n" + t("gameRoutes.ghostTip")
            line.setToolTip(tip)
            layout.addWidget(line)
        if not stop.slots:
            layout.addWidget(label(t("gameRoutes.noSlots"), "dim"))
        ships = route.slowest
        if ships is not None and index < len(ships.loads) and not self.recorded():
            info = label(
                t(
                    "gameRoutes.stopInfo",
                    handling=self._duration(ships.handling[index]) if index < len(ships.handling) else "–",
                    tons=fmt(ships.loads[index], 0),
                ),
                "dim",
            )
            info.setToolTip(t("gameRoutes.stopInfoTip"))
            layout.addWidget(info)
        return card

    def _fill_ships(self, route: GameRoute) -> None:
        t = self.ctx.t
        data = self.ctx.data
        if not route.ships:
            self.ships.setText(f"<b>{t('routes.ships')}:</b> {t('gameRoutes.noShips')}")
            self.upkeep.setText("")
            return
        lines: list[str] = []
        for group in route.ships:
            ship = next((s for s in data.ships.get("ships", []) if s["guid"] == group.template.ship), None)
            name = self.ctx.i18n.loca(ship) if ship else str(group.template.ship)
            known = data.ships.get("modules") or {}
            modules = ", ".join(self.ctx.i18n.loca(known[str(m)]) if str(m) in known else self.ctx.name(m) for m in group.template.modules)
            icon = data.icon_path(ship["icon"]) if ship and ship.get("icon") else None
            text = f"{icon_html(icon, 22)}&nbsp;{group.count} × {name}"
            if modules:
                text += f" ({modules})"
            if group.template.name:
                text += f" &nbsp;<span style='color:{theme.FG_DIM}'>[{group.template.name}]</span>"
            if group.stats is not None:
                text += " &nbsp;·&nbsp; " + t("gameRoutes.capacity", slots=group.stats.slots, tons=fmt(group.stats.capacity, 0))
            if len(route.ships) > 1:
                if self.recorded():
                    trip = self._duration(group.recorded.round_trip) if group.recorded is not None else "–"
                else:
                    trip = self._duration(group.round_trip)
                text += f" &nbsp;·&nbsp; {t('routes.roundTrip')} {trip}"
            lines.append(text)
        self.ships.setText(f"<b>{t('routes.ships')}:</b><br>" + "<br>".join(lines))
        from paxplanner.ui.routes_view import upkeep_text

        upkeep = route.upkeep(data, self.ctx.plan)
        inline = "&nbsp; ".join(f"{icon_html(data.icon_of(g), 18)}&nbsp;{fmt(v, 0)}" for g, v in upkeep.items()) or "–"
        self.upkeep.setText(f"<b>{t('routes.upkeep')}:</b> {inline}")
        self.upkeep.setToolTip(upkeep_text(self.ctx, upkeep))

    def _fill_map(self, route: GameRoute) -> None:
        """A map per province the route calls in (in the order of its stops): its islands, the stops numbered, the legs
        inside it and those leaving it towards its edge; between two maps the legs from one to the other with the
        transfer time between the provinces."""
        from paxplanner.ui.routes_view import egypt_image

        t = self.ctx.t
        data, plan = self.ctx.data, self.ctx.plan
        placed = [(i, s) for i, s in enumerate(route.stops) if s.island is not None]
        regions: list[str | None] = []
        for _, stop in placed:
            region = data.session_region(stop.island.session)  # type: ignore[union-attr]
            if region not in regions:
                regions.append(region)
        if not placed:
            self.maps.show_maps([], [])
            return
        count = len(route.stops)
        ships = self._shown(route) if self.recorded() else route.slowest
        stats = ships.stats if ships is not None else None
        cycle = ships.recorded if ships is not None and self.recorded() else None
        transfers = data.ships.get("transfers") or {}
        reference = transfer_reference(data)

        def region_of(stop: GameStop) -> str | None:
            return data.session_region(stop.island.session) if stop.island is not None else None  # type: ignore[union-attr]

        def direction(stop: GameStop, other: GameStop) -> str | None:
            entry = (transfers.get(str(stop.island.session)) or {}).get(str(other.island.session)) or {}  # type: ignore[union-attr]
            return entry.get("direction")

        maps: list[dict[str, Any]] = []
        for region in regions:
            positions = map_positions(data, plan, region) + [
                {**s, "label": t(f"routes.slot{s['special']}", n=s["label"].rsplit(" ", 1)[-1])} for s in special_slots(data, plan, region)
            ]
            here = [(i, s) for i, s in placed if region_of(s) == region]
            assigned: dict[str, str] = {}
            for index, stop in here:
                slot = stop.island.map_slot  # type: ignore[union-attr]
                if slot:  # the map's font: plain numbers (a ship calling twice: "1, 3")
                    assigned[slot] = (assigned[slot] + ", " if slot in assigned else "") + str(index + 1)
            for slot, numbers in list(assigned.items()):
                stop = next(s for _, s in here if s.island.map_slot == slot)  # type: ignore[union-attr]
                assigned[slot] = f"{numbers} · {self.stop_name(stop)}"
            lines: list[tuple[str, str]] = []
            edge_lines: list[tuple[str, str]] = []
            exits: dict[str, list[str]] = {}
            for index, stop in enumerate(route.stops):
                following = route.stops[(index + 1) % count]
                a, b = stop.island, following.island
                ra, rb = region_of(stop), region_of(following)
                if a is None or b is None or not a.map_slot or not b.map_slot or (a.map_slot == b.map_slot and ra == rb):
                    continue
                if ra == region == rb:
                    lines.append((a.map_slot, b.map_slot))
                elif region in (ra, rb) and ra != rb:  # leaving or entering the province
                    mine, other = (stop, following) if ra == region else (following, stop)
                    edge = direction(mine, other)
                    if edge:
                        edge_lines.append((mine.island.map_slot, edge))  # type: ignore[union-attr]
                        text = f"{self._region_name(region_of(other))}"
                        if text not in exits.setdefault(edge, []):
                            exits[edge].append(text)
            nav = navigation(data) if REGION_MAP.get(region or "") == "egypt" else None
            paths: list[list[tuple[float, float]]] = []
            if nav is not None and stats is not None:
                for index, stop in enumerate(route.stops):
                    following = route.stops[(index + 1) % count]
                    if stop.place is None or following.place is None or stop.place == following.place:
                        continue
                    if region not in (region_of(stop), region_of(following)):
                        continue
                    trip = self.cache.voyage(data, plan, stop, following)
                    for start, end in trip.paths_out:
                        path = nav.path(start, end, stats.along_speed, stats.against_speed, stats.sea_time_factor)
                        if path is not None:
                            paths.append(path.points(nav.cell, nav.size))
                if paths:
                    lines, edge_lines = [], []
            maps.append(
                {
                    "title": t("gameRoutes.mapTitle", region=self._region_name(region)),
                    "region": region,
                    "args": (
                        positions,
                        map_specials(data, plan, region),
                        map_bounds(data, plan, region),
                        assigned,
                        lines,
                        [(edge, " | ".join(f"→ {name}" for name in names)) for edge, names in exits.items()],
                        None,
                        egypt_image(nav) if nav is not None else None,
                        nav.cell if nav is not None else 8,
                        paths,
                    ),
                    "edge_lines": edge_lines,
                }
            )
        # the legs between neighbouring maps: forward = from the earlier map to the later one
        arrows: list[list[tuple[bool, str, str]]] = []
        for left, right in pairwise(regions):
            crossings: list[tuple[bool, str, str]] = []
            for index, stop in enumerate(route.stops):
                following = route.stops[(index + 1) % count]
                ra, rb = region_of(stop), region_of(following)
                if {ra, rb} != {left, right} or ra == rb:
                    continue
                head = f"{index + 1} {self.stop_name(stop)} → {(index + 1) % count + 1} {self.stop_name(following)}"
                parts: list[str] = []
                if stats is not None and stop.place is not None and following.place is not None:
                    trip = self.cache.voyage(data, plan, stop, following)
                    if trip.transfer:
                        parts.append(t("gameRoutes.transfer", time=self._duration(stats.transfer_seconds(trip.transfer, reference))))
                if self.recorded():
                    leg = cycle.legs[index] if cycle is not None and index < len(cycle.legs) else None
                else:
                    leg = ships.legs[index] if ships is not None and index < len(ships.legs) else None
                if leg is not None:
                    parts.append(t("gameRoutes.leg", time=self._duration(leg)))
                crossings.append((ra == left, head, " · ".join(parts)))
            arrows.append(crossings)
        self.maps.show_maps(maps, arrows, t("gameRoutes.transferTip"))

    def _region_name(self, region: str | None) -> str:
        entry = self.ctx.data.region_by_id.get(region or "")
        return self.ctx.i18n.loca(entry) if entry else str(region)


class CrossingArrow(QWidget):
    """The legs between two neighbouring maps: an arrow per leg towards the map it sails to, with its stops and times
    (forward = towards the later map: right, or down when the maps are stacked)."""

    def __init__(self) -> None:
        super().__init__()
        self.crossings: list[tuple[bool, str, str]] = []
        self.horizontal = True

    COLUMN = 330  # stacked maps: the width of each side's arrows with their texts

    def set_crossings(self, crossings: list[tuple[bool, str, str]], horizontal: bool) -> None:
        self.crossings, self.horizontal = crossings, horizontal
        # beside the maps the texts wrap and the widget grows in height; between stacked maps they are cut short when the
        # room runs out (the panel can be made narrow with the splitter)
        if horizontal:
            self.setMinimumWidth(90)
            self.setMaximumWidth(230)
            self._fit_height()
        else:
            # stacked maps: the legs down on the left of the middle, those up on the right
            rows = max(sum(1 for c in crossings if c[0]), sum(1 for c in crossings if not c[0]), 1)
            height = 56 * rows
            self.setMinimumSize(120, height)
            self.setMaximumSize(QWIDGETSIZE_MAX, height)
        self.updateGeometry()
        self.update()

    WRAP = Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap

    @staticmethod
    def _fonts() -> tuple[QFont, QFont]:
        return QFont(theme.BODY_FONT, 9), QFont(theme.BODY_FONT, 9, QFont.Weight.Bold)

    def _rows(self, width: int) -> list[tuple[int, int, str]]:
        """Beside the maps: per leg the height of its wrapped stops, of its times and the times as drawn (transfer and
        leg on two lines when one is too narrow)."""
        plain, bold = self._fonts()
        heads, times_metrics = QFontMetrics(plain), QFontMetrics(bold)
        room = max(10, width - 8)
        rows: list[tuple[int, int, str]] = []
        for _, head, times in self.crossings:
            if times_metrics.horizontalAdvance(times) > room:
                times = times.replace(" · ", "\n")
            head_height = heads.boundingRect(QRect(0, 0, room, 10000), int(self.WRAP), head).height()
            times_height = times_metrics.boundingRect(QRect(0, 0, room, 10000), int(self.WRAP), times).height()
            rows.append((head_height, times_height, times))
        return rows

    ROW_GAP = 14  # beside the maps: between the stops' text and the arrow, the arrow and the times, and two legs

    def _fit_height(self) -> None:
        if not self.horizontal:
            return
        rows = self._rows(max(self.minimumWidth(), min(self.width(), self.maximumWidth())))
        height = max(60, sum(h + t + 3 * self.ROW_GAP for h, t, _ in rows))
        if height != self.minimumHeight() or height != self.maximumHeight():
            self.setMinimumHeight(height)
            self.setMaximumHeight(height)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._fit_height()

    def sizeHint(self) -> QSize:
        """Beside the maps as wide as allowed when there is room (the maps take what is left), narrower when not."""
        return QSize(self.maximumWidth() if self.horizontal else self.minimumWidth(), self.minimumHeight())

    def paintEvent(self, event: Any) -> None:
        if not self.crossings:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.horizontal:
            self._paint_beside(p)
            p.end()
            return
        middle = self.width() / 2.0
        column = min(float(self.COLUMN), (self.width() - 16) / 2.0)
        rows = {True: 0, False: 0}  # the row of each side
        for forward, head, times in self.crossings:
            # stacked maps: down on the left of the middle (texts to the arrow's right), up on the right (texts to its
            # left), so the two directions stand apart
            top = rows[forward] * 56.0
            rows[forward] += 1
            x = middle - column + 4 if forward else middle + column - 4
            a, b = QPointF(x, top + 4), QPointF(x, top + 52)
            room = max(10.0, column - 24)
            if forward:
                text, below = QRectF(x + 14, top + 6, room, 20), QRectF(x + 14, top + 26, room, 20)
                flags = Qt.AlignmentFlag.AlignLeft
            else:
                text, below = QRectF(x - 14 - room, top + 6, room, 20), QRectF(x - 14 - room, top + 26, room, 20)
                flags = Qt.AlignmentFlag.AlignRight
            self._arrow(p, a, b, forward)
            p.setFont(QFont(theme.BODY_FONT, 9))
            p.setPen(QColor(theme.FG_MAIN))
            elided = p.fontMetrics().elidedText(head, Qt.TextElideMode.ElideRight, int(text.width()))
            p.drawText(text, flags | Qt.AlignmentFlag.AlignBottom, elided)
            p.setFont(QFont(theme.BODY_FONT, 9, QFont.Weight.Bold))
            p.setPen(QColor(theme.GOLD))
            p.drawText(
                below, flags | Qt.AlignmentFlag.AlignTop, p.fontMetrics().elidedText(times, Qt.TextElideMode.ElideRight, int(below.width()))
            )
        p.end()

    def _paint_beside(self, p: QPainter) -> None:
        """Beside the maps: per leg its stops (wrapped), the arrow and the times below it, the legs one under the other
        and the whole in the middle of the height."""
        plain, bold = self._fonts()
        rows = self._rows(self.width())
        top = (self.height() - sum(h + t + 3 * self.ROW_GAP for h, t, _ in rows)) / 2.0 + self.ROW_GAP / 2.0
        room = self.width() - 8
        for (forward, head, _), (head_height, times_height, times) in zip(self.crossings, rows, strict=True):
            p.setFont(plain)
            p.setPen(QColor(theme.FG_MAIN))
            p.drawText(QRectF(4, top, room, head_height), int(self.WRAP), head)
            y = top + head_height + self.ROW_GAP / 2.0
            self._arrow(p, QPointF(8, y), QPointF(self.width() - 8, y), forward)
            p.setFont(bold)
            p.setPen(QColor(theme.GOLD))
            p.drawText(QRectF(4, y + self.ROW_GAP / 2.0, room, times_height), int(self.WRAP), times)
            top += head_height + times_height + 3 * self.ROW_GAP

    @staticmethod
    def _arrow(p: QPainter, a: QPointF, b: QPointF, forward: bool) -> None:
        if not forward:
            a, b = b, a
        p.setPen(QPen(QColor(theme.GOLD), 2))
        p.drawLine(a, b)
        direction = b - a
        length = (direction.x() ** 2 + direction.y() ** 2) ** 0.5 or 1.0
        unit = QPointF(direction.x() / length, direction.y() / length)
        normal = QPointF(-unit.y(), unit.x())
        p.setBrush(QColor(theme.GOLD))
        p.drawPolygon(QPolygonF([b, b - unit * 12 + normal * 6, b - unit * 12 - normal * 6]))


QWIDGETSIZE_MAX = 16777215


class MapsPanel(QWidget):
    """The route's maps, one per province, side by side or stacked (whichever gives the larger maps), with the legs
    between them."""

    def __init__(self) -> None:
        super().__init__()
        self.layout_box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        # a fixed small minimum: else it follows the layout and grows when the maps stack, so that the splitter jumps
        # and its handle can't be dragged back
        self.setMinimumSize(240, 180)
        self.cells: list[tuple[QWidget, Any, Any]] = []  # (cell, title, canvas)
        self.arrows: list[CrossingArrow] = []
        self.crossings: list[list[tuple[bool, str, str]]] = []
        self.shown = 0

    def _cell(self, index: int) -> tuple[QWidget, Any, Any]:
        from paxplanner.ui.routes_view import MapCanvas

        while len(self.cells) <= index:
            cell = QWidget()
            box = QVBoxLayout(cell)
            box.setContentsMargins(0, 0, 0, 0)
            title = label("", "subtitle")
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            box.addWidget(title)
            canvas = MapCanvas()
            canvas.setMinimumSize(120, 120)
            box.addWidget(canvas, 1)
            if self.cells:
                arrow = CrossingArrow()
                self.arrows.append(arrow)
                self.layout_box.addWidget(arrow, 0)
            self.layout_box.addWidget(cell, 1)
            self.cells.append((cell, title, canvas))
        return self.cells[index]

    def canvases(self) -> list[Any]:
        return [canvas for _, _, canvas in self.cells[: self.shown]]

    def show_maps(self, maps: list[dict[str, Any]], arrows: list[list[tuple[bool, str, str]]], tip: str = "") -> None:
        for index, entry in enumerate(maps):
            cell, title, canvas = self._cell(index)
            title.setText(entry["title"])
            canvas.edge_lines = entry.get("edge_lines") or []
            canvas.set_map(*entry["args"], view=entry.get("region"))
            cell.show()
        for index, (cell, _, canvas) in enumerate(self.cells):
            if index >= len(maps):
                canvas.set_map([], [], (0.0, 2048.0), {}, [], [])
                cell.hide()
        self.shown = len(maps)
        self.crossings = arrows
        for index, arrow in enumerate(self.arrows):
            arrow.setToolTip(tip)
            arrow.setVisible(index < len(arrows) and index + 1 < len(maps))
        self._orient()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._orient()

    def _orient(self) -> None:
        """Side by side when that gives the larger maps, else one below the other."""
        n = max(1, self.shown)
        side_by_side = min((self.width() - 230 * (n - 1)) / n, self.height())
        stacked = min(self.width(), (self.height() - 60 * (n - 1)) / n)
        horizontal = n == 1 or side_by_side >= stacked
        self.layout_box.setDirection(QBoxLayout.Direction.LeftToRight if horizontal else QBoxLayout.Direction.TopToBottom)
        for index, arrow in enumerate(self.arrows):
            crossings = self.crossings[index] if index < len(self.crossings) else []
            if horizontal != arrow.horizontal or crossings != arrow.crossings:
                arrow.set_crossings(crossings, horizontal)
            # beside the maps: in the middle of their height; between stacked maps: the full width
            self.layout_box.setAlignment(arrow, Qt.AlignmentFlag.AlignCenter if horizontal else Qt.AlignmentFlag(0))
