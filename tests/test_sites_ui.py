"""Native Sites controls: explicit actions, durable-draft hooks and truthful previews."""
from copy import deepcopy

import pytest
from PySide6.QtGui import QColor, QImage

from local_foundry.sites_ui import SitesPage
from local_foundry.theme import load_fonts, stylesheet


def site(identifier='site-a', current='v1', versions=None, status='ready'):
    return {'id': identifier, 'title': 'Bakery', 'description': 'A local bakery website',
            'status': status, 'current_version_id': current,
            'versions': versions if versions is not None else [
                {'id': 'v1', 'created_at': '2026-12-05T10:00:00', 'checks_passed': True, 'summary': 'First version'}]}


@pytest.fixture
def page(qtbot):
    load_fonts()
    widget = SitesPage()
    widget.setStyleSheet(stylesheet('dark'))
    widget.resize(780, 700)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(30)
    return widget


def test_project_selection_and_new_site_keep_separate_unsent_drafts(page):
    opened, revisions = [], []
    page.open_requested.connect(opened.append)
    page.revise_requested.connect(lambda *args: revisions.append(args))
    a, b = site(), site('site-b')
    page.set_sites([a, b])
    page.set_site(a)
    page.prompt.setPlainText('Add our opening hours')
    page.gallery.setCurrentRow(1)
    assert opened == ['site-b'] and not revisions
    assert not page.submit_button.isEnabled()  # No editing the wrong loaded project.
    page.set_site(b)
    page.prompt.setPlainText('Change the heading')
    page.set_site(a)
    assert page.prompt.toPlainText() == 'Add our opening hours'
    page.new_site()
    page.prompt.setPlainText('Create a reading tracker')
    page.set_site(b)
    assert page.prompt.toPlainText() == 'Change the heading'
    page.new_site()
    assert page.prompt.toPlainText() == 'Create a reading tracker'
    assert not revisions


def test_create_is_explicit_and_accepted_build_clears_only_its_unchanged_draft(page):
    created, drafts = [], []
    page.create_requested.connect(lambda *args: created.append(args))
    page.draft_changed.connect(lambda *args: drafts.append(args))
    page.submit_button.click()
    assert not created and page.problem.isVisible()
    page.name.setText('Bakery')
    page.prompt.setPlainText('Build a bakery site with opening hours.')
    page.submit_button.click()
    assert created == [('Bakery', 'Build a bakery site with opening hours.')]
    assert page.prompt.toPlainText() == created[0][1]
    page.set_site(site(current='', versions=[], status='draft'))
    assert page.prompt.toPlainText() == created[0][1]
    assert ('site-a', created[0][1]) in drafts and ('', '') in drafts
    page.set_busy(True)
    assert not page.new_button.isEnabled() and not page.gallery.isEnabled()
    assert page.stop_button.isVisible()
    page.set_site(site())
    page.set_busy(False)
    assert page.prompt.toPlainText() == ''
    page.new_site()
    assert page.prompt.toPlainText() == '' and page.name.text() == ''


def test_later_user_draft_survives_build_completion_and_failed_requests(page):
    original = site()
    page.set_site(original)
    drafts = []
    page.draft_changed.connect(lambda *args: drafts.append(args))
    page.prompt.setPlainText('Add a contact section')
    page.submit_button.click()
    page.set_busy(True)
    page.prompt.setPlainText('A new unsent request while the build runs')
    completed = deepcopy(original)
    completed['current_version_id'] = 'v2'
    completed['versions'].append({'id': 'v2', 'checks_passed': True, 'created_at': '2026-12-05T10:01:00'})
    page.set_site(completed)
    page.set_busy(False)
    assert page.prompt.toPlainText() == 'A new unsent request while the build runs'
    assert drafts[-1] == ('site-a', 'A new unsent request while the build runs')
    page.show_error('The model could not complete this change.')
    assert page.prompt.toPlainText() == drafts[-1][1]
    assert page.preview_button.isEnabled()  # The previous checked version is still usable.


def test_version_actions_are_explicit_and_unverified_versions_do_not_open(page):
    record = site(current='v2', versions=[
        {'id': 'v1', 'checks_passed': True}, {'id': 'v2', 'checks_passed': True},
        {'id': 'draft', 'checks_passed': False}])
    restored, exported, previews = [], [], []
    page.restore_requested.connect(lambda *args: restored.append(args))
    page.export_requested.connect(lambda *args: exported.append(args))
    page.preview_requested.connect(lambda *args: previews.append(args))
    page.set_site(record)
    assert page.selected_version_id() == 'v2' and not page.restore_button.isEnabled()
    page.version_picker.setCurrentIndex(page.version_picker.findData('v1'))
    assert not restored and not exported and not previews
    page.restore_button.click()
    page.export_button.click()
    page.preview_button.click()
    assert restored == exported == previews == [('site-a', 'v1')]
    page.version_picker.setCurrentIndex(page.version_picker.findData('draft'))
    assert not any(control.isEnabled() for control in
                   (page.restore_button, page.export_button, page.preview_button))
    page.version_picker.setCurrentIndex(page.version_picker.findData('v1'))
    page.set_busy(True)
    assert not page.restore_button.isEnabled() and not page.export_button.isEnabled()


def test_restoring_existing_version_does_not_discard_a_failed_request(page):
    record = site(current='v2', versions=[{'id': 'v1', 'checks_passed': True},
                                        {'id': 'v2', 'checks_passed': True}])
    page.set_site(record)
    page.prompt.setPlainText('A change that could not finish')
    page.submit_button.click()
    page.show_error('The change did not finish.')
    restored = deepcopy(record)
    restored['current_version_id'] = 'v1'
    page.set_site(restored)
    assert page.prompt.toPlainText() == 'A change that could not finish'


def test_preview_does_not_label_a_scaled_desktop_capture_as_phone(page, tmp_path):
    page.set_site(site())
    image = QImage(640, 480, QImage.Format.Format_RGB32)
    image.fill(QColor('#126b62'))
    capture = tmp_path/'preview.png'
    assert image.save(str(capture))
    page.set_preview_image(capture, 1280)
    assert 'Desktop preview' in page.preview_caption.text()
    requested = []
    page.viewport_changed.connect(requested.append)
    page.phone_button.click()
    assert requested == [390]
    assert page.preview_image.pixmap().isNull()
    assert 'Preparing phone preview' in page.preview_image.text()
    page.show_preview_unavailable('This version has no saved phone screenshot.')
    assert page.preview_caption.text() == 'This version has no saved phone screenshot.'
    assert page.preview_image.pixmap().isNull()
    assert 'Preparing' not in page.preview_image.text()
    assert page.preview_button.isEnabled()
    page.set_preview_image(capture, 390)
    assert 'Phone preview' in page.preview_caption.text()
    assert not page.preview_image.pixmap().isNull()
    page.set_preview('https://example.com/')
    assert page.problem.isVisible() and page._preview_url == ''
    page.set_preview('http://127.0.0.1:18780/')
    assert page._preview_url == 'http://127.0.0.1:18780/'
    assert 'not published' in page.preview_caption.text()


def test_project_metadata_is_inert_in_labels_and_tooltips(page):
    record = site()
    record['title'] = '<img src="file:///private.png">'
    record['description'] = '<script>not executable</script>'
    record['versions'][0]['summary'] = '<img src="https://example.com/private">'
    page.set_sites([record])
    page.set_site(record)
    assert page.site_title.text() == record['title']
    assert page.description.text() == record['description']
    assert '<img' not in page.gallery.item(0).toolTip()
    assert '&lt;img' in page.gallery.item(0).toolTip()
    assert '<img' not in page.versions_list.item(0).toolTip()


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_narrow_workspace_keeps_actions_accessible_without_wide_chrome(page, qtbot, theme):
    page.setStyleSheet(stylesheet(theme))
    page.resize(552, 620)
    page.set_site(site())
    qtbot.wait(50)
    assert page.width() <= 552
    for control in (page.version_picker, page.preview_button, page.export_button, page.submit_button):
        origin = control.mapTo(page, control.rect().topLeft())
        assert origin.x() >= 0 and origin.x()+control.width() <= page.width()
        assert origin.y() >= 0 and origin.y()+control.height() <= page.height()
    page.set_draft('site-a', 'An unsent change')
    page.show_event({'kind': 'state', 'state': 'working', 'text': 'Checking the generated files'})
    assert page.state.text() == 'Building…' and 'Checking the generated files' in page.activity.toPlainText()
    page.show_event({'kind': 'file', 'text': 'C:/private/project/index.html'})
    assert 'C:/private' not in page.activity.toPlainText()
    page.show_event({'kind': 'state', 'state': 'failed', 'text': '<script>untrusted text</script>'})
    assert page.state.text() == 'Build failed'
    assert '<script>untrusted text</script>' in page.activity.toPlainText()
    assert page.prompt.toPlainText() == 'An unsent change'
