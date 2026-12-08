"""Explicit resumable download of the official CUDA wheel; verify the index SHA256."""

import argparse
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
NAME = "torch-2.11.0+cu128-cp312-cp312-win_amd64.whl"
INDEX = "https://download.pytorch.org/whl/cu128/torch/"
SHA256_HEX_LENGTH = 64
HTTP_PARTIAL_CONTENT = 206
DOWNLOAD_ATTEMPTS = 3


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.extend(value for key, value in attrs if key == "href" and value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", required=True, action="store_true")
    parser.parse_args()
    with httpx.Client(trust_env=False, timeout=60, follow_redirects=True) as client:
        index = client.get(INDEX)
        index.raise_for_status()
        links = Links()
        links.feed(index.text)
        link = next(value for value in links.links if unquote(urlsplit(value).path).endswith("/" + NAME))
        source = urlsplit(urljoin(INDEX, link))
        if source.scheme != "https" or source.hostname not in {
            "download.pytorch.org",
            "download-r2.pytorch.org",
        }:
            raise RuntimeError("Unexpected wheel host")
        expected = source.fragment.removeprefix("sha256=")
        if len(expected) != SHA256_HEX_LENGTH:
            raise RuntimeError("Official index did not supply a SHA256")
        url = source._replace(fragment="").geturl()
        folder = ROOT / ".runtime/wheels"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / NAME
        partial = target.with_suffix(".whl.part")
        if target.exists():
            current = hashlib.file_digest(target.open("rb"), "sha256").hexdigest()
            if current == expected:
                print(f"Already verified: {target}")
                return
            raise RuntimeError("Existing wheel has a different hash; refusing to overwrite it")
        size = partial.stat().st_size if partial.exists() else 0
        head = client.get(url, headers={"Range": "bytes=0-0"})
        head.raise_for_status()
        total = int(head.headers["Content-Range"].split("/")[-1])

        def fetch(start, end):
            for attempt in range(DOWNLOAD_ATTEMPTS):
                try:
                    response = client.get(url, headers={"Range": f"bytes={start}-{end}"})
                    response.raise_for_status()
                    if response.status_code != HTTP_PARTIAL_CONTENT or not response.headers[
                        "Content-Range"
                    ].startswith(f"bytes {start}-"):
                        raise RuntimeError("Server did not honor the requested byte range")
                    if len(response.content) != end - start + 1:
                        raise RuntimeError("Partial range response")
                    return response.content
                except httpx.HTTPError:
                    if attempt == DOWNLOAD_ATTEMPTS - 1:
                        raise
                    time.sleep(1)
            raise RuntimeError("Download retries exhausted")

        with ThreadPoolExecutor(max_workers=4) as pool:
            while size < total:
                starts = list(range(size, min(size + 32 * 2**20, total), 8 * 2**20))
                futures = [
                    pool.submit(fetch, start, min(start + 8 * 2**20 - 1, total - 1)) for start in starts
                ]
                # Network reads are independent; disk mutations stay sequential and in byte order.
                with partial.open("ab") as output:
                    for future in futures:
                        data = future.result()
                        output.write(data)
                        output.flush()
                        size += len(data)
                print(f"{size / 2**20:.0f} / {total / 2**20:.0f} MB", flush=True)
        with partial.open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != expected:
            raise RuntimeError("SHA256 mismatch; wheel has NOT been installed")
        partial.rename(target)
        print(f"Verified official SHA256 {actual}\n{target}", flush=True)


if __name__ == "__main__":
    main()
