"""Known Windows API failures without making Windows packages a portable dependency."""

import os

WINDOWS_ERRORS: tuple[type[Exception], ...] = (OSError,)
if os.name == "nt":
    import pywintypes

    WINDOWS_ERRORS = (*WINDOWS_ERRORS, pywintypes.error)

PROTECTED_DATA_ERRORS: tuple[type[Exception], ...] = (*WINDOWS_ERRORS, ValueError, TypeError)
