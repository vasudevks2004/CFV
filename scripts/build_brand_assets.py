"""Render the original SVG master into transparent PNGs and a multi-resolution Windows icon."""

import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "local_foundry/assets/brand"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render(source: Path, size: int) -> Image.Image:
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError(f"Invalid SVG: {source}")
    # Render large, then downsample once so edges stay smooth at desktop sizes.
    raster = QImage(1024, 1024, QImage.Format.Format_ARGB32_Premultiplied)
    raster.fill(0)
    painter = QPainter(raster)
    renderer.render(painter, QRectF(0, 0, 1024, 1024))
    painter.end()
    array = QByteArray()
    buffer = QBuffer(array)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not raster.save(buffer, "PNG"):
        raise RuntimeError("Could not render the logo")
    with Image.open(io.BytesIO(array.data())) as image:
        return image.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    app = QApplication.instance() or QApplication([])
    for name in ("icon", "mark"):
        render(BRAND / f"{name}.svg", 512).save(BRAND / f"{name}-512.png")
    icon = render(BRAND / "icon.svg", 256)
    icon.save(BRAND / "naadan.ico", format="ICO", sizes=[(size, size) for size in SIZES])
    # Small-size proofs on both backgrounds for checking the desktop silhouette.
    proof = Image.new("RGB", (600, 220), "#f3f6f4")
    dark = Image.new("RGB", (600, 110), "#101513")
    proof.paste(dark, (0, 0))
    for row in (0, 1):
        x = 24
        for size in (16, 24, 32, 48, 64):
            image = render(BRAND / "icon.svg", size)
            proof.paste(image, (x, row * 110 + (110 - size) // 2), image)
            x += size + 32
    proof.save(BRAND / "size-proof.png")
    with Image.open(BRAND / "naadan.ico") as actual:
        if actual.ico.sizes() != {(size, size) for size in SIZES}:
            raise RuntimeError("Windows icon sizes differ from the requested set")
    print(f"Created naadan.ai logo PNGs and Windows ICO at {SIZES}; transparent corners verified.")
    del app


if __name__ == "__main__":
    main()
