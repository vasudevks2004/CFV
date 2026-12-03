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
    accent_color = QColor(accent)
    if not accent_color.isValid():
        accent = colors["accent"]
        accent_color = QColor(accent)
    # Compare actual luminance so custom yellows/greens stay readable too.
    channels = (accent_color.redF(), accent_color.greenF(), accent_color.blueF())
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
              for value in channels]
    luminance = sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    dark_contrast = (luminance + 0.05) / 0.06521
    light_contrast = 1.05 / (luminance + 0.05)
    on_accent = "#212121" if dark_contrast >= light_contrast else "#ffffff"
    if max(dark_contrast, light_contrast) < 4.5:
        on_accent = "#000000"
    controls = ASSETS / "controls"
    arrow = (controls / f"chevron-{mode}.svg").as_posix()
    check = (controls / ("check-light.svg" if on_accent == "#ffffff" else "check-dark.svg")).as_posix()
    s, r, t = TOKENS["spacing"], TOKENS["radius"], TOKENS["type"]
    return f"""
    QWidget {{ background: transparent; color: {colors['text']}; font-family: 'Inter Variable';
               font-size: {t['body']}px; }}
    QMainWindow, QDialog {{ background: {colors['bg']}; }}
    QWidget#content {{ background: {colors['bg']}; }}
    QFrame#sidebar {{ background: {colors['sidebar']}; border: none; }}
    QFrame#card, QGroupBox {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                             border-radius: {r['md']}px; }}
    QFrame#appHeader {{ border: none; }}
    QLabel#title {{ font-size: {t['title']}px; font-weight: 600; }}
    QLabel {{ background: transparent; }}
    QLabel#muted {{ color: {colors['muted']}; font-size: {t['small']}px; }}
    QLabel#brandWordmark {{ font-size: 17px; font-weight: 600; }}
    QLabel#sidebarSection {{ color: {colors['muted']}; font-size: 11px; font-weight: 500; padding: 8px 10px 5px; }}
    QLabel#pageTitle {{ font-size: 14px; font-weight: 600; }}
    QLabel#status, QLabel#taskStatus {{ color: {colors['muted']}; font-size: 11px; }}
    QLabel#badge {{ color: {colors['muted']}; background: {colors['elevated']}; padding: 5px 8px;
                    border-radius: {r['sm']}px; font-size: 11px; }}
    QLabel#welcomeEyebrow {{ color: {colors['muted']}; font-size: 12px; }}
    QLabel#welcomeTitle {{ font-size: 30px; font-weight: 600; }}
    QLabel#welcomeSubtitle {{ color: {colors['muted']}; font-size: 14px; }}
    QLabel#composerHint {{ color: {colors['muted']}; font-size: 11px; }}
    QLabel#setupTitle {{ font-size: 25px; font-weight: 600; }}
    QLabel#stepNumber {{ color: {colors['text']}; background: {colors['elevated']};
                        font-size: 12px; font-weight: 600; padding: 5px 9px; border-radius: 12px; }}
    QLabel#success {{ color: {colors['success']}; background: {colors['success_bg']};
                     padding: 10px 12px; border-radius: 10px; font-size: 13px; }}
    QLabel#problem {{ color: {colors['danger']}; background: {colors['problem_bg']};
                     padding: 10px 12px; border-radius: 10px; font-size: 13px; }}
    QFrame#setupCard {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                       border-radius: 16px; }}
    QFrame#preferenceQuestion, QFrame#workStatus {{ background: {colors['panel']};
        border: 1px solid {colors['border']}; border-radius: 12px; }}
    QLabel#componentTitle {{ color: {colors['text']}; font-size: 14px; font-weight: 600; }}
    QLabel#workSummary {{ color: {colors['text']}; font-size: 13px; font-weight: 500; }}
    QLabel#workSaved {{ color: {colors['success']}; background: {colors['success_bg']};
        padding: 3px 7px; border-radius: 7px; font-size: 11px; font-weight: 500; }}
    QFrame#pluginCard {{ background: {colors['panel']}; border: 1px solid {colors['border']}; border-radius: {r['md']}px; }}
    QLabel#pluginName {{ font-size: 24px; font-weight: 600; }}
    QLabel#pluginSubtitle {{ color: {colors['muted']}; font-size: 13px; }}
    QLabel#pluginState {{ background: {colors['elevated']}; color: {colors['text']}; border-radius: 8px; padding: 5px 9px; font-size: 12px; }}
    QPushButton, QToolButton {{ background: {colors['panel']}; border: 1px solid {colors['border']};
                               border-radius: {r['sm']}px; padding: 8px 12px; }}
    QPushButton:hover, QToolButton:hover {{ background: {colors['elevated']}; }}
    QPushButton:pressed, QToolButton:pressed {{ border-color: {colors['muted']}; }}
    QPushButton:disabled {{ color: {colors['muted']}; background: transparent; }}
    QPushButton#primary, QPushButton#sendButton {{ background: {accent}; color: {on_accent};
                                                 border: none; font-weight: 600; }}
    QPushButton#primary:hover, QPushButton#sendButton:hover {{ background: {accent}; border: 1px solid {colors['muted']}; }}
    QPushButton#sendButton:disabled {{ background: {colors['elevated']}; color: {colors['muted']}; }}
    QPushButton#primary:disabled {{ background: {colors['elevated']}; color: {colors['muted']}; }}
    QPushButton#sendButton {{ padding: 0; border-radius: 18px; font-size: 20px; }}
    QPushButton#sidebarButton {{ background: transparent; border: 1px solid transparent;
                                text-align: left; padding: 9px 10px; font-weight: 500; }}
    QPushButton#sidebarButton:hover {{ background: {colors['elevated']}; }}
    QPushButton#modeButton {{ background: transparent; color: {colors['muted']}; border: 1px solid transparent;
                             padding: 7px 16px; border-radius: 15px; }}
    QPushButton#modeButton:checked {{ background: {colors['elevated']}; color: {colors['text']}; font-weight: 600; }}
    QPushButton#connectionButton {{ background: transparent; border: 1px solid {colors['border']};
                                   color: {colors['text']}; border-radius: 16px; padding: 7px 13px; font-size: 12px; }}
    QPushButton#connectionButton:hover {{ background: {colors['elevated']}; }}
    QPushButton#ghost, QToolButton#ghost, QPushButton#messageCopy {{ background: transparent; border: 1px solid transparent; color: {colors['muted']}; }}
    QPushButton#ghost:hover, QToolButton#ghost:hover, QPushButton#messageCopy:hover {{ background: {colors['elevated']}; color: {colors['text']}; }}
    QPushButton#ghost:focus, QPushButton#modeButton:focus, QPushButton#sidebarButton:focus,
    QPushButton#connectionButton:focus, QPushButton#messageCopy:focus {{ border: 1px solid {colors['muted']}; }}
    QPushButton#messageCopy {{ padding: 3px 7px; font-size: 11px; }}
    QPushButton#secondaryCompact, QToolButton#secondaryCompact {{ background: transparent;
        color: {colors['text']}; border: 1px solid {colors['border']};
        border-radius: 8px; padding: 5px 10px; font-size: 12px; }}
    QPushButton#secondaryCompact:hover, QToolButton#secondaryCompact:hover {{
        background: {colors['elevated']}; border-color: {colors['muted']}; }}
    QPushButton#secondaryCompact:focus, QToolButton#secondaryCompact:focus {{
        border-color: {colors['text']}; }}
    QPushButton#secondaryCompact:disabled, QToolButton#secondaryCompact:disabled {{
        color: {colors['muted']}; border-color: {colors['border']}; }}
    QFrame#preferenceQuestion QPushButton#answerChoice {{ background: {colors['elevated']};
        color: {colors['text']}; border: 1px solid {colors['border']};
        border-radius: 8px; padding: 5px 10px; font-size: 13px; font-weight: 500; }}
    QFrame#preferenceQuestion QPushButton#answerSkip,
    QFrame#workStatus QPushButton#componentSecondary,
    QDialog#answerPreferences QPushButton#componentSecondary {{ background: transparent;
        color: {colors['text']}; border: 1px solid {colors['border']};
        border-radius: 8px; padding: 5px 10px; font-size: 13px; }}
    QFrame#preferenceQuestion QPushButton#componentQuiet {{ background: transparent;
        color: {colors['muted']}; border: 1px solid {colors['border']};
        border-radius: 8px; padding: 4px 8px; font-size: 12px; }}
    QFrame#preferenceQuestion QPushButton:hover,
    QFrame#workStatus QPushButton#componentSecondary:hover,
    QDialog#answerPreferences QPushButton#componentSecondary:hover {{ background: {colors['elevated']};
        border-color: {colors['muted']}; color: {colors['text']}; }}
    QFrame#preferenceQuestion QPushButton:focus,
    QFrame#workStatus QPushButton:focus,
    QDialog#answerPreferences QPushButton:focus {{ border: 1px solid {colors['text']}; }}
    QFrame#preferenceQuestion QPushButton:disabled,
    QFrame#workStatus QPushButton:disabled {{ color: {colors['muted']};
        background: transparent; border-color: {colors['border']}; }}
    QFrame#workStatus QPushButton#primary {{ padding: 5px 12px; font-size: 13px; }}
    QFrame#workStatus QListWidget {{ background: {colors['bg']}; padding: 3px; font-size: 12px; }}
    QFrame#workStatus QListWidget::item {{ padding: 6px 8px; }}
    QFrame#workStatus QListWidget:focus {{ border-color: {colors['muted']}; }}
    QDialog#answerPreferences QComboBox {{ padding: 5px 28px 5px 10px; }}
    QDialog#answerPreferences QComboBox:hover {{ border-color: {colors['muted']}; }}
    QDialog#answerPreferences QCheckBox {{ padding: 3px 0; spacing: 8px; }}
    QDialog#answerPreferences QCheckBox::indicator {{ width: 17px; height: 17px; }}
    QPushButton#suggestion {{ background: transparent; border: 1px solid {colors['border']};
                             text-align: left; padding: 11px 14px; border-radius: {r['md']}px; font-size: 13px; }}
    QPushButton#suggestion:hover {{ background: {colors['panel']}; border-color: {colors['muted']}; }}
    QPushButton#stop {{ color: {colors['danger']}; }}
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
    QListWidget#pluginCatalog {{ background: transparent; border: none; padding: 0; }}
    QLineEdit#sidebarSearch {{ background: transparent; border: 1px solid transparent; font-size: 12px; padding: 7px 10px; }}
    QLineEdit#sidebarSearch:hover {{ background: {colors['elevated']}; }}
    QLineEdit#sidebarSearch:focus {{ border-color: {colors['border']}; background: {colors['panel']}; }}
    QFrame#composerCard {{ background: {colors['panel']}; border: 1px solid {colors['border']}; border-radius: {r['lg']}px; }}
    QPlainTextEdit#composerEditor {{ background: transparent; border: none; border-radius: 0; padding: 4px; font-size: 15px; }}
    QFrame#composerCard QComboBox {{ background: transparent; border: 1px solid transparent; padding: 5px 22px 5px 8px; font-size: 12px; }}
    QFrame#composerCard QComboBox:hover {{ background: {colors['elevated']}; }}
    QFrame#userMessage, QFrame#assistantMessage {{ background: transparent; border: none; }}
    QFrame#messageSurface[user="true"] {{ background: {colors['user']}; border: none; border-radius: 18px; }}
    QFrame#messageSurface[user="false"] {{ background: transparent; border: none; }}
    QLabel#messageRole {{ color: {colors['muted']}; font-size: 11px; font-weight: 500; }}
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
    QMenu {{ background: {colors['panel']}; color: {colors['text']}; border: 1px solid {colors['border']}; border-radius: 10px; padding: 5px; }}
    QMenu::item {{ padding: 8px 14px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {colors['elevated']}; }}
    QMenu::separator {{ height: 1px; background: {colors['border']}; margin: 5px 8px; }}
    """
