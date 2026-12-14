"""Control benchmark inputs and measurements without running a model or GPU."""

from local_foundry import benchmark


class FixtureSampler:
    def __init__(self):
        self.peaks = {"system_ram_mb": 123.0}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


class FixtureAPI:
    def __init__(self, _url):
        self.context = 4096
        self.calls = []
        self.failure = None

    def get(self, path):
        self.calls.append(("get", path))
        if path == "/api/version":
            return {"version": "controlled-version"}
        if path == "/api/tags":
            return {"models": [{"name": "controlled-model"}]}
        return {
            "models": [
                {
                    "name": "controlled-model",
                    "size": 10,
                    "size_vram": 10,
                    "context_length": self.context,
                }
            ]
        }

    def unload(self):
        self.calls.append(("unload",))

    def stream(self, _model, messages, _cancel, context=4096):
        prompt = messages[-1]["content"]
        self.calls.append(("stream", prompt, context))
        if self.failure is not None:
            raise self.failure
        if prompt == "Say ready.":
            self.context = context
        expression = next(
            (reference for task, reference, _pairs in benchmark.CODE_CASES if task in prompt), ""
        )
        yield {
            "message": {"content": expression},
            "load_duration": 1_000_000_000,
            "eval_count": 10,
            "eval_duration": 2_000_000_000,
        }

    def structured(self, _model, messages, _schema, _cancel):
        prompt = messages[-1]["content"]
        _prompt, tool, path = next(row for row in benchmark.TOOL_CASES if row[0] == prompt)
        arguments = {"path": path}
        if tool == "write_file":
            arguments["content"] = "hello"
        return {"tool": tool, "arguments": arguments}


def install_fixture(monkeypatch, failure=None):
    api = FixtureAPI("http://127.0.0.1:11434")
    api.failure = failure
    monkeypatch.setattr(benchmark, "active_adapters", lambda: [])
    monkeypatch.setattr(benchmark, "Ollama", lambda _url: api)
    monkeypatch.setattr(benchmark, "PeakSampler", FixtureSampler)
    return api


def test_controlled_trial_preserves_context_metrics_scores_and_offline_pin(tmp_path, monkeypatch):
    api = install_fixture(monkeypatch)
    report = benchmark.run(tmp_path, "http://127.0.0.1:11434", ["controlled-model"], [2048, 4096])
    row = report["rows"][0]
    assert report["offline_verified"] is True
    assert row["status"] == "measured"
    assert row["load_seconds"] == 1 and row["tokens_per_second"] == 5
    assert [entry["requested"] for entry in row["contexts"]] == [2048, 4096]
    assert row["tool_success"] == row["coding_success"] == 1
    assert row["system_ram_mb"] == 123
    assert report["lineup"] == {"primary": "controlled-model", "context": 4096}
    assert (tmp_path / "ollama-version.lock").read_text() == "controlled-version"
    assert (tmp_path / "benchmark.csv").is_file()
    assert api.calls[-1] == ("unload",)


def test_expected_runtime_failure_keeps_partial_measurement_and_unloads(tmp_path, monkeypatch):
    api = install_fixture(monkeypatch, RuntimeError("Controlled model capacity failure"))
    report = benchmark.run(tmp_path, "http://127.0.0.1:11434", ["controlled-model"], [2048])
    assert report["rows"][0]["status"] == "failed"
    assert report["rows"][0]["error"] == "Controlled model capacity failure"
    assert report["rows"][0]["system_ram_mb"] == 123
    assert report["lineup"] is None
    assert not (tmp_path / "ollama-version.lock").exists()
    assert [call for call in api.calls if call[0] == "unload"] == [("unload",), ("unload",)]
