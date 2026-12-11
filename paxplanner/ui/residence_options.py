"""The needs and the "in range of" choices of a residence tier, shared by the Calculator (per island) and the Building
sandbox of the Workshop (per card): a needs dialog by category with the sums of the ticked needs, and a dialog with
one line per building (or research, festival, deity) whose area effects reach the tier."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.sandbox import public_building_attributes, public_buildings_for
from paxplanner.ui import theme
from paxplanner.ui.describe import effect_lines
from paxplanner.ui.widgets import Icons, NoWheelSpinBox, fmt, icon_html, label

CHIP_STYLE = f"border: 1px solid {theme.GOLD_SOFT}; border-radius: 4px; padding: 1px 4px;"
AREA_CATEGORIES = ("production", "public", "granted", "other")
# sources that grant area effects to buildings (their names name the effect in the dialog)
GRANTING = ("tech", "patron-local", "patron-dominant", "patron-wonder", "festival")


class FitLabel(QLabel):
    """Wrapped label whose size hint is its height at its real width (tree rows take their height from the size hint
    of their item widgets, which a plain label computes for a narrow default width)."""

    def sizeHint(self) -> QSize:  # type: ignore[override]
        hint = super().sizeHint()
        width = self.width() if self.width() > 50 else hint.width()
        return QSize(hint.width(), self.heightForWidth(width) if self.hasHeightForWidth() else hint.height())


def attribute_icon(ctx: AppContext, attribute: str, size: int = 18) -> str:
    entry = ctx.data.need_attributes.get(attribute) or {}
    return icon_html(ctx.data.icon_path(entry.get("icon")), size)


def attribute_name(ctx: AppContext, attribute: str) -> str:
    entry = ctx.data.need_attributes.get(attribute)
    return ctx.i18n.loca(entry) if entry else attribute


# per game data: values that take a scan over every buff or effect
_CACHE: dict[tuple[int, str], Any] = {}


def all_effect_keys(ctx: AppContext) -> set[str]:
    key = (id(ctx.data), "keys")
    if key not in _CACHE:
        _CACHE[key] = {k for buff in ctx.data.buffs.values() for k in (buff.get("calc") or {})}
    return _CACHE[key]


def area_line_html(line: str, good: bool | None) -> str:
    if good is None:
        return line
    return f"<span style='color:{theme.GREEN if good else theme.RED}'>{line}</span>"


@dataclass
class AreaGroup:
    """One building (or granted effect) whose effects reach a residence tier."""

    name: str
    icon: Any  # building GUID or icon path
    effects: list[int]  # residence area effect GUIDs
    lines: list[tuple[str, bool | None]]  # (text, good) - attributes: positive good, negative bad
    available: bool
    category: str = "other"  # production, public, granted, other
    public: list[int] = field(default_factory=list)  # public buildings in range without the tier's need
    detail: str = ""  # granted effects: the buildings that give them

    def active(self, effects: Collection[int], public: Collection[int] = ()) -> bool:
        return bool(set(self.effects) & set(effects) or set(self.public) & set(public))


def area_effects(ctx: AppContext, residence: int, region: str, available: set[int], items: bool) -> list[tuple[int, dict[str, Any]]]:
    """Area effects of buildings of the region (shrines, ornaments, nearby production, granted by research, festivals
    and deities) reaching this residence. ``items``: also effects of items active on the island (the Building sandbox
    places items in its own cards)."""
    data = ctx.data

    def in_region(guid: int) -> bool:
        building = data.factories[guid].raw if guid in data.factories else data.buildings.get(guid) or {}
        return not region or region in (building.get("regions") or [region])

    result = [
        (g, a)
        for g, a in data.residence_area_effects.items()
        if residence in a["effect"]["targets"]
        and (not a.get("item") or (items and g in available))
        and (not a["emitters"] or any(in_region(e) for e in a["emitters"]))
    ]
    return sorted(result, key=lambda r: ctx.i18n.loca(r[1]["effect"]))


def area_lines(ctx: AppContext, buffs: list[int]) -> list[tuple[str, bool | None]]:
    """(text, good) per effect: attributes are good when positive, other effects neutral (None)."""
    lines: list[tuple[str, bool | None]] = []
    others = all_effect_keys(ctx) - {"attributes"}
    for buff in buffs:
        calc = (ctx.data.buffs.get(buff) or {}).get("calc") or {}
        for attribute, value in (calc.get("attributes") or {}).items():
            name = ctx.t("game.residents") if attribute == "Population" else attribute_name(ctx, attribute)
            lines.append((f"{name} {fmt(value, 1, sign=True)}", value > 0))
        for attribute, value in (calc.get("attributesPercent") or {}).items():
            name = ctx.t("game.residents") if attribute == "Population" else attribute_name(ctx, attribute)
            lines.append((f"{name} {fmt(value, 1, sign=True)} %", value > 0))
        lines += [(line, None) for line in effect_lines(ctx, [buff], keys=others - {"attributesPercent"})]
    return lines


def granters(ctx: AppContext, buff: int | None) -> list[int]:
    """The research, festivals and deities whose effects give a building this buff (its area effect)."""
    if buff is None:
        return []
    key = (id(ctx.data), "granters")
    if key not in _CACHE:
        by_buff: dict[int, list[int]] = {}
        for effect in ctx.data.effects.values():
            for source in effect.get("sources") or []:
                if source.get("type") in GRANTING:
                    for granted in effect.get("buffs", []):
                        if source.get("guid") not in by_buff.setdefault(granted, []):
                            by_buff[granted].append(source["guid"])
        _CACHE[key] = by_buff
    return list(_CACHE[key].get(buff, []))


def area_groups(
    ctx: AppContext,
    residence: dict[str, Any],
    region: str,
    available: set[int],
    chosen: set[int],
    items: bool = False,
    public: bool = False,
) -> list[AreaGroup]:
    """What reaches the tier, one entry per building - its good and bad effects together (a bakery nearby: + and
    -). Effects granted by research, festivals or deities are entries of their own, named after what grants them
    (Cerealia: +1 income around bakeries, vintners and breweries). ``public``: also public buildings the tier has no
    need for (Temple +2 residents; Building sandbox)."""
    data = ctx.data
    services = {s["guid"] for s in data.infrastructure.get("publicServices", [])}
    groups: dict[Any, AreaGroup] = {}
    for guid, area in area_effects(ctx, residence["guid"], region, available, items):
        emitters = sorted(set(area["emitters"]))
        names = [n for n in dict.fromkeys(ctx.name(e) for e in emitters) if n and not n.isdigit()]
        buildings = ", ".join(names[:3]) + (f" … (+{len(names) - 3})" if len(names) > 3 else "")
        granted = area["grantedBy"] is not None
        key: Any = ("granted", guid) if granted else (tuple(emitters) if emitters else ("effect", guid))
        group = groups.get(key)
        if group is None:
            if granted:
                # named after the research / festival / deity (or the item) that gives the buildings the effect
                sources = [area["item"]] if area.get("item") else granters(ctx, area["grantedBy"])
                source_names = list(dict.fromkeys(ctx.name(s) for s in sources if not ctx.name(s).isdigit()))
                name = ", ".join(source_names) or ctx.i18n.loca(area["effect"]).replace("\n", " ")
                icon: Any = sources[0] if sources and data.icon_of(sources[0]) else area["effect"].get("icon")
                group = AreaGroup(name, icon, [], [], False, "granted", detail=buildings)
            else:
                # buildings without a name in the game data (ornaments, ...): the effect's own name and icon
                if names:
                    name, icon = buildings, emitters[0]
                else:
                    name, icon = ctx.i18n.loca(area["effect"]).replace("\n", " "), area["effect"].get("icon")
                if emitters and all(e in data.factories for e in emitters):
                    category = "production"
                elif emitters and all(e in services for e in emitters):
                    category = "public"
                else:
                    category = "other"
                group = AreaGroup(name, icon, [], [], False, category)
            groups[key] = group
        group.effects.append(guid)
        group.lines += area_lines(ctx, area["effect"]["buffs"])
        group.available = group.available or guid in available or guid in chosen
    if public:
        for service in public_buildings_for(data, residence, region):
            attributes = public_building_attributes(service, residence["guid"])
            lines: list[tuple[str, bool | None]] = [
                (f"{ctx.t('game.residents') if a == 'Population' else attribute_name(ctx, a)} {fmt(v, 1, sign=True)}", v > 0)
                for a, v in attributes.items()
            ]
            groups[("public", service["guid"])] = AreaGroup(
                ctx.i18n.loca(service), service["guid"], [], lines, True, "public", [service["guid"]]
            )
    for group in groups.values():
        group.lines = list(dict.fromkeys(group.lines))
    return sorted(groups.values(), key=lambda g: g.name)


def group_icon_path(ctx: AppContext, group: AreaGroup) -> Any:
    return ctx.data.icon_of(group.icon) if isinstance(group.icon, int) else ctx.data.icon_path(group.icon)


def group_tooltip(ctx: AppContext, group: AreaGroup) -> str:
    lines = "<br>".join(area_line_html(line, good) for line, good in group.lines)
    if group.detail:
        lines = f"{ctx.t('calc.areaFrom', buildings=group.detail)}<br>{lines}"
    return lines


def area_chip(ctx: AppContext, group: AreaGroup) -> QLabel:
    """A building in range as a small chip (its effects as tooltip)."""
    chip = label(f"{icon_html(group_icon_path(ctx, group), 18)} {group.name}")
    chip.setTextFormat(Qt.TextFormat.RichText)
    chip.setToolTip(group_tooltip(ctx, group))
    chip.setStyleSheet(CHIP_STYLE)
    return chip


class AreaEffectsPanel(QWidget):
    """Which buildings are in range: by category, one line per building with all its effects, a filter. ``shares``:
    the share of the buildings in range per effect (Calculator) - a spin box per line; without it every ticked building
    reaches every residence (Building sandbox). ``public``-only groups (public buildings) keep their share under the
    public building's GUID. Used for a tier's residences and for a production building's residents."""

    changed = Signal()

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        groups: list[AreaGroup],
        effects: Collection[int],
        public: Collection[int] = (),
        shares: dict[int, float] | None = None,
        parent: QWidget | None = None,
        hint: str | None = None,
    ):
        super().__init__(parent)
        self.groups = groups
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label(hint if hint is not None else ctx.t("sandbox.areaHint"), "dim", wrap=True))
        self.search = QLineEdit()
        self.search.setPlaceholderText(ctx.t("sandbox.areaSearch"))
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        # the calculator's island or the sandbox's settings decide what is available
        self.only_active = QCheckBox(ctx.t("calc.areaOnlyActive" if shares is not None else "sandbox.areaOnlyActive"))
        self.only_active.toggled.connect(lambda: self._filter(self.search.text()))
        layout.addWidget(self.only_active)
        self.tree = QTreeWidget()
        headers = [ctx.t("game.buildings"), ctx.t("game.effects")]
        if shares is not None:
            headers.insert(1, ctx.t("calc.areaShareShort"))
        self.tree.setHeaderLabels(headers)
        self.tree.setIconSize(QSize(28, 28))
        self.tree.setColumnWidth(0, 320)
        if shares is not None:
            self.tree.setColumnWidth(1, 120)
        self.tree.setWordWrap(True)
        self.rows: list[tuple[QTreeWidgetItem, AreaGroup, QSpinBox | None]] = []
        self.effect_labels: list[tuple[QTreeWidgetItem, QLabel]] = []
        self.effects_column = 2 if shares is not None else 1
        effects_column = 2 if shares is not None else 1
        for category in AREA_CATEGORIES:
            members = [g for g in groups if g.category == category]
            if not members:
                continue
            node = QTreeWidgetItem([f"{ctx.t(f'sandbox.areaCategory.{category}')} ({len(members)})", "", ""])
            node.setFlags(node.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            node.setForeground(0, QColor(theme.GOLD_SOFT))
            self.tree.addTopLevelItem(node)
            for group in members:
                row = QTreeWidgetItem([group.name, "", ""])
                row.setIcon(0, icons.icon(group.icon, 28))
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(0, Qt.CheckState.Checked if group.active(effects, public) else Qt.CheckState.Unchecked)
                if group.detail:
                    row.setToolTip(0, ctx.t("calc.areaFrom", buildings=group.detail))
                if not group.available:
                    row.setDisabled(True)
                    row.setToolTip(0, ctx.t("calc.areaNotActive"))
                node.addChild(row)
                share: QSpinBox | None = None
                if shares is not None:
                    share = QSpinBox()
                    share.setRange(0, 100)
                    share.setSuffix(" %")
                    share.setValue(round(next((shares[g] for g in [*group.effects, *group.public] if g in shares), 100.0)))
                    share.valueChanged.connect(lambda _: self.changed.emit())
                    share.setToolTip(ctx.t("calc.areaShare"))
                    share.setEnabled(group.available)
                    # centred at its normal height in rows that grow with their effects
                    holder = QWidget()
                    holder_box = QVBoxLayout(holder)
                    holder_box.setContentsMargins(0, 0, 0, 0)
                    holder_box.addWidget(share, 0, Qt.AlignmentFlag.AlignVCenter)
                    self.tree.setItemWidget(row, 1, holder)
                # good effects green, bad ones red: one line per building (granted effects: which buildings give them)
                text = "; ".join(area_line_html(line, good) for line, good in group.lines)
                if group.detail:
                    text = f"<span style='color:{theme.FG_DIM}'>{ctx.t('calc.areaFrom', buildings=group.detail)}</span><br>{text}"
                effects_label = FitLabel(text)
                effects_label.setWordWrap(True)
                effects_label.setTextFormat(Qt.TextFormat.RichText)
                self.tree.setItemWidget(row, effects_column, effects_label)
                self.effect_labels.append((row, effects_label))
                self.rows.append((row, group, share))
            node.setExpanded(True)
        layout.addWidget(self.tree, 1)
        self.tree.itemChanged.connect(lambda *_: self.changed.emit())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit_rows()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_rows()

    def _fit_rows(self) -> None:
        """Rows as high as their wrapped effects (a tree row does not grow with its item widget by itself)."""
        # the effects column takes what the other columns leave of the visible width
        others = sum(self.tree.columnWidth(c) for c in range(self.effects_column))
        width = max(150, self.tree.viewport().width() - others - 8)
        for row, effects in self.effect_labels:
            height = max(30, effects.heightForWidth(width) + 6)
            row.setSizeHint(self.effects_column, QSize(width, height))
            effects.updateGeometry()
        self.tree.doItemsLayout()

    def _filter(self, text: str) -> None:
        text = text.lower()
        for row, group, _ in self.rows:
            haystack = [group.name, group.detail, *(line for line, _ in group.lines)]
            match = not text or any(text in part.lower() for part in haystack)
            row.setHidden(not match or (self.only_active.isChecked() and not group.available))

    def chosen(self) -> tuple[list[int], list[int]]:
        """(area effects, public buildings) of the ticked buildings."""
        effects: list[int] = []
        public: list[int] = []
        for row, group, _ in self.rows:
            if row.checkState(0) == Qt.CheckState.Checked and not row.isDisabled():
                effects.extend(group.effects)
                public.extend(group.public)
        return effects, public

    def shares(self) -> dict[int, float]:
        """Ticked area effects (and public buildings) with the share of the buildings in range."""
        result: dict[int, float] = {}
        for row, group, share in self.rows:
            if row.checkState(0) == Qt.CheckState.Checked and not row.isDisabled():
                for guid in [*group.effects, *group.public]:
                    result[guid] = float(share.value()) if share is not None else 100.0
        return result


class AreaEffectsDialog(QDialog):
    """Which buildings the tier's residences are in range of (AreaEffectsPanel in a dialog)."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        title: str,
        groups: list[AreaGroup],
        effects: Collection[int],
        public: Collection[int] = (),
        shares: dict[int, float] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(ctx.t("sandbox.areaTitle", tier=title))
        self.resize(1000 if shares is not None else 940, 700)
        layout = QVBoxLayout(self)
        self.panel = AreaEffectsPanel(ctx, icons, groups, effects, public, shares, self)
        self.groups, self.tree, self.rows = groups, self.panel.tree, self.panel.rows
        layout.addWidget(self.panel, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen(self) -> tuple[list[int], list[int]]:
        return self.panel.chosen()

    def shares(self) -> dict[int, float]:
        return self.panel.shares()


ATTRIBUTES_COLUMN = 2
NAMES_WIDTH, CELL_PADDING, RANGE_WIDTH, SCROLLBAR_WIDTH = 320, 16, 150, 14


class NeedsPickDialog(QDialog):
    """The needs the tier's residences get, by category as in the game (Food, Fashion, Public, ...), with the sum of
    the ticked needs per category and in total. ``coverage`` (public building -> share in % of the residences in its
    range): a box for each, and a category for those that reach the tier without being its need."""

    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        title: str,
        residence: dict[str, Any],
        disabled: set[int],
        parent: QWidget | None = None,
        coverage: dict[int, float] | None = None,
    ):
        super().__init__(parent)
        self.ctx = ctx
        data = ctx.data
        self.setWindowTitle(ctx.t("calc.needsOf", level=title))
        self.resize(920 if coverage is not None else 820, 680)
        layout = QVBoxLayout(self)
        layout.addWidget(label(ctx.t("sandbox.needsTip"), "dim", wrap=True))
        self.tree = QTreeWidget()
        headers = [ctx.t("game.needs"), ctx.t("game.residents"), ctx.t("game.attributes")]
        self.tree.setHeaderLabels([*headers, ctx.t("calc.needsInRange")] if coverage is not None else headers)
        self.tree.setIconSize(QSize(26, 26))
        self.tree.setColumnWidth(0, NAMES_WIDTH)
        self.tree.setColumnWidth(1, 100)
        if coverage is not None:
            self.tree.setColumnWidth(2, 320)
        self.coverage = coverage or {}
        self.spins: dict[int, QSpinBox] = {}
        self.row_spins: dict[int, QSpinBox] = {}  # id(row) -> its box
        services = {s["guid"]: s for s in data.infrastructure.get("publicServices", [])}
        building_of_need = {need: guid for guid in self.coverage for need in services[guid].get("providedNeeds") or []}
        self.rows: list[tuple[QTreeWidgetItem, int]] = []
        # (sum row, its needs or None for the total) - updated when needs are ticked
        self.sums: list[tuple[QTreeWidgetItem, list[tuple[QTreeWidgetItem, dict[str, Any]]] | None]] = []
        self.needs: list[tuple[QTreeWidgetItem, dict[str, Any]]] = []
        entries = [(e, data.needs[e["need"]]) for e in residence["needs"] if e["need"] in data.needs]
        order = list(data.need_categories)
        categories = sorted({n.get("category") or "" for _, n in entries}, key=lambda c: order.index(c) if c in order else len(order))
        bold = QFont(self.tree.font())
        bold.setBold(True)
        for category in categories:
            members = [(e, n) for e, n in entries if (n.get("category") or "") == category]
            node = QTreeWidgetItem([ctx.i18n.loca(data.need_categories.get(category)) if category in data.need_categories else "–", "", ""])
            node.setFlags(node.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            node.setForeground(0, QColor(theme.GOLD_SOFT))
            self.tree.addTopLevelItem(node)
            group: list[tuple[QTreeWidgetItem, dict[str, Any]]] = []
            for entry, need in members:
                name = ctx.i18n.loca(need) + (f" ({ctx.t('calc.onlyThroughBuff')})" if entry["onlyThroughBuff"] else "")
                row = QTreeWidgetItem([name, "", ""])
                row.setIcon(0, icons.icon(need.get("icon"), 26))
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(0, Qt.CheckState.Unchecked if need["guid"] in disabled else Qt.CheckState.Checked)
                node.addChild(row)
                self.tree.setItemWidget(row, 1, label(self._residents(need.get("residents", 0.0))))
                self.tree.setItemWidget(row, 2, label(self._attributes(need.get("attributes", {}))))
                self.rows.append((row, need["guid"]))
                if need["guid"] in data.project_needs:
                    # no building supplies it: the finished sector project does, on every island of its region
                    effects = [e for e, p in data.project_area_effects.items() if need["guid"] in p["needs"]]
                    project = next((p for p in data.sector_projects if p["guid"] == data.project_area_effects[effects[0]]["project"]), {})
                    name = ctx.i18n.loca(project.get("project")) if project.get("project") else ctx.name(effects[0])
                    done = any(e in ctx.plan.global_effects for e in effects)
                    where = f"{ctx.t('game.settings')} → {ctx.t('settings.religion')}"
                    note = ctx.t("calc.projectNeedDone" if done else "calc.projectNeedOpen", project=name, where=where)
                    row.setText(0, f"{row.text(0)} – {note}")
                    row.setToolTip(0, note)
                    row.setForeground(0, QColor(theme.GREEN if done else theme.FG_DIM))
                if need["guid"] in building_of_need:
                    self._add_spin(row, building_of_need[need["guid"]])
                # needs that come only through effects count in the sums only where an effect adds them
                if not entry["onlyThroughBuff"]:
                    group.append((row, need))
            self.needs += group
            total = QTreeWidgetItem([ctx.t("sandbox.needsSum"), "", ""])
            total.setFont(0, bold)
            total.setFlags(Qt.ItemFlag.ItemIsEnabled)
            node.addChild(total)
            self.sums.append((total, group))
            node.setExpanded(True)
        needed = {building_of_need[n["guid"]] for _, n in entries if n["guid"] in building_of_need}
        others = [services[guid] for guid in self.coverage if guid not in needed]
        if others:
            # right below the tier's own public buildings
            public = {n.get("category") or "" for _, n in entries if n["isPublicService"]}
            position = next((index + 1 for index, category in enumerate(categories) if category in public), 0)
            self._add_other_buildings(others, residence, icons, bold, position)
        grand = QTreeWidgetItem([ctx.t("calc.needsTotalInRange" if others else "sandbox.needsTotal"), "", ""])
        grand.setFont(0, bold)
        grand.setFlags(Qt.ItemFlag.ItemIsEnabled)
        grand.setForeground(0, QColor(theme.GOLD))
        self.tree.addTopLevelItem(grand)
        self.sums.append((grand, None))
        self.tree.itemChanged.connect(lambda *_: self._ticks_changed())
        self._ticks_changed()
        layout.addWidget(self.tree, 1)
        layout.addWidget(label(ctx.t("sandbox.needsSumTip"), "dim", wrap=True))
        if others:
            layout.addWidget(label(ctx.t("calc.needsPublicExtraHint"), "dim", wrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ctx.t("game.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(ctx.t("game.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_spin(self, row: QTreeWidgetItem, building: int) -> None:
        spin = NoWheelSpinBox()
        spin.setRange(0, 100)
        spin.setSuffix(" %")
        spin.setValue(round(self.coverage[building]))
        spin.setToolTip(self.ctx.t("calc.publicCoverageTip"))
        spin.valueChanged.connect(lambda _=0: self._update_sums())
        self.tree.setItemWidget(row, 3, spin)
        self.spins[building] = spin
        self.row_spins[id(row)] = spin

    def _add_other_buildings(
        self, services: list[dict[str, Any]], residence: dict[str, Any], icons: Icons, bold: QFont, position: int
    ) -> None:
        """Public buildings that reach the tier although it has no need for them (Temple for Liberti)."""
        ctx = self.ctx
        node = QTreeWidgetItem([ctx.t("calc.needsPublicExtra"), "", ""])
        node.setFlags(node.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        node.setForeground(0, QColor(theme.GOLD_SOFT))
        self.tree.insertTopLevelItem(position, node)
        group: list[tuple[QTreeWidgetItem, dict[str, Any]]] = []
        for service in services:
            attributes = public_building_attributes(service, residence["guid"])
            row = QTreeWidgetItem([ctx.i18n.loca(service), "", ""])
            row.setIcon(0, icons.icon(service.get("icon"), 26))
            row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)  # no tick: its box says how much counts
            node.addChild(row)
            residents = attributes.get("Population", 0.0)
            self.tree.setItemWidget(row, 1, label(self._residents(residents)))
            self.tree.setItemWidget(row, 2, label(self._attributes(attributes)))
            self._add_spin(row, service["guid"])
            group.append((row, {"residents": residents, "attributes": attributes}))
        self.needs += group
        total = QTreeWidgetItem([ctx.t("sandbox.needsSum"), "", ""])
        total.setFont(0, bold)
        total.setFlags(Qt.ItemFlag.ItemIsEnabled)
        node.addChild(total)
        self.sums.append((total, group))
        # starts collapsed: a developed tier's list is long, and its needs come below

    def _fit_attributes(self) -> None:
        """The attributes column as wide as its longest line (a sum can list them all), the window with it."""
        widest = 0
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            widget = self.tree.itemWidget(iterator.value(), ATTRIBUTES_COLUMN)
            if widget is not None:
                widget.ensurePolished()
                widest = max(widest, widget.sizeHint().width())
            iterator += 1
        widest += CELL_PADDING
        self.tree.setColumnWidth(ATTRIBUTES_COLUMN, widest)
        self.tree.resizeColumnToContents(0)  # the names and totals are longer in some languages
        self.tree.setColumnWidth(0, max(NAMES_WIDTH, self.tree.columnWidth(0)))
        columns = self.tree.columnWidth(0) + self.tree.columnWidth(1) + widest + (RANGE_WIDTH if self.coverage else 0)
        needed = columns + 2 * self.tree.frameWidth() + SCROLLBAR_WIDTH + self.width() - self.tree.width()
        screen = self.screen().availableGeometry().width()
        if self.width() < needed:
            self.resize(min(needed, screen), self.height())

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._fit_attributes()  # with the theme's fonts, which apply only now

    def _ticks_changed(self) -> None:
        for row, _ in self.rows:
            spin = self.row_spins.get(id(row))
            if spin is not None:
                spin.setEnabled(row.checkState(0) == Qt.CheckState.Checked)
        self._update_sums()

    def _residents(self, value: float, bold: bool = False) -> str:
        if not value:
            return ""
        text = f"{attribute_icon(self.ctx, 'Population', 16)} {fmt(value, 1, sign=True)}"
        return f"<b>{text}</b>" if bold else text

    def _attributes(self, attributes: dict[str, float], bold: bool = False) -> str:
        text = " ".join(
            f"{attribute_icon(self.ctx, a, 16)} {fmt(v, 1, sign=True)}" for a, v in attributes.items() if a != "Population" and v
        )
        return f"<b>{text}</b>" if bold and text else text

    def _update_sums(self) -> None:
        for row, group in self.sums:
            members = self.needs if group is None else group
            residents = 0.0
            attributes: dict[str, float] = {}
            for item, need in members:
                tickable = bool(item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
                if tickable and item.checkState(0) != Qt.CheckState.Checked:
                    continue
                spin = self.row_spins.get(id(item))
                share = spin.value() / 100.0 if spin is not None else 1.0
                residents += share * need.get("residents", 0.0)
                for attribute, value in need.get("attributes", {}).items():
                    attributes[attribute] = attributes.get(attribute, 0.0) + share * value
            self.tree.setItemWidget(row, 1, label(self._residents(residents, bold=True)))
            self.tree.setItemWidget(row, ATTRIBUTES_COLUMN, label(self._attributes(attributes, bold=True)))
        if self.isVisible():
            self._fit_attributes()

    def disabled(self) -> list[int]:
        return [guid for row, guid in self.rows if row.checkState(0) != Qt.CheckState.Checked]

    def coverage_changes(self) -> dict[int, float]:
        """The shares set here: others keep following their default."""
        return {guid: float(spin.value()) for guid, spin in self.spins.items() if spin.value() != round(self.coverage[guid])}
