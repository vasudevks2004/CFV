from __future__ import annotations

import hashlib
import io
import struct
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, cast

from local_foundry.webcheck import static_check

if TYPE_CHECKING:
    from local_foundry.sites import SiteLibrary

from local_foundry.site_contracts import (
    _ACTIVE,
    _LOCK,
    MAX_CAPTURE_BYTES,
    MAX_EXPORT_BYTES,
    MAX_FILE_BYTES,
    MAX_SCREENSHOT_HEIGHT,
    MAX_SCREENSHOT_PIXELS,
    MIN_PNG_BYTES,
    SOURCE_NAMES,
    _bundle,
    _identifier,
    _now,
)


def _selected(self: SiteLibrary, record: dict, version_id: str | None) -> dict:
    selected = version_id if version_id is not None else record["current_version_id"]
    if selected is None:
        raise LookupError("This site has no checked version yet. Build a version first.")
    selected = _identifier(selected)
    version = next((item for item in record["versions"] if item["id"] == selected), None)
    if version is None:
        raise LookupError("This saved site version was not found.")
    return cast(dict, version)


def _version_bundle(self: SiteLibrary, record: dict, version: dict) -> tuple[Path, dict[str, str]]:
    folder = self._path(self._site(record["id"]) / "versions" / version["id"])
    if not folder.is_dir():
        raise ValueError("Saved site files are missing. Build a new version; your history was kept.")
    contents = {}
    for name in SOURCE_NAMES:
        target = self._path(folder / name)
        expected = version["files"][name]
        if (
            not target.is_file()
            or target.stat().st_size != expected["bytes"]
            or target.stat().st_size > MAX_FILE_BYTES
        ):
            raise ValueError(
                "Saved site files changed or are missing. Build a new checked "
                "version before previewing or exporting."
            )
        with target.open("rb") as source:
            raw = source.read(MAX_FILE_BYTES + 1)
        if len(raw) != expected["bytes"] or hashlib.sha256(raw).hexdigest() != expected["sha256"]:
            raise ValueError(
                "Saved site files changed. Build a new checked version before previewing or exporting."
            )
        try:
            contents[name] = raw.decode("utf-8")
        except UnicodeError:
            raise ValueError("Saved site source is not valid UTF-8.") from None
    contents = _bundle(contents)
    audit = static_check(folder)
    if not audit["passed"]:
        raise ValueError(
            "Saved site files no longer satisfy the local preview policy. Build a new checked version."
        )
    return folder, contents


def version_folder(self: SiteLibrary, site_id: str, version_id: str | None = None) -> Path:
    with _LOCK:
        record = self._load(site_id)
        version = self._selected(record, version_id)
        return self._version_bundle(record, version)[0]


def get_bundle(self: SiteLibrary, site_id: str, version_id: str | None = None) -> dict[str, str]:
    with _LOCK:
        record = self._load(site_id)
        return self._version_bundle(record, self._selected(record, version_id))[1]


def _capture(self: SiteLibrary, path: Path, viewport_width: int) -> bytes | None:
    target = self._path(path)
    if not target.is_file():
        return None
    if not 0 < target.stat().st_size <= MAX_CAPTURE_BYTES:
        raise ValueError("The saved preview exceeds its image size limit.")
    with target.open("rb") as image:
        raw = image.read(MAX_CAPTURE_BYTES + 1)
    if (
        len(raw) > MAX_CAPTURE_BYTES
        or len(raw) < MIN_PNG_BYTES
        or raw[:8] != b"\x89PNG\r\n\x1a\n"
        or raw[12:16] != b"IHDR"
    ):
        raise ValueError("The saved preview is not a bounded PNG image.")
    width, height = struct.unpack(">II", raw[16:24])
    if (
        width != viewport_width
        or not 0 < height <= MAX_SCREENSHOT_HEIGHT
        or width * height > MAX_SCREENSHOT_PIXELS
    ):
        raise ValueError(
            "The saved preview does not match its requested viewport or exceeds its pixel limit."
        )
    return raw


def preview_image(
    self: SiteLibrary, site_id: str, version_id: str | None = None, viewport_width: int = 1280
) -> Path | None:
    if type(viewport_width) is not int or viewport_width not in {1280, 390}:
        raise ValueError("Choose Desktop (1280) or Phone (390) preview.")
    with _LOCK:
        record = self._load(site_id)
        version = self._selected(record, version_id)
        self._version_bundle(record, version)
        expected = version.get("captures", {}).get(str(viewport_width))
        if expected is None:
            return None
        path = self._path(self._site(site_id) / "captures" / version["id"] / f"{viewport_width}.png")
        raw = self._capture(path, viewport_width)
        if raw is None:
            return None
        if len(raw) != expected["bytes"] or hashlib.sha256(raw).hexdigest() != expected["sha256"]:
            raise ValueError("The saved preview changed. Rebuild the site to create a checked preview.")
        return path


def restore_version(self: SiteLibrary, site_id: str, version_id: str) -> dict:
    with _LOCK:
        if (self._key, _identifier(site_id)) in _ACTIVE:
            raise RuntimeError("Finish or stop the active site build before restoring a version.")
        record = self._load(site_id)
        version = self._selected(record, version_id)
        self._version_bundle(record, version)
        record.update(current_version_id=version["id"], updated_at=_now(), status="ready")
        self._atomic_json(self._site(site_id) / "site.json", record)
        return self._public(record)


def export_zip(self: SiteLibrary, site_id: str, version_id: str | None = None) -> bytes:
    bundle = self.get_bundle(site_id, version_id)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in SOURCE_NAMES:
            archive.writestr(name, bundle[name].encode("utf-8"))
    data = output.getvalue()
    if len(data) > MAX_EXPORT_BYTES:
        raise ValueError("The site export exceeds its size limit.")
    return data
