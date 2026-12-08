"""Explicit download fallback for Windows connections that stall on full-file CDN transfers."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from download_utils import download_ranges


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", required=True, action="store_true")
    parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "0"
    from huggingface_hub import HfApi, get_hf_file_metadata, hf_hub_download, hf_hub_url

    repo = "stabilityai/sd-turbo"
    root = Path(__file__).resolve().parents[1] / "models/sd-turbo"
    info = HfApi().model_info(repo)
    revision = info.sha
    filenames = [
        file.rfilename
        for file in info.siblings
        if file.rfilename.endswith((".json", ".txt", ".md", ".fp16.safetensors"))
        or file.rfilename.startswith("LICENSE")
    ]
    manifest = {"repo": repo, "revision": revision, "files": []}
    with httpx.Client(trust_env=False, follow_redirects=True, timeout=90) as client:
        for filename in filenames:
            metadata = get_hf_file_metadata(hf_hub_url(repo, filename, revision=revision))
            if metadata.size is None or not metadata.location:
                raise RuntimeError("Publisher did not return a size and URL")
            host = urlsplit(metadata.location).hostname or ""
            if not (
                host == "huggingface.co" or host.endswith((".huggingface.co", ".hf.co", ".xethub.hf.co"))
            ):
                raise RuntimeError("Unexpected model download host")
            if filename.endswith(".safetensors"):
                print("ONLINE · downloading " + filename, flush=True)
                download_ranges(client, metadata.location, root / filename, metadata.size, metadata.etag)
            else:
                hf_hub_download(repo, filename, revision=revision, local_dir=root)
            manifest["files"].append({"path": filename, "size": metadata.size, "etag": metadata.etag})
    (root / "download-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("SD-Turbo publisher revision and weights verified.", flush=True)


if __name__ == "__main__":
    main()
