"""Island hopping: goods for one island come via a hub island, where other islands deliver them (A gets bread from B,
and C and D deliver it to B). The game stores what the ships unload at the hub like any other goods, so the hub's
residents use them too: the hub's own imports carry both.

The dialog writes the usual supplier choices of the calculator: the receiving island imports the chosen goods from the
hub, the hub from the island chosen per good (or keeps its own choice)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.project import IslandPlan
from paxplanner.ui.widgets import Icons, NoWheelComboBox, fmt, label

KEEP = "keep"  # the hub keeps its own choice for the good
TRADE = "trade"


class IslandHoppingDialog(QDialog):
    def __init__(self, ctx: AppContext, icons: Icons, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.icons = icons
        t = ctx.t
        self.setWindowTitle(t("hopping.title"))
        self.resize(820, 640)
        layout = QVBoxLayout(self)
        layout.addWidget(label(t("hopping.intro"), "dim", wrap=True))
        form = QFormLayout()
        self.target = QComboBox()
        self.hub = QComboBox()
        for island in ctx.plan.islands:
            self.target.addItem(island.name, island.id)
            self.hub.addItem(island.name, island.id)
        if self.hub.count() > 1:
            self.hub.setCurrentIndex(1)
        form.addRow(t("hopping.target"), self.target)
        form.addRow(t("hopping.hub"), self.hub)
        layout.addLayout(form)
        self.goods = QTreeWidget()
        self.goods.setHeaderLabels([t("hopping.good"), t("hopping.amount"), t("hopping.hubSource")])
        self.goods.setRootIsDecorated(False)
        self.goods.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.goods.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.goods.setColumnWidth(2, 280)
        layout.addWidget(self.goods, 1)
        self.warning = label("", "negative", wrap=True)
        layout.addWidget(self.warning)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.rows: list[tuple[QTreeWidgetItem, int, QComboBox]] = []
        self.target.currentIndexChanged.connect(lambda _: self.fill())
        self.hub.currentIndexChanged.connect(lambda _: self.fill())
        self.fill()

    def island(self, combo: QComboBox) -> IslandPlan | None:
        return self.ctx.plan.island(combo.currentData()) if combo.currentData() else None

    def fill(self) -> None:
        """The goods the receiving island uses, ticked where it already gets them from the hub."""
        t = self.ctx.t
        self.goods.clear()
        self.rows = []
        target, hub = self.island(self.target), self.island(self.hub)
        same = target is not None and target is hub
        self.warning.setText(t("hopping.same") if same else "")
        if target is None or hub is None or same:
            return
        result = self.ctx.engine().solve().get(target.id)
        if result is None:
            return
        goods = sorted(
            ((product, line.net_amount) for product, line in result.lines.items() if line.net_amount > 1e-6),
            key=lambda entry: self.ctx.name(entry[0]),
        )
        for product, amount in goods:
            row = QTreeWidgetItem([self.ctx.name(product), fmt(amount, 2), ""])
            row.setIcon(0, self.icons.icon(product, 22))
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            via_hub = list(target.supplied_by.get(product) or {}) == [hub.id]
            row.setCheckState(0, Qt.CheckState.Checked if via_hub else Qt.CheckState.Unchecked)
            self.goods.addTopLevelItem(row)
            combo = NoWheelComboBox()
            combo.addItem(t("hopping.keep"), KEEP)
            combo.addItem(t("calc.importTrade"), TRADE)
            for other in self.ctx.plan.islands:
                if other is not hub and other is not target:
                    combo.addItem(t("calc.importFrom", island=other.name), other.id)
            current = hub.supplied_by.get(product) or {}
            if len(current) == 1:
                combo.setCurrentIndex(max(0, combo.findData(next(iter(current)))))
            self.goods.setItemWidget(row, 2, combo)
            self.rows.append((row, product, combo))

    def apply(self) -> None:
        """The ticked goods: the receiving island imports them from the hub, the hub from its chosen source."""
        target, hub = self.island(self.target), self.island(self.hub)
        if target is None or hub is None or target is hub:
            return
        for row, product, combo in self.rows:
            if row.checkState(0) != Qt.CheckState.Checked:
                if list(target.supplied_by.get(product) or {}) == [hub.id]:
                    target.supplied_by.pop(product, None)  # no longer via the hub: back to the automatic choice
                    target.producers.pop(product, None)
                continue
            target.producers[product] = 0
            target.supplied_by[product] = {hub.id: -1.0}
            source: Any = combo.currentData()
            if source == TRADE:
                hub.supplied_by.pop(product, None)
                hub.producers[product] = 0
            elif source != KEEP:
                hub.producers[product] = 0
                hub.supplied_by[product] = {str(source): -1.0}
        self.ctx.plan_modified()
