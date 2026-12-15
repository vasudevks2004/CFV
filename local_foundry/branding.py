"""Public app identity; storage and package identifiers stay compatible with existing installations."""

import os
from pathlib import Path

from local_foundry import preview

APP_NAME = "naadan.ai"
WINDOW_NAME = preview.TITLE if preview.active() else APP_NAME
APP_ID = preview.APP_ID if preview.active() else "naadan.ai.Desktop"
BRAND = Path(__file__).resolve().parent / "assets/brand"
APP_ICON = BRAND / "naadan.ico"


def configure_windows_identity() -> None:
    if os.name == "nt":
        import ctypes

        result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        if result != 0:
            raise OSError(f"Could not configure the Windows app identity (HRESULT {result})")
