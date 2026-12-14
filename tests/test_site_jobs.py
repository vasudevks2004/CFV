"""Sites job durability and admission; controlled builds use the real library.

These tests deliberately replace generation and browser checks. They exercise
the job lifecycle and saved-file boundaries, not local-model output quality.
"""

import json
import time
from pathlib import Path
from threading import Event, RLock
from types import SimpleNamespace
from uuid import uuid4

import pytest

from local_foundry.config import Config
from local_foundry.events import Cancelled, State
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.site_jobs import SiteJobError, SiteJobs
from local_foundry.sites import SiteBuilder, SiteLibrary
from local_foundry.storage import Store


def source_files(label="Saved original"):
    return {
        "index.html": '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{label}</title><link rel="stylesheet" href="style.css">'
        '<script src="app.js" defer></script></head>'
        f"<body><main><h1>{label}</h1></main></body></html>",
        "style.css": "body { color: #222; font-family: sans-serif; }\n",
        "app.js": "",
    }


class ControlledBuild:
    def __init__(self, *, waiting=False, passed=True):
        self.calls = []
        self.started = Event()
        self.release = Event()
        self.passed = passed
        if not waiting:
            self.release.set()

    def run(self, builder, site_id, prompt, task):
        self.calls.append((site_id, prompt))
        with builder.library.build_guard(site_id):
            attempt_id, folder = builder.library.begin_attempt(site_id, prompt)
            task.transition(State.WORKING, "Preparing controlled draft")
            files = source_files("Unfinished change")
            builder.library.save_sources(folder / "round-1", files)
            builder.library.update_attempt(site_id, attempt_id, rounds=1)
            self.started.set()
            try:
                deadline = time.monotonic() + 5
                while not self.release.wait(0.01):
                    task.cancel.check()
                    if time.monotonic() > deadline:
                        raise AssertionError("Controlled build was not released by its test")
                task.cancel.check()
                if not self.passed:
                    record = builder.library.update_attempt(
                        site_id,
                        attempt_id,
                        state="failed",
                        rounds=1,
                        error="Controlled validation failure",
                        checks={"passed": False},
                    )
                    task.transition(State.FAILED, "Controlled validation failure")
                    return {"passed": False, "version_id": None, "site": record}
                record = builder.library.promote(
                    site_id, attempt_id, files, "Controlled lifecycle fixture", {"passed": True}
                )
                task.transition(State.FINISHED, "Controlled version saved")
                return {"passed": True, "version_id": record["current_version_id"], "site": record}
            except Cancelled:
                builder.library.update_attempt(
                    site_id, attempt_id, state="stopped", rounds=1, error="Stopped by the controlled test"
                )
                task.transition(State.STOPPED, "Stopped by the controlled test")
                raise

    def install(self, monkeypatch):
        monkeypatch.setattr(
            SiteBuilder,
            "run",
            # Resolve the fixture method when the callback executes, preserving late binding.
            lambda builder, site_id, prompt, task: self.run(builder, site_id, prompt, task),  # noqa: PLW0108
        )
        return self


class ChatModel:
    """No network is used, including when testing the phone/chat busy boundary."""

    def __init__(self):
        self.started = Event()
        self.release = Event()

    def stream(self, model, messages, cancel, context):
        self.started.set()
        yield {"message": {"content": "Partial answer"}}
        deadline = time.monotonic() + 5
        while not self.release.wait(0.01):
            cancel.check()
            if time.monotonic() > deadline:
                raise AssertionError("Controlled chat was not released by its test")
        cancel.check()
        yield {"message": {"content": " completed."}}


@pytest.fixture
def environment(tmp_path):
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    state = SimpleNamespace(
        config=config,
        store=Store(config.home / "jobs.sqlite3"),
        api=ChatModel(),
        managers=[],
        bridges=[],
        busy=False,
        changes=[],
    )

    def manager():
        service = SiteJobs(
            state.config,
            state.api,
            state.store,
            RLock(),
            other_busy=lambda: state.busy,
            changed=lambda: state.changes.append(True),
        )
        state.managers.append(service)
        return service

    def bridge():
        service = MobileBridge(
            state.api,
            state.store,
            state.config,
            desktop_busy=lambda: state.busy,
            changed=lambda: state.changes.append(True),
        )
        state.bridges.append(service)
        return service

    state.manager = manager
    state.bridge = bridge
    yield state
    state.api.release.set()
    for service in state.bridges:
        service.close()
    for service in state.managers:
        service.close()
    state.store.close()


def request(prompt="Create a local project", *, title="Test site", request_id=None):
    return {"request_id": request_id or str(uuid4()), "title": title, "prompt": prompt}


def terminal(service, identifier):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = service.get_job(identifier)
        if job["state"] in {"finished", "failed", "stopped"} and not service.is_busy():
            return job
        time.sleep(0.01)
    raise AssertionError("Controlled Sites job did not finish")


def assert_job_error(status, operation):
    with pytest.raises(SiteJobError) as caught:
        operation()
    assert caught.value.status == status


def checked_site(library):
    site = library.create_site("Original project", "Keep this checked version")
    with library.build_guard(site["id"]):
        attempt_id, _ = library.begin_attempt(site["id"], "Keep this checked version")
        return library.promote(
            site["id"], attempt_id, source_files(), "Controlled saved original", {"passed": True}
        )


def test_accepted_request_is_idempotent_after_database_and_manager_restart(environment, monkeypatch):
    build = ControlledBuild().install(monkeypatch)
    service = environment.manager()
    body = request()
    first = terminal(service, service.submit(body)["id"])
    assert first["state"] == "finished" and first["version_id"]
    service.close()
    environment.store.close()
    environment.store = Store(environment.config.home / "jobs.sqlite3")
    restarted = environment.manager()

    replay = restarted.submit(body)
    assert replay == first
    assert not restarted.is_busy()
    assert len(build.calls) == 1
    assert len(restarted.library.list_sites()) == 1
    saved = restarted.library.get_site(body["request_id"])
    assert saved["current_version_id"] == first["version_id"]
    assert len(saved["versions"]) == 1
    replay["events"].clear()
    replay["state"] = "corrupted caller copy"
    assert restarted.get_job(first["id"]) == first
    assert restarted.latest_job(saved["id"]) == first


@pytest.mark.parametrize("change", ["prompt", "title", "target"])
def test_same_request_identifier_rejects_changed_content(environment, monkeypatch, change):
    build = ControlledBuild().install(monkeypatch)
    service = environment.manager()
    body = request()
    first = terminal(service, service.submit(body)["id"])
    changed = dict(body)
    site_id = None
    if change == "target":
        changed.pop("title")
        site_id = first["site_id"]
    else:
        changed[change] += " changed"

    def operation():
        return service.submit(changed, site_id=site_id)

    assert_job_error(409, operation)
    assert len(build.calls) == 1
    assert len(service.library.get_site(first["site_id"])["versions"]) == 1


def test_active_site_blocks_new_job_but_allows_same_request_replay(environment, monkeypatch):
    build = ControlledBuild(waiting=True).install(monkeypatch)
    service = environment.manager()
    body = request()
    first = service.submit(body)
    assert build.started.wait(2)
    try:
        assert service.is_busy()
        assert service.submit(body)["id"] == first["id"]
        assert_job_error(409, lambda: service.submit(request("Another site")))
        assert len(service.library.list_sites()) == 1
        assert len(environment.store.rows("SELECT key FROM settings WHERE key LIKE 'sites_job:%'")) == 1
    finally:
        build.release.set()
    assert terminal(service, first["id"])["state"] == "finished"


@pytest.mark.parametrize("busy_source", ["desktop", "phone_chat"])
def test_sites_respects_real_desktop_and_phone_chat_busy_boundary(environment, monkeypatch, busy_source):
    build = ControlledBuild().install(monkeypatch)
    bridge = environment.bridge()
    if busy_source == "desktop":
        environment.busy = True
    else:
        bridge._new_job({"request_id": str(uuid4()), "prompt": "Say hello briefly."})
        assert environment.api.started.wait(2)
    body = request()
    assert_job_error(409, lambda: bridge.sites.submit(body))
    assert not build.calls
    assert not bridge.sites.library.list_sites()
    assert environment.store.setting("sites_request:" + body["request_id"]) is None
    assert not environment.store.rows("SELECT key FROM settings WHERE key LIKE 'sites_job:%'")


@pytest.mark.parametrize("outcome", ["stopped", "failed"])
def test_stopped_or_failed_revision_keeps_last_good_version_and_new_draft(environment, monkeypatch, outcome):
    service = environment.manager()
    original = checked_site(service.library)
    build = ControlledBuild(waiting=outcome == "stopped", passed=False).install(monkeypatch)
    body = {"request_id": str(uuid4()), "prompt": "Retain my unfinished change"}
    job = service.submit(body, site_id=original["id"])
    assert build.started.wait(2)
    if outcome == "stopped":
        service.cancel(job["id"])
    result = terminal(service, job["id"])

    assert result["state"] == outcome and result["version_id"] is None
    assert result["error"]
    saved = service.library.get_site(original["id"])
    assert saved["current_version_id"] == original["current_version_id"]
    assert len(saved["versions"]) == 1
    assert service.library.get_bundle(original["id"]) == source_files()
    attempt = saved["last_attempt"]
    assert attempt["status"] == outcome
    folder = service.library.root / original["id"] / "attempts" / attempt["id"]
    assert json.loads((folder / "attempt.json").read_text(encoding="utf-8"))["prompt"] == body["prompt"]
    assert (folder / "round-1" / "index.html").read_text(encoding="utf-8") == source_files(
        "Unfinished change"
    )["index.html"]
    assert service.submit(body, site_id=original["id"])["id"] == job["id"]
    assert len(build.calls) == 1


def test_interrupted_working_job_recovers_stopped_with_retained_project_draft(environment):
    library = SiteLibrary(environment.config.project_root)
    original = checked_site(library)
    attempt_id, folder = library.begin_attempt(original["id"], "Keep this interrupted request")
    library.save_sources(folder / "round-1", source_files("Interrupted draft"))
    job_id = str(uuid4())
    environment.store.set_setting(
        "sites_job:" + job_id,
        {
            "id": job_id,
            "site_id": original["id"],
            "kind": "revise",
            "state": "working",
            "message": "Previous process was building",
            "error": "",
            "version_id": None,
            "events": [{"kind": "log", "text": "Draft files saved", "state": "working", "timestamp": 1}],
            "created_at": 1,
            "updated_at": 1,
        },
    )
    service = environment.manager()

    job = service.get_job(job_id)
    assert not service.is_busy()
    assert job["state"] == "stopped" and "interrupted" in job["error"].lower()
    assert job["events"][0]["text"] == "Draft files saved"
    assert job["updated_at"] > 1
    assert service.latest_job(original["id"]) == job
    saved = service.library.get_site(original["id"])
    assert saved["last_attempt"]["id"] == attempt_id
    assert saved["last_attempt"]["status"] == "stopped"
    assert saved["current_version_id"] == original["current_version_id"]
    assert service.library.get_bundle(original["id"]) == source_files()
    assert (folder / "round-1" / "index.html").is_file()
    assert "interrupted request" in (folder / "attempt.json").read_text(encoding="utf-8")


def test_job_reports_are_bounded_and_pruned_receipts_prevent_recreation(environment, monkeypatch):
    build = ControlledBuild().install(monkeypatch)
    service = environment.manager()
    body = request()
    oldest = terminal(service, service.submit(body)["id"])
    oldest["created_at"] = 0
    environment.store.set_setting("sites_job:" + oldest["id"], oldest)
    for created_at in range(1, 64):
        identifier = str(uuid4())
        environment.store.set_setting(
            "sites_job:" + identifier,
            {**oldest, "id": identifier, "created_at": created_at, "state": "finished"},
        )
    newest = terminal(service, service.submit(request("Create one more site"))["id"])

    reports = environment.store.rows("SELECT value FROM settings WHERE key LIKE 'sites_job:%'")
    assert len(reports) == 64
    assert service.get_job(newest["id"])["state"] == "finished"
    assert_job_error(404, lambda: service.get_job(oldest["id"]))
    receipt = environment.store.setting("sites_request:" + body["request_id"])
    assert receipt["job_id"] == oldest["id"]
    assert_job_error(410, lambda: service.submit(body))
    assert_job_error(409, lambda: service.submit({**body, "prompt": "Changed old request"}))
    assert len(build.calls) == 2
    assert len(service.library.list_sites()) == 2
    assert service.library.get_site(oldest["site_id"])["current_version_id"] == oldest["version_id"]


def test_public_job_event_history_is_bounded_and_file_events_remove_private_paths(environment, monkeypatch):
    controlled = ControlledBuild()

    def run(builder, site_id, prompt, task):
        for number in range(80):
            task.emit("log", f"{number}:" + "x" * 4000)
        task.emit("file", str(Path(environment.config.home) / "private-parent" / "index.html"))
        return controlled.run(builder, site_id, prompt, task)

    monkeypatch.setattr(SiteBuilder, "run", run)
    service = environment.manager()
    job = terminal(service, service.submit(request())["id"])
    assert job["state"] == "finished"
    assert len(job["events"]) == 40
    assert all(len(event["text"]) <= 1200 for event in job["events"])
    file_events = [event for event in job["events"] if event["kind"] == "file"]
    assert len(file_events) == 1 and file_events[0]["text"] == "index.html"
    assert "private-parent" not in json.dumps(job)
    assert len(job["message"]) <= 300
    assert environment.changes


def test_active_sites_job_prevents_api_replacement_and_desktop_start(environment, monkeypatch):
    build = ControlledBuild(waiting=True).install(monkeypatch)
    bridge = environment.bridge()
    original_api = environment.api
    replacement_api = ChatModel()
    job = bridge.sites.submit(request())
    assert build.started.wait(2)
    try:
        with pytest.raises(RuntimeError, match="finish"):
            bridge.replace_api(replacement_api)
        assert bridge.api is original_api and bridge.sites.api is original_api
        with pytest.raises(RuntimeError, match="finish"), bridge.desktop_guard():
            raise AssertionError("An active Sites job must reserve the shared runtime")
    finally:
        build.release.set()
    assert terminal(bridge.sites, job["id"])["state"] == "finished"
    bridge.replace_api(replacement_api)
    assert bridge.api is replacement_api and bridge.sites.api is replacement_api
    with bridge.desktop_guard():
        assert not bridge.is_busy()
