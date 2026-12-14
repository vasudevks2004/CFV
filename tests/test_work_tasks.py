import json

import pytest

from local_foundry.events import Cancellation, Cancelled
from local_foundry.work_tasks import WorkRunner


class DraftAPI:
    def __init__(self):
        self.calls = []

    def structured(self, model, messages, schema, cancel, **kwargs):
        cancel.check()
        self.calls.append(("plan", model, messages))
        return {
            "steps": [
                {"title": "Outline", "instruction": "Create an outline"},
                {"title": "Draft", "instruction": "Write the draft"},
            ]
        }

    def stream(self, model, messages, cancel, context):
        self.calls.append(("step", model, messages))
        yield {"message": {"content": "A useful "}}
        cancel.check()
        yield {"message": {"content": "draft."}}


def test_work_plans_completes_steps_and_saves_actual_artifacts(tmp_path):
    api = DraftAPI()
    progress, partials = [], []
    result = WorkRunner(api, "local-model", 4096, tmp_path).run(
        "Write a proposal", Cancellation(), progress=progress.append, text=partials.append
    )
    assert [kind for kind, _, _ in api.calls] == ["plan", "step", "step"]
    assert all(step["state"] == "finished" for step in progress[-1])
    assert partials[-1] == result
    assert all(right.startswith(left) for left, right in zip(partials, partials[1:], strict=False))
    folder = next((tmp_path / "work").iterdir())
    assert json.loads((folder / "plan.json").read_text())["steps"][0]["title"] == "Outline"
    assert (folder / "step-1.md").exists()
    assert (folder / "step-2.md").exists()
    assert "A useful draft." in (folder / "result.md").read_text()
    assert str(folder.name) in result


def test_work_cancellation_does_not_publish_saved_completion(tmp_path):
    api = DraftAPI()
    cancel = Cancellation()
    progress = []

    def stop_after_text(content):
        cancel.stop()

    with pytest.raises(Cancelled):
        WorkRunner(api, "local-model", 4096, tmp_path).run(
            "Write a proposal", cancel, progress=progress.append, text=stop_after_text
        )
    assert not list(tmp_path.rglob("result.md"))
    assert progress[-1][-1]["state"] != "finished"


def test_work_rejects_unsafe_identifiers_before_creating_files(tmp_path):
    with pytest.raises(ValueError):
        WorkRunner(DraftAPI(), "local", 4096, tmp_path).run("Hi", Cancellation(), identifier="../../outside")
    assert list(tmp_path.iterdir()) == []
