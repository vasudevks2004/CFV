"""Focused Sites presentation adapter; state remains on its owning view."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QWidget,
)

from local_foundry.ui.site_formatting import _tooltip, _value

if TYPE_CHECKING:
    from local_foundry.sites_ui import SitesPage

MAX_REQUEST_CHARACTERS = 8000


class SiteSubmissionAdapter:
    METHODS = (
        "detach_gallery",
        "set_readiness",
        "_open_details",
        "set_recovery_options",
        "_request_checks",
        "_request_recovery",
        "_submit",
        "set_busy",
        "_sync_controls",
        "_request_preview",
        "_request_export",
        "_request_restore",
    )

    def __init__(self, page: SitesPage) -> None:
        self.page = page

    def detach_gallery(self) -> QWidget:
        page = self.page
        "Move this widget into the app's contextual sidebar; drafts stay here."
        page.gallery_widget.setParent(None)
        page.gallery_widget.setMinimumWidth(0)
        page.gallery_widget.setMaximumWidth(16777215)
        layout = page.gallery_widget.layout()
        if layout is not None:
            layout.setContentsMargins(0, 0, 0, 0)
        return page.gallery_widget

    def set_readiness(
        self, generation: bool | None = None, tools: bool | None = None, detail: str = ""
    ) -> None:
        page = self.page
        "Show independently observed model and tool readiness, without probing."
        page._generation_ready = generation if isinstance(generation, bool) else None
        page._tools_ready = tools if isinstance(tools, bool) else None
        labels = {True: "Ready", False: "Unavailable", None: "Not checked"}
        page.readiness_label.setText(
            "Site generation: "
            + labels[page._generation_ready]
            + " · Website tools: "
            + labels[page._tools_ready]
        )
        page.readiness_label.setToolTip(_tooltip(_value(detail, 1600)))
        page.retry_connection_button.setVisible(page._generation_ready is False)
        page.setup_tools_button.setVisible(page._tools_ready is False)
        page._show_next_step()
        page._sync_controls()

    def _open_details(self) -> None:
        page = self.page
        page.details_dialog.show()
        page.details_dialog.raise_()
        page.details_dialog.activateWindow()

    def set_recovery_options(self, can_retry_checks: bool, can_recover_request: bool) -> None:
        page = self.page
        "Use the owning service's observed recovery capabilities for this site."
        page._recovery_options = (bool(can_retry_checks), bool(can_recover_request))
        page._sync_controls()

    def _request_checks(self) -> None:
        page = self.page
        if page.retry_checks_button.isEnabled():
            page.retry_checks_requested.emit(page.site_id, page.selected_version_id())

    def _request_recovery(self) -> None:
        page = self.page
        if page.recover_button.isEnabled():
            page.recover_request_requested.emit(page.site_id)

    def _submit(self) -> None:
        page = self.page
        if page._busy or page._pending_site:
            return
        if page._generation_ready is False or page._tools_ready is False:
            page.show_error(
                "The required AI connection or website tools are unavailable. Your draft is kept."
            )
            return
        prompt = page.prompt.toPlainText().strip()
        if not prompt:
            page.show_error("Describe the site or the change you want first.")
            page.prompt.setFocus()
            return
        if len(prompt) > MAX_REQUEST_CHARACTERS:
            page.show_error("Keep this request under 8,000 characters. Your draft is still here.")
            return
        page.problem.hide()
        page._submitted = (page.site_id, page.prompt.toPlainText())
        if page.site_id:
            page.revise_requested.emit(page.site_id, prompt)
        else:
            title = page.name.text().strip() or prompt.splitlines()[0][:64]
            page.create_requested.emit(title, prompt)

    def set_busy(self, busy: bool) -> None:
        page = self.page
        page._busy = bool(busy)
        page.stop_button.setVisible(page._busy)
        page.stop_button.setEnabled(page._busy)
        if not page._busy:
            page._show_site_state()
        page._show_next_step()
        page._sync_controls()

    def _sync_controls(self) -> None:
        page = self.page
        ready = not page._busy and (not page._pending_site)
        version = page._selected_version()
        checked = bool(version and version.get("checks_passed") is True)
        page.new_button.setEnabled(not page._busy)
        page.gallery.setEnabled(not page._busy)
        page.search.setEnabled(not page._busy)
        page.submit_button.setEnabled(
            ready and page._generation_ready is not False and (page._tools_ready is not False)
        )
        page.name.setEnabled(ready)
        page.version_picker.setEnabled(ready and bool(page._versions()))
        page.versions_list.setEnabled(ready)
        page.preview_button.setEnabled(ready and checked)
        page.export_button.setEnabled(ready and checked)
        current = _value(page._site.get("current_version_id"), 64) if page._site else ""
        page.restore_button.setEnabled(ready and checked and (page.selected_version_id() != current))
        page.desktop_button.setEnabled(ready and checked)
        page.phone_button.setEnabled(ready and checked)
        image_available = page._pixmap is not None and page._image_width == page._preview_width
        page.image_mode.setEnabled(image_available)
        page.expand_button.setEnabled(image_available)
        page.details_button.setEnabled(bool(page._site or page.activity.toPlainText()))
        can_check, can_recover = page._recovery_options or (bool(page.site_id), bool(page.site_id))
        page.recovery_actions.setVisible(page._failure and bool(page.site_id) and (can_check or can_recover))
        page.retry_checks_button.setVisible(can_check)
        page.recover_button.setVisible(can_recover)
        page.retry_checks_button.setEnabled(
            ready and bool(page.site_id) and can_check and (page._tools_ready is not False)
        )
        page.recover_button.setEnabled(ready and bool(page.site_id) and can_recover)
        page.retry_connection_button.setEnabled(ready)
        page.setup_tools_button.setEnabled(ready)

    def _request_preview(self) -> None:
        page = self.page
        if page.preview_button.isEnabled():
            page.preview_requested.emit(page.site_id, page.selected_version_id())

    def _request_export(self) -> None:
        page = self.page
        if page.export_button.isEnabled():
            page.export_requested.emit(page.site_id, page.selected_version_id())

    def _request_restore(self) -> None:
        page = self.page
        if page.restore_button.isEnabled():
            page.restore_requested.emit(page.site_id, page.selected_version_id())
