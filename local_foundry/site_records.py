from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING, cast
from uuid import uuid4

from local_foundry.diagnostics import log_expected
from local_foundry.feature_readiness import (
    safe_infrastructure_message,
)
from local_foundry.security import PolicyError

if TYPE_CHECKING:
    from local_foundry.sites import SiteLibrary

from local_foundry.site_contracts import (
    _ACTIVE,
    _LOCK,
    _STATUSES,
    MAX_CAPTURE_BYTES,
    MAX_FILE_BYTES,
    MAX_METADATA_BYTES,
    MAX_REPAIR_ROUNDS,
    MAX_SITES,
    MAX_VERSIONS,
    SHA256_HEX_LENGTH,
    SOURCE_NAMES,
    _identifier,
    _now,
    _plain,
    _prompt,
)


def _read_json(self: SiteLibrary, path: Path) -> dict:
    target = self._path(path)
    if not target.is_file() or target.stat().st_size > MAX_METADATA_BYTES:
        raise ValueError("Saved site metadata is missing or exceeds its size limit.")
    try:
        with target.open("rb") as source:
            raw = source.read(MAX_METADATA_BYTES + 1)
        if len(raw) > MAX_METADATA_BYTES:
            raise ValueError("Saved site metadata exceeds its size limit.")
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        raise ValueError(
            "Saved site metadata could not be read. Keep its folder and export a previous version."
        ) from None
    if not isinstance(value, dict):
        raise ValueError("Saved site metadata is invalid.")
    return value


def _atomic_json(self: SiteLibrary, path: Path, value: dict) -> None:
    target = self._path(path)
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_METADATA_BYTES:
        raise ValueError(
            "This site has reached its saved-history size limit. Export it and start a new project."
        )
    temporary = self._path(target.parent / (".site-" + uuid4().hex + ".tmp"))
    try:
        with temporary.open("xb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        self._path(target)
        temporary.replace(target)
    finally:
        if temporary.exists():
            self._path(temporary).unlink()


def _validate_versions(versions: object) -> set[str]:
    if not isinstance(versions, list) or len(versions) > MAX_VERSIONS:
        raise ValueError("Saved version history is invalid or too large.")
    identifiers = set()
    for version in versions:
        if not isinstance(version, dict):
            raise ValueError("Saved version history is invalid.")
        identifier = _identifier(version.get("id"))
        if identifier in identifiers or version.get("checks_passed") is not True:
            raise ValueError("Saved version history is invalid.")
        identifiers.add(identifier)
        _plain(version.get("created_at"), 40, "Version date")
        _plain(version.get("prompt"), 2000, "Version request")
        _plain(version.get("summary"), 600, "Version summary")
        files = version.get("files")
        if not isinstance(files, dict) or set(files) != set(SOURCE_NAMES):
            raise ValueError("Saved version file manifest is invalid.")
        for item in files.values():
            if (
                not isinstance(item, dict)
                or type(item.get("bytes")) is not int
                or not 0 <= item["bytes"] <= MAX_FILE_BYTES
                or not isinstance(item.get("sha256"), str)
                or len(item["sha256"]) != SHA256_HEX_LENGTH
                or any(char not in "0123456789abcdef" for char in item["sha256"])
            ):
                raise ValueError("Saved version file manifest is invalid.")
        captures = version.get("captures", {})
        if not isinstance(captures, dict) or set(captures) - {"1280", "390"}:
            raise ValueError("Saved site preview manifest is invalid.")
        for capture in captures.values():
            if (
                not isinstance(capture, dict)
                or type(capture.get("bytes")) is not int
                or not 0 < capture["bytes"] <= MAX_CAPTURE_BYTES
                or not isinstance(capture.get("sha256"), str)
                or len(capture["sha256"]) != SHA256_HEX_LENGTH
                or any(char not in "0123456789abcdef" for char in capture["sha256"])
            ):
                raise ValueError("Saved site preview manifest is invalid.")
    return identifiers


def _validate_record(record: dict, site_id: str) -> None:
    if record.get("format") != 1 or record.get("id") != site_id:
        raise ValueError("Saved site metadata does not match this project.")
    _plain(record.get("title"), 80, "Site title")
    _plain(record.get("description"), 600, "Site description", empty=True)
    for name in ("created_at", "updated_at"):
        value = _plain(record.get(name), 40, "Saved date")
        try:
            datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("Saved site date is invalid.") from None
    if record.get("status") not in _STATUSES:
        raise ValueError("Saved site status is invalid.")
    identifiers = _validate_versions(record.get("versions"))
    current = record.get("current_version_id")
    if current is not None and current not in identifiers:
        raise ValueError("The selected site version is not in its saved history.")
    attempt = record.get("last_attempt")
    if attempt is not None:
        if not isinstance(attempt, dict):
            raise ValueError("Saved build state is invalid.")
        _identifier(attempt.get("id"))
        if attempt.get("status") not in {"building", "ready", "failed", "stopped"}:
            raise ValueError("Saved build state is invalid.")
        for name in ("created_at", "updated_at"):
            _plain(attempt.get(name), 40, "Build date")
        _plain(attempt.get("error"), 2000, "Build error", empty=True)
        if type(attempt.get("rounds")) is not int or not 0 <= attempt["rounds"] <= MAX_REPAIR_ROUNDS:
            raise ValueError("Saved build state is invalid.")


def _load(self: SiteLibrary, site_id: str, *, recover: bool = True) -> dict:
    folder = self._site(site_id)
    if not folder.is_dir():
        raise LookupError("This saved site was not found.")
    record = self._read_json(folder / "site.json")
    self._validate_record(record, site_id)
    if recover and record["status"] == "building" and (self._key, site_id) not in _ACTIVE:
        record["status"] = "stopped"
        record["updated_at"] = _now()
        if record["last_attempt"]:
            record["last_attempt"].update(
                status="stopped",
                error="Build interrupted when the app closed. Your last checked version is unchanged.",
            )
        self._atomic_json(folder / "site.json", record)
    return record


PUBLIC_FAILURE_MESSAGES = {
    "Website checks need Node.js.": (
        "Website checks need Node.js. Install the optional website tools, then retry this saved site."
    ),
    ("Website validation tools are unavailable."): (
        "Website validation tools are unavailable. Choose the tools "
        "folder in Advanced settings, then retry this saved site."
    ),
    ("Website checks need the optional local browser/Python"): (
        "Website checks need the optional local browser/Python runtime. "
        "Check the tools runtime in Advanced settings."
    ),
    ("This site source and request exceed the selected model context."): (
        "This site exceeds the selected model context. Use a shorter "
        "request or increase context in Advanced settings."
    ),
    "The repair limit was reached.": (
        "The repair limit was reached. The draft was kept and the last checked version is unchanged."
    ),
    "Build interrupted when the app closed.": (
        "Build interrupted when the app closed. Your last checked version and draft files were kept."
    ),
}


def _public(record: dict, *, brief: bool = False) -> dict:
    names = ("id", "title", "description", "created_at", "updated_at", "current_version_id", "status")
    result = {name: record[name] for name in names}
    if not brief:
        version_fields = {
            "id",
            "created_at",
            "prompt",
            "prompt_truncated",
            "summary",
            "checks_passed",
            "checks",
        }
        attempt_fields = {"id", "status", "created_at", "updated_at", "rounds", "error", "checks"}
        result["versions"] = [
            {name: value for name, value in version.items() if name in version_fields}
            for version in record["versions"]
        ]
        result["last_attempt"] = (
            {name: value for name, value in record["last_attempt"].items() if name in attempt_fields}
            if record["last_attempt"] is not None
            else None
        )
        attempt = result["last_attempt"]
        if attempt and attempt.get("error"):
            error = str(attempt["error"])
            attempt["error"] = safe_infrastructure_message(error) or next(
                (message for prefix, message in PUBLIC_FAILURE_MESSAGES.items() if error.startswith(prefix)),
                "Build stopped; saved versions and draft files were kept."
                if attempt["status"] == "stopped"
                else (
                    "The build could not finish. Saved versions and draft files were "
                    "kept; see the local checks for details."
                ),
            )
    return cast(dict, json.loads(json.dumps(result)))


def list_sites(self: SiteLibrary) -> list[dict]:
    with _LOCK:
        values = []
        for folder in islice(self.root.iterdir(), MAX_SITES * 2):
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            try:
                identifier = _identifier(folder.name)
            except ValueError as exc:
                log_expected("sites.invalid_project_name", exc)
                continue
            try:
                record = self._load(identifier)
                values.append(self._public(record, brief=True))
            except (ValueError, LookupError, OSError, PolicyError):
                # Retain a visible recovery entry rather than making an
                # existing project appear to have been silently deleted.
                try:
                    self._path(folder)
                    stamp = datetime.fromtimestamp(folder.stat().st_mtime, UTC).isoformat()
                except (OSError, PolicyError) as exc:
                    log_expected("sites.inaccessible_project", exc)
                    continue
                values.append(
                    {
                        "id": identifier,
                        "title": "Site needs recovery",
                        "description": (
                            "Saved metadata could not be read. Keep the project folder; its "
                            "files were not deleted."
                        ),
                        "created_at": stamp,
                        "updated_at": stamp,
                        "current_version_id": None,
                        "status": "failed",
                    }
                )
        return sorted(values, key=lambda item: item["updated_at"], reverse=True)[:MAX_SITES]


def create_site(self: SiteLibrary, title: str, prompt: str, *, site_id: str | None = None) -> dict:
    title = _plain(title, 80, "Site title")
    prompt = _prompt(prompt)
    with _LOCK:
        if len(self.list_sites()) >= MAX_SITES:
            raise ValueError(
                "The Sites library is full. Export existing sites before starting another library."
            )
        site_id = _identifier(site_id) if site_id is not None else str(uuid4())
        folder = self._site(site_id)
        folder.mkdir()
        self._path(folder / "versions").mkdir()
        self._path(folder / "attempts").mkdir()
        stamp = _now()
        record = {
            "format": 1,
            "id": site_id,
            "title": title,
            "description": prompt[:600],
            "created_at": stamp,
            "updated_at": stamp,
            "status": "draft",
            "current_version_id": None,
            "versions": [],
            "last_attempt": None,
        }
        self._atomic_json(folder / "site.json", record)
        return self._public(record)


def get_site(self: SiteLibrary, site_id: str) -> dict:
    with _LOCK:
        return self._public(self._load(site_id))
