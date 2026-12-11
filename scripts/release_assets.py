"""Read GitHub's published release snapshot in CI. Only the download step needs a token."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath


def check_filename(name: str) -> None:
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _().+-]{0,254}", name)
        or name.endswith((".", " "))
        or PureWindowsPath(name).is_reserved()
    ):
        raise ValueError("Release asset names must be portable single filenames.")


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Asset:
    asset_id: int
    name: str
    size: int
    sha256: str

    def verify(self, path: Path) -> None:
        if path.stat().st_size != self.size or file_digest(path) != self.sha256:
            raise ValueError("Downloaded bytes differ from the published release event.")


def snapshot(event: dict, repository: str) -> list[Asset]:
    if (
        not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repository)
        or event["repository"]["full_name"] != repository
        or event["action"] != "published"
        or event["release"]["draft"]
    ):
        raise ValueError("Expected a published release from this repository.")
    assets = []
    for record in event["release"]["assets"]:
        check_filename(record["name"])
        if (
            record["state"] != "uploaded"
            or type(record["id"]) is not int
            or record["id"] <= 0
            or type(record["size"]) is not int
            or record["size"] < 0
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", record.get("digest") or "")
        ):
            raise ValueError("Incomplete asset ID, size or digest in the release event.")
        assets.append(Asset(record["id"], record["name"], record["size"], record["digest"][7:]))
    if len({a.asset_id for a in assets}) != len(assets) or len({a.name.casefold() for a in assets}) != len(
        assets
    ):
        raise ValueError("Expected distinct asset IDs and filenames.")
    return assets


def download(event_file: Path, repository: str, directory: Path) -> None:
    assets = snapshot(json.loads(event_file.read_text(encoding="utf-8")), repository)
    directory.mkdir()
    if not assets:
        return
    gh = shutil.which("gh")
    if not gh:
        raise FileNotFoundError("GitHub CLI is required to fetch release assets.")
    for asset in assets:
        path = directory / asset.name
        with path.open("xb") as stream:
            # Fixed API route, validated repo and numeric ID, no shell; gh handles private asset redirects.
            subprocess.run(  # noqa: S603
                [
                    gh,
                    "api",
                    "-H",
                    "Accept: application/octet-stream",
                    f"repos/{repository}/releases/assets/{asset.asset_id}",
                ],
                stdout=stream,
                check=True,
                timeout=600,
            )
        asset.verify(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path)
    parser.add_argument("repository")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    download(args.event, args.repository, args.directory)
