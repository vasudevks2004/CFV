import json
from pathlib import Path
from PySide6.QtGui import QFontDatabase
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter
from PySide6.QtCore import Qt
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).parent / "assets"
TOKENS = json.loads((ASSETS / "theme.json").read_text())


def load_fonts() -> None:
    for font in (ASSETS / "vendor/fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))


def icon(name: str, color: str) -> QIcon:
    path = ASSETS / "controls" / f"{name}.svg"
    if not path.exists():
        path = ASSETS / "vendor/icons" / f"{name}.svg"
    data = path.read_bytes().replace(b"currentColor", color.encode())
    pixmap = QPixmap(22, 22)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(data).render(painter)
    painter.end()
    return QIcon(pixmap)


def stylesheet(mode: str = "dark", accent: str | None = None) -> str:
    colors = TOKENS[mode]
    accent = accent or colors["accent"]
    on_accent = "#252627" if QColor(accent).lightnessF() > 0.6 else "#faf9f5"
    controls = ASSETS / "controls"
    arrow = (controls / f"chevron-{mode}.svg").as_posix()
    check = (controls / ("check-dark.svg" if on_accent == "#252627" else "check-light.svg")).as_posix()
    s, r, t = TOKENS["spacing"], TOKENS["radius"], TOKENS["type"]
    return f"""
    QWidget {{ background: transparent; color: {colors['text']}; font-family: 'Inter Variable';
               font-size: {t['body']}px; }}
    QMainWindow, QDialog {{ background: {colors['bg']}; }}
    QWidget#content {{ background: {colors['bg']}; }}
    QFrame#sidebar {{ background: {colors['sidebar']}; border: none;
                      border-right: 1px solid {colors['border']}; }}
    QFrame#card, QGroupBox {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                             border-radius: {r['md']}px; }}
    QFrame#appHeader {{ border: none; border-bottom: 1px solid {colors['border']}; }}
    QLabel#title {{ font-size: {t['title']}px; font-weight: 600; }}
    QLabel {{ background: transparent; }}
    QLabel#muted {{ color: {colors['muted']}; font-size: {t['small']}px; }}
    QLabel#brandWordmark {{ font-size: 17px; font-weight: 600; }}
    QLabel#sidebarSection {{ color: {colors['muted']}; font-size: 11px; font-weight: 600; padding: 8px 10px 5px; }}
    QLabel#pageTitle {{ font-size: 14px; font-weight: 500; }}
    QLabel#status, QLabel#taskStatus {{ color: {colors['muted']}; font-size: 11px; }}
    QLabel#badge {{ color: {colors['muted']}; background: {colors['elevated']}; padding: 5px 8px;
                    border-radius: {r['sm']}px; font-size: 11px; }}
    QLabel#welcomeEyebrow {{ color: {colors['muted']}; font-size: 13px; }}
    QLabel#welcomeTitle {{ font-family: 'Georgia'; font-size: 36px; font-weight: 400; }}
    QLabel#welcomeSubtitle {{ color: {colors['muted']}; font-size: 14px; }}
    QLabel#composerHint {{ color: {colors['muted']}; font-size: 11px; }}
    QFrame#pluginCard {{ background: {colors['panel']}; border: 1px solid {colors['border']}; border-radius: {r['md']}px; }}
    QLabel#pluginName {{ font-size: 24px; font-weight: 600; }}
    QLabel#pluginSubtitle {{ color: {colors['muted']}; font-size: 13px; }}
    QLabel#pluginState {{ background: {colors['elevated']}; color: {colors['text']}; border-radius: 8px; padding: 5px 9px; font-size: 12px; }}
    QPushButton, QToolButton {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                               border-radius: {r['sm']}px; padding: 7px 12px; }}
    QPushButton:hover, QToolButton:hover {{ background: {colors['elevated']}; }}
    QPushButton:pressed, QToolButton:pressed {{ border-color: {colors['muted']}; }}
    QPushButton:disabled {{ color: {colors['muted']}; background: transparent; }}
    QPushButton#primary, QPushButton#sendButton {{ background: {accent}; color: {on_accent};
                                                 border: none; font-weight: 600; }}
    QPushButton#primary:hover, QPushButton#sendButton:hover {{ background: {accent}; border: 1px solid {colors['muted']}; }}
    QPushButton#sendButton:disabled {{ background: {colors['elevated']}; color: {colors['muted']}; }}
    QPushButton#primary:disabled {{ background: {colors['elevated']}; color: {colors['muted']}; }}
    QPushButton#sidebarButton {{ background: transparent; border: 1px solid {colors['border']};
                                text-align: left; padding: 10px 12px; }}
    QPushButton#sidebarButton:hover {{ background: {colors['elevated']}; }}
    QPushButton#modeButton {{ background: transparent; color: {colors['muted']}; border: none; padding: 7px 18px; }}
    QPushButton#modeButton:checked {{ background: {colors['elevated']}; color: {colors['text']}; font-weight: 600; }}
    QPushButton#ghost, QToolButton#ghost, QPushButton#messageCopy {{ background: transparent; border: none; color: {colors['muted']}; }}
    QPushButton#ghost:hover, QToolButton#ghost:hover, QPushButton#messageCopy:hover {{ background: {colors['elevated']}; color: {colors['text']}; }}
    QPushButton#messageCopy {{ padding: 3px 7px; font-size: 11px; }}
    QPushButton#suggestion {{ background: transparent; border: 1px solid {colors['border']};
                             text-align: left; padding: 13px 16px; border-radius: {r['md']}px; }}
    QPushButton#suggestion:hover {{ background: {colors['panel']}; border-color: {colors['muted']}; }}
    QPushButton#stop {{ color: {TOKENS['danger']}; }}
    QPushButton#stop:disabled {{ color: {colors['muted']}; }}
    QListWidget, QTextEdit, QPlainTextEdit, QTextBrowser, QLineEdit, QComboBox, QSpinBox {{
        background: {colors['panel']}; border: 1px solid {colors['border']};
        border-radius: {r['sm']}px; padding: {s['sm']}px; selection-background-color: {colors['elevated']};
        selection-color: {colors['text']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {colors['muted']}; }}
    QComboBox {{ padding-right: 25px; }}
    QComboBox::drop-down {{ border: none; width: 20px; }}
    QComboBox::down-arrow {{ image: url("{arrow}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                                selection-background-color: {colors['elevated']}; outline: none; }}
    QListWidget {{ outline: none; }}
    QListWidget::item {{ padding: 9px 10px; border-radius: {r['sm']}px; }}
    QListWidget::item:hover {{ background: {colors['elevated']}; }}
    QListWidget::item:selected {{ background: {colors['elevated']}; color: {colors['text']}; }}
    QListWidget#navigation, QListWidget#conversationHistory {{ background: transparent; border: none; padding: 0; }}
    QListWidget#navigation::item {{ padding: 6px 10px; }}
    QListWidget#conversationHistory::item {{ padding: 9px 10px; font-size: 12px; }}
    QLineEdit#sidebarSearch {{ background: transparent; border: 1px solid {colors['border']}; font-size: 12px; padding: 7px 10px; }}
    QFrame#composerCard {{ background: {colors['panel']}; border: 1px solid {colors['border']}; border-radius: {r['lg']}px; }}
    QPlainTextEdit#composerEditor {{ background: transparent; border: none; border-radius: 0; padding: 4px; font-size: 15px; }}
    QFrame#userMessage {{ background: {colors['user']}; border: none; border-radius: {r['md']}px; }}
    QFrame#assistantMessage {{ background: transparent; border: none; }}
    QLabel#messageRole {{ color: {colors['muted']}; font-size: 12px; font-weight: 600; }}
    QTextBrowser#messageBody {{ border: none; background: transparent; padding: 0; font-size: 15px; }}
    QTabWidget::pane {{ border: 1px solid {colors['border']}; border-radius: {r['sm']}px; }}
    QTabBar::tab {{ padding: {s['sm']}px {s['md']}px; background: {colors['panel']}; }}
    QTabBar::tab:selected {{ color: {colors['text']}; border-bottom: 2px solid {colors['text']}; }}
    QSplitter::handle {{ background: {colors['border']}; width: 1px; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 7px; margin: 3px 0; }}
    QScrollBar::handle:vertical {{ background: {colors['border']}; border-radius: 3px; min-height: 28px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ background: transparent; height: 7px; }}
    QScrollBar::handle:horizontal {{ background: {colors['border']}; border-radius: 3px; min-width: 28px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QCheckBox {{ spacing: {s['sm']}px; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; background: transparent;
                            border: 1px solid {colors['muted']}; border-radius: 4px; }}
    QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url("{check}"); }}
    QGroupBox {{ margin-top: {s['md']}px; padding: {s['md']}px; }}
    QToolTip {{ background: {colors['elevated']}; color: {colors['text']}; border: 1px solid {colors['border']}; padding: 5px; }}
    """
