"""Bounded signed-manifest parsing and payload verification."""

import hashlib
import json
import re
import stat
import zipfile
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import IO, Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ED25519_PUBLIC_KEY_BYTES = 32
FIRST_PRINTABLE_CODEPOINT = 32
ED25519_SIGNATURE_BYTES = 64
MAX_FILES = 20000
MAX_BYTES = 4 * 1024**3
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?$")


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
