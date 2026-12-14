"""Focused Sites presentation adapter; state remains on its owning view."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QListWidgetItem,
)

from local_foundry.ui.site_formatting import _local_date, _tooltip, _value

if TYPE_CHECKING:
    from local_foundry.sites_ui import SitesPage


class SiteSelectionAdapter:
    METHODS = (
        "set_sites",
        "_render_gallery",
        "_open_selected",
        "new_site",
        "set_site",
        "_versions",
        "_selected_version",
        "_version_changed",
        "_history_selected",
        "set_draft",
        "_remember_draft",
        "_draft_edited",
    )

    def __init__(self, page: SitesPage) -> None:
        self.page = page

    def set_sites(self, values: list[dict]) -> None:
        page = self.page
        page._sites = [dict(value) for value in values[:200] if isinstance(value, dict) and value.get("id")]
        page._render_gallery()

    def _render_gallery(self, *_: str) -> None:
        page = self.page
        query = page.search.text().strip().casefold()
        page.gallery.blockSignals(True)
        page.gallery.clear()
        for site in page._sites:
            title = _value(site.get("title"), 100) or "Untitled site"
            description = _value(site.get("description"), 1000)
            if query and query not in (title + " " + description).casefold():
                continue
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, _value(site["id"], 64))
            item.setToolTip(_tooltip(title))
            item.setSizeHint(QSize(150, 38))
            page.gallery.addItem(item)
            if item.data(Qt.ItemDataRole.UserRole) == page.site_id:
                page.gallery.setCurrentItem(item)
        page.gallery.blockSignals(False)
        page.gallery_empty.setText("No matching sites." if query else "Your saved sites will appear here.")
        page.gallery_empty.setVisible(page.gallery.count() == 0)

    def _open_selected(self, item: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        page = self.page
        if item is None or page._busy:
            return
        identifier = _value(item.data(Qt.ItemDataRole.UserRole), 64)
        if identifier == page.site_id:
            return
        page._remember_draft()
        page._pending_site = identifier
        page._sync_controls()
        page.open_requested.emit(identifier)

    def new_site(self) -> None:
        page = self.page
        if page._busy:
            return
        page.set_site(None)
        page.gallery.blockSignals(True)
        page.gallery.setCurrentRow(-1)
        page.gallery.blockSignals(False)
        page.prompt.setFocus()

    def set_site(self, site: dict | None) -> None:
        page = self.page
        previous_id = page.site_id
        previous_version = _value(page._site.get("current_version_id"), 64) if page._site else ""
        previous_versions = {_value(value.get("id"), 64) for value in page._versions()}
        selected_version = page.selected_version_id()
        page._remember_draft()
        page._site = dict(site) if isinstance(site, dict) else None
        if page.site_id != previous_id:
            page._recovery_options = None
        page._pending_site = ""
        current_version = _value(page._site.get("current_version_id"), 64) if page._site else ""
        adopting_creation = bool(
            page._submitted and page._submitted[0] == "" and (not previous_id) and page.site_id
        )
        if adopting_creation:
            assert page._submitted is not None  # noqa: S101 -- Creation branch invariant.
            page._drafts.setdefault(page.site_id, page._drafts.get("", ""))
            page.draft_changed.emit(page.site_id, page._drafts[page.site_id])
            page._drafts[""] = ""
            page.draft_changed.emit("", "")
            page.name.clear()
            page._submitted = (page.site_id, page._submitted[1])
        new_version = (
            current_version
            and current_version not in previous_versions
            and (previous_id == page.site_id or adopting_creation)
        )
        if (
            page._submitted
            and page._submitted[0] == page.site_id
            and new_version
            and (page._drafts.get(page.site_id, "") == page._submitted[1])
        ):
            page._drafts[page.site_id] = ""
            page.draft_changed.emit(page.site_id, "")
            page._submitted = None
        self._populate_details()
        self._populate_versions(previous_id, previous_version, selected_version, current_version)

    def _versions(self) -> list[dict]:
        page = self.page
        values = page._site.get("versions", []) if page._site else []
        if not isinstance(values, list):
            return []
        return [dict(value) for value in values[:200] if isinstance(value, dict) and value.get("id")]

    def _selected_version(self) -> dict | None:
        page = self.page
        selected = page.selected_version_id()
        return next((value for value in page._versions() if _value(value.get("id"), 64) == selected), None)

    def _version_changed(self, *_: int) -> None:
        page = self.page
        page._reset_preview()
        page._show_checks()
        page._sync_controls()

    def _history_selected(self, item: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        page = self.page
        if item is None:
            return
        index = page.version_picker.findData(item.data(Qt.ItemDataRole.UserRole))
        if index >= 0:
            page.version_picker.setCurrentIndex(index)

    def set_draft(self, site_id: str, text: str) -> None:
        page = self.page
        identifier = _value(site_id, 64)
        page._drafts[identifier] = text if isinstance(text, str) else ""
        if identifier == page.site_id:
            page._loading = True
            page.prompt.setPlainText(page._drafts[identifier])
            page._loading = False

    def _remember_draft(self) -> None:
        page = self.page
        if not hasattr(page, "prompt"):
            return
        page._drafts[page.site_id] = page.prompt.toPlainText()

    def _draft_edited(self) -> None:
        page = self.page
        if page._loading:
            return
        page._remember_draft()
        page.draft_changed.emit(page.site_id, page.prompt.toPlainText())

    def _populate_details(self) -> None:
        page = self.page
        page._loading = True
        page.prompt.setPlainText(page._drafts.get(page.site_id, ""))
        page._loading = False
        page.name.setVisible(page._site is None)
        title = _value(page._site.get("title"), 100) if page._site else "Create a site"
        page.site_title.setText(" ".join(title.splitlines()))
        page.site_title.setToolTip(_tooltip(title))
        page.description.setText(
            _value(page._site.get("description"), 240)
            if page._site
            else "Describe a website or a small interactive page. Build, preview and revise it here."
        )
        page.description.setToolTip(_tooltip(page.description.text()))
        page.prompt.setPlaceholderText(
            "Describe what you want to change…" if page._site else "Describe the site you want to build…"
        )
        page.submit_button.setText("Apply changes" if page._site else "Create site")

    def _populate_versions(
        self, previous_id: str, previous_version: str, selected_version: str, current_version: str
    ) -> None:
        page = self.page
        page.version_picker.blockSignals(True)
        page.version_picker.clear()
        page.versions_list.blockSignals(True)
        page.versions_list.clear()
        versions = page._versions()
        for number, version in reversed(list(enumerate(versions, 1))):
            identifier = _value(version.get("id"), 64)
            date = _local_date(version.get("created_at"))
            current = identifier == current_version
            title = f"Version {number}" + (" · Current" if current else "")
            page.version_picker.addItem(title, identifier)
            checks = "Checks passed" if version.get("checks_passed") is True else "Not verified"
            item = QListWidgetItem(title + "\n" + (date + " · " if date else "") + checks)
            item.setData(Qt.ItemDataRole.UserRole, identifier)
            item.setSizeHint(QSize(150, 62))
            item.setToolTip(_tooltip(_value(version.get("summary") or version.get("prompt"), 500)))
            page.versions_list.addItem(item)
        if not versions:
            page.version_picker.addItem("No checked versions", "")
        wanted = (
            current_version
            if previous_id != page.site_id or current_version != previous_version
            else selected_version
        )
        index = page.version_picker.findData(wanted or current_version)
        page.version_picker.setCurrentIndex(max(0, index))
        page.version_picker.blockSignals(False)
        page.versions_list.blockSignals(False)
        page.version_controls.setVisible(True)
        page.version_actions.setVisible(bool(versions))
        page.problem.hide()
        if previous_id != page.site_id or selected_version != page.selected_version_id():
            page._reset_preview()
        page._render_gallery()
        page._show_site_state()
        page._show_checks()
        page._sync_controls()
