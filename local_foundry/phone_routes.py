from __future__ import annotations

import base64
import hashlib
import re
from typing import TYPE_CHECKING

from local_foundry.answer_preferences import (
    get_preferences,
    set_preferences,
)
from local_foundry.branding import APP_NAME
from local_foundry.cancellation_worker import start as cancel_async
from local_foundry.security import PolicyError
from local_foundry.site_jobs import SiteJobError, canonical_id

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

from local_foundry.phone_models import MAX_PHONE_REQUEST_BYTES, _APIError


def _status(self: MobileBridge) -> dict:
    status = {
        "name": APP_NAME,
        "model": self.config.model,
        "connected": True,
        "busy": self.is_busy() or self.desktop_busy(),
    }
    if self.runtime_status:
        status.update(self.runtime_status())
    return status


def _conversations(self: MobileBridge) -> dict:
    return {"conversations": self.store.rows("SELECT id,title FROM conversations ORDER BY id DESC LIMIT 50")}


def _route(
    self: MobileBridge, method: str, path: str, body: dict | None, *, expected_generation: int | None = None
) -> tuple[int, dict]:
    sites = path == "/v1/sites" or path.startswith(("/v1/sites/", "/v1/site-jobs/"))
    with self._lock:
        if not self._token:
            raise _APIError(503, "Phone access is stopping. Pair again after it is enabled.")
        if expected_generation is not None and expected_generation != self._credential_generation:
            raise _APIError(401, "The phone credential changed. Copy a fresh laptop connection code.")
        if not (method == "GET" and sites):
            return _route_locked(self, method, path, body)
    # Library and storage have their own locks. Never hold task admission while
    # validating files, compressing ZIP data or encoding a large read result.
    return self._route_sites(method, path, body)


def _route_locked(self: MobileBridge, method: str, path: str, body: dict | None) -> tuple[int, dict]:
    if method == "GET" and path == "/v1/status":
        return 200, _status(self)
    if path == "/v1/sites" or path.startswith(("/v1/sites/", "/v1/site-jobs/")):
        return self._route_sites(method, path, body)
    if method == "GET" and path == "/v1/conversations":
        return 200, _conversations(self)
    if method == "GET" and path == "/v1/preferences":
        return 200, get_preferences(self.store)
    preference_match = re.fullmatch(r"/v1/conversations/([1-9][0-9]{0,17})/preferences", path)
    if method == "GET" and preference_match:
        try:
            return 200, get_preferences(self.store, int(preference_match[1]))
        except LookupError:
            raise _APIError(404, "This conversation was not found.") from None
    if method == "POST" and path == "/v1/preferences":
        return self._set_preferences(body or {})
    match = re.fullmatch(r"/v1/conversations/([1-9][0-9]{0,17})", path)
    if method == "GET" and match:
        return 200, self._conversation(int(match[1]))
    if method == "DELETE" and match:
        if self.is_busy() or self.desktop_busy():
            raise _APIError(409, "Finish or stop the current task before deleting a conversation.")
        conversation = int(match[1])
        if not self.delete_conversation(conversation):
            raise _APIError(404, "This conversation was not found.")
        return 200, {"deleted": True, "id": conversation}
    if method == "POST" and path == "/v1/chat":
        return self._new_job(body or {})
    match = re.fullmatch(r"/v1/jobs/([0-9a-f-]{36})(/stop)?", path)
    if match:
        job = self._jobs.get(match[1])
        if job is None:
            row = self.store.phone_job(job_id=match[1])
            if row is None:
                raise _APIError(404, "This phone request is no longer available.")
            job = self._saved_job(row)
            self._cache_job(job)
        if method == "GET" and not match[2]:
            return 200, self._public_job(job)
        if method == "POST" and match[2]:
            if body:
                raise _APIError(400, "Stop does not accept additional arguments.")
            # Stop outside the state lock because closing a response may block.
            cancel_async(job.cancel, self.indicator, name="naadan-phone-stop")
            return 200, self._public_job(job)
    raise _APIError(404, "This phone API path is not available.")


def _export_bundle(
    self: MobileBridge, identifier: str, version_id: str | None, action: str
) -> tuple[int, dict]:
    record = self.sites.library.get_site(identifier)
    selected = version_id or record.get("current_version_id")
    if selected is None:
        raise SiteJobError(404, "This site does not have a checked saved version yet.")
    if action == "bundle":
        return 200, {
            "site_id": identifier,
            "version_id": selected,
            "files": self.sites.library.get_bundle(identifier, selected),
        }
    data = self.sites.library.export_zip(identifier, selected)
    if len(data) > MAX_PHONE_REQUEST_BYTES:
        raise SiteJobError(413, "This site export exceeds the size limit.")
    return 200, {
        "filename": "naadan-site-" + identifier[:8] + ".zip",
        "media_type": "application/zip",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "data_base64": base64.b64encode(data).decode("ascii"),
    }


def _site_request(self: MobileBridge, method: str, path: str, body: dict | None) -> tuple[int, dict] | None:
    if path == "/v1/sites":
        if method == "GET":
            return 200, {"sites": self.sites.library.list_sites()}
        if method == "POST":
            return 202, {"job": self.sites.submit(body or {})}
    job_match = re.fullmatch(r"/v1/site-jobs/([0-9a-f-]{36})(/cancel)?", path)
    if job_match:
        identifier = canonical_id(job_match[1])
        if method == "GET" and not job_match[2]:
            return 200, {"job": self.sites.get_job(identifier)}
        if method == "POST" and job_match[2]:
            if body:
                raise SiteJobError(400, "Cancel does not accept extra fields.")
            return 200, {"job": self.sites.cancel(identifier)}
    return None


def _route_sites(self: MobileBridge, method: str, path: str, body: dict | None) -> tuple[int, dict]:
    try:
        result = _site_request(self, method, path, body)
        if result is not None:
            return result
        match = re.fullmatch(
            r"/v1/sites/([0-9a-f-]{36})(?:/(revisions|restore|bundle|export|versions/([0-9a-f-]{36})/(bundle|export)))?",
            path,
        )
        if match:
            identifier = canonical_id(match[1])
            action = match[4] or match[2]
            version_id = canonical_id(match[3]) if match[3] else None
            if method == "GET" and action is None:
                return 200, {"site": self.sites.library.get_site(identifier)}
            if method == "POST" and action == "revisions":
                return 202, {"job": self.sites.submit(body or {}, site_id=identifier)}
            if method == "POST" and action == "restore":
                if not body or set(body) != {"version_id"}:
                    raise SiteJobError(400, "Choose one saved version to restore.")
                if self.is_busy() or self.desktop_busy():
                    raise SiteJobError(409, "Finish or stop the active task before restoring a site version.")
                restored = self.sites.library.restore_version(identifier, canonical_id(body["version_id"]))
                self.changed()
                return 200, {"site": restored}
            if method == "GET" and action in {"bundle", "export"}:
                return _export_bundle(self, identifier, version_id, action)
        raise SiteJobError(404, "This Sites API path is not available.")
    except SiteJobError as exc:
        raise _APIError(exc.status, str(exc)) from None
    except (FileNotFoundError, LookupError):
        raise _APIError(404, "This site or saved version was not found.") from None
    except PolicyError:
        raise _APIError(
            400, "This site contains a linked or protected file and cannot be opened safely."
        ) from None
    except ValueError as exc:
        raise _APIError(400, str(exc)[:300]) from None
    except RuntimeError as exc:
        raise _APIError(409, str(exc)[:300]) from None


def _set_preferences(self: MobileBridge, body: dict) -> tuple[int, dict]:
    if set(body) - {"conversation_id", "profile", "use_for_new_chats"} or "profile" not in body:
        raise _APIError(400, "Choose valid answer preferences.")
    if self.is_busy() or self.desktop_busy():
        raise _APIError(409, "Finish or stop the current task before changing answer preferences.")
    conversation = body.get("conversation_id")
    if conversation is not None and (type(conversation) is not int or not 0 < conversation < 2**63):
        raise _APIError(400, "Choose a valid conversation identifier.")
    try:
        result = set_preferences(
            self.store, conversation, body["profile"], body.get("use_for_new_chats", False)
        )
    except LookupError:
        raise _APIError(404, "This conversation was not found.") from None
    except ValueError:
        raise _APIError(400, "Choose valid answer preferences.") from None
    self.changed()
    return 200, result
