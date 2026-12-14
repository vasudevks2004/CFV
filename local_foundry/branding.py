"""Public app identity; storage and package identifiers stay compatible with existing installations."""

import os
from pathlib import Path

APP_NAME = "naadan.ai"
APP_ID = "naadan.ai.Desktop"
BRAND = Path(__file__).resolve().parent / "assets/brand"
APP_ICON = BRAND / "naadan.ico"


def configure_windows_identity() -> None:
    if os.name == "nt":
        import ctypes

        result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        if result != 0:
            raise OSError(f"Could not configure the Windows app identity (HRESULT {result})")
