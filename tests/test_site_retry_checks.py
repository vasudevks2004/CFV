"""Desktop recovery rechecks exact retained sources; it never regenerates."""

import json
import sqlite3
from threading import Event
from uuid import uuid4

import pytest

from local_foundry.site_jobs import SiteJobError
from local_foundry.sites import SiteBuilder
from tests.test_site_jobs import ControlledBuild, checked_site, request, source_files, terminal

# Explicit re-export keeps this pytest fixture available to this module.
from tests.test_site_jobs import environment as environment  # noqa: PLC0414


def retained_failure(service, *, prompt="Complete retained request", previous=True):
    saved = checked_site(service.library) if previous else service.library.create_site("Draft site", prompt)
    with service.library.build_guard(saved["id"]):
        attempt_id, folder = service.library.begin_attempt(saved["id"], prompt)
        service.library._atomic_json(
            folder / "spec.json",
            {
                "title": "Retained site",
                "summary": "Retained site with the requested visible heading.",
                "acceptance": [
                    {"selector": "main", "action": "visible"},
                    {"selector": "h1", "action": "visible"},
                ],
            },
        )
        service.library.save_sources(folder / "round-1", source_files("Retained draft"))
        service.library.update_attempt(
            saved["id"], attempt_id, state="failed", rounds=1, error="The checking worker was unavailable."
        )
    return saved, attempt_id, folder


@pytest.fixture
def checks_only(monkeypatch):
    calls = []
    monkeypatch.setattr(SiteBuilder, "run", lambda *args: pytest.fail("Recovery must never regenerate"))
    monkeypatch.setattr(SiteBuilder, "_prerequisites", lambda *args: None)

    def check(builder, folder, acceptance, task):
        task.cancel.check()
        calls.append((folder, acceptance))
        return {"passed": True, "reports": {"browser": {"passed": True, "errors": []}}}

    monkeypatch.setattr(SiteBuilder, "check", check)
    return calls


def test_retry_checks_preserves_old_version_and_promotes_exact_retained_files(environment, checks_only):
    service = environment.manager()
    original, attempt, folder = retained_failure(service)
    original_source = service.library.get_bundle(original["id"])
    retry_id = str(uuid4())
    job = terminal(service, service.retry_checks(original["id"], request_id=retry_id)["id"])
    assert job["state"] == "finished" and job["kind"] == "revise"
    assert len(checks_only) == 1
    saved = service.library.get_site(original["id"])
    assert len(saved["versions"]) == 2 and saved["current_version_id"] != original["current_version_id"]
    assert service.library.get_bundle(original["id"], original["current_version_id"]) == original_source
    assert service.library.get_bundle(original["id"]) == source_files("Retained draft")
    assert (folder / "round-1" / "index.html").is_file()
    assert saved["last_attempt"]["id"] != attempt
    assert service.retry_checks(original["id"], request_id=retry_id) == job
    assert len(checks_only) == 1
    assert not any(key.startswith("_") for key in job)
    service.close()
    restarted = environment.manager()
    assert restarted.retry_checks(original["id"], request_id=retry_id) == job
    assert restarted.recover_request(original["id"]) == "Complete retained request"
    assert len(checks_only) == 1


def test_retry_checks_failing_source_does_not_regenerate_or_replace_good_version(
    environment, checks_only, monkeypatch
):
    service = environment.manager()
    original, _, _ = retained_failure(service)
    monkeypatch.setattr(
        SiteBuilder,
        "check",
        lambda *args: {
            "passed": False,
            "reports": {"browser": {"passed": False, "errors": ["Expected visible heading"]}},
        },
    )
    job = terminal(service, service.retry_checks(original["id"])["id"])
    assert job["state"] == "failed" and job["version_id"] is None
    saved = service.library.get_site(original["id"])
    assert saved["current_version_id"] == original["current_version_id"] and len(saved["versions"]) == 1
    assert saved["last_attempt"]["rounds"] == 1
    assert service.recover_request(original["id"]) == "Complete retained request"


def test_cancelled_retry_preserves_full_request_and_files(environment, checks_only, monkeypatch):
    service = environment.manager()
    prompt = "Keep all of this request. " * 150
    original, _, old_folder = retained_failure(service, prompt=prompt)
    started = Event()

    def check(builder, folder, acceptance, task):
        started.set()
        task.cancel.event.wait(3)
        task.cancel.check()
        raise AssertionError("Cancellation was not requested")

    monkeypatch.setattr(SiteBuilder, "check", check)
    job = service.retry_checks(original["id"])
    assert started.wait(2)
    service.cancel(job["id"])
    result = terminal(service, job["id"])
    assert result["state"] == "stopped"
    assert service.recover_request(original["id"]) == prompt.strip()
    assert service.library.get_site(original["id"])["current_version_id"] == original["current_version_id"]
    assert (old_folder / "round-1" / "index.html").is_file()
    assert service.recovery_options(original["id"]) == {"can_retry_checks": True, "can_recover_request": True}


def test_incomplete_retained_files_offer_request_recovery_instead_of_new_generation(environment, checks_only):
    service = environment.manager()
    original, _, folder = retained_failure(service)
    (folder / "round-1" / "app.js").unlink()
    assert service.recovery_options(original["id"]) == {
        "can_retry_checks": False,
        "can_recover_request": True,
    }
    with pytest.raises(LookupError, match="incomplete"):
        service.retry_checks(original["id"])
    assert not checks_only and not service.is_busy()
    assert not environment.store.rows("SELECT key FROM settings WHERE key LIKE 'sites_request:%'")


def test_recovery_uses_full_durable_request_even_if_filesystem_journal_is_missing(environment, monkeypatch):
    build = ControlledBuild(waiting=True).install(monkeypatch)
    service = environment.manager()
    prompt = "Retain every line and all the details.\n" * 180
    job = service.submit(request(prompt))
    assert build.started.wait(2)
    service.cancel(job["id"])
    terminal(service, job["id"])
    assert len(prompt) > 2000
    assert service.recover_request(job["site_id"]) == prompt.strip()
    saved = service.library.get_site(job["site_id"])
    folder = service.library.root / job["site_id"] / "attempts" / saved["last_attempt"]["id"]
    (folder / "attempt.json").unlink()
    assert service.recover_request(job["site_id"]) == prompt.strip()


def test_retry_admission_respects_other_work_and_idempotency_boundaries(environment, checks_only):
    service = environment.manager()
    original, _, _ = retained_failure(service)
    environment.busy = True
    with pytest.raises(SiteJobError) as error:
        service.retry_checks(original["id"])
    assert error.value.status == 409 and not checks_only
    environment.busy = False
    request_id = str(uuid4())
    job = terminal(service, service.retry_checks(original["id"], request_id=request_id)["id"])
    assert job["state"] == "finished"
    with pytest.raises(SiteJobError) as error:
        service.submit({"prompt": "Different operation", "request_id": request_id}, site_id=original["id"])
    assert error.value.status == 409 and len(checks_only) == 1


def test_retry_status_save_failure_blocks_new_work_and_close_until_persisted(
    environment, checks_only, monkeypatch
):
    service = environment.manager()
    original, _, _ = retained_failure(service)
    save = environment.store.set_setting

    def unavailable(key, value):
        if key.startswith("sites_job:"):
            raise sqlite3.OperationalError("private storage location full")
        save(key, value)

    monkeypatch.setattr(environment.store, "set_setting", unavailable)
    job = service.retry_checks(original["id"])
    service._thread.join(5)
    assert not service._thread.is_alive()
    pending = service.get_job(job["id"])
    assert pending["state"] == "finished" and pending["persistence_pending"]
    assert "private storage location" not in json.dumps(pending)
    assert service.is_busy()
    with pytest.raises(SiteJobError):
        service.retry_checks(original["id"])
    with pytest.raises(RuntimeError, match="saving"):
        service.close()
    monkeypatch.setattr(environment.store, "set_setting", save)
    assert not service.is_busy() and not service.get_job(job["id"]).get("persistence_pending")
