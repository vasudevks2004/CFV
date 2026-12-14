"""Sites Actions widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtWidgets import (
    QApplication,
)

from local_foundry.security import PolicyError

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def create_site(window: MainWindow, title: str, prompt: str) -> None:
    if window.is_busy() or not window.save_sites_drafts():
        window.sites_page.submission_failed(
            "Finish the active task and save your draft before building a site."
        )
        return
    try:
        job = window.mobile.sites.submit({"title": title, "prompt": prompt, "request_id": str(uuid4())})
        window.open_site(job["site_id"])
        window.refresh_phone()
    except (ValueError, RuntimeError, OSError, sqlite3.Error, PolicyError) as exc:
        window.sites_page.submission_failed(str(exc))


def revise_site(window: MainWindow, identifier: str, prompt: str) -> None:
    if window.is_busy() or not window.save_sites_drafts():
        window.sites_page.submission_failed(
            "Finish the active task and save your draft before applying changes."
        )
        return
    try:
        window.mobile.sites.submit({"prompt": prompt, "request_id": str(uuid4())}, site_id=identifier)
        window.refresh_phone()
    except (ValueError, LookupError, RuntimeError, OSError, sqlite3.Error, PolicyError) as exc:
        window.sites_page.submission_failed(str(exc))


def open_site(window: MainWindow, identifier: str) -> None:
    try:
        record = window.mobile.sites.library.get_site(identifier)
        window.sites_page.set_site(record)
        window._sites_record = record
        window._sites_event_job = ""
        window._sites_image_key = None
        window.refresh_sites()
    except (ValueError, LookupError, RuntimeError, OSError, PolicyError) as exc:
        window.sites_page.show_error(str(exc))


def queue_sites_setting(window: MainWindow, key: str, text: str) -> None:
    window._sites_pending_drafts[key] = text
    window.save_sites_drafts()


def setup_website_tools(window: MainWindow) -> None:
    window.nav.setCurrentRow(6)
    window.advanced_settings_toggle.setChecked(True)
    window.statusBar().showMessage(
        "Choose the existing Python tools runtime, then check website readiness again.", 15000
    )


def retry_site_connection(window: MainWindow) -> None:
    if window._feature_readiness.get("website_generation", {}).get("action") == "settings":
        window.nav.setCurrentRow(6)
        window.advanced_settings_toggle.setChecked(True)
        window.statusBar().showMessage(
            "Choose a downloaded coding model. The chat model is under Chat → Options.", 15000
        )
    else:
        window.check_health()
        window.check_feature_readiness(force=True)


def retry_site_checks(window: MainWindow, identifier: str, _version: str = "") -> None:
    if window.is_busy() or not window.save_sites_drafts():
        return
    try:
        window.mobile.sites.retry_checks(identifier, request_id=str(uuid4()))
        window._sites_image_key = None
        window.refresh_phone()
    except (ValueError, LookupError, RuntimeError, OSError, sqlite3.Error, PolicyError) as exc:
        window.sites_page.show_error(str(exc))


def recover_site_request(window: MainWindow, identifier: str) -> None:
    try:
        text = window.mobile.sites.recover_request(identifier)
        existing = window.sites_page.prompt.toPlainText()
        if existing.strip() and existing.strip() != text.strip():
            QApplication.clipboard().setText(text)
            window.statusBar().showMessage(
                "Recovered request copied. Your unsent changes are still in the composer.", 10000
            )
        else:
            window.sites_page.prompt.setPlainText(text)
            window.statusBar().showMessage(
                "Request recovered as a draft. Review it before applying changes.", 10000
            )
    except (ValueError, LookupError, RuntimeError, OSError, sqlite3.Error, PolicyError) as exc:
        window.sites_page.show_error(str(exc))


def save_sites_drafts(window: MainWindow) -> bool:
    for key, text in list(window._sites_pending_drafts.items()):
        try:
            window.store.set_setting(key, text)
        except (sqlite3.Error, OSError):
            window.sites_page.show_error(
                "Your Sites draft is still here but could not be saved. "
                "Keep this window open and check free disk space."
            )
            return False
        window._sites_pending_drafts.pop(key, None)
    return True


ACTIONS = (
    create_site,
    revise_site,
    open_site,
    queue_sites_setting,
    setup_website_tools,
    retry_site_connection,
    retry_site_checks,
    recover_site_request,
    save_sites_drafts,
)
