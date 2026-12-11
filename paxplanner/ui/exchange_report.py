"""Exchange file import and export in the main menu (exchange format R1-R4): the replace confirmation and the report of
what was carried through, not mapped, approximated, not provided and what differs from the file's computed values."""

from __future__ import annotations

import html
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QTextBrowser, QVBoxLayout, QWidget

from paxplanner.model.exchange import ExchangeError, ExchangeReport, ReportLine
from paxplanner.ui.widgets import label

if TYPE_CHECKING:
    from paxplanner.context import AppContext

SECTIONS = ("repaired", "differences", "not_mapped", "approximated", "carried", "not_provided")
SECTION_KEYS = {
    "repaired": "exchange.repaired",
    "differences": "exchange.differences",
    "not_mapped": "exchange.notMapped",
    "approximated": "exchange.approximated",
    "carried": "exchange.carried",
    "not_provided": "exchange.notProvided",
}
FILE_FILTER = "Anno 117 Exchange (*.json)"
# the computed values of a report line, by the calculator's own words
KINDS = {"residents": "game.residents", "buildings": "game.buildings", "imports": "calc.imports"}


def line_text(ctx: AppContext, line: ReportLine) -> str:
    """A report line in the UI language; codes in the parameters (reasons, yes/no) translated as well."""
    params: dict[str, Any] = {}
    for key, value in line.params.items():
        if key == "reason":
            value = ctx.t(f"exchange.reason.{value}")
        elif key == "kind" and value in KINDS:
            value = ctx.t(KINDS[value])
        elif isinstance(value, bool):
            value = "✓" if value else "–"
        params[key] = value
    return ctx.t(f"exchange.line.{line.code}", **params)


def report_html(ctx: AppContext, report: ExchangeReport) -> str:
    if report.empty():
        return f"<p>{html.escape(ctx.t('exchange.nothing'))}</p>"
    parts = []
    for section in SECTIONS:
        lines: list[ReportLine] = getattr(report, section)
        if lines:
            items = "".join(f"<li>{html.escape(line_text(ctx, line))}</li>" for line in lines)
            parts.append(f"<h3>{html.escape(ctx.t(SECTION_KEYS[section]))} ({len(lines)})</h3><ul>{items}</ul>")
    return "".join(parts)


class ExchangeReportDialog(QDialog):
    def __init__(self, ctx: AppContext, report: ExchangeReport, title: str, intro: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 620)
        layout = QVBoxLayout(self)
        layout.addWidget(label(intro, wrap=True))
        text = QTextBrowser()
        text.setHtml(report_html(ctx, report))
        layout.addWidget(text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class ExchangeActions:
    """The menu entries "Import exchange file" and "Export exchange file"."""

    def __init__(self, ctx: AppContext, window: QWidget):
        self.ctx = ctx
        self.window = window

    def _folder(self) -> str:
        return str(self.ctx.settings.get("exchange_folder") or self.ctx.plan_path.parent)

    def import_file(self) -> None:
        t = self.ctx.t
        file, _ = QFileDialog.getOpenFileName(self.window, t("exchange.import"), self._folder(), FILE_FILTER)
        if not file:
            return
        self.ctx.settings["exchange_folder"] = str(Path(file).parent)
        try:
            plan, report = self.ctx.read_exchange(Path(file))
        except ExchangeError as error:
            QMessageBox.warning(self.window, t("exchange.import"), t(f"exchange.error.{error.code}", **error.params))
            return
        except OSError as error:
            QMessageBox.warning(self.window, t("exchange.import"), str(error))
            return
        current = self.ctx.plan
        question = t(
            "exchange.replaceConfirm", plan=current.name, islands=len(current.islands), file=Path(file).name, count=len(plan.islands)
        )
        if QMessageBox.question(self.window, t("exchange.import"), question) != QMessageBox.StandardButton.Yes:
            return  # the open plan stays as it is (R2)
        self.ctx.apply_import(plan)
        ExchangeReportDialog(
            self.ctx, report, t("exchange.reportTitle"), t("exchange.importedIntro", file=Path(file).name), self.window
        ).exec()

    def export_file(self) -> None:
        t = self.ctx.t
        suggestion = str(Path(self._folder()) / f"{self.ctx.plan.name}.exchange.json")
        file, _ = QFileDialog.getSaveFileName(self.window, t("exchange.export"), suggestion, FILE_FILTER)
        if not file:
            return
        self.ctx.settings["exchange_folder"] = str(Path(file).parent)
        try:
            report = self.ctx.export_exchange(Path(file))
        except OSError as error:
            QMessageBox.warning(self.window, t("exchange.export"), str(error))
            return
        ExchangeReportDialog(
            self.ctx, report, t("exchange.reportTitle"), t("exchange.exportedIntro", file=Path(file).name), self.window
        ).exec()
