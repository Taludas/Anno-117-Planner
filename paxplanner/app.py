"""Entry point: ``python -m paxplanner`` (or the ``paxplanner`` script)."""

from __future__ import annotations

import json
import sys


def _loading_text() -> str:
    """The loading text in the language of the settings (before the app's data is read)."""
    from paxplanner.paths import I18N_DIR, user_dir

    try:
        settings = json.loads((user_dir() / "settings.json").read_text(encoding="utf-8"))
        language = settings.get("language") or "english"
        return json.loads((I18N_DIR / f"{language}.json").read_text(encoding="utf-8"))["app.loading"]
    except (OSError, ValueError, KeyError):
        return "Loading game data …"


def _splash():
    """The window that answers right away: the data and the pages take a few seconds to load."""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
    from PySide6.QtWidgets import QSplashScreen

    from paxplanner.paths import DATA_DIR
    from paxplanner.ui import theme

    pixmap = QPixmap(560, 240)
    pixmap.fill(QColor(theme.BG_DEEP))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor(theme.GOLD))
    painter.drawRect(0, 0, 559, 239)
    icon = QPixmap(str(DATA_DIR / "app_icon.png"))
    left = 24
    if not icon.isNull():
        painter.drawPixmap(
            24, 72, 96, 96, icon.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        left = 140
    painter.setPen(QColor(theme.PARCHMENT))
    painter.setFont(QFont(theme.TITLE_FONT, 22))
    painter.drawText(QRect(left, 70, 560 - left - 16, 56), Qt.AlignmentFlag.AlignVCenter, "Anno 117 Planner")
    painter.setPen(QColor(theme.GOLD_SOFT))
    painter.setFont(QFont(theme.BODY_FONT, 12))
    painter.drawText(QRect(left, 128, 560 - left - 16, 36), Qt.AlignmentFlag.AlignVCenter, _loading_text())
    painter.end()
    return QSplashScreen(pixmap)


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("Anno 117 Planner")
    app.setOrganizationName("anno-mods")
    from paxplanner.ui import theme

    theme.apply(app)
    splash = _splash()
    splash.show()
    app.processEvents()

    from paxplanner.context import AppContext
    from paxplanner.ui.main_window import MainWindow

    ctx = AppContext()
    app.processEvents()
    window = MainWindow(ctx)
    if window.start_maximized:
        window.showMaximized()
    else:
        window.show()
    splash.finish(window)
    window.updates.start()  # asks GitHub for a newer release in the background
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
