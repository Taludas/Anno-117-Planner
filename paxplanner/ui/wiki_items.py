"""Wiki: Item Inspector (after the standalone "Anno 117 Item Inspector"). Filters on top (search, slot, rarity,
niche, target, effect, source, DLC), the item list on the left and the details on the right: header in the rarity
colour (icon, name, flavour text, rarity, logo of the DLC or base game, GUID), niche and slot, targets with the game's
buff lines, area effects, boost condition ("Solutio Ad Hominem": the game's hint and the condition it checks) and
boost buffs, heroic effect, price and every source with its chance; gold lines between the parts."""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QStandardItemModel
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.i18n import number_separators
from paxplanner.model import quests as Q
from paxplanner.model.gamedata import MONEY
from paxplanner.model.wiki import ConditionLine, Describer, WikiData, zone_text
from paxplanner.ui import theme
from paxplanner.ui.hub_tab import SortableItem, setup_table
from paxplanner.ui.widgets import Icons, clear_layout, fmt, icon_html, label, remember_splitter
from paxplanner.ui.wiki_common import FALLBACK_ICONS, PoolHover, Section, icon_row, line_html, rich, separator

RARITY_ORDER = ("Common", "Rare", "Epic", "Legendary", "Unique", "Mythic", "Narrative", "Quest")
SOURCE_ORDER = ("festival", "trader", "contract", "shipDrop", "visitors", "research", "rival", "quest", "hallOfFame")
ALL = "*"


class ItemInspector(QWidget):
    def __init__(
        self,
        ctx: AppContext,
        icons: Icons,
        data: WikiData,
        quest_data: Callable[[], Q.QuestData | None],
        open_quest: Callable[[int], None] = lambda _: None,
    ):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.data = data.items
        self.quest_data = quest_data
        self.open_quest = open_quest
        self.items: list[dict[str, Any]] = [i for i in self.data.get("items", []) if not self._disabled(i)]
        for item in self.items:
            # bought in the Hall of Fame: one per profile, no trade price (shown as unique)
            if any(s["kind"] == "hallOfFame" for s in item.get("sources", [])):
                item["rarity"] = "Unique"
        self.by_guid = {i["guid"]: i for i in self.items}
        self.assets: dict[str, dict[str, Any]] = self.data.get("assets", {})
        self.ui_texts: dict[str, dict[str, Any]] = self.data.get("uiTexts", {})
        self._targets = {i["guid"]: self._target_set(i) for i in self.items}
        self.current: int | None = None
        self._clashing: set[Any] = set()
        self.pools = PoolHover(ctx, self.assets, self)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        filters = QGridLayout()
        filters.setHorizontalSpacing(6)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self.refresh())
        self.combos: dict[str, QComboBox] = {}
        self.filter_labels: dict[str, QLabel] = {}
        keys = ("slot", "rarity", "niche", "target", "effect", "source", "owner", "dlc")
        self.search_label = label("")
        filters.addWidget(self.search_label, 0, 0)
        filters.addWidget(self.search, 0, 1, 1, 3)
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear_filters)
        filters.addWidget(self.clear_button, 0, 4)
        self.count_label = label("", "dim")
        filters.addWidget(self.count_label, 0, 5, 1, 3)
        for index, key in enumerate(keys):
            combo = QComboBox()
            combo.setIconSize(QSize(18, 18))
            combo.setMinimumWidth(140)
            # a scrolling list (not a popup as high as the screen)
            combo.setStyleSheet("QComboBox { combobox-popup: 0; }")
            combo.setMaxVisibleItems(20)
            combo.currentIndexChanged.connect(lambda _=0, k=key: self._filter_changed(k))
            self.combos[key] = combo
            self.filter_labels[key] = label("")
            column = (index % 4) * 2
            row = 1 + index // 4
            filters.addWidget(self.filter_labels[key], row, column)
            filters.addWidget(combo, row, column + 1)
        for column in (1, 3, 5, 7):
            filters.setColumnStretch(column, 1)
        root.addLayout(filters)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.table = QTableWidget(0, 2)
        setup_table(self.table)
        self.table.setIconSize(QSize(32, 32))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._selected)
        splitter.addWidget(self.table)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.details = QWidget()
        self.details_layout = QVBoxLayout(self.details)
        self.details_layout.setContentsMargins(10, 4, 10, 10)
        self.details_layout.setSpacing(8)
        self.scroll_area.setWidget(self.details)
        splitter.addWidget(self.scroll_area)
        root.addWidget(splitter, 1)
        remember_splitter(ctx, splitter, "wiki_items", [520, 1100])
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    # ------------------------------------------------------------------ data helpers

    def _disabled(self, item: dict[str, Any]) -> bool:
        dlc = str(item.get("dlc") or "")
        return any(dlc.endswith((f"0{d}", str(d))) for d in self.ctx.data.disabled_dlcs) if dlc else False

    def _target_set(self, item: dict[str, Any]) -> set[int]:
        found: set[int] = set()

        def add(effect: dict[str, Any] | None) -> None:
            if not effect:
                return
            for guid in effect.get("targets") or []:
                found.add(guid)
                found.update(self.members(guid))
            for buff in effect.get("buffs") or []:
                add(buff.get("functional"))

        add(item.get("effect"))
        add(item.get("heroic"))
        return found

    def members(self, guid: int) -> list[int]:
        return list((self.assets.get(str(guid)) or {}).get("members") or [])

    def name(self, guid: int | None) -> str:
        return self.pools.name(guid)

    def template(self, guid: int) -> str:
        return self.pools.template(guid)

    def asset_icon(self, guid: int | None) -> Any:
        entry = self.assets.get(str(guid)) or {}
        return entry.get("icon")

    def ui_text(self, dataset: str, literal: str | None) -> str:
        entry = (self.ui_texts.get(dataset) or {}).get(literal or "")
        return self.ctx.i18n.loca(entry.get("loca"), literal or "") if entry else (literal or "–")

    def ui_icon(self, dataset: str, literal: str | None) -> Any:
        return ((self.ui_texts.get(dataset) or {}).get(literal or "") or {}).get("icon")

    def all_lines(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        lines: list[dict[str, Any]] = []

        def add(effect: dict[str, Any] | None) -> None:
            for buff in (effect or {}).get("buffs") or []:
                lines.extend(buff.get("lines") or [])
                add(buff.get("functional"))

        add(item.get("effect"))
        add(item.get("heroic"))
        for buff in (item.get("boost") or {}).get("buffs") or []:
            lines.extend(buff.get("lines") or [])
            add(buff.get("functional"))
        return lines

    def source_owner_name(self, source: dict[str, Any]) -> str:
        owner = source.get("owner")
        if source["kind"] == "quest":
            quests = self.quest_data()
            quest = quests.by_guid.get(owner or -1) if quests else None
            return quests.title(quest, self.ctx.language) if quests and quest else self.name(owner)
        if source["kind"] == "hallOfFame":
            return ""
        return self.name(owner)

    # ------------------------------------------------------------------ filters

    def _fill_combo(self, key: str, entries: list[tuple[str, Any, Any]]) -> None:
        combo = self.combos[key]
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(self.ctx.t("wiki.all"), ALL)
        for text, value, icon in entries:
            if icon:
                combo.addItem(self.icons.icon(icon, 18), text, value)
            else:
                combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        combo.blockSignals(False)

    def _fill_filters(self) -> None:
        t = self.ctx.t
        items = self.items
        slots = sorted({str(i["allocation"]) for i in items if i.get("allocation")})
        self._fill_combo("slot", [(self.ui_text("ItemAllocation", s), s, self.ui_icon("ItemAllocation", s)) for s in slots])
        rarities = sorted(
            {i.get("rarity") for i in items if i.get("rarity")}, key=lambda r: RARITY_ORDER.index(r) if r in RARITY_ORDER else 99
        )
        self._fill_combo("rarity", [(self.ui_text("Rarity", r), r, None) for r in rarities])
        niches = sorted({i.get("niche") for i in items if i.get("niche")}, key=lambda n: self.ui_text("ItemNiche", n))
        self._fill_combo("niche", [(self.ui_text("ItemNiche", n), n, self.ui_icon("ItemNiche", n)) for n in niches])
        self._fill_targets()
        self._fill_effects()
        kinds = sorted({s["kind"] for i in items for s in i.get("sources", [])}, key=SOURCE_ORDER.index)
        self._fill_combo("source", [(t(f"wiki.source.{k}"), k, None) for k in kinds])
        self._fill_owners()
        dlcs = sorted({str(i.get("dlc")) for i in items if i.get("dlc")})
        self._fill_combo("dlc", [(self.origin_name(d), d, self.origin_icon(d)) for d in ["base", *dlcs]])

    def _fill_targets(self) -> None:
        """Targets by name (regional variants together), grouped: production, residences, public and other buildings,
        ships."""
        data = self.ctx.data
        by_name: dict[str, set[int]] = {}
        for guids in self._targets.values():
            for guid in guids:
                if not self.members(guid):
                    by_name.setdefault(self.name(guid), set()).add(guid)
        self.target_names = by_name
        groups: dict[str, list[tuple[str, Any, Any]]] = {}
        for name, guids in by_name.items():
            first = min(guids)
            template = str((self.assets.get(str(first)) or {}).get("template") or "")
            if any(g in data.factories for g in guids):
                group = "production"
            elif any(g in data.residences for g in guids) or "Residence" in template:
                group = "residences"
            elif "Ship" in template or "Unit" in template or "Vehicle" in template:
                group = "ships"
            else:
                group = "buildings"
            groups.setdefault(group, []).append((name, name, self.asset_icon(first)))
        sections = [
            (self.ctx.t(f"wiki.targetGroup.{g}"), sorted(groups[g]))
            for g in ("production", "residences", "buildings", "ships")
            if g in groups
        ]
        self._fill_sections("target", sections)

    def kind_name(self, kind: str, lines: list[dict[str, Any]]) -> str:
        """Name of an effect type: the game's buff type text, the attribute, or the shortest text of its lines."""
        entry = (self.ui_texts.get("kinds") or {}).get(kind)
        if entry and entry.get("loca"):
            # game texts of buff types can be templates ("Effect range of {}") or end in a colon
            text = re.sub(r"\{\d*\}", "…", self.ctx.i18n.loca(entry["loca"], kind))
            return text.strip().rstrip(":：").strip()
        if kind.startswith("Attribute."):
            literal = kind.split(".", 1)[1]
            return self.ctx.i18n.loca(self.ctx.data.need_attributes.get(literal), literal)
        key = f"wiki.kind.{kind}"
        if self.ctx.t(key) != key:
            return self.ctx.t(key)
        texts = [self.ctx.i18n.loca(line.get("text"), "").strip().rstrip(":：").strip() for line in lines]
        return min((x for x in texts if x), key=len, default=kind)

    @staticmethod
    def line_kind(line: dict[str, Any]) -> str:
        return str(line.get("kind") or (line.get("text") or {}).get("english") or "")

    def _fill_effects(self) -> None:
        """One entry per effect type (all the "Health ..." lines are Health), sorted by name."""
        by_kind: dict[str, list[dict[str, Any]]] = {}
        for item in self.items:
            for line in self.all_lines(item):
                by_kind.setdefault(self.line_kind(line), []).append(line)
        entries: list[tuple[str, Any, Any]] = []
        for kind, lines in by_kind.items():
            icons = [line.get("icon") for line in lines if line.get("icon")]
            icon = max(set(icons), key=icons.count) if icons else None
            if icon is None and kind in FALLBACK_ICONS:
                icon = self.ctx.data.ui_icons.get(FALLBACK_ICONS[kind])
            entries.append((self.kind_name(kind, lines), kind, icon))
        merged: dict[str, tuple[str, list[str], Any]] = {}
        for name, kind, icon in entries:
            # the same name from different buff types (e.g. productivity of factories and of farms) is one effect
            merged.setdefault(name, (name, [], icon))[1].append(kind)
        self.effect_kinds = {name: set(kinds) for name, (_, kinds, _) in merged.items()}
        self._fill_combo("effect", sorted(((name, name, icon) for name, (_, _, icon) in merged.items()), key=lambda e: e[0].lower()))

    def _fill_sections(self, key: str, sections: list[tuple[str, list[tuple[str, Any, Any]]]]) -> None:
        """A combo box with a disabled heading per group."""
        combo = self.combos[key]
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(self.ctx.t("wiki.all"), ALL)
        model = combo.model()
        for title, entries in sections:
            combo.addItem(f"— {title} —", None)
            if isinstance(model, QStandardItemModel):
                heading = model.item(combo.count() - 1)
                if heading is not None:
                    heading.setEnabled(False)
            for text, value, icon in entries:
                if icon:
                    combo.addItem(self.icons.icon(icon, 18), text, value)
                else:
                    combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(current)) if current is not None else 0)
        combo.blockSignals(False)

    def _fill_owners(self) -> None:
        kind = self.combos["source"].currentData()
        owners: dict[Any, str] = {}
        for item in self.items:
            for source in item.get("sources", []):
                if source.get("owner") and (kind in (None, ALL) or source["kind"] == kind):
                    owners.setdefault(source["owner"], self.source_owner_name(source))
        entries = sorted(owners.items(), key=lambda e: e[1])
        # the NPC filter refines the source filter: only with a source chosen
        self._fill_combo("owner", [(name, guid, self.asset_icon(guid)) for guid, name in entries] if kind not in (None, ALL) else [])
        self.combos["owner"].setEnabled(kind not in (None, ALL))

    def _filter_changed(self, key: str) -> None:
        if key == "source":
            self._fill_owners()
        self.refresh()

    def clear_filters(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        for combo in self.combos.values():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self._fill_owners()
        self.refresh()

    def matches(self, item: dict[str, Any]) -> bool:
        value = {key: combo.currentData() for key, combo in self.combos.items()}
        if value["slot"] not in (None, ALL) and item.get("allocation") != value["slot"]:
            return False
        if value["rarity"] not in (None, ALL) and item.get("rarity") != value["rarity"]:
            return False
        if value["niche"] not in (None, ALL) and item.get("niche") != value["niche"]:
            return False
        if value["target"] not in (None, ALL) and not (self.target_names.get(value["target"], set()) & self._targets[item["guid"]]):
            return False
        if value["effect"] not in (None, ALL):
            kinds = self.effect_kinds.get(value["effect"], set())
            if not any(self.line_kind(line) in kinds for line in self.all_lines(item)):
                return False
        sources = item.get("sources", [])
        if value["source"] not in (None, ALL) and not any(s["kind"] == value["source"] for s in sources):
            return False
        if value["owner"] not in (None, ALL) and not any(
            s.get("owner") == value["owner"] and value["source"] in (None, ALL, s["kind"]) for s in sources
        ):
            return False
        if value["dlc"] not in (None, ALL) and (item.get("dlc") or "base") != value["dlc"]:
            return False
        query = self.search.text().strip().lower()
        if query:
            haystack = [self.ctx.i18n.loca(item), str(item["guid"]), item.get("name") or ""]
            haystack += [self.ctx.i18n.loca(line.get("text"), "") for line in self.all_lines(item)]
            haystack += [self.name(g) for g in self._targets[item["guid"]]]
            if not any(query in text.lower() for text in haystack):
                return False
        return True

    # ------------------------------------------------------------------ list

    def refresh(self) -> None:
        table = self.table
        shown = [i for i in self.items if self.matches(i)]
        table.setSortingEnabled(False)
        table.setRowCount(len(shown))
        for row, item in enumerate(shown):
            name = SortableItem(self.ctx.i18n.loca(item))
            name.setIcon(self.icons.lazy_icon(item.get("icon")))
            name.setData(Qt.ItemDataRole.UserRole + 1, item["guid"])
            table.setItem(row, 0, name)
            guid = SortableItem(str(item["guid"]))
            guid.setData(Qt.ItemDataRole.UserRole, float(item["guid"]))
            guid.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row, 1, guid)
        table.setSortingEnabled(True)
        for row in range(table.rowCount()):
            table.setRowHeight(row, 38)
        self.count_label.setText(self.ctx.t("wiki.itemCount", shown=len(shown), total=len(self.items)))
        keep = next(
            (r for r in range(table.rowCount()) if (cell := table.item(r, 0)) and cell.data(Qt.ItemDataRole.UserRole + 1) == self.current),
            0,
        )
        if table.rowCount():
            table.selectRow(keep)
            cell = table.item(keep, 0)
            guid = cell.data(Qt.ItemDataRole.UserRole + 1) if cell else None
            if guid != self.current:
                self.current = guid
                self.show_item(self.by_guid.get(guid or -1))
        else:
            self.current = None
            clear_layout(self.details_layout)

    def _selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        cell = self.table.item(rows[0].row(), 0)
        if cell is None:
            return
        self.current = cell.data(Qt.ItemDataRole.UserRole + 1)
        self.show_item(self.by_guid.get(self.current or -1))

    # ------------------------------------------------------------------ details

    def show_item(self, item: dict[str, Any] | None) -> None:
        clear_layout(self.details_layout)
        if item is None:
            return
        ctx = self.ctx
        t = ctx.t
        self.details_layout.addWidget(self._header(item))
        self.details_layout.addWidget(separator())
        # niche and slot in a light blue box (like the sections)
        bar_box = Section()
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        niche = item.get("niche")
        niche_icon = ctx.data.icon_path(self.ui_icon("ItemNiche", niche))
        bar.addWidget(icon_row(niche_icon, f"<b>{html.escape(self.ui_text('ItemNiche', niche))}</b>"))
        bar.addStretch(1)
        slot = item.get("allocation")
        slot_icon = ctx.data.icon_path(self.ui_icon("ItemAllocation", slot))
        bar.addWidget(icon_row(slot_icon, f"<b>{html.escape(self.ui_text('ItemAllocation', slot))}</b>"))
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(bar)
        bar_box.add(holder)
        self.details_layout.addWidget(bar_box)
        self.details_layout.addWidget(separator())
        ship = item.get("allocation") == "Ship"
        if item.get("heroic"):
            # heroic items: the heroic (island-wide) effect first
            heroic = item["heroic"]
            title = t("wiki.heroicEffect") + (f": {ctx.i18n.loca(heroic.get('loca'), '')}" if heroic.get("loca") else "")
            self.details_layout.addWidget(self._effect_section(heroic, title, ship))
            self.details_layout.addWidget(separator())
        self.details_layout.addWidget(self._effect_section(item["effect"], "", ship))
        if item.get("boost") and any(b.get("lines") or b.get("functional") for b in item["boost"].get("buffs") or []):
            self.details_layout.addWidget(self._boost_section(item["boost"], item["effect"], ship))
        self.details_layout.addWidget(separator())
        self.details_layout.addWidget(self._price_section(item))
        self.details_layout.addWidget(separator())
        self.details_layout.addWidget(self._sources_section(item))
        self.details_layout.addStretch(1)

    def _header(self, item: dict[str, Any]) -> QWidget:
        ctx = self.ctx
        color = theme.RARITY_COLORS.get(item.get("rarity") or "", "#333333")
        header = QWidget()
        header.setObjectName("itemHeader")
        header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        header.setStyleSheet(
            f"QWidget#itemHeader {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {color}, stop:0.55 {QColor(color).darker(220).name()}, stop:1 {theme.BG_SECTION}); border: 1px solid {color}; }}"
        )
        row = QHBoxLayout(header)
        row.setContentsMargins(10, 10, 10, 10)
        icon = QLabel()
        icon.setPixmap(self.icons.pixmap(item.get("icon"), 112))
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.addWidget(rich(f"<span style='font-family:\"{theme.TITLE_FONT}\"; font-size:16pt'>{html.escape(ctx.i18n.loca(item))}</span>"))
        if item.get("description"):
            text.addWidget(rich(f"<i>{html.escape(ctx.i18n.loca(item['description'], ''))}</i>"))
        text.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addWidget(
            rich(
                f"<span style='font-family:\"{theme.TITLE_FONT}\"; font-size:12pt'>{html.escape(self.ui_text('Rarity', item.get('rarity')).upper())}</span>"
            )
        )
        bottom.addStretch(1)
        # the logo of the DLC the item comes with (the game's logo for the base game), its name as tooltip
        origin = str(item.get("dlc") or "base")
        logo = QLabel()
        logo.setPixmap(self.icons.pixmap(self.origin_icon(origin), 40))
        logo.setToolTip(self.origin_name(origin))
        bottom.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)
        guid = rich(f"<span style='color:{theme.FG_DIM}'>GUID {item['guid']}</span>")
        bottom.addWidget(guid, 0, Qt.AlignmentFlag.AlignVCenter)
        text.addLayout(bottom)
        row.addLayout(text, 1)
        return header

    def targets_html(self, effect: dict[str, Any], ship: bool = False) -> str:
        """Target names; pools are links whose popup lists the members (not for the ships of captains)."""
        parts: list[str] = []
        for guid in effect.get("targets") or []:
            name = html.escape(self.name(guid))
            if ship:
                parts.append(f"{icon_html(self.ctx.data.icon_path(self.ui_icon('ItemAllocation', 'Ship')), 20)} {name}")
            elif self.members(guid):
                parts.append(f"<a href='pool:{guid}' style='color:#7fb3ff'>{name}</a>")
            else:
                parts.append(f"{icon_html(self.ctx.data.icon_path(self.asset_icon(guid)), 20)} {name}")
        return ", ".join(parts)

    def _lines(self, section: Section, lines: list[dict[str, Any]], depth: int) -> None:
        unique = list({_line_key(line): line for line in lines}.values())
        for line in unique:
            entry = label(f"{'&nbsp;' * 4 * depth}{line_html(self.ctx, line, size=20)}")
            entry.setTextFormat(Qt.TextFormat.RichText)
            section.add(entry)

    def _effect_block(self, section: Section, effect: dict[str, Any], depth: int = 0, ship: bool = False) -> None:
        ctx = self.ctx
        t = ctx.t
        scope = effect.get("scope")
        targets = self.targets_html(effect, ship)
        if targets:
            # the game's wording: "Vigiles in range:", "Ships on Island:", ... (captains: just the ships)
            # "Local" on buildings other than the villa (All Granaries) reads as the game's "in range:"
            shown = "Radius" if scope == "Local" else scope
            scope_text = self.ui_text("Scope", shown) if shown and not ship and (self.ui_texts.get("Scope") or {}).get(shown) else ""
            head = rich(f"<b>{targets} {html.escape(scope_text)}</b>" if scope_text else f"<b>{targets}:</b>")
            head.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
            head.linkHovered.connect(self.pools.hover)
            head.linkActivated.connect(self.pools.pin)
            section.add(head)
        for buff in effect.get("buffs") or []:
            self._lines(section, buff.get("lines") or [], depth + 1)
            functional = buff.get("functional")
            if functional:
                # the buffed buildings give this effect to everything around them: the game's "Area Effect" with
                # the radius symbol and the lines below it (tooltip: which buildings give it)
                keyword = (self.ui_texts.get("keywords") or {}).get("areaEffect")
                title = ctx.i18n.loca(keyword, "") if keyword else t("wiki.areaEffect")
                radius = icon_html(ctx.data.ui_icon("scopeRadius"), 20)
                head = rich(
                    f"{'&nbsp;' * 4 * (depth + 1)}{radius} <span style='color:{theme.GOLD_SOFT}'><b>{html.escape(title)}</b></span>"
                )
                names = ", ".join(self.name(g) for g in effect.get("targets") or []) or t("wiki.theseBuildings")
                head.setToolTip(t("wiki.additionalEffectOf", buildings=names))
                section.add(head)
                for inner in functional.get("buffs") or []:
                    self._lines(section, inner.get("lines") or [], depth + 2)

    def _effect_section(self, effect: dict[str, Any], title: str, ship: bool = False) -> QWidget:
        section = Section(html.escape(title) if title else "")
        self._effect_block(section, effect, ship=ship)
        return section

    def _boost_section(self, boost: dict[str, Any], effect: dict[str, Any], ship: bool) -> QWidget:
        """Headed like the research that reveals boost conditions in the game ("Solutio Ad Hominem"), then the game's
        hint with the condition the game checks in brackets, then the boosted effect."""
        ctx = self.ctx
        t = ctx.t
        tech = ctx.data.techs.get(self.data.get("boostRevealTech") or -1)
        if tech:
            title = f"{icon_html(ctx.data.icon_path(tech.get('icon')), 22)} {html.escape(ctx.i18n.loca(tech))}"
        else:
            title = f"{icon_html(ctx.data.icon_path(ctx.data.ui_icons.get('boost')), 22)} {html.escape(t('wiki.boost'))}"
        section = Section(title)
        hint = ctx.i18n.loca(boost.get("hint"), "") if boost.get("hint") else ""
        checked = condition_inline(self.describer().lines(boost.get("condition")))
        if hint and checked:
            text = f"<i>{html.escape(hint)}</i> <span style='color:{theme.FG_DIM}'>({html.escape(checked)})</span>"
        else:
            text = f"<i>{html.escape(hint)}</i>" if hint else html.escape(checked)
        if text:
            line = rich(text)
            line.setToolTip(t("wiki.conditionChecked"))
            section.add(line)
        boosted = {"buffs": boost.get("buffs") or [], "targets": effect.get("targets") or [], "scope": effect.get("scope")}
        self._effect_block(section, boosted, ship=ship)
        return section

    def attribute_name(self, literal: str) -> str:
        return self.ctx.i18n.loca(self.ctx.data.need_attributes.get(literal), literal)

    def zone_name(self, literal: str) -> str:
        """A relation zone with the emperor ("EffortZone" -> the game's "Supporter")."""
        return zone_text(self.ctx.t, self.ui_texts.get("reputationZones") or {}, literal, self.ctx.i18n.loca)

    def describer(self) -> Describer:
        return Describer(self.ctx.t, self.name, self.members, self._condition_text, attribute=self.attribute_name, zone=self.zone_name)

    def origin_name(self, origin: str) -> str:
        """'DLC01' -> the DLC's name in the game ("base": the game's "Base Game")."""
        entry = (self.ui_texts.get("origins") or {}).get(origin) or {}
        if entry.get("loca"):
            return self.ctx.i18n.loca(entry["loca"], origin)
        if origin == "base":
            return self.ctx.t("wiki.baseGame")
        digits = "".join(c for c in origin if c.isdigit())
        return self.ctx.t(f"settings.dlc{int(digits)}") if digits else origin

    def origin_icon(self, origin: str) -> Any:
        """The DLC's logo; the game's logo for the base game."""
        if origin == "base":
            return self.ctx.data.ui_icons.get("baseGame")
        return ((self.ui_texts.get("origins") or {}).get(origin) or {}).get("icon")

    def _condition_text(self, text_id: int) -> str:
        values = (self.data.get("conditionTexts") or {}).get(str(text_id)) or {}
        return self.ctx.i18n.loca(values, "") if values else ""

    def _price_section(self, item: dict[str, Any]) -> QWidget:
        """Price in denarii; obsidian at a barter trader (Caecilia); prestige for heroic items; unique items have none."""
        ctx = self.ctx
        t = ctx.t
        section = Section()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        rarity = item.get("rarity")
        barter = item.get("barterPrice")
        if rarity == "Mythic":
            icon, title, value = (
                ctx.data.need_attributes.get("Prestige", {}).get("icon"),
                t("wiki.prestigeCost"),
                fmt(item.get("neededPrestige") or 0, 0),
            )
            icon_path = ctx.data.icon_path(icon)
        elif rarity == "Unique":
            icon_path, title, value = ctx.data.icon_of(MONEY), t("wiki.price"), self.ui_text("Rarity", "Unique")
        elif barter:
            icon_path, title, value = (
                ctx.data.icon_of(barter["good"]),
                t("wiki.barterPrice", good=self.name(barter["good"])),
                fmt(barter["amount"], 0),
            )
        else:
            icon_path, title, value = ctx.data.icon_of(MONEY), t("wiki.price"), fmt(item.get("tradePrice") or 0, 0)
        row.addWidget(icon_row(icon_path, f"<b>{html.escape(title)}</b>"))
        row.addStretch(1)
        row.addWidget(rich(f"<b>{html.escape(value)}</b>"))
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(row)
        section.add(holder)
        if item.get("neededPrestige") and rarity != "Mythic":
            section.add(rich(t("wiki.neededPrestige", prestige=fmt(item["neededPrestige"], 0))))
        return section

    def _sources_section(self, item: dict[str, Any]) -> QWidget:
        """Every source with its own chance (per reward pool), in two columns."""
        t = self.ctx.t
        section = Section(t("wiki.sources"))
        sources = item.get("sources") or []
        if not sources:
            section.add(label(t("wiki.noSource"), "dim"))
            return section
        grid_holder = QWidget()
        grid_holder.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(3)
        rows = (len(sources) + 1) // 2
        # NPCs of the same name (Valeria in Latium and in Aegyptus): their region, or "campaign"
        self._clashing = self.clashing_owners()
        for index, source in enumerate(sources):
            entry = label(self.source_html(source))
            entry.setTextFormat(Qt.TextFormat.RichText)
            grid.addWidget(entry, index % rows, index // rows)
        section.add(grid_holder)
        # quest rewards: open the quest line in the Quests page (like the achievements)
        quests = self.quest_data()
        owners = list(dict.fromkeys(s["owner"] for s in sources if s["kind"] == "quest" and s.get("owner")))
        if quests is not None and owners:
            buttons = QHBoxLayout()
            buttons.setContentsMargins(0, 4, 0, 0)
            for owner in owners:
                quest = quests.by_guid.get(owner)
                if quest is None:
                    continue
                button = QPushButton(t("wiki.openQuest", quest=quests.title(quest, self.ctx.language)))
                giver_icon = (quests.assets.get(quest.get("giver") or -1) or {}).get("icon")
                if giver_icon:
                    button.setIcon(self.icons.icon(giver_icon, 20))
                button.setToolTip(t("wiki.openQuestItemTip"))
                button.clicked.connect(lambda _=False, g=owner: self.open_quest(g))
                buttons.addWidget(button)
            buttons.addStretch(1)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            holder.setLayout(buttons)
            section.add(holder)
        return section

    def source_html(self, source: dict[str, Any]) -> str:
        t = self.ctx.t
        kind = source["kind"]
        text = t("wiki.source.contractTier", tier=int(source.get("tier", 0)) + 1) if kind == "contract" else t(f"wiki.source.{kind}")
        owner = "" if kind in ("visitors", "hallOfFame") else self.owner_html(source)
        chance = source.get("chance")
        tail = (
            f" <span style='color:{theme.GOLD_SOFT}'>[{percent_text(chance)}]</span>" if chance is not None and kind != "research" else ""
        )
        return f"<span style='color:{theme.FG_DIM}'>{html.escape(text)}</span>{' – ' + owner if owner else ''}{tail}"

    def clashing_owners(self) -> set[Any]:
        """Source NPCs that share their name with another NPC anywhere in the catalogue."""
        if getattr(self, "_all_clashing", None) is None:
            names: dict[str, set[Any]] = {}
            for item in self.items:
                for source in item.get("sources", []):
                    if source.get("owner") and source["kind"] not in ("quest", "hallOfFame"):
                        names.setdefault(self.source_owner_name(source), set()).add(source["owner"])
            self._all_clashing = {g for owners in names.values() if len(owners) > 1 for g in owners}
        return self._all_clashing

    def owner_html(self, source: dict[str, Any]) -> str:
        owner = source.get("owner")
        icon = icon_html(self.ctx.data.icon_path(self.asset_icon(owner)), 20)
        text = f"{icon}&nbsp;{html.escape(self.source_owner_name(source))}"
        if owner in self._clashing:
            entry = self.assets.get(str(owner)) or {}
            regions = entry.get("regions") or []
            if entry.get("campaign"):
                text += f" <span style='color:{theme.FG_DIM}'>({html.escape(self.ctx.t('wiki.campaign'))})</span>"
            elif len(regions) == 1:
                region = next((r for r in self.ctx.data.regions.values() if r.get("id") == regions[0]), None)
                if region is not None:
                    text += f" {icon_html(self.ctx.data.icon_path(region.get('icon')), 18)}"
        return text

    def retranslate(self) -> None:
        t = self.ctx.t
        self.search_label.setText(t("wiki.search"))
        self.search.setPlaceholderText(t("wiki.searchTip"))
        self.clear_button.setText(t("wiki.clearFilters"))
        for key, widget in self.filter_labels.items():
            widget.setText(t(f"wiki.filter.{key}"))
        self.table.setHorizontalHeaderLabels([t("wiki.itemName"), "GUID"])
        self._fill_filters()
        self.refresh()
        if self.current is not None:
            self.show_item(self.by_guid.get(self.current))


def condition_inline(lines: list[ConditionLine]) -> str:
    """The condition lines in one line: parts joined by "; ", the members of a "one of" group by " / "."""
    parts: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        members: list[str] = []
        while index + 1 < len(lines) and lines[index + 1].depth > line.depth:
            index += 1
            members.append(lines[index].text)
        parts.append(f"{line.text} {' / '.join(members)}" if members else line.text)
        index += 1
    return "; ".join(parts)


def _line_key(line: dict[str, Any]) -> str:
    return f"{(line.get('text') or {}).get('english', '')}|{line.get('value')}|{line.get('icon')}"


def percent_text(chance: float) -> str:
    """Chance per draw in percent with enough digits for tiny chances (0.0004 %)."""
    value = chance * 100
    if value >= 1:
        return f"{fmt(value, 1)} %"
    if value >= 0.01:
        return f"{fmt(value, 3)} %"
    return f"{value:.2g} %".replace(".", number_separators()[1])
