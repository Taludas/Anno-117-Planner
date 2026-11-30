"""Update notice: at start (switchable in the ☰ menu) the planner asks GitHub for its latest release. A newer one
shows a button in the top bar; its dialog has the release notes, the download of the archive into the Downloads
folder, the release page and "skip this version". ☰ → Check for updates asks again and also says when there is none.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from paxplanner import __version__
from paxplanner.context import AppContext
from paxplanner.update import RELEASES_PAGE, Release, download_release, is_newer, latest_release

AUTO_SETTING = "check_updates"
SKIPPED_SETTING = "update_skipped"


class _Check(QThread):
    found = Signal(object)  # Release | None
    failed = Signal(str)

    def run(self) -> None:
        try:
            self.found.emit(latest_release())
        except Exception as error:  # noqa: BLE001 - network, TLS, proxy errors of any kind
            self.failed.emit(str(error))


class _Fetch(QThread):
    progress = Signal(int, int)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, release: Release):
        super().__init__()
        self.release = release
        self.cancelled = False

    def run(self) -> None:
        def report(done: int, total: int) -> None:
            if self.cancelled:
                raise OSError("cancelled")
            self.progress.emit(done, total)

        try:
            self.done.emit(str(download_release(self.release, progress=report)))
        except Exception as error:  # noqa: BLE001
            self.failed.emit(str(error))


class UpdateDialog(QDialog):
    """The newer release: its notes and what to do."""

    def __init__(self, ctx: AppContext, release: Release, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.release = release
        self.skipped = False
        t = ctx.t
        self.setWindowTitle(t("update.title"))
        self.resize(720, 560)
        layout = QVBoxLayout(self)
        heading = QLabel(t("update.available", version=release.version, current=__version__))
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMarkdown(release.notes or t("update.noNotes"))
        layout.addWidget(self.notes, 1)
        row = QHBoxLayout()
        self.download = QPushButton(t("update.download"))
        self.download.setDefault(True)
        self.download.setEnabled(bool(release.download))
        if not release.download:
            self.download.setToolTip(t("update.noArchive"))
        self.download.clicked.connect(self.accept)
        page = QPushButton(t("update.page"))
        page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(release.page or RELEASES_PAGE)))
        skip = QPushButton(t("update.skip"))
        skip.clicked.connect(self._skip)
        later = QPushButton(t("update.later"))
        later.clicked.connect(self.reject)
        row.addWidget(self.download)
        row.addWidget(page)
        row.addStretch(1)
        row.addWidget(skip)
        row.addWidget(later)
        layout.addLayout(row)

    def _skip(self) -> None:
        self.skipped = True
        self.reject()


class UpdateChecker(QObject):
    """Checks for a newer release and drives the top bar button and the dialog."""

    def __init__(self, ctx: AppContext, window: QWidget, button: QPushButton):
        super().__init__(window)
        self.ctx = ctx
        self.window = window
        self.button = button
        self.release: Release | None = None
        self._check: _Check | None = None
        self._fetch: _Fetch | None = None
        self._progress: QProgressDialog | None = None
        button.setObjectName("updateButton")
        button.hide()
        button.clicked.connect(self.show_dialog)

    @property
    def automatic(self) -> bool:
        return bool(self.ctx.settings.get(AUTO_SETTING, True))

    def set_automatic(self, on: bool) -> None:
        self.ctx.settings[AUTO_SETTING] = bool(on)
        self.ctx.save_settings()

    def retranslate(self) -> None:
        if self.release:
            self.button.setText(self.ctx.t("update.button", version=self.release.version))
            self.button.setToolTip(self.ctx.t("update.available", version=self.release.version, current=__version__))

    # ------------------------------------------------------------------ checking

    def start(self) -> None:
        """The quiet check at start: only a newer release that wasn't skipped shows itself."""
        if self.automatic:
            self._run(manual=False)

    def check_now(self) -> None:
        self._run(manual=True)

    def _run(self, manual: bool) -> None:
        if self._check is not None:
            return
        self._check = _Check()
        self._check.found.connect(lambda release: self.found(release, manual))
        if manual:
            self._check.failed.connect(
                lambda error: QMessageBox.warning(self.window, self.ctx.t("update.title"), self.ctx.t("update.failed", error=error))
            )
        self._check.finished.connect(self._checked)
        self._check.start()

    def _checked(self) -> None:
        if self._check is not None:
            self._check.deleteLater()
        self._check = None

    def found(self, release: Release | None, manual: bool) -> None:
        if release is None or not is_newer(release.version):
            self.release = None
            self.button.hide()
            if manual:
                QMessageBox.information(self.window, self.ctx.t("update.title"), self.ctx.t("update.current", version=__version__))
            return
        if not manual and release.version == self.ctx.settings.get(SKIPPED_SETTING):
            return
        self.release = release
        self.retranslate()
        self.button.show()
        if manual:
            self.show_dialog()

    # ------------------------------------------------------------------ dialog and download

    def show_dialog(self) -> None:
        if self.release is None:
            return
        dialog = UpdateDialog(self.ctx, self.release, self.window)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if dialog.skipped:
            self.ctx.settings[SKIPPED_SETTING] = self.release.version
            self.ctx.save_settings()
            self.button.hide()
        elif accepted:
            self.download()

    def download(self) -> None:
        release = self.release
        if release is None or self._fetch is not None:
            return
        self._progress = QProgressDialog(
            self.ctx.t("update.downloading", file=release.file_name or ""), self.ctx.t("update.cancel"), 0, 0, self.window
        )
        self._progress.setWindowTitle(self.ctx.t("update.title"))
        self._progress.setMinimumDuration(0)
        self._fetch = _Fetch(release)
        self._progress.canceled.connect(self._cancel)
        self._fetch.progress.connect(self._advance)
        self._fetch.done.connect(self._saved)
        self._fetch.failed.connect(self._failed)
        self._fetch.finished.connect(self._fetched)
        self._fetch.start()
        self._progress.show()

    def _cancel(self) -> None:
        if self._fetch is not None:
            self._fetch.cancelled = True

    def _advance(self, done: int, total: int) -> None:
        if self._progress is None:
            return
        if total > 0:
            self._progress.setMaximum(1000)
            self._progress.setValue(min(1000, done * 1000 // total))

    def _close_progress(self) -> None:
        if self._progress is not None:
            self._progress.canceled.disconnect(self._cancel)
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None

    def _fetched(self) -> None:
        if self._fetch is not None:
            self._fetch.deleteLater()
        self._fetch = None

    def _saved(self, path: str) -> None:
        self._close_progress()
        box = QMessageBox(self.window)
        box.setWindowTitle(self.ctx.t("update.title"))
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(self.ctx.t("update.saved", path=path))
        folder = box.addButton(self.ctx.t("update.showFolder"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    def _failed(self, error: str) -> None:
        cancelled = self._fetch is not None and self._fetch.cancelled
        self._close_progress()
        if not cancelled:
            QMessageBox.warning(self.window, self.ctx.t("update.title"), self.ctx.t("update.failed", error=error))
