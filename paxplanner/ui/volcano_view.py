"""Volcano settings (Latium DLC): the eruption cycle's phases and the effects they bring.

Every phase brings effects (Fertile Soil in bloom, Ashfall x0.25 on farms in the volcanic winter, mine collapses
during the eruption, ...). The calculator uses either one phase or the average over the whole cycle, each phase
weighted with its duration. Durations default to the game's base duration plus the average added time and can be
changed, because players stretch or shorten the phases.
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
from paxplanner.model.project import Plan, VolcanoSettings
from paxplanner.ui.describe import effect_lines, target_summary
from paxplanner.ui.widgets import AutoRowsTable, Icons, NoWheelSpinBox, centered, fmt, label

COL_PHASE, COL_MINUTES, COL_SHARE, COL_EFFECTS = range(4)


class VolcanoPanel(QWidget):
    def __init__(self, ctx: AppContext, icons: Icons, settings: VolcanoSettings | None = None, show_lode: bool = True):
        """``settings``: others than the plan's (production sandbox); ``show_lode``: show the deposit discovery."""
        super().__init__()
        self.ctx = ctx
        self.icons = icons
        t = ctx.t
        settings = settings or ctx.plan.volcano
        self.config: dict[str, Any] | None = ctx.data.volcanoes[0] if ctx.data.volcanoes else None
        layout = QVBoxLayout(self)
        if self.config is None:
            layout.addWidget(label(t("volcano.none"), "dim"))
            return

        self.enabled = QCheckBox(t("volcano.enabled", region=ctx.i18n.loca(ctx.data.region_by_id.get(self.config["region"]))))
        self.enabled.setChecked(settings.enabled)
        self.enabled.setToolTip(t("volcano.enabledTip"))
        layout.addWidget(self.enabled)

        form = QFormLayout()
        effects = [e for e in ctx.data.volcano_effects.values() if e["region"] == self.config["region"]]
        max_level = max((e["maxLevelWithTech"] for e in effects), default=1)
        self.level = NoWheelSpinBox()
        self.level.setRange(1, max_level)
        self.level.setValue(max(1, min(settings.level, max_level)))
        if effects:
            self.level.setToolTip(
                t(
                    "settings.volcanoLevelTip",
                    max=effects[0]["maxLevel"],
                    maxTech=effects[0]["maxLevelWithTech"],
                    tech=ctx.name(effects[0]["maximumIncreaseTech"]),
                )
            )
        form.addRow(t("volcano.level"), self.level)
        self.phase = QComboBox()
        self.phase.setIconSize(QSize(22, 22))
        self.phase.addItem(t("volcano.average"), None)
        for phase in self.config["phases"]:
            self.phase.addItem(icons.icon(phase.get("icon"), 22), ctx.i18n.loca(phase), phase["guid"])
        self.phase.setCurrentIndex(max(0, self.phase.findData(settings.phase)))
        form.addRow(t("volcano.phase"), self.phase)
        lode = self.config.get("lode") or {}
        self.lode_tech = lode.get("increaseTech")
        self.lode_count = NoWheelSpinBox()
        self.lode_count.setRange(0, 99)
        self.lode_count.setSuffix("×")
        if not show_lode:
            self.lode_tech = None
        if self.lode_tech is not None:
            self.lode_count.setValue(ctx.plan.tech_counts.get(self.lode_tech, 0) if self.lode_tech in ctx.plan.techs else 0)
            self.lode_count.setToolTip(
                t("volcano.lodeTechTip", good=ctx.name(lode.get("product")), amount=fmt(lode.get("increasePerTech", 0.0), 0))
            )
            form.addRow(t("volcano.lodeTech", tech=ctx.name(self.lode_tech)), self.lode_count)
        layout.addLayout(form)

        # effects that need an unlock (obsidian discoveries, Fertile Soil)
        layout.addWidget(label(t("volcano.unlocked"), "subtitle"))
        self.unlocked: dict[int, QCheckBox] = {}
        for entry in effects:
            effect = ctx.data.effects.get(entry["effect"])
            if not effect:
                continue
            text = f"{ctx.i18n.loca(effect)}: " + "; ".join(effect_lines(ctx, effect["buffs"]))
            if entry.get("unlockTech"):
                text += "  (" + t("settings.requires", name=ctx.name(entry["unlockTech"])) + ")"
            box = QCheckBox(text)
            box.setIcon(icons.icon(effect.get("icon"), 22))
            box.setChecked(entry["effect"] in settings.effects)
            box.setToolTip(ctx.i18n.loca(effect["description"]) if effect.get("description") else "")
            layout.addWidget(box)
            self.unlocked[entry["effect"]] = box

        # phases: duration (editable), share of the cycle and the effects
        layout.addWidget(label(t("volcano.phases"), "subtitle"))
        self.table = AutoRowsTable(len(self.config["phases"]), 4)
        self.table.setHorizontalHeaderLabels([t("volcano.phaseColumn"), t("volcano.minutes"), t("volcano.share"), t("game.effects")])
        self.table.verticalHeader().setVisible(False)
        self.table.setIconSize(QSize(24, 24))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_EFFECTS, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(COL_PHASE, 190)
        self.table.setColumnWidth(COL_MINUTES, 110)
        self.table.setColumnWidth(COL_SHARE, 80)
        self.minutes: dict[int, NoWheelSpinBox] = {}
        for row, phase in enumerate(self.config["phases"]):
            name = QTableWidgetItem(self.icons.icon(phase.get("icon"), 24), ctx.i18n.loca(phase))
            if phase.get("description"):
                name.setToolTip(ctx.i18n.loca(phase["description"]))
            self.table.setItem(row, COL_PHASE, name)
            spin = NoWheelSpinBox()
            spin.setRange(0, 24 * 60)
            spin.setSuffix(" min")
            default = Engine.default_phase_minutes(phase, self.config["phases"])
            spin.setValue(round(settings.durations.get(phase["guid"], default)))
            spin.setToolTip(
                t(
                    "volcano.minutesTip",
                    base=fmt(phase["duration"], 0),
                    min=fmt(phase.get("minAdded", 0.0), 0),
                    max=fmt(phase.get("maxAdded", 0.0), 0),
                )
                + (
                    "\n" + t("volcano.carriedTip", minutes=fmt(Engine.carried_minutes(self.config["phases"]), 0))
                    if phase.get("addsOvertime")
                    else ""
                )
            )
            self.table.setCellWidget(row, COL_MINUTES, centered(spin, 105))
            self.minutes[phase["guid"]] = spin
            lines = []
            for effect_guid in phase["effects"]:
                effect = ctx.data.effects.get(effect_guid)
                if not effect:
                    continue
                details = "; ".join(effect_lines(ctx, effect["buffs"]))
                targets = target_summary(ctx, effect["targets"], 3)
                lines.append(f"{ctx.i18n.loca(effect)}: {details or '–'}" + (f" → {targets}" if targets and details else ""))
            effects_item = QTableWidgetItem("\n".join(lines))
            effects_item.setToolTip("\n".join(lines))
            self.table.setItem(row, COL_EFFECTS, effects_item)
            share = QTableWidgetItem("")
            share.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, COL_SHARE, share)
        self.table.adjust_rows()
        layout.addWidget(self.table, 1)

        layout.addWidget(label(t("volcano.result"), "subtitle"))
        self.summary = label("", wrap=True)
        layout.addWidget(self.summary)

        self.enabled.toggled.connect(self._update)
        self.level.valueChanged.connect(self._update)
        self.phase.currentIndexChanged.connect(self._update)
        for box in self.unlocked.values():
            box.toggled.connect(self._update)
        for spin in self.minutes.values():
            spin.valueChanged.connect(self._update)
        self._update()

    def apply_lode_tech(self, plan: Plan) -> None:
        """Repeatable discovery that raises the deposit maximum (Thermic Shock): stored like the other discoveries."""
        if self.config is None or self.lode_tech is None:
            return
        count = self.lode_count.value()
        plan.techs = [g for g in plan.techs if g != self.lode_tech] + ([self.lode_tech] if count else [])
        if count:
            plan.tech_counts[self.lode_tech] = count
        else:
            plan.tech_counts.pop(self.lode_tech, None)

    def settings(self) -> VolcanoSettings:
        if self.config is None:
            return self.ctx.plan.volcano
        durations = {}
        for phase in self.config["phases"]:
            value = float(self.minutes[phase["guid"]].value())
            if round(Engine.default_phase_minutes(phase, self.config["phases"])) != value:
                durations[phase["guid"]] = value
        return VolcanoSettings(
            enabled=self.enabled.isChecked(),
            level=self.level.value(),
            effects=[guid for guid, box in self.unlocked.items() if box.isChecked()],
            phase=self.phase.currentData(),
            durations=durations,
        )

    def _update(self) -> None:
        assert self.config is not None
        settings = self.settings()
        engine = Engine(self.ctx.data, Plan(volcano=settings))
        weights = engine.volcano_phase_weights(self.config)
        for row, phase in enumerate(self.config["phases"]):
            cell = self.table.item(row, COL_SHARE)
            if cell is not None:
                cell.setText(f"{fmt(weights.get(phase['guid'], 0.0) * 100, 1)}%")
        for widget in (self.level, self.phase, self.table, *self.unlocked.values(), *self.minutes.values()):
            widget.setEnabled(settings.enabled)
        lines = []
        for source in engine.volcano_sources(self.config["region"]):
            effect = self.ctx.data.effects.get(source.guid or -1)
            if effect:
                lines.append(f"<b>{self.ctx.i18n.loca(effect)}</b>: " + "; ".join(effect_lines(self.ctx, effect["buffs"], source.scale)))
        self.summary.setText("<br>".join(lines) if lines else self.ctx.t("volcano.noEffects"))
