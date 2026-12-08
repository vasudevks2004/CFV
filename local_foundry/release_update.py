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
import stat
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Any, cast
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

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
    if not isinstance(value, str) or not value or "\\" in value or ":" in value or "\0" in value:
        raise ValueError("A release contains an unsafe file path.")
    candidate = PurePosixPath(value)
    if candidate.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError("A release contains an unsafe file path.")
    # Windows collapses trailing spaces/dots and special device names.
    for part in candidate.parts:
        if part.rstrip(" .") != part or any(
            ord(char) < FIRST_PRINTABLE_CODEPOINT or char in '<>"|?*' for char in part
        ):
            raise ValueError("A release contains an ambiguous Windows file path.")
        if part.split(".")[0].upper() in {
            "CON",
            "PRN",
            "AUX",
            "NUL",
            *(f"COM{i}" for i in "123456789¹²³"),
            *(f"LPT{i}" for i in "123456789¹²³"),
        }:
            raise ValueError("A release contains a reserved Windows file name.")
    return candidate.as_posix()


def _object(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("The release manifest contains duplicate fields.")
        result[key] = value
    return result


def _manifest(raw: bytes, signature: bytes, key: bytes) -> dict:
    if len(raw) > 8 * 1024**2 or len(signature) != ED25519_SIGNATURE_BYTES:
        raise ValueError("The release manifest or signature is invalid.")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, raw)
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("Release signature verification failed. Nothing was installed.") from exc
    try:
        manifest = json.loads(raw, object_pairs_hook=_object)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("The signed release manifest is unreadable.") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != 1
        or manifest.get("app") != "naadan.ai"
        or not isinstance(manifest.get("version"), str)
        or not VERSION.fullmatch(manifest["version"])
        or manifest.get("platform") != "windows-x86_64"
        or manifest.get("entry") != "naadan.ai.exe"
    ):
        raise ValueError("This package is not a compatible naadan.ai Windows release.")
    files = manifest.get("files")
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise ValueError("The release file list is invalid.")
    names = set()
    total = 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {"path", "size", "sha256"}:
            raise ValueError("The release file metadata is invalid.")
        name = _path(item["path"])
        if name.split("/")[0].casefold() in {".release-manifest.json", ".release-signature"}:
            raise ValueError("The release payload uses a reserved metadata path.")
        if name.casefold() in names:
            raise ValueError("The release contains duplicate file names.")
        names.add(name.casefold())
        if (
            type(item["size"]) is not int
            or item["size"] < 0
            or not isinstance(item["sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
        ):
            raise ValueError("The release file digest or size is invalid.")
        total += item["size"]
    if total > MAX_BYTES or "naadan.ai.exe" not in names:
        raise ValueError("The release payload is invalid or too large.")
    return manifest


def _inspect(archive: zipfile.ZipFile, key: bytes) -> tuple[dict, bytes, bytes]:
    entries = archive.infolist()
    if len(entries) > MAX_FILES + 2:
        raise ValueError("The release archive contains too many entries.")
    seen = set()
    for item in entries:
        name = _path(item.filename)
        if item.is_dir() or name.casefold() in seen or stat.S_ISLNK(item.external_attr >> 16):
            raise ValueError("The release archive contains duplicate, directory or link entries.")
        seen.add(name.casefold())
    if "manifest.json" not in archive.namelist() or "manifest.sig" not in archive.namelist():
        raise ValueError("The package is missing its signed release manifest.")
    if (
        archive.getinfo("manifest.json").file_size > 8 * 1024**2
        or archive.getinfo("manifest.sig").file_size != ED25519_SIGNATURE_BYTES
    ):
        raise ValueError("The release manifest or signature is too large.")
    raw, signature = archive.read("manifest.json"), archive.read("manifest.sig")
    manifest = _manifest(raw, signature, key)
    expected = {"manifest.json", "manifest.sig", *("payload/" + item["path"] for item in manifest["files"])}
    if set(archive.namelist()) != expected:
        raise ValueError("The archive file list does not match the signed manifest.")
    for item in manifest["files"]:
        if archive.getinfo("payload/" + item["path"]).file_size != item["size"]:
            raise ValueError("A release file size does not match its signed manifest.")
    return manifest, raw, signature


def _copy_verified(source: IO[bytes], expected: dict, target: IO[bytes] | None = None) -> None:
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = source.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > expected["size"]:
            raise ValueError("A release file exceeds its signed size.")
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    if total != expected["size"] or digest.hexdigest() != expected["sha256"]:
        raise ValueError("A release file failed its content verification. Nothing was activated.")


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
    import ctypes

    import win32com.client

    root, executable = _root(install_root), Path(executable).resolve()
    if not executable.is_relative_to(root / "releases") or not executable.is_file():
        raise ValueError("The shortcut target is outside the verified installation.")
    shell = win32com.client.Dispatch("WScript.Shell")
    targets = []
    for folder_id in (16, 2):  # Desktop, current-user Start Menu Programs
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, folder_id, None, 0, buffer) != 0:
            raise OSError("Windows could not locate the current user application shortcut folder.")
        folder = Path(buffer.value)
        if folder_id == CSIDL_PROGRAMS:
            folder = folder / "naadan.ai"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "naadan.ai.lnk"
        shortcut = shell.CreateShortcut(str(target))
        if target.exists():
            existing = Path(shortcut.TargetPath).resolve()
            owned = existing.is_relative_to(root / "releases")
            if legacy_root is not None:
                owned = owned or (
                    existing == Path(legacy_root).resolve() / ".venv/Scripts/pythonw.exe"
                    and shortcut.Arguments == "-m local_foundry.desktop"
                )
            if not owned:
                raise ValueError("An unrelated naadan.ai shortcut exists. It was left unchanged.")
        shortcut.TargetPath = str(executable)
        shortcut.Arguments = ""
        shortcut.WorkingDirectory = str(executable.parent)
        shortcut.IconLocation = str(executable) + ",0"
        shortcut.Description = "naadan.ai — local AI workspace"
        shortcut.Save()
        from win32com.propsys import propsys, pscon
        from win32com.shell import shellcon

        properties = propsys.SHGetPropertyStoreFromParsingName(
            str(target), None, shellcon.GPS_READWRITE, propsys.IID_IPropertyStore
        )
        properties.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType("naadan.ai.Desktop"))
        properties.Commit()
        targets.append(str(target))
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        ) as login:
            current = winreg.QueryValueEx(login, "naadan.ai")[0]
            replacement = updated_login_command(str(current), executable, root)
            if replacement:
                winreg.SetValueEx(login, "naadan.ai", 0, winreg.REG_SZ, replacement)
    except FileNotFoundError:
        pass
    return targets


def _notice(message: str, error: bool = False) -> None:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "naadan.ai Setup", 0x10 if error else 0x40)
    elif sys.stdout:
        print(message)


def setup_main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install a verified naadan.ai desktop release for the current user."
    )
    parser.add_argument("--package", type=Path)
    parser.add_argument("--install-root", type=Path)
    parser.add_argument("--legacy-root", type=Path)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        package = args.package
        if package is None:
            base = Path(sys.executable).parent if getattr(sys, "frozen", False) else RESOURCE_ROOT / "dist"
            candidates = list(base.glob("naadan-ai-desktop-*.zip"))
            if len(candidates) != 1:
                raise ValueError(
                    "Keep one signed naadan-ai-desktop ZIP beside this installer, or "
                    "pass --package explicitly."
                )
            package = candidates[0]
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
    except Exception as exc:
        result = {"ok": False, "error": str(exc)}
        if not args.quiet:
            _notice("Installation could not finish.\n\n" + str(exc), error=True)
        code = 1
    if args.result:
        _atomic_json(args.result, result)
    if sys.stdout:
        print(json.dumps(result))
    return code


if __name__ == "__main__":
    raise SystemExit(setup_main())
