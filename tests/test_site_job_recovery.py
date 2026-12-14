"""Failure recovery for durable Sites admission and completed versions.

Generation is controlled here; these tests measure persistence and lifecycle,
not website/model quality.
"""

import json
import sqlite3
from uuid import uuid4

import pytest

from local_foundry.events import State
from local_foundry.site_jobs import SiteJobError
from local_foundry.sites import SiteBuilder
from tests.test_site_jobs import ControlledBuild, request, terminal

# Explicit re-export keeps this pytest fixture available to this module.
from tests.test_site_jobs import environment as environment  # noqa: PLC0414


def test_terminal_checkpoint_failure_remains_visible_and_reserves_runtime(environment, monkeypatch):
    build = ControlledBuild(waiting=True).install(monkeypatch)
    service = environment.manager()
    body = request("Keep my exact accepted request")
    job = service.submit(body)
    assert build.started.wait(2)
    save = environment.store.set_setting

    def unavailable(key, value):
        if key.startswith("sites_job:"):
            raise sqlite3.OperationalError("disk is full with a private path")
        save(key, value)

    monkeypatch.setattr(environment.store, "set_setting", unavailable)
    build.release.set()
    service._thread.join(5)
    assert not service._thread.is_alive()
    pending = service.get_job(job["id"])
    assert pending["state"] == "finished" and pending["version_id"]
    assert pending["persistence_pending"] and pending["storage_warning"]
    assert "private path" not in json.dumps(pending)
    assert service.latest_job(job["site_id"]) == pending
    assert service.is_busy()
    with pytest.raises(SiteJobError) as conflict:
        service.submit(request("Do not start another task"))
    assert conflict.value.status == 409
    with pytest.raises(RuntimeError, match="saving"):
        service.close()

    monkeypatch.setattr(environment.store, "set_setting", save)
    assert not service.is_busy()
    recovered = service.get_job(job["id"])
    assert recovered["state"] == "finished"
    assert "persistence_pending" not in recovered
    assert service.submit(body) == recovered
    saved = environment.store.setting("sites_job:" + job["id"])
    assert saved["_request"]["prompt"] == body["prompt"]
    assert "_request" not in json.dumps(recovered)


def test_admission_crash_keeps_private_request_before_project_journal_exists(environment, monkeypatch):
    service = environment.manager()
    body = request("Preserve all of this accepted request", title="My explicit title")

    def crash(*args, **kwargs):
        raise SystemExit("Simulated process exit after atomic admission")

    with monkeypatch.context() as patch:
        patch.setattr(service.library, "create_site", crash)
        with pytest.raises(SystemExit):
            service.submit(body)
    receipt = environment.store.setting("sites_request:" + body["request_id"])
    saved = environment.store.setting("sites_job:" + receipt["job_id"])
    assert saved["_request"]["prompt"] == body["prompt"]
    assert saved["_request"]["title"] == body["title"]
    assert not list(service.library.root.iterdir())

    restarted = environment.manager()
    replay = restarted.submit(body)
    assert replay["id"] == saved["id"] and replay["state"] == "stopped"
    assert "_request" not in replay and "prompt" not in replay
    assert restarted.latest_job() == replay
    project = restarted.library.get_site(body["request_id"])
    assert project["title"] == body["title"] and project["description"] == body["prompt"]
    assert len(restarted.library.list_sites()) == 1
    assert not restarted.is_busy()


def test_late_stop_cannot_undo_a_checked_saved_success(environment, monkeypatch):
    controlled = ControlledBuild()

    def finish_then_stop(builder, site_id, prompt, task):
        result = controlled.run(builder, site_id, prompt, task)
        task.cancel.stop()
        return result

    monkeypatch.setattr(SiteBuilder, "run", finish_then_stop)
    service = environment.manager()
    job = terminal(service, service.submit(request())["id"])
    assert job["state"] == "finished" and not job["error"]
    assert service.library.get_site(job["site_id"])["current_version_id"] == job["version_id"]


def test_restart_recognizes_version_saved_before_terminal_database_checkpoint(environment, monkeypatch):
    ControlledBuild().install(monkeypatch)
    service = environment.manager()
    body = request("A request associated with this exact saved attempt")
    finished = terminal(service, service.submit(body)["id"])
    saved = environment.store.setting("sites_job:" + finished["id"])
    saved.update(state="working", version_id=None, message="Checking browser behavior")
    environment.store.set_setting("sites_job:" + finished["id"], saved)
    restarted = environment.manager()
    recovered = restarted.get_job(finished["id"])
    assert recovered["state"] == "finished"
    assert recovered["version_id"] == finished["version_id"]
    assert len(restarted.library.get_site(finished["site_id"])["versions"]) == 1
    assert restarted.submit(body) == recovered


@pytest.mark.parametrize(
    "field,value",
    [("prompt", "invalid\x00text"), ("prompt", "\ud800"), ("title", "\udfff"), ("title", "bad\x00title")],
)
def test_invalid_unicode_and_nul_are_rejected_before_admission(environment, field, value):
    service = environment.manager()
    body = {**request(), field: value}
    with pytest.raises(SiteJobError) as invalid:
        service.submit(body)
    assert invalid.value.status == 400
    assert not environment.store.rows("SELECT key FROM settings WHERE key LIKE 'sites_%'")
    assert not list(service.library.root.iterdir())


@pytest.mark.parametrize("timestamp", ["bad", None, {}, float("nan"), float("inf"), True])
def test_corrupt_timestamps_do_not_break_latest_or_pruning(environment, monkeypatch, timestamp):
    ControlledBuild().install(monkeypatch)
    service = environment.manager()
    finished = terminal(service, service.submit(request())["id"])
    corrupt = {**finished, "id": str(uuid4()), "created_at": timestamp}
    environment.store.set_setting("sites_job:" + corrupt["id"], corrupt)
    assert service.latest_job() == finished
    latest = terminal(service, service.submit(request("Second valid project"))["id"])
    assert latest["state"] == "finished"
    assert service.latest_job() == latest


def test_generated_failure_details_are_not_copied_into_public_job_events(environment, monkeypatch):
    def fail(builder, site_id, prompt, task):
        task.transition(State.WORKING, "Planning website")
        task.transition(State.FAILED, "secret-backend-key-and-private-path")
        raise RuntimeError("secret-backend-key-and-private-path")

    monkeypatch.setattr(SiteBuilder, "run", fail)
    service = environment.manager()
    job = terminal(service, service.submit(request())["id"])
    assert job["state"] == "failed"
    assert "secret-backend-key" not in json.dumps(job)
    assert "_request" not in json.dumps(job)


def test_job_progress_projects_reports_to_plain_actual_events(environment, monkeypatch):
    controlled = ControlledBuild()

    def run(builder, site_id, prompt, task):
        task.emit("spec", json.dumps({"summary": "private-raw-report"}))
        task.emit("site_status", json.dumps({"description": "private-raw-report"}))
        task.emit(
            "tests",
            json.dumps(
                {
                    "passed": False,
                    "checks": {"html": True, "browser": False},
                    "errors": ["private-raw-report"],
                }
            ),
        )
        return controlled.run(builder, site_id, prompt, task)

    monkeypatch.setattr(SiteBuilder, "run", run)
    service = environment.manager()
    job = terminal(service, service.submit(request())["id"])
    texts = [event["text"] for event in job["events"]]
    assert "Website plan prepared." in texts
    assert "Project status updated." in texts
    assert "Website checks need changes · 1 of 2 checks passed." in texts
    assert "private-raw-report" not in json.dumps(job)


@pytest.mark.parametrize(
    "detail,expected",
    [
        ("Website checks need Node.js. private-path", "Node.js"),
        ("Website validation tools are unavailable. private-path", "tools folder in Advanced"),
        ("Website checks need the optional local browser/Python runtime. private-path", "browser/Python"),
    ],
)
def test_known_prerequisite_errors_remain_actionable_without_raw_details(
    environment, monkeypatch, detail, expected
):
    def fail(builder, site_id, prompt, task):
        raise RuntimeError(detail)

    monkeypatch.setattr(SiteBuilder, "run", fail)
    service = environment.manager()
    job = terminal(service, service.submit(request())["id"])
    assert job["state"] == "failed" and expected in job["error"]
    assert "private-path" not in json.dumps(job)
