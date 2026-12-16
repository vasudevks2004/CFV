"""Main desktop home layout. Status comes from existing local app state."""

import math
import sqlite3
from datetime import datetime

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
)

from local_foundry.chat_metrics import saved_speed
from local_foundry.security import PolicyError
from local_foundry.theme import icon
from local_foundry.ui.views.common import button, label

_NOON, _EVENING = 12, 18
_MB_PER_GIB = 1024
_PERCENT = 100
_COLORS = {
    "light": ("#f4f6f2", "#eaeee5", "#ffffff", "#dde2d8", "#121512", "#566052", "#386400"),
    "dark": ("#121512", "#0e100e", "#1a1d19", "#2c312a", "#f1f4ec", "#a3ad9c", "#a3d63f"),
}


def local_greeting(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    period = "morning" if hour < _NOON else "afternoon" if hour < _EVENING else "evening"
    return f"Good {period}, Vasudev"


def _finite_number(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


class SystemMeter(QFrame):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name
        stack = QVBoxLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(4)
        header = QHBoxLayout()
        header.addWidget(label(name, "muted"))
        header.addStretch()
        self.amount = label("Waiting", "homeMetricText")
        self.amount.setAccessibleName(f"{name} memory usage status")
        header.addWidget(self.amount)
        stack.addLayout(header)
        self.fill = QProgressBar()
        self.fill.setObjectName("homeUsageBar")
        self.fill.setAccessibleName(f"{name} memory in use")
        self.fill.setTextVisible(False)
        self.fill.setRange(0, _PERCENT)
        self.fill.setFixedHeight(5)
        self.fill.reset()
        stack.addWidget(self.fill)

    def update_usage(self, used, total) -> None:
        if not (_finite_number(used) and _finite_number(total) and 0 <= used <= total and total > 0):
            self.fill.reset()
            self.fill.setToolTip(f"{self.name} reading unavailable")
            self.amount.setText("Unavailable")
            return
        self.amount.setText(f"{used / _MB_PER_GIB:.1f} / {total / _MB_PER_GIB:.1f} GiB")
        self.fill.setValue(round(used / total * _PERCENT))
        self.fill.setToolTip(f"{self.name}: {self.amount.text()} in use")


class HomeCards(QFrame):
    def __init__(self, settings, resume):
        super().__init__()
        self.setObjectName("homeCards")
        self.setStyleSheet("QFrame#homeCards { border: none; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.parts = []
        self.resume = self._card(row, "Resume last task", "No saved work to resume yet.", "Resume", resume)
        self.system = self._card(row, "System", "Waiting for local readings.", "", None)
        self.models = self._card(row, "Models", "Checking installed models.", "Manage models", settings)
        placeholder = self.system[0]
        placeholder.hide()
        system_layout = placeholder.parentWidget().layout()
        self.ram = SystemMeter("RAM")
        self.gpu = SystemMeter("GPU")
        self.speed = label("Not measured yet", "homeMetricText")
        self.speed.setAccessibleName("Last local reply speed")
        for meter in (self.ram, self.gpu):
            system_layout.insertWidget(system_layout.count() - 1, meter)
        speed_row = QHBoxLayout()
        speed_row.addWidget(label("Speed", "muted"))
        speed_row.addStretch()
        speed_row.addWidget(self.speed)
        system_layout.insertLayout(system_layout.count() - 1, speed_row)
        self.models[0].setObjectName("homeMetricText")
        self.resume[1].setEnabled(False)
        self.current_chat = None

    def _card(self, row, title, value, action, callback):
        card = QFrame()
        card.setObjectName("homeCard")
        card.setMinimumHeight(184)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        column = QVBoxLayout(card)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(5)
        column.addWidget(label(title, "componentTitle"))
        detail = label(value, "muted")
        detail.setTextFormat(Qt.TextFormat.PlainText)
        detail.setWordWrap(True)
        column.addWidget(detail)
        control = button(action, callback, "secondaryCompact") if callback else None
        if control:
            column.addWidget(control, alignment=Qt.AlignmentFlag.AlignLeft)
        column.addStretch()
        row.addWidget(card, 1)
        self.parts.append(card)
        return detail, control

    def update_resources(self, values: dict) -> None:
        self.ram.update_usage(values.get("system_ram_mb"), values.get("ram_total_mb"))
        self.gpu.update_usage(values.get("vram_mb"), values.get("vram_total_mb"))

    def update_speed(self, payload: dict) -> None:
        speed = payload.get("tokens_per_second")
        if _finite_number(speed) and speed > 0:
            self.speed.setText(f"{speed:.1f} tok/s")
            self.speed.setToolTip("Measured generation speed of the last local chat reply")

    def restore_speed(self, store, model: str) -> None:
        self.speed.setText("Not measured yet")
        self.speed.setToolTip("Send a local chat message to measure this model’s reply speed.")
        self.update_speed({"tokens_per_second": saved_speed(store, model)})

    def apply(self, mode):
        _, _, card, border, text, muted, _ = _COLORS[mode]
        for widget in self.parts:
            widget.setStyleSheet(
                f"QFrame#homeCard {{background:{card};border:1px solid {border};border-radius:16px;}}"
                f"QLabel {{color:{text};background:transparent;}} QLabel#muted {{color:{muted};}}"
                f"QLabel#homeMetricText {{color:{muted};font-family:'JetBrains Mono';font-size:11px;}}"
                f"QProgressBar#homeUsageBar {{background:{border};border:0;border-radius:2px;}}"
                "QProgressBar#homeUsageBar::chunk {background:#a3d63f;border-radius:2px;}"
            )


class HomeControls(QFrame):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setObjectName("homeTopbar")
        self.setFixedHeight(64)
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 10, 18, 10)
        row.setSpacing(12)
        self.model = QComboBox()
        self.model.setAccessibleName("Installed local chat model")
        self.model.setMinimumWidth(194)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.activated.connect(self._pick)
        self.model.addItem("Checking local models")
        self.model.setEnabled(False)
        row.addWidget(self.model)
        row.addStretch()
        self.status = label("Offline · Running locally", "muted")
        self.status.setObjectName("homeOfflinePill")
        row.addWidget(self.status)
        self.theme = button("", self._toggle_theme, "secondaryCompact")
        self.theme.setFixedSize(34, 34)
        self.theme.setStyleSheet("padding:0;")
        self.theme.setAccessibleName("Switch light or dark theme")
        row.addWidget(self.theme)

    def _pick(self, index):
        choice = self.model.itemText(index)
        if choice in self.window._model_names:
            self.window.model.setCurrentText(choice)
            self.show_models(self.window._model_names)

    def _toggle_theme(self):
        mode = self.window.property("themeMode")
        self.window.change_theme("light" if mode == "dark" else "dark")

    def show_models(self, names):
        blocker = QSignalBlocker(self.model)
        self.model.clear()
        self.model.addItems(names or ["No local models found"])
        if self.window.config.model in names:
            self.model.setCurrentText(self.window.config.model)
        else:
            self.model.setCurrentIndex(-1 if names else 0)
            self.model.setPlaceholderText("Choose a local model")
        self.model.setEnabled(bool(names))
        self.window.home_shell[2].update_home_model(
            self.window.config.model if self.window.config.model in names else ""
        )
        del blocker

    def apply(self, mode):
        surface, _, card, border, text, _, accent = _COLORS[mode]
        self.theme.setIcon(icon("home-sun" if mode == "dark" else "home-moon", text))
        self.theme.setToolTip("Switch to light mode" if mode == "dark" else "Switch to dark mode")
        self.setStyleSheet(
            f"QFrame#homeTopbar {{background:{surface};border-bottom:1px solid {border};}}"
            f"QLabel#homeOfflinePill {{color:{accent};background:{card};"
            f"border:1px solid {border};border-radius:12px;padding:4px 10px;}}"
            f"QComboBox {{color:{text};font-family:'JetBrains Mono';font-size:12px;}}"
        )


def apply_home_surface(content, sidebar, chat, mode):
    surface, side, card, edge, ink, muted, accent = _COLORS[mode]
    content.setStyleSheet(f"QWidget#content {{background:{surface};}}")
    sidebar.setStyleSheet(
        f"QFrame#sidebar {{background:{side};border-right:1px solid {edge};}}"
        f"QPushButton#homeNewChat {{background:#a3d63f;color:#121512;border:1px solid #a3d63f;}}"
        "QPushButton#homeNewChat:hover {background:#b0e24d;}"
        f"QLabel#muted, QLabel#homeSection, QLabel#homeProfileName {{color:{muted};font-size:12px;}}"
        "QPushButton#homeRailIcon, QPushButton#homeAvatar {padding:0;}"
        f"QPushButton#homeAvatar {{background:{card};color:{accent};"
        f"border:1px solid {edge};border-radius:12px;}}"
        "QPushButton#homeAvatar::menu-indicator {image:none;width:0;}"
    )
    if hasattr(sidebar, "apply_home_brand"):
        sidebar.apply_home_brand(mode)
    chat.empty_state.setStyleSheet(
        f"QWidget#mainHome {{background:{surface};}}"
        f"QLabel#homeGreeting {{color:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {ink},stop:1 {accent});"
        "font-family:'Source Serif 4','Georgia';font-size:54px;}"
        f"QLabel#welcomeSubtitle {{color:{muted};}}"
        f"QFrame#composerCard {{background:{card};border:1px solid {edge};border-radius:20px;}}"
        f"QPushButton#suggestion {{color:{accent};background:{card};border:1px solid {edge};}}"
        f"QPushButton#sendButton {{background:#a3d63f;color:#121512;border-color:#a3d63f;}}"
        f"QFrame#homeModeSegment {{border:1px solid {edge};border-radius:14px;background:{surface};}}"
        f"QPushButton#homeMode {{padding:4px 9px;border:0;border-radius:11px;color:{muted};"
        "background:transparent;}"
        f"QPushButton#homeMode:checked {{background:{side};color:{ink};}}"
        f"QPushButton#homeMode:focus {{border:1px solid {accent};}}"
        f"QLabel#homeModelTag {{color:{muted};font-family:'JetBrains Mono';font-size:11px;}}"
    )


def make_greeting() -> QLabel:
    title = label(local_greeting(), "homeGreeting")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return title


def update_last_work(window) -> None:
    card = getattr(window, "home_cards", None)
    if card is None:
        return
    card.current_chat = None
    try:
        rows = window.store.rows(
            "SELECT c.id,c.title,s.value FROM conversations c JOIN settings s "
            "ON s.key='work_result:' || c.id ORDER BY c.id DESC LIMIT 12"
        )
        for row in rows:
            path = window.store.setting(f"work_result:{row['id']}")
            if isinstance(path, str):
                try:
                    window.work_results.validate(path)
                except (ValueError, OSError, PolicyError):
                    continue
                card.current_chat = row
                break
    except sqlite3.Error:
        pass
    title = card.current_chat["title"] if card.current_chat else "No saved work to resume yet."
    card.resume[0].setText(title)
    card.resume[1].setEnabled(card.current_chat is not None)


def resume_last_work(window) -> None:
    update_last_work(window)
    row = window.home_cards.current_chat
    if row is not None:
        item = QListWidgetItem(row["title"])
        item.setData(Qt.ItemDataRole.UserRole, row["id"])
        window.open_conversation(item)
