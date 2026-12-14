"""Real image generation through the validated registry, with an active LLM unloaded first."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.benchmark import active_adapters
from local_foundry.config import ROOT, Config
from local_foundry.events import Cancellation
from local_foundry.ollama import Ollama
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.telemetry import PeakSampler, sample
from local_foundry.tools import Registry


def main():
    config = Config()
    config.prepare()
    api = Ollama("http://127.0.0.1:11435")
    cancel = Cancellation()
    registry = Registry(FolderPolicy([config.project_root]), Approvals(), cancel, api)
    output = config.project_root / "images" / f"verified-sd-turbo-{time.time_ns()}.png"
    report = {"passed": False, "offline_verified": not active_adapters(), "before": sample()}
    peaks = None
    try:
        list(api.stream("qwen3.5:4b", [{"role": "user", "content": "Say ready."}], cancel))
        report["language_model_before_image"] = api.get("/api/ps")
        with PeakSampler() as peaks:
            report["result"] = registry.dispatch(
                {
                    "tool": "generate_image",
                    "arguments": {
                        "prompt": (
                            "A friendly small green robot in a quiet art studio, "
                            "soft warm light, detailed illustration"
                        ),
                        "output": str(output),
                        "model": "sd-turbo",
                    },
                },
                source="model",
            )
        report["passed"] = output.is_file()
    except Exception as exc:
        report["error"] = str(exc)
    finally:
        if peaks:
            report["peaks"] = peaks.peaks
        report["after"] = sample()
        report["language_models_after_image"] = api.get("/api/ps")
        api.unload()
    (ROOT / "artifacts/image-diagnostic.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
