"""Patron overview like the in-game religion screen: local effects with devotion milestones, wonder, dominant effects."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolTip, QVBoxLayout, QWidget

from paxplanner.context import AppContext
from paxplanner.model.engine import active_wonder_patrons
from paxplanner.model.project import IslandPlan
from paxplanner.ui import theme
from paxplanner.ui.describe import effect_lines
from paxplanner.ui.widgets import clear_layout, fmt, label


class MilestoneTrack(QWidget):
    """Devotion bar with a diamond per milestone; hover a diamond to see what it unlocks."""

    def __init__(
        self,
        ctx: AppContext,
        effect: dict[str, Any] | None,
        milestones: list[dict[str, float]],
        devotion: float,
        target: float | None = None,
    ):
        super().__init__()
        self.ctx = ctx
        self.effect = effect
        self.milestones = milestones
        self.devotion = devotion
        # the island's Belief: the devotion rises (or falls) to it over time; milestones it reaches get a green frame
        self.target = target
        self.fill = theme.BEIGE_BAR  # colour of the reached part
        self.setMinimumHeight(46)
        self.setMouseTracking(True)

    def _x(self, index: int) -> float:
        # milestones are spread evenly (like in-game), not by devotion value
        count = max(1, len(self.milestones))
        return 14 + (self.width() - 28) * (index + 1) / count

    def _progress_x(self, devotion: float | None = None) -> float:
        devotion = self.devotion if devotion is None else devotion
        previous_x, previous_d = 14.0, 0.0
        for index, milestone in enumerate(self.milestones):
            x, d = self._x(index), milestone["devotion"]
            if devotion < d:
                fraction = (devotion - previous_d) / (d - previous_d) if d > previous_d else 0.0
                return previous_x + (x - previous_x) * max(0.0, fraction)
            previous_x, previous_d = x, d
        return previous_x

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = self.height() / 2
        p.setPen(QPen(QColor("#4b6488"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(14, y), QPointF(self.width() - 14, y))
        p.setPen(QPen(QColor(self.fill), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(14, y), QPointF(self._progress_x(), y))
        for index, milestone in enumerate(self.milestones):
            x = self._x(index)
            reached = self.devotion >= milestone["devotion"]
            by_belief = self.target is not None and self.target >= milestone["devotion"] and not reached
            size = 9
            diamond = QPolygonF([QPointF(x, y - size), QPointF(x + size, y), QPointF(x, y + size), QPointF(x - size, y)])
            p.setPen(QPen(QColor(theme.GREEN if by_belief else theme.GOLD_SOFT), 2.5 if by_belief else 1.5))
            p.setBrush(QColor(theme.PARCHMENT) if reached else QColor(theme.BG_SECTION))
            p.drawPolygon(diamond)
        if self.target is not None:
            # a small green mark below the bar where the island's Belief lies
            x = self._progress_x(self.target)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.GREEN))
            p.drawPolygon(QPolygonF([QPointF(x, y + 7), QPointF(x + 6, y + 16), QPointF(x - 6, y + 16)]))
        p.end()

    def tooltip(self, index: int, milestone: dict[str, float]) -> str:
        lines = effect_lines(self.ctx, self.effect["buffs"], milestone["buffScaling"]) if self.effect else []
        return self.ctx.t("patron.milestone", devotion=fmt(milestone["devotion"], 0)) + "<br>" + "<br>".join(lines)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        for index, milestone in enumerate(self.milestones):
            if abs(event.position().x() - self._x(index)) <= 10:
                QToolTip.showText(event.globalPosition().toPoint(), self.tooltip(index, milestone), self)
                return
        QToolTip.hideText()


class PatronOverview(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)

    def show_patron(
        self,
        patron: dict[str, Any] | None,
        devotion: float,
        island: IslandPlan | None = None,
        belief: float | None = None,
        belief_note: str = "",
    ) -> None:
        """``devotion``: the value being edited, for ``island`` (None: the sandbox, which is no island of the plan).
        ``belief``: the island's Belief as the plan computes it, which the devotion rises to over time (``belief_note``
        names island-wide bonuses in it, e.g. the restored Pyramid); milestones it reaches are shown."""
        clear_layout(self.layout_)
        if not patron:
            return
        ctx = self.ctx
        t = ctx.t
        engine = ctx.engine()
        if belief is not None:
            text = t("patron.belief", belief=fmt(belief, 0)) + (f" ({belief_note})" if belief_note else "")
            self.layout_.addWidget(label(text, "dim", wrap=True))
        for entry in patron["localEffects"]:
            effect = ctx.data.effects.get(entry["effect"])
            scale = engine.patron_scale(entry["milestones"], devotion)
            target_scale = engine.patron_scale(entry["milestones"], belief) if belief is not None else scale
            title = ctx.i18n.loca(entry.get("title")) if entry.get("title") else ctx.name(entry["effect"])
            if not scale:
                current = t("islandEffects.inactive")
            elif effect:
                current = "; ".join(effect_lines(ctx, effect["buffs"], scale))
            else:
                # active, but only for ships, troops, ... (not part of the app's data)
                current = t("islandEffects.activeOther")
            head = QHBoxLayout()
            head.addWidget(label(f"◆ <b>{title}</b>"))
            badge = QLabel(current)
            badge.setStyleSheet(f"border: 1px solid #4b6488; padding: 1px 6px; color: {theme.GREEN if scale else theme.FG_DIM};")
            head.addWidget(badge)
            head.addStretch(1)
            self.layout_.addLayout(head)
            if entry.get("description"):
                self.layout_.addWidget(label(ctx.i18n.loca(entry["description"]), "dim", wrap=True))
            if target_scale != scale:
                # the milestone the island's Belief leads to (higher, or lower when the Belief is below the devotion)
                if not target_scale:
                    reached = t("islandEffects.inactive")
                elif effect:
                    reached = "; ".join(effect_lines(ctx, effect["buffs"], target_scale))
                else:
                    reached = t("islandEffects.activeOther")
                self.layout_.addWidget(
                    label(t("patron.atBelief", effects=reached), "positive" if target_scale > scale else "negative", wrap=True)
                )
            self.layout_.addWidget(MilestoneTrack(ctx, effect, entry["milestones"], devotion, belief))
        wonder = ctx.data.effects.get(patron.get("wonder") or -1)
        # an effect (e.g. Vervactor's plough) or an unlock (troops, buildings, modules) known by its name only
        wonder_name = ctx.i18n.loca(wonder) if wonder else (ctx.i18n.loca(patron["wonderName"]) if patron.get("wonderName") else "")
        if wonder_name:
            threshold = ctx.data.religion_balancing.get("wonderThreshold", 4000)
            # unlocked by the devotion of all islands worshipping the patron, summed; then it works on every island
            if island is not None:
                active = patron["guid"] in active_wonder_patrons(ctx.data, ctx.plan.islands, (island, patron["guid"], devotion))
            else:
                active = devotion >= threshold or patron["guid"] in active_wonder_patrons(ctx.data, ctx.plan.islands)
            text = (
                f"<b>{t('patron.wonder')}: {wonder_name}</b> ({t('patron.from', devotion=fmt(threshold, 0))}, {t('patron.wonderGlobal')})"
            )
            if (
                island is not None
                and belief is not None
                and not active
                and patron["guid"] in active_wonder_patrons(ctx.data, ctx.plan.islands, (island, patron["guid"], belief))
            ):
                text += "<br>" + t("patron.wonderAtBelief")
            if patron.get("wonderDescription"):
                text += "<br>" + ctx.i18n.loca(patron["wonderDescription"])
            wonder_label = label(text, "positive" if active else "dim", wrap=True)
            self.layout_.addWidget(wonder_label)
        for entry in patron.get("dominantEffects", []):
            effect = ctx.data.effects.get(entry["effect"])
            title = ctx.i18n.loca(entry.get("title")) if entry.get("title") else ""
            details = "; ".join(effect_lines(ctx, effect["buffs"])) if effect else ""
            text = f"<b>{t('patron.dominant')}:</b> " + (f"{title} – " if title else "")
            text += details or (ctx.i18n.loca(entry["description"]) if entry.get("description") else "")
            if not details:
                text += f" <i>({t('settings.noProductionEffect')})</i>"
            self.layout_.addWidget(label(text, "dim", wrap=True))
