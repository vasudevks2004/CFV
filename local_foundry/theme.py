import json
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPixmap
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
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    luminance = sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=False))
    dark_contrast = (luminance + 0.05) / 0.06521
    light_contrast = 1.05 / (luminance + 0.05)
    on_accent = "#212121" if dark_contrast >= light_contrast else "#ffffff"
    if max(dark_contrast, light_contrast) < 4.5:
        on_accent = "#000000"
    controls = ASSETS / "controls"
    arrow = (controls / f"chevron-{mode}.svg").as_posix()
    check = (controls / ("check-light.svg" if on_accent == "#ffffff" else "check-dark.svg")).as_posix()
    s, r, t = TOKENS["spacing"], TOKENS["radius"], TOKENS["type"]
    values = {"accent": accent, "on_accent": on_accent, "arrow": arrow, "check": check}
    for name, group in {"colors": colors, "r": r, "s": s, "t": t}.items():
        values.update({f"{name}_{key}": value for key, value in group.items()})
    template = (Path(__file__).parent / "assets/desktop.qss").read_text(encoding="utf-8")
    # Keep the historical generated QSS bytes while storing a clean text asset.
    return Template(template).substitute(values) + "    "
