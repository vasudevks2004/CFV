"""Bind the exact Sites editor to the existing, local Sites controller."""

from __future__ import annotations

import base64
import json
import sqlite3

from PySide6.QtCore import QBuffer, QIODevice, Qt

from local_foundry.security import PolicyError
from local_foundry.ui.exact_work_board import quiet_busy

MAX_EDITOR_EVENT = 56_000
_MAX_BRIEF = 8_000
_MAX_NAME = 80


class ExactSitesEditor:
    def __init__(self, window):
        self.window = window
        self.open = False
        self._generation = 0
        self._image_key = None
        self._image_data = ""
        self._submitted_brief = ""
        self._cleared_prompt = ("", 0)

    @property
    def identity(self):
        return f"{self._generation}:{self.window.sites_page.site_id}"

    def _preview(self):
        page = self.window.sites_page
        pixmap = page._pixmap
        key = (page.site_id, page.selected_version_id(), page.viewport_width,
               pixmap.cacheKey() if pixmap is not None else 0)
        if key == self._image_key:
            return self._image_data
        self._image_key = key
        self._image_data = ""
        if pixmap is not None and page._image_width == page.viewport_width:
            scaled = pixmap.scaled(820, 540, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            buffer = QBuffer()
            if buffer.open(QIODevice.OpenModeFlag.WriteOnly) and scaled.save(buffer, "PNG"):
                raw = bytes(buffer.data())
                if len(raw) <= 1_500_000:
                    self._image_data = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
        return self._image_data

    def state(self):
        w = self.window
        p = w.sites_page
        busy = quiet_busy(w)
        picker = p.version_picker
        version = p.selected_version_id()
        brief = p.prompt.toPlainText()
        if self._submitted_brief and not busy and p._submitted is None:
            if not brief:
                self._cleared_prompt = (self._submitted_brief, self._cleared_prompt[1] + 1)
            self._submitted_brief = ""
        versions = [{"id": str(picker.itemData(i)), "label": picker.itemText(i)}
                    for i in range(min(200, picker.count())) if picker.itemData(i)]
        return {
            "editor": True, "identity": self.identity, "existing": bool(p.site_id),
            "busy": busy, "title": p.site_title.text(),
            "name": p.name.text() if not p.site_id else "",
            "prompt": brief[:_MAX_BRIEF], "cleared_prompt": self._cleared_prompt,
            "status": p.state.text(), "readiness": p.readiness_label.text(),
            "description": p.description.text(), "notice": p.problem.text() if not p.problem.isHidden() else "",
            "activity": p.activity.document().lastBlock().text()[:280],
            "next_step": p.next_step.text(),
            "submit_label": p.submit_button.text(), "can_submit": not busy and p.submit_button.isEnabled(),
            "can_stop": bool(p.site_id and p.stop_button.isEnabled() and w.mobile.sites.is_busy()),
            "can_retry": not p.retry_connection_button.isHidden() and not busy,
            "can_setup": not p.setup_tools_button.isHidden() and not busy,
            "can_checks": not p.recovery_actions.isHidden() and p.retry_checks_button.isEnabled() and not busy,
            "can_recover": not p.recovery_actions.isHidden() and p.recover_button.isEnabled() and not busy,
            "can_preview": bool(version and p.preview_button.isEnabled() and not busy),
            "can_expand": p.expand_button.isEnabled(), "can_details": p.details_button.isEnabled(),
            "can_export": p.export_button.isEnabled() and not busy,
            "can_restore": p.restore_button.isEnabled() and not busy,
            "versions": versions, "version": version,
            "viewport": "phone" if p.viewport_width == 390 else "desktop",
            "screenshot": self._preview(), "screenshot_caption": p.preview_caption.text(),
            "preview_notice": p.preview_image.text()[:280],
        }

    def gallery(self):
        if self.open and not self.window.save_sites_drafts():
            return False
        self.open = False
        self._generation += 1
        return True

    def _form(self, value):
        if len(value) > MAX_EDITOR_EVENT:
            return False
        try:
            data = json.loads(value)
        except (ValueError, RecursionError):
            return False
        if not isinstance(data, dict) or data.get("identity") != self.identity:
            return False
        name, prompt = data.get("name"), data.get("prompt")
        if (not isinstance(name, str) or not isinstance(prompt, str)
                or len(name) > _MAX_NAME or len(prompt) > _MAX_BRIEF):
            return False
        p = self.window.sites_page
        if not p.site_id and not self.window.is_busy() and p.name.text() != name:
            p.name.setText(name)
        if p.prompt.toPlainText() != prompt:
            p.prompt.setPlainText(prompt)
        return True

    def action(self, action, value):
        w = self.window
        p = w.sites_page
        busy = w.is_busy()
        if action == "workspace-sites-draft":
            return self.open and self._form(value)
        if action == "workspace-sites-submit":
            if not self.open or busy or not self._form(value):
                return False
            brief = p.prompt.toPlainText()
            p.submit_button.click()
            if p._submitted is not None and p._submitted[1] == brief:
                self._submitted_brief = brief
            return True
        if action == "workspace-new-site" and not value:
            if busy or not w.save_sites_drafts():
                return False
            p.new_site()
            self._submitted_brief = ""
            w.refresh_sites()
            self.open = True
            self._generation += 1
            return True
        if action == "workspace-site":
            if (busy or not value or len(value) > 64 or not w.save_sites_drafts()
                    or not any(row.get("id") == value for row in w.mobile.sites.library.list_sites()[:36])):
                return False
            w.open_site(value)
            if p.site_id != value:
                return False
            self.open = True
            self._submitted_brief = ""
            self._generation += 1
            return True
        if not self.open:
            return False
        if action == "workspace-sites-version":
            if not busy and value and len(value) <= 64 and (index := p.version_picker.findData(value)) >= 0:
                p.version_picker.setCurrentIndex(index)
                return True
            return False
        if value:
            return False
        if action == "workspace-sites-back":
            return self.gallery()
        if action == "workspace-sites-stop":
            if p.site_id and w.mobile.sites.is_busy():
                job = w.mobile.sites.latest_job(p.site_id)
                if job and job.get("state") == "working":
                    w.mobile.sites.cancel(job["id"])
                    return True
            return False
        button = {
            "workspace-sites-preview": p.preview_button,
            "workspace-sites-details": p.details_button,
            "workspace-sites-desktop": p.desktop_button,
            "workspace-sites-phone": p.phone_button,
            "workspace-sites-retry": p.retry_connection_button,
            "workspace-sites-setup": p.setup_tools_button,
            "workspace-sites-expand": p.expand_button,
            "workspace-sites-checks": p.retry_checks_button,
            "workspace-sites-recover": p.recover_button,
            "workspace-sites-export": p.export_button,
            "workspace-sites-restore": p.restore_button,
        }.get(action)
        if button is None or not button.isEnabled():
            return False
        if action not in {"workspace-sites-details", "workspace-sites-expand"} and busy:
            return False
        if action in {"workspace-sites-setup", "workspace-sites-retry"} and button.isHidden():
            return False
        if action in {"workspace-sites-checks", "workspace-sites-recover"} and (
            button.isHidden() or p.recovery_actions.isHidden()
        ):
            return False
        button.click()
        return True

    def guarded_action(self, action, value):
        try:
            return self.action(action, value)
        except (OSError, ValueError, LookupError, RuntimeError, sqlite3.Error, PolicyError):
            self.window.sites_page.show_error("This Sites action couldn't finish. Your saved sites weren't changed.")
            return True
