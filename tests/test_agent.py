from local_foundry.agent import Agent
from local_foundry.events import State, Task
from local_foundry.ollama import Ollama
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.tools import Registry


def test_tool_mode_requires_a_tool_and_verifies_written_file(tmp_path, monkeypatch):
    api = Ollama()
    task = Task()
    registry = Registry(FolderPolicy([tmp_path]), Approvals(), task.cancel)
    requests = iter(
        [
            {"tool": "write_file", "arguments": {"path": "hello.txt", "content": "Verified"}},
            {"answer": "The real file contains Verified"},
        ]
    )
    schemas = []

    def structured(model, history, schema, cancel, **kwargs):
        schemas.append(schema)
        return next(requests)

    monkeypatch.setattr(api, "structured", structured)
    answer = Agent(api, registry, lambda action, payload: None).run("test", [], task)
    assert answer == "The real file contains Verified"
    assert all("answer" not in choice.get("properties", {}) for choice in schemas[0]["oneOf"])
    assert (tmp_path / "hello.txt").read_text() == "Verified"
    assert any(event.kind == "tool_result" and "verified_readback" in event.text for event in task.events)
    assert task.state == State.FINISHED
