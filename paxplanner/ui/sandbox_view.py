"""Workshop page "Production sandbox": item setups for production buildings and residences, compared side by side.

Every building gets a card with one row per setup (items in the slots of an Officium or the governor villa) and its
results: productivity and cycle time, output, workforce, maintenance, inputs and attributes. Nothing here changes the
plan; the favourite setup of each building can feed the Tiles per product page.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import cos, radians, sin
from typing import Any

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.engine import Engine, LevelResult
from paxplanner.model.gamedata import MONEY, Factory
from paxplanner.model.project import IslandPlan, ItemSlot
from paxplanner.model.sandbox import (
    AUTO,
    NO_PATRON,
    SUGGESTION_VERSION,
    SUGGESTIONS,
    AttributePart,
    BuildingSetups,
    FactoryResult,
    Part,
    SandboxEngine,
    SandboxState,
    Setup,
    add_public_buildings,
    city_status_attributes,
    evaluate_factory,
    factory_attributes,
    item_building,
    items_for,
    next_prestige_socket,
    officium_slots,
    patron_productivity,
    patrons_for,
    production_groups,
    productivity_breakdown,
    public_buildings_for,
    residence_breakdown,
    residence_relevant,
    residence_trial,
    socket_techs,
    strip_building_residents,
    suggest_setups,
    villa_slots,
    wonder_unlocks,
)
from paxplanner.ui import theme
from paxplanner.ui.describe import PRODUCTION_KEYS, effect_lines
from paxplanner.ui.dialogs import IslandEffectsDialog, run_dialog
from paxplanner.ui.patron_view import PatronOverview
from paxplanner.ui.residence_options import (
    CHIP_STYLE,
    AreaEffectsDialog,
    AreaGroup,
    NeedsPickDialog,
    all_effect_keys,
    area_chip,
    area_groups,
)
from paxplanner.ui.season_view import SeasonPanel
from paxplanner.ui.volcano_view import VolcanoPanel
from paxplanner.ui.widgets import (
    FlowLayout,
    Icons,
    NoWheelComboBox,
    NoWheelSpinBox,
    Panel,
    TabStrip,
    clear_layout,
    fmt,
    icon_html,
    label,
    remember_splitter,
    research_button,
    run_later,
)

SLOT_SIZE = 44
RESIDENCE_NUMBERS = {"consumptionModifier", "workforceModifier", "attributes", "attributesPercent"}
ATTRIBUTES = ("Happiness", "Health", "FireSafety", "Belief", "Knowledge", "Prestige")


@dataclass
class Candidate:
    item: dict[str, Any]
    normal: list[str]
    boosted: list[str]
    heroic: list[str]

    def lines(self, boosted: bool) -> list[str]:
        return (self.boosted if boosted and self.boosted else self.normal) + self.heroic


def item_buffs(item: dict[str, Any], boosted: bool) -> list[int]:
    if boosted and (item.get("boost") or {}).get("buffs"):
        return item["boost"]["buffs"]
    return item["effect"]["buffs"]


def candidates_for(ctx: AppContext, target: int) -> list[Candidate]:
    """Items whose regular or heroic (island-wide) effect reaches the building, with all their effects."""
    result: list[Candidate] = []
    for item in items_for(ctx.data, target):
        heroic = item.get("heroicEffect") or {}
        direct = target in item["effect"]["targets"]
        normal = effect_lines(ctx, item["effect"]["buffs"]) if direct else []
        boosted = effect_lines(ctx, (item.get("boost") or {}).get("buffs") or []) if direct else []
        heroic_lines = effect_lines(ctx, heroic.get("buffs") or []) if target in heroic.get("targets", []) else []
        if heroic_lines:
            heroic_lines = ["★ " + ctx.t("boost.heroic") + ": " + "; ".join(heroic_lines)]
        result.append(Candidate(item, normal, boosted, heroic_lines))
    return sorted(result, key=lambda c: ctx.i18n.loca(c.item))


def source_name(ctx: AppContext, part: Part) -> str:
    """ "Item – Oat Roller", "Discovery – Crop Rotation", "Building" (the building's own value), ..."""
    if part.source == "base":
        return ctx.t("sandbox.ownValue")
    if part.source == "need":
        return ctx.t("sandbox.sourceNeed", need=ctx.name(part.guid))
    if part.source in ("buildings", "residents", "rest"):
        return ctx.t(f"sandbox.source.{part.source}")
    if part.source == "public":
        return ctx.t("sandbox.sourcePublic", building=ctx.name(part.guid))
    if part.source == "cityStatus":
        status = next((s for statuses in ctx.data.city_status.values() for s in statuses if s["guid"] == part.guid), None)
        return ctx.t("sandbox.sourceCityStatus", status=ctx.i18n.loca(status) if status else "–")
    kind = ctx.t("sandbox.fertility") if part.source == "fertility" else ctx.t(f"source.{part.source}")
    if part.source == "patron" and part.guid:
        # patron effects are named after the effect ("Potnia Theron"): show whose it is
        owner = next(
            (
                g
                for g, patron in ctx.data.patrons.items()
                if g == part.guid
                or patron.get("wonder") == part.guid
                or any(e["effect"] == part.guid for e in [*patron["localEffects"], *patron["dominantEffects"]])
            ),
            None,
        )
        if owner is not None and owner != part.guid:
            return f"{ctx.name(owner)} – {ctx.name(part.guid)}"
    return f"{kind} – {ctx.name(part.guid)}" if part.guid else kind


def _table(rows: list[tuple[str, str]], bold_last: bool = False) -> str:
    html = []
    for index, (name, value) in enumerate(rows):
        weight = "font-weight:bold;" if bold_last and index == len(rows) - 1 else ""
        html.append(f"<tr><td style='{weight}padding-right:12px'>{name}</td><td align='right' style='{weight}'>{value}</td></tr>")
    return "<table cellspacing='0'>" + "".join(html) + "</table>"


# ---------------------------------------------------------------------- item picker


class ItemPicker(QDialog):
    """Choose the item for one slot (items already in the setup or of the same exclusive group are greyed out)."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        title: str,
        candidates: list[Candidate],
        current: ItemSlot | None,
        others: list[ItemSlot],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.ctx = ctx
        self.choice: ItemSlot | None = current
        self.setWindowTitle(ctx.t("sandbox.pick", building=title))
        self.resize(820, 640)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText(ctx.t("boost.searchItems"))
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([ctx.t("game.items"), ctx.t("boost.boosted"), ctx.t("game.effects")])
        self.tree.setIconSize(QSize(36, 36))
        self.tree.setColumnWidth(0, 280)
        self.tree.setColumnWidth(1, 80)
        self.tree.setRootIsDecorated(False)
        self.tree.setWordWrap(True)
        taken = {s.item for s in others}
        groups = {
            (ctx.data.items.get(s.item) or {}).get("exclusiveGroup"): s.item
            for s in others
            if (ctx.data.items.get(s.item) or {}).get("exclusiveGroup") not in (None, "None")
        }
        self._rows: list[tuple[QTreeWidgetItem, QCheckBox, Candidate]] = []
        for candidate in candidates:
            item = candidate.item
            row = QTreeWidgetItem([ctx.i18n.loca(item), "", ""])
            row.setIcon(0, icons.icon(item.get("icon"), 36))
            row.setForeground(0, QColor(theme.RARITY_COLORS.get(item.get("rarity") or "", theme.FG_MAIN)))
            row.setData(0, Qt.ItemDataRole.UserRole, item["guid"])
            blocked = ""
            if item["guid"] in taken:
                blocked = ctx.t("sandbox.duplicateItem")
            elif item.get("exclusiveGroup") in groups:
                blocked = ctx.t("sandbox.exclusiveItem", item=ctx.name(groups[item["exclusiveGroup"]]))
            if blocked:
                row.setDisabled(True)
                row.setToolTip(0, blocked)
            hint = (item.get("boost") or {}).get("hint")
            if hint:
                row.setToolTip(1, ctx.t("boost.hint", hint=ctx.i18n.loca(hint)))
            self.tree.addTopLevelItem(row)
            boosted = QCheckBox()
            boosted.setEnabled(bool(candidate.boosted) and not blocked)
            boosted.setChecked(bool(current and current.item == item["guid"] and current.boosted))
            boosted.toggled.connect(lambda _=False, r=row, b=boosted, c=candidate: self._show_lines(r, b, c))
            self.tree.setItemWidget(row, 1, boosted)
            self._show_lines(row, boosted, candidate)
            self._rows.append((row, boosted, candidate))
            if current and current.item == item["guid"]:
                self.tree.setCurrentItem(row)
        self.tree.itemDoubleClicked.connect(lambda *_: self.accept())
        layout.addWidget(self.tree, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        if current is not None:
            clear = buttons.addButton(ctx.t("sandbox.emptySlotButton"), QDialogButtonBox.ButtonRole.ResetRole)
            clear.clicked.connect(self._clear)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _show_lines(row: QTreeWidgetItem, boosted: QCheckBox, candidate: Candidate) -> None:
        lines = candidate.lines(boosted.isChecked())
        row.setText(2, "\n".join(lines))
        row.setToolTip(2, "\n".join(lines))

    def _filter(self, text: str) -> None:
        text = text.lower()
        for row, _, _ in self._rows:
            row.setHidden(bool(text) and text not in row.text(0).lower() and text not in row.text(2).lower())

    def _clear(self) -> None:
        self.choice = None
        super().accept()

    def accept(self) -> None:
        row = self.tree.currentItem()
        found = next(((r, b) for r, b, _ in self._rows if r is row), None)
        if found is None or found[0].isDisabled():
            return
        self.choice = ItemSlot(int(found[0].data(0, Qt.ItemDataRole.UserRole)), found[1].isChecked())
        super().accept()


class SlotButton(QToolButton):
    """One item slot: left click chooses the item, right click empties the slot. The background shows the item's
    rarity, a star in the corner its boosted effect."""

    def __init__(self, on_pick: Callable[[], None], on_clear: Callable[[], None]):
        super().__init__()
        self.on_clear = on_clear
        self.boosted = False
        self.setFixedSize(SLOT_SIZE, SLOT_SIZE)
        self.setIconSize(QSize(SLOT_SIZE - 6, SLOT_SIZE - 6))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(on_pick)

    def set_state(self, border: str, background: str = theme.BG_ROW) -> None:
        self.setStyleSheet(
            f"QToolButton {{ border: 2px solid {border}; border-radius: 6px; background: {background}; color: {theme.GOLD_SOFT};"
            " font-size: 16pt; }"
        )

    def paintEvent(self, event: Any) -> None:
        super().paintEvent(event)
        if not self.boosted:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = 15.0
        cx, cy = self.width() - size / 2 - 2, size / 2 + 2
        path = QPainterPath()
        for i in range(10):
            radius = size / 2 if i % 2 == 0 else size / 4.6
            angle = -90 + i * 36
            point = QPointF(cx + radius * cos(radians(angle)), cy + radius * sin(radians(angle)))
            if i == 0:
                path.moveTo(point)
            else:
                path.lineTo(point)
        path.closeSubpath()
        painter.setPen(QPen(QColor(theme.BG_DEEP), 1.4))
        painter.setBrush(QColor(theme.GOLD))
        painter.drawPath(path)
        painter.end()

    def contextMenuEvent(self, event: Any) -> None:
        self.on_clear()
        event.accept()


# ---------------------------------------------------------------------- cards


class SetupCard(Panel):
    """One building with its setups: a row per setup with item slots and results, the best values in gold."""

    def __init__(self, page: SandboxPage, setups: BuildingSetups, region: str, title: str, icon: Any, subtitle: str):
        super().__init__()
        self.page = page
        self.ctx = page.ctx
        self.icons = page.icons
        self.setups = setups
        self.region = region
        self.title = title
        self._candidates: list[Candidate] | None = None
        self.patron: int | None = None  # island patron of the current evaluation
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        # attached to the card before anything is added: a widget shown without a parent pops up as its own window
        self.head = QHBoxLayout()
        layout.addLayout(self.head)
        pix = QLabel()
        pix.setPixmap(self.icons.pixmap(icon, 40))
        self.head.addWidget(pix)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(title, "subtitle"))
        names.addWidget(label(subtitle, "dim"))
        self.head.addLayout(names)
        self.head.addSpacing(16)
        self.head.addWidget(label(self.count_label()))
        self.count = NoWheelSpinBox()
        self.count.setRange(1, 100_000)
        self.count.setValue(setups.count)
        self.count.valueChanged.connect(self._count_changed)
        self.head.addWidget(self.count)
        self.head.addSpacing(12)
        self.patron_combo = NoWheelComboBox()
        self.patron_combo.setIconSize(QSize(20, 20))
        self.patron_label = label(self.ctx.t("sandbox.patron"))
        self.head.addWidget(self.patron_label)
        self.head.addWidget(self.patron_combo)
        self._fill_patrons()
        self.patron_combo.currentIndexChanged.connect(self._patron_changed)
        self.head.addStretch(1)
        self.add_head_buttons()
        add = QPushButton(self.ctx.t("sandbox.addSetup"))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add_setup)
        self.head.addWidget(add)
        self.options = FlowLayout(h_spacing=14, v_spacing=4)
        layout.addLayout(self.options)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(6)
        layout.addLayout(self.grid)
        self.build_options()

    # --- to implement
    def count_label(self) -> str:
        return ""

    def target(self) -> int:
        return 0

    def relevant_patrons(self) -> list[int]:
        return patrons_for(self.ctx.data, self.target())

    def candidates(self) -> list[Candidate]:
        return candidates_for(self.ctx, self.target())

    def patron_text(self, guid: int) -> str:
        """The patron with the sandbox's devotion to it."""
        devotion = self.sandbox.state.devotion.get(guid, 0.0)
        return f"{self.ctx.name(guid)} ({fmt(devotion, 0)})"

    def add_head_buttons(self) -> None:
        pass

    def build_options(self) -> None:
        pass

    def columns(self) -> list[str]:
        return []

    def choose_patron(self, engine: Engine) -> int | None:
        return None

    def evaluate(self, setup: Setup, slots: int) -> Any:
        return None

    def cells(self, setup: Setup, slots: int, result: Any, best: dict[str, float]) -> list[QWidget]:
        return []

    def keys(self, result: Any) -> dict[str, tuple[float, bool]]:
        """Values compared between the setups: name -> (value, higher is better)."""
        return {}

    # --- shared
    @property
    def sandbox(self) -> ProductionSandbox:
        return self.page.sandbox

    def island(self) -> IslandPlan:
        return self.sandbox.state.with_patron(self.region, self.patron)

    def _fill_patrons(self) -> None:
        """Auto (the best patron at the sandbox's devotion), none, or the patrons whose local effects reach it."""
        ctx = self.ctx
        combo = self.patron_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(ctx.t("sandbox.patronAuto"), AUTO)
        combo.addItem(ctx.t("islandEffects.noPatron"), NO_PATRON)
        relevant = self.relevant_patrons()
        for guid in relevant:
            combo.addItem(self.icons.icon(ctx.data.patrons[guid].get("icon"), 20), self.patron_text(guid), guid)
        combo.setCurrentIndex(max(0, combo.findData(self.setups.patron)))
        combo.blockSignals(False)
        visible = bool(relevant)
        combo.setVisible(visible)
        self.patron_label.setVisible(visible)

    def _patron_changed(self) -> None:
        self.setups.patron = int(self.patron_combo.currentData())
        self.changed()

    def changed(self) -> None:
        self.sandbox.save()
        self.refresh()

    def _count_changed(self, value: int) -> None:
        self.setups.count = value
        self.changed()

    def _add_setup(self) -> None:
        self.setups.setups.append(Setup())
        self.changed()

    def _duplicate(self, index: int) -> None:
        self.setups.setups.insert(index + 1, Setup(list(self.setups.setups[index].items)))
        self.changed()

    def _remove(self, index: int) -> None:
        del self.setups.setups[index]
        if self.setups.favourite is not None:
            if self.setups.favourite == index:
                self.setups.favourite = None
            elif self.setups.favourite > index:
                self.setups.favourite -= 1
        if not self.setups.setups:
            self.setups.setups.append(Setup())
        self.changed()

    def _favourite(self, index: int) -> None:
        self.setups.favourite = None if self.setups.favourite == index else index
        self.changed()

    def _pick(self, setup: Setup, slot: int) -> None:
        if self._candidates is None:
            self._candidates = self.candidates()
        current = setup.items[slot] if slot < len(setup.items) else None
        others = [s for i, s in enumerate(setup.items) if i != slot]
        picker = ItemPicker(self.ctx, self.icons, self.title, self._candidates, current, others, self)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        if picker.choice is None:
            if current is not None:
                del setup.items[slot]
        elif current is None:
            setup.items.append(picker.choice)
        else:
            setup.items[slot] = picker.choice
        setup.name = ""  # changed by hand: no longer the suggestion
        self.changed()

    def _clear(self, setup: Setup, slot: int) -> None:
        if slot < len(setup.items):
            del setup.items[slot]
            setup.name = ""
            self.changed()

    def _slot_widget(self, setup: Setup, slots: int) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for index in range(max(slots, len(setup.items) + (1 if len(setup.items) < slots else 0))):
            button = SlotButton(lambda _=False, i=index: self._pick(setup, i), lambda i=index: self._clear(setup, i))
            if index < len(setup.items):
                slot = setup.items[index]
                item = self.ctx.data.items.get(slot.item) or {}
                button.setIcon(self.icons.icon(item.get("icon"), SLOT_SIZE - 6))
                button.boosted = slot.boosted
                # only the effects that reach this building: the regular one (its targets) and / or the heroic one
                target = self.target()
                lines = effect_lines(self.ctx, item_buffs(item, slot.boosted)) if target in item["effect"]["targets"] else []
                heroic = item.get("heroicEffect") or {}
                if heroic.get("buffs") and target in heroic.get("targets", []):
                    lines.append("★ " + self.ctx.t("boost.heroic") + ": " + "; ".join(effect_lines(self.ctx, heroic["buffs"])))
                tip = [f"<b>{self.ctx.i18n.loca(item)}</b>" + (" ★ " + self.ctx.t("boost.boosted") if slot.boosted else ""), *lines]
                rarity = QColor(theme.RARITY_COLORS.get(item.get("rarity") or "", theme.BG_ROW)).darker(115).name()
                if index >= slots:
                    tip.append(f"<span style='color:{theme.RED}'>{self.ctx.t('sandbox.overSlots', n=slots)}</span>")
                    button.set_state(theme.RED, rarity)
                else:
                    button.set_state(theme.GOLD_SOFT, rarity)
                tip.append(f"<i>{self.ctx.t('sandbox.slotTip')}</i>")
                button.setToolTip("<br>".join(tip))
            else:
                button.setText("+")
                button.setToolTip(self.ctx.t("sandbox.emptySlot"))
                button.set_state(theme.BG_HOVER, theme.BG_SECTION)
            row.addWidget(button)
        row.addStretch(1)
        return holder

    def refresh(self) -> None:
        clear_layout(self.grid)
        engine = self.sandbox.engine()
        self.patron = self.choose_patron(engine)
        if self.setups.patron == AUTO and self.patron_combo.count():
            name = self.patron_text(self.patron) if self.patron else self.ctx.t("islandEffects.noPatron")
            self.patron_combo.setItemText(0, self.ctx.t("sandbox.patronAutoIs", patron=name))
        slots = self.sandbox.state.slots(self.region, self.ctx.plan)
        results = [self.evaluate(setup, slots) for setup in self.setups.setups]
        best: dict[str, float] = {}
        values = [self.keys(r) for r in results if r is not None]
        for key in values[0] if values else {}:
            numbers = [v[key][0] for v in values if key in v]
            higher = values[0][key][1]
            if numbers and max(numbers) - min(numbers) > 1e-6:
                best[key] = max(numbers) if higher else min(numbers)
        for column, title in enumerate(["", self.ctx.t("game.items"), *self.columns(), ""]):
            self.grid.addWidget(label(title, "dim"), 0, column, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        last = len(self.columns()) + 2
        for row, (setup, result) in enumerate(zip(self.setups.setups, results, strict=True), start=1):
            star = QToolButton()
            favourite = self.setups.favourite == row - 1
            star.setText("★" if favourite else "☆")
            star.setStyleSheet(f"QToolButton {{ border: none; font-size: 18pt; color: {theme.GOLD if favourite else theme.FG_DIM}; }}")
            star.setToolTip(self.ctx.t("sandbox.favourite"))
            star.setCursor(Qt.CursorShape.PointingHandCursor)
            star.clicked.connect(lambda _=False, i=row - 1: self._favourite(i))
            self.grid.addWidget(star, row, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(self._slot_widget(setup, slots), row, 1, Qt.AlignmentFlag.AlignTop)
            if result is not None:
                for column, cell in enumerate(self.cells(setup, slots, result, best), start=2):
                    self.grid.addWidget(cell, row, column, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            actions = QHBoxLayout()
            for text, tip, callback, enabled in (
                ("⧉", "sandbox.duplicate", self._duplicate, True),
                ("✕", "sandbox.remove", self._remove, len(self.setups.setups) > 1),
            ):
                button = QToolButton()
                button.setText(text)
                button.setToolTip(self.ctx.t(tip))
                button.setEnabled(enabled)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _=False, i=row - 1, c=callback: c(i))
                actions.addWidget(button)
            holder = QWidget()
            holder.setLayout(actions)
            self.grid.addWidget(holder, row, last, Qt.AlignmentFlag.AlignTop)
        self.grid.setColumnStretch(last - 1, 1)
        # every setup row as high as the tallest one, so the item slots sit at the same distance in every row
        rows = range(1, len(self.setups.setups) + 1)
        height = max((self._row_height(row) for row in rows), default=0)
        for row in rows:
            self.grid.setRowMinimumHeight(row, height)

    def _row_height(self, row: int) -> int:
        heights = []
        for column in range(self.grid.columnCount()):
            item = self.grid.itemAtPosition(row, column)
            widget = item.widget() if item is not None else None
            if widget is not None:
                heights.append(widget.sizeHint().height())
        return max(heights, default=0)

    def value_label(self, html: str, key: str | None, value: float, best: dict[str, float], tip: str = "") -> QLabel:
        lbl = label(html)
        lbl.setToolTip(tip)
        if key in best and abs(value - best[key]) < 1e-6:
            lbl.setStyleSheet(f"color: {theme.GOLD}; font-weight: bold;")
        return lbl

    def attribute_icon(self, attribute: str, size: int = 18) -> str:
        entry = self.ctx.data.need_attributes.get(attribute) or {}
        return icon_html(self.ctx.data.icon_path(entry.get("icon")), size)

    def attribute_name(self, attribute: str) -> str:
        entry = self.ctx.data.need_attributes.get(attribute)
        return self.ctx.i18n.loca(entry) if entry else attribute


class FactoryCard(SetupCard):
    def __init__(self, page: SandboxPage, factory: Factory, region: str):
        self.factory = factory
        level = factory.raw.get("populationLevel")
        subtitle = page.ctx.name(level) if level else ""
        super().__init__(page, page.sandbox.state.factory(factory.guid), region, page.ctx.name(factory.guid), factory.guid, subtitle)
        # suggestions of older rules are made anew (all rows); for another slot count only the suggested rows
        if self.setups.suggested != SUGGESTION_VERSION:
            self._suggest(save=False, clean=True)
        elif self.setups.suggested_slots != self.sandbox.state.slots(self.region, self.ctx.plan):
            self._suggest(save=False, clean=False)

    def count_label(self) -> str:
        return self.ctx.t("game.buildings")

    def target(self) -> int:
        return self.factory.guid

    def relevant_patrons(self) -> list[int]:
        return patrons_for(self.ctx.data, self.factory.guid, productivity=True)

    def patron_text(self, guid: int) -> str:
        """The patron with the sandbox's devotion and the productivity it adds to the building at that devotion."""
        devotion = self.sandbox.state.devotion.get(guid, 0.0)
        bonus = patron_productivity(self.ctx.data, guid, self.factory.guid, devotion)
        return f"{self.ctx.name(guid)} ({fmt(devotion, 0)}) · {fmt(bonus, 0, sign=True)} %"

    def add_head_buttons(self) -> None:
        suggest = QPushButton(self.ctx.t("sandbox.suggest"))
        suggest.setToolTip(self.ctx.t("sandbox.suggestTip"))
        suggest.setCursor(Qt.CursorShape.PointingHandCursor)
        suggest.clicked.connect(lambda: self._suggest(save=True, clean=True))
        self.head.addWidget(suggest)

    def _suggest(self, save: bool, clean: bool) -> None:
        """Make the suggested setups anew. ``clean``: the card gets an empty row and the suggestions only (a starred
        setup of your own stays); else only the suggested rows are replaced and your own rows stay."""
        state = self.sandbox.state
        engine = self.sandbox.engine()
        slots = state.slots(self.region, self.ctx.plan)
        self.patron = self.choose_patron(engine)
        base = state.settings(engine, self.factory, Setup(), slots)
        new = [Setup(items, name) for name, items in suggest_setups(engine, self.island(), self.factory, base, slots)]
        favourite = self.setups.setups[self.setups.favourite] if self.setups.favourite is not None else None
        if clean:
            own = [favourite] if favourite is not None and not favourite.name and favourite.items else []
            self.setups.setups = [Setup(), *new, *own]
        else:
            kept = [s for s in self.setups.setups if s.name not in SUGGESTIONS] or [Setup()]
            self.setups.setups = kept + new
        if favourite is not None and favourite.name:
            # a starred suggestion: the new suggestion of the same kind
            favourite = next((s for s in new if s.name == favourite.name), None)
        self.setups.favourite = next((i for i, s in enumerate(self.setups.setups) if s is favourite), None)
        self.setups.suggested = SUGGESTION_VERSION
        self.setups.suggested_slots = slots
        if save:
            self.changed()
        else:
            self.sandbox.save_later()

    def build_options(self) -> None:
        ctx = self.ctx
        raw = self.factory.raw
        engine = self.sandbox.engine()
        state = self.sandbox.state
        boxes: list[tuple[QCheckBox, Callable[[bool], None]]] = []
        if raw.get("aqueduct"):
            box = QCheckBox(ctx.t("boost.aqueduct"))
            box.setChecked(self.setups.aqueduct)
            box.setToolTip("\n".join(effect_lines(ctx, raw["aqueduct"]["buffs"])))
            boxes.append((box, lambda on: setattr(self.setups, "aqueduct", on)))
        silo = engine.silo_for(self.factory)
        if silo:
            box = QCheckBox(ctx.t("boost.silo", module=ctx.i18n.loca(silo)))
            box.setIcon(self.icons.icon(silo.get("icon"), 22))
            tip = effect_lines(ctx, silo["functionalBuffs"])
            inputs = ", ".join(
                f"{fmt(i['amount'] * 60.0 / silo['cycleTime'], 2)} t/min {ctx.name(i['product'])}" for i in silo.get("inputs") or []
            )
            if inputs:
                tip.append(ctx.t("sandbox.moduleInput", inputs=inputs))
            locker = wonder_unlocks(ctx.data).get(silo["guid"])
            if not state.unlocked(silo["guid"]):
                box.setEnabled(False)
                tip.append(ctx.t("sandbox.lockedByWonder", patron=ctx.name(locker)))
            elif locker:
                tip.append(ctx.t("sandbox.unlockedByWonder", patron=ctx.name(locker)))
            box.setChecked(self.setups.silo and box.isEnabled())
            box.setToolTip("\n".join(tip))
            boxes.append((box, lambda on: setattr(self.setups, "silo", on)))
        available = engine.available_area_boosts(self.island())
        for guid, area in ctx.data.area_boosts.items():
            if self.factory.guid not in area["effect"]["targets"] or (guid not in available and guid not in self.setups.effects):
                continue
            holders = ", ".join(dict.fromkeys(ctx.name(h) for h in area["holders"][:3]))
            box = QCheckBox(ctx.t("boost.inRange", building=holders, effect="; ".join(effect_lines(ctx, area["effect"]["buffs"]))))
            box.setChecked(guid in self.setups.effects)
            box.setEnabled(guid in available)
            if area["holders"]:
                box.setIcon(self.icons.icon(area["holders"][0], 22))
            box.setToolTip(ctx.t("boost.inRangeTip", source=ctx.i18n.loca(ctx.data.buffs.get(area["grantedBy"]))))
            boxes.append((box, lambda on, g=guid: self._toggle(self.setups.effects, g, on)))
        for guid, boost in ctx.data.building_boosts.items():
            if self.factory.guid not in boost["effect"]["targets"]:
                continue
            emitter = boost["emitters"][0]
            box = QCheckBox(
                ctx.t("boost.inRange", building=ctx.name(emitter), effect="; ".join(effect_lines(ctx, boost["effect"]["buffs"])))
            )
            box.setIcon(self.icons.icon(emitter, 22))
            box.setChecked(guid in self.setups.building_effects)
            boxes.append((box, lambda on, g=guid: self._toggle(self.setups.building_effects, g, on)))
        for box, setter in boxes:
            box.toggled.connect(lambda on, s=setter: (s(on), self.changed()))
            self.options.addWidget(box)

    @staticmethod
    def _toggle(values: list[int], guid: int, on: bool) -> None:
        if on and guid not in values:
            values.append(guid)
        elif not on and guid in values:
            values.remove(guid)

    def columns(self) -> list[str]:
        t = self.ctx.t
        return [
            t("game.productivity"),
            t("sandbox.output"),
            t("game.workforce"),
            t("game.maintenance"),
            t("sandbox.inputs"),
            t("game.attributes"),
        ]

    def choose_patron(self, engine: Engine) -> int | None:
        return self.sandbox.state.factory_patron(engine, self.factory, self.region)

    def evaluate(self, setup: Setup, slots: int) -> FactoryResult:
        engine = self.sandbox.engine()
        settings = self.sandbox.state.settings(engine, self.factory, setup, slots)
        return evaluate_factory(engine, self.island(), self.factory, settings, self.setups.count)

    def keys(self, result: FactoryResult) -> dict[str, tuple[float, bool]]:
        return {
            "productivity": (result.productivity, True),
            "output": (result.output, True),
            "workforce": (result.workforce_amount, False),
            "money": (result.money, False),
        }

    def productivity_tip(self, result: FactoryResult) -> str:
        """Base productivity, every productivity buff, their sum and the total."""
        ctx = self.ctx
        parts = productivity_breakdown(ctx.data, self.factory, result.boost)
        rows: list[tuple[str, str]] = [(ctx.t("sandbox.baseProductivity"), f"{fmt(parts.base, 0)} %")]
        rows += [(source_name(ctx, p), f"{fmt(p.value, 1, sign=True)} %") for p in parts.base_parts]
        base_total = parts.base + sum(p.value for p in parts.base_parts) - 100.0
        html = [f"<b>{ctx.t('game.productivity')}</b>", _table(rows)]
        if parts.parts:
            buffs = [(source_name(ctx, p), f"{fmt(p.value, 1, sign=True)} %") for p in parts.parts]
            buffs.append((ctx.t("sandbox.productivitySum"), f"{fmt(sum(p.value for p in parts.parts), 1, sign=True)} %"))
            html.append(_table(buffs, bold_last=True))
        if parts.factors:
            html.append(_table([(source_name(ctx, p), f"×{fmt(p.value, 2)}") for p in parts.factors]))
        additive = sum(p.value for p in parts.parts)
        formula = f"{fmt(100 + base_total, 0)} % × {fmt(100 + additive, 1)} %" if parts.base_parts and parts.parts else ""
        html.append(_table([(ctx.t("sandbox.productivityTotal") + (f" ({formula})" if formula else ""), f"{fmt(parts.total, 1)} %")], True))
        html.append(ctx.t("sandbox.cycleTip", cycle=fmt(result.cycle, 1), base=fmt(self.factory.cycle_time, 0)))
        return "<br>".join(html)

    def attributes_cell(self, setup: Setup, slots: int) -> QLabel:
        """The attributes of the building and those it gives to its radius, the sources in the tooltip."""
        ctx = self.ctx
        engine = self.sandbox.engine()
        settings = self.sandbox.state.settings(engine, self.factory, setup, slots)
        # the splendour of the island's monuments reaches every building alike and would only hide what the items change
        parts = [p for p in factory_attributes(engine, self.island(), self.factory, settings) if p.part.source != "wonder"]
        lines: list[str] = []
        tips: list[str] = []
        for radius in (False, True):
            group: dict[str, list[AttributePart]] = {}
            for part in parts:
                if part.radius == radius:
                    group.setdefault(part.attribute, []).append(part)
            totals = {a: sum(p.part.value for p in ps) for a, ps in group.items()}
            shown = [a for a, v in totals.items() if abs(v) > 1e-6]
            if not shown:
                continue
            title = ctx.t("sandbox.attributesRadius") if radius else ctx.t("sandbox.attributesOwn")
            values = " ".join(f"{self.attribute_icon(a)} {fmt(totals[a], 1, sign=True)}" for a in shown)
            lines.append((f"<span style='color:{theme.FG_DIM}'>{title}</span> " if radius else "") + values)
            tips.append(f"<b>{title}</b>")
            for attribute in shown:
                rows = [(source_name(ctx, p.part), fmt(p.part.value, 1, sign=True)) for p in group[attribute]]
                rows.append(
                    (f"{self.attribute_icon(attribute, 16)} {self.attribute_name(attribute)}", fmt(totals[attribute], 1, sign=True))
                )
                tips.append(_table(rows, bold_last=True))
        cell = label("<br>".join(lines) or "–", None if lines else "dim")
        cell.setToolTip("<br>".join(tips + [f"<i>{ctx.t('sandbox.attributesTipFactory')}</i>"]) if tips else "")
        return cell

    def cells(self, setup: Setup, slots: int, result: FactoryResult, best: dict[str, float]) -> list[QWidget]:
        ctx = self.ctx
        data = ctx.data
        prod_icon = icon_html(data.ui_icon("productivityWhite") or data.ui_icon("productivity"), 16)
        time_icon = icon_html(data.ui_icon("timeWhite"), 16) or "⌛"
        productivity = self.value_label(
            f"{prod_icon} {fmt(result.productivity, 0)} %<br>{time_icon} {fmt(result.cycle, 1)} s",
            "productivity",
            result.productivity,
            best,
            self.productivity_tip(result),
        )
        lines = [f"{icon_html(data.icon_of(self.factory.output), 18)} {fmt(result.output, 2)}"]
        lines += [f"+ {icon_html(data.icon_of(p), 18)} {fmt(v, 2)}" for p, v in result.extra.items()]
        extra_lines = effect_lines(ctx, [a.buff for a in result.boost.applied], keys={"additionalOutputs"})
        output_tip = "<br>".join([*extra_lines, ctx.t("sandbox.tilesTip", tiles=fmt(result.tiles, 0))])
        output = self.value_label("<br>".join(lines), "output", result.output, best, output_tip)
        cells: list[QWidget] = [productivity, output]
        if result.workforce is not None:
            percent = (result.workforce_amount / result.workforce_base - 1.0) * 100.0 if result.workforce_base else 0.0
            text = f"{icon_html(data.icon_of(result.workforce), 18)} {fmt(result.workforce_amount, 1)}"
            if abs(percent) > 0.05:
                text += f" ({fmt(percent, 0, sign=True)} %)"
            tip = ctx.t(
                "sandbox.workforceTip",
                amount=fmt(result.workforce_amount, 1),
                base=fmt(result.workforce_base, 1),
                workforce=ctx.name(result.workforce),
                perTon=fmt(result.workforce_per_ton, 2),
            )
            cells.append(self.value_label(text, "workforce", result.workforce_amount, best, tip))
        else:
            cells.append(label("–", "dim"))
        percent = (result.money / result.money_base - 1.0) * 100.0 if result.money_base else 0.0
        text = f"{icon_html(data.icon_of(MONEY), 18)} {fmt(result.money, 0)}"
        if abs(percent) > 0.05:
            text += f" ({fmt(percent, 0, sign=True)} %)"
        cells.append(self.value_label(text, "money", result.money, best, ctx.t("sandbox.maintenanceTip", base=fmt(result.money_base, 0))))
        # one line, however many inputs (fuel, a module's grain): the rows keep their height
        inputs = label(
            "&nbsp;&nbsp;".join(f"{icon_html(data.icon_of(p), 18)}&nbsp;{fmt(v, 2)}" for p, v in result.inputs) or "–",
            None if result.inputs else "dim",
        )
        input_lines = effect_lines(ctx, [a.buff for a in result.boost.applied], keys={"replaceInputs", "inputAmount", "fuelDuration"})
        inputs.setToolTip("<br>".join(input_lines))
        cells.append(inputs)
        cells.append(self.attributes_cell(setup, slots))
        return cells


class ResidenceCard(SetupCard):
    def __init__(self, page: SandboxPage, level: int, region: str):
        self.level = level
        self.residence = page.ctx.data.residence_by_level[level]
        super().__init__(
            page, page.sandbox.state.residence(level), region, page.ctx.name(level), level, page.ctx.name(self.residence["guid"])
        )

    def count_label(self) -> str:
        return self.ctx.t("game.residences")

    def target(self) -> int:
        return self.residence["guid"]

    def candidates(self) -> list[Candidate]:
        """Only items that change something for this tier (no theatre bonus for a tier without theatres)."""
        data = self.ctx.data
        result = []
        for candidate in candidates_for(self.ctx, self.target()):
            item = candidate.item
            buffs = []
            if self.target() in item["effect"]["targets"]:
                buffs += item["effect"]["buffs"] + ((item.get("boost") or {}).get("buffs") or [])
            heroic = item.get("heroicEffect") or {}
            if self.target() in heroic.get("targets", []):
                buffs += heroic.get("buffs") or []
            if residence_relevant(data, buffs, self.residence):
                result.append(candidate)
        return result

    def build_options(self) -> None:
        """Needs and buildings in range: a button each (dialogs), the buildings in range as chips next to it, then the
        city status."""
        ctx = self.ctx
        total = len(self.residence["needs"])
        needs = QPushButton(ctx.t("sandbox.needs", n=total - len(self.setups.disabled_needs), total=total))
        needs.setToolTip(ctx.t("sandbox.needsTip"))
        needs.setCursor(Qt.CursorShape.PointingHandCursor)
        needs.clicked.connect(self._edit_needs)
        self.options.addWidget(needs)
        groups = self._area_groups()
        if groups:
            active = [g for g in groups if g.active(self.setups.effects, self.setups.public_buildings)]
            button = QPushButton(ctx.t("sandbox.areaEffects", n=len(active)))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(ctx.t("calc.areaEffectsTip"))
            button.clicked.connect(lambda: self._edit_area(groups))
            self.options.addWidget(button)
            # the buildings in range right next to it
            for group in active:
                self.options.addWidget(area_chip(ctx, group))
        self._city_status_chip()

    def _city_status_chip(self) -> None:
        """The chosen city status and what it does to every residence of the tier (bar of the residences tab)."""
        ctx = self.ctx
        engine = self.sandbox.engine()
        status = engine.chosen_city_status(self.region) if isinstance(engine, SandboxEngine) else None
        if status is None:
            return
        values = city_status_attributes(engine, status, self.level)
        text = " ".join(f"{self.attribute_icon(a)}&nbsp;{fmt(v, 1, sign=True)}" for a, v in values.items() if v) or "–"
        chip = label(f"{icon_html(ctx.data.icon_path(status.get('icon')), 18)} {ctx.i18n.loca(status)}: {text}")
        chip.setTextFormat(Qt.TextFormat.RichText)
        chip.setStyleSheet(CHIP_STYLE)
        chip.setToolTip(ctx.t("sandbox.cityStatusChipTip", houses=fmt(self.setups.count, 0)))
        self.options.addWidget(chip)

    def _rebuild_options(self) -> None:
        clear_layout(self.options)
        self.build_options()

    def _edit_needs(self) -> None:
        dialog = NeedsPickDialog(self.ctx, self.icons, self.title, self.residence, set(self.setups.disabled_needs), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.setups.disabled_needs = dialog.disabled()
            self._rebuild_options()
            self.changed()

    def _area_groups(self) -> list[AreaGroup]:
        """What reaches this tier: buildings of the region, effects granted by research, festivals and deities, and
        public buildings the tier has no need for (items are placed in the cards)."""
        available = self.sandbox.engine().available_residence_effects(self.island())
        return area_groups(self.ctx, self.residence, self.region, available, set(self.setups.effects), public=True)

    def _edit_area(self, groups: list[AreaGroup]) -> None:
        dialog = AreaEffectsDialog(self.ctx, self.icons, self.title, groups, self.setups.effects, self.setups.public_buildings, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.setups.effects, self.setups.public_buildings = dialog.chosen()
            self._rebuild_options()
            self.changed()

    def columns(self) -> list[str]:
        t = self.ctx.t
        return [
            t("game.residents"),
            t("game.workforce"),
            t("game.income"),
            t("game.attributes"),
            t("game.consumption"),
            t("sandbox.furtherEffects"),
        ]

    def choose_patron(self, engine: Engine) -> int | None:
        return self.sandbox.state.residence_patron(engine, self.level, self.region)

    def evaluate(self, setup: Setup, slots: int) -> ResidenceResult | None:
        engine = self.sandbox.engine()
        trial = residence_trial(
            self.island(), self.level, setup.items[:slots], self.setups.effects, self.setups.count, self.setups.disabled_needs
        )
        level = next((lvl for lvl in engine.solve_island(trial).levels if lvl.level == self.level), None)
        if level is None:
            return None
        strip_building_residents(engine, level)  # only what the residences themselves hold
        parts = residence_breakdown(engine, trial, level)
        services = [
            s for s in public_buildings_for(self.ctx.data, self.residence, self.region) if s["guid"] in self.setups.public_buildings
        ]
        for key, extra in add_public_buildings(engine, level, services).items():
            parts.setdefault(key, []).extend(extra)
        return ResidenceResult(level, parts)

    @staticmethod
    def _consumption(result: LevelResult) -> float:
        return sum(amount for _, amount in result.needs)

    def keys(self, result: ResidenceResult) -> dict[str, tuple[float, bool]]:
        level = result.level
        return {
            "residents": (level.residents, True),
            "workforce": (level.workforce_supply, True),
            "income": (level.attributes.get("Money", 0.0), True),
            "consumption": (self._consumption(level), False),
        }

    def item_effects(self, setup: Setup, slots: int) -> list[str]:
        """Effects of the setup's items the number columns do not show (additional needs, workforce types, ...)."""
        keys = all_effect_keys(self.ctx) - RESIDENCE_NUMBERS - PRODUCTION_KEYS
        lines: list[str] = []
        for slot in setup.items[:slots]:
            item = self.ctx.data.items.get(slot.item)
            own = effect_lines(self.ctx, item_buffs(item, slot.boosted), keys=keys) if item else []
            if item and own:
                lines.append(f"<b>{self.ctx.i18n.loca(item)}</b>: " + "; ".join(own))
        return lines

    def _parts_tip(self, title: str, parts: list[Part], decimals: int = 0) -> str:
        """Every source of a value and the total (all residences of the card)."""
        rows = [(source_name(self.ctx, p), fmt(p.value, decimals, sign=True)) for p in sorted(parts, key=lambda p: -abs(p.value))]
        rows.append((title, fmt(sum(p.value for p in parts), decimals)))
        return _table(rows, bold_last=True) + f"<i>{self.ctx.t('sandbox.residenceTipFooter', houses=fmt(self.setups.count, 0))}</i>"

    def cells(self, setup: Setup, slots: int, result: ResidenceResult, best: dict[str, float]) -> list[QWidget]:
        ctx = self.ctx
        data = ctx.data
        level, parts = result.level, result.parts
        houses = max(1, level.houses)
        per_house = (level.residents - level.building_residents) / houses
        residents = self.value_label(
            f"{self.attribute_icon('Population')} {fmt(level.residents, 0)}<br>" + ctx.t("sandbox.perHouse", value=fmt(per_house, 2)),
            "residents",
            level.residents,
            best,
            self._parts_tip(ctx.t("game.residents"), parts.get("residents", [])),
        )
        lines = []
        if level.workforce is not None:
            text = f"{icon_html(data.icon_of(level.workforce), 18)} {fmt(level.workforce_supply, 0)}"
            if abs(level.workforce_bonus) > 0.05:
                text += f" ({fmt(level.workforce_bonus, 0, sign=True)} %)"
            lines.append(text)
        for workforce, share in level.additional_workforces.items():
            lines.append(f"+ {icon_html(data.icon_of(workforce), 18)} {fmt(share * 100, 0)} %")
        workforce_tip = self._parts_tip(
            ctx.name(level.workforce) if level.workforce else ctx.t("game.workforce"), parts.get("workforce", [])
        )
        if level.additional_workforces:
            workforce_tip += "<br>" + ctx.t("sandbox.additionalWorkforceTip")
        workforce = self.value_label("<br>".join(lines) or "–", "workforce", level.workforce_supply, best, workforce_tip)
        money = level.attributes.get("Money", 0.0)
        income = self.value_label(
            f"{icon_html(data.icon_of(MONEY), 18)} {fmt(money, 0)}",
            "income",
            money,
            best,
            self._parts_tip(ctx.t("game.income"), parts.get("Money", [])),
        )
        # the attributes in one line, each with the sources of its value
        attributes = QWidget()
        attributes.setObjectName("chips")
        attributes.setStyleSheet("QWidget#chips { background: transparent; }")
        row = QHBoxLayout(attributes)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)  # the chips side by side at their full width
        for attribute in ATTRIBUTES:
            value = level.attributes.get(attribute)
            if not value:
                continue
            cell = label(f"{self.attribute_icon(attribute)}&nbsp;{fmt(value, 0, sign=True)}")
            cell.setStyleSheet(CHIP_STYLE)
            cell.ensurePolished()  # the grid measures it with the chip's padding and border
            cell.setToolTip(self._parts_tip(self.attribute_name(attribute), parts.get(attribute, [])))
            row.addWidget(cell)
        if not row.count():
            row.addWidget(label("–", "dim"))
        row.addStretch(1)
        total = self._consumption(level)
        need_lines = [
            f"{icon_html(data.icon_of((data.needs.get(n) or {}).get('product')), 16)} {ctx.name(n)}: {fmt(a, 2)}" for n, a in level.needs
        ]
        consumption = self.value_label(f"{fmt(total, 2)} t/min", "consumption", total, best, "<br>".join(need_lines))
        effects = label("<br>".join(self.item_effects(setup, slots)), wrap=True)
        effects.setMinimumWidth(140)
        return [residents, workforce, income, attributes, consumption, effects]


@dataclass
class ResidenceResult:
    level: LevelResult
    parts: dict[str, list[Part]]  # residence_breakdown


# ---------------------------------------------------------------------- pages


class SandboxPage(QWidget):
    """Navigation tree on the left, the cards of the selection on the right."""

    def __init__(self, sandbox: ProductionSandbox):
        super().__init__()
        self.sandbox = sandbox
        self.ctx = sandbox.ctx
        self.icons = sandbox.icons
        self.cards: list[SetupCard] = []
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        self.search = QLineEdit()
        self.search.textChanged.connect(self._filter)
        ll.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(24, 24))
        self.tree.currentItemChanged.connect(lambda *_: self.show_selection())
        ll.addWidget(self.tree, 1)
        splitter.addWidget(left)
        self.cards_area = QScrollArea()
        self.cards_area.setWidgetResizable(True)
        self.holder = QWidget()
        self.cards_layout = QVBoxLayout(self.holder)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_area.setWidget(self.holder)
        splitter.addWidget(self.cards_area)
        splitter.setStretchFactor(1, 1)
        remember_splitter(self.ctx, splitter, f"splitter_sandbox_{type(self).__name__}", [280, 1100])

    def region(self) -> str | None:
        item = self.tree.currentItem()
        while item is not None and item.parent() is not None:
            item = item.parent()
        return item.data(0, Qt.ItemDataRole.UserRole + 1) if item is not None else None

    def fill(self) -> None:
        pass

    def cards_for(self, item: QTreeWidgetItem) -> list[SetupCard]:
        return []

    def _items(self) -> list[QTreeWidgetItem]:
        result: list[QTreeWidgetItem] = []

        def walk(item: QTreeWidgetItem | None) -> None:
            if item is None:
                return
            result.append(item)
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return result

    def _filter(self, text: str) -> None:
        """Leaves matching the text stay visible with their parents."""
        text = text.lower()
        items = self._items()
        visible: set[int] = set()
        for item in items:
            if not text or (item.childCount() == 0 and text in item.text(0).lower()):
                node: QTreeWidgetItem | None = item
                while node is not None:
                    visible.add(id(node))
                    if text:
                        node.setExpanded(True)
                    node = node.parent()
        for item in items:
            item.setHidden(id(item) not in visible)

    def show_selection(self, keep_scroll: bool = False) -> None:
        scroll = self.cards_area.verticalScrollBar().value()
        clear_layout(self.cards_layout)
        self.cards = []
        item = self.tree.currentItem()
        self.sandbox.bar.set_region(self.region())
        if item is None:
            return
        self.cards = self.cards_for(item)
        if not self.cards:
            self.cards_layout.addWidget(label(self.ctx.t("sandbox.selectHint"), "dim"))
        for card in self.cards:
            card.refresh()
            self.cards_layout.addWidget(card)
        self.cards_layout.addStretch(1)
        self.sandbox.save_pending()
        if keep_scroll:
            run_later(lambda: self.cards_area.verticalScrollBar().setValue(scroll))
        else:
            self.cards_area.verticalScrollBar().setValue(0)

    def refresh(self) -> None:
        """Rebuild the cards (slots or effects changed)."""
        self.show_selection(keep_scroll=True)


class FactoryPage(SandboxPage):
    def __init__(self, sandbox: ProductionSandbox):
        super().__init__(sandbox)
        self.fill()

    def fill(self) -> None:
        ctx = self.ctx
        self.search.setPlaceholderText(ctx.t("sandbox.search"))
        self.tree.blockSignals(True)
        self.tree.clear()
        first: QTreeWidgetItem | None = None
        for region in ctx.data.regions.values():
            region_id = region.get("id")
            if not region_id or not ctx.data.levels_for_region(region_id):
                continue
            top = QTreeWidgetItem([ctx.i18n.loca(region)])
            top.setIcon(0, self.icons.icon(region.get("icon"), 24))
            top.setData(0, Qt.ItemDataRole.UserRole + 1, region_id)
            self.tree.addTopLevelItem(top)
            for group in production_groups(ctx.data, region_id):
                tier = QTreeWidgetItem([ctx.name(group.level) if group.level else ctx.t("sandbox.otherTier")])
                tier.setIcon(0, self.icons.icon(group.level, 24))
                top.addChild(tier)
                for chain in sorted(group.chains, key=lambda c: ctx.name(c.product)):
                    node = QTreeWidgetItem([ctx.name(chain.product)])
                    node.setIcon(0, self.icons.icon(chain.product, 24))
                    node.setData(0, Qt.ItemDataRole.UserRole, [f.guid for f in chain.factories])
                    tier.addChild(node)
                    for factory in chain.factories:
                        leaf = QTreeWidgetItem([ctx.name(factory.guid)])
                        leaf.setIcon(0, self.icons.icon(factory.guid, 24))
                        leaf.setData(0, Qt.ItemDataRole.UserRole, [factory.guid])
                        node.addChild(leaf)
                        if first is None:
                            first = node
            top.setExpanded(region_id == "Roman")
        self.tree.blockSignals(False)
        if first is not None:
            tier = first.parent()
            if tier is not None:
                tier.setExpanded(True)
            self.tree.setCurrentItem(first)

    def cards_for(self, item: QTreeWidgetItem) -> list[SetupCard]:
        region = self.region()
        if region is None:
            return []
        guids = item.data(0, Qt.ItemDataRole.UserRole)
        if guids is None and item.parent() is not None:  # a tier: all its buildings
            guids = []
            for i in range(item.childCount()):
                child = item.child(i)
                chain = child.data(0, Qt.ItemDataRole.UserRole) if child is not None else None
                guids.extend(g for g in chain or [] if g not in guids)
        return [FactoryCard(self, self.ctx.data.factories[g], region) for g in guids or [] if g in self.ctx.data.factories]


class ResidencePage(SandboxPage):
    def __init__(self, sandbox: ProductionSandbox):
        super().__init__(sandbox)
        self.fill()

    def fill(self) -> None:
        ctx = self.ctx
        self.search.setPlaceholderText(ctx.t("sandbox.searchResidences"))
        self.tree.blockSignals(True)
        self.tree.clear()
        first: QTreeWidgetItem | None = None
        for region in ctx.data.regions.values():
            region_id = region.get("id")
            levels = ctx.data.levels_for_region(region_id) if region_id else []
            if not levels:
                continue
            top = QTreeWidgetItem([ctx.i18n.loca(region)])
            top.setIcon(0, self.icons.icon(region.get("icon"), 24))
            top.setData(0, Qt.ItemDataRole.UserRole + 1, region_id)
            top.setData(0, Qt.ItemDataRole.UserRole, [lvl["guid"] for lvl in levels if lvl["guid"] in ctx.data.residence_by_level])
            self.tree.addTopLevelItem(top)
            for level in levels:
                if level["guid"] not in ctx.data.residence_by_level:
                    continue
                leaf = QTreeWidgetItem([ctx.name(level["guid"])])
                leaf.setIcon(0, self.icons.icon(level["guid"], 24))
                leaf.setData(0, Qt.ItemDataRole.UserRole, [level["guid"]])
                top.addChild(leaf)
                if first is None:
                    first = leaf
            top.setExpanded(True)
        self.tree.blockSignals(False)
        if first is not None:
            self.tree.setCurrentItem(first)

    def cards_for(self, item: QTreeWidgetItem) -> list[SetupCard]:
        region = self.region()
        if region is None:
            return []
        return [ResidenceCard(self, level, region) for level in item.data(0, Qt.ItemDataRole.UserRole) or []]


# ---------------------------------------------------------------------- religion


class ReligionDialog(QDialog):
    """Devotion per patron, the wonders built and the dominant patron - for the whole sandbox."""

    def __init__(self, ctx: AppContext, icons: Icons, state: SandboxState, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.state = state
        self.setWindowTitle(ctx.t("sandbox.religionTitle"))
        self.resize(1250, 680)
        layout = QVBoxLayout(self)
        layout.addWidget(label(ctx.t("sandbox.religionHint"), "dim", wrap=True))
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        for column, key in enumerate(("", "sandbox.devotion", "sandbox.wonder")):
            grid.addWidget(label(ctx.t(key) if key else "", "dim"), 0, column + 1)
        threshold = float(ctx.data.religion_balancing.get("wonderThreshold", 4000))
        self.rows: dict[int, tuple[QDoubleSpinBox, QCheckBox]] = {}
        self.names: dict[int, QPushButton] = {}
        self.dominant = QComboBox()
        self.dominant.setIconSize(QSize(22, 22))
        self.dominant.addItem(ctx.t("islandEffects.noPatron"), None)
        for row, patron in enumerate(sorted(ctx.data.patrons.values(), key=lambda p: p["order"]), start=1):
            guid = patron["guid"]
            icon = QLabel()
            icon.setPixmap(icons.pixmap(patron.get("icon"), 28))
            grid.addWidget(icon, row, 0)
            # click the name: its milestones on the right
            name = QPushButton(ctx.i18n.loca(patron))
            name.setFlat(True)
            name.setCheckable(True)
            name.setAutoExclusive(True)
            name.setCursor(Qt.CursorShape.PointingHandCursor)
            name.setStyleSheet(
                "QPushButton { text-align: left; padding: 2px 6px; }"
                f" QPushButton:checked {{ background: {theme.BURGUNDY}; border: 1px solid {theme.GOLD_SOFT}; }}"
            )
            name.clicked.connect(lambda _=False, g=guid: self._show(g))
            grid.addWidget(name, row, 1)
            devotion = QDoubleSpinBox()
            devotion.setRange(0, 1_000_000)
            devotion.setDecimals(0)
            devotion.setSingleStep(500)
            devotion.setValue(state.devotion.get(guid, 0.0))
            grid.addWidget(devotion, row, 2)
            wonder = QCheckBox(ctx.i18n.loca(patron.get("wonderName")) if patron.get("wonderName") else "")
            wonder.setChecked(guid in state.wonders)
            wonder.setToolTip(ctx.i18n.loca(patron.get("wonderDescription")) if patron.get("wonderDescription") else "")
            # reaching the threshold unlocks the wonder (it can still be switched off)
            devotion.valueChanged.connect(
                lambda v, w=wonder, d=devotion: w.setChecked(True) if v >= threshold > d.property("last") else None
            )
            devotion.setProperty("last", devotion.value())
            devotion.valueChanged.connect(lambda v, d=devotion: d.setProperty("last", v))
            devotion.valueChanged.connect(lambda _=0.0, g=guid: self._show(g))
            grid.addWidget(wonder, row, 3)
            self.rows[guid] = (devotion, wonder)
            self.names[guid] = name
            self.dominant.addItem(icons.icon(patron.get("icon"), 22), ctx.i18n.loca(patron), guid)
        left.addLayout(grid)
        dominant_row = QHBoxLayout()
        dominant_row.addWidget(label(ctx.t("sandbox.dominant")))
        self.dominant.setCurrentIndex(max(0, self.dominant.findData(state.plan.dominant_patron)))
        dominant_row.addWidget(self.dominant)
        dominant_row.addStretch(1)
        left.addLayout(dominant_row)
        left.addStretch(1)
        # the milestones of the chosen patron, as in the calculator's island effects
        self.overview = PatronOverview(ctx)
        overview_area = QScrollArea()
        overview_area.setWidgetResizable(True)
        overview_area.setWidget(self.overview)
        body.addWidget(overview_area, 1)
        layout.addWidget(label(ctx.t("sandbox.religionWonderHint", devotion=fmt(threshold, 0)), "dim", wrap=True))
        first = next((g for g in self.rows if state.devotion.get(g)), next(iter(self.rows), None))
        if first is not None:
            self._show(first)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _show(self, guid: int) -> None:
        self.names[guid].setChecked(True)
        self.overview.show_patron(self.ctx.data.patrons.get(guid), self.rows[guid][0].value())

    def apply(self) -> None:
        self.state.devotion = {g: d.value() for g, (d, _) in self.rows.items() if d.value() > 0}
        self.state.wonders = {g for g, (_, w) in self.rows.items() if w.isChecked()}
        self.state.plan.dominant_patron = self.dominant.currentData()


class CyclesDialog(QDialog):
    """Volcano eruption cycle (Latium) and the Nile seasons (Aegyptus) of the sandbox - the calculator's panels."""

    def __init__(self, ctx: AppContext, icons: Icons, state: SandboxState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.setWindowTitle(ctx.t("sandbox.cyclesTitle"))
        self.resize(900, 700)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        self.volcano = VolcanoPanel(ctx, icons, state.plan.volcano, show_lode=False)
        self.seasons = SeasonPanel(ctx, icons, state.plan.seasons)
        for panel, key in ((self.volcano, "settings.volcano"), (self.seasons, "settings.seasons")):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(panel)
            tabs.addTab(area, ctx.t(key))
        layout.addWidget(tabs, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self) -> None:
        self.state.plan.volcano = self.volcano.settings()
        self.state.plan.seasons = self.seasons.settings()


# ---------------------------------------------------------------------- settings bar


class SandboxBar(QWidget):
    """Where the items sit (Officium / villa and its prestige), plan effects, religion and island effects."""

    def __init__(self, sandbox: ProductionSandbox):
        super().__init__()
        self.sandbox = sandbox
        self.ctx = sandbox.ctx
        self.region: str | None = None
        state = sandbox.state
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.items_label = label("")
        layout.addWidget(self.items_label)
        self.building = QComboBox()
        self.building.setIconSize(QSize(22, 22))
        self.building.addItem("", False)
        self.building.addItem("", True)
        self.building.setCurrentIndex(1 if state.villa else 0)
        self.building.currentIndexChanged.connect(self._building_changed)
        layout.addWidget(self.building)
        self.prestige_label = label("")
        layout.addWidget(self.prestige_label)
        self.prestige = QDoubleSpinBox()
        self.prestige.setRange(0, 10_000_000)
        self.prestige.setDecimals(0)
        self.prestige.setSingleStep(250)
        self.prestige.setValue(state.prestige)
        self.prestige.valueChanged.connect(self._prestige_changed)
        layout.addWidget(self.prestige)
        self.slots = label("", "subtitle")
        layout.addWidget(self.slots)
        layout.addSpacing(16)
        self.use_plan = QCheckBox()
        self.use_plan.setChecked(state.use_plan)
        self.use_plan.toggled.connect(self._use_plan_changed)
        layout.addWidget(self.use_plan)
        layout.addWidget(research_button(self.ctx))
        self.religion = QPushButton()
        self.religion.setCursor(Qt.CursorShape.PointingHandCursor)
        self.religion.clicked.connect(self._edit_religion)
        layout.addWidget(self.religion)
        self.effects = QPushButton()
        self.effects.setCursor(Qt.CursorShape.PointingHandCursor)
        self.effects.clicked.connect(self._edit_island)
        layout.addWidget(self.effects)
        self.cycles = QPushButton()
        self.cycles.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cycles.clicked.connect(self._edit_cycles)
        layout.addWidget(self.cycles)
        # residences tab: the city status of the region (its attribute effects on every residence)
        self.status_label = label("")
        layout.addWidget(self.status_label)
        self.status = QComboBox()
        self.status.setIconSize(QSize(20, 20))
        self.status.currentIndexChanged.connect(self._status_changed)
        layout.addWidget(self.status)
        # Albion, Aegyptus: the romanization blends the status's regional, mixed and Roman values
        self.romanization = QSpinBox()
        self.romanization.setRange(0, 100)
        self.romanization.setSuffix(" %")
        self.romanization.setKeyboardTracking(False)
        self.romanization.valueChanged.connect(self._romanization_changed)
        layout.addWidget(self.romanization)
        layout.addStretch(1)
        self.copy = QPushButton()
        self.copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy.clicked.connect(self._copy)
        layout.addWidget(self.copy)

    def retranslate(self) -> None:
        ctx = self.ctx
        t = ctx.t
        self.items_label.setText(t("sandbox.itemsIn"))
        self.status_label.setText(t("sandbox.cityStatus"))
        self._fill_status()
        region = self.region or "Roman"
        officium = item_building(ctx.data, region, guest_house=True)
        villa = item_building(ctx.data, region, guest_house=False)
        self.building.setItemText(0, ctx.i18n.loca(officium) if officium else "Officium")
        self.building.setItemText(1, ctx.i18n.loca(villa) if villa else "Villa")
        if officium:
            self.building.setItemIcon(0, self.sandbox.icons.icon(officium.get("icon"), 22))
        if villa:
            self.building.setItemIcon(1, self.sandbox.icons.icon(villa.get("icon"), 22))
        self.prestige_label.setText(t("sandbox.prestige"))
        self.use_plan.setText(t("sandbox.usePlan"))
        self.use_plan.setToolTip(t("sandbox.usePlanTip"))
        self.copy.setText(t("sandbox.copyPlan"))
        self.copy.setToolTip(t("sandbox.copyPlanTip"))
        self.update_slots()

    def set_region(self, region: str | None) -> None:
        if region != self.region:
            self.region = region
            self.retranslate()

    def set_residences(self, on: bool) -> None:
        """The city status only matters for residences."""
        self.status_label.setVisible(on)
        self.status.setVisible(on)
        self.romanization.setVisible(on and (self.region or "Roman") != "Roman")

    def _fill_status(self) -> None:
        ctx = self.ctx
        region = self.region or "Roman"
        chosen = self.sandbox.state.city_status.get(region)
        self.status.blockSignals(True)
        self.status.clear()
        self.status.addItem(ctx.t("sandbox.cityStatusNone"), None)
        groups = {g["guid"]: g for g in ctx.data.population_groups}
        for status in ctx.data.city_status.get(region, []):
            population = " + ".join(
                f"{fmt(r['population'], 0)} {ctx.i18n.loca(groups.get(r['populationGroup']))}" for r in status.get("required") or []
            )
            text = ctx.i18n.loca(status) + (f" ({population})" if population else "")
            self.status.addItem(self.sandbox.icons.icon(status.get("icon"), 20), text, status["guid"])
        self.status.setCurrentIndex(max(0, self.status.findData(chosen)))
        self.status.setToolTip(ctx.t("sandbox.cityStatusTip"))
        self.status.blockSignals(False)
        self.romanization.blockSignals(True)
        self.romanization.setValue(round(self.sandbox.state.romanization.get(region, 0.0)))
        self.romanization.blockSignals(False)
        self.romanization.setToolTip(ctx.t("sandbox.romanizationTip"))
        self.romanization.setVisible(self.status.isVisible() and region != "Roman")

    def _romanization_changed(self, value: int) -> None:
        self.sandbox.state.romanization[self.region or "Roman"] = float(value)
        self.sandbox.changed(rebuild=True)

    def _status_changed(self) -> None:
        region = self.region or "Roman"
        guid = self.status.currentData()
        if guid is None:
            self.sandbox.state.city_status.pop(region, None)
        else:
            self.sandbox.state.city_status[region] = int(guid)
        self.sandbox.changed(rebuild=True)

    def update_slots(self) -> None:
        ctx = self.ctx
        state = self.sandbox.state
        region = self.region or "Roman"
        villa = state.villa
        self.prestige_label.setVisible(villa)
        self.prestige.setVisible(villa)
        slots = state.slots(region, ctx.plan)
        self.slots.setText(ctx.t("sandbox.slots", n=slots))
        if villa:
            total, granted = villa_slots(ctx.data, region, state.prestige)
            following = next_prestige_socket(ctx.data, region, state.prestige)
            tip = ctx.t("sandbox.villaTip", base=total - granted, granted=granted)
            if following is not None:
                tip += "\n" + ctx.t("sandbox.villaNext", prestige=fmt(following, 0))
        else:
            total, added = officium_slots(ctx.data, region, ctx.plan.techs)
            techs = ", ".join(ctx.name(g) for g in socket_techs(ctx.data))
            key = "sandbox.officiumTipResearched" if added else "sandbox.officiumTipMissing"
            tip = ctx.t(key, base=total - added, tech=techs or "–")
        self.slots.setToolTip(tip)
        self.building.setToolTip(tip)
        self.effects.setText(ctx.t("sandbox.islandEffects", region=ctx.i18n.loca(ctx.data.region_by_id.get(region))))
        self.effects.setToolTip(ctx.t("sandbox.islandEffectsTip"))
        self.cycles.setText(ctx.t("sandbox.cycles", volcano=self._cycle_state("volcano"), seasons=self._cycle_state("seasons")))
        self.cycles.setToolTip(ctx.t("sandbox.cyclesTip"))
        self.religion.setText(ctx.t("sandbox.religion", n=len(state.wonders)))
        devotions = [f"{ctx.name(g)}: {fmt(v, 0)}" for g, v in state.devotion.items()]
        dominant = ctx.name(state.plan.dominant_patron) if state.plan.dominant_patron else ctx.t("islandEffects.noPatron")
        self.religion.setToolTip(
            "\n".join(
                [
                    ctx.t("sandbox.religionTip"),
                    *devotions,
                    ctx.t("sandbox.dominant") + ": " + dominant,
                    ctx.t("sandbox.wonder") + ": " + (", ".join(ctx.name(g) for g in state.wonders) or "–"),
                ]
            )
        )

    def _building_changed(self) -> None:
        self.sandbox.state.villa = bool(self.building.currentData())
        self.update_slots()
        self.sandbox.changed(rebuild=True)

    def _prestige_changed(self, value: float) -> None:
        before = self.sandbox.state.slots(self.region, self.ctx.plan)
        self.sandbox.state.prestige = value
        self.update_slots()
        self.sandbox.changed(rebuild=self.sandbox.state.slots(self.region, self.ctx.plan) != before)

    def _use_plan_changed(self, on: bool) -> None:
        self.sandbox.state.use_plan = on
        self.sandbox.changed(rebuild=True)

    def _edit_religion(self) -> None:
        dialog = ReligionDialog(self.ctx, self.sandbox.icons, self.sandbox.state, self)
        if run_dialog(dialog, dialog.apply):
            self.update_slots()
            self.sandbox.changed(rebuild=True)

    def _cycle_state(self, kind: str) -> str:
        """Off, average over the cycle or the one phase / season used."""
        ctx = self.ctx
        configs = ctx.data.volcanoes if kind == "volcano" else ctx.data.seasons
        settings = self.sandbox.state.plan.volcano if kind == "volcano" else self.sandbox.state.plan.seasons
        if not configs or not settings.enabled:
            return ctx.t("sandbox.cycleOff")
        if settings.phase is None:
            return ctx.t("sandbox.cycleAverage")
        phases = configs[0]["phases"] if kind == "volcano" else configs[0]["seasons"]
        return next((ctx.i18n.loca(p) for p in phases if p["guid"] == settings.phase), ctx.t("sandbox.cycleAverage"))

    def _edit_cycles(self) -> None:
        dialog = CyclesDialog(self.ctx, self.sandbox.icons, self.sandbox.state, self)
        if run_dialog(dialog, dialog.apply):
            self.update_slots()
            self.sandbox.changed(rebuild=True)

    def _edit_island(self) -> None:
        region = self.region or "Roman"
        island = self.sandbox.state.island(region)
        island.name = self.ctx.i18n.loca(self.ctx.data.region_by_id.get(region))
        dialog = IslandEffectsDialog(self.ctx, self.sandbox.icons, island, self, show_patron=False)
        if run_dialog(dialog, dialog.apply):
            self.sandbox.changed(rebuild=True)

    def _copy(self) -> None:
        self.sandbox.state.copy_from_plan(self.ctx.plan, self.ctx.engine().active_wonder_patrons())
        self.retranslate()
        self.sandbox.changed(rebuild=True)


# ---------------------------------------------------------------------- page


class ProductionSandbox(QWidget):
    """The Workshop page with the two sandboxes (production buildings, residences) and their shared settings."""

    changed_signal = Signal()

    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.state = SandboxState(ctx.data, ctx.settings.get("hub_production"))
        self._engine: Engine | None = None
        self._dirty = False
        self._pending_save = False
        self._stale: SandboxPage | None = None  # the other page, to rebuild when it is shown next
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.hint = label("", "dim", wrap=True)
        layout.addWidget(self.hint)
        self.bar = SandboxBar(self)
        self.bar.set_residences(False)
        layout.addWidget(self.bar)
        self.mode = TabStrip(["", ""], "subTab", stretch=False)
        layout.addWidget(self.mode)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.factories = FactoryPage(self)
        self.residences = ResidencePage(self)
        self.stack.addWidget(self.factories)
        self.stack.addWidget(self.residences)
        self.mode.currentChanged.connect(self._mode_changed)
        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(self._plan_changed)
        self.retranslate()

    def page(self) -> SandboxPage:
        return self.factories if self.stack.currentIndex() == 0 else self.residences

    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = self.state.engine(self.ctx.plan)
        return self._engine

    def save(self) -> None:
        self._engine = None
        self._pending_save = False
        self.ctx.settings["hub_production"] = self.state.to_json()
        self.ctx.save_settings()
        self.changed_signal.emit()

    def save_later(self) -> None:
        """Changes made while building the cards (suggested setups): saved once the cards are shown."""
        self._pending_save = True

    def save_pending(self) -> None:
        if self._pending_save:
            self.save()

    def changed(self, rebuild: bool = False) -> None:
        self.save()
        if rebuild:
            self.page().refresh()
            self._stale = self.residences if self.page() is self.factories else self.factories

    def _mode_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.bar.set_residences(index == 1)
        page = self.page()
        if self._stale is page or self._dirty:
            self._stale = None
            page.refresh()
        self.bar.set_region(page.region())

    def _plan_changed(self) -> None:
        # discoveries (Officium slot, plan effects) or difficulty may have changed
        self._engine = None
        self._dirty = True
        if self.isVisible():
            self._dirty = False
            self.bar.update_slots()
            self.page().refresh()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self._engine = None
            self.bar.update_slots()
            self.page().refresh()

    def retranslate(self) -> None:
        t = self.ctx.t
        self.hint.setText(t("sandbox.hint"))
        self.mode.set_labels([t("sandbox.factories"), t("sandbox.residences")])
        self.bar.retranslate()
        self.factories.fill()
        self.residences.fill()
