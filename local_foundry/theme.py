import json
from pathlib import Path
from PySide6.QtGui import QFontDatabase
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtCore import Qt
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).parent / "assets"
TOKENS = json.loads((ASSETS / "theme.json").read_text())


def load_fonts() -> None:
    for font in (ASSETS / "vendor/fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))


def icon(name: str, color: str) -> QIcon:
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
    accent = accent or TOKENS["accent"]
    s, r, t = TOKENS["spacing"], TOKENS["radius"], TOKENS["type"]
    return f"""
    QWidget {{ background: {colors['bg']}; color: {colors['text']}; font-family: 'Inter Variable';
               font-size: {t['body']}px; }}
    QMainWindow, QDialog {{ background: {colors['bg']}; }}
    QFrame#sidebar, QFrame#card, QGroupBox {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                                          border-radius: {r['md']}px; }}
    QLabel#title {{ font-size: {t['title']}px; font-weight: 600; }}
    QLabel {{ background: transparent; }}
    QLabel#muted {{ color: {colors['muted']}; font-size: {t['small']}px; }}
    QLabel#badge {{ color: {accent}; background: {colors['elevated']}; padding: {s['sm']}px;
                    border-radius: {r['sm']}px; }}
    QPushButton, QToolButton {{ background: {colors['elevated']}; border: 1px solid {colors['border']};
                             border-radius: {r['sm']}px; padding: {s['sm']}px {s['md']}px; }}
    QPushButton:hover, QToolButton:hover {{ border-color: {accent}; }}
    QPushButton:disabled {{ color: {colors['muted']}; }}
    QPushButton#primary {{ background: {accent}; color: {TOKENS['on_accent']}; font-weight: 600; }}
    QPushButton#stop {{ color: {TOKENS['danger']}; }}
    QPushButton#stop:disabled {{ color: {colors['muted']}; }}
    QListWidget, QTextEdit, QPlainTextEdit, QTextBrowser, QLineEdit, QComboBox, QSpinBox {{
        background: {colors['panel']}; border: 1px solid {colors['border']};
        border-radius: {r['sm']}px; padding: {s['sm']}px; selection-background-color: {colors['elevated']}; }}
    QListWidget::item {{ padding: {s['md']}px; border-radius: {r['sm']}px; }}
    QListWidget::item:selected {{ background: {colors['elevated']}; color: {accent}; }}
    QTabWidget::pane {{ border: 1px solid {colors['border']}; border-radius: {r['sm']}px; }}
    QTabBar::tab {{ padding: {s['sm']}px {s['md']}px; background: {colors['panel']}; }}
    QTabBar::tab:selected {{ color: {accent}; border-bottom: 2px solid {accent}; }}
    QSplitter::handle {{ background: {colors['border']}; width: 1px; }}
    QScrollArea {{ border: none; }}
    QCheckBox {{ spacing: {s['sm']}px; }}
    QGroupBox {{ margin-top: {s['md']}px; padding: {s['md']}px; }}
    QToolTip {{ background: {colors['elevated']}; border: 1px solid {colors['border']}; }}
    """
