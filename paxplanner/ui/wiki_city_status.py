"""Wiki: city status overview. Per region every status with the population it needs and the attributes it gives or
takes from every residence, for the regional and the mixed residences, and the value the game shows.

The game value (Albion, Aegyptus): the island's romanization blends the three sets, 0 % regional, 50 % mixed, 100 %
Roman, linear in between (``model.city_status``). Between two statuses the game adds the progress towards the next
status: value + progress x (value of the next status - value). The status is reached per island: the player enters the
romanization and the population of an island; the current status row shows the value of the game (rounded to one
decimal like the game).
"""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QSpinBox,
    QStyledItemDelegate,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model import city_status as cs
from paxplanner.ui import theme
from paxplanner.ui.hub_tab import setup_table
from paxplanner.ui.widgets import Icons, TabStrip, fmt, label

# the columns of every attribute group (as the city status infotip of the game)
NAME_WIDTH = 215  # the status name column
NUMBER_WIDTH = 100  # population, residences
ATTRIBUTE_WIDTH = (46, 90)  # an attribute column: at least (narrow windows scroll) and at most
ATTRIBUTES = ("Belief", "Knowledge", "Prestige", "Health", "FireSafety", "Happiness")
GROUPS = 4  # the most attribute groups (regional, mixed, Roman, game): every region lays out its columns for them
HEADER_ROWS = 2
FIXED_COLUMNS = 3  # icon + name, population, residences
HEADER_COLOR = "#4a0425"
CURRENT_ROW = "#3b1a2c"


SEPARATOR_WIDTH = 2
ICON_ROLE = Qt.ItemDataRole.UserRole + 1  # pixmap of an attribute header cell


class GroupSeparatorDelegate(QStyledItemDelegate):
    """A line in the soft gold of the titles on the left of the first column of every attribute group; the attribute
    icons of the header centred in their cells."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.lines: set[int] = set()  # first columns of the groups

    def paint(self, painter, option, index) -> None:  # type: ignore[override]
        super().paint(painter, option, index)
        pixmap = index.data(ICON_ROLE)
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            size = pixmap.deviceIndependentSize().toSize()
            rect = option.rect
            painter.drawPixmap(rect.x() + (rect.width() - size.width()) // 2, rect.y() + (rect.height() - size.height()) // 2, pixmap)
        if index.column() in self.lines:
            painter.save()
            painter.setPen(QPen(QColor(theme.GOLD_SOFT), SEPARATOR_WIDTH))
            x = option.rect.left() + SEPARATOR_WIDTH // 2
            painter.drawLine(x, option.rect.top(), x, option.rect.bottom())
            painter.restore()


class CityStatusView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.regions = [r for r in ctx.data.regions.values() if r.get("id") in ctx.data.city_status]
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        self.region_tabs = TabStrip([""] * len(self.regions), "subTab", stretch=False)
        for button, region in zip(self.region_tabs.buttons, self.regions):
            button.setIcon(icons.icon(region.get("icon"), 22))
            button.setIconSize(QSize(22, 22))
        self.region_tabs.currentChanged.connect(lambda _: self._region_changed())
        top.addWidget(self.region_tabs)
        top.addSpacing(20)
        # the player's island values: romanization (Albion, Aegyptus) and population of the region
        self.romanization_label = label("")
        top.addWidget(self.romanization_label)
        self.romanization = QSpinBox()
        self.romanization.setRange(0, 100)
        self.romanization.setSuffix(" %")
        self.romanization.valueChanged.connect(lambda _: self._inputs_changed())
        top.addWidget(self.romanization)
        self.population_label = label("")
        top.addWidget(self.population_label)
        self.population = QSpinBox()
        self.population.setRange(0, 10_000_000)
        self.population.setSingleStep(100)
        self.population.setGroupSeparatorShown(True)
        self.population.valueChanged.connect(lambda _: self._inputs_changed())
        top.addWidget(self.population)
        top.addStretch(1)
        self.difficulty_label = label("")
        top.addWidget(self.difficulty_label)
        # the difficulty setting that scales the negative values
        self.difficulty = QComboBox()
        self.difficulty.currentIndexChanged.connect(lambda _: self.refresh())
        top.addWidget(self.difficulty)
        root.addLayout(top)
        self.current_label = label("", "subtitle")
        root.addWidget(self.current_label)
        self.explain = label("", "dim", wrap=True)
        self.explain.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(self.explain)
        self.table = QTableWidget(0, 0)
        setup_table(self.table, sortable=False)
        self.table.horizontalHeader().setVisible(False)
        self.table.setIconSize(QSize(36, 36))
        # a scroll bar that comes and goes would change the columns between the regions
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.separators = GroupSeparatorDelegate(self.table)
        self.table.setItemDelegate(self.separators)
        root.addWidget(self.table, 1)
        # the two header rows stay visible while the statuses scroll: a second view of the same model on top of the
        # table that shows only them (scrolls sideways with the table)
        self.frozen = QTableView(self.table)
        self.frozen.setModel(self.table.model())
        self.frozen.setItemDelegate(self.separators)
        self.frozen.horizontalHeader().setVisible(False)
        self.frozen.verticalHeader().setVisible(False)
        self.frozen.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frozen.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frozen.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.frozen.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.frozen.setFrameShape(QFrame.Shape.NoFrame)
        self.frozen.setIconSize(QSize(36, 36))
        self.table.horizontalScrollBar().valueChanged.connect(self.frozen.horizontalScrollBar().setValue)
        self.table.installEventFilter(self)
        self.table.horizontalHeader().sectionResized.connect(lambda column, _old, new: self.frozen.setColumnWidth(column, new))
        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(self._fill_difficulty)
        self._load_inputs()
        self.retranslate()

    # ------------------------------------------------------------------ settings

    def _stored(self) -> dict[str, Any]:
        return self.ctx.settings.setdefault("wiki_city_status", {}).setdefault(self.region()["id"], {})

    def _load_inputs(self) -> None:
        stored = self._stored()
        for box, key in ((self.romanization, "romanization"), (self.population, "population")):
            box.blockSignals(True)
            box.setValue(int(stored.get(key, 0)))
            box.blockSignals(False)
        regional = self.region()["id"] != "Roman"
        self.romanization.setVisible(regional)
        self.romanization_label.setVisible(regional)

    def _region_changed(self) -> None:
        self._load_inputs()
        self.refresh()

    def _inputs_changed(self) -> None:
        stored = self._stored()
        stored["romanization"] = self.romanization.value()
        stored["population"] = self.population.value()
        self.ctx.save_settings()
        self.refresh()

    def _fill_difficulty(self) -> None:
        category = self.ctx.data.difficulty_category("NegativeCityStatusAttributes")
        current = self.difficulty.currentData() or self.ctx.engine().difficulty_choice("NegativeCityStatusAttributes")
        self.difficulty.blockSignals(True)
        self.difficulty.clear()
        for option in (category or {}).get("options", []):
            self.difficulty.addItem(self.ctx.i18n.loca(option.get("loca"), option["id"]), option["id"])
        self.difficulty.setCurrentIndex(max(0, self.difficulty.findData(current)))
        self.difficulty.blockSignals(False)
        self.refresh()

    def factor(self, attribute: str) -> float:
        """Difficulty factor of a negative value (``NegativeCityStatusAttributes``, like the engine)."""
        option = self.ctx.data.option("NegativeCityStatusAttributes", self.difficulty.currentData() or "")
        factors = (option or {}).get("values", {}).get("AttributeFactorPerAttributeType", {})
        entry = factors.get(attribute) if isinstance(factors, dict) else None
        return float((entry or {}).get("FactorPercentage", 100.0)) / 100.0

    # ------------------------------------------------------------------ data

    def region(self) -> dict[str, Any]:
        return self.regions[max(0, self.region_tabs.current())]

    def tiers(self, region: str) -> list[dict[str, Any]]:
        """The region's resident tiers (the city status applies to the residences of all of them alike)."""
        return sorted(self.ctx.data.levels_for_region(region), key=lambda lvl: lvl.get("tier", 0))

    def full_residents(self, level: int) -> float:
        """Residents of a residence with every need supplied: the sum of the residents of its needs (as in the needs
        list of the Building sandbox), needs that only come through effects left out."""
        residence = self.ctx.data.residence_by_level.get(level) or {}
        needs = self.ctx.data.needs
        return sum(
            needs[e["need"]].get("residents", 0.0)
            for e in residence.get("needs", [])
            if e["need"] in needs and not e.get("onlyThroughBuff")
        )

    def value(self, status: dict[str, Any], key: str, attribute: str) -> float:
        value = float((status["attributes"].get(key) or {}).get(attribute, 0.0))
        return value * self.factor(attribute) if value < 0 else value

    def game_value(self, status: dict[str, Any], attribute: str, region: str) -> float:
        """The value of a status the game uses: Latium its one set, else the sets blended by the romanization."""
        value = cs.blended(status, region, self.romanization.value() / 100.0).get(attribute, 0.0)
        return value * self.factor(attribute) if value < 0 else value

    @staticmethod
    def required(status: dict[str, Any]) -> float:
        return sum(r["population"] for r in status.get("required") or [])

    def current(self, statuses: list[dict[str, Any]]) -> tuple[int, float]:
        """Index of the reached status and the progress towards the next one (0..1)."""
        population = float(self.population.value())
        index = 0
        for i, status in enumerate(statuses):
            if population >= self.required(status):
                index = i
        if index + 1 >= len(statuses):
            return index, 0.0
        low, high = self.required(statuses[index]), self.required(statuses[index + 1])
        return index, max(0.0, min(1.0, (population - low) / (high - low))) if high > low else 0.0

    # ------------------------------------------------------------------ table

    def _header(self, row: int, column: int, text: str, span: int = 1, tip: str = "") -> None:
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setBackground(QColor(theme.BURGUNDY if row == 0 else HEADER_COLOR))
        item.setForeground(QColor(theme.PARCHMENT))
        item.setFont(QFont(theme.TITLE_FONT, 10))
        if tip:
            item.setToolTip(tip)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.table.setItem(row, column, item)
        if span > 1 or (row == 0 and column < FIXED_COLUMNS):
            self.table.setSpan(row, column, 2 if row == 0 and column < FIXED_COLUMNS else 1, span)

    def _icon_header(self, column: int, icon: Any, tip: str) -> None:
        """Attribute icon, centred in its header cell (painted by the delegate, under the group line)."""
        self._header(1, column, "", tip=tip)
        cell = self.table.item(1, column)
        if cell is not None:
            cell.setData(ICON_ROLE, self.icons.pixmap(icon, 22))

    def refresh(self) -> None:
        if not self.regions or self.difficulty.count() == 0:
            return
        ctx = self.ctx
        t = ctx.t
        data = ctx.data
        region = self.region()["id"]
        statuses = data.city_status.get(region, [])
        tiers = self.tiers(region)
        # Latium: one set; elsewhere the three sets the island's romanization blends (0 %, 50 %, 100 %) and the game value
        groups: list[tuple[str, str]] = [("Roman", t("game.attributes"))] if region == "Roman" else []
        for key, percent in (("Regional", 0), ("Mixed", 50), ("Roman", 100)) if region != "Roman" else ():
            groups.append((key, f"{t(f'wiki.set{key}')} ({percent} %)"))
        groups.append(("Game", t("wiki.gameValue", percent=self.romanization.value()) if region != "Roman" else t("wiki.gameValueLatium")))
        current, progress = self.current(statuses)
        table = self.table
        table.clearSpans()
        table.clear()
        table.setColumnCount(FIXED_COLUMNS + len(ATTRIBUTES) * len(groups))
        table.setRowCount(HEADER_ROWS + len(statuses))
        self._header(0, 0, t("wiki.status"))
        self._header(0, 1, t("wiki.population"))
        self._header(0, 2, t("wiki.residencesNeeded"), tip=t("wiki.residencesNeededTip"))
        self.separators.lines = set()
        for group, (key, title) in enumerate(groups):
            start = FIXED_COLUMNS + group * len(ATTRIBUTES)
            self.separators.lines.add(start)
            tip = t(f"wiki.set{key}Tip") if key != "Game" else t("wiki.gameValueTip")
            self._header(0, start, title, span=len(ATTRIBUTES), tip=tip)
            for offset, attribute in enumerate(ATTRIBUTES):
                info = data.need_attributes.get(attribute) or {}
                self._icon_header(start + offset, info.get("icon"), ctx.i18n.loca(info, attribute))
        for index, status in enumerate(statuses):
            row = HEADER_ROWS + index
            name = QTableWidgetItem(ctx.i18n.loca(status))
            name.setIcon(self.icons.icon(status.get("icon"), 32))
            name.setFont(QFont(theme.TITLE_FONT, 10))
            table.setItem(row, 0, name)
            population = self.required(status)
            item = QTableWidgetItem(fmt(population, 0))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row, 1, item)
            table.setItem(row, 2, self._residences_item(population, tiers))
            following = statuses[index + 1] if index + 1 < len(statuses) else None
            for group, (key, _) in enumerate(groups):
                for offset, attribute in enumerate(ATTRIBUTES):
                    tip = ""
                    if key == "Game":
                        value = self.game_value(status, attribute, region)
                        if index == current and following is not None and progress > 0:
                            nxt = self.game_value(following, attribute, region)
                            tip = t("wiki.gameValueCalc", value=fmt(value, 3), next=fmt(nxt, 3), progress=fmt(progress * 100, 1))
                            value += progress * (nxt - value)
                        text = fmt(round(value, 1), 1) if value else "–"
                    else:
                        value = self.value(status, key, attribute)
                        text = fmt(value, 2) if value else "–"
                    cell = QTableWidgetItem(text)
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    cell.setForeground(QColor(theme.RED if value < 0 else (theme.FG_MAIN if value > 0 else theme.FG_DIM)))
                    if key == "Game":
                        cell.setFont(QFont(theme.BODY_FONT, 11, QFont.Weight.Bold))
                    if tip:
                        cell.setToolTip(tip)
                    table.setItem(row, FIXED_COLUMNS + group * len(ATTRIBUTES) + offset, cell)
            if index == current:
                for column in range(table.columnCount()):
                    cell = table.item(row, column)
                    if cell is not None:
                        cell.setBackground(QColor(CURRENT_ROW))
        self._fit_columns()
        table.resizeRowsToContents()
        for row in range(HEADER_ROWS, table.rowCount()):
            table.setRowHeight(row, 44)
        self._update_frozen()
        status = statuses[current] if statuses else None
        following = statuses[current + 1] if current + 1 < len(statuses) else None
        if status is not None:
            text = t("wiki.currentStatus", status=ctx.i18n.loca(status))
            if following is not None:
                text += " – " + t("wiki.towardsNext", progress=fmt(progress * 100, 1), status=ctx.i18n.loca(following))
            self.current_label.setText(text)
        # one paragraph per topic (the texts separate them with blank lines)
        text = t("wiki.cityStatusExplain") + ("" if region == "Roman" else "\n\n" + t("wiki.cityStatusRegional"))
        paragraphs = [html.escape(part.strip()) for part in text.split("\n\n") if part.strip()]
        self.explain.setText("".join(f"<p style='margin:0 0 6px 0'>{part}</p>" for part in paragraphs))

    def _fit_columns(self) -> None:
        """All columns in the window, the same widths in every region: switching regions only changes the numbers."""
        table = self.table
        if table.columnCount() <= FIXED_COLUMNS:
            return
        table.setColumnWidth(0, NAME_WIDTH)
        table.setColumnWidth(1, NUMBER_WIDTH)
        table.setColumnWidth(2, NUMBER_WIDTH)
        share = (table.viewport().width() - NAME_WIDTH - 2 * NUMBER_WIDTH) // (GROUPS * len(ATTRIBUTES))
        width = max(ATTRIBUTE_WIDTH[0], min(ATTRIBUTE_WIDTH[1], share))
        for column in range(FIXED_COLUMNS, table.columnCount()):
            table.setColumnWidth(column, width)

    def _update_frozen(self) -> None:
        """The header rows on top: the table's column widths, header spans and row heights."""
        table, frozen = self.table, self.frozen
        frozen.clearSpans()
        for column in range(table.columnCount()):
            frozen.setColumnWidth(column, table.columnWidth(column))
            for row in range(HEADER_ROWS):
                rows, columns = table.rowSpan(row, column), table.columnSpan(row, column)
                if rows > 1 or columns > 1:
                    frozen.setSpan(row, column, rows, columns)
        for row in range(table.rowCount()):
            frozen.setRowHidden(row, row >= HEADER_ROWS)
            frozen.setRowHeight(row, table.rowHeight(row))
        self._place_frozen()

    def _resized(self) -> None:
        self._fit_columns()
        self._place_frozen()

    def _place_frozen(self) -> None:
        viewport = self.table.viewport().geometry()
        height = sum(self.table.rowHeight(row) for row in range(min(HEADER_ROWS, self.table.rowCount())))
        self.frozen.setGeometry(viewport.x(), viewport.y(), viewport.width(), height)
        self.frozen.horizontalScrollBar().setValue(self.table.horizontalScrollBar().value())
        self.frozen.raise_()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        # the table gets its size after this page: place the header rows whenever the table changes its size
        # (after the table's own handling: its viewport gets the new size there)
        if watched is self.table and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._resized)
        return super().eventFilter(watched, event)

    def _residences_item(self, population: float, levels: list[dict[str, Any]]) -> QTableWidgetItem:
        """Residences of the region's top tier that hold the population; tooltip: per tier."""
        ctx = self.ctx
        lines: list[str] = []
        top: float | None = None
        for level in levels:
            residents = self.full_residents(level["guid"])
            if residents <= 0:
                continue
            count = population / residents
            lines.append(ctx.t("wiki.residencesOf", count=fmt(count, 0), tier=ctx.i18n.loca(level), residents=fmt(residents, 0)))
            top = count if top is None else min(top, count)
        item = QTableWidgetItem(fmt(top, 0) if top is not None and population else "–")
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setForeground(QColor(theme.GOLD_SOFT))
        if lines and population:
            item.setToolTip("<br>".join([*lines, "", ctx.t("wiki.residentsSource")]))
        return item

    def retranslate(self) -> None:
        t = self.ctx.t
        self.region_tabs.set_labels([self.ctx.i18n.loca(r) for r in self.regions])
        self.difficulty_label.setText(t("wiki.negativeFactor"))
        self.romanization_label.setText(t("wiki.romanization"))
        self.population_label.setText(t("wiki.islandPopulation"))
        self._fill_difficulty()
