"""Visual style modeled after the Anno 117 menus (and the Anno 117 Item Inspector)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from paxplanner.paths import FONT_DIR

BG_DEEP = "#08131f"
BG_MAIN = "#0b192c"
BG_SECTION = "#162a45"
BG_ROW = "#1f3556"
BG_ROW_ALT = "#243c60"
BG_HOVER = "#2c4870"
BURGUNDY = "#5f032e"
BURGUNDY_LIGHT = "#7d1a45"
GOLD = "#d4af37"
GOLD_SOFT = "#c9b27c"
PARCHMENT = "#efe4cf"
FG_MAIN = "#f2ead8"
FG_DIM = "#a9b4c4"
GREEN = "#6fae2f"
GREEN_DARK = "#2f5a18"
RED = "#c0392b"
BEIGE_BAR = "#d9cfbd"

TITLE_FONT = "Playfair Display SC"
BODY_FONT = "Marcellus"
# The Roman fonts only cover Latin; these system fonts provide Cyrillic, Japanese, Korean and Chinese glyphs.
FALLBACK_FONTS = [
    "Segoe UI",
    "Yu Gothic UI",
    "Meiryo",
    "Malgun Gothic",
    "Microsoft YaHei UI",
    "Microsoft JhengHei UI",
    "Noto Sans CJK JP",
    "Noto Sans CJK KR",
    "Noto Sans CJK SC",
    "Noto Sans CJK TC",
    "DejaVu Sans",
]
_FALLBACK_CSS = ", ".join(f'"{name}"' for name in FALLBACK_FONTS)

RARITY_COLORS = {
    "Common": "#32a852",
    "Uncommon": "#32a852",
    "Rare": "#326ba8",
    "Epic": "#8032a8",
    "Legendary": "#d4af37",
    "Unique": "#eba117",
    "Mythic": "#cb643c",
}


def load_fonts() -> None:
    for file in FONT_DIR.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(file))


def title_font(size: int = 14, bold: bool = False) -> QFont:
    font = QFont(TITLE_FONT, size)
    font.setFamilies([TITLE_FONT, *FALLBACK_FONTS])
    font.setBold(bold)
    return font


def body_font(size: int = 11, bold: bool = False) -> QFont:
    font = QFont(BODY_FONT, size)
    font.setFamilies([BODY_FONT, *FALLBACK_FONTS])
    font.setBold(bold)
    return font


STYLESHEET_TEMPLATE = """
QWidget {{
    background: {BG_MAIN};
    color: {FG_MAIN};
    font-family: "{BODY_FONT}", {_FALLBACK_CSS};
    font-size: 11pt;
}}
QToolTip {{
    background: {BG_SECTION};
    color: {FG_MAIN};
    border: 1px solid {GOLD_SOFT};
    padding: 4px;
}}
QWidget#clear {{ background: transparent; }}
QFrame#hofLine {{ background: {GOLD_SOFT}; border: none; }}
QPushButton#hofOwned {{ background: #3f7a2a; color: {FG_MAIN}; padding: 6px 30px; }}
QPushButton#updateButton {{ background: {BURGUNDY}; color: {PARCHMENT}; border: 1px solid {GOLD}; padding: 4px 14px; font-weight: bold; }}
QPushButton#hofBuy {{ padding: 6px 40px; font-size: 14pt; }}
QFrame#panel, QWidget#panel {{
    background: {BG_SECTION};
    border: 1px solid #3a5070;
    border-radius: 3px;
}}
QFrame#panel[used="true"] {{ border: 1px solid {GOLD_SOFT}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-family: "{TITLE_FONT}", {_FALLBACK_CSS}; font-size: 20pt; color: {FG_MAIN}; }}
QLabel#subtitle {{ font-family: "{TITLE_FONT}", {_FALLBACK_CSS}; font-size: 14pt; color: {GOLD_SOFT}; }}
QLabel#section {{
    font-family: "{TITLE_FONT}", {_FALLBACK_CSS}; font-size: 13pt; color: {GOLD_SOFT};
    border-bottom: 1px solid {GOLD_SOFT}; padding-bottom: 2px;
}}
QLabel#dim {{ color: {FG_DIM}; }}
QLabel#positive {{ color: {GREEN}; }}
QLabel#negative {{ color: {RED}; }}

/* main tabs (Statistics | Calculator | Workshop | Wiki) */
QPushButton#mainTab {{
    font-family: "{TITLE_FONT}", {_FALLBACK_CSS}; font-size: 15pt;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #24406a, stop:1 #172c4b);
    color: {FG_MAIN};
    border: 1px solid #4b6488; border-bottom: 2px solid #4b6488;
    padding: 8px 28px; min-height: 30px;
}}
QPushButton#mainTab:hover {{ background: #2c4c7a; }}
QPushButton#mainTab:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {BURGUNDY_LIGHT}, stop:1 {BURGUNDY});
    border-bottom: 2px solid {PARCHMENT};
}}
/* sub tabs (Production | Attributes ... / Production over time | Buildings) */
QPushButton#subTab {{
    font-family: "{BODY_FONT}", {_FALLBACK_CSS}; font-size: 12pt;
    background: #1d3354; color: {FG_MAIN};
    border: 1px solid #3f5a80; padding: 5px 18px;
}}
QPushButton#subTab:hover {{ background: #26426a; }}
QPushButton#subTab:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {BURGUNDY_LIGHT}, stop:1 {BURGUNDY});
    border-bottom: 2px solid {PARCHMENT};
}}
QPushButton#filterButton {{
    background: #1d3354; border: 1px solid #3f5a80; padding: 4px; min-width: 34px; min-height: 26px;
}}
QPushButton#filterButton:checked {{ background: {BURGUNDY}; border-bottom: 2px solid {PARCHMENT}; }}

QPushButton {{
    background: #1d3354; color: {FG_MAIN};
    border: 1px solid #4b6488; border-radius: 2px; padding: 4px 12px;
}}
QPushButton:hover {{ background: {BG_HOVER}; border-color: {GOLD_SOFT}; }}
QPushButton:pressed {{ background: {BURGUNDY}; }}
QPushButton:disabled {{ color: #6b7a90; border-color: #2d3f5c; }}
QPushButton#accent {{ background: {BURGUNDY}; border: 1px solid {GOLD_SOFT}; font-family: "{TITLE_FONT}", {_FALLBACK_CSS}; }}
QPushButton#accent:hover {{ background: {BURGUNDY_LIGHT}; }}
QToolButton {{ background: transparent; border: none; color: {FG_MAIN}; }}
QToolButton:hover {{ background: {BG_HOVER}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: #0f2038; color: {FG_MAIN};
    border: 1px solid #3f5a80; border-radius: 2px; padding: 3px 6px;
    selection-background-color: {BURGUNDY};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {GOLD_SOFT}; }}
QComboBox QAbstractItemView {{
    background: {BG_SECTION}; color: {FG_MAIN}; selection-background-color: {BURGUNDY}; border: 1px solid {GOLD_SOFT};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; background: #24406a; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{ background: {BURGUNDY_LIGHT}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{UP_IMAGE}"); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{DOWN_IMAGE}"); width: 9px; height: 9px; }}
QComboBox::down-arrow {{ image: url("{DOWN_IMAGE}"); width: 11px; height: 11px; }}

QCheckBox {{ background: transparent; spacing: 6px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {GOLD_SOFT}; background: #0f2038; }}
QCheckBox::indicator:checked {{ background: {BURGUNDY}; image: url("{CHECK_IMAGE}"); border: 1px solid {PARCHMENT}; }}

QTreeWidget, QTreeView, QListWidget, QTableWidget, QTableView {{
    background: {BG_MAIN}; alternate-background-color: {BG_ROW_ALT};
    border: 1px solid #2f4566; outline: none;
}}
QTreeView::item, QListWidget::item, QTableView::item {{ padding: 3px; }}
QTreeView::item:selected, QListWidget::item:selected, QTableView::item:selected {{
    background: {BURGUNDY}; color: {FG_MAIN};
}}
QTreeView::item:hover, QListWidget::item:hover, QTableView::item:hover {{ background: {BG_HOVER}; }}
QTreeView::indicator, QListView::indicator, QTableView::indicator {{
    width: 14px; height: 14px; border: 1px solid {GOLD_SOFT}; background: #0f2038;
}}
QTreeView::indicator:checked, QListView::indicator:checked, QTableView::indicator:checked {{
    background: {BURGUNDY}; border: 1px solid {PARCHMENT}; image: url("{CHECK_IMAGE}");
}}
QTreeView::indicator:indeterminate {{ background: #5a3a4a; border: 1px solid {GOLD_SOFT}; image: url("{PARTIAL_IMAGE}"); }}
QHeaderView::section {{
    background: {BG_SECTION}; color: {GOLD_SOFT};
    border: none; border-bottom: 1px solid {GOLD_SOFT}; padding: 4px;
    font-family: "{TITLE_FONT}", {_FALLBACK_CSS};
}}
QScrollBar:vertical {{ background: {BG_DEEP}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #556b8c; min-height: 30px; border-radius: 4px; }}
QScrollBar:horizontal {{ background: {BG_DEEP}; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #556b8c; min-width: 30px; border-radius: 4px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollArea {{ border: none; }}
QSplitter::handle {{ background: #2a3f60; }}
QSplitter::handle:horizontal {{ width: 6px; margin: 0 1px; }}
QSplitter::handle:vertical {{ height: 6px; margin: 1px 0; }}
QSplitter::handle:hover {{ background: {GOLD_SOFT}; }}
QMenu {{ background: {BG_SECTION}; border: 1px solid {GOLD_SOFT}; }}
QMenu::item:selected {{ background: {BURGUNDY}; }}
QDialog {{ background: {BG_MAIN}; }}
QGroupBox {{
    border: 1px solid #3a5070; margin-top: 14px; padding-top: 6px;
    font-family: "{TITLE_FONT}", {_FALLBACK_CSS}; color: {GOLD_SOFT};
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; }}
QSlider::groove:horizontal {{ height: 6px; background: #0f2038; border: 1px solid #3f5a80; }}
QSlider::handle:horizontal {{ width: 12px; margin: -5px 0; background: {GOLD_SOFT}; border-radius: 3px; }}
QProgressBar {{ background: #0f2038; border: 1px solid #3f5a80; text-align: center; }}
QProgressBar::chunk {{ background: {GREEN}; }}
"""


def _arrow_images() -> tuple[str, str]:
    """White up/down triangles for spin boxes and combo boxes."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainter, QPixmap, QPolygonF

    from paxplanner.paths import user_dir

    folder = user_dir() / "ui"
    folder.mkdir(parents=True, exist_ok=True)
    up, down = folder / "arrow_up.png", folder / "arrow_down.png"
    for path, points in ((up, [(2, 22), (30, 22), (16, 8)]), (down, [(2, 10), (30, 10), (16, 24)])):
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(FG_MAIN))
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        painter.end()
        pixmap.save(str(path))
    return up.as_posix(), down.as_posix()


def _indicator_images() -> tuple[str, str]:
    """Draw the check mark / partial images for check boxes (Qt style sheets need image files)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainter, QPen, QPixmap

    from paxplanner.paths import user_dir

    folder = user_dir() / "ui"
    folder.mkdir(parents=True, exist_ok=True)
    check, partial = folder / "check.png", folder / "partial.png"
    for path, draw_check in ((check, True), (partial, False)):
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(PARCHMENT), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if draw_check:
            painter.drawPolyline([QPointF(7, 17), QPointF(13, 24), QPointF(25, 8)])
        else:
            painter.drawLine(QPointF(8, 16), QPointF(24, 16))
        painter.end()
        pixmap.save(str(path))
    return check.as_posix(), partial.as_posix()


def stylesheet() -> str:
    check, partial = _indicator_images()
    up, down = _arrow_images()
    values = {**globals(), "CHECK_IMAGE": check, "PARTIAL_IMAGE": partial, "UP_IMAGE": up, "DOWN_IMAGE": down}
    return STYLESHEET_TEMPLATE.format_map(values)


def apply(app: QApplication) -> None:
    load_fonts()
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG_MAIN))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(FG_MAIN))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0f2038"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(BG_ROW_ALT))
    palette.setColor(QPalette.ColorRole.Text, QColor(FG_MAIN))
    palette.setColor(QPalette.ColorRole.Button, QColor(BG_SECTION))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(FG_MAIN))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(BURGUNDY))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(FG_MAIN))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(BG_SECTION))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(FG_MAIN))
    app.setPalette(palette)
    app.setFont(body_font(11))
    app.setStyleSheet(stylesheet())
