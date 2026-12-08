"""Capture the real native startup state using the actual local service; exit cleanly."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from local_foundry.app import Window
from local_foundry.config import ROOT
from local_foundry.theme import load_fonts

app = QApplication([])
load_fonts()
window = Window()
window.show()


def capture():
    folder = ROOT / "artifacts/screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    window.grab().save(str(folder / "desktop-live.png"))
    print("Captured real UI: " + str(folder / "desktop-live.png"), flush=True)
    window.close()
    app.quit()


QTimer.singleShot(3500, capture)
app.exec()
