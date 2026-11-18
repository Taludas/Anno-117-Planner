"""Wiki: goods overflow and rats in Aegyptus. A sandbox that calculates an island's overflow and risk of rats from its
stock, Kontor, granaries, depots, Pest Control and cat specialists (``model.overflow``), drawn as the way from the
stock to the risk, a gauge with the threat levels and the weight of every storage; below it the game's values: threat
levels per difficulty, the storages, what lowers the risk and how the game calculates it."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model import overflow as ov
from paxplanner.ui import theme
from paxplanner.ui.hub_tab import fit_table_height, setup_table
from paxplanner.ui.widgets import Flow, Icons, NoWheelComboBox, NoWheelSpinBox, fmt, icon_html, label
from paxplanner.ui.wiki_common import Section, rich

Json = dict[str, Any]

# threat levels: none, low, mid, high
LEVEL_COLORS = (theme.GREEN, "#d8b03a", "#d9822b", theme.RED)
SETTINGS_KEY = "wiki_overflow"
# a game case to start from: 8 Capacious Granaries and a depot next to a Grand River Post, 3,688 t above its storage
# (the game showed 1,065 overflow and 14 % risk of rats on Easy)
EXAMPLE_STOCKS = (280, 0, 294, 381, 1067, 308, 500, 280, 434, 2274, 280, 280, 280, 280)
EXAMPLE_GRANARIES = 8
# a ticked specialist or boost: framed in gold, the others dimmed
CHECK_STYLE = (
    f"QToolButton {{ border: 1px solid transparent; border-radius: 3px; padding: 2px; color: {theme.FG_DIM}; }}"
    f"QToolButton:checked {{ border: 1px solid {theme.GOLD}; background: {theme.BURGUNDY}; color: {theme.FG_MAIN}; }}"
)


def pct(value: float) -> str:
    return f"{fmt(value, 1)} %"


class Gauge(QWidget):
    """The overflow on a bar with the threat levels as coloured bands; a hollow mark for the tons above the Kontor."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(74)
        self.levels: list[tuple[float, str]] = []  # threshold, name
        self.none_name = ""
        self.overflow = 0.0
        self.base = 0.0

    def set_values(self, levels: list[tuple[float, str]], none_name: str, overflow: float, base: float) -> None:
        self.levels, self.none_name, self.overflow, self.base = levels, none_name, overflow, base
        self.update()

    def paintEvent(self, event) -> None:
        if not self.levels:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top_threshold = self.levels[-1][0]
        maximum = max(top_threshold * 1.4, self.overflow * 1.1)
        bar = QRectF(8, 26, self.width() - 16, 18)

        def x_of(value: float) -> float:
            return bar.left() + bar.width() * min(value, maximum) / maximum

        bounds = [0.0, *(t for t, _ in self.levels), maximum]
        names = [self.none_name, *(n for _, n in self.levels)]
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1))
        painter.setFont(small)
        for index in range(len(bounds) - 1):
            band = QRectF(x_of(bounds[index]), bar.top(), x_of(bounds[index + 1]) - x_of(bounds[index]), bar.height())
            color = QColor(LEVEL_COLORS[min(index, len(LEVEL_COLORS) - 1)])
            color.setAlpha(150)
            painter.fillRect(band, color)
            painter.setPen(QColor(theme.FG_DIM))
            # a long name (German, Russian) is shortened to its band; the tooltip of the card names the level in full
            name = painter.fontMetrics().elidedText(names[index], Qt.TextElideMode.ElideRight, int(band.width()) - 6)
            painter.drawText(
                QRectF(band.left() + 3, 0, band.width() - 3, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, name
            )
            if index:
                painter.drawText(QRectF(band.left() - 30, bar.bottom() + 2, 60, 16), Qt.AlignmentFlag.AlignCenter, fmt(bounds[index], 0))
        painter.setPen(QPen(QColor(theme.GOLD_SOFT), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(bar)
        # the tons above the Kontor (before the storages weigh them) and the overflow the game counts
        if self.base > self.overflow:
            painter.setPen(QPen(QColor(theme.FG_DIM), 2, Qt.PenStyle.DashLine))
            painter.drawLine(int(x_of(self.base)), int(bar.top() - 4), int(x_of(self.base)), int(bar.bottom() + 4))
        painter.setPen(QPen(QColor(theme.FG_MAIN), 3))
        x = int(x_of(self.overflow))
        painter.drawLine(x, int(bar.top() - 6), x, int(bar.bottom() + 6))
        painter.end()


class WeightBars(QWidget):
    """Every kind of overflow storage with how much of the overflow it lets count, and their mean."""

    ROW = 26

    def __init__(self, icons: Icons):
        super().__init__()
        self.icons = icons
        self.rows: list[tuple[str | None, str, int, float]] = []  # icon, name, count, effective multiplier
        self.mean = 1.0
        self.mean_text = ""

    def set_rows(self, rows: list[tuple[str | None, str, int, float]], mean: float, mean_text: str) -> None:
        self.rows, self.mean, self.mean_text = rows, mean, mean_text
        self.setMinimumHeight(self.ROW * (len(self.rows) + 1) + 8)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        name_width = 230
        bar_left = name_width + 70
        bar_width = max(60, self.width() - bar_left - 60)
        for index, (icon, name, count, value) in enumerate(self.rows):
            y = index * self.ROW + 4
            painter.drawPixmap(0, y, self.icons.pixmap(icon, 22))
            painter.setPen(QColor(theme.FG_MAIN))
            painter.drawText(QRectF(28, y, name_width - 28, 22), Qt.AlignmentFlag.AlignVCenter, name)
            painter.drawText(QRectF(name_width, y, 60, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"{count} ×")
            rect = QRectF(bar_left, y + 4, bar_width, 14)
            painter.fillRect(rect, QColor("#0f2038"))
            painter.fillRect(QRectF(rect.left(), rect.top(), rect.width() * min(1.0, value), rect.height()), QColor(theme.GOLD_SOFT))
            painter.drawText(QRectF(rect.right() + 6, y, 54, 22), Qt.AlignmentFlag.AlignVCenter, pct(value * 100))
        # the mean: the share of the overflow (and of the chance) the island counts
        if self.rows:
            x = bar_left + bar_width * min(1.0, self.mean)
            bottom = len(self.rows) * self.ROW + 4
            painter.setPen(QPen(QColor(theme.FG_MAIN), 2, Qt.PenStyle.DashLine))
            painter.drawLine(int(x), 2, int(x), bottom)
            painter.setPen(QColor(theme.FG_MAIN))
            painter.drawText(QRectF(0, bottom, self.width(), self.ROW), Qt.AlignmentFlag.AlignVCenter, self.mean_text)
        painter.end()


class Card(QFrame):
    """One step on the way from the stock to the risk: a caption, a big value and a note."""

    def __init__(self):
        super().__init__()
        self.setObjectName("overflowCard")
        box = QVBoxLayout(self)
        box.setContentsMargins(10, 6, 10, 6)
        box.setSpacing(2)
        self.caption = label("", "dim")
        self.value = label("")
        self.value.setTextFormat(Qt.TextFormat.RichText)
        self.note = label("", "dim", wrap=True)
        self.note.setTextFormat(Qt.TextFormat.RichText)
        for widget in (self.caption, self.value, self.note):
            box.addWidget(widget)
        box.addStretch(1)
        self.setMinimumWidth(130)

    def show_values(self, caption: str, value: str, note: str, color: str = theme.GOLD_SOFT) -> None:
        self.caption.setText(caption)
        self.value.setText(f"<span style='font-size:16pt; color:{color}'><b>{value}</b></span>")
        self.note.setText(note)
        self.setStyleSheet(f"QFrame#overflowCard {{ background: {theme.BG_MAIN}; border: 1px solid {color}; border-radius: 4px; }}")


class GranaryRow(QWidget):
    """Granaries of one tier and the cat specialists that reach them."""

    def __init__(self, view: OverflowView, entry: Json):
        super().__init__()
        self.view = view
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.tier = NoWheelComboBox()
        for storage in view.granaries:
            self.tier.addItem(view.icons.icon(storage.get("icon"), 22), view.loca(storage), storage["guid"])
        self.tier.setCurrentIndex(max(0, self.tier.findData(entry.get("storage"))))
        self.tier.setIconSize(QSize(22, 22))
        row.addWidget(self.tier)
        self.count = NoWheelSpinBox()
        self.count.setRange(0, 200)
        self.count.setValue(int(entry.get("count", 1)))
        self.count.setPrefix("× ")
        row.addWidget(self.count)
        self.items: dict[int, QToolButton] = {}
        chosen = set(entry.get("items") or [])
        for item in view.items:
            button = QToolButton()
            button.setCheckable(True)
            button.setChecked(item["guid"] in chosen)
            button.setIcon(view.icons.icon(item.get("icon"), 28))
            button.setIconSize(QSize(28, 28))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(CHECK_STYLE)
            button.toggled.connect(lambda _: self.changed())
            self.items[item["guid"]] = button
            row.addWidget(button)
        self.boost = QToolButton()
        self.boost.setCheckable(True)
        self.boost.setChecked(bool(entry.get("boosted")))
        self.boost.setStyleSheet(CHECK_STYLE)
        self.boost.toggled.connect(lambda _: self.changed())
        self.boosted_item = next((item for item in view.items if item.get("boosted")), None)
        if self.boosted_item is not None:
            row.addWidget(self.boost)
        row.addStretch(1)
        self.remove = QToolButton()
        self.remove.setText("✕")
        self.remove.clicked.connect(lambda: view.remove_row(self))
        row.addWidget(self.remove)
        self.tier.currentIndexChanged.connect(lambda _: self.changed())
        self.count.valueChanged.connect(lambda _: self.changed())
        self.retranslate()

    def retranslate(self) -> None:
        t = self.view.ctx.t
        for item in self.view.items:
            self.items[item["guid"]].setToolTip(
                t("overflow.itemTip", name=self.view.loca(item), value=fmt(item["value"], 0), allocation=self.view.allocation(item))
            )
        if self.boosted_item is not None:
            self.boost.setText(t("overflow.boost"))
            hint = self.view.ctx.i18n.loca(self.boosted_item.get("boostHint"), "")
            self.boost.setToolTip(
                t("overflow.boostTip", name=self.view.loca(self.boosted_item), value=fmt(self.boosted_item["boosted"], 0), hint=hint)
            )
        self.remove.setToolTip(t("overflow.removeRow"))

    def changed(self) -> None:
        if self.boosted_item is not None:
            self.boost.setEnabled(self.items[self.boosted_item["guid"]].isChecked())
        self.view.inputs_changed()

    def state(self) -> Json:
        return {
            "storage": self.tier.currentData(),
            "count": self.count.value(),
            "items": [guid for guid, button in self.items.items() if button.isChecked()],
            "boosted": self.boost.isChecked(),
        }

    def reduction(self, research: float) -> float:
        """Percent the research and the ticked items take off these granaries' multiplier."""
        total = research
        for item in self.view.items:
            if self.items[item["guid"]].isChecked():
                boosted = item.get("boosted") and self.boost.isChecked()
                total += -float(item["boosted"] if boosted else item["value"])
        return total


@dataclass
class DominantStorage:
    """A patron's dominant effect that raises the Kontors' storage (Ceres, "Conditor's Grace")."""

    patron: int
    amount: float  # tons per good
    title: Json | None  # the effect's name in the game


def dominant_storage(ctx: AppContext, kontors: set[int]) -> DominantStorage | None:
    """The dominant effect whose buff raises the storage of the Kontors (``WarehouseUpgrade.StorageCapacityModifier``)."""
    data = ctx.data
    for guid, patron in data.patrons.items():
        for entry in patron.get("dominantEffects") or []:
            effect = data.effects.get(int(entry.get("effect") or 0)) or {}
            if not kontors & set(effect.get("targets") or []):
                continue
            amount = sum(float((data.buffs.get(b) or {}).get("calc", {}).get("storageCapacity") or 0) for b in effect.get("buffs") or [])
            if amount:
                return DominantStorage(guid, amount, entry.get("title"))
    return None


class OverflowView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, data: Json):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data = data
        storages: list[Json] = data.get("storages") or []
        self.granaries = [s for s in storages if not s.get("goodsList")]
        self.depot = next((s for s in storages if s.get("goodsList")), None)
        self.kontors: list[Json] = data.get("kontors") or []
        self.tech = next((r for r in data.get("reducers") or [] if r["kind"] == "tech"), None)
        self.items = [r for r in data.get("reducers") or [] if r["kind"] == "item"]
        self.goods = sorted(data.get("goods") or [], key=ctx.data.product_order)
        self.rows: list[GranaryRow] = []
        self._loading = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 6, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        page = QVBoxLayout(content)
        page.setContentsMargins(0, 0, 8, 8)
        page.setSpacing(10)

        self.intro = Section()
        self.intro_text = rich("")
        self.intro.add(self.intro_text)
        page.addWidget(self.intro)

        # ------------------------------------------------------------------ sandbox
        self.sandbox = Section()
        page.addWidget(self.sandbox)
        columns = QHBoxLayout()
        self.sandbox.box.addLayout(columns)
        inputs = QGridLayout()
        inputs.setHorizontalSpacing(8)
        inputs.setVerticalSpacing(6)
        columns.addLayout(inputs, 0)
        columns.addSpacing(16)
        results = QVBoxLayout()
        columns.addLayout(results, 1)

        self.kontor_label = label("")
        self.kontor = NoWheelComboBox()
        for kontor in self.kontors:
            self.kontor.addItem(icons.icon(kontor.get("icon"), 22), "", kontor["guid"])
        inputs.addWidget(self.kontor_label, 0, 0)
        kontor_box = QVBoxLayout()
        kontor_box.setSpacing(2)
        kontor_box.addWidget(self.kontor)
        # the dominant patron raising the Kontors' storage (Ceres: +300 t), so less counts as overflow
        self.dominant = dominant_storage(ctx, {k["guid"] for k in self.kontors})
        self.dominant_box = QCheckBox()
        self.dominant_box.setVisible(self.dominant is not None)
        self.dominant_box.toggled.connect(lambda _: self.inputs_changed())
        kontor_box.addWidget(self.dominant_box)
        inputs.addLayout(kontor_box, 0, 1)
        self.depot_label = label("")
        self.depots = NoWheelSpinBox()
        self.depots.setRange(0, 50)
        inputs.addWidget(self.depot_label, 1, 0)
        inputs.addWidget(self.depots, 1, 1, Qt.AlignmentFlag.AlignLeft)
        self.research_label = label("")
        research_row = QHBoxLayout()
        self.research = NoWheelSpinBox()
        self.research.setRange(0, 500)
        research_row.addWidget(self.research)
        self.from_plan = QPushButton()
        self.from_plan.clicked.connect(self._research_from_plan)
        research_row.addWidget(self.from_plan)
        research_row.addStretch(1)
        inputs.addWidget(self.research_label, 2, 0)
        inputs.addLayout(research_row, 2, 1)
        self.difficulty_label = label("")
        self.difficulty = NoWheelComboBox()
        inputs.addWidget(self.difficulty_label, 3, 0)
        inputs.addWidget(self.difficulty, 3, 1)
        self.removal_label = label("")
        self.removal = NoWheelComboBox()
        inputs.addWidget(self.removal_label, 4, 0)
        inputs.addWidget(self.removal, 4, 1)
        self.granaries_label = label("", "subtitle")
        inputs.addWidget(self.granaries_label, 5, 0, 1, 2)
        self.granaries_hint = label("", "dim", wrap=True)
        inputs.addWidget(self.granaries_hint, 6, 0, 1, 2)
        self.rows_box = QVBoxLayout()
        inputs.addLayout(self.rows_box, 7, 0, 1, 2)
        self.add_row_button = QPushButton()
        self.add_row_button.clicked.connect(
            lambda: self.add_row({"storage": self.granaries[-1]["guid"] if self.granaries else None, "count": 1})
        )
        inputs.addWidget(self.add_row_button, 8, 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
        self.goods_label = label("", "subtitle")
        inputs.addWidget(self.goods_label, 9, 0, 1, 2)
        self.goods_hint = label("", "dim", wrap=True)
        inputs.addWidget(self.goods_hint, 10, 0, 1, 2)
        self.goods_flow = Flow()
        self.stock: dict[int, NoWheelSpinBox] = {}
        self.stock_frames: dict[int, QFrame] = {}
        for good in self.goods:
            frame = QFrame()
            frame.setObjectName("goodStock")
            cell = QHBoxLayout(frame)
            cell.setContentsMargins(3, 2, 3, 2)
            cell.setSpacing(3)
            icon = label("")
            icon.setPixmap(icons.pixmap(good, 26))
            cell.addWidget(icon)
            box = NoWheelSpinBox()
            box.setRange(0, 99999)
            box.setSingleStep(10)
            box.setGroupSeparatorShown(True)
            box.setFixedWidth(80)
            box.valueChanged.connect(lambda _: self.inputs_changed())
            cell.addWidget(box)
            self.stock[good] = box
            self.stock_frames[good] = frame
            self.goods_flow.add(frame)
        inputs.addWidget(self.goods_flow, 11, 0, 1, 2)
        self.goods_total = rich("")
        inputs.addWidget(self.goods_total, 12, 0, 1, 2)
        buttons = QHBoxLayout()
        self.example_button = QPushButton()
        self.example_button.clicked.connect(self.load_example)
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear_stock)
        buttons.addWidget(self.example_button)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        inputs.addLayout(buttons, 13, 0, 1, 2)
        inputs.setRowStretch(14, 1)
        self.goods_flow.setMaximumWidth(560)

        self.steps_title = label("", "subtitle")
        results.addWidget(self.steps_title)
        steps = QHBoxLayout()
        steps.setSpacing(4)
        self.cards = [Card() for _ in range(5)]
        for index, card in enumerate(self.cards):
            if index:
                arrow = label("→")
                arrow.setStyleSheet(f"color: {theme.GOLD_SOFT}; font-size: 16pt;")
                steps.addWidget(arrow)
            steps.addWidget(card, 1)
        results.addLayout(steps)
        self.gauge_title = label("", "subtitle")
        results.addWidget(self.gauge_title)
        self.gauge = Gauge()
        results.addWidget(self.gauge)
        self.gauge_hint = label("", "dim", wrap=True)
        results.addWidget(self.gauge_hint)
        self.weights_title = label("", "subtitle")
        results.addWidget(self.weights_title)
        self.weights = WeightBars(icons)
        results.addWidget(self.weights)
        self.advice_title = label("", "subtitle")
        results.addWidget(self.advice_title)
        self.advice = rich("")
        results.addWidget(self.advice)
        self.warning = rich("")
        results.addWidget(self.warning)
        results.addStretch(1)

        # ------------------------------------------------------------------ reference
        self.levels_section = Section()
        self.levels_table = QTableWidget(0, 0)
        setup_table(self.levels_table, sortable=False)
        self.levels_section.add(self.levels_table)
        self.levels_note = rich("")
        self.levels_section.add(self.levels_note)
        page.addWidget(self.levels_section)
        self.storage_section = Section()
        self.storage_table = QTableWidget(0, 0)
        setup_table(self.storage_table, sortable=False)
        self.storage_table.setIconSize(QSize(28, 28))
        self.storage_section.add(self.storage_table)
        page.addWidget(self.storage_section)
        self.reducer_section = Section()
        self.reducer_text = rich("")
        self.reducer_section.add(self.reducer_text)
        page.addWidget(self.reducer_section)
        self.formula_section = Section()
        self.formula_text = rich("")
        self.formula_section.add(self.formula_text)
        page.addWidget(self.formula_section)
        page.addStretch(1)

        for box in (self.kontor, self.difficulty, self.removal):
            box.currentIndexChanged.connect(lambda _: self.inputs_changed())
        for spin in (self.depots, self.research):
            spin.valueChanged.connect(lambda _: self.inputs_changed())
        ctx.languageChanged.connect(self.retranslate)
        self._load_state()
        self.retranslate()

    # ------------------------------------------------------------------ helpers

    def loca(self, entry: Json | None) -> str:
        return self.ctx.i18n.loca(entry, "?") if entry else "?"

    def game(self, key: str) -> str:
        """A text of the game's overflow UI (exported with the data)."""
        entry = (self.data.get("texts") or {}).get(key)
        return self.ctx.i18n.loca(entry, key).replace("\u200b", "")

    def allocation(self, item: Json) -> str:
        key = f"overflow.allocation.{item.get('allocation')}"
        text = self.ctx.t(key)
        return text if text != key else str(item.get("allocation") or "")

    def storage(self, guid: int | None) -> Json | None:
        return next((s for s in self.granaries if s["guid"] == guid), None)

    def kontor_storage(self) -> float:
        """The Kontor's storage per good, with the dominant patron's bonus when ticked."""
        kontor = next((k for k in self.kontors if k["guid"] == self.kontor.currentData()), None)
        bonus = self.dominant.amount if self.dominant is not None and self.dominant_box.isChecked() else 0.0
        return float(kontor["storage"]) + bonus if kontor else 0.0

    def levels(self, difficulty: str | None = None) -> list[Json]:
        entry = (self.data.get("difficulties") or {}).get(difficulty or self.difficulty.currentData() or "") or {}
        return list(entry.get("levels") or [])

    def threat_name(self, level: int) -> str:
        return self.game(f"threat{level}")

    def season(self, name: str) -> str:
        """The game's name of a Nile season (DrySeason: harvest, FloodSeason: flood)."""
        for config in self.ctx.data.seasons:
            for season in config.get("seasons") or []:
                if season.get("name") == name:
                    return self.loca(season)
        return name

    # ------------------------------------------------------------------ state

    def _plan_research(self) -> int:
        plan = self.ctx.plan
        if self.tech is None or self.tech["guid"] not in plan.techs:
            return 0
        return max(1, int(plan.tech_counts.get(self.tech["guid"], 1)))

    def _research_from_plan(self) -> None:
        self.research.setValue(self._plan_research())

    def _example_state(self) -> Json:
        engine = self.ctx.engine()
        stocks = dict(zip((str(g) for g in self.goods), EXAMPLE_STOCKS))
        return {
            "kontor": self.kontors[-1]["guid"] if self.kontors else None,
            "dominant": self.dominant is not None and self.ctx.plan.dominant_patron == self.dominant.patron,
            "depots": 1,
            "groups": [{"storage": self.granaries[-1]["guid"], "count": EXAMPLE_GRANARIES}] if self.granaries else [],
            "research": self._plan_research(),
            "difficulty": engine.difficulty_choice("GoodsOverflow"),
            "removal": engine.difficulty_choice("GoodsRemoval"),
            "stocks": stocks,
        }

    def _load_state(self, state: Json | None = None) -> None:
        stored = state or self.ctx.settings.get(SETTINGS_KEY) or self._example_state()
        self._loading = True
        self.kontor.setCurrentIndex(max(0, self.kontor.findData(stored.get("kontor"))))
        self.dominant_box.setChecked(bool(stored.get("dominant")) and self.dominant is not None)
        self.depots.setValue(int(stored.get("depots", 0)))
        self.research.setValue(int(stored.get("research", 0)))
        self._fill_difficulty(stored.get("difficulty"), stored.get("removal"))
        for row in list(self.rows):
            self.remove_row(row, refresh=False)
        for entry in stored.get("groups") or []:
            self.add_row(entry, refresh=False)
        stocks = stored.get("stocks") or {}
        for good, box in self.stock.items():
            box.setValue(int(stocks.get(str(good), 0)))
        self._loading = False
        self.refresh()

    def _fill_difficulty(self, overflow_choice: str | None, removal_choice: str | None) -> None:
        for box, category, choice in (
            (self.difficulty, "GoodsOverflow", overflow_choice),
            (self.removal, "GoodsRemoval", removal_choice),
        ):
            current = box.currentData() or choice
            box.blockSignals(True)
            box.clear()
            for option in (self.ctx.data.difficulty_category(category) or {}).get("options", []):
                box.addItem(self.ctx.i18n.loca(option.get("loca"), option["id"]), option["id"])
            box.setCurrentIndex(max(0, box.findData(current)))
            box.blockSignals(False)

    def state(self) -> Json:
        return {
            "kontor": self.kontor.currentData(),
            "dominant": self.dominant_box.isChecked(),
            "depots": self.depots.value(),
            "groups": [row.state() for row in self.rows],
            "research": self.research.value(),
            "difficulty": self.difficulty.currentData(),
            "removal": self.removal.currentData(),
            "stocks": {str(good): box.value() for good, box in self.stock.items() if box.value()},
        }

    def inputs_changed(self) -> None:
        if self._loading:
            return
        self.ctx.settings[SETTINGS_KEY] = self.state()
        self.ctx.save_settings()
        self.refresh()

    def add_row(self, entry: Json, refresh: bool = True) -> None:
        row = GranaryRow(self, entry)
        self.rows.append(row)
        self.rows_box.addWidget(row)
        if refresh:
            self.inputs_changed()

    def remove_row(self, row: GranaryRow, refresh: bool = True) -> None:
        self.rows.remove(row)
        row.hide()
        row.setParent(None)
        row.deleteLater()
        if refresh:
            self.inputs_changed()

    def load_example(self) -> None:
        self._load_state(self._example_state())
        self.inputs_changed()

    def clear_stock(self) -> None:
        self._loading = True
        for box in self.stock.values():
            box.setValue(0)
        self._loading = False
        self.inputs_changed()

    # ------------------------------------------------------------------ calculation

    def groups(self) -> list[tuple[Json, ov.StorageGroup]]:
        """The island's overflow storages: every granary row (with research and its items) and the depots."""
        research = float(self.research.value()) * -float(self.tech["value"]) if self.tech else 0.0
        result: list[tuple[Json, ov.StorageGroup]] = []
        for row in self.rows:
            storage = self.storage(row.tier.currentData())
            if storage is None or row.count.value() == 0:
                continue
            group = ov.StorageGroup(float(storage["riskMultiplier"]), row.count.value(), row.reduction(research), float(storage["storage"]))
            result.append((storage, group))
        if self.depot is not None and self.depots.value():
            depot = self.depot
            result.append((depot, ov.StorageGroup(float(depot["riskMultiplier"]), self.depots.value(), 0.0, float(depot["storage"]))))
        return result

    def evaluate(self) -> ov.Result:
        levels = [ov.Level(float(level["threshold"]), float(level["chance"])) for level in self.levels()]
        stocks = [float(self.stock[g].value()) for g in self.goods]
        return ov.evaluate(stocks, self.kontor_storage(), [g for _, g in self.groups()], levels)

    # ------------------------------------------------------------------ display

    def refresh(self) -> None:
        if self._loading:
            return
        t = self.ctx.t
        result = self.evaluate()
        levels = self.levels()
        groups = self.groups()
        color = LEVEL_COLORS[min(result.level, len(LEVEL_COLORS) - 1)]
        regular = self.kontor_storage()
        self.cards[0].show_values(t("overflow.stepBase"), f"{fmt(result.base, 0)} t", t("overflow.stepBaseNote", storage=fmt(regular, 0)))
        self.cards[1].show_values(t("overflow.stepFactor"), f"× {pct(result.factor * 100)}", t("overflow.stepFactorNote"))
        self.cards[2].show_values(self.game("currentOverflow"), fmt(result.overflow, 0), html.escape(self.threat_name(result.level)), color)
        self.cards[3].show_values(t("overflow.stepChance"), pct(result.chance), t("overflow.stepChanceNote"), color)
        self.cards[4].show_values(self.game("riskOfRats"), pct(result.risk), t("overflow.stepRiskNote"), color)

        self.gauge.set_values(
            [(float(level["threshold"]), self.threat_name(index + 1)) for index, level in enumerate(levels)],
            self.threat_name(0),
            result.overflow,
            result.base,
        )
        self.gauge_hint.setText(t("overflow.gaugeHint"))

        rows = [(storage.get("icon"), self.loca(storage), group.count, group.effective) for storage, group in groups]
        self.weights.set_rows(rows, result.factor, t("overflow.weightMean", value=pct(result.factor * 100)))

        self.advice.setText(self.advice_html(result, levels, groups))
        # the first step card: all goods in storage minus what stays in the trading post
        total = float(sum(box.value() for box in self.stock.values()))
        self.goods_total.setText(
            html.escape(
                t(
                    "overflow.goodsTotal",
                    total=fmt(total, 0),
                    kept=fmt(total - result.base, 0),
                    base=fmt(result.base, 0),
                    storage=fmt(regular, 0),
                )
            )
        )
        for good, frame in self.stock_frames.items():
            stock = self.stock[good].value()
            border = theme.RED if self.goods.index(good) in result.over_capacity else "#d9822b" if stock > regular else "transparent"
            frame.setStyleSheet(f"QFrame#goodStock {{ border: 1px solid {border}; border-radius: 3px; }}")
        limit = ov.capacity(regular, [g for _, g in groups])
        self.warning.setText(
            f"<span style='color:{theme.RED}'>{html.escape(t('overflow.overCapacity', limit=fmt(limit, 0)))}</span>"
            if result.over_capacity
            else ""
        )
        self.warning.setVisible(bool(result.over_capacity))
        self._highlight_difficulty()

    def advice_html(self, result: ov.Result, levels: list[Json], groups: list[tuple[Json, ov.StorageGroup]]) -> str:
        t = self.ctx.t
        lines: list[str] = []
        storages = [g for _, g in groups]
        if not storages:
            return t("overflow.noStorage")
        upcoming = next((level for level in levels if result.overflow < float(level["threshold"])), None)
        if upcoming is not None:
            base = ov.base_until(float(upcoming["threshold"]), result.factor)
            if base is not None:
                index = levels.index(upcoming) + 1
                lines.append(t("overflow.untilNext", tons=fmt(base - result.base, 0), level=self.threat_name(index)))
        if result.level:
            threshold = float(levels[0]["threshold"])
            base = ov.base_until(threshold, result.factor)
            if base is not None:
                lines.append(t("overflow.toNone", tons=fmt(result.base - base, 0), level=self.threat_name(0)))
            best = self.granaries[-1] if self.granaries else None
            if best is not None:
                research = float(self.research.value()) * -float(self.tech["value"]) if self.tech else 0.0
                extra = ov.StorageGroup(float(best["riskMultiplier"]), 0, research, float(best["storage"]))
                needed = ov.extra_needed(result.base, storages, extra, threshold)
                if needed:
                    lines.append(t("overflow.moreGranaries", count=needed, name=self.loca(best), level=self.threat_name(0)))
                elif needed is None:
                    lines.append(t("overflow.granariesNotEnough", name=self.loca(best), level=self.threat_name(0)))
        if self.depot is not None and self.depots.value():
            without = [g for storage, g in groups if storage is not self.depot]
            if without:
                lowered = result.base * ov.storage_factor(without)
                lines.append(t("overflow.withoutDepots", overflow=fmt(lowered, 0), depots=self.depots.value()))
        return "<br>".join(f"• {html.escape(line)}" for line in lines)

    def _highlight_difficulty(self) -> None:
        """The row of the chosen difficulty in bold."""
        options = list((self.data.get("difficulties") or {}).keys())
        current = options.index(self.difficulty.currentData()) if self.difficulty.currentData() in options else -1
        for row in range(self.levels_table.rowCount()):
            for column in range(self.levels_table.columnCount()):
                item = self.levels_table.item(row, column)
                if item is not None:
                    font = item.font()
                    font.setBold(row == current)
                    item.setFont(font)
        # the bold row decides the widths; a little air so no text is cut
        self.levels_table.resizeColumnsToContents()
        for column in range(self.levels_table.columnCount()):
            self.levels_table.setColumnWidth(column, self.levels_table.columnWidth(column) + 24)
        self.levels_table.resizeRowsToContents()
        fit_table_height(self.levels_table)

    def retranslate(self) -> None:
        t = self.ctx.t
        self.intro.title.setText(
            f"{icon_html(self.ctx.data.icon_path(self.data.get('icon')), 26)} {html.escape(self.game('storageOverflow'))}"
        )
        self.intro.title.show()
        top = next(iter((self.data.get("difficulties") or {}).values()), {}).get("levels") or []
        names = {
            "harvest": self.season("DrySeason"),
            "flood": self.season("FloodSeason"),
            "granary": self.loca(self.granaries[-1]) if self.granaries else "?",
            "weight": pct(float(self.granaries[-1]["riskMultiplier"]) * 100) if self.granaries else "?",
            "depot": self.loca(self.depot) if self.depot else "?",
            "overflow": self.game("currentOverflow"),
            "risk": self.game("riskOfRats"),
            "plague": self.loca(top[-1].get("loca")) if top else "?",
        }
        # the seasons lead in without a heading of their own
        self.intro_text.setText(
            "<br><br>".join(
                [
                    html.escape(t("overflow.introSeasons", **names)),
                    *(
                        f"<b>{html.escape(t(f'overflow.intro{part}Title'))}</b><br>{html.escape(t(f'overflow.intro{part}', **names))}"
                        for part in ("Overflow", "Rats")
                    ),
                ]
            )
        )
        self.sandbox.title.setText(html.escape(t("overflow.sandbox")))
        self.sandbox.title.show()
        for index, kontor in enumerate(self.kontors):
            self.kontor.setItemText(index, f"{self.loca(kontor)} ({fmt(kontor['storage'], 0)} t)")
        self.kontor_label.setText(t("overflow.kontor"))
        self.kontor.setToolTip(t("overflow.kontorTip"))
        if self.dominant is not None:
            patron = self.ctx.i18n.loca(self.ctx.data.patrons.get(self.dominant.patron, {}).get("loca"), "?")
            effect = self.ctx.i18n.loca(self.dominant.title, "")
            self.dominant_box.setText(t("overflow.dominant", patron=patron, amount=fmt(self.dominant.amount, 0)))
            self.dominant_box.setToolTip(t("overflow.dominantTip", patron=patron, effect=effect, amount=fmt(self.dominant.amount, 0)))
        depot_name = self.loca(self.depot) if self.depot else "?"
        self.depot_label.setText(t("overflow.depots", name=depot_name))
        self.depots.setToolTip(t("overflow.depotsTip"))
        tech_name = self.loca(self.tech) if self.tech else "?"
        self.research_label.setText(t("overflow.research", name=tech_name))
        self.research.setToolTip(t("overflow.researchTip", value=fmt(-float(self.tech["value"]), 0) if self.tech else "1"))
        self.from_plan.setText(t("overflow.fromPlan"))
        self.from_plan.setToolTip(t("overflow.fromPlanTip"))
        self.difficulty_label.setText(self.game("difficulty"))
        self.removal_label.setText(t("overflow.removal"))
        self._fill_difficulty(self.difficulty.currentData(), self.removal.currentData())
        self.granaries_label.setText(t("overflow.granaries"))
        self.granaries_hint.setText(t("overflow.granariesHint"))
        self.add_row_button.setText(t("overflow.addRow"))
        self.goods_label.setText(t("overflow.goods"))
        self.goods_hint.setText(t("overflow.goodsHint"))
        for good, box in self.stock.items():
            box.setToolTip(self.ctx.name(good))
            self.stock_frames[good].setToolTip(self.ctx.name(good))
        self.example_button.setText(t("overflow.example"))
        self.example_button.setToolTip(t("overflow.exampleTip"))
        self.clear_button.setText(t("overflow.clear"))
        self.steps_title.setText(t("overflow.steps"))
        self.gauge_title.setText(t("overflow.gauge"))
        self.weights_title.setText(t("overflow.weights"))
        self.advice_title.setText(t("overflow.advice"))
        for row in self.rows:
            row.retranslate()
            for index, storage in enumerate(self.granaries):
                row.tier.setItemText(index, self.loca(storage))
        self._fill_levels()
        self._fill_storages()
        self._fill_reducers()
        self.formula_section.title.setText(html.escape(t("overflow.howTitle")))
        self.formula_section.title.show()
        self.formula_text.setText(html.escape(t("overflow.how")).replace("\n", "<br>"))
        self.refresh()

    def _fill_levels(self) -> None:
        t = self.ctx.t
        self.levels_section.title.setText(html.escape(t("overflow.levelsTitle")))
        self.levels_section.title.show()
        difficulties = self.data.get("difficulties") or {}
        thresholds = [float(level["threshold"]) for level in next(iter(difficulties.values()), {}).get("levels", [])]
        headers = [
            self.game("difficulty"),
            t("overflow.interval"),
            t("overflow.duration"),
            *(f"{self.threat_name(i + 1)}\n≥ {fmt(threshold, 0)}" for i, threshold in enumerate(thresholds)),
        ]
        table = self.levels_table
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(difficulties))
        for row, (option, entry) in enumerate(difficulties.items()):
            choice = self.ctx.data.option("GoodsOverflow", option)
            cells = [
                self.ctx.i18n.loca((choice or {}).get("loca"), option),
                t("overflow.everyHours", hours=fmt(float(entry["interval"]) / 60, 1)),
                t("overflow.minutes", minutes=fmt(float(entry["duration"]), 0)),
                *(pct(float(level["chance"])) for level in entry.get("levels") or []),
            ]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, column, item)
        fit_table_height(table)
        effects = []
        levels = next(iter(difficulties.values()), {}).get("levels", [])
        for index, level in enumerate(levels):
            icon = icon_html(self.ctx.data.icon_path(level.get("icon")), 20)
            effects.append(
                f"{icon} <b>{html.escape(self.loca(level.get('loca')) if level.get('loca') else self.threat_name(index + 1))}</b> "
                f"({html.escape(self.threat_name(index + 1))}): {html.escape(t('overflow.health', value=fmt(float(level['health']), 0, sign=True)))}"
            )
        removal = self.data.get("removal") or {}
        bands = next((entry.get("bands") for entry in removal.values() if entry.get("bands")), [])
        removal_lines = [
            t("overflow.removalBand", threshold=fmt(float(b["threshold"]), 0), low=fmt(float(b["min"]), 0), high=fmt(float(b["max"]), 0))
            for b in bands
        ]
        self.levels_note.setText(
            html.escape(t("overflow.levelsNote")).replace("\n", "<br>")
            + "<br><br>"
            + "<br>".join(effects)
            + "<br><br>"
            + html.escape(t("overflow.rats"))
            + (
                "<br><br>" + html.escape(t("overflow.removalNote")) + "<br>" + "<br>".join(f"• {html.escape(x)}" for x in removal_lines)
                if removal_lines
                else ""
            )
        )

    def _fill_storages(self) -> None:
        t = self.ctx.t
        self.storage_section.title.setText(html.escape(t("overflow.storagesTitle")))
        self.storage_section.title.show()
        rows: list[tuple[Json, str]] = [(k, t("overflow.kindKontor")) for k in self.kontors]
        rows += [(s, t("overflow.kindGranary")) for s in self.granaries]
        if self.depot is not None:
            rows.append((self.depot, t("overflow.kindDepot")))
        headers = [t("overflow.building"), t("overflow.capacity"), t("overflow.weight"), t("overflow.radius"), t("overflow.reducedBy")]
        table = self.storage_table
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(rows))
        reducers = [self.tech, *self.items] if self.tech else list(self.items)
        for row, (entry, kind) in enumerate(rows):
            overflow_storage = entry in self.granaries or entry is self.depot
            name = QTableWidgetItem(self.icons.icon(entry.get("icon"), 28), f"{self.loca(entry)}\n{kind}")
            reached = [self.loca(r) for r in reducers if entry["guid"] in (r.get("targets") or [])]
            cells = [
                f"{fmt(float(entry['storage']), 0)} t",
                pct(float(entry["riskMultiplier"]) * 100) if overflow_storage else t("overflow.notOverflow"),
                fmt(float(entry.get("radius") or 0), 0) if overflow_storage else "–",
                ", ".join(reached) if overflow_storage else "–",
            ]
            if overflow_storage and not reached:
                cells[3] = t("overflow.nothing")
            table.setItem(row, 0, name)
            for column, text in enumerate(cells, start=1):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, column, item)
        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        fit_table_height(table)

    def _fill_reducers(self) -> None:
        t = self.ctx.t
        self.reducer_section.title.setText(html.escape(t("overflow.reducersTitle")))
        self.reducer_section.title.show()
        lines: list[str] = [html.escape(t("overflow.reducersIntro"))]
        if self.tech is not None:
            icon = icon_html(self.ctx.data.icon_path(self.tech.get("icon")), 24)
            key = "overflow.techLineRepeatable" if self.tech.get("repeatable") else "overflow.techLine"
            lines.append(
                f"{icon} <b>{html.escape(self.loca(self.tech))}</b>: {html.escape(t(key, value=fmt(float(self.tech['value']), 0)))}"
            )
        for item in self.items:
            icon = icon_html(self.ctx.data.icon_path(item.get("icon")), 24)
            text = t("overflow.itemLine", value=fmt(float(item["value"]), 0), allocation=self.allocation(item))
            if item.get("boosted"):
                hint = self.ctx.i18n.loca(item.get("boostHint"), "")
                text += " · " + t("overflow.itemBoosted", value=fmt(float(item["boosted"]), 0), hint=hint)
            lines.append(f"{icon} <b>{html.escape(self.loca(item))}</b>: {html.escape(text)}")
        lines.append(html.escape(t("overflow.reducersAdd")))
        self.reducer_text.setText(f"{lines[0]}<br><br>{'<br>'.join(lines[1:-1])}<br><br>{lines[-1]}")

    def sizeHint(self) -> QSize:
        return QSize(1200, 900)
