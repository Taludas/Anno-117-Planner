"""Savegame import in the app: as a new plan, merged into the open plan, and automatically from the game's autosaves.

The external tools (RdaConsole, FileDBReader, the .NET runtime) are only asked for once an import starts; their paths can
be changed in Settings -> Savegame import. Decoding runs in a background thread (a late game takes about half a minute).
"""

from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from paxplanner import __version__
from paxplanner.context import AppContext
from paxplanner.model.project import Plan
from paxplanner.paths import user_dir
from paxplanner.savegame.decode import ParseError
from paxplanner.savegame.importer import MergeReport, merge_savegame, read_savegame
from paxplanner.savegame.tools import DOTNET_URL, TOOLS, dotnet_ok, download_tool, tool_paths
from paxplanner.ui.widgets import label


def error_report(error: Exception) -> str:
    """The message of a failed import. A tool failure (ParseError) says what went wrong; any other error is a save the
    reader did not expect: the message names where it happened, the whole traceback goes to savegame_import.log in the
    user folder so players can send it."""
    if isinstance(error, ParseError):
        return str(error)
    frames = [f for f in traceback.extract_tb(error.__traceback__) if "paxplanner" in f.filename.replace("\\", "/")]
    where = f" ({Path(frames[-1].filename).name}:{frames[-1].lineno}, {frames[-1].name})" if frames else ""
    text = f"{type(error).__name__}: {error}{where}"
    try:
        log = user_dir() / "savegame_import.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(f"--- {stamp} planner {__version__}\n" + "".join(traceback.format_exception(error)) + "\n")
        text += f"\n\n{log}"
    except OSError:
        pass
    return text


AUTOSAVE_PATTERN = "*utosave*.a8s"
SETTLED_SECONDS = 20  # an autosave younger than this may still be written
DEFAULT_MINUTES = 10


def saves_folder() -> Path:
    """Where the game keeps its saves (Documents\\Anno 117 - Pax Romana\\accounts)."""
    return Path.home() / "Documents" / "Anno 117 - Pax Romana" / "accounts"


def newest_autosave(folder: Path) -> Path | None:
    """The most recently written autosave in the folder and its subfolders."""
    if not folder.is_dir():
        return None
    saves = [p for p in folder.rglob(AUTOSAVE_PATTERN) if p.is_file()]
    return max(saves, key=lambda p: p.stat().st_mtime, default=None)


# ---------------------------------------------------------------------- tools


class _Download(QThread):
    progress = Signal(str)
    failed = Signal(str)

    def __init__(self, ctx: AppContext, keys: list[str]):
        super().__init__()
        self.ctx = ctx
        self.keys = keys

    def run(self) -> None:
        for key in self.keys:
            self.progress.emit(key)
            try:
                download_tool(key, self.ctx.settings)
            except Exception as error:  # noqa: BLE001 - network, zip, GitHub errors of any kind
                self.failed.emit(f"{key}: {error}")
                return


class ToolSetupDialog(QDialog):
    """The two tools and the .NET runtime: found or not, download, or choose where they are."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        t = ctx.t
        self.setWindowTitle(t("savegame.setupTitle"))
        self.resize(760, 300)
        layout = QVBoxLayout(self)
        layout.addWidget(label(t("savegame.setupText"), wrap=True))
        grid = QGridLayout()
        self.status: dict[str, Any] = {}
        for row, key in enumerate(TOOLS):
            grid.addWidget(label(f"<b>{key}</b>"), row, 0)
            self.status[key] = label("")
            grid.addWidget(self.status[key], row, 1)
            browse = QPushButton(t("savegame.browse"))
            browse.clicked.connect(lambda _=False, k=key: self._browse(k))
            grid.addWidget(browse, row, 2)
        grid.addWidget(label(f"<b>{t('savegame.dotnet')}</b>"), len(TOOLS), 0)
        self.dotnet = label("", wrap=True)
        grid.addWidget(self.dotnet, len(TOOLS), 1)
        get = QPushButton(t("savegame.dotnetGet"))
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(DOTNET_URL)))
        grid.addWidget(get, len(TOOLS), 2)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        self.message = label("", "dim", wrap=True)
        layout.addWidget(self.message)
        row = QHBoxLayout()
        self.download = QPushButton(t("savegame.download"))
        self.download.clicked.connect(self._download)
        row.addWidget(self.download)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        layout.addLayout(row)
        self._thread: _Download | None = None
        self.refresh()

    def ready(self) -> bool:
        return all(tool_paths(self.ctx.settings).values()) and dotnet_ok()

    def refresh(self) -> None:
        t = self.ctx.t
        paths = tool_paths(self.ctx.settings)
        for key, widget in self.status.items():
            path = paths[key]
            widget.setText(str(path) if path else f"<span style='color:#e06c6c'>{t('savegame.notFound')}</span>")
        self.dotnet.setText(t("savegame.dotnetOk") if dotnet_ok() else f"<span style='color:#e06c6c'>{t('savegame.dotnetMissing')}</span>")
        self.download.setEnabled(any(path is None for path in paths.values()) and self._thread is None)
        self.ok.setEnabled(self.ready())

    def _browse(self, key: str) -> None:
        pattern = "*.exe" if sys.platform == "win32" else "*"
        file, _ = QFileDialog.getOpenFileName(self, key, str(Path.home()), f"{key} ({pattern})")
        if file:
            self.ctx.settings[TOOLS[key]["setting"]] = file
            self.ctx.save_settings()
            self.refresh()

    def _download(self) -> None:
        missing = [key for key, path in tool_paths(self.ctx.settings).items() if path is None]
        self._thread = _Download(self.ctx, missing)
        self._thread.progress.connect(lambda key: self.message.setText(self.ctx.t("savegame.downloading", tool=key)))
        self._thread.failed.connect(lambda error: self.message.setText(self.ctx.t("savegame.downloadFailed", error=error)))
        self._thread.finished.connect(self._downloaded)
        self.download.setEnabled(False)
        self._thread.start()

    def _downloaded(self) -> None:
        self._thread = None
        if all(tool_paths(self.ctx.settings).values()):
            self.message.setText("")
        self.ctx.save_settings()
        self.refresh()


def ensure_tools(ctx: AppContext, parent: QWidget | None) -> bool:
    """Ready to decode? Otherwise the setup dialog, once an import is about to start."""
    if all(tool_paths(ctx.settings).values()) and dotnet_ok():
        return True
    return ToolSetupDialog(ctx, parent).exec() == QDialog.DialogCode.Accepted


# ---------------------------------------------------------------------- import


class _Job(QThread):
    step = Signal(str)
    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, ctx: AppContext, save: Path):
        super().__init__()
        self.ctx = ctx
        self.save = save
        self.settings = dict(ctx.settings)
        self.language = ctx.language

    def run(self) -> None:
        try:
            plan, report = read_savegame(self.save, self.settings, self.ctx.data, self.language, self.step.emit)
        except Exception as error:  # noqa: BLE001 - tool failures, broken or unknown saves: shown to the player
            self.failed.emit(error_report(error))
            return
        self.done.emit(plan, report)


class SavegameImporter(QObject):
    """The menu entries and the autosave watcher of the main window."""

    def __init__(self, ctx: AppContext, window: QMainWindow):
        super().__init__(window)
        self.ctx = ctx
        self.window = window
        self.job: _Job | None = None
        self.progress: QProgressDialog | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_autosave)
        self.restart_autosave()

    # ------------------------------------------------------------------ menu

    def import_new(self) -> None:
        save = self._pick()
        if save is not None:
            self._run(save, self._new_plan, visible=True)

    def import_merge(self) -> None:
        save = self._pick()
        if save is not None:
            self._run(save, self._merge, visible=True)

    def _pick(self) -> Path | None:
        if not ensure_tools(self.ctx, self.window):
            return None
        folder = self.ctx.settings.get("savegame_folder") or str(saves_folder())
        file, _ = QFileDialog.getOpenFileName(self.window, self.ctx.t("savegame.pick"), folder, "Anno 117 (*.a8s)")
        return Path(file) if file else None

    def _run(self, save: Path, finish: Any, visible: bool) -> None:
        if self.job is not None:
            return
        self.job = _Job(self.ctx, save)
        self.job.done.connect(lambda plan, report: self._finished(save, plan, report, finish, visible))
        self.job.failed.connect(lambda error: self._failed(error, visible))
        if visible:
            self.progress = QProgressDialog(self.ctx.t("savegame.step.extract"), "", 0, 0, self.window)
            self.progress.setWindowTitle(self.ctx.t("savegame.progressTitle"))
            self.progress.setCancelButton(None)
            self.progress.setMinimumDuration(0)
            self.progress.show()
            self.job.step.connect(self._step)
        self.job.start()

    def _step(self, step: str) -> None:
        if self.progress is None:
            return
        t = self.ctx.t
        if step.startswith("session:"):
            _, n, total = step.split(":")
            self.progress.setLabelText(t("savegame.step.session", n=n, total=total))
        else:
            self.progress.setLabelText(t(f"savegame.step.{step}"))

    def _close_progress(self) -> None:
        if self.progress is not None:
            self.progress.close()
            self.progress = None
        self.job = None

    def _failed(self, error: str, visible: bool) -> None:
        self._close_progress()
        text = self.ctx.t("savegame.failed", error=self.ctx.t("savegame.toolsMissing") if error == "tools" else error)
        if visible:
            QMessageBox.warning(self.window, self.ctx.t("savegame.progressTitle"), text)
        else:
            self.window.statusBar().showMessage(text, 30000)

    def _finished(self, save: Path, plan: Plan, report: dict[str, Any], finish: Any, visible: bool) -> None:
        self._close_progress()
        finish(save, plan, report, visible)

    def _new_plan(self, save: Path, plan: Plan, report: dict[str, Any], visible: bool) -> None:
        t = self.ctx.t
        file, _ = QFileDialog.getSaveFileName(
            self.window, t("savegame.savePlan"), str(self.ctx.plan_path.parent / f"{save.stem}.json"), "Anno 117 Planner (*.json)"
        )
        if not file:
            return
        self.ctx.plan = plan
        self.ctx.save_plan_as(Path(file))
        self.ctx.plan_modified()
        text = t("savegame.doneNew", islands=len(plan.islands), file=save.name) + self.ghost_text(report)
        QMessageBox.information(self.window, t("savegame.progressTitle"), text)

    def _merge(self, save: Path, plan: Plan, report: dict[str, Any], visible: bool) -> None:
        result = merge_savegame(self.ctx.plan, plan, protected=bool(self.ctx.settings.get("savegame_protected", True)), data=self.ctx.data)
        self.ctx.plan_modified()
        text = self.summary(save, result) + self.ghost_text(report)
        if visible:
            QMessageBox.information(self.window, self.ctx.t("savegame.progressTitle"), text)
        else:
            self.window.statusBar().showMessage(text, 60000)

    def ghost_text(self, report: dict[str, Any]) -> str:
        """Goods on routes that only choose the pier (never shipped): no supply was derived from them."""
        ghosts = (report.get("trade") or {}).get("ghosts") or []
        if not ghosts:
            return ""
        routes = "; ".join(f"{g.get('name') or g['route']}: {self.ctx.name(g['product'])}" for g in ghosts)
        return "\n" + self.ctx.t("savegame.ghostCargo", routes=routes)

    def summary(self, save: Path, result: MergeReport) -> str:
        t = self.ctx.t
        text = t("savegame.doneMerge", file=save.name, updated=len(result.updated), added=len(result.added))
        if result.added:
            text += "\n" + t("savegame.addedIslands", islands=", ".join(result.added))
        if result.residences:
            text += "\n" + t("savegame.residencesTaken")
        return text

    # ------------------------------------------------------------------ autosaves

    def restart_autosave(self) -> None:
        self.timer.stop()
        if self.ctx.settings.get("savegame_autosave"):
            minutes = int(self.ctx.settings.get("savegame_minutes") or DEFAULT_MINUTES)
            self.timer.start(max(1, minutes) * 60_000)

    def check_autosave(self) -> None:
        """Merge the newest autosave if it is newer than the last one merged (and fully written)."""
        if self.job is not None or not self.ctx.settings.get("savegame_autosave"):
            return
        folder = Path(self.ctx.settings.get("savegame_folder") or saves_folder())
        save = newest_autosave(folder)
        if save is None:
            return
        written = save.stat().st_mtime
        if written <= float(self.ctx.settings.get("savegame_last_autosave") or 0) or time.time() - written < SETTLED_SECONDS:
            return
        if not (all(tool_paths(self.ctx.settings).values()) and dotnet_ok()):
            self.window.statusBar().showMessage(self.ctx.t("savegame.failed", error=self.ctx.t("savegame.toolsMissing")), 30000)
            return
        self.ctx.settings["savegame_last_autosave"] = written
        self.ctx.save_settings()
        self.window.statusBar().showMessage(self.ctx.t("savegame.autoRunning", file=save.name))
        self._run(save, self._merge, visible=False)


# ---------------------------------------------------------------------- settings tab


class SavegameSettingsPanel(QWidget):
    """Settings -> Savegame import: the tools' paths, protected mode and the automatic merge of autosaves."""

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        t = ctx.t
        layout = QVBoxLayout(self)
        layout.addWidget(label(t("savegame.toolsTip"), "dim", wrap=True))
        form = QFormLayout()
        self.paths: dict[str, QLineEdit] = {}
        found = tool_paths(ctx.settings)
        for key, info in TOOLS.items():
            row = QHBoxLayout()
            edit = QLineEdit(str(ctx.settings.get(info["setting"]) or found[key] or ""))
            edit.setPlaceholderText(t("savegame.notFound"))
            row.addWidget(edit, 1)
            browse = QPushButton(t("savegame.browse"))
            browse.clicked.connect(lambda _=False, e=edit, k=key: self._browse_tool(k, e))
            row.addWidget(browse)
            self.paths[key] = edit
            form.addRow(key, row)
        setup = QPushButton(t("savegame.setup"))
        setup.clicked.connect(self._setup)
        form.addRow("", setup)
        self.protected = QCheckBox(t("savegame.protected"))
        self.protected.setToolTip(t("savegame.protectedTip"))
        self.protected.setChecked(bool(ctx.settings.get("savegame_protected", True)))
        form.addRow("", self.protected)
        self.autosave = QCheckBox(t("savegame.autoOn"))
        self.autosave.setChecked(bool(ctx.settings.get("savegame_autosave")))
        form.addRow("", self.autosave)
        folder_row = QHBoxLayout()
        self.folder = QLineEdit(str(ctx.settings.get("savegame_folder") or saves_folder()))
        self.folder.setToolTip(t("savegame.folderTip"))
        folder_row.addWidget(self.folder, 1)
        browse = QPushButton(t("savegame.browse"))
        browse.clicked.connect(self._browse_folder)
        folder_row.addWidget(browse)
        form.addRow(t("savegame.folder"), folder_row)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 240)
        self.minutes.setSuffix(t("savegame.minutes"))
        self.minutes.setValue(int(ctx.settings.get("savegame_minutes") or DEFAULT_MINUTES))
        form.addRow(t("savegame.interval"), self.minutes)
        layout.addLayout(form)
        layout.addStretch(1)

    def _browse_tool(self, key: str, edit: QLineEdit) -> None:
        file, _ = QFileDialog.getOpenFileName(self, key, edit.text() or str(Path.home()))
        if file:
            edit.setText(file)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self.ctx.t("savegame.folder"), self.folder.text())
        if folder:
            self.folder.setText(folder)

    def _setup(self) -> None:
        self.apply()
        ToolSetupDialog(self.ctx, self).exec()
        found = tool_paths(self.ctx.settings)
        for key, edit in self.paths.items():
            edit.setText(str(found[key] or ""))

    def apply(self) -> None:
        settings = self.ctx.settings
        for key, edit in self.paths.items():
            settings[TOOLS[key]["setting"]] = edit.text().strip() or None
        settings["savegame_protected"] = self.protected.isChecked()
        settings["savegame_autosave"] = self.autosave.isChecked()
        settings["savegame_folder"] = self.folder.text().strip()
        settings["savegame_minutes"] = self.minutes.value()
        self.ctx.save_settings()
        importer = getattr(self.ctx, "savegame", None)
        if importer is not None:
            importer.restart_autosave()
