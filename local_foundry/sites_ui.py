"""Sites workspace controls. Generated code is previewed in a separate browser."""
from __future__ import annotations

from pathlib import Path
from html import escape
import ipaddress
import json
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSplitter, QTabWidget,
    QVBoxLayout, QWidget,
)


def _label(text: str, name: str = '') -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    if name:
        widget.setObjectName(name)
    return widget


def _button(text: str, callback, name: str = 'secondaryCompact') -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setMinimumHeight(32)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(callback)
    return widget


def _value(value: object, limit: int = 4000) -> str:
    return str(value or '').replace('\x00', '')[:limit]


def _tooltip(value: str) -> str:
    return '<qt>' + escape(value).replace('\n', '<br>') + '</qt>'


class SitesPage(QWidget):
    """Selection and draft UI only; the owning window performs every operation."""

    create_requested = Signal(str, str)
    revise_requested = Signal(str, str)
    open_requested = Signal(str)
    preview_requested = Signal(str, str)
    export_requested = Signal(str, str)
    restore_requested = Signal(str, str)
    stop_requested = Signal()
    draft_changed = Signal(str, str)
    viewport_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('sitesPage')
        self._site: dict | None = None
        self._sites: list[dict] = []
        self._drafts: dict[str, str] = {}
        self._busy = False
        self._loading = False
        self._pending_site = ''
        self._submitted: tuple[str, str] | None = None
        self._preview_url = ''
        self._preview_width = 1280
        self._image_width: int | None = None
        self._pixmap: QPixmap | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        outer.addWidget(self.splitter, 1)

        gallery_panel = QWidget()
        gallery_panel.setMinimumWidth(150)
        gallery_panel.setMaximumWidth(240)
        gallery = QVBoxLayout(gallery_panel)
        gallery.setContentsMargins(0, 0, 10, 0)
        gallery.setSpacing(8)
        self.new_button = _button('New site', self.new_site, 'primary')
        gallery.addWidget(self.new_button)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search sites…')
        self.search.setAccessibleName('Search saved sites')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._render_gallery)
        gallery.addWidget(self.search)
        self.gallery_empty = _label('Your saved sites will appear here.', 'muted')
        gallery.addWidget(self.gallery_empty)
        self.gallery = QListWidget()
        self.gallery.setObjectName('conversationHistory')
        self.gallery.setAccessibleName('Saved sites')
        self.gallery.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gallery.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.gallery.currentItemChanged.connect(self._open_selected)
        gallery.addWidget(self.gallery, 1)
        gallery.addWidget(_label('Saved on this laptop. Export when you are ready to share.', 'muted'))
        self.splitter.addWidget(gallery_panel)

        details = QWidget()
        details.setMinimumWidth(320)
        detail = QVBoxLayout(details)
        detail.setContentsMargins(4, 0, 0, 0)
        detail.setSpacing(8)
        heading = QHBoxLayout()
        self.site_title = _label('Create a site', 'title')
        self.site_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        heading.addWidget(self.site_title, 1)
        self.state = _label('Local draft', 'badge')
        heading.addWidget(self.state)
        detail.addLayout(heading)
        self.description = _label('Describe a website or a small interactive page. Build, preview and revise it here.', 'muted')
        detail.addWidget(self.description)

        self.version_controls = QWidget()
        version_row = QHBoxLayout(self.version_controls)
        version_row.setContentsMargins(0, 0, 0, 0)
        version_row.setSpacing(6)
        self.version_picker = QComboBox()
        self.version_picker.setAccessibleName('Saved site version')
        self.version_picker.setMinimumContentsLength(11)
        self.version_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.version_picker.currentIndexChanged.connect(self._version_changed)
        version_row.addWidget(self.version_picker, 1)
        self.desktop_button = _button('Desktop', lambda: self._choose_viewport(1280), 'modeButton')
        self.phone_button = _button('Phone', lambda: self._choose_viewport(390), 'modeButton')
        for control in (self.desktop_button, self.phone_button):
            control.setCheckable(True)
            version_row.addWidget(control)
        self.desktop_button.setChecked(True)
        detail.addWidget(self.version_controls)

        self.version_actions = QWidget()
        action_row = QHBoxLayout(self.version_actions)
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(6)
        self.preview_button = _button('Open preview', self._request_preview)
        self.preview_button.setToolTip('Open this saved version in the separate local browser preview.')
        self.export_button = _button('Export ZIP', self._request_export)
        self.export_button.setToolTip('Export the website files; private project notes are excluded.')
        self.restore_button = _button('Restore version', self._request_restore)
        self.restore_button.setToolTip('Make this saved version current. Every saved version is retained.')
        for control in (self.preview_button, self.export_button, self.restore_button):
            action_row.addWidget(control)
        action_row.addStretch()
        detail.addWidget(self.version_actions)

        self.tabs = QTabWidget()
        preview_panel = QFrame()
        preview_panel.setObjectName('setupCard')
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(10, 10, 10, 10)
        preview_layout.setSpacing(6)
        self.preview_caption = _label('Local preview · no public link yet', 'muted')
        preview_layout.addWidget(self.preview_caption)
        self.preview_scroll = QScrollArea()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.preview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preview_scroll.viewport().installEventFilter(self)
        self.preview_image = _label('Your saved site preview will appear here.\n\nDescribe what you want below to begin.', 'muted')
        self.preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_image.setMinimumHeight(150)
        self.preview_image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.preview_scroll.setWidget(self.preview_image)
        preview_layout.addWidget(self.preview_scroll, 1)
        self.tabs.addTab(preview_panel, 'Preview')
        self.versions_list = QListWidget()
        self.versions_list.setAccessibleName('Site version history')
        self.versions_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.versions_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.versions_list.currentItemChanged.connect(self._history_selected)
        self.tabs.addTab(self.versions_list, 'Versions')
        self.checks = QPlainTextEdit()
        self.checks.setAccessibleName('Website checks')
        self.checks.setReadOnly(True)
        self.checks.document().setMaximumBlockCount(500)
        self.checks.setPlaceholderText('Validation results appear here after a build.')
        self.tabs.addTab(self.checks, 'Checks')
        self.activity = QPlainTextEdit()
        self.activity.setAccessibleName('Site build activity')
        self.activity.setReadOnly(True)
        self.activity.document().setMaximumBlockCount(500)
        self.activity.setPlaceholderText('Actual build steps and check results appear here.')
        self.tabs.addTab(self.activity, 'Activity')
        detail.addWidget(self.tabs, 1)

        self.problem = _label('', 'problem')
        self.problem.hide()
        detail.addWidget(self.problem)
        request_card = QFrame()
        request_card.setObjectName('composerCard')
        request = QVBoxLayout(request_card)
        request.setContentsMargins(10, 8, 10, 8)
        request.setSpacing(6)
        self.name = QLineEdit()
        self.name.setAccessibleName('New site name')
        self.name.setPlaceholderText('Site name (optional)')
        self.name.setMaxLength(80)
        request.addWidget(self.name)
        self.prompt = QPlainTextEdit()
        self.prompt.setAccessibleName('Site request')
        self.prompt.setPlaceholderText('Describe the site you want to build…')
        self.prompt.setMinimumHeight(54)
        self.prompt.setMaximumHeight(90)
        self.prompt.textChanged.connect(self._draft_edited)
        request.addWidget(self.prompt)
        submit_row = QHBoxLayout()
        self.local_note = _label('Local website files · public hosting is separate', 'muted')
        submit_row.addWidget(self.local_note, 1)
        self.stop_button = _button('Stop', self.stop_requested.emit, 'stop')
        self.stop_button.hide()
        submit_row.addWidget(self.stop_button)
        self.submit_button = _button('Create site', self._submit, 'primary')
        submit_row.addWidget(self.submit_button)
        request.addLayout(submit_row)
        detail.addWidget(request_card)
        self.splitter.addWidget(details)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([180, 700])
        self.set_site(None)

    @property
    def site_id(self) -> str:
        return _value(self._site.get('id'), 64) if self._site else ''

    @property
    def viewport_width(self) -> int:
        return self._preview_width

    def selected_version_id(self) -> str:
        return _value(self.version_picker.currentData(), 64)

    def set_sites(self, values: list[dict]) -> None:
        self._sites = [dict(value) for value in values[:200] if isinstance(value, dict) and value.get('id')]
        self._render_gallery()

    def _render_gallery(self, *_):
        query = self.search.text().strip().casefold()
        self.gallery.blockSignals(True)
        self.gallery.clear()
        for site in self._sites:
            title = _value(site.get('title'), 100) or 'Untitled site'
            description = _value(site.get('description'), 1000)
            if query and query not in (title + ' ' + description).casefold():
                continue
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, _value(site['id'], 64))
            item.setToolTip(_tooltip(title))
            item.setSizeHint(QSize(150, 38))
            self.gallery.addItem(item)
            if item.data(Qt.ItemDataRole.UserRole) == self.site_id:
                self.gallery.setCurrentItem(item)
        self.gallery.blockSignals(False)
        self.gallery_empty.setText('No matching sites.' if query else 'Your saved sites will appear here.')
        self.gallery_empty.setVisible(self.gallery.count() == 0)

    def _open_selected(self, item, _previous):
        if item is None or self._busy:
            return
        identifier = _value(item.data(Qt.ItemDataRole.UserRole), 64)
        if identifier == self.site_id:
            return
        self._remember_draft()
        self._pending_site = identifier
        self._sync_controls()
        self.open_requested.emit(identifier)

    def new_site(self) -> None:
        if self._busy:
            return
        self.set_site(None)
        self.gallery.blockSignals(True)
        self.gallery.setCurrentRow(-1)
        self.gallery.blockSignals(False)
        self.prompt.setFocus()

    def set_site(self, site: dict | None) -> None:
        previous_id = self.site_id
        previous_version = _value(self._site.get('current_version_id'), 64) if self._site else ''
        previous_versions = {_value(value.get('id'), 64) for value in self._versions()}
        selected_version = self.selected_version_id()
        self._remember_draft()
        self._site = dict(site) if isinstance(site, dict) else None
        self._pending_site = ''
        current_version = _value(self._site.get('current_version_id'), 64) if self._site else ''
        adopting_creation = bool(self._submitted and self._submitted[0] == '' and not previous_id and self.site_id)
        if adopting_creation:
            assert self._submitted is not None
            self._drafts.setdefault(self.site_id, self._drafts.get('', ''))
            self.draft_changed.emit(self.site_id, self._drafts[self.site_id])
            self._drafts[''] = ''
            self.draft_changed.emit('', '')
            self.name.clear()
            self._submitted = (self.site_id, self._submitted[1])
        new_version = (current_version and current_version not in previous_versions
                       and (previous_id == self.site_id or adopting_creation))
        if (self._submitted and self._submitted[0] == self.site_id and new_version
                and self._drafts.get(self.site_id, '') == self._submitted[1]):
            self._drafts[self.site_id] = ''
            self.draft_changed.emit(self.site_id, '')
            self._submitted = None
        self._loading = True
        self.prompt.setPlainText(self._drafts.get(self.site_id, ''))
        self._loading = False
        self.name.setVisible(self._site is None)
        self.site_title.setText(_value(self._site.get('title'), 100) if self._site else 'Create a site')
        self.description.setText(_value(self._site.get('description'), 240) if self._site else
                                 'Describe a website or a small interactive page. Build, preview and revise it here.')
        self.prompt.setPlaceholderText('Describe what you want to change…' if self._site else
                                       'Describe the site you want to build…')
        self.submit_button.setText('Apply changes' if self._site else 'Create site')
        self.version_picker.blockSignals(True)
        self.version_picker.clear()
        self.versions_list.blockSignals(True)
        self.versions_list.clear()
        versions = self._versions()
        for number, version in reversed(list(enumerate(versions, 1))):
            identifier = _value(version.get('id'), 64)
            date = _value(version.get('created_at'), 16).replace('T', ' ')
            current = identifier == current_version
            title = f'Version {number}' + (' · Current' if current else '')
            self.version_picker.addItem(title, identifier)
            checks = 'Checks passed' if version.get('checks_passed') is True else 'Not verified'
            item = QListWidgetItem(title + '\n' + (date + ' · ' if date else '') + checks)
            item.setData(Qt.ItemDataRole.UserRole, identifier)
            item.setSizeHint(QSize(150, 62))
            item.setToolTip(_tooltip(_value(version.get('summary') or version.get('prompt'), 500)))
            self.versions_list.addItem(item)
        if not versions:
            self.version_picker.addItem('No checked versions', '')
        wanted = current_version if previous_id != self.site_id or current_version != previous_version else selected_version
        index = self.version_picker.findData(wanted or current_version)
        self.version_picker.setCurrentIndex(max(0, index))
        self.version_picker.blockSignals(False)
        self.versions_list.blockSignals(False)
        self.version_controls.setVisible(bool(versions))
        self.version_actions.setVisible(bool(versions))
        self.problem.hide()
        if previous_id != self.site_id or selected_version != self.selected_version_id():
            self._reset_preview()
        self._render_gallery()
        self._show_site_state()
        self._show_checks()
        self._sync_controls()

    def _versions(self) -> list[dict]:
        values = self._site.get('versions', []) if self._site else []
        if not isinstance(values, list):
            return []
        return [dict(value) for value in values[:200] if isinstance(value, dict) and value.get('id')]

    def _selected_version(self) -> dict | None:
        selected = self.selected_version_id()
        return next((value for value in self._versions() if _value(value.get('id'), 64) == selected), None)

    def _version_changed(self, *_):
        self._reset_preview()
        self._show_checks()
        self._sync_controls()

    def _show_checks(self) -> None:
        sections: list[str] = []
        attempt = self._site.get('last_attempt') if self._site else None
        if isinstance(attempt, dict):
            status = {'building': 'in progress', 'ready': 'completed', 'failed': 'failed',
                      'stopped': 'stopped'}.get(_value(attempt.get('status'), 40), 'not completed')
            text = 'Latest build · ' + status + '\n' + self._check_details(attempt.get('checks'))
            if attempt.get('error'):
                text += '\n' + _value(attempt['error'], 2000)
            sections.append(text)
        version = self._selected_version()
        if version:
            sections.append(self.version_picker.currentText() + '\n' + self._check_details(version.get('checks')))
        self.checks.setPlainText('\n\n'.join(sections) or 'No completed website checks yet.')

    @staticmethod
    def _check_details(report: object) -> str:
        if not isinstance(report, dict):
            return 'No saved check details yet.'
        lines = ['Checks passed.' if report.get('passed') is True else 'Checks have not all passed.']
        labels = {'static': 'Local files and links', 'js_policy': 'Local code rules',
                  'js_syntax': 'JavaScript syntax', 'js_types': 'JavaScript types',
                  'html_lint': 'HTML structure', 'css_lint': 'CSS styles',
                  'browser': 'Desktop browser', 'browser_phone': 'Phone layout'}
        checks = report.get('checks')
        if isinstance(checks, dict):
            for name, passed in list(checks.items())[:12]:
                title = labels.get(name, _value(name, 60).replace('_', ' ').capitalize())
                lines.append(title + ': ' + ('Passed' if passed is True else 'Not passed'))
        errors = report.get('errors')
        if isinstance(errors, list):
            lines.extend(_value(error, 1200) for error in errors[:8])
        return '\n'.join(lines)

    def _history_selected(self, item, _previous):
        if item is None:
            return
        index = self.version_picker.findData(item.data(Qt.ItemDataRole.UserRole))
        if index >= 0:
            self.version_picker.setCurrentIndex(index)

    def set_draft(self, site_id: str, text: str) -> None:
        identifier = _value(site_id, 64)
        # A draft may exceed the submission limit; preserve it until the user edits it.
        self._drafts[identifier] = text if isinstance(text, str) else ''
        if identifier == self.site_id:
            self._loading = True
            self.prompt.setPlainText(self._drafts[identifier])
            self._loading = False

    def _remember_draft(self) -> None:
        if not hasattr(self, 'prompt'):
            return
        self._drafts[self.site_id] = self.prompt.toPlainText()

    def _draft_edited(self) -> None:
        if self._loading:
            return
        self._remember_draft()
        self.draft_changed.emit(self.site_id, self.prompt.toPlainText())

    def _submit(self) -> None:
        if self._busy or self._pending_site:
            return
        prompt = self.prompt.toPlainText().strip()
        if not prompt:
            self.show_error('Describe the site or the change you want first.')
            self.prompt.setFocus()
            return
        if len(prompt) > 8000:
            self.show_error('Keep this request under 8,000 characters. Your draft is still here.')
            return
        self.problem.hide()
        self._submitted = (self.site_id, self.prompt.toPlainText())
        if self.site_id:
            self.revise_requested.emit(self.site_id, prompt)
        else:
            title = self.name.text().strip() or prompt.splitlines()[0][:64]
            self.create_requested.emit(title, prompt)

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self.stop_button.setVisible(self._busy)
        self.stop_button.setEnabled(self._busy)
        if not self._busy:
            self._show_site_state()
        self._sync_controls()

    def _sync_controls(self) -> None:
        ready = not self._busy and not self._pending_site
        version = self._selected_version()
        checked = bool(version and version.get('checks_passed') is True)
        self.new_button.setEnabled(not self._busy)
        self.gallery.setEnabled(not self._busy)
        self.search.setEnabled(not self._busy)
        self.submit_button.setEnabled(ready)
        self.name.setEnabled(ready)
        self.version_picker.setEnabled(ready and bool(self._versions()))
        self.versions_list.setEnabled(ready)
        self.preview_button.setEnabled(ready and checked)
        self.export_button.setEnabled(ready and checked)
        current = _value(self._site.get('current_version_id'), 64) if self._site else ''
        self.restore_button.setEnabled(ready and checked and self.selected_version_id() != current)
        self.desktop_button.setEnabled(ready and checked)
        self.phone_button.setEnabled(ready and checked)

    def _show_site_state(self) -> None:
        status = _value(self._site.get('status'), 40) if self._site else 'draft'
        labels = {'ready': 'Checked local version', 'checked': 'Checked local version',
                  'building': 'Building…', 'working': 'Building…', 'failed': 'Last build failed',
                  'stopped': 'Build stopped', 'finished': 'Build finished'}
        self.state.setText(labels.get(status, 'Local draft'))

    def show_event(self, event: dict) -> None:
        if not isinstance(event, dict):
            return
        identifier = _value(event.get('site_id'), 64)
        if identifier and identifier != self.site_id:
            return
        kind = _value(event.get('kind'), 40)
        text = _value(event.get('text'), 2000)
        if kind == 'site_status':
            return
        if kind == 'spec':
            try:
                plan = json.loads(text)
                text = 'Plan: ' + _value(plan.get('summary'), 600)
            except (ValueError, TypeError, AttributeError):
                text = 'Website plan prepared.'
        elif kind == 'tests':
            try:
                result = json.loads(text)
                text = 'Website checks passed.' if result.get('passed') is True else 'Some website checks need repairs.'
            except (ValueError, TypeError, AttributeError):
                text = 'Website checks completed. Details are retained with the project.'
        elif kind == 'preview':
            text = 'Local browser preview is ready.'
        if kind == 'state':
            state = _value(getattr(event.get('state'), 'value', event.get('state')), 40)
            labels = {'working': 'Building…', 'waiting': 'Needs attention', 'finished': 'Build finished',
                      'failed': 'Build failed', 'stopped': 'Build stopped', 'idle': 'Local draft'}
            self.state.setText(labels.get(state, 'Local draft'))
        if text:
            self.activity.appendPlainText(('Saved a project file' if kind == 'file' else text))

    def show_error(self, message: str) -> None:
        self.problem.setText(_value(message, 1200) or 'This action could not be completed. Your draft is safe.')
        self.problem.show()
        self._pending_site = ''
        self._render_gallery()
        self._sync_controls()

    def submission_failed(self, message: str) -> None:
        self._submitted = None
        self.show_error(message)

    def _request_preview(self) -> None:
        if self.preview_button.isEnabled():
            self.preview_requested.emit(self.site_id, self.selected_version_id())

    def _request_export(self) -> None:
        if self.export_button.isEnabled():
            self.export_requested.emit(self.site_id, self.selected_version_id())

    def _request_restore(self) -> None:
        if self.restore_button.isEnabled():
            self.restore_requested.emit(self.site_id, self.selected_version_id())

    def _choose_viewport(self, width: int) -> None:
        if width not in (390, 1280) or self._busy:
            return
        self._preview_width = width
        self.desktop_button.setChecked(width == 1280)
        self.phone_button.setChecked(width == 390)
        self._render_image()
        self.viewport_changed.emit(width)

    def _reset_preview(self) -> None:
        self._preview_url = ''
        self._pixmap = None
        self._image_width = None
        self.preview_image.clear()
        self.preview_image.setMinimumHeight(150)
        self.preview_image.setMaximumHeight(16777215)
        self.preview_image.setText('Open a saved version to preview it.' if self._versions() else
                                   'Your saved site preview will appear here.\n\nDescribe what you want below to begin.')
        self.preview_caption.setText('Local preview · no public link yet')

    def set_preview(self, url: str) -> None:
        if not url:
            self._preview_url = ''
            return
        try:
            parsed = urlsplit(url)
            valid = (parsed.scheme == 'http' and parsed.hostname is not None
                     and ipaddress.ip_address(parsed.hostname).is_loopback and parsed.port is not None
                     and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment)
        except ValueError:
            valid = False
        if not valid:
            self.show_error('Only the local site preview can be opened here.')
            return
        self._preview_url = url
        self.preview_caption.setText('Local browser preview ready · not published')

    def set_preview_image(self, path: str | Path, viewport_width: int | None = None) -> None:
        try:
            source = Path(path)
            if (not source.is_file() or source.is_symlink() or source.stat().st_size > 10 * 1024 * 1024):
                raise ValueError('Preview image unavailable')
            reader = QImageReader(str(source))
            size = reader.size()
            if size.width() <= 0 or size.height() <= 0 or size.width() * size.height() > 16_000_000:
                raise ValueError('Preview image exceeded the display limit')
            pixmap = QPixmap.fromImage(reader.read())
            if pixmap.isNull():
                raise ValueError('Preview image unavailable')
        except (OSError, ValueError):
            self.show_error('The preview image could not be loaded. You can still open the saved local preview.')
            return
        self._pixmap = pixmap
        self._image_width = viewport_width if viewport_width in (390, 1280) else 1280
        self._render_image()

    def show_preview_unavailable(self, message: str) -> None:
        if self._pixmap is None or self._image_width != self._preview_width:
            self._pixmap = None
            self._image_width = None
            self.preview_image.clear()
            self.preview_image.setMinimumHeight(150)
            self.preview_image.setMaximumHeight(16777215)
            self.preview_image.setText('No saved screenshot for this size. Use Open preview to view the site.')
        self.preview_caption.setText(_value(message, 300) or 'Screenshot unavailable · local preview is still available')
        self._sync_controls()

    def _render_image(self) -> None:
        if self._pixmap is None:
            return
        if self._image_width != self._preview_width:
            self.preview_image.clear()
            self.preview_image.setText('Preparing phone preview…' if self._preview_width == 390 else 'Preparing desktop preview…')
            self.preview_image.setMinimumHeight(150)
            self.preview_image.setMaximumHeight(16777215)
            return
        width = max(1, self.preview_scroll.viewport().width() - 12)
        if self._preview_width == 390:
            width = min(width, 390)
        scaled = self._pixmap.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        self.preview_image.setPixmap(scaled)
        self.preview_image.setFixedHeight(max(150, scaled.height()))
        self.preview_caption.setText(('Phone preview · 390 px' if self._preview_width == 390 else
                                      'Desktop preview · 1280 px') + ' · not published')

    def eventFilter(self, watched, event):
        if watched is self.preview_scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._render_image()
        return super().eventFilter(watched, event)
