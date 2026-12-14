"""Native Sites controls: explicit actions, durable-draft hooks and truthful previews."""

from copy import deepcopy
from datetime import UTC, datetime

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QHBoxLayout, QWidget

from local_foundry import sites_ui
from local_foundry.sites_ui import SitesPage, _local_date
from local_foundry.theme import load_fonts, stylesheet


def site(identifier="site-a", current="v1", versions=None, status="ready"):
    return {
        "id": identifier,
        "title": "Bakery",
        "description": "A local bakery website",
        "status": status,
        "current_version_id": current,
        "versions": versions
        if versions is not None
        else [
            {
                "id": "v1",
                "created_at": "2026-12-05T10:00:00",
                "checks_passed": True,
                "summary": "First version",
            }
        ],
    }


@pytest.fixture
def page(qtbot):
    load_fonts()
    widget = SitesPage()
    widget.setStyleSheet(stylesheet("dark"))
    widget.resize(780, 700)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(30)
    return widget


def test_project_selection_and_new_site_keep_separate_unsent_drafts(page):
    opened, revisions = [], []
    page.open_requested.connect(opened.append)
    page.revise_requested.connect(lambda *args: revisions.append(args))
    a, b = site(), site("site-b")
    page.set_sites([a, b])
    page.set_site(a)
    page.prompt.setPlainText("Add our opening hours")
    page.gallery.setCurrentRow(1)
    assert opened == ["site-b"] and not revisions
    assert not page.submit_button.isEnabled()  # No editing the wrong loaded project.
    page.set_site(b)
    page.prompt.setPlainText("Change the heading")
    page.set_site(a)
    assert page.prompt.toPlainText() == "Add our opening hours"
    page.new_site()
    page.prompt.setPlainText("Create a reading tracker")
    page.set_site(b)
    assert page.prompt.toPlainText() == "Change the heading"
    page.new_site()
    assert page.prompt.toPlainText() == "Create a reading tracker"
    assert not revisions


def test_create_is_explicit_and_accepted_build_clears_only_its_unchanged_draft(page):
    created, drafts = [], []
    page.create_requested.connect(lambda *args: created.append(args))
    page.draft_changed.connect(lambda *args: drafts.append(args))
    page.submit_button.click()
    assert not created and page.problem.isVisible()
    page.name.setText("Bakery")
    page.prompt.setPlainText("Build a bakery site with opening hours.")
    page.submit_button.click()
    assert created == [("Bakery", "Build a bakery site with opening hours.")]
    assert page.prompt.toPlainText() == created[0][1]
    page.set_site(site(current="", versions=[], status="draft"))
    assert page.prompt.toPlainText() == created[0][1]
    assert ("site-a", created[0][1]) in drafts and ("", "") in drafts
    page.set_busy(True)
    assert not page.new_button.isEnabled() and not page.gallery.isEnabled()
    assert page.stop_button.isVisible()
    page.set_site(site())
    page.set_busy(False)
    assert page.prompt.toPlainText() == ""
    page.new_site()
    assert page.prompt.toPlainText() == "" and page.name.text() == ""


def test_later_user_draft_survives_build_completion_and_failed_requests(page):
    original = site()
    page.set_site(original)
    drafts = []
    page.draft_changed.connect(lambda *args: drafts.append(args))
    page.prompt.setPlainText("Add a contact section")
    page.submit_button.click()
    page.set_busy(True)
    page.prompt.setPlainText("A new unsent request while the build runs")
    completed = deepcopy(original)
    completed["current_version_id"] = "v2"
    completed["versions"].append({"id": "v2", "checks_passed": True, "created_at": "2026-12-05T10:01:00"})
    page.set_site(completed)
    page.set_busy(False)
    assert page.prompt.toPlainText() == "A new unsent request while the build runs"
    assert drafts[-1] == ("site-a", "A new unsent request while the build runs")
    page.show_error("The model could not complete this change.")
    assert page.prompt.toPlainText() == drafts[-1][1]
    assert page.preview_button.isEnabled()  # The previous checked version is still usable.


def test_version_actions_are_explicit_and_unverified_versions_do_not_open(page):
    record = site(
        current="v2",
        versions=[
            {"id": "v1", "checks_passed": True},
            {"id": "v2", "checks_passed": True},
            {"id": "draft", "checks_passed": False},
        ],
    )
    restored, exported, previews = [], [], []
    page.restore_requested.connect(lambda *args: restored.append(args))
    page.export_requested.connect(lambda *args: exported.append(args))
    page.preview_requested.connect(lambda *args: previews.append(args))
    page.set_site(record)
    assert page.selected_version_id() == "v2" and not page.restore_button.isEnabled()
    page.version_picker.setCurrentIndex(page.version_picker.findData("v1"))
    assert not restored and not exported and not previews
    page.restore_button.click()
    page.export_button.click()
    page.preview_button.click()
    assert restored == exported == previews == [("site-a", "v1")]
    page.version_picker.setCurrentIndex(page.version_picker.findData("draft"))
    assert not any(
        control.isEnabled() for control in (page.restore_button, page.export_button, page.preview_button)
    )
    page.version_picker.setCurrentIndex(page.version_picker.findData("v1"))
    page.set_busy(True)
    assert not page.restore_button.isEnabled() and not page.export_button.isEnabled()


def test_restoring_existing_version_does_not_discard_a_failed_request(page):
    record = site(
        current="v2", versions=[{"id": "v1", "checks_passed": True}, {"id": "v2", "checks_passed": True}]
    )
    page.set_site(record)
    page.prompt.setPlainText("A change that could not finish")
    page.submit_button.click()
    page.show_error("The change did not finish.")
    restored = deepcopy(record)
    restored["current_version_id"] = "v1"
    page.set_site(restored)
    assert page.prompt.toPlainText() == "A change that could not finish"


def test_preview_does_not_label_a_scaled_desktop_capture_as_phone(page, tmp_path):
    page.set_site(site())
    image = QImage(640, 480, QImage.Format.Format_RGB32)
    image.fill(QColor("#126b62"))
    capture = tmp_path / "preview.png"
    assert image.save(str(capture))
    page.set_preview_image(capture, 1280)
    assert "Desktop preview" in page.preview_caption.text()
    requested = []
    page.viewport_changed.connect(requested.append)
    page.phone_button.click()
    assert requested == [390]
    assert page.preview_image.pixmap().isNull()
    assert "Preparing phone preview" in page.preview_image.text()
    page.show_preview_unavailable("This version has no saved phone screenshot.")
    assert page.preview_caption.text() == "This version has no saved phone screenshot."
    assert page.preview_image.pixmap().isNull()
    assert "Preparing" not in page.preview_image.text()
    assert page.preview_button.isEnabled()
    page.set_preview_image(capture, 390)
    assert "Phone preview" in page.preview_caption.text()
    assert not page.preview_image.pixmap().isNull()
    page.set_preview("https://example.com/")
    assert page.problem.isVisible() and page._preview_url == ""
    page.set_preview("http://127.0.0.1:18780/")
    assert page._preview_url == "http://127.0.0.1:18780/"
    assert "not published" in page.preview_caption.text()


def test_project_metadata_is_inert_in_labels_and_tooltips(page):
    record = site()
    record["title"] = '<img src="file:///private.png">'
    record["description"] = "<script>not executable</script>"
    record["versions"][0]["summary"] = '<img src="https://example.com/private">'
    page.set_sites([record])
    page.set_site(record)
    assert page.site_title.text() == record["title"]
    assert page.description.text() == record["description"]
    assert "<img" not in page.gallery.item(0).toolTip()
    assert "&lt;img" in page.gallery.item(0).toolTip()
    assert "<img" not in page.versions_list.item(0).toolTip()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_narrow_workspace_keeps_actions_accessible_without_wide_chrome(page, qtbot, theme):
    page.setStyleSheet(stylesheet(theme))
    page.resize(552, 620)
    page.set_site(site())
    qtbot.wait(50)
    assert page.width() <= 552
    for control in (page.version_picker, page.preview_button, page.export_button, page.submit_button):
        origin = control.mapTo(page, control.rect().topLeft())
        assert origin.x() >= 0 and origin.x() + control.width() <= page.width()
        assert origin.y() >= 0 and origin.y() + control.height() <= page.height()
    page.set_draft("site-a", "An unsent change")
    page.show_event({"kind": "state", "state": "working", "text": "Checking the generated files"})
    assert page.state.text() == "Building…" and "Checking the generated files" in page.activity.toPlainText()
    page.show_event({"kind": "file", "text": "C:/private/project/index.html"})
    assert "C:/private" not in page.activity.toPlainText()
    page.show_event({"kind": "state", "state": "failed", "text": "<script>untrusted text</script>"})
    assert page.state.text() == "Build failed"
    assert "<script>untrusted text</script>" in page.activity.toPlainText()
    assert page.prompt.toPlainText() == "An unsent change"


def test_contextual_gallery_moves_without_losing_drafts(page, qtbot):
    page.set_sites([site()])
    page.set_draft("", "My separate new site draft")
    host = QWidget()
    layout = QHBoxLayout(host)
    gallery = page.detach_gallery()
    layout.addWidget(gallery)
    layout.addWidget(page, 1)
    qtbot.addWidget(host)
    host.resize(840, 660)
    host.show()
    qtbot.wait(30)
    assert gallery is page.gallery_widget and page.splitter.count() == 1
    assert page.prompt.toPlainText() == "My separate new site draft"
    opened = []
    page.open_requested.connect(opened.append)
    page.gallery.setCurrentRow(0)
    assert opened == ["site-a"]
    page.set_site(site())
    page.new_site()
    assert page.prompt.toPlainText() == "My separate new site draft"
    # The fixture owns this page; the temporary shell must not destroy it first.
    page.setParent(None)
    gallery.setParent(page)


def test_readiness_prevents_generation_without_hiding_or_sending_drafts(page):
    created, retried, setup = [], [], []
    page.create_requested.connect(lambda *args: created.append(args))
    page.retry_connection_requested.connect(lambda: retried.append(True))
    page.setup_tools_requested.connect(lambda: setup.append(True))
    page.prompt.setPlainText("Keep all of this request")
    page.set_readiness(generation=False, tools=True, detail="<script>network details</script>")
    assert not page.submit_button.isEnabled() and page.prompt.isEnabled()
    assert page.retry_connection_button.isVisible() and not page.setup_tools_button.isVisible()
    assert "&lt;script" in page.readiness_label.toolTip()
    page._submit()
    page.retry_connection_button.click()
    assert retried == [True] and not created
    page.set_readiness(generation=True, tools=False)
    page.setup_tools_button.click()
    assert setup == [True] and not page.submit_button.isEnabled()
    page.set_readiness(generation=True, tools=True)
    assert page.submit_button.isEnabled() and page.prompt.toPlainText() == "Keep all of this request"
    assert not created  # Readiness recovery never automatically submits.


def test_recovery_is_explicit_and_keeps_last_good_version_and_later_draft(page):
    record = site(status="failed")
    record["last_attempt"] = {"status": "failed", "error": "Checks were interrupted."}
    page.set_site(record)
    page.prompt.setPlainText("A later unsent change")
    checks, recovered, previews = [], [], []
    page.retry_checks_requested.connect(lambda *args: checks.append(args))
    page.recover_request_requested.connect(recovered.append)
    page.preview_requested.connect(lambda *args: previews.append(args))
    assert page.recovery_actions.isVisible()
    assert "previous saved version" in page.next_step.text()
    page.retry_checks_button.click()
    page.recover_button.click()
    page.preview_button.click()
    assert checks == [("site-a", "v1")] and recovered == ["site-a"]
    assert previews == [("site-a", "v1")]
    assert page.prompt.toPlainText() == "A later unsent change"
    page.set_busy(True)
    assert not page.retry_checks_button.isEnabled() and not page.recover_button.isEnabled()


def test_recovery_offers_only_service_confirmed_actions(page):
    page.set_site(site(status="failed"))
    page.set_recovery_options(can_retry_checks=False, can_recover_request=True)
    assert not page.retry_checks_button.isVisible() and not page.retry_checks_button.isEnabled()
    assert page.recover_button.isVisible() and page.recover_button.isEnabled()
    page.set_recovery_options(can_retry_checks=False, can_recover_request=False)
    assert not page.recovery_actions.isVisible()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_detached_laptop_workspace_fits_with_recovery_controls(page, qtbot, theme):
    gallery = page.detach_gallery()
    qtbot.addWidget(gallery)
    page.setStyleSheet(stylesheet(theme))
    page.set_site(site(status="failed"))
    page.set_readiness(generation=False, tools=False)
    page.show_error("This request could not finish. Your saved version is kept.")
    page.resize(552, 552)
    qtbot.wait(30)
    assert page.size() == QSize(552, 552)
    for control in (
        page.prompt,
        page.preview_button,
        page.submit_button,
        page.image_mode,
        page.expand_button,
        page.retry_checks_button,
        page.recover_button,
        page.retry_connection_button,
        page.setup_tools_button,
        page.details_button,
    ):
        origin = control.mapTo(page, control.rect().topLeft())
        assert origin.x() >= 0 and origin.x() + control.width() <= page.width()
        assert origin.y() >= 0 and origin.y() + control.height() <= page.height()


def test_saved_screenshot_fit_actual_size_and_inert_expansion(page, qtbot, tmp_path):
    page.set_site(site())
    image = QImage(1280, 900, QImage.Format.Format_RGB32)
    image.fill(QColor("#256b62"))
    capture = tmp_path / "safe.png"
    assert image.save(str(capture))
    page.set_preview_image(capture, 1280)
    qtbot.wait(30)
    assert "saved screenshot" in page.preview_caption.text()
    assert page.expand_button.isEnabled()
    assert page.preview_image.pixmap().width() < 1280
    page.image_mode.setCurrentIndex(1)
    qtbot.wait(30)
    assert page.preview_image.size() == QSize(1280, 900)
    assert page.preview_scroll.horizontalScrollBar().maximum() > 0
    page.expand_button.click()
    expanded = page._expanded
    assert expanded is not None and expanded.isVisible()
    assert "Saved image only" in expanded.findChildren(sites_ui.QLabel)[1].text()
    expanded.zoom.setCurrentIndex(1)
    assert expanded.image.pixmap().size() == image.size()
    qtbot.keyClick(expanded, Qt.Key.Key_Escape)
    assert not expanded.isVisible()
    page.image_mode.setCurrentIndex(0)
    qtbot.wait(30)
    assert page.preview_image.pixmap().width() < 1280
    page.phone_button.click()
    assert not page.expand_button.isEnabled()  # Never expand a mislabeled desktop image.


def test_image_header_bounds_are_checked_before_decoding(page, monkeypatch, tmp_path):
    capture = tmp_path / "giant.png"
    capture.write_bytes(b"image header")

    class HugeImage:
        def __init__(self, _path):
            pass

        def size(self):
            return QSize(16000, 16000)

        def read(self):
            raise AssertionError("Unbounded image must not be decoded")

    monkeypatch.setattr(sites_ui, "QImageReader", HugeImage)
    page.set_preview_image(capture)
    assert page._pixmap is None and "could not be loaded" in page.problem.text()


def test_history_uses_local_readable_dates_and_project_actions_are_grouped(page):
    page.set_site(site())
    date = datetime(2026, 12, 5, 10, tzinfo=UTC).astimezone()
    expected = f"{date.day} {date:%b %Y}"
    assert expected in _local_date("2026-12-05T10:00:00Z")
    assert expected in page.versions_list.item(0).text()
    assert "T10:" not in page.versions_list.item(0).text()
    assert not page.export_button.isVisible() and not page.restore_button.isVisible()
    page.details_button.click()
    assert page.details_dialog.isVisible()
    assert page.export_button.isVisible() and page.tabs.count() == 3
    assert "Inspect the page" in page.details_dialog.findChildren(sites_ui.QLabel)[0].text()


def test_oversized_draft_survives_readiness_recovery_and_details(page):
    draft = "Full request " + "x" * 9000
    page.set_draft("site-a", draft)
    page.set_site(site(status="stopped"))
    page.set_readiness(generation=False, tools=False)
    page.details_button.click()
    page.set_readiness(generation=True, tools=True)
    page.submit_button.click()
    assert page.prompt.toPlainText() == draft
    assert "8,000" in page.problem.text()


def test_long_multiline_project_metadata_cannot_crowd_out_composer(page, qtbot):
    gallery = page.detach_gallery()
    qtbot.addWidget(gallery)
    record = site()
    record["title"] = ("Long title\n" * 30)[:100]
    record["description"] = "A detailed project description. " * 30
    page.set_site(record)
    page.resize(552, 552)
    qtbot.wait(30)
    assert "\n" not in page.site_title.text()
    assert page.description.height() <= 38
    assert page.submit_button.mapTo(page, page.submit_button.rect().bottomRight()).y() < page.height()


def test_build_error_explains_actual_missing_portfolio_asset_and_retains_draft(page):
    record = site(current="", versions=[], status="failed")
    record["last_attempt"] = {
        "status": "failed",
        "checks": {
            "passed": False,
            "checks": {"static": False},
            "errors": ["static: ['Broken link: images/portrait.jpg']"],
        },
    }
    page.set_site(record)
    page.prompt.setPlainText("My later unsent revision")
    page.show_build_error("The repair limit was reached.")
    text = page.problem.text()
    assert "missing local file: images/portrait.jpg" in text
    assert "clearly labelled placeholder" in text
    assert "Your request and draft are kept" in text
    assert "This draft has not been saved as a checked version" in text
    assert "previous checked version" not in text
    assert "upload" not in text and "backend" not in text
    assert page.prompt.toPlainText() == "My later unsent revision"
    assert not page.preview_button.isEnabled()
    assert page.retry_checks_button.isEnabled() and page.recover_button.isEnabled()


def test_build_error_keeps_previous_checked_version_available(page):
    record = site(status="failed")
    record["last_attempt"] = {"checks": {"passed": False, "errors": ["js_types: private checker output"]}}
    page.set_site(record)
    page.show_build_error("The latest change did not finish.")
    assert "JavaScript code error" in page.problem.text()
    assert "previous checked version is still available" in page.problem.text()
    assert "private checker output" not in page.problem.text()
    assert page.preview_button.isEnabled() and page.export_button.isEnabled()


@pytest.mark.parametrize(
    "attempt",
    [
        None,
        [],
        "invalid",
        {"checks": None},
        {"checks": {"errors": "not a list"}},
        {"checks": {"errors": [None, 42, {}]}},
        {"checks": {"errors": ["unknown: C:/private/secrets"]}},
        {"checks": {"passed": True, "errors": ["static: ['Broken link: old-photo.jpg']"]}},
    ],
)
def test_build_error_uses_public_fallback_for_malformed_or_irrelevant_reports(page, attempt):
    record = site(status="failed")
    record["last_attempt"] = attempt
    page.set_site(record)
    page.show_build_error("The request could not finish. Please retry.")
    assert page.problem.text() == "The request could not finish. Please retry."
    assert "C:/private" not in page.problem.text()


def test_build_error_bounds_untrusted_details_and_keeps_markup_inert(page):
    record = site(current="", versions=[], status="failed")
    asset = "images/<b>portrait</b>.jpg"
    record["last_attempt"] = {"checks": {"errors": [f"static: {['Broken link: ' + asset]!r}"]}}
    page.set_site(record)
    page.show_build_error("The build did not finish.")
    assert asset in page.problem.text()
    assert page.problem.textFormat() == Qt.TextFormat.PlainText
    record["last_attempt"] = {"checks": {"errors": ["css_lint: C:/private/token " + "x" * 100000]}}
    page.set_site(record)
    page.show_build_error("The build did not finish.")
    assert "styles need repair" in page.problem.text()
    assert "C:/private" not in page.problem.text() and len(page.problem.text()) < 500
    page.set_site(None)
    page.show_build_error("<b>Public fallback</b>")
    assert page.problem.text() == "<b>Public fallback</b>"
    assert page.problem.textFormat() == Qt.TextFormat.PlainText


@pytest.mark.parametrize(
    "detail",
    ["static: ['Broken link: C:/private/portrait.jpg']", "static: ['Broken link: ../../private/photo.jpg']"],
)
def test_build_error_does_not_copy_absolute_or_traversing_asset_paths(page, detail):
    record = site(status="failed")
    record["last_attempt"] = {"checks": {"errors": [detail]}}
    page.set_site(record)
    page.show_build_error("The build failed.")
    assert "not available locally" in page.problem.text()
    assert "private" not in page.problem.text()


def test_build_error_preserves_runtime_failure_over_stale_check_details(page):
    record = site(status="failed")
    record["last_attempt"] = {"checks": {"errors": ["static: ['Broken link: stale.jpg']"]}}
    page.set_site(record)
    message = (
        "Local AI could not load because memory is full. Free model memory or close other heavy tasks, "
        "then retry. Your request and saved versions are kept."
    )
    page.show_build_error(message + "\nDiagnostic: C:/private/trace")
    assert page.problem.text() == message
    page.show_error(
        "Website files could not be saved. Check free space and folder access, then retry checks."
    )
    assert "Website files could not be saved" in page.problem.text()
    assert "stale.jpg" not in page.problem.text()
