"""Inspect publisher weight sizes without downloading experimental weights or claiming inference."""

import fnmatch
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.config import ROOT


def main():
    import psutil
    from huggingface_hub import HfApi

    reports = []
    for repo in ["black-forest-labs/FLUX.2-klein-4B", "Tongyi-MAI/Z-Image-Turbo"]:
        info = HfApi().model_info(repo, files_metadata=True)
        files = [
            {"path": file.rfilename, "size": file.size}
            for file in info.siblings
            if file.rfilename.endswith(".safetensors")
            and any(
                fnmatch.fnmatch(file.rfilename, pattern)
                for pattern in ["text_encoder/*", "text_encoder_2/*", "transformer/*", "vae/*"]
            )
        ]
        reports.append(
            {
                "model": repo,
                "revision": info.sha,
                "component_weights_bytes": sum(file["size"] or 0 for file in files),
                "files": files,
                "inference_status": "not_benchmarked",
            }
        )
    result = {
        "available_disk_bytes": shutil.disk_usage(ROOT).free,
        "ram_bytes": psutil.virtual_memory().total,
        "available_ram_bytes": psutil.virtual_memory().available,
        "models": reports,
        "combined_component_weights_bytes": sum(report["component_weights_bytes"] for report in reports),
        "note": (
            "Metadata preflight only. No experimental inference, quantization, "
            "speed, quality or memory-fit claim."
        ),
    }
    (ROOT / "artifacts/upgrade-preflight.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
