"""Splendour ranks of an island's wonders (Amphitheatre, Hippodrome).

Each rank raises the attributes of all buildings within the wonder's range (residences get more residents,
happiness, prestige, ...), gives residences supplied with the wonder's service extra attributes, and some ranks add
needs (Bread for Liberti, Horses for Equites and Patricians) or extra goods. Effects for buildings in range are
weighted with the share of the island's buildings the wonder reaches.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QGridLayout, QGroupBox, QVBoxLayout, QWidget

from paxplanner.context import AppContext
from paxplanner.model.project import IslandPlan, WonderSettings
from paxplanner.ui.describe import effect_lines, target_summary
from paxplanner.ui.widgets import Icons, NoWheelSpinBox, fmt, label


class WonderPanel(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, island: IslandPlan):
        super().__init__()
        self.ctx = ctx
        t = ctx.t
        region = ctx.data.session_region(island.session)
        layout = QVBoxLayout(self)
        self.rows: dict[int, tuple[NoWheelSpinBox, NoWheelSpinBox]] = {}
        wonders = [w for w in ctx.data.wonders.values() if not w.get("regions") or region in w["regions"]]
        if not wonders:
            layout.addWidget(label(t("wonder.none"), "dim", wrap=True))
        for wonder in wonders:
            settings = island.wonders.get(wonder["guid"], WonderSettings())
            box = QGroupBox(ctx.i18n.loca(wonder))
            grid = QGridLayout(box)
            icon = label()
            icon.setPixmap(icons.pixmap(wonder.get("icon"), 48))
            grid.addWidget(icon, 0, 0, 2, 1)
            rank = NoWheelSpinBox()
            rank.setRange(0, len(wonder["ranks"]))
            rank.setSpecialValueText(t("wonder.notBuilt"))
            rank.setValue(settings.rank)
            coverage = NoWheelSpinBox()
            coverage.setRange(0, 100)
            coverage.setSuffix(" %")
            coverage.setValue(round(settings.coverage))
            coverage.setToolTip(t("wonder.coverageTip", radius=fmt(wonder.get("streetDistance") or 0, 0)))
            grid.addWidget(label(t("wonder.rank")), 0, 1)
            grid.addWidget(rank, 0, 2)
            grid.addWidget(label(t("wonder.coverage")), 0, 3)
            grid.addWidget(coverage, 0, 4)
            grid.setColumnStretch(5, 1)
            details = label("", wrap=True)
            grid.addWidget(details, 1, 1, 1, 5)
            rank.valueChanged.connect(lambda _=0, w=wonder, r=rank, d=details: self._describe(w, r.value(), d))
            self._describe(wonder, settings.rank, details)
            self.rows[wonder["guid"]] = (rank, coverage)
            layout.addWidget(box)
        layout.addWidget(label(t("wonder.hint"), "dim", wrap=True))
        layout.addStretch(1)

    def _describe(self, wonder: dict[str, Any], rank: int, target: Any) -> None:
        ctx = self.ctx
        if rank <= 0:
            target.setText(ctx.t("wonder.notBuiltHint"))
            return
        data = wonder["ranks"][rank - 1]
        lines: list[str] = []
        title = ""
        # same as the calculation: this rank's effects plus the extra rewards of all reached ranks
        for effect_guid in [*data["effects"], *(r.get("additionalEffect") for r in wonder["ranks"][:rank])]:
            effect = ctx.data.effects.get(effect_guid) if effect_guid else None
            if not effect:
                continue
            title = title or ctx.i18n.loca(effect)
            details = "; ".join(effect_lines(ctx, effect["buffs"]))
            if details:
                lines.append(f"• {details} → {target_summary(ctx, effect['targets'], 4) or ctx.t('wonder.inRange')}")
        xp = ctx.t("wonder.xp", xp=fmt(data["requiredXp"], 0), decay=fmt(data["xpDecayPerMinute"], 0))
        target.setText(f"<b>{title}</b> <span style='color:gray'>({xp})</span><br>" + "<br>".join(lines))

    def apply(self, island: IslandPlan) -> None:
        wonders: dict[int, WonderSettings] = {}
        for guid, (rank, coverage) in self.rows.items():
            if rank.value() > 0:
                wonders[guid] = WonderSettings(rank=rank.value(), coverage=float(coverage.value()))
        island.wonders = wonders
