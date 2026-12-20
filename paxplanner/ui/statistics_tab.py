"""Statistics tab: live production statistics from the running game (statistics pipe)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.live.protocol import AreaStatistics, Message, MessageType, ProductionEntry
from paxplanner.live.sources import PipeSource, ReplaySource, Source, SseSource
from paxplanner.live.store import StatisticsStore
from paxplanner.paths import REPLAY_DIR
from paxplanner.ui import theme
from paxplanner.ui.live_trade import ItemOffersView, TradeRoutesView
from paxplanner.ui.offer_notice import OfferNotifier
from paxplanner.ui.widgets import Icons, LineChart, Panel, TabStrip, fmt, label, paint_ratio_bar, remember_splitter

ROW_HEIGHT = 56


def _all_icon() -> QIcon:
    """Three horizontal bars (the in-game "all goods" filter)."""
    pix = QPixmap(22, 22)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.FG_MAIN))
    for y in (4, 10, 16):
        p.drawRect(2, y, 18, 3)
    p.end()
    return QIcon(pix)


class LiveController(QObject):
    """Owns the live sources; forwards thread callbacks as Qt signals (queued into the GUI thread)."""

    areaReceived = Signal(object)
    statusChanged = Signal(str, str, str)  # source, state, detail
    sessionChanged = Signal(object)
    dataReceived = Signal(object)  # protocol 3: trade routes, item offers

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.sources: list[Source] = []
        self.states: dict[str, str] = {}
        self.details: dict[str, str] = {}  # pipe: why it is not connected yet (missing / busy / denied)

    def _callbacks(self, name: str) -> tuple[Any, Any, Any, Any]:
        return (
            lambda area: self._emit(self.areaReceived, area),
            lambda state, detail: self._status(name, state, detail),
            lambda session: self._emit(self.sessionChanged, session),
            lambda message: self._emit(self.dataReceived, message),
        )

    @staticmethod
    def _emit(signal: Any, *args: Any) -> None:
        # Reader threads may still deliver data while the window is being destroyed.
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    def _status(self, name: str, state: str, detail: str) -> None:
        self.states[name] = state
        self.details[name] = detail
        self._emit(self.statusChanged, name, state, detail)

    def start(self, mode: str) -> None:
        self.stop()
        if mode in ("auto", "pipe") and PipeSource.available():
            self.sources.append(PipeSource(*self._callbacks("pipe")))
        if mode in ("auto", "sse"):
            self.sources.append(
                SseSource(*self._callbacks("sse"), url=self.ctx.settings.get("feed_url") or "http://127.0.0.1:53117/statistics")
            )
        if mode == "replay":
            file = self.ctx.settings.get("replay_file")
            path = Path(file) if file and Path(file).exists() else REPLAY_DIR / "test-replay-data.jsonl"
            self.sources.append(ReplaySource(*self._callbacks("replay"), path=path))
        for source in self.sources:
            source.start()

    def stop(self) -> None:
        for source in self.sources:
            source.stop()
        self.sources = []
        self.states = {}
        self.details = {}

    @property
    def connected(self) -> bool:
        return any(state == "connected" for state in self.states.values())


class ProductModel(QAbstractTableModel):
    COLUMNS = 4  # product+bars | delta | productivity | money

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[ProductionEntry] = []
        self.headers: list[str] = ["", "", "", ""]

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        if role == Qt.ItemDataRole.TextAlignmentRole and orientation == Qt.Orientation.Horizontal and section:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def set_rows(self, rows: list[ProductionEntry]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return self.COLUMNS

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role == Qt.ItemDataRole.UserRole and index.isValid():
            return self.rows[index.row()]
        return None


class ProductDelegate(QStyledItemDelegate):
    def __init__(self, tab: StatisticsTab):
        super().__init__(tab)
        self.tab = tab

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:
        return QSize(100, ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> None:
        entry: ProductionEntry = index.data(Qt.ItemDataRole.UserRole)
        rect = QRectF(option.rect).adjusted(0, 3, 0, -3)
        selected = self.tab.selected_product == entry.product
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(theme.BURGUNDY) if selected else QColor(theme.BG_ROW if index.row() % 2 == 0 else theme.BG_ROW_ALT)
        painter.fillRect(rect, bg)
        if selected:
            painter.setPen(QPen(QColor(theme.PARCHMENT), 2))
            painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.setFont(theme.body_font(11))
        column = index.column()
        if column == 0:
            pix = self.tab.icons.pixmap(entry.product, 40)
            painter.drawPixmap(int(rect.left() + 8), int(rect.center().y() - 20), pix)
            gen_text = f"{fmt(entry.generation, 1)}/{fmt(entry.perfect_generation, 1)}"
            con_text = f"{fmt(entry.consumption, 1)}/{fmt(entry.perfect_consumption, 1)}"
            # fixed text column: all bars have the same length and end at the same position
            text_w = painter.fontMetrics().horizontalAdvance("8888.8/8888.8") + 6
            icon_x = rect.left() + 56
            x = icon_x + 22
            bar_w = max(40.0, rect.right() - x - text_w - 12)
            gen_rect = QRectF(x, rect.top() + 8, bar_w, 14)
            con_rect = QRectF(x, rect.top() + 28, bar_w, 14)
            painter.drawPixmap(int(icon_x), int(gen_rect.top() - 2), self.tab.icons.pixmap(self.tab.data_icon("productivity"), 18))
            painter.drawPixmap(int(icon_x), int(con_rect.top() - 2), self.tab.icons.pixmap(self.tab.data_icon("consumption"), 18))
            # both bars share one scale, so production and consumption can be compared at a glance
            scale = max(entry.perfect_generation, entry.generation, entry.perfect_consumption, entry.consumption, 1e-9)
            paint_ratio_bar(painter, gen_rect, entry.generation, scale, theme.GREEN, gen_text, text_w)
            paint_ratio_bar(painter, con_rect, entry.consumption, scale, theme.BEIGE_BAR, con_text, text_w)
        elif column == 1:
            delta = entry.delta
            color = theme.GREEN if delta > 0.05 else theme.RED if delta < -0.05 else theme.FG_DIM
            text_rect = QRectF(rect.left(), rect.top(), rect.width() - 34, rect.height())
            painter.setPen(QColor(theme.FG_MAIN))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, fmt(delta, 1, sign=False))
            box = QRectF(rect.right() - 26, rect.top() + 4, 20, rect.height() - 8)
            painter.fillRect(box, QColor(color).darker(150))
            painter.setBrush(QColor(theme.FG_MAIN))
            painter.setPen(Qt.PenStyle.NoPen)
            c = box.center()
            if delta > 0.05:
                tri = QPolygonF([c + QRectF(-6, 4, 0, 0).topLeft(), c + QRectF(6, 4, 0, 0).topLeft(), c + QRectF(0, -5, 0, 0).topLeft()])
            elif delta < -0.05:
                tri = QPolygonF([c + QRectF(-6, -4, 0, 0).topLeft(), c + QRectF(6, -4, 0, 0).topLeft(), c + QRectF(0, 5, 0, 0).topLeft()])
            else:
                tri = QPolygonF([c + QRectF(-4, -6, 0, 0).topLeft(), c + QRectF(-4, 6, 0, 0).topLeft(), c + QRectF(5, 0, 0, 0).topLeft()])
            painter.drawPolygon(tri)
        elif column == 2:
            painter.setPen(QColor(theme.FG_MAIN))
            painter.drawText(
                rect.adjusted(0, 0, -10, 0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{fmt(entry.average_productivity, 0)}%" if entry.buildings else "–",
            )
        else:
            money = entry.profit if entry.profit else entry.income - entry.maintenance
            painter.setPen(QColor(theme.FG_MAIN))
            painter.drawText(rect.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, fmt(money, 0))
        painter.restore()


class StatisticsTab(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.store = StatisticsStore()
        self.store.known_names = lambda: [n for i in self.ctx.plan.islands for n in (i.game_name, i.name) if n]
        ctx.live_store = self.store
        self.live = LiveController(ctx)
        self._export_timer = QTimer(self)
        self._export_timer.setSingleShot(True)
        self._export_timer.setInterval(1500)  # bundle the updates of all islands
        self._export_timer.timeout.connect(ctx.liveChanged.emit)
        self.selected_product: int | None = None
        self.filter_index = 0
        self.checked: set[tuple[int, int, int]] = set()
        self.data_icon = lambda key: ctx.data.ui_icons.get(key)
        self._tree_dirty = True

        self.live.areaReceived.connect(self._on_area)
        self.live.statusChanged.connect(self._on_status)
        self.live.sessionChanged.connect(self._on_session)
        self.live.dataReceived.connect(self._on_data)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)

        # connection bar
        bar = QHBoxLayout()
        self.status_label = label("", "dim")
        self.source_combo = QComboBox()
        self.replay_button = QPushButton()
        self.replay_button.clicked.connect(self._choose_replay)
        self.source_combo.currentIndexChanged.connect(self._source_changed)
        bar.addWidget(self.status_label, 1)
        self.export_box = QCheckBox()
        self.export_box.setChecked(bool(ctx.settings.get("live_to_calculator")))
        self.export_box.toggled.connect(self._export_toggled)
        bar.addWidget(self.export_box)
        bar.addSpacing(16)
        self.source_label = label("")
        bar.addWidget(self.source_label)
        bar.addWidget(self.source_combo)
        bar.addWidget(self.replay_button)
        root.addLayout(bar)

        # pages: production (the islands' statistics), and with pipe protocol 3 the trade routes and item offers
        self.page_strip = TabStrip(["", "", ""], stretch=False)
        root.addWidget(self.page_strip)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.page_strip.currentChanged.connect(self.pages.setCurrentIndex)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.pages.addWidget(splitter)
        self.routes_view = TradeRoutesView(ctx, icons, self.store)
        self.pages.addWidget(self.routes_view)
        self.offers_view = ItemOffersView(ctx, icons, self.store)
        self.pages.addWidget(self.offers_view)
        # starred items newly on offer: the main window shows the notices
        self.offer_notifier = OfferNotifier(ctx)

        # left: islands
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 6, 0)
        self.islands_title = label("", "section")
        left_layout.addWidget(self.islands_title)
        self.island_tree = QTreeWidget()
        self.island_tree.setHeaderHidden(True)
        self.island_tree.setIndentation(18)
        self.island_tree.setIconSize(QSize(20, 20))
        self.island_tree.itemClicked.connect(self._island_clicked)
        left_layout.addWidget(self.island_tree, 1)
        self.empty_hint = label("", "dim", wrap=True)
        left_layout.addWidget(self.empty_hint)
        splitter.addWidget(left)

        # middle: product table
        middle = QWidget()
        mid = QVBoxLayout(middle)
        mid.setContentsMargins(6, 0, 6, 0)
        head = QHBoxLayout()
        self.area_title = label("", "title")
        self.region_icon = QLabel()
        self.region_name = label("", "subtitle")
        head.addWidget(self.area_title)
        head.addSpacing(10)
        head.addWidget(self.region_icon)
        head.addWidget(self.region_name)
        head.addStretch(1)
        mid.addLayout(head)

        filters = QHBoxLayout()
        self.filter_strip = TabStrip([""] * (len(ctx.data.product_filters) + 1), "filterButton", stretch=False)
        for button, flt in zip(self.filter_strip.buttons[1:], ctx.data.product_filters):
            button.setIcon(icons.icon(flt.get("icon"), 22))
            button.setIconSize(QSize(22, 22))
        self.filter_strip.buttons[0].setIcon(_all_icon())
        self.filter_strip.buttons[0].setIconSize(QSize(22, 22))
        self.filter_strip.currentChanged.connect(self._filter_changed)
        filters.addWidget(self.filter_strip)
        self.search = QLineEdit()
        self.search.textChanged.connect(lambda _: self.refresh_table())
        filters.addWidget(self.search, 1)
        mid.addLayout(filters)

        self.table = QTableView()
        self.model = ProductModel()
        self.table.setModel(self.model)
        self.table.setItemDelegate(ProductDelegate(self))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QTableView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 110), (2, 135), (3, 110)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self._sort_by)
        self.table.clicked.connect(self._row_clicked)
        self.sort_column = 0
        self.sort_desc = False
        mid.addWidget(self.table, 1)
        splitter.addWidget(middle)

        # right: product detail
        right = Panel()
        rl = QVBoxLayout(right)
        title_row = QHBoxLayout()
        self.detail_icon = QLabel()
        self.detail_title = label("", "title")
        title_row.addWidget(self.detail_icon)
        title_row.addWidget(self.detail_title, 1)
        rl.addLayout(title_row)
        self.detail_tabs = TabStrip(["", ""])
        rl.addWidget(self.detail_tabs)
        self.detail_stack = QStackedWidget()
        self.detail_tabs.currentChanged.connect(self.detail_stack.setCurrentIndex)
        chart_page = QWidget()
        cl = QVBoxLayout(chart_page)
        cl.setContentsMargins(0, 6, 0, 0)
        self.chart = LineChart()
        cl.addWidget(self.chart, 1)
        legend = QHBoxLayout()
        self.legend_boxes: dict[str, QCheckBox] = {}
        for key, color in (("consumption", theme.FG_MAIN), ("generation", theme.GREEN), ("perfect", "#a08850")):
            box = QCheckBox()
            box.setStyleSheet(f"color: {color};")
            box.setChecked(True)
            box.toggled.connect(lambda checked, k=key: self.chart.set_visible(k, checked))
            self.legend_boxes[key] = box
            legend.addWidget(box)
        legend.addStretch(1)
        cl.addLayout(legend)
        self.detail_stack.addWidget(chart_page)
        buildings_page = QWidget()
        bl = QVBoxLayout(buildings_page)
        bl.setContentsMargins(0, 6, 0, 0)
        self.buildings_list = QTreeWidget()
        self.buildings_list.setRootIsDecorated(False)
        self.buildings_list.setIconSize(QSize(32, 32))
        self.buildings_list.setColumnCount(4)
        self.buildings_list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.buildings_list.header().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(self.buildings_list, 1)
        self.workforce_list = QListWidget()
        self.workforce_list.setIconSize(QSize(28, 28))
        self.workforce_list.setMaximumHeight(130)
        bl.addWidget(self.workforce_list)
        self.buildings_note = label("", "dim", wrap=True)
        bl.addWidget(self.buildings_note)
        self.detail_stack.addWidget(buildings_page)
        rl.addWidget(self.detail_stack, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 1)
        # bars and diagram share the space 50/50 (new key: earlier saved sizes were made for the old layout)
        remember_splitter(self.ctx, splitter, "statistics_v2", [280, 820, 820])

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

        self.retranslate()
        ctx.languageChanged.connect(self.retranslate)
        self._start_live()

    # ------------------------------------------------------------------ texts

    def retranslate(self) -> None:
        t = self.ctx.t
        self.page_strip.set_labels([t("live.production"), t("live.tradeRoutes"), t("live.itemOffers")])
        self.routes_view.retranslate()
        self.offers_view.retranslate()
        self.islands_title.setText(t("game.yourIslands"))
        self.search.setPlaceholderText(t("stats.search"))
        self.detail_tabs.set_labels([t("game.productionOverTime"), t("game.buildings")])
        self.buildings_list.setHeaderLabels([t("game.buildings"), t("stats.count"), t("game.workforce"), t("game.productivity")])
        self.buildings_note.setText(t("stats.buildingsNote"))
        self.legend_boxes["consumption"].setText(t("stats.consumption"))
        self.legend_boxes["generation"].setText(t("stats.generation"))
        self.legend_boxes["perfect"].setText(t("stats.perfectGeneration"))
        self.source_label.setText(t("stats.source"))
        self.export_box.setText(t("stats.toCalculator"))
        self.export_box.setToolTip(t("stats.toCalculatorTip"))
        self.replay_button.setText(t("stats.loadReplay"))
        self.filter_strip.buttons[0].setToolTip(t("stats.allGoods"))
        for button, flt in zip(self.filter_strip.buttons[1:], self.ctx.data.product_filters):
            button.setToolTip(self.ctx.i18n.loca(flt.get("loca")))
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        for key in ("auto", "pipe", "sse", "replay"):
            self.source_combo.addItem(t(f"stats.source.{key}"), key)
        mode = self.ctx.settings.get("live_source", "auto")
        self.source_combo.setCurrentIndex(
            max(0, ["auto", "pipe", "sse", "replay"].index(mode) if mode in ("auto", "pipe", "sse", "replay") else 0)
        )
        self.source_combo.blockSignals(False)
        self.empty_hint.setText(t("stats.howTo"))
        self.model.headers = [t("game.goods"), t("stats.delta"), t("game.productivity"), t("game.income")]
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, 3)
        self._update_status()
        self._tree_dirty = True
        self.refresh_all()

    # ------------------------------------------------------------------ live

    def _start_live(self) -> None:
        mode = self.ctx.settings.get("live_source", "auto")
        self.store.measured = mode != "replay"
        self.live.start(mode)

    def _source_changed(self) -> None:
        mode = self.source_combo.currentData()
        if mode and mode != self.ctx.settings.get("live_source"):
            self.ctx.settings["live_source"] = mode
            self.ctx.save_settings()
            self.store.clear()
            self.checked.clear()
            self.offer_notifier.reset()
            self.offers_view.new.clear()
            self._tree_dirty = True
            self._start_live()
            self.refresh_all()

    def _choose_replay(self) -> None:
        file, _ = QFileDialog.getOpenFileName(self, self.ctx.t("stats.loadReplay"), str(REPLAY_DIR), "JSONL (*.jsonl *.txt);;*.*")
        if file:
            self.ctx.settings["replay_file"] = file
            self.ctx.settings["live_source"] = "replay"
            self.ctx.save_settings()
            self.source_combo.setCurrentIndex(3)
            self.store.clear()
            self._start_live()

    def _export_toggled(self, checked: bool) -> None:
        self.ctx.settings["live_to_calculator"] = checked
        self.ctx.save_settings()
        self.ctx.liveChanged.emit()

    def _on_area(self, area: AreaStatistics) -> None:
        is_new = area.key not in self.store.areas
        self.store.add(area)
        if self.ctx.settings.get("live_to_calculator") and not self._export_timer.isActive():
            self._export_timer.start()
        if is_new:
            if not self.checked:
                self.checked.add(area.key)
            self._tree_dirty = True

    def _on_status(self, source: str, state: str, detail: str) -> None:
        self._update_status()

    def _on_session(self, session: object) -> None:
        # another savegame (or none): the next item offers are compared with nothing
        self.offer_notifier.reset()
        self.offers_view.new.clear()
        if session is None:
            self.store.clear()
            self.checked.clear()
            self._tree_dirty = True
            self.routes_view.refresh()
            self.offers_view.refresh()
        self.store.session_name = session if isinstance(session, str) else None

    def _on_data(self, message: object) -> None:
        """Protocol 3: the trade routes or the item offers replace the previous ones."""
        if isinstance(message, Message):
            self.store.add_data(message)
            if message.type == MessageType.ITEM_OFFERS and message.offers is not None:
                self.offers_view.new |= set(self.offer_notifier.handle(message.offers).new)
            (self.routes_view if message.type == MessageType.TRADE_ROUTES else self.offers_view).refresh()

    def _update_status(self) -> None:
        t = self.ctx.t
        states = self.live.states
        self.status_label.setToolTip("")
        if any(s == "connected" for s in states.values()):
            source = next(k for k, s in states.items() if s == "connected")
            self.status_label.setText("● " + t("stats.connected", source=t(f"stats.source.{source}")))
            self.status_label.setStyleSheet(f"color: {theme.GREEN};")
        elif any(s == "error" for s in states.values()):
            self.status_label.setText("● " + t("stats.error"))
            self.status_label.setStyleSheet(f"color: {theme.RED};")
        else:
            # the pipe exists but cannot be read (another program holds it, other rights): say so instead of waiting
            reason = self.live.details.get("pipe") if states.get("pipe") == "waiting" else None
            if reason in ("busy", "denied"):
                self.status_label.setText("● " + t(f"stats.pipe.{reason}"))
                self.status_label.setStyleSheet(f"color: {theme.RED};")
            else:
                self.status_label.setText("○ " + t("stats.waiting"))
                self.status_label.setStyleSheet(f"color: {theme.FG_DIM};")
            self.status_label.setToolTip(t(f"stats.pipe.{reason}Tip") if reason in ("busy", "denied", "missing") else "")

    def _tick(self) -> None:
        if self._tree_dirty:
            self._rebuild_tree()
        self.refresh_all()

    # ------------------------------------------------------------------ islands

    def _rebuild_tree(self) -> None:
        self._tree_dirty = False
        tree = self.island_tree
        tree.blockSignals(True)
        tree.clear()
        sessions = sorted(self.store.sessions().items())
        every = [a.key for _, areas in sessions for a in areas]
        if every:
            # one entry above the regions: the islands of all regions together
            master = QTreeWidgetItem([self.ctx.t("stats.allIslands")])
            master.setData(0, Qt.ItemDataRole.UserRole, ("all", every))
            master.setToolTip(0, self.ctx.t("stats.allIslandsTip"))
            font = master.font(0)
            font.setBold(True)
            master.setFont(0, font)
            selected_all = [k in self.checked for k in every]
            master.setCheckState(
                0,
                Qt.CheckState.Checked
                if all(selected_all)
                else Qt.CheckState.PartiallyChecked
                if any(selected_all)
                else Qt.CheckState.Unchecked,
            )
            tree.addTopLevelItem(master)
        for session_guid, areas in sessions:
            session = self.ctx.data.sessions.get(session_guid)
            parent = QTreeWidgetItem([self.ctx.i18n.loca(session) if session else str(session_guid)])
            if session:
                region = self.ctx.data.regions.get(session["region"])
                parent.setIcon(0, self.icons.icon(region.get("icon") if region else None, 20))
            parent.setData(0, Qt.ItemDataRole.UserRole, ("session", [a.key for a in areas]))
            tree.addTopLevelItem(parent)
            selected = [a.key in self.checked for a in areas]
            parent.setCheckState(
                0, Qt.CheckState.Checked if all(selected) else Qt.CheckState.PartiallyChecked if any(selected) else Qt.CheckState.Unchecked
            )
            for area in areas:
                child = QTreeWidgetItem([area.name.strip() or "?"])
                child.setData(0, Qt.ItemDataRole.UserRole, ("area", [area.key]))
                child.setCheckState(0, Qt.CheckState.Checked if area.key in self.checked else Qt.CheckState.Unchecked)
                parent.addChild(child)
            parent.setExpanded(True)
        tree.blockSignals(False)
        self.empty_hint.setVisible(not self.store.areas)

    def _island_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        """Click shows one island (or all islands of a region); Shift+click adds/removes it from the combination."""
        _, keys = item.data(0, Qt.ItemDataRole.UserRole)
        keys = set(keys)
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            if keys <= self.checked:
                self.checked -= keys
            else:
                self.checked |= keys
        else:
            self.checked = keys
        self._rebuild_tree()
        self.refresh_all()

    # ------------------------------------------------------------------ table

    def _filter_changed(self, index: int) -> None:
        self.filter_index = index
        self.refresh_table()

    def _sort_by(self, column: int) -> None:
        if self.sort_column == column:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_column, self.sort_desc = column, column != 0
        self.refresh_table()

    def _row_clicked(self, index: QModelIndex) -> None:
        entry: ProductionEntry = index.data(Qt.ItemDataRole.UserRole)
        self.selected_product = entry.product
        self.table.viewport().update()
        self.refresh_detail()

    def refresh_all(self) -> None:
        self._update_title()
        self.refresh_table()
        self.refresh_detail()

    def _update_title(self) -> None:
        keys = [k for k in self.checked if k in self.store.areas]
        if len(keys) == 1:
            area = self.store.areas[keys[0]]
            self.area_title.setText(area.name.strip())
            session = self.ctx.data.sessions.get(area.session_guid)
            region = self.ctx.data.regions.get(session["region"]) if session else None
            self.region_icon.setPixmap(self.icons.pixmap(region.get("icon") if region else None, 26))
            self.region_name.setText(self.ctx.i18n.loca(session) if session else "")
        elif keys:
            self.area_title.setText(self.ctx.t("stats.islandsSelected", count=len(keys)))
            self.region_icon.clear()
            self.region_name.setText("")
        else:
            self.area_title.setText(self.ctx.t("game.statistics"))
            self.region_icon.clear()
            self.region_name.setText("")

    def refresh_table(self) -> None:
        keys = [k for k in self.checked if k in self.store.areas]
        entries = list(self.store.combined(keys).values())
        if self.filter_index > 0:
            allowed = set(self.ctx.data.product_filters[self.filter_index - 1]["products"])
            entries = [e for e in entries if e.product in allowed]
        query = self.search.text().strip().lower()
        if query:
            entries = [e for e in entries if query in self.ctx.name(e.product).lower()]
        entries = [e for e in entries if e.product in self.ctx.data.products or e.generation or e.consumption]
        if self.sort_column == 1:
            entries.sort(key=lambda e: e.delta, reverse=self.sort_desc)
        elif self.sort_column == 2:
            entries.sort(key=lambda e: e.average_productivity, reverse=self.sort_desc)
        elif self.sort_column == 3:
            entries.sort(key=lambda e: e.profit, reverse=self.sort_desc)
        else:
            entries.sort(key=lambda e: self.ctx.data.product_order(e.product), reverse=self.sort_desc)
        scroll = self.table.verticalScrollBar().value()
        self.model.set_rows(entries)
        self.table.verticalScrollBar().setValue(scroll)
        if self.selected_product is None and entries:
            self.selected_product = entries[0].product

    def refresh_detail(self) -> None:
        product = self.selected_product
        keys = [k for k in self.checked if k in self.store.areas]
        if product is None or not keys:
            self.detail_title.setText("")
            self.detail_icon.clear()
            self.chart.set_series([], "")
            self.buildings_list.clear()
            return
        self.detail_title.setText(self.ctx.name(product))
        self.detail_icon.setPixmap(self.icons.pixmap(product, 40))
        history = self.store.combined_history(keys, product)
        t = self.ctx.t
        self.chart.set_series(
            [
                ("consumption", theme.FG_MAIN, False, [s.consumption for s in history]),
                ("generation", theme.GREEN, False, [s.generation for s in history]),
                ("perfect", "#a08850", True, [s.perfect_generation for s in history]),
            ],
            t("stats.unitPerMinute"),
            t("stats.time"),
        )
        entry = self.store.combined(keys).get(product)
        self.buildings_list.clear()
        self.workforce_list.clear()
        if entry:
            # The pipe reports buildings per type and the workforce of all of them; split the workforce by the
            # buildings' workforce requirement from the game data.
            weights: dict[int, float] = {}
            for guid, count in entry.buildings_by_guid.items():
                factory = self.ctx.data.factories.get(guid)
                weights[guid] = count * (factory.workforce_amount if factory and factory.workforce_amount else 1.0)
            total_weight = sum(weights.values()) or 1.0
            total_workforce = sum(entry.workforce.values())
            for guid, count in sorted(entry.buildings_by_guid.items(), key=lambda kv: -kv[1]):
                factory = self.ctx.data.factories.get(guid)
                workforce = total_workforce * weights[guid] / total_weight
                row = QTreeWidgetItem([self.ctx.name(guid), str(count), fmt(workforce, 0), f"{fmt(entry.average_productivity, 0)}%"])
                row.setIcon(0, self.icons.icon(guid, 32))
                if factory and factory.workforce:
                    row.setIcon(2, self.icons.icon(factory.workforce, 20))
                    row.setToolTip(
                        2,
                        t(
                            "stats.workforcePerBuilding",
                            amount=fmt(workforce / count if count else 0, 1),
                            name=self.ctx.name(factory.workforce),
                        ),
                    )
                for column in (1, 2, 3):
                    row.setTextAlignment(column, Qt.AlignmentFlag.AlignCenter)
                self.buildings_list.addTopLevelItem(row)
            for guid, amount in sorted(entry.workforce.items(), key=lambda kv: -kv[1]):
                self.workforce_list.addItem(QListWidgetItem(self.icons.icon(guid, 28), f"{amount} {self.ctx.name(guid)}"))
            summary = QListWidgetItem(
                t(
                    "stats.summary",
                    buildings=entry.buildings,
                    productivity=fmt(entry.average_productivity, 0),
                    maintenance=entry.maintenance,
                )
            )
            summary.setFlags(Qt.ItemFlag.NoItemFlags)
            summary.setForeground(QColor(theme.FG_DIM))
            self.workforce_list.addItem(summary)

    def shutdown(self) -> None:
        self.live.stop()
