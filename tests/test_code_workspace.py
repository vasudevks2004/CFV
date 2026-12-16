"""Source-only Code generation, including its refusal and filesystem boundaries."""

import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from local_foundry.controllers.code_workspace import MAX_FILE_BYTES, parse_files, run_code
from local_foundry.events import Cancelled, Task


def _response(*paths):
    return json.dumps({"files": [{"path": path, "content": "print('hello')\n"} for path in paths]})


class FakeModel:
    def __init__(self, payload, *, done=True):
        self.payload = payload
        self.done = done
        self.calls = []

    def stream(self, model, messages, cancel, context, *, schema):
        self.calls.append((model, messages, context, schema))
        size = len(self.payload) // 2
        yield {"message": {"content": self.payload[:size]}}
        yield {"message": {"content": self.payload[size:]}, "done": self.done}


@pytest.fixture
def config(tmp_path):
    return SimpleNamespace(model="test-local", project_root=tmp_path, context=2048)


def test_code_creates_verified_fresh_source_only_workspace(config):
    api = FakeModel(_response("main.py", "lib/helper.py", "README.md"))
    first = run_code(api, config, "Make a greeting utility", Task())
    second = run_code(api, config, "Make a different greeting utility", Task())
    folder = Path(first["folder"])
    assert folder.parent == config.project_root / "code"
    assert isinstance(UUID(folder.name), UUID)
    assert folder != Path(second["folder"])
    assert "Nothing was run or published" in first["text"]
    assert (folder / "main.py").read_bytes() == b"print('hello')\n"
    assert (folder / "lib/helper.py").is_file()
    assert {path.name for path in folder.iterdir()} == {"main.py", "README.md", "lib"}
    assert api.calls[0][1][-1] == {"role": "user", "content": "Make a greeting utility"}
    assert api.calls[0][3]["additionalProperties"] is False


@pytest.mark.parametrize(
    "paths",
    [
        ("../outside.py",),
        ("C:/tmp/x.py",),
        ("C:foo.py",),
        ("sub\\main.py",),
        ("/main.py",),
        ("./main.py",),
        ("main.py:secret",),
        ("foo//main.py",),
        ("foo /main.py",),
        ("NUL.py",),
        ("a/COM1.txt",),
        ("cafe\u00e9.py",),
        ("setup.ps1",),
        (".hidden.py",),
        ("hello.py", "HELLO.PY"),
        ("main.py", "main.py/other.py"),
        ("lib/main.py", "LIB/util.py"),
        ("README.md",),
    ],
)
def test_invalid_or_out_of_scope_names_never_create_files(config, paths):
    with pytest.raises(ValueError):
        run_code(FakeModel(_response(*paths)), config, "Build a source-only app", Task())
    assert not (config.project_root / "code").exists()


def test_validation_rejects_invalid_json_controls_duplicate_keys_and_large_text():
    with pytest.raises(ValueError):
        parse_files('{"files":[],"files":[]}')
    with pytest.raises(ValueError):
        parse_files("Here is some markdown: " + _response("main.py"))
    with pytest.raises(ValueError):
        parse_files(json.dumps({"files": [{"path": "main.py", "content": "a\x00b"}]}))
    with pytest.raises(ValueError):
        parse_files(json.dumps({"files": [{"path": "main.py", "content": "x" * (MAX_FILE_BYTES + 1)}]}))


def test_interrupted_or_cancelled_model_does_not_create_workspace(config):
    task = Task()
    with pytest.raises(ValueError, match="stopped before"):
        run_code(FakeModel(_response("main.py"), done=False), config, "Build a model", task)
    cancelled = Task()
    cancelled.cancel.stop()
    with pytest.raises(Cancelled):
        run_code(FakeModel(_response("main.py")), config, "Build a model", cancelled)
    assert not (config.project_root / "code").exists()
