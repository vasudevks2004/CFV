"""Generation state cannot accidentally use an unstarted attempt path."""

from types import SimpleNamespace

import pytest

from local_foundry.events import Task
from local_foundry.site_build_state import BuildState


def test_build_state_requires_a_started_attempt_before_exposing_paths(tmp_path) -> None:
    state = BuildState(SimpleNamespace(), "site", "request", Task())
    with pytest.raises(RuntimeError, match="not started"):
        _ = state.folder
    with pytest.raises(RuntimeError, match="not started"):
        _ = state.identifier
    state.attempt_folder = tmp_path
    state.attempt_id = "attempt"
    assert state.folder == tmp_path and state.identifier == "attempt"
