"""Bounded parallel reads; ordered resumable writes; mandatory publisher SHA256."""

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

SHA256_HEX_LENGTH = 64
HTTP_PARTIAL_CONTENT = 206
DOWNLOAD_ATTEMPTS = 3


def download_ranges(client: httpx.Client, url: str, target: Path, total: int, expected: str) -> None:
    if len(expected) != SHA256_HEX_LENGTH:
        raise ValueError("A publisher SHA256 is required")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() == expected:
                print(f"Already verified: {target.name}", flush=True)
                return
        raise RuntimeError(f"Existing file hash differs: {target.name}")
    partial = target.with_suffix(target.suffix + ".part")
    size = partial.stat().st_size if partial.exists() else 0

    def fetch(start, end):
        for attempt in range(DOWNLOAD_ATTEMPTS):
            try:
                response = client.get(url, headers={"Range": f"bytes={start}-{end}"})
                response.raise_for_status()
                if response.status_code != HTTP_PARTIAL_CONTENT or not response.headers.get(
                    "Content-Range", ""
                ).startswith(f"bytes {start}-"):
                    raise RuntimeError("Server did not honor requested byte range")
                if len(response.content) != end - start + 1:
                    raise RuntimeError("Incomplete range response")
                return response.content
            except httpx.HTTPError:
                if attempt == DOWNLOAD_ATTEMPTS - 1:
                    raise
                time.sleep(1)
        raise RuntimeError("Download retry limit reached")

    with ThreadPoolExecutor(max_workers=16) as pool:
        while size < total:
            starts = range(size, min(size + 128 * 2**20, total), 8 * 2**20)
            futures = [pool.submit(fetch, start, min(start + 8 * 2**20 - 1, total - 1)) for start in starts]
            with partial.open("ab") as output:
                for future in futures:
                    data = future.result()
                    output.write(data)
                    output.flush()
                    size += len(data)
            print(f"{target.name}: {size / 2**20:.0f}/{total / 2**20:.0f} MB", flush=True)
    with partial.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise RuntimeError(f"Publisher SHA256 mismatch: {target.name}")
    partial.rename(target)
    print(f"Verified {target.name}: {actual}", flush=True)
