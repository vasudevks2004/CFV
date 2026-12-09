"""Describe the running release and safely prepare an installed-update restart.

Scanning and restart preparation perform filesystem verification. Call both on a
worker thread, never on a Qt timer's GUI callback. A scan caches successful full
payload verification while its signed metadata and complete file inventory stay
unchanged. Restart preparation always rechecks the complete payload and the
current pointer; it never launches or terminates a process or writes user data.
"""

import hashlib
import json
import os
import re
import stat
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from local_foundry import release_update
from local_foundry.diagnostics import log_unexpected


@dataclass(frozen=True)
class ReleaseIdentity:
    version: str
    build_id: str
    executable: Path
    source: bool = False

    @property
    def label(self) -> str:
        if self.source:
            return f"{self.version} · source run"
        return f"{self.version} · build {self.build_id}" if self.build_id else self.version


@dataclass(frozen=True)
class ActivationStatus:
    running: ReleaseIdentity
    installed: ReleaseIdentity | None
    state: str
    message: str

    @property
    def restart_available(self) -> bool:
        return self.state == "restart_required" and self.installed is not None


def _source_version() -> str:
    try:
        value = tomllib.loads((release_update.RESOURCE_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        version = value["project"]["version"]
        if isinstance(version, str) and release_update.VERSION.fullmatch(version):
            return version
    except (OSError, ValueError, KeyError, TypeError) as error:
        log_unexpected("activation.source_metadata", error)
    return "Development"


def _regular_path(path: Path, root: Path, *, directory: bool = False) -> None:
    """Reject symlinks, junctions and other reparse points before following them."""
    if not path.is_relative_to(root):
        raise ValueError("The installed app points outside its installation folder.")
    for current in (path, *path.parents):
        details = current.lstat()
        if (
            stat.S_ISLNK(details.st_mode)
            or getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("The installed app contains a link or redirected folder.")
        if current == root:
            break
    details = path.stat()
    if directory and not stat.S_ISDIR(details.st_mode):
        raise ValueError("The installed release folder is invalid.")
    if not directory and not stat.S_ISREG(details.st_mode):
        raise ValueError("The installed release file is invalid.")
    if path.resolve() != path:
        raise ValueError("The installed app contains a redirected path.")


def _read_bounded(path: Path, maximum: int) -> bytes:
    with path.open("rb") as source:
        value = source.read(maximum + 1)
    if len(value) > maximum:
        raise ValueError("The installed release metadata is too large.")
    return value


class UpdateActivationMonitor:
    """Read-only, thread-safe verifier for the current per-user installation."""

    def __init__(
        self,
        install_root: Path | None = None,
        *,
        running_executable: Path | None = None,
        frozen: bool | None = None,
        source_version: str | None = None,
        public_key: bytes | None = None,
    ):
        self.root = Path(install_root or release_update.default_install_root()).absolute()
        self.running_executable = Path(running_executable or sys.executable).absolute()
        self.frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
        self.source_version = source_version or _source_version()
        self._public_key = public_key
        self._cache: dict[Path, tuple[bytes, bytes, tuple]] = {}
        self._lock = RLock()

    def _key(self) -> bytes:
        return self._public_key if self._public_key is not None else release_update.trusted_public_key()

    def _metadata(self, folder: Path) -> tuple[dict, bytes, bytes]:
        _regular_path(folder, self.root, directory=True)
        metadata = folder / ".release-manifest.json"
        signature_path = folder / ".release-signature"
        _regular_path(metadata, self.root)
        _regular_path(signature_path, self.root)
        raw = _read_bounded(metadata, 8 * 1024**2)
        signature = _read_bounded(signature_path, 64)
        manifest = release_update._manifest(raw, signature, self._key())
        expected = manifest["version"] + "-" + hashlib.sha256(raw).hexdigest()[:16]
        if folder.name != expected or folder.parent != self.root / "releases":
            raise ValueError("The installed release identity does not match its signed manifest.")
        return manifest, raw, signature

    def _inventory(self, folder: Path) -> tuple:
        rows = []

        def unreadable(error: OSError) -> None:
            raise error

        for parent, directories, files in os.walk(
            folder, topdown=True, followlinks=False, onerror=unreadable
        ):
            # Validate every child directory before os.walk descends into it.
            # This also rejects junctions on Windows, not just symbolic links.
            for name in directories + files:
                path = Path(parent) / name
                _regular_path(path, self.root, directory=name in directories)
                details = path.stat()
                rows.append(
                    (
                        path.relative_to(folder).as_posix(),
                        details.st_mode,
                        details.st_size,
                        details.st_mtime_ns,
                        details.st_ctime_ns,
                        details.st_ino,
                        details.st_dev,
                    )
                )
        return tuple(sorted(rows))

    def _verified(self, folder: Path, *, force: bool) -> ReleaseIdentity:
        manifest, raw, signature = self._metadata(folder)
        inventory = self._inventory(folder)
        fingerprint = (raw, signature, inventory)
        if force or self._cache.get(folder) != fingerprint:
            release_update._verify_installed(folder, self._key())
            if self._inventory(folder) != inventory:
                raise ValueError("The installed release changed during verification. Check again.")
            self._cache[folder] = fingerprint
        return ReleaseIdentity(
            manifest["version"], hashlib.sha256(raw).hexdigest()[:16], folder / "naadan.ai.exe"
        )

    def _running(self) -> ReleaseIdentity:
        if not self.frozen:
            return ReleaseIdentity(self.source_version, "", self.running_executable, source=True)
        try:
            if self.running_executable.name.casefold() != "naadan.ai.exe":
                raise ValueError("Unrecognized app executable.")
            manifest, raw, _ = self._metadata(self.running_executable.parent)
            return ReleaseIdentity(
                manifest["version"], hashlib.sha256(raw).hexdigest()[:16], self.running_executable
            )
        except (OSError, ValueError):
            return ReleaseIdentity("Unknown running version", "", self.running_executable)

    def running_identity(self) -> ReleaseIdentity:
        """Identify this process's release, independently of the current pointer."""
        with self._lock:
            return self._running()

    def _pointer(self) -> tuple[dict | None, bytes]:
        path = self.root / "current.json"
        if not path.exists():
            return None, b""
        _regular_path(path, self.root)
        raw = _read_bounded(path, 65536)
        value = json.loads(raw, object_pairs_hook=release_update._object)
        if (
            not isinstance(value, dict)
            or not isinstance(value.get("release"), str)
            or not isinstance(value.get("version"), str)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?-[a-f0-9]{16}", value["release"])
        ):
            raise ValueError("The installed release pointer is invalid.")
        return value, raw

    def scan(self, *, force: bool = False) -> ActivationStatus:
        with self._lock:
            running = self._running()
            try:
                pointer, token = self._pointer()
                if pointer is None:
                    return ActivationStatus(
                        running, None, "not_installed", "No installed desktop release was found."
                    )
                installed = self._verified(self.root / "releases" / pointer["release"], force=force)
                if pointer["version"] != installed.version:
                    raise ValueError("The installed version pointer does not match its signed release.")
                if self._pointer()[1] != token:
                    raise ValueError("The installed release changed during verification. Check again.")
                if running.source:
                    return ActivationStatus(
                        running, installed, "source", "Source run. The installed desktop app is separate."
                    )
                if not running.build_id:
                    return ActivationStatus(
                        running,
                        installed,
                        "unavailable",
                        "The running app identity could not be verified. Reopen the desktop shortcut.",
                    )
                if installed.executable == self.running_executable:
                    return ActivationStatus(
                        running, installed, "current", "You are running the installed version."
                    )
                return ActivationStatus(
                    running, installed, "restart_required", "Update installed — restart to finish"
                )
            except (OSError, ValueError, RuntimeError) as exc:
                self._cache.clear()
                return ActivationStatus(
                    running, None, "unavailable", f"The installed update could not be verified. {exc}"
                )

    def prepare_restart_command(self, status: ActivationStatus, current_pid: int) -> list[str]:
        """Fully verify the latest target off-thread; the caller saves and exits."""
        if type(current_pid) is not int or current_pid <= 0:
            raise ValueError("The previous app process identity is invalid.")
        with self._lock:
            if not status.restart_available:
                raise ValueError("No verified installed update is awaiting a restart.")
            latest = self.scan(force=True)
            if not latest.restart_available or latest.installed is None:
                raise ValueError(latest.message)
            if latest.installed != status.installed:
                raise ValueError(
                    "The installed app version changed. Check the update again before restarting."
                )
            return [str(latest.installed.executable), "--wait-for-exit", str(current_pid)]


@dataclass
class RestartIntent:
    """Keep an explicit restart request pending until all work is safely saved."""

    requested: bool = False
    after_task: bool = False

    def request(self, *, after_task: bool = False) -> None:
        self.requested = True
        self.after_task = after_task

    def cancel(self) -> None:
        self.requested = False
        self.after_task = False

    def decision(self, *, update_available: bool, busy: bool, unsaved: bool, closing: bool = False) -> str:
        if not self.requested:
            return "not_requested"
        if not update_available:
            return "update_unavailable"
        if closing:
            return "closing"
        if busy:
            return "waiting_for_task" if self.after_task else "task_in_progress"
        if unsaved:
            return "waiting_for_save"
        return "ready"
