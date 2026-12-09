"""Verify local signed releases and switch per-user installations atomically.

The signing key is local to this builder; this is not Windows Authenticode.
No network download, data migration, app termination or user-data deletion occurs here.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Any, cast
from uuid import uuid4

from local_foundry import release_manifest, release_shortcuts
from local_foundry.diagnostics import log_unexpected

ED25519_PUBLIC_KEY_BYTES = 32
FIRST_PRINTABLE_CODEPOINT = 32
ED25519_SIGNATURE_BYTES = 64
QUOTED_EXECUTABLE_MARKS = 2
CSIDL_PROGRAMS = 2

MAX_FILES = 20000
MAX_BYTES = 4 * 1024**3
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?$")
RESOURCE_ROOT = Path(__file__).resolve().parent.parent


def default_install_root() -> Path:
    if os.name == "nt":
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 28, None, 0, buffer) == 0:
            return Path(buffer.value) / "Programs/naadan.ai"
    return Path.home() / ".local/share/naadan.ai-program"


def trusted_public_key() -> bytes:
    path = RESOURCE_ROOT / "scripts/desktop-release-public.key"
    try:
        key = base64.b64decode(path.read_bytes().strip(), validate=True)
    except (OSError, ValueError) as exc:
        raise ValueError("The trusted release verification key is unavailable.") from exc
    if len(key) != ED25519_PUBLIC_KEY_BYTES:
        raise ValueError("The trusted release verification key is invalid.")
    return key


def _path(value: str) -> str:
    return release_manifest._path(value)


def _object(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    return release_manifest._object(pairs)


def _manifest(raw: bytes, signature: bytes, key: bytes) -> dict:
    return release_manifest._manifest(raw, signature, key)


def _inspect(archive: zipfile.ZipFile, key: bytes) -> tuple[dict, bytes, bytes]:
    return release_manifest._inspect(archive, key)


def _copy_verified(source: IO[bytes], expected: dict, target: IO[bytes] | None = None) -> None:
    release_manifest._copy_verified(source, expected, target)


def verify_release(package: Path, public_key: bytes | None = None) -> dict:
    try:
        with zipfile.ZipFile(package) as archive:
            manifest, _, _ = _inspect(archive, public_key or trusted_public_key())
            for item in manifest["files"]:
                with archive.open("payload/" + item["path"]) as source:
                    _copy_verified(source, item)
            return manifest
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ValueError("The release archive could not be read or verified.") from exc


def _atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _root(value: Path | None) -> Path:
    root = Path(value or default_install_root()).resolve()
    if root == root.parent:
        raise ValueError("Choose a dedicated application installation folder.")
    return root


def _pointer(root: Path, name: str = "current.json") -> dict | None:
    path = root / name
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(result, dict)
        or not isinstance(result.get("release"), str)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?-[a-f0-9]{16}", result["release"])
    ):
        raise ValueError("The installed release pointer is invalid.")
    return result


def install_release(
    package: Path, install_root: Path | None = None, *, public_key: bytes | None = None
) -> Path:
    root = _root(install_root)
    root.mkdir(parents=True, exist_ok=True)
    releases = root / "releases"
    releases.mkdir(exist_ok=True)
    if releases.resolve().parent != root:
        raise ValueError("The release folder points outside this installation.")
    key = public_key or trusted_public_key()
    # Staging is on the same filesystem so activation is an atomic directory move.
    with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as temporary:
        staging = Path(temporary) / "payload"
        staging.mkdir()
        try:
            with zipfile.ZipFile(package) as archive:
                manifest, raw, signature = _inspect(archive, key)
                for item in manifest["files"]:
                    target = staging.joinpath(*PurePosixPath(item["path"]).parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open("payload/" + item["path"]) as source, target.open("xb") as output:
                        _copy_verified(source, item, output)
        except (zipfile.BadZipFile, OSError) as exc:
            raise ValueError("The release could not be staged. The current version was kept.") from exc
        (staging / ".release-manifest.json").write_bytes(raw)
        (staging / ".release-signature").write_bytes(signature)
        release_name = cast(str, manifest["version"]) + "-" + hashlib.sha256(raw).hexdigest()[:16]
        destination = releases / release_name
        if destination.exists():
            _verify_installed(destination, key)
        else:
            staging.replace(destination)
        previous = _pointer(root)
        pointer = {
            "version": manifest["version"],
            "release": release_name,
            "activated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        if previous and previous["release"] != release_name:
            _atomic_json(root / "previous.json", previous)
        _atomic_json(root / "current.json", pointer)
    return destination / "naadan.ai.exe"


def _verify_installed(folder: Path, key: bytes) -> dict:
    if folder.is_symlink():
        raise ValueError("An installed release cannot be a symbolic link.")
    manifest = _manifest(
        (folder / ".release-manifest.json").read_bytes(), (folder / ".release-signature").read_bytes(), key
    )
    actual = {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}
    expected = {item["path"] for item in manifest["files"]} | {".release-manifest.json", ".release-signature"}
    if actual != expected:
        raise ValueError("The installed release file list was changed. It was not activated.")
    for item in manifest["files"]:
        target = folder.joinpath(*PurePosixPath(item["path"]).parts)
        if target.is_symlink() or not target.resolve().is_relative_to(folder.resolve()):
            raise ValueError("An installed release file points outside its release folder.")
        with target.open("rb") as source:
            _copy_verified(source, item)
    return manifest


def install_status(install_root: Path | None = None) -> dict:
    root = _root(install_root)
    return {"root": str(root), "current": _pointer(root), "previous": _pointer(root, "previous.json")}


def rollback_release(install_root: Path | None = None, *, public_key: bytes | None = None) -> Path:
    root = _root(install_root)
    previous, current = _pointer(root, "previous.json"), _pointer(root)
    if previous is None:
        raise ValueError("No previous installed release is available.")
    folder = root / "releases" / cast(str, previous["release"])
    _verify_installed(folder, public_key or trusted_public_key())
    _atomic_json(root / "current.json", previous)
    if current:
        _atomic_json(root / "previous.json", current)
    return folder / "naadan.ai.exe"


def updated_login_command(current: str, executable: Path, install_root: Path) -> str | None:
    """Retarget an existing owned login entry without enabling a new one."""
    if not current.strip():
        return None
    value = current.strip()
    previous = (
        value.split('"', 2)[1]
        if value.startswith('"') and value.count('"') >= QUOTED_EXECUTABLE_MARKS
        else value.split(" ", 1)[0]
    )
    root = install_root.resolve() / "releases"
    if not Path(previous).resolve().is_relative_to(root) or not executable.resolve().is_relative_to(root):
        return None
    return subprocess.list2cmdline([str(executable), "--background"])


def create_shortcuts(
    executable: Path, install_root: Path | None = None, *, legacy_root: Path | None = None
) -> list[str]:
    if os.name != "nt":
        return []
    root, executable = _root(install_root), Path(executable).resolve()
    if not executable.is_relative_to(root / "releases") or not executable.is_file():
        raise ValueError("The shortcut target is outside the verified installation.")
    return release_shortcuts.create(executable, root, legacy_root, updated_login_command)


def _notice(message: str, error: bool = False) -> None:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "naadan.ai Setup", 0x10 if error else 0x40)
    elif sys.stdout:
        print(message)


def _setup_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Install a verified naadan.ai desktop release for the current user."
    )
    parser.add_argument("--package", type=Path)
    parser.add_argument("--install-root", type=Path)
    parser.add_argument("--legacy-root", type=Path)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def _setup_package(package: Path | None) -> Path:
    if package is not None:
        return package
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else RESOURCE_ROOT / "dist"
    candidates = list(base.glob("naadan-ai-desktop-*.zip"))
    if len(candidates) != 1:
        raise ValueError(
            "Keep one signed naadan-ai-desktop ZIP beside this installer, or pass --package explicitly."
        )
    return candidates[0]


def _setup_failure(message: str, quiet: bool) -> dict:
    if not quiet:
        _notice("Installation could not finish.\n\n" + message, error=True)
    return {"ok": False, "error": message}


def setup_main(argv: Sequence[str] | None = None) -> int:
    args = _setup_arguments(argv)
    try:
        package = _setup_package(args.package)
        executable = install_release(package, args.install_root)
        shortcuts = create_shortcuts(executable, args.install_root, legacy_root=args.legacy_root)
        result = {
            "ok": True,
            "executable": str(executable),
            "shortcuts": shortcuts,
            "previous_releases_retained": True,
            "user_data_unchanged": True,
        }
        if not args.quiet:
            _notice(
                "naadan.ai was installed for your Windows account. Open its "
                "desktop shortcut.\n"
                "\n"
                "Previous versions and your app data were retained."
            )
        code = 0
    except (ValueError, OSError) as exc:
        result = _setup_failure(str(exc), args.quiet)
        code = 1
    except Exception as exc:
        log_unexpected("release.setup", exc)
        message = "Installation could not finish. Please open the existing app or try installation again."
        result = {"ok": False, "error": message}
        if not args.quiet:
            _notice(message, error=True)
        code = 1
    if args.result:
        _atomic_json(args.result, result)
    if sys.stdout:
        print(json.dumps(result))
    return code


if __name__ == "__main__":
    raise SystemExit(setup_main())
