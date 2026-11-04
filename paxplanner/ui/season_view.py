"""Season settings (Aegyptus): the Nile's harvest season (Shemu) and flood season (Akhet).

Floodplain production buildings yield an extra good every cycle in the harvest season and work at x0.25 during the
flood. The calculator evaluates every season separately and averages the output over the year (or uses one season).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHeaderView,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from paxplanner.context import AppContext
from paxplanner.model.engine import Engine
from paxplanner.model.project import IslandPlan, Plan, SeasonSettings
from paxplanner.ui.describe import effect_lines, target_summary
from paxplanner.ui.widgets import AutoRowsTable, Icons, fmt, label

COL_SEASON, COL_MINUTES, COL_SHARE, COL_EFFECTS = range(4)


class SeasonPanel(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, settings: SeasonSettings | None = None):
        """``settings``: others than the plan's (production sandbox)."""
        super().__init__()
        self.ctx = ctx
        t = ctx.t
        settings = settings or ctx.plan.seasons
        self.config: dict[str, Any] | None = ctx.data.seasons[0] if ctx.data.seasons else None
        layout = QVBoxLayout(self)
        if self.config is None:
            layout.addWidget(label(t("seasons.none"), "dim"))
            return
        region = ctx.i18n.loca(ctx.data.region_by_id.get(self.config["region"]))
        self.enabled = QCheckBox(t("seasons.enabled", region=region))
        self.enabled.setChecked(settings.enabled)
        layout.addWidget(self.enabled)

        form = QFormLayout()
        self.phase = QComboBox()
        self.phase.setIconSize(QSize(22, 22))
        self.phase.addItem(t("seasons.average"), None)
        for season in self.config["seasons"]:
            self.phase.addItem(icons.icon(season.get("icon"), 22), ctx.i18n.loca(season), season["guid"])
        self.phase.setCurrentIndex(max(0, self.phase.findData(settings.phase)))
        form.addRow(t("volcano.phase"), self.phase)
        layout.addLayout(form)

        self.unlocks: dict[int, QCheckBox] = {}
        # unlocks nothing in the game grants (Hapyography: apparently a scrapped discovery) are not offered
        for unlock in [u for u in self.config.get("unlocks", []) if u.get("obtainable")]:
            text = ctx.i18n.loca(unlock)
            if unlock.get("description"):
                text += f": {ctx.i18n.loca(unlock['description'])}"
            box = QCheckBox(text)
            box.setIcon(icons.icon(unlock.get("icon"), 22))
            box.setChecked(unlock["guid"] in settings.unlocks)
            box.setToolTip(t("seasons.unlockTip"))
            layout.addWidget(box)
            self.unlocks[unlock["guid"]] = box

        layout.addWidget(label(t("seasons.seasons"), "subtitle"))
        self.table = AutoRowsTable(len(self.config["seasons"]), 4, fit=True)
        self.table.setHorizontalHeaderLabels([t("seasons.season"), t("volcano.minutes"), t("volcano.share"), t("game.effects")])
        self.table.verticalHeader().setVisible(False)
        self.table.setIconSize(QSize(24, 24))
        self.table.horizontalHeader().setSectionResizeMode(COL_EFFECTS, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(COL_SEASON, 230)
        self.table.setColumnWidth(COL_MINUTES, 110)
        self.table.setColumnWidth(COL_SHARE, 80)
        for row, season in enumerate(self.config["seasons"]):
            self.table.setItem(row, COL_SEASON, QTableWidgetItem(icons.icon(season.get("icon"), 24), ctx.i18n.loca(season)))
            minutes = QTableWidgetItem(f"{fmt(season['duration'], 0)} min")
            minutes.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, COL_MINUTES, minutes)
            lines = []
            for entry in season["effects"]:
                effect = ctx.data.effects.get(entry["effect"])
                if effect:
                    targets = target_summary(ctx, effect["targets"], 3)
                    lines.append(f"{'; '.join(effect_lines(ctx, effect['buffs'])) or '–'}" + (f" → {targets}" if targets else ""))
            self.table.setItem(row, COL_EFFECTS, QTableWidgetItem("\n".join(lines)))
            share = QTableWidgetItem("")
            share.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, COL_SHARE, share)
        self.table.adjust_rows()
        layout.addWidget(self.table)

        layout.addWidget(label(t("volcano.result"), "subtitle"))
        self.summary = label("", wrap=True)
        layout.addWidget(self.summary)
        layout.addStretch(1)

        self.enabled.toggled.connect(self._update)
        self.phase.currentIndexChanged.connect(self._update)
        for box in self.unlocks.values():
            box.toggled.connect(self._update)
        self._update()

    def settings(self) -> SeasonSettings:
        if self.config is None:
            return self.ctx.plan.seasons
        return SeasonSettings(
            enabled=self.enabled.isChecked(),
            phase=self.phase.currentData(),
            unlocks=[guid for guid, box in self.unlocks.items() if box.isChecked()],
        )

    def _update(self) -> None:
        assert self.config is not None
        settings = self.settings()
        engine = Engine(self.ctx.data, Plan(seasons=settings))
        weights = engine.season_weights(self.config)
        for row, season in enumerate(self.config["seasons"]):
            cell = self.table.item(row, COL_SHARE)
            if cell is not None:
                cell.setText(f"{fmt(weights.get(season['guid'], 0.0) * 100, 1)}%")
        for widget in (self.phase, self.table, *self.unlocks.values()):
            widget.setEnabled(settings.enabled)
        if not settings.enabled:
            self.summary.setText(self.ctx.t("seasons.noEffects"))
            return
        # average output of a floodplain building (all seasons combined, as the calculator uses it)
        lines = []
        session = next((s["guid"] for s in self.ctx.data.playable_sessions() if s["regionId"] == self.config["region"]), None)
        # buildings reached by a production effect of the seasons (floodplain farms, not the attribute effects)
        targets: set[int] = set()
        for season in self.config["seasons"]:
            for entry in season["effects"]:
                effect = self.ctx.data.effects.get(entry["effect"]) or {}
                calcs = [(self.ctx.data.buffs.get(b) or {}).get("calc") or {} for b in effect.get("buffs", [])]
                if any(c.get("productivity") or c.get("productivityFactor") or c.get("additionalOutputs") for c in calcs):
                    targets.update(effect.get("targets", []))
        factory = next((f for f in self.ctx.data.factories.values() if f.guid in targets and f.inputs == []), None)
        if session is not None and factory is not None:
            island = IslandPlan("season", session)
            plain = Engine(self.ctx.data, Plan(islands=[island], seasons=SeasonSettings(enabled=False))).boost(island, factory)
            boost = engine.boost(island, factory)
            output = boost.factor * (1 + boost.extra_same) / (plain.factor * (1 + plain.extra_same))
            lines.append(self.ctx.t("seasons.output", building=self.ctx.t("seasons.floodplain"), factor=fmt(output, 2)))
        for source in engine.season_sources(self.config["region"]):
            effect = self.ctx.data.effects.get(source.guid or -1)
            if effect and any((self.ctx.data.buffs.get(b) or {}).get("calc", {}).get("attributes") for b in effect["buffs"]):
                lines.append(f"<b>{self.ctx.i18n.loca(effect)}</b>: " + "; ".join(effect_lines(self.ctx, effect["buffs"], source.scale)))
        self.summary.setText("<br>".join(lines))
