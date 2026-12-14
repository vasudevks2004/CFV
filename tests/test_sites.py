"""Durable Sites revisions, real validation and bounded public-file boundaries."""

import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest

from local_foundry.config import Config
from local_foundry.events import Cancelled, State, Task
from local_foundry.ollama import Ollama
from local_foundry.security import PolicyError
from local_foundry.sites import MAX_FILE_BYTES, SOURCE_NAMES, SiteBuilder, SiteLibrary


def sources(label="Bakery"):
    return {
        "index.html": '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{label}</title>\n<link rel="stylesheet" href="style.css">\n'
        '<script src="app.js" defer></script>\n</head>\n<body>\n<main>\n'
        f'<h1>{label}</h1>\n<p id="message">Fresh bread daily.</p>\n'
        '<button id="hours" type="button">Show hours</button>\n</main>\n</body>\n</html>\n',
        "style.css": "body { margin: 2rem; font-family: sans-serif; }\nmain { max-width: 50rem; }\n",
        "app.js": "const hours = document.getElementById('hours');\n"
        "const message = document.getElementById('message');\n"
        "if (hours instanceof HTMLButtonElement && message instanceof HTMLElement) {\n"
        "  hours.addEventListener('click', () => { message.textContent = 'Open 8 am to 6 pm'; });\n}\n",
    }


class Model:
    def __init__(self, label="Bakery"):
        self.label = label
        self.calls = []

    def structured(self, model, messages, schema, cancel, **kwargs):
        cancel.check()
        self.calls.append(messages)
        if "acceptance" in schema["properties"]:
            return {
                "title": self.label,
                "summary": "A small bakery website with an opening-hours button.",
                "acceptance": [
                    {"selector": "main", "action": "visible"},
                    {"selector": "#hours", "action": "click"},
                ],
            }
        return {
            "files": [{"path": name, "content": content} for name, content in sources(self.label).items()]
        }


@pytest.fixture
def library(tmp_path):
    return SiteLibrary(tmp_path / "projects")


def builder(tmp_path, library, monkeypatch, *, fail=False):
    model = Model()
    service = SiteBuilder(Config(home=tmp_path / "data", project_root=tmp_path / "projects"), model, library)
    monkeypatch.setattr(service, "_prerequisites", lambda folder: None)
    monkeypatch.setattr(
        service,
        "check",
        lambda *args: {
            "passed": not fail,
            "reports": {
                "browser": {"passed": not fail, "errors": ["Deliberate check failure"] if fail else []}
            },
        },
    )
    return service, model


def test_new_site_and_checked_versions_round_trip_without_chat_database(tmp_path, library, monkeypatch):
    site = library.create_site("Bakery", "Create a local bakery website.")
    assert site["status"] == "draft" and site["current_version_id"] is None
    assert not list(tmp_path.rglob("*.sqlite3"))
    service, model = builder(tmp_path, library, monkeypatch)
    try:
        first = service.run(site["id"], "Create a local bakery website.", Task())
        assert first["passed"] and first["site"]["status"] == "ready"
        assert len(first["site"]["versions"]) == 1
        version = first["version_id"]
        assert library.get_bundle(site["id"]) == sources()
        assert library.get_site(site["id"])["last_attempt"]["status"] == "ready"
        assert "files" not in library.get_site(site["id"])["versions"][0]
        model.label = "Updated bakery"
        second = service.run(site["id"], "Change the heading while preserving the hours button.", Task())
        assert second["passed"] and len(second["site"]["versions"]) == 2
        assert library.get_bundle(site["id"], version) == sources()
        assert library.get_bundle(site["id"]) == sources("Updated bakery")
        edit_request = json.loads(model.calls[-1][-1]["content"])
        assert edit_request["current_files"] == sources()
        # Revision planning must see the real page too, so it can select its
        # existing controls rather than invent checks for unrelated IDs.
        edit_plan = json.loads(model.calls[-2][-1]["content"])
        assert edit_plan["existing_site"]["files"] == sources()
        reopened = SiteLibrary(tmp_path / "projects")
        assert reopened.get_site(site["id"])["current_version_id"] == second["version_id"]
        assert reopened.restore_version(site["id"], version)["current_version_id"] == version
        assert reopened.get_bundle(site["id"]) == sources()
        assert len(reopened.list_sites()) == 1
    finally:
        service.close_preview()


def test_export_contains_only_unchanged_public_files(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, _ = builder(tmp_path, library, monkeypatch)
    try:
        result = service.run(site["id"], "Build it", Task())
        folder = library.version_folder(site["id"])
        (folder / "private.txt").write_text("must never be exported", encoding="utf-8")
        exported = library.export_zip(site["id"])
        with zipfile.ZipFile(io.BytesIO(exported)) as archive:
            assert set(archive.namelist()) == set(SOURCE_NAMES)
            assert {name: archive.read(name).decode("utf-8") for name in archive.namelist()} == sources()
        assert len(exported) <= 350000
        assert result["site"]["current_version_id"]
    finally:
        service.close_preview()


def test_failed_edit_keeps_previous_checked_version_and_draft(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, _ = builder(tmp_path, library, monkeypatch)
    try:
        first = service.run(site["id"], "Build it", Task())
        previous = first["version_id"]
        monkeypatch.setattr(
            service,
            "check",
            lambda *args: {
                "passed": False,
                "reports": {"html_lint": {"passed": False, "errors": ["Needs repair"]}},
                "errors": ["Needs repair"],
            },
        )
        task = Task()
        result = service.run(site["id"], "Try a change that does not pass checks.", task)
        assert result["passed"] is False and task.state == State.FAILED
        assert result["site"]["current_version_id"] == previous
        assert library.get_bundle(site["id"]) == sources()
        assert len(library.get_site(site["id"])["versions"]) == 1
        attempt = library.get_site(site["id"])["last_attempt"]
        assert attempt["status"] == "failed" and attempt["rounds"] == 5
        draft = library.root / site["id"] / "attempts" / attempt["id"]
        assert (draft / "round-5/index.html").is_file()
        assert "Try a change" in json.loads((draft / "attempt.json").read_text())["prompt"]
    finally:
        service.close_preview()


def test_cancel_retains_request_and_preserves_current_version(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, _ = builder(tmp_path, library, monkeypatch)
    try:
        good = service.run(site["id"], "Build it", Task())
        task = Task()
        task.cancel.stop()
        with pytest.raises(Cancelled):
            service.run(site["id"], "Remember this stopped change.", task)
        restored = library.get_site(site["id"])
        assert task.state == State.STOPPED
        assert restored["current_version_id"] == good["version_id"]
        assert restored["last_attempt"]["status"] == "stopped"
        journal = library.root / site["id"] / "attempts" / restored["last_attempt"]["id"] / "attempt.json"
        assert json.loads(journal.read_text())["prompt"] == "Remember this stopped change."
    finally:
        service.close_preview()


def test_prerequisite_failure_is_actionable_and_request_is_retained(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, model = builder(tmp_path, library, monkeypatch)

    def unavailable(folder):
        raise RuntimeError("Website validation tools are unavailable. Open Advanced settings.")

    monkeypatch.setattr(service, "_prerequisites", unavailable)
    with pytest.raises(RuntimeError, match="Advanced settings"):
        service.run(site["id"], "Please keep this request.", Task())
    saved = library.get_site(site["id"])
    assert not model.calls and saved["status"] == "failed"
    assert saved["current_version_id"] is None
    assert "Advanced settings" in saved["last_attempt"]["error"]


@pytest.mark.parametrize(
    "missing",
    [
        "browserType.launch: Executable doesn't exist at C:/missing/chrome.exe",
        "This optional tool requires a separately configured Python/browser or image runtime.",
        "Error: Cannot find module 'acorn'",
    ],
)
def test_missing_browser_or_tool_dependency_does_not_spend_model_repair_rounds(
    library, tmp_path, monkeypatch, missing
):
    site = library.create_site("Bakery", "Build it")
    service, model = builder(tmp_path, library, monkeypatch)
    monkeypatch.setattr(
        service,
        "check",
        lambda *args: {"passed": False, "reports": {"browser": {"passed": False, "errors": [missing]}}},
    )
    with pytest.raises(RuntimeError, match="local browser tools"):
        service.run(site["id"], "Keep this request while the tools are repaired.", Task())
    saved = library.get_site(site["id"])
    assert len(model.calls) == 2  # One plan and one generation, no fake source repairs.
    assert saved["last_attempt"]["rounds"] == 1 and saved["last_attempt"]["status"] == "failed"
    assert saved["last_attempt"]["checks"]["checks"]["browser"] is False
    assert saved["current_version_id"] is None
    assert (
        library.root / site["id"] / "attempts" / saved["last_attempt"]["id"] / "round-1/index.html"
    ).is_file()


@pytest.mark.parametrize("bad", ["../outside", "a" * 36, "00000000-0000-0000-0000-00000000000A", 3, None])
def test_ids_cannot_select_files_or_noncanonical_projects(library, bad):
    with pytest.raises((ValueError, LookupError)):
        library.get_site(bad)
    with pytest.raises((ValueError, LookupError)):
        library.export_zip(bad)


def test_deterministic_creation_never_overwrites_existing_project(library):
    identifier = str(uuid4())
    record = library.create_site("First", "First description", site_id=identifier)
    with pytest.raises(FileExistsError):
        library.create_site("Replacement", "Must not replace the first", site_id=identifier)
    assert library.get_site(identifier) == record


def test_tampered_or_linked_files_are_blocked_on_every_public_read(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, _ = builder(tmp_path, library, monkeypatch)
    try:
        service.run(site["id"], "Build it", Task())
        folder = library.version_folder(site["id"])
        target = folder / "app.js"
        original = target.read_bytes()
        target.write_bytes(b"changed")
        for action in (library.get_bundle, library.version_folder, library.export_zip):
            with pytest.raises(ValueError, match="changed"):
                action(site["id"])
        target.write_bytes(original)
        is_link = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda self: self == target or is_link(self))
        for action in (library.get_bundle, library.version_folder, library.export_zip):
            with pytest.raises(PolicyError, match="Links"):
                action(site["id"])
    finally:
        service.close_preview()


def test_utf8_byte_limit_not_character_count_is_enforced(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, model = builder(tmp_path, library, monkeypatch)
    original = model.structured

    def oversized(*args, **kwargs):
        result = original(*args, **kwargs)
        if "files" in result:
            result["files"][1]["content"] = "\u0d15" * (MAX_FILE_BYTES // 3 + 1)
        return result

    monkeypatch.setattr(model, "structured", oversized)
    with pytest.raises(ValueError, match="byte source limit"):
        service.run(site["id"], "Build it", Task())
    assert library.get_site(site["id"])["current_version_id"] is None
    assert not list((library.root / site["id"] / "versions").iterdir())


def test_active_build_restore_fails_fast_and_restart_marks_interrupted(library, tmp_path, monkeypatch):
    site = library.create_site("Bakery", "Build it")
    service, _ = builder(tmp_path, library, monkeypatch)
    try:
        saved = service.run(site["id"], "Build it", Task())
        with library.build_guard(site["id"]):
            with pytest.raises(RuntimeError, match="active site build"):
                library.restore_version(site["id"], saved["version_id"])
            attempt_id, _ = library.begin_attempt(site["id"], "Interrupted request")
            assert library.get_site(site["id"])["status"] == "building"
        recovered = SiteLibrary(tmp_path / "projects").get_site(site["id"])
        assert recovered["status"] == "stopped"
        assert recovered["current_version_id"] == saved["version_id"]
        assert recovered["last_attempt"]["id"] == attempt_id
        assert "interrupted" in recovered["last_attempt"]["error"]
    finally:
        service.close_preview()


def test_corrupt_metadata_does_not_break_other_sites(library):
    one = library.create_site("One", "Keep the first")
    two = library.create_site("Two", "Keep the second")
    (library.root / one["id"] / "site.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="could not be read"):
        library.get_site(one["id"])
    summaries = {item["id"]: item for item in library.list_sites()}
    assert summaries[two["id"]]["title"] == "Two"
    assert summaries[one["id"]]["title"] == "Site needs recovery"
    assert summaries[one["id"]]["status"] == "failed"


def test_invalid_unicode_is_rejected_before_creating_a_partial_site(library):
    with pytest.raises(ValueError, match="valid text"):
        library.create_site("\ud800", "Create a site")
    with pytest.raises(ValueError, match="valid text"):
        library.create_site("Title", "\ud800")
    assert not list(library.root.iterdir())


def test_generic_site_passes_real_local_checks_and_both_browser_sizes(library, tmp_path):
    site = library.create_site("Bakery", "Create a bakery site with opening hours.")
    model = Model()
    api = Ollama()
    service = SiteBuilder(Config(home=tmp_path / "data", project_root=tmp_path / "projects"), model, library)
    try:
        task = Task()
        result = service.run(site["id"], "Create a bakery site with an opening-hours button.", task)
        assert result["passed"], result
        assert task.state == State.FINISHED
        assert all(result["checks"]["checks"].values())
        assert result["checks"]["checks"]["browser_phone"]
        assert library.get_bundle(site["id"]) == sources()
        desktop = library.preview_image(site["id"], viewport_width=1280)
        phone = library.preview_image(site["id"], viewport_width=390)
        assert desktop and desktop.is_file() and phone and phone.is_file()
        assert desktop != phone
        assert "captures" not in library.get_site(site["id"])["versions"][0]
        old = phone.read_bytes()
        phone.write_bytes(old[:-1] + b"x")
        with pytest.raises(ValueError, match="preview changed"):
            library.preview_image(site["id"], viewport_width=390)
        phone.write_bytes(old)
        with pytest.raises(ValueError, match="Desktop"):
            library.preview_image(site["id"], viewport_width=390.0)
        assert service.preview and service.preview.url.startswith("http://127.0.0.1:")
        previews = [event.text for event in task.events if event.kind == "preview"]
        assert previews == [service.preview.url]  # No draft/staging preview was published.
    finally:
        service.close_preview()
        api.client.close()
