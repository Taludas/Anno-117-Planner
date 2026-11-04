"""Workshop page "Research": the in-game discovery tree to plan a research queue and its duration."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyleOptionGraphicsItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.model.research import QueueEntry, ResearchTree, format_minutes
from paxplanner.ui import theme
from paxplanner.ui.widgets import fmt, icon_html, label, remember_splitter

if TYPE_CHECKING:
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons

SCALE = 0.6  # tree pixels -> scene pixels
NODE_RADIUS = 24.0
CATEGORY_RADIUS = 42.0
STACK = 10  # Shift+click: levels of a repeatable discovery queued at once


class TechNode(QGraphicsItem):
    """One discovery: icon in a circle (gates: hexagon), state colours and the queue positions as badges."""

    def __init__(self, view: ResearchView, tech: int, icon: Any):
        super().__init__()
        self.view = view
        self.tech = tech
        self.icon = icon
        self.gate = bool(view.tree.techs[tech].get("gate"))
        self.repeatable = bool(view.tree.techs[tech].get("repeatable"))
        self.state = "locked"  # researched / queued / available / locked
        self.badges: list[tuple[int, bool]] = []  # (queue position, valid)
        self.small_icons: list[Any] = []  # under the node: lock + region (condition), lock + knowledge (gate), repeat
        self.count = 0  # repeatable: times researched
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(2)

    def boundingRect(self) -> QRectF:
        r = NODE_RADIUS + 14
        return QRectF(-r, -r, 2 * r, 2 * r + 12)

    def _shape_path(self) -> QPainterPath:
        path = QPainterPath()
        if self.gate:
            r = NODE_RADIUS + 2
            points = [
                QPointF(r, 0),
                QPointF(r / 2, r * 0.87),
                QPointF(-r / 2, r * 0.87),
                QPointF(-r, 0),
                QPointF(-r / 2, -r * 0.87),
                QPointF(r / 2, -r * 0.87),
            ]
            path.addPolygon(QPolygonF(points))
            path.closeSubpath()
        else:
            path.addEllipse(QPointF(0, 0), NODE_RADIUS, NODE_RADIUS)
        return path

    def shape(self) -> QPainterPath:
        return self._shape_path()

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = {"researched": QColor(theme.PARCHMENT), "queued": QColor("#3a3320")}.get(self.state, QColor("#1c2738"))
        border = {
            "researched": QColor(theme.GOLD),
            "queued": QColor(theme.GOLD),
            "available": QColor(theme.FG_MAIN),
        }.get(self.state, QColor("#3c4a60"))
        # solid background; only the icon of a discovery that is not reachable yet is dimmed
        painter.setPen(QPen(border, 3 if self.state == "queued" else 1.6))
        painter.setBrush(QBrush(fill))
        painter.drawPath(self._shape_path())
        if self.icon is not None and not self.icon.isNull():
            size = int(NODE_RADIUS * 1.3)
            painter.setOpacity(1.0 if self.state != "locked" else 0.45)
            painter.drawPixmap(int(-size / 2), int(-size / 2), size, size, self.icon)
            painter.setOpacity(1.0)
        if self.small_icons or self.count:
            size = 14
            count = f"{self.count}×" if self.count else ""
            painter.setFont(QFont(painter.font().family(), 8, QFont.Weight.Bold))
            text_width = painter.fontMetrics().horizontalAdvance(count) + 3 if count else 0
            width = len(self.small_icons) * (size + 2) + text_width + 6
            pill = QRectF(-width / 2, NODE_RADIUS + 1, width, size + 4)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(74, 86, 104, 235))
            painter.drawRoundedRect(pill, 5, 5)
            x = pill.left() + 3
            for pixmap in self.small_icons:
                painter.drawPixmap(int(x), int(pill.top() + 2), size, size, pixmap)
                x += size + 2
            if count:
                painter.setPen(QColor(theme.FG_MAIN))
                painter.drawText(QRectF(x, pill.top(), text_width, size + 4), Qt.AlignmentFlag.AlignCenter, count)
        if self.badges:
            text = ",".join(str(n) for n, _ in self.badges[:3]) + ("…" if len(self.badges) > 3 else "")
            font = QFont(painter.font().family(), 8, QFont.Weight.Bold)
            painter.setFont(font)
            width = max(16, painter.fontMetrics().horizontalAdvance(text) + 8)
            rect = QRectF(-NODE_RADIUS - 6, -NODE_RADIUS - 8, width, 15)
            valid = all(v for _, v in self.badges)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.GOLD if valid else theme.RED))
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(QColor("#1a1a1a" if valid else "#ffffff"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.view.toggle_researched(self.tech)
            elif event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.view.click(self.tech, STACK)
            else:
                self.view.click(self.tech)
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self.view.context_menu(self.tech, event.screenPos())
            event.accept()
        else:
            super().mousePressEvent(event)


class CategoryNode(QGraphicsItem):
    def __init__(self, name: str, icon: Any):
        super().__init__()
        self.name = name
        self.icon = icon
        self.setZValue(2)

    def boundingRect(self) -> QRectF:
        return QRectF(-CATEGORY_RADIUS - 60, -CATEGORY_RADIUS - 4, 2 * CATEGORY_RADIUS + 120, 2 * CATEGORY_RADIUS + 30)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme.GOLD), 2.5))
        painter.setBrush(QColor(theme.BG_SECTION))
        painter.drawEllipse(QPointF(0, 0), CATEGORY_RADIUS, CATEGORY_RADIUS)
        if self.icon is not None and not self.icon.isNull():
            size = int(CATEGORY_RADIUS * 1.4)
            painter.drawPixmap(int(-size / 2), int(-size / 2), size, size, self.icon)
        painter.setPen(QColor(theme.GOLD_SOFT))
        painter.setFont(QFont(painter.font().family(), 10, QFont.Weight.Bold))
        painter.drawText(
            QRectF(-CATEGORY_RADIUS - 60, CATEGORY_RADIUS + 2, 2 * CATEGORY_RADIUS + 120, 22), Qt.AlignmentFlag.AlignCenter, self.name
        )


TECH_MARK_MS = 4000


class TreeView(QGraphicsView):
    """Pans with the mouse, zooms with the wheel."""

    def __init__(self, scene: QGraphicsScene):
        super().__init__(scene)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(theme.BG_DEEP))

    def wheelEvent(self, event: Any) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)

    def fit(self) -> None:
        self.fitInView(self.scene().itemsBoundingRect().adjusted(-40, -40, 40, 40), Qt.AspectRatioMode.KeepAspectRatio)


class ResearchView(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons):
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        self.tree = ResearchTree(ctx.data)
        self.nodes: dict[int, TechNode] = {}
        self.entries: list[QueueEntry] = []
        self._positions: dict[int, int] = {}  # id of a queue entry -> its place in the queue (1-based)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)

        # queue panel
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        self.queue_title = label("", "section")
        ll.addWidget(self.queue_title)
        rate_row = QHBoxLayout()
        self.rate_label = QLabel()
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0, 100_000_000)
        self.rate.setDecimals(0)
        self.rate.setSingleStep(100)
        self.rate.setKeyboardTracking(False)
        self.rate.setValue(ctx.plan.knowledge_per_minute)
        self.rate.valueChanged.connect(self._rate_changed)
        self.from_plan = QPushButton()
        self.from_plan.clicked.connect(self._rate_from_plan)
        ll.addWidget(self.rate_label)  # own line: long translations do not squeeze the number
        rate_row.addWidget(self.rate, 1)
        rate_row.addWidget(self.from_plan)
        ll.addLayout(rate_row)
        self.summary = label("", "subtitle", wrap=True)
        ll.addWidget(self.summary)
        self.conditions = label("", wrap=True)
        self.conditions.setTextFormat(Qt.TextFormat.RichText)
        self.conditions_scroll = QScrollArea()
        self.conditions_scroll.setWidgetResizable(True)
        self.conditions_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.conditions_scroll.setWidget(self.conditions)
        self.conditions_scroll.setMaximumHeight(230)
        ll.addWidget(self.conditions_scroll)
        self.queue = QListWidget()
        self.queue.setIconSize(self.queue.iconSize().expandedTo(self.queue.iconSize()))
        self.queue.currentRowChanged.connect(self._select_row)
        ll.addWidget(self.queue, 1)
        buttons = QHBoxLayout()
        self.up_button = QPushButton()
        self.down_button = QPushButton()
        self.remove_button = QPushButton()
        self.clear_button = QPushButton()
        self.up_button.clicked.connect(lambda: self._move(-1))
        self.down_button.clicked.connect(lambda: self._move(1))
        self.remove_button.clicked.connect(self._remove_selected)
        self.clear_button.clicked.connect(self._clear)
        for button in (self.up_button, self.down_button, self.remove_button, self.clear_button):
            buttons.addWidget(button)
        ll.addLayout(buttons)
        self.done_button = QPushButton()
        self.done_button.clicked.connect(self._queue_done)
        ll.addWidget(self.done_button)
        self.export_button = QPushButton()
        self.export_button.clicked.connect(self._export_text)
        ll.addWidget(self.export_button)
        self.hint = label("", "dim", wrap=True)
        ll.addWidget(self.hint)
        left.setMinimumWidth(300)
        splitter.addWidget(left)

        # tree
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        bar = QHBoxLayout()
        self.fit_button = QPushButton()
        self.all_button = QPushButton()
        self.all_button.clicked.connect(self._research_all)
        bar.addWidget(self.all_button)
        self.reset_button = QPushButton()
        self.reset_button.clicked.connect(self._reset_all)
        bar.addWidget(self.reset_button)
        bar.addStretch(1)
        bar.addWidget(self.fit_button)
        rl.addLayout(bar)
        self.scene = QGraphicsScene(self)
        self.view = TreeView(self.scene)
        self.fit_button.clicked.connect(self.view.fit)
        rl.addWidget(self.view, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        remember_splitter(ctx, splitter, "research", [360, 1500])

        self._build_scene()
        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(self.refresh)
        self.retranslate()
        self._fitted = False

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if not self._fitted:
            self._fitted = True
            self.view.fit()

    # ------------------------------------------------------------------ texts

    def retranslate(self) -> None:
        t = self.ctx.t
        self.queue_title.setText(t("research.queue"))
        self.rate_label.setText(t("research.rate"))
        self.from_plan.setText(t("research.fromPlan"))
        self.from_plan.setToolTip(t("research.fromPlanTip"))
        self.clear_button.setText(t("research.clear"))
        self.done_button.setText(t("research.markDone"))
        self.export_button.setText(t("research.export"))
        self.export_button.setToolTip(t("research.exportTip"))
        self.done_button.setToolTip(t("research.markDoneTip"))
        self.hint.setText(t("research.hint"))
        self.fit_button.setText(t("research.fit"))
        self.all_button.setText(t("research.all"))
        self.all_button.setToolTip(t("research.allTip"))
        self.reset_button.setText(t("research.reset"))
        self.reset_button.setToolTip(t("research.resetTip"))
        # (the game font has no arrow glyphs: text buttons)
        self.up_button.setText(t("research.up"))
        self.down_button.setText(t("research.down"))
        self.remove_button.setText(t("research.remove"))
        for category, node in self._category_nodes.items():
            node.name = self.ctx.i18n.loca(self.ctx.data.tech_categories.get(category))
            node.setToolTip(self._category_tooltip(category))
            node.update()
        self.refresh()

    # ------------------------------------------------------------------ scene

    def _build_scene(self) -> None:
        tree = self.tree
        line_pen = QPen(QColor("#56657d"), 2)
        start_pen = QPen(QColor(theme.GOLD_SOFT), 2, Qt.PenStyle.DashLine)
        positions = {tech: tree.position(tech) for tech in tree.techs}
        for a, b in tree.edges():
            if a in tree.entry_gates or b in tree.entry_gates:
                continue
            (ax, ay), (bx, by) = positions[a], positions[b]
            self.scene.addLine(ax * SCALE, ay * SCALE, bx * SCALE, by * SCALE, line_pen).setZValue(0)
        self._category_nodes: dict[int, CategoryNode] = {}
        for guid, category in self.ctx.data.tech_categories.items():
            if not any(t["category"] == guid for t in tree.techs.values()):
                continue
            node = CategoryNode(self.ctx.i18n.loca(category), self.icons.pixmap(category.get("icon"), 64))
            cx, cy = float(category.get("x", 0.0)) * SCALE, float(category.get("y", 0.0)) * SCALE
            node.setPos(cx, cy)
            self.scene.addItem(node)
            self._category_nodes[guid] = node
            node.setToolTip(self._category_tooltip(guid))
            for tech, data in tree.techs.items():
                if data["category"] == guid and data.get("toCategory"):
                    x, y = positions[tech]
                    self.scene.addLine(cx, cy, x * SCALE, y * SCALE, start_pen).setZValue(0)
        layout = self.ctx.data.tech_layout
        self._lock = self.icons.pixmap(layout.get("lockIcon"), 32)
        self._repeat = self.icons.pixmap(layout.get("repeatIcon"), 32)
        self._knowledge = self.icons.pixmap((self.ctx.data.need_attributes.get("Knowledge") or {}).get("icon"), 32)
        for tech in tree.techs:
            if tech in tree.entry_gates:
                continue  # the category's first gate: its condition is shown on the category
            node = TechNode(self, tech, self.icons.pixmap(tree.techs[tech].get("icon"), 48))
            x, y = positions[tech]
            node.setPos(x * SCALE, y * SCALE)
            self.scene.addItem(node)
            self.nodes[tech] = node

    def _category_tooltip(self, category: int) -> str:
        loca = self.ctx.i18n.loca
        data = self.ctx.data.tech_categories.get(category) or {}
        blocks = [f"<b>{loca(data)}</b>"]
        if data.get("description"):
            blocks.append(f"<i>{loca(data['description'])}</i>")
        gate = self.tree.entry_gate(category)
        if gate and gate.get("description"):
            blocks.append(f"<b>{self.ctx.t('research.condition')}</b> {loca(gate['description'])}")
        return "<p style='margin:0'>" + "</p><p style='margin-top:6px; margin-bottom:0'>".join(blocks) + "</p>"

    def _small_icons(self, tech: int, state: str) -> list[Any]:
        """Badges under a node: lock (only while it is locked) + knowledge for gates / region for conditions."""
        data = self.tree.techs[tech]
        open_ = state in ("researched", "queued")
        icons: list[Any] = []
        if data.get("gate"):
            icons = [self._knowledge] if open_ else [self._lock, self._knowledge]
        elif data.get("condition"):
            regions = [self.icons.pixmap(b, 32) for b in data.get("badges") or []]
            icons = regions if open_ else [self._lock, *regions]
        if data.get("repeatable"):
            icons.append(self._repeat)
        return icons

    # ------------------------------------------------------------------ state

    @property
    def researched(self) -> set[int]:
        return set(self.ctx.plan.techs)

    def _tooltip(self, tech: int, entry_costs: list[QueueEntry]) -> str:
        t = self.ctx.t
        loca = self.ctx.i18n.loca
        data = self.tree.techs[tech]
        category = self.ctx.data.tech_categories.get(data["category"])
        blocks = [f"<b>{loca(data)}</b> <span style='color:gray'>({loca(category)})</span>"]
        if data.get("gate"):
            blocks.append(t("research.gate"))
            if data.get("description"):
                blocks.append(f"<b>{t('research.condition')}</b> {loca(data['description'])}")
        else:
            cost = self.tree.cost(tech, self._times_researched(tech))
            line = t("research.cost", cost=fmt(cost, 0))
            if data.get("repeatable"):
                line += "<br>" + t("research.repeatable", factor=fmt(float(data.get("repeatFactor") or 1.0), 2))
            blocks.append(line)
            if data.get("description"):
                blocks.append(f"<i>{loca(data['description'])}</i>")
            if data.get("condition"):
                blocks.append(f"<b>{t('research.condition')}</b> {loca(data['condition'])}")
        grants = []
        for effect in data.get("effectLines") or []:
            target = f"{loca(effect['target'])}: " if effect.get("target") else ""
            grants.append(f"{target}{loca(effect['text'])} <b>{effect.get('value') or ''}</b>")
        deposit = self._deposit_increase(tech)
        if deposit:
            grants.append(deposit[0])
        for reward in data.get("rewards") or []:
            grants.append(f"{loca(reward['text'])} <b>×{fmt(float(reward.get('amount') or 1), 0)}</b>")
        for unlock in data.get("unlocks") or []:
            grants.append(t("research.unlocksItem", item=loca(unlock)))
        if grants:
            blocks.append(f"<b>{t('research.effects')}</b><br>" + "<br>".join(dict.fromkeys(grants)))
        times = self._times_researched(tech) if data.get("repeatable") else 0
        if times:
            active = [self._scaled(line, times) for line in data.get("effectLines") or [] if line.get("value")]
            if deposit:
                active.append(deposit[1](times))
            active += [f"{loca(r['text'])} <b>×{fmt(float(r.get('amount') or 1) * times, 0)}</b>" for r in data.get("rewards") or []]
            text = f"<b>{t('research.timesResearched', n=times)}</b>"
            if active:
                text += "<br>" + t("research.activeTotal") + "<br>" + "<br>".join(active)
            blocks.append(text)
        state = []
        if tech in self.researched:
            state.append(f"<span style='color:{theme.GOLD}'>{t('research.opened' if data.get('gate') else 'research.researched')}</span>")
        for entry in entry_costs:
            state.append(t("research.queuedAt", n=self._positions[id(entry)], cost=fmt(entry.cost, 0)))
        if state:
            blocks.append("<br>".join(state))
        return "<p style='margin:0'>" + "</p><p style='margin-top:6px; margin-bottom:0'>".join(blocks) + "</p>"

    def _scaled(self, line: dict[str, Any], times: int) -> str:
        """Effect line of a repeatable for all researches: +5% researched 3 times -> +15%."""
        loca = self.ctx.i18n.loca
        value = str(line.get("value") or "")
        match = re.match(r"^([+-]?)([0-9]+(?:[.,][0-9]+)?)(.*)$", value.strip())
        if match:
            number = float(match.group(2).replace(",", ".")) * times
            value = f"{match.group(1)}{fmt(number, 2)}{match.group(3)}"
        target = f"{loca(line['target'])}: " if line.get("target") else ""
        return f"{target}{loca(line['text'])} <b>{value}</b>"

    def _deposit_increase(self, tech: int) -> tuple[str, Any] | None:
        """Volcano deposit raised by a discovery (Thermic Shock: +250 obsidian per island and research)."""
        for config in self.ctx.data.volcanoes:
            lode = config.get("lode") or {}
            if lode.get("increaseTech") == tech:
                product = self.ctx.name(lode.get("product"))
                amount = float(lode.get("increasePerTech") or 0.0)

                def line(times: int, product: str = product, amount: float = amount) -> str:
                    return self.ctx.t("research.deposit", product=product, amount=fmt(amount * times, 0))

                return line(1), line
        return None

    def _times_researched(self, tech: int) -> int:
        if tech not in self.researched:
            return 0
        return max(1, self.ctx.plan.tech_counts.get(tech, 1)) if self.tree.techs[tech].get("repeatable") else 1

    def refresh(self) -> None:
        plan = self.ctx.plan
        self.tree.speed = float(self.ctx.engine().difficulty_values("ResearchSpeed").get("ResearchSpeed", 1.0) or 1.0)
        if self.rate.value() != plan.knowledge_per_minute:  # another plan was opened
            self.rate.blockSignals(True)
            self.rate.setValue(plan.knowledge_per_minute)
            self.rate.blockSignals(False)
        researched = self.researched
        self.entries = self.tree.evaluate(plan.research_queue, researched, plan.tech_counts)
        self._positions = {id(entry): index for index, entry in enumerate(self.entries, start=1)}
        have = researched | {e.tech for e in self.entries}
        by_tech: dict[int, list[QueueEntry]] = {}
        for entry in self.entries:
            by_tech.setdefault(entry.tech, []).append(entry)
        for tech, node in self.nodes.items():
            queued = by_tech.get(tech, [])
            if tech in researched and not queued:
                node.state = "researched"
            elif queued:
                node.state = "queued"
            elif self.tree.reachable(tech, have):
                node.state = "available"
            else:
                node.state = "locked"
            node.badges = [(self._positions[id(e)], e.valid) for e in queued]
            node.small_icons = self._small_icons(tech, node.state)
            node.count = self._times_researched(tech) if self.tree.techs[tech].get("repeatable") else 0
            node.setToolTip(self._tooltip(tech, queued))
            node.update()
        self._fill_queue()

    def _fill_queue(self) -> None:
        t = self.ctx.t
        rate = self.rate.value()
        row = self.queue.currentRow()
        self.queue.blockSignals(True)
        self.queue.clear()
        for index, entry in enumerate(self.entries, start=1):
            data = self.tree.techs[entry.tech]
            name = self.ctx.i18n.loca(data)
            if data.get("repeatable") and entry.repeat:
                name += f" ({entry.repeat + 1}×)"
            when = format_minutes(entry.total / rate) if rate > 0 else "–"
            cost = fmt(entry.cost, 0)
            item = QListWidgetItem(self.icons.icon(data.get("icon"), 28), f"{index}. {name}\n    {cost} · {when}")
            if not entry.valid:
                item.setForeground(QColor(theme.RED))
                item.setToolTip(t("research.invalid"))
            elif data.get("condition") or data.get("gate"):
                item.setToolTip(self.ctx.i18n.loca(data.get("condition") or data.get("description")))
            self.queue.addItem(item)
        if 0 <= row < self.queue.count():
            self.queue.setCurrentRow(row)
        self.queue.blockSignals(False)
        total = self.entries[-1].total if self.entries else 0.0
        duration = format_minutes(total / rate) if rate > 0 else "–"
        needed = self.tree.requirements(self.entries, self.tree.techs)
        self.summary.setText(t("research.summary", count=len(self.entries), knowledge=fmt(total, 0), time=duration, gates=len(needed)))
        self._show_conditions(needed)

    def _show_conditions(self, needed: list[int]) -> None:
        """Gates to open and conditions of queued discoveries: what has to be achieved for the plan."""
        if not needed:
            self.conditions.setText("")
            self.conditions_scroll.setVisible(False)
            return
        loca = self.ctx.i18n.loca
        layout = self.ctx.data.tech_layout
        lock = icon_html(self.ctx.data.icon_path(layout.get("lockIcon")), 16)
        lines = [f"<b>{self.ctx.t('research.conditions')}</b>"]
        for tech in needed:
            data = self.tree.techs[tech]
            badges = "".join(icon_html(self.ctx.data.icon_path(b), 16) for b in data.get("badges") or [])
            text = loca(data.get("description") if data.get("gate") else data.get("condition"))
            lines.append(f"{lock}{badges} <b>{loca(data)}</b>: {text}")
        self.conditions.setText("<br>".join(lines))
        self.conditions_scroll.setVisible(True)

    # ------------------------------------------------------------------ actions

    def _save(self) -> None:
        self.ctx.plan_modified()

    def click(self, tech: int, times: int = 1) -> None:
        """Add the tech with the cheapest route to it; a queued (not repeatable) tech is removed instead.
        Gates are not researched: a click opens / closes them (their condition is met in the game).
        A repeatable tech is queued ``times`` times (one plan change for all of them)."""
        queue = self.ctx.plan.research_queue
        data = self.tree.techs[tech]
        if data.get("gate"):
            self.toggle_researched(tech)
            return
        if tech in queue and not data.get("repeatable"):
            queue.remove(tech)
        elif tech in self.researched and not data.get("repeatable"):
            return
        else:
            have = self.researched | set(queue)
            for step in self.tree.route(tech, have):
                if (step == tech or step not in have) and not self.tree.is_gate(step):
                    queue.append(step)
            if data.get("repeatable"):
                queue.extend([tech] * (times - 1))
        self._save()

    def toggle_researched(self, tech: int) -> None:
        techs = self.ctx.plan.techs
        if tech in techs:
            techs.remove(tech)
            self.ctx.plan.tech_counts.pop(tech, None)  # marked again later: researched once
        else:
            techs.append(tech)
            if tech in self.ctx.plan.research_queue and not self.tree.techs[tech].get("repeatable"):
                self.ctx.plan.research_queue = [t for t in self.ctx.plan.research_queue if t != tech]
        self._save()

    def context_menu(self, tech: int, pos: Any) -> None:
        t = self.ctx.t
        menu = QMenu(self)
        queue = self.ctx.plan.research_queue
        data = self.tree.techs[tech]
        if data.get("gate"):
            opened = tech in self.researched
            menu.addAction(t("research.closeGate") if opened else t("research.openGate"), lambda: self.toggle_researched(tech))
            menu.exec(pos)
            return
        if data.get("repeatable") or tech not in queue:
            menu.addAction(t("research.add"), lambda: self.click(tech))
        if data.get("repeatable"):
            menu.addAction(t("research.addFive"), lambda: self.click(tech, 5))
            menu.addAction(t("research.addTen"), lambda: self.click(tech, STACK))
        if tech in queue:
            menu.addAction(t("research.removeAll"), lambda: self._remove_tech(tech))
        menu.addSeparator()
        researched = tech in self.researched
        menu.addAction(t("research.unmark") if researched else t("research.mark"), lambda: self.toggle_researched(tech))
        times = self._times_researched(tech) if data.get("repeatable") else 0
        if times > 1:
            menu.addAction(t("research.levelDown", n=times, m=times - 1), lambda: self._level_down(tech))
        if researched or tech in queue:
            menu.addAction(t("research.resetNode"), lambda: self.reset_tech(tech))
        menu.exec(pos)

    def reset_tech(self, tech: int) -> None:
        """Back to the start for this one discovery: not researched (no levels) and out of the queue."""
        plan = self.ctx.plan
        plan.techs = [t for t in plan.techs if t != tech]
        plan.tech_counts.pop(tech, None)
        plan.research_queue = [t for t in plan.research_queue if t != tech]
        self._save()

    def _level_down(self, tech: int) -> None:
        """A repeatable discovery researched one time less."""
        plan = self.ctx.plan
        times = self._times_researched(tech)
        if times > 1:
            plan.tech_counts[tech] = times - 1
            self._save()

    def _remove_tech(self, tech: int) -> None:
        self.ctx.plan.research_queue = [t for t in self.ctx.plan.research_queue if t != tech]
        self._save()

    def show_tech(self, tech: int) -> None:
        """Centre the tree on a discovery, marked with a frame for a moment (buttons in other pages)."""
        node = self.nodes.get(tech)
        if node is None:
            return
        self._fitted = True
        self.view.resetTransform()
        self.view.centerOn(node)
        marker = self.scene.addRect(node.sceneBoundingRect().adjusted(-8, -8, 8, 8), QPen(QColor(theme.GOLD), 5))
        marker.setZValue(1000)
        QTimer.singleShot(TECH_MARK_MS, lambda: self.scene.removeItem(marker))

    def _select_row(self, row: int) -> None:
        if 0 <= row < len(self.entries):
            node = self.nodes.get(self.entries[row].tech)
            if node is not None:
                self.view.centerOn(node)

    def _move(self, delta: int) -> None:
        row = self.queue.currentRow()
        queue = self.ctx.plan.research_queue
        target = row + delta
        if 0 <= row < len(queue) and 0 <= target < len(queue):
            queue[row], queue[target] = queue[target], queue[row]
            self._save()
            self.queue.setCurrentRow(target)

    def _remove_selected(self) -> None:
        row = self.queue.currentRow()
        if 0 <= row < len(self.ctx.plan.research_queue):
            del self.ctx.plan.research_queue[row]
            self._save()

    def _clear(self) -> None:
        self.ctx.plan.research_queue = []
        self._save()

    def _research_all(self) -> None:
        """Mark the whole tree researched (repeatable discoveries once) - after asking, it replaces the plan's state."""
        t = self.ctx.t
        answer = QMessageBox.question(self, t("research.all"), t("research.allConfirm"))
        if answer != QMessageBox.StandardButton.Yes:
            return
        plan = self.ctx.plan
        plan.techs = list(self.tree.techs)
        plan.tech_counts = {g: 1 for g, tech in self.tree.techs.items() if tech.get("repeatable")}
        plan.research_queue = []
        self._save()

    def _reset_all(self) -> None:
        """Nothing researched and an empty queue - after asking, it replaces the plan's state."""
        t = self.ctx.t
        if QMessageBox.question(self, t("research.reset"), t("research.resetConfirm")) != QMessageBox.StandardButton.Yes:
            return
        plan = self.ctx.plan
        plan.techs = []
        plan.tech_counts = {}
        plan.research_queue = []
        self._save()

    def _queue_done(self) -> None:
        """The queue was researched: mark it in the plan (discovery effects apply in the calculator)."""
        plan = self.ctx.plan
        for gate in self.tree.requirements(self.entries, self.tree.techs):
            if self.tree.is_gate(gate) and gate not in plan.techs:
                plan.techs.append(gate)  # its condition was met on the way
        for tech in plan.research_queue:
            if tech in plan.techs and self.tree.techs.get(tech, {}).get("repeatable"):
                plan.tech_counts[tech] = max(1, plan.tech_counts.get(tech, 1)) + 1
            elif tech not in plan.techs:
                plan.techs.append(tech)
        plan.research_queue = []
        self._save()

    def plan_text(self) -> str:
        """The research plan as plain text to share: conditions, route with costs and times, totals."""
        t = self.ctx.t
        loca = self.ctx.i18n.loca
        rate = self.rate.value()
        total = self.entries[-1].total if self.entries else 0.0
        lines = [t("research.exportTitle"), ""]
        lines.append(t("research.exportRate", rate=fmt(rate, 0), speed=fmt(self.tree.speed * 100, 0)))
        lines.append(
            t(
                "research.summary",
                count=len(self.entries),
                knowledge=fmt(total, 0),
                time=format_minutes(total / rate) if rate > 0 else "–",
                gates=len(self.tree.requirements(self.entries, self.tree.techs)),
            )
        )
        needed = self.tree.requirements(self.entries, self.tree.techs)
        if needed:
            lines += ["", t("research.conditions")]
            for tech in needed:
                data = self.tree.techs[tech]
                text = loca(data.get("description") if data.get("gate") else data.get("condition"))
                plain = re.sub("<[^>]+>", "", re.sub(r"<br\s*/?>", " ", text))  # line breaks become spaces
                lines.append(f"- {loca(data)}: {re.sub(' +', ' ', plain)}")
        lines += ["", t("research.queue")]
        for index, entry in enumerate(self.entries, start=1):
            data = self.tree.techs[entry.tech]
            category = loca(self.ctx.data.tech_categories.get(data["category"]))
            name = loca(data) + (f" ({entry.repeat + 1}×)" if data.get("repeatable") and entry.repeat else "")
            when = format_minutes(entry.total / rate) if rate > 0 else "–"
            lines.append(f"{index:>3}. {name} [{category}] – {fmt(entry.cost, 0)} – {when}")
        return "\n".join(lines)

    def _export_text(self) -> None:
        text = self.plan_text()
        dialog = QDialog(self)
        dialog.setWindowTitle(self.ctx.t("research.export"))
        dialog.resize(760, 640)
        layout = QVBoxLayout(dialog)
        edit = QPlainTextEdit(text)
        edit.setReadOnly(True)
        layout.addWidget(edit, 1)
        buttons = QHBoxLayout()
        copy = QPushButton(self.ctx.t("research.copy"))
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(text))
        save = QPushButton(self.ctx.t("research.save"))
        save.clicked.connect(lambda: self._save_text(text))
        close = QPushButton(self.ctx.t("research.close"))
        close.clicked.connect(dialog.accept)
        for button in (copy, save):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        dialog.exec()

    def _save_text(self, text: str) -> None:
        file, _ = QFileDialog.getSaveFileName(self, self.ctx.t("research.save"), "research_plan.txt", "Text (*.txt)")
        if file:
            Path(file).write_text(text, encoding="utf-8")

    def _rate_changed(self, value: float) -> None:
        self.ctx.plan.knowledge_per_minute = value
        self._fill_queue()
        self.ctx.plan_modified()

    def _rate_from_plan(self) -> None:
        results = self.ctx.engine().solve()
        knowledge = sum(max(0.0, r.attributes.get("Knowledge", 0.0)) for r in results.values())
        self.rate.setValue(round(knowledge))
