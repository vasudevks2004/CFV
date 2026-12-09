"""Sites Status widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

from local_foundry.security import PolicyError

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def refresh_sites(window: MainWindow) -> None:
    if window.closing or not hasattr(window, "sites_page"):
        return
    try:
        window.sites_page.set_sites(window.mobile.sites.library.list_sites())
        identifier = window.sites_page.site_id
        if identifier:
            record = window.mobile.sites.library.get_site(identifier)
            if record != window._sites_record:
                window.sites_page.set_site(record)
                window._sites_record = record
            window.sites_page.set_recovery_options(**window.mobile.sites.recovery_options(identifier))
            job = window.mobile.sites.latest_job(identifier)
            if job:
                if window._sites_event_job != job["id"]:
                    window._sites_event_job = job["id"]
                    window._sites_event_keys.clear()
                    window.sites_page.activity.clear()
                for entry in job.get("events", []):
                    key = json.dumps(entry, sort_keys=True)
                    if key not in window._sites_event_keys:
                        window._sites_event_keys.add(key)
                        window.sites_page.show_event({**entry, "site_id": identifier})
                if job.get("storage_warning"):
                    window.sites_page.show_error(job["storage_warning"])
                elif job.get("error"):
                    window.sites_page.show_build_error(job["error"])
        else:
            window._sites_record = None
        busy = bool(window.worker and window.worker.isRunning()) or window.mobile.is_busy()
        window.sites_page.set_busy(busy)
        if identifier and job and job.get("persistence_pending") and job.get("state") != "working":
            window.sites_page.stop_button.setEnabled(False)
            window.sites_page.state.setText("Saving site status…")
        window.refresh_site_image()
        if window._sites_pending_drafts:
            window.save_sites_drafts()
    except (ValueError, LookupError, RuntimeError, OSError, sqlite3.Error, PolicyError) as exc:
        window.sites_page.show_error(str(exc))


def refresh_site_image(window: MainWindow) -> None:
    identifier = window.sites_page.site_id
    version = window.sites_page.selected_version_id()
    width = window.sites_page.viewport_width
    key = (identifier, version, width)
    if key == window._sites_image_key:
        return
    window._sites_image_key = key
    if not identifier or not version:
        return
    try:
        path = window.mobile.sites.library.preview_image(identifier, version, viewport_width=width)
        if path:
            window.sites_page.set_preview_image(path, width)
        else:
            window.sites_page.show_preview_unavailable("No saved screenshot for this size · use Open preview")
    except (ValueError, LookupError, RuntimeError, OSError, PolicyError) as exc:
        window.sites_page.show_preview_unavailable("Screenshot unavailable · use Open preview")
        window.sites_page.show_error(str(exc))


ACTIONS = (
    refresh_sites,
    refresh_site_image,
)
