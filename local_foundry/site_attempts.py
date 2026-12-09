from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from jsonschema import Draft202012Validator

from local_foundry.webcheck import static_check

if TYPE_CHECKING:
    from local_foundry.sites import SiteLibrary

from local_foundry.site_contracts import (
    _ACTIVE,
    _LOCK,
    MAX_FILE_BYTES,
    MAX_VERSIONS,
    SITE_HISTORY_PROMPT_CHARS,
    SITE_SPEC_SCHEMA,
    SOURCE_NAMES,
    _bundle,
    _checks_summary,
    _identifier,
    _now,
    _plain,
    _prompt,
)


def retained_request(self: SiteLibrary, site_id: str) -> str:
    """Full private request for an explicit desktop draft-recovery action."""
    with _LOCK:
        record = self._load(site_id)
        attempt = record.get("last_attempt")
        if not isinstance(attempt, dict):
            raise LookupError("This site has no retained build request yet.")
        folder = self._path(self._site(site_id) / "attempts" / _identifier(attempt["id"]))
        return _prompt(self._read_json(folder / "attempt.json").get("prompt"))


def retained_attempt(self: SiteLibrary, site_id: str, attempt_id: str | None = None) -> dict:
    """Read a bounded retained candidate without serving or trusting its files."""
    with _LOCK:
        record = self._load(site_id)
        attempt = record.get("last_attempt")
        if (
            not isinstance(attempt, dict)
            or attempt["status"] == "building"
            or attempt["rounds"] < 1
            or (attempt_id is not None and attempt["id"] != _identifier(attempt_id))
        ):
            raise LookupError(
                "No complete retained website files are available for Retry "
                "checks. Recover the request instead."
            )
        folder = self._path(self._site(site_id) / "attempts" / _identifier(attempt["id"]))
        journal = self._read_json(folder / "attempt.json")
        prompt = _prompt(journal.get("prompt"))
        spec = self._read_json(folder / "spec.json")
        Draft202012Validator(SITE_SPEC_SCHEMA).validate(spec)
        candidate = self._path(folder / f"round-{attempt['rounds']}")
        files = {}
        for name in SOURCE_NAMES:
            path = self._path(candidate / name)
            if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                raise LookupError("The retained website files are incomplete. Recover the request instead.")
            with path.open("rb") as source:
                raw = source.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError("The retained website files exceed their size limit.")
            files[name] = raw.decode("utf-8")
        return {"attempt_id": attempt["id"], "prompt": prompt, "spec": spec, "sources": _bundle(files)}


def build_guard(self: SiteLibrary, site_id: str) -> Iterator[None]:
    key = (self._key, _identifier(site_id))
    with _LOCK:
        self._load(site_id)
        if key in _ACTIVE:
            raise RuntimeError("This site is already being built. Finish or stop it first.")
        _ACTIVE.add(key)
    try:
        yield
    finally:
        with _LOCK:
            _ACTIVE.discard(key)


def begin_attempt(self: SiteLibrary, site_id: str, prompt: str) -> tuple[str, Path]:
    prompt = _prompt(prompt)
    with _LOCK:
        record = self._load(site_id, recover=False)
        if len(record["versions"]) >= MAX_VERSIONS:
            raise ValueError("This site has 100 saved versions. Export it and start a new project.")
        attempt_id = str(uuid4())
        folder = self._path(self._site(site_id) / "attempts" / attempt_id)
        folder.mkdir()
        attempt = {
            "id": attempt_id,
            "status": "building",
            "created_at": _now(),
            "updated_at": _now(),
            "prompt": prompt,
            "rounds": 0,
            "error": "",
            "checks": None,
        }
        self._atomic_json(folder / "attempt.json", attempt)
        record.update(
            status="building",
            updated_at=attempt["updated_at"],
            last_attempt={key: value for key, value in attempt.items() if key != "prompt"},
        )
        self._atomic_json(self._site(site_id) / "site.json", record)
        return attempt_id, folder


def update_attempt(
    self: SiteLibrary,
    site_id: str,
    attempt_id: str,
    *,
    state: str = "building",
    rounds: int = 0,
    error: str = "",
    checks: dict | None = None,
) -> dict:
    if state not in {"building", "ready", "failed", "stopped"}:
        raise ValueError("Invalid site build state.")
    with _LOCK:
        record = self._load(site_id, recover=False)
        if not record["last_attempt"] or record["last_attempt"]["id"] != _identifier(attempt_id):
            raise RuntimeError("This site build has been replaced.")
        folder = self._path(self._site(site_id) / "attempts" / attempt_id)
        attempt = self._read_json(folder / "attempt.json")
        attempt.update(
            status=state,
            updated_at=_now(),
            rounds=max(0, min(rounds, 5)),
            error=str(error)[:2000],
            checks=_checks_summary(checks) if checks is not None else None,
        )
        self._atomic_json(folder / "attempt.json", attempt)
        record.update(
            status=state,
            updated_at=attempt["updated_at"],
            last_attempt={key: value for key, value in attempt.items() if key != "prompt"},
        )
        self._atomic_json(self._site(site_id) / "site.json", record)
        return self._public(record)


def save_sources(self: SiteLibrary, folder: Path, bundle: dict[str, str]) -> None:
    values = _bundle(bundle)
    target = self._path(folder)
    target.mkdir(exist_ok=False)
    for name in SOURCE_NAMES:
        path = self._path(target / name)
        with path.open("xb") as output:
            output.write(values[name].encode("utf-8"))


def _save_captures(self: SiteLibrary, site_id: str, attempt_id: str, attempt: dict, version_id: str) -> dict:
    captures = {}
    round_folder = self._path(self._site(site_id) / "attempts" / attempt_id / f"round-{attempt['rounds']}")
    for viewport_width, source in [
        (1280, round_folder / "preview.png"),
        (390, round_folder / "phone-check" / "preview.png"),
    ]:
        try:
            raw = self._capture(source, viewport_width)
        except (OSError, ValueError):
            raw = None
        if raw is not None:
            capture_folder = self._path(self._site(site_id) / "captures" / version_id)
            capture_folder.mkdir(parents=True, exist_ok=True)
            with self._path(capture_folder / f"{viewport_width}.png").open("xb") as output:
                output.write(raw)
            captures[str(viewport_width)] = {
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
    return captures


def promote(
    self: SiteLibrary, site_id: str, attempt_id: str, sources: dict[str, str], summary: str, checks: dict
) -> dict:
    if checks.get("passed") is not True:
        raise ValueError("Only a version that passed validation can become the current site.")
    values = _bundle(sources)
    summary = _plain(summary, 600, "Version summary")
    with _LOCK:
        record = self._load(site_id, recover=False)
        if not record["last_attempt"] or record["last_attempt"]["id"] != _identifier(attempt_id):
            raise RuntimeError("This site build has been replaced.")
        attempt = self._read_json(self._path(self._site(site_id) / "attempts" / attempt_id / "attempt.json"))
        version_id = str(uuid4())
        folder = self._path(self._site(site_id) / "versions" / version_id)
        self.save_sources(folder, values)
        manifest = {
            name: {
                "bytes": len(source.encode("utf-8")),
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }
            for name, source in values.items()
        }
        audit = static_check(folder)
        if not audit["passed"]:
            raise ValueError(
                "The site source did not pass the local preview policy; the checked version is unchanged."
            )
        captures = _save_captures(self, site_id, attempt_id, attempt, version_id)
        version = {
            "id": version_id,
            "created_at": _now(),
            "prompt": attempt["prompt"][:2000],
            "prompt_truncated": len(attempt["prompt"]) > SITE_HISTORY_PROMPT_CHARS,
            "summary": summary,
            "checks_passed": True,
            "checks": _checks_summary(checks),
            "files": manifest,
            "captures": captures,
        }
        record["versions"].append(version)
        attempt.update(status="ready", updated_at=version["created_at"], checks=_checks_summary(checks))
        self._atomic_json(self._path(self._site(site_id) / "attempts" / attempt_id / "attempt.json"), attempt)
        record.update(
            current_version_id=version_id,
            updated_at=version["created_at"],
            status="ready",
            last_attempt={key: value for key, value in attempt.items() if key != "prompt"},
        )
        self._atomic_json(self._site(site_id) / "site.json", record)
        return self._public(record)
