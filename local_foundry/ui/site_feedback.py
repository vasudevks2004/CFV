"""Focused Sites presentation adapter; state remains on its owning view."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from local_foundry.feature_readiness import safe_infrastructure_message
from local_foundry.ui.site_formatting import _value

if TYPE_CHECKING:
    from local_foundry.sites_ui import SitesPage


class SiteFeedbackAdapter:
    METHODS = (
        "_show_checks",
        "_show_site_state",
        "_show_next_step",
        "show_event",
        "show_error",
        "show_build_error",
        "submission_failed",
    )

    def __init__(self, page: SitesPage) -> None:
        self.page = page

    def _show_checks(self) -> None:
        page = self.page
        sections: list[str] = []
        attempt = page._site.get("last_attempt") if page._site else None
        if isinstance(attempt, dict):
            status = {
                "building": "in progress",
                "ready": "completed",
                "failed": "failed",
                "stopped": "stopped",
            }.get(_value(attempt.get("status"), 40), "not completed")
            text = "Latest build · " + status + "\n" + page._check_details(attempt.get("checks"))
            if attempt.get("error"):
                text += "\n" + _value(attempt["error"], 2000)
            sections.append(text)
        version = page._selected_version()
        if version:
            sections.append(
                page.version_picker.currentText() + "\n" + page._check_details(version.get("checks"))
            )
        page.checks.setPlainText("\n\n".join(sections) or "No completed website checks yet.")

    def _show_site_state(self) -> None:
        page = self.page
        status = _value(page._site.get("status"), 40) if page._site else "draft"
        labels = {
            "ready": "Checked local version",
            "checked": "Checked local version",
            "building": "Building…",
            "working": "Building…",
            "failed": "Last build failed",
            "stopped": "Build stopped",
            "finished": "Build finished",
        }
        page.state.setText(labels.get(status, "Local draft"))
        page._failure = status in ("failed", "stopped")
        page._show_next_step()

    def _show_next_step(self) -> None:
        page = self.page
        if page._busy:
            text = "Working on your request. You can write your next change below."
        elif page._generation_ready is False:
            text = "Retry the local AI connection to create or change a site. Your draft is kept."
        elif page._tools_ready is False:
            text = "Set up the website tools before creating or checking a site. Your draft is kept."
        elif page._failure:
            text = "Your request is kept. Recover it to review, or retry checks on saved files."
            if page._selected_version():
                text += " The previous saved version is still available."
        elif page._selected_version():
            text = "Saved locally. Open preview to try it, or describe your next change below."
        else:
            text = "Describe your site below to create local website files."
        page.next_step.setText(text)

    def show_event(self, event: dict) -> None:
        page = self.page
        if not isinstance(event, dict):
            return
        identifier = _value(event.get("site_id"), 64)
        if identifier and identifier != page.site_id:
            return
        kind = _value(event.get("kind"), 40)
        text = _value(event.get("text"), 2000)
        if kind == "site_status":
            return
        if kind == "spec":
            try:
                plan = json.loads(text)
                text = "Plan: " + _value(plan.get("summary"), 600)
            except (ValueError, TypeError, AttributeError):
                text = "Website plan prepared."
        elif kind == "tests":
            try:
                result = json.loads(text)
                text = (
                    "Website checks passed."
                    if result.get("passed") is True
                    else "Some website checks need repairs."
                )
            except (ValueError, TypeError, AttributeError):
                text = "Website checks completed. Details are retained with the project."
        elif kind == "preview":
            text = "Local browser preview is ready."
        if kind == "state":
            state = _value(getattr(event.get("state"), "value", event.get("state")), 40)
            labels = {
                "working": "Building…",
                "waiting": "Needs attention",
                "finished": "Build finished",
                "failed": "Build failed",
                "stopped": "Build stopped",
                "idle": "Local draft",
            }
            page.state.setText(labels.get(state, "Local draft"))
            page._failure = state in ("failed", "stopped")
            page._show_next_step()
        if text:
            page.activity.appendPlainText("Saved a project file" if kind == "file" else text)
        page._sync_controls()

    def show_error(self, message: str) -> None:
        page = self.page
        page.problem.setText(
            _value(message, 1200) or "This action could not be completed. Your draft is safe."
        )
        page.problem.show()
        page._pending_site = ""
        page._failure = bool(page.site_id)
        page._show_next_step()
        page._render_gallery()
        page._sync_controls()

    def show_build_error(self, message: str) -> None:
        page = self.page
        "Explain a saved check failure without displaying raw checker diagnostics."
        infrastructure = safe_infrastructure_message(message)
        if infrastructure:
            page.show_error(infrastructure)
            return
        attempt = page._site.get("last_attempt") if page._site else None
        report = attempt.get("checks") if isinstance(attempt, dict) else None
        reason = page._build_check_reason(report)
        if not reason:
            page.show_error(message)
            return
        text = reason + " Your request and draft are kept."
        current = _value(page._site.get("current_version_id"), 64) if page._site else ""
        if any(
            _value(version.get("id"), 64) == current and version.get("checks_passed") is True
            for version in page._versions()
        ):
            text += " Your previous checked version is still available."
        else:
            text += " This draft has not been saved as a checked version."
        page.show_error(text)

    def submission_failed(self, message: str) -> None:
        page = self.page
        page._submitted = None
        page.show_error(message)
