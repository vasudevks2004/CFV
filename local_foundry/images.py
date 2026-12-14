import importlib.util
import json
import os
import sys
import time
from pathlib import Path

from local_foundry.config import ROOT
from local_foundry.events import Cancellation
from local_foundry.ollama import Ollama
from local_foundry.processes import run_process, worker_command
from local_foundry.security import FolderPolicy

IMAGE_MODELS = {
    "sd-turbo": "stabilityai/sd-turbo",
    "flux-klein-4bit": "black-forest-labs/FLUX.2-klein-4B",
    "z-image-turbo": "Tongyi-MAI/Z-Image-Turbo",
}


def generate(
    api: Ollama,
    policy: FolderPolicy,
    prompt: str,
    output: Path,
    cancel: Cancellation,
    model: str = "sd-turbo",
    seed: int = 42,
) -> dict:
    if model not in IMAGE_MODELS:
        raise ValueError("Unknown image model")
    target = policy.path(output)
    if target.exists():
        raise FileExistsError("Choose a new image filename")
    command, environment = worker_command("local_foundry.image_worker")
    external = bool(getattr(sys, "frozen", False))
    if not external and (
        importlib.util.find_spec("torch") is None or importlib.util.find_spec("diffusers") is None
    ):
        raise RuntimeError("Image dependencies are missing. Run scripts/setup-images.ps1 first.")
    cache = Path(os.environ.get("NAADAN_MODEL_HOME", str(ROOT / "models"))) / model
    if not (cache / "model_index.json").is_file():
        raise FileNotFoundError(f"Image weights are not downloaded: {cache}")
    spec = _write_request(target, model, prompt, seed, cache)
    started = time.monotonic()
    with api.lease(None, cancel):
        result = run_process(
            [*command, str(spec)],
            ROOT,
            cancel,
            600,
            {**environment, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
        )
    if result["returncode"]:
        raise RuntimeError(result["output"])
    if not target.is_file():
        raise RuntimeError("Image worker did not produce a file")
    try:
        metrics = json.loads(result["output"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        metrics = {"output": result["output"]}
    return {"path": str(target), "seconds": time.monotonic() - started, "worker": metrics}


def _write_request(target: Path, model: str, prompt: str, seed: int, cache: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    spec = target.with_suffix(".request.json")
    if spec.exists():
        raise FileExistsError(str(spec))
    payload = {
        "model": model,
        "prompt": prompt[:4000],
        "seed": seed,
        "output": str(target),
        "cache": str(cache),
    }
    spec.write_text(json.dumps(payload), encoding="utf-8")
    return spec
