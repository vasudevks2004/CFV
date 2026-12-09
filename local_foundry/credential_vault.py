"""Opt-in Windows account protection for saved connector credentials."""

import json
import os
import re
from pathlib import Path
from uuid import uuid4

from local_foundry.windows_errors import PROTECTED_DATA_ERRORS

MAX_PROTECTED_CREDENTIAL_BYTES = 65536


class CredentialVault:
    def __init__(self, folder: Path):
        self.folder = folder

    def _path(self, provider: str) -> Path:
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", provider):
            raise ValueError("Unsupported saved connection")
        return self.folder / (provider + ".dpapi")

    def available(self, provider: str) -> bool:
        return os.name == "nt" and self._path(provider).is_file()

    def save(self, provider: str, values: dict) -> None:
        if os.name != "nt":
            raise ValueError("Saved connections require Windows account protection.")
        import win32crypt

        self.folder.mkdir(parents=True, exist_ok=True)
        data = json.dumps(values, separators=(",", ":")).encode("utf-8")
        protected = win32crypt.CryptProtectData(data, "naadan.ai app connection", None, None, None, 1)
        temporary = self.folder / (str(uuid4()) + ".tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(protected)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self._path(provider))
        finally:
            temporary.unlink(missing_ok=True)

    def load(self, provider: str) -> dict:
        if os.name != "nt":
            raise ValueError("Saved connections require Windows account protection.")
        import win32crypt

        path = self._path(provider)
        if path.stat().st_size > MAX_PROTECTED_CREDENTIAL_BYTES:
            raise ValueError("The saved connection could not be unlocked.")
        try:
            data = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1]
            values = json.loads(data)
            if not isinstance(values, dict) or set(values) != {"token", "endpoint", "api_key"}:
                raise ValueError()
            if not all(isinstance(value, str) for value in values.values()):
                raise ValueError()
            return values
        except PROTECTED_DATA_ERRORS:
            raise ValueError("The saved connection could not be unlocked. Connect the app again.") from None

    def delete(self, provider: str) -> None:
        self._path(provider).unlink(missing_ok=True)
