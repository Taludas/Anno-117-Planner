"""Main window: four in-game style tabs (Statistics | Calculator | Workshop | Wiki)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from paxplanner import __version__
from paxplanner.context import AppContext
from paxplanner.i18n import LANGUAGE_NAMES
from paxplanner.paths import DATA_DIR
from paxplanner.ui.calculator_tab import CalculatorTab
from paxplanner.ui.exchange_report import ExchangeActions
from paxplanner.ui.hub_tab import ResourceHubTab
from paxplanner.ui.offer_notice import NoticeBar
from paxplanner.ui.savegame_import import SavegameImporter
from paxplanner.ui.statistics_tab import StatisticsTab
from paxplanner.ui.update_check import UpdateChecker
from paxplanner.ui.widgets import Icons, TabStrip
from paxplanner.ui.wiki_tab import WikiTab


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.icons = Icons(ctx.data)
        icon_file = DATA_DIR / "app_icon.png"
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        # standard 1920 x 1080 window; on screens that cannot hold it (taskbar, 1080p) the app starts maximized
        screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        self.start_maximized = available is not None and (available.width() < 1920 or available.height() < 1080)
        if self.start_maximized and available is not None:
            self.resize(available.size())
        else:
            self.resize(1920, 1080)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(12, 8, 12, 4)
        self.tabs = TabStrip(["", "", "", ""], "mainTab")
        top.addWidget(self.tabs, 1)
        top.addSpacing(16)
        # shown when GitHub has a newer release (the check starts once the window is up, see app.py)
        self.update_button = QPushButton()
        top.addWidget(self.update_button)
        self.updates = UpdateChecker(ctx, self, self.update_button)
        self.language = QComboBox()
        for key, name in LANGUAGE_NAMES.items():
            if key in ctx.data.languages:
                self.language.addItem(name, key)
        self.language.setCurrentIndex(max(0, self.language.findData(ctx.language)))
        self.language.currentIndexChanged.connect(lambda: ctx.set_language(self.language.currentData()))
        top.addWidget(self.language)
        self.settings_button = QPushButton()
        self.settings_button.clicked.connect(self._settings)
        top.addWidget(self.settings_button)
        self.menu_button = QToolButton()
        self.menu_button.setText("☰")
        self.menu_button.setStyleSheet("font-size: 18pt; padding: 0 8px;")
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self)
        self.menu_button.setMenu(self.menu)
        top.addWidget(self.menu_button)
        layout.addLayout(top)
        # starred items newly on offer (Statistics → Item offers)
        self.notice_bar = NoticeBar(ctx)
        notice_row = QHBoxLayout()
        notice_row.setContentsMargins(12, 0, 12, 4)
        notice_row.addWidget(self.notice_bar)
        layout.addLayout(notice_row)
        self.tray: QSystemTrayIcon | None = None
        self._tray_offer: tuple[int, int] = (0, 0)

        self.stack = QStackedWidget()
        self.statistics = StatisticsTab(ctx, self.icons)
        self.calculator = CalculatorTab(ctx, self.icons)
        self.hub = ResourceHubTab(ctx, self.icons)
        self.wiki = WikiTab(ctx, self.icons)
        for page in (self.statistics, self.calculator, self.hub, self.wiki):
            self.stack.addWidget(page)
        self.tabs.currentChanged.connect(self.stack.setCurrentIndex)
        # savegame import: menu entries and the automatic merge of autosaves
        self.savegame = SavegameImporter(ctx, self)
        self.exchange = ExchangeActions(ctx, self)
        ctx.savegame = self.savegame
        ctx.openResearch.connect(self._open_research)
        ctx.openResearchTech.connect(self._open_research_tech)
        ctx.openTrader.connect(self._open_trader)
        ctx.openQuest.connect(self._open_quest)
        ctx.openUnlock.connect(self._open_unlock)
        self.statistics.offers_view.quest_data = self.wiki.quest_data
        self.statistics.offer_notifier.notice.connect(self._offer_notice)
        self.notice_bar.showRequested.connect(self._show_offer)
        self.statistics.offers_view.testRequested.connect(self._test_notice)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        ctx.languageChanged.connect(self.retranslate)
        ctx.planChanged.connect(self._update_title)
        self.retranslate()
        self.tabs.set_current(1 if ctx.plan.islands or not self.statistics.live.connected else 0)

    def retranslate(self) -> None:
        t = self.ctx.t
        self.language.blockSignals(True)
        self.language.setCurrentIndex(max(0, self.language.findData(self.ctx.language)))
        self.language.blockSignals(False)
        self._update_title()
        self.tabs.set_labels([t("game.statistics"), t("tab.calculator"), t("tab.hub"), t("tab.wiki")])
        self.menu.clear()
        self.settings_button.setText(t("game.settings"))
        actions = [
            (t("game.settings") + "…", self._settings),
            None,
            (t("menu.newPlan"), self._new_plan),
            (t("menu.openPlan"), self._open_plan),
            (t("menu.savePlanAs"), self._save_plan_as),
            None,
            (t("savegame.importNew"), self.savegame.import_new),
            (t("savegame.merge"), self.savegame.import_merge),
            None,
            (t("exchange.import") + " …", self.exchange.import_file),
            (t("exchange.export") + " …", self.exchange.export_file),
            None,
            (t("update.check"), self.updates.check_now),
            (t("menu.about"), self._about),
        ]
        for entry in actions:
            if entry is None:
                self.menu.addSeparator()
                continue
            action = QAction(entry[0], self)
            action.triggered.connect(entry[1])
            self.menu.addAction(action)
        automatic = QAction(t("update.auto"), self)
        automatic.setCheckable(True)
        automatic.setChecked(self.updates.automatic)
        automatic.toggled.connect(self.updates.set_automatic)
        self.menu.insertAction(self.menu.actions()[-1], automatic)
        self.updates.retranslate()

    def _update_title(self) -> None:
        """App name, version and the open plan, named like its file (what Open and Save as show)."""
        self.setWindowTitle(f"{self.ctx.t('app.title')} {__version__} – {self.ctx.plan_path.stem}")

    # ------------------------------------------------------------------ plan files

    def _open_research(self) -> None:
        self.tabs.set_current(2)
        self.hub.show_research()

    def _open_research_tech(self, tech: int) -> None:
        self._open_research()
        self.hub.research.show_tech(tech)

    def _open_trader(self, guid: int) -> None:
        self.tabs.set_current(2)
        self.hub.show_trader(guid)

    def _open_unlock(self, kind: str, guid: int) -> None:
        self.tabs.set_current(3)
        self.wiki.open_unlock({"kind": kind, "guid": guid})

    def _open_quest(self, guid: int) -> None:
        self.tabs.set_current(3)
        self.wiki.open_quest(guid)

    def _offer_notice(self, title: str, text: str, trader: int, item: int, windows: bool | None = None) -> bool:
        """A starred item newly on offer: the bar above the tabs, a Windows notification (unless switched off) and the
        task bar button flashes; nothing with the notices switched off (``windows`` given: the test, always). False if
        Windows was to show it but offers this app no tray notifications."""
        if windows is None and not self.ctx.settings.get("offer_notices", True):
            return True
        self.notice_bar.show_notice(title, text, trader, item)
        QApplication.alert(self)
        if not (self.ctx.settings.get("offer_notifications", True) if windows is None else windows):
            return True
        if not (QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()):
            return False
        if self.tray is None:
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip(self.ctx.t("app.title"))
            self.tray.messageClicked.connect(lambda: self._show_offer(*self._tray_offer))
            self.tray.activated.connect(lambda _: self._bring_to_front())
        self._tray_offer = (trader, item)
        self.tray.show()
        self.tray.showMessage(title, text, self.windowIcon(), 15000)
        return True

    def _test_notice(self) -> None:
        """ "Test" in Item offers: a notice now, in the bar and from Windows, whatever the tick says."""
        t = self.ctx.t
        if not self._offer_notice(t("offers.testTitle"), t("offers.testText"), 0, 0, windows=True):
            self.notice_bar.show_notice(t("offers.testTitle"), t("offers.noTray"), 0, 0)

    def _bring_to_front(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _show_offer(self, trader: int, item: int) -> None:
        """Statistics → Item offers with the offer chosen."""
        self._bring_to_front()
        self.tabs.set_current(0)
        self.statistics.page_strip.set_current(2)
        if item:  # not for the test notice
            self.statistics.offers_view.show_offer(trader, item)
        self.notice_bar.hide()

    def _settings(self) -> None:
        self.calculator.edit_game_settings()

    def _new_plan(self) -> None:
        if QMessageBox.question(self, self.ctx.t("menu.newPlan"), self.ctx.t("menu.newPlanConfirm")) == QMessageBox.StandardButton.Yes:
            self.ctx.new_plan()

    def _open_plan(self) -> None:
        file, _ = QFileDialog.getOpenFileName(
            self, self.ctx.t("menu.openPlan"), str(self.ctx.plan_path.parent), "Anno 117 Planner (*.json)"
        )
        if file:
            try:
                self.ctx.open_plan(Path(file))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                QMessageBox.warning(self, self.ctx.t("menu.openPlan"), str(e))

    def _save_plan_as(self) -> None:
        file, _ = QFileDialog.getSaveFileName(self, self.ctx.t("menu.savePlanAs"), str(self.ctx.plan_path), "Anno 117 Planner (*.json)")
        if file:
            self.ctx.save_plan_as(Path(file))
            self._update_title()

    def _about(self) -> None:
        manifest = self.ctx.data.manifest
        QMessageBox.about(
            self,
            self.ctx.t("menu.about"),
            self.ctx.t("about.text", version=__version__, game=manifest.get("gameVersion") or "?", exported=manifest.get("exported", "?")),
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        self.statistics.shutdown()
        if self.tray is not None:
            self.tray.hide()
        self.ctx.save_plan()
        self.ctx.save_settings()
        super().closeEvent(event)


__all__ = ["MainWindow", "Qt"]
