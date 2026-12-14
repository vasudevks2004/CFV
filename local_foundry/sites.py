from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from local_foundry import site_attempts, site_generation, site_rechecks, site_records, site_versions
from local_foundry.config import Config
from local_foundry.events import Cancellation, Task
from local_foundry.feature_readiness import (
    InfrastructureError,
    require_tools,
)
from local_foundry.ollama import Ollama
from local_foundry.security import FolderPolicy, PolicyError
from local_foundry.site_contracts import _ACTIVE as _ACTIVE  # noqa: PLC0414
from local_foundry.site_contracts import _ASSET_RULES as _ASSET_RULES  # noqa: PLC0414
from local_foundry.site_contracts import _LOCK as _LOCK  # noqa: PLC0414
from local_foundry.site_contracts import _STATUSES as _STATUSES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_CAPTURE_BYTES as MAX_CAPTURE_BYTES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_EXPORT_BYTES as MAX_EXPORT_BYTES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_FILE_BYTES as MAX_FILE_BYTES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_METADATA_BYTES as MAX_METADATA_BYTES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_PROMPT_CHARS as MAX_PROMPT_CHARS  # noqa: PLC0414
from local_foundry.site_contracts import MAX_REPAIR_ROUNDS as MAX_REPAIR_ROUNDS  # noqa: PLC0414
from local_foundry.site_contracts import MAX_SCREENSHOT_HEIGHT as MAX_SCREENSHOT_HEIGHT  # noqa: PLC0414
from local_foundry.site_contracts import MAX_SCREENSHOT_PIXELS as MAX_SCREENSHOT_PIXELS  # noqa: PLC0414
from local_foundry.site_contracts import MAX_SITE_PROMPT_BYTES as MAX_SITE_PROMPT_BYTES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_SITES as MAX_SITES  # noqa: PLC0414
from local_foundry.site_contracts import MAX_VERSIONS as MAX_VERSIONS  # noqa: PLC0414
from local_foundry.site_contracts import MIN_PNG_BYTES as MIN_PNG_BYTES  # noqa: PLC0414
from local_foundry.site_contracts import SHA256_HEX_LENGTH as SHA256_HEX_LENGTH  # noqa: PLC0414
from local_foundry.site_contracts import SITE_HISTORY_PROMPT_CHARS as SITE_HISTORY_PROMPT_CHARS  # noqa: PLC0414
from local_foundry.site_contracts import SITE_SPEC_SCHEMA as SITE_SPEC_SCHEMA  # noqa: PLC0414
from local_foundry.site_contracts import SOURCE_NAMES as SOURCE_NAMES  # noqa: PLC0414
from local_foundry.site_contracts import _bundle as _bundle  # noqa: PLC0414
from local_foundry.site_contracts import _checks_summary as _checks_summary  # noqa: PLC0414
from local_foundry.site_contracts import _identifier as _identifier  # noqa: PLC0414
from local_foundry.site_contracts import _now as _now  # noqa: PLC0414
from local_foundry.site_contracts import _plain as _plain  # noqa: PLC0414
from local_foundry.site_contracts import _prompt as _prompt  # noqa: PLC0414
from local_foundry.webcheck import Preview, browser_check
from local_foundry.workflow import PortfolioWorkflow


class SiteLibrary:
    """Bounded, atomic records under the application's allowed project root."""

    def __init__(self, project_root: Path):
        raw = Path(project_root).absolute()
        for component in [raw, *raw.parents]:
            if component.is_symlink() or component.is_junction():
                raise PolicyError("Links and junctions are not allowed for Sites projects.")
        raw.mkdir(parents=True, exist_ok=True)
        self.policy = FolderPolicy([raw])
        self.root = self.policy.path(raw / "sites")
        self.root.mkdir(exist_ok=True)
        self._key = str(self.root).casefold()

    def _path(self, path: Path) -> Path:
        candidate = self.policy.path(path)
        if not candidate.is_relative_to(self.root):
            raise PolicyError("This path is outside the Sites library.")
        return candidate

    def _site(self, site_id: str) -> Path:
        return self._path(self.root / _identifier(site_id))

    def _read_json(self, path: Path) -> dict:
        return site_records._read_json(self, path)

    def _atomic_json(self, path: Path, value: dict) -> None:
        return site_records._atomic_json(self, path, value)

    @staticmethod
    def _validate_record(record: dict, site_id: str) -> None:
        return site_records._validate_record(record, site_id)

    def _load(self, site_id: str, *, recover: bool = True) -> dict:
        return site_records._load(self, site_id, recover=recover)

    @staticmethod
    def _public(record: dict, *, brief: bool = False) -> dict:
        return site_records._public(record, brief=brief)

    def list_sites(self) -> list[dict]:
        return site_records.list_sites(self)

    def create_site(self, title: str, prompt: str, *, site_id: str | None = None) -> dict:
        return site_records.create_site(self, title, prompt, site_id=site_id)

    def get_site(self, site_id: str) -> dict:
        return site_records.get_site(self, site_id)

    def retained_request(self, site_id: str) -> str:
        return site_attempts.retained_request(self, site_id)

    def retained_attempt(self, site_id: str, attempt_id: str | None = None) -> dict:
        return site_attempts.retained_attempt(self, site_id, attempt_id)

    def _selected(self, record: dict, version_id: str | None) -> dict:
        return site_versions._selected(self, record, version_id)

    def _version_bundle(self, record: dict, version: dict) -> tuple[Path, dict[str, str]]:
        return site_versions._version_bundle(self, record, version)

    def version_folder(self, site_id: str, version_id: str | None = None) -> Path:
        return site_versions.version_folder(self, site_id, version_id)

    def get_bundle(self, site_id: str, version_id: str | None = None) -> dict[str, str]:
        return site_versions.get_bundle(self, site_id, version_id)

    def _capture(self, path: Path, viewport_width: int) -> bytes | None:
        return site_versions._capture(self, path, viewport_width)

    def preview_image(
        self, site_id: str, version_id: str | None = None, viewport_width: int = 1280
    ) -> Path | None:
        return site_versions.preview_image(self, site_id, version_id, viewport_width)

    def restore_version(self, site_id: str, version_id: str) -> dict:
        return site_versions.restore_version(self, site_id, version_id)

    def export_zip(self, site_id: str, version_id: str | None = None) -> bytes:
        return site_versions.export_zip(self, site_id, version_id)

    @contextmanager
    def build_guard(self, site_id: str) -> Iterator[None]:
        return site_attempts.build_guard(self, site_id)

    def begin_attempt(self, site_id: str, prompt: str) -> tuple[str, Path]:
        return site_attempts.begin_attempt(self, site_id, prompt)

    def update_attempt(
        self,
        site_id: str,
        attempt_id: str,
        *,
        state: str = "building",
        rounds: int = 0,
        error: str = "",
        checks: dict | None = None,
    ) -> dict:
        return site_attempts.update_attempt(
            self, site_id, attempt_id, state=state, rounds=rounds, error=error, checks=checks
        )

    def save_sources(self, folder: Path, bundle: dict[str, str]) -> None:
        return site_attempts.save_sources(self, folder, bundle)

    def promote(
        self, site_id: str, attempt_id: str, sources: dict[str, str], summary: str, checks: dict
    ) -> dict:
        return site_attempts.promote(self, site_id, attempt_id, sources, summary, checks)


class _SiteChecker(PortfolioWorkflow):
    """Reuse existing real checks without the old portfolio persistence/run path."""

    def __init__(self, config: Config, api: Ollama):
        self.config, self.api = config, api
        self.preview: Preview | None = None


class SiteBuilder:
    def __init__(self, config: Config, api: Ollama, library: SiteLibrary):
        self.config, self.api, self.library = config, api, library
        self.preview: Preview | None = None
        self._checker = _SiteChecker(config, api)
        self._cancel = Cancellation()

    def close_preview(self) -> None:
        if self.preview:
            self.preview.close()
            self.preview = None
        self._checker.close_preview()

    def check(self, folder: Path, acceptance: list[dict], task: Task) -> dict:
        # Validation serves a temporary candidate, never the saved public result.
        # Its preview event must not replace the user's last checked version.
        checking = Task()
        checking.cancel = task.cancel
        try:
            report = self._checker.check(folder, acceptance, checking)
            if report.get("passed") is True and self._checker.preview is not None:
                phone = browser_check(
                    folder,
                    self._checker.preview.url,
                    acceptance,
                    task.cancel,
                    viewport=(390, 844),
                    artifact_dir=folder / "phone-check",
                )
                report["reports"]["browser_phone"] = phone
                report["passed"] = phone.get("passed") is True
            return report
        finally:
            self._checker.close_preview()

    def _prerequisites(self, folder: Path) -> None:
        require_tools(self._cancel)

    @staticmethod
    def _infrastructure_error(report: dict) -> InfrastructureError | None:
        reports = report.get("reports")
        if not isinstance(reports, dict):
            return InfrastructureError("worker", report)
        for name, result in reports.items():
            if not isinstance(result, dict) or result.get("passed") is True:
                continue
            if result.get("infrastructure_error"):
                return InfrastructureError(str(result["infrastructure_error"]), result)
            message = json.dumps({"errors": result.get("errors"), "output": result.get("output")}).lower()
            if any(
                marker in message
                for marker in (
                    "browser worker returned no result",
                    "requires a separately configured python",
                    "no module named",
                    "browsertype.launch:",
                    "error: cannot find module",
                    "cannot find package",
                    "the system cannot find the file specified",
                    "process exceeded",
                )
            ):
                code = "browser" if str(name).startswith("browser") else "validators"
                result["infrastructure_error"] = code
                return InfrastructureError(code, result)
        return None

    def _context(self, messages: list[dict]) -> list[dict]:
        if sum(len(item["content"]) for item in messages) > max(4096, self.config.context * 4 - 1000):
            raise ValueError(
                "This site source and request exceed the selected model context. "
                "Use a shorter request or a larger context in Advanced settings. "
                "Your checked version is unchanged."
            )
        return messages

    @staticmethod
    def _missing_check_tools(report: dict) -> bool:
        return SiteBuilder._infrastructure_error(report) is not None

    def run(self, site_id: str, prompt: str, task: Task) -> dict:
        return site_generation.run(self, site_id, prompt, task)

    def retry_checks(self, site_id: str, attempt_id: str, task: Task) -> dict:
        return site_rechecks.retry_checks(self, site_id, attempt_id, task)
