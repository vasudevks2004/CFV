from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_foundry.site_jobs import SiteJobs

from local_foundry.site_job_contracts import _timestamp


def _event(self: SiteJobs, identifier: str, event: dict) -> None:
    with self.lock:
        job = self._get_record(identifier)
        kind = str(event.get("kind", "log"))[:24]
        text = str(event.get("text", ""))
        if kind == "file":
            text = Path(text).name
        elif kind in {"site_status", "spec"}:
            text = "Project status updated." if kind == "site_status" else "Website plan prepared."
        elif kind == "tests":
            try:
                report = json.loads(text)
                checks = report.get("checks", {})
                if not isinstance(checks, dict):
                    checks = {}
                passed = sum(value is True for value in checks.values())
                total = len(checks)
                text = (
                    "Website checks passed" if report.get("passed") is True else "Website checks need changes"
                )
                if total:
                    text += f" · {passed} of {total} checks passed"
                text += "."
            except (ValueError, TypeError, AttributeError, RecursionError):
                text = "Website validation returned a report; open the project checks for details."
        elif kind == "state" and event.get("state") in {"failed", "stopped"}:
            text = (
                "Build stopped; saved versions and draft files were kept."
                if event["state"] == "stopped"
                else (
                    "Build failed; open the project checks for details. Saved "
                    "versions and draft files were kept."
                )
            )
        item = {
            "kind": kind,
            "text": text[:1200],
            "state": str(event.get("state", "working")),
            "timestamp": event.get("timestamp") if _timestamp(event.get("timestamp")) else time.time(),
        }
        job["events"] = (job["events"] + [item])[-40:]
        if kind == "state":
            job["message"] = text[:300]
        job["updated_at"] = time.time()
        self._save(job)
    self.changed()
