import json
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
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


def _luminance(color: str) -> float:
    rgb = QColor(color)
    channels = (rgb.redF(), rgb.greenF(), rgb.blueF())
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))


def _contrast(first: str, second: str) -> float:
    dark, light = sorted((_luminance(first), _luminance(second)))
    return (light + 0.05) / (dark + 0.05)


def _mix(base: str, tint: str, percent: int) -> str:
    start, end = QColor(base), QColor(tint)

    def mix(a: int, b: int) -> int:
        return round(a + (b - a) * percent / 100)

    return QColor(
        mix(start.red(), end.red()), mix(start.green(), end.green()), mix(start.blue(), end.blue())
    ).name()


def accent_colors(mode: str, accent: str | None = None) -> dict[str, str]:
    """Normalize saved colors and keep labels legible even with a custom accent."""
    colors = TOKENS[mode]
    chosen = QColor(accent) if isinstance(accent, str) else QColor()
    fill = chosen.name() if chosen.isValid() and chosen.alpha() == 255 else str(colors["accent"])
    ink = TOKENS["on_accent"] if _contrast(fill, TOKENS["on_accent"]) >= 4.5 else "#ffffff"
    if _contrast(fill, ink) < 4.5:
        ink = "#000000"
    hover = _mix(fill, "#ffffff" if ink != "#ffffff" else "#000000", 12)
    # Accent text also appears on tinted selections and raised controls.
    for amount in range(0, 101, 5):
        text = _mix(fill, colors["text"], amount)
        soft = _mix(colors["bg"], text, 12)
        backgrounds = (soft, colors["bg"], colors["panel"], colors["elevated"], colors["user"])
        if all(_contrast(text, surface) >= 4.5 for surface in backgrounds):
            break
    return {
        "accent": fill,
        "on_accent": ink,
        "accent_text": text,
        "accent_hover": hover,
        "accent_soft": soft,
        "accent_edge": _mix(colors["bg"], text, 48),
    }


def palette(mode: str, accent: str | None) -> QPalette:
    """Supply native controls, placeholders and popup views with the same theme as QSS."""
    colors = TOKENS[mode]
    accents = accent_colors(mode, accent)
    roles = QPalette.ColorRole
    result = QPalette()
    for role, key in (
        (roles.Window, "bg"),
        (roles.Base, "panel"),
        (roles.AlternateBase, "elevated"),
        (roles.Button, "panel"),
        (roles.WindowText, "text"),
        (roles.ButtonText, "text"),
        (roles.Text, "text"),
        (roles.PlaceholderText, "muted"),
        (roles.ToolTipBase, "elevated"),
        (roles.ToolTipText, "text"),
    ):
        result.setColor(role, QColor(colors[key]))
    result.setColor(roles.Highlight, QColor(accents["accent"]))
    result.setColor(roles.HighlightedText, QColor(accents["on_accent"]))
    result.setColor(roles.Link, QColor(accents["accent_text"]))
    return result


def stylesheet(mode: str = "dark", accent: str | None = None) -> str:
    values = accent_colors(mode, accent)
    controls = ASSETS / "controls"
    values["arrow"] = (controls / f"chevron-{mode}.svg").as_posix()
    check = "check-light.svg" if values["on_accent"] == "#ffffff" else "check-dark.svg"
    values["check"] = (controls / check).as_posix()
    for name, key in (("colors", mode), ("r", "radius"), ("s", "spacing"), ("t", "type")):
        values.update({f"{name}_{k}": value for k, value in TOKENS[key].items()})
    folder = Path(__file__).parent / "assets"
    source = "\n".join(
        (folder / name).read_text(encoding="utf-8") for name in ("desktop.qss", "assistants.qss")
    )
    return Template(source).substitute(values)
