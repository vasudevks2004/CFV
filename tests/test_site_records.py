"""A public draft has no error until an attempt actually has a failure."""

import pytest

from local_foundry.sites import SiteLibrary


@pytest.mark.parametrize("attempt", [None, {"id": "attempt", "status": "building", "error": ""}])
def test_public_draft_without_an_error_preserves_its_empty_state(attempt) -> None:
    record = {
        "id": "site",
        "title": "Draft",
        "description": "",
        "created_at": "fixture",
        "updated_at": "fixture",
        "current_version_id": None,
        "status": "draft",
        "versions": [],
        "last_attempt": attempt,
    }
    public = SiteLibrary._public(record)
    assert public["last_attempt"] == attempt
