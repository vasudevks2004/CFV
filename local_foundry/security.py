import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock


class PolicyError(Exception):
    pass


class FolderPolicy:
    def __init__(self, roots: list[Path]) -> None:
        self.roots = [root.resolve(strict=True) for root in roots]

    def path(self, value: str | Path) -> Path:
        raw = Path(value)
        if not raw.is_absolute():
            raw = self.roots[0] / raw
        # Reject every reparse point, including Windows junctions, before resolving.
        for part in [raw, *raw.parents]:
            if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
                raise PolicyError("Links and junctions are not allowed")
        resolved = raw.resolve()
        if not any(resolved.is_relative_to(root) for root in self.roots):
            raise PolicyError("Path is outside the project allowlist")
        relative = next(resolved.relative_to(root) for root in self.roots if resolved.is_relative_to(root))
        if any(part.lower() in {".git", ".venv", ".env", ".ssh"} for part in relative.parts):
            raise PolicyError("Protected metadata path")
        if any(":" in part or part.endswith((".", " ")) for part in relative.parts):
            raise PolicyError("Alternate streams and ambiguous paths are forbidden")
        device_digits = str.maketrans("¹²³", "123")
        if any(
            part.split(".")[0].translate(device_digits).upper()
            in {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(10)], *[f"LPT{i}" for i in range(10)]}
            for part in relative.parts
        ):
            raise PolicyError("Reserved Windows filename")
        return resolved


@dataclass
class Grant:
    digest: str
    expires: float


class Approvals:
    """Capabilities are issued only by UI actions, never by a model argument."""

    def __init__(self) -> None:
        self._grants: dict[str, Grant] = {}
        self._lock = Lock()

    @staticmethod
    def digest(action: str, payload: dict) -> str:
        return hashlib.sha256(json.dumps([action, payload], sort_keys=True).encode()).hexdigest()

    def issue(self, action: str, payload: dict) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._grants[token] = Grant(self.digest(action, payload), time.monotonic() + 120)
        return token

    def consume(self, token: str | None, action: str, payload: dict) -> None:
        with self._lock:
            grant = self._grants.pop(token or "", None)
        if not grant or grant.expires < time.monotonic() or grant.digest != self.digest(action, payload):
            raise PolicyError(f"Explicit approval required: {action}")
