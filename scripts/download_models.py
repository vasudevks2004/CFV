"""One-time, user-triggered network downloads. Never imported by the application."""

import argparse
import fnmatch
import json
import os
import shutil
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.config import CANDIDATES, ROOT
from local_foundry.images import IMAGE_MODELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--models", nargs="*", choices=CANDIDATES, default=[])
    parser.add_argument("--image", choices=list(IMAGE_MODELS))
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "0"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from local_foundry.ollama import Ollama

    api = Ollama(args.url)  # Loopback endpoint validation.
    for model in args.models:
        print(f"ONLINE · downloading {model}", flush=True)
        with httpx.stream(
            "POST",
            api.url + "/api/pull",
            json={"model": model, "stream": True},
            trust_env=False,
            timeout=1800,
        ) as response:
            response.raise_for_status()
            last = ""
            for line in response.iter_lines():
                event = json.loads(line)
                if event.get("error"):
                    raise RuntimeError(event["error"])
                status = event.get("status", "")
                if status != last:
                    print(status, flush=True)
                    last = status
    if args.image:
        from huggingface_hub import HfApi, snapshot_download

        print(f"ONLINE · downloading {IMAGE_MODELS[args.image]}", flush=True)
        allowed = None
        if args.image == "sd-turbo":
            allowed = ["*.json", "*.txt", "*.md", "LICENSE*", "*.fp16.safetensors", "tokenizer/*"]
        else:
            allowed = [
                "model_index.json",
                "scheduler/*",
                "tokenizer/*",
                "tokenizer_2/*",
                "text_encoder/*",
                "text_encoder_2/*",
                "transformer/*",
                "vae/*",
                "README.md",
                "LICENSE*",
            ]
        info = HfApi().model_info(IMAGE_MODELS[args.image], files_metadata=True)
        needed = sum(
            file.size or 0
            for file in info.siblings
            if any(fnmatch.fnmatch(file.rfilename, pattern) for pattern in allowed)
            and not file.rfilename.endswith((".bin", ".onnx", ".msgpack", ".h5", ".ckpt"))
            and not (ROOT / "models" / args.image / file.rfilename).is_file()
        )
        free = shutil.disk_usage(ROOT).free
        if needed + 4 * 2**30 > free:
            raise RuntimeError(
                f"Download needs {needed / 2**30:.1f} GiB plus a 4 GiB reserve; "
                f"only {free / 2**30:.1f} GiB is free. No weights were deleted."
            )
        snapshot_download(
            IMAGE_MODELS[args.image],
            local_dir=ROOT / "models" / args.image,
            revision=info.sha,
            allow_patterns=allowed,
            ignore_patterns=["*.bin", "*.onnx", "*.msgpack", "*.h5", "*.ckpt"],
        )
    print("Downloads complete. Runtime makes no model downloads.")


if __name__ == "__main__":
    main()
