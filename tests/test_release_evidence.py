import hashlib
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from local_foundry import release_update
from scripts import release_assets
from scripts.release_evidence import generate


def sign_fixture(path: Path, key: Ed25519PrivateKey) -> None:
    files = {
        "naadan.ai.exe": b"fixture",
        "_internal/example.dist-info/METADATA": b"Name: example\nVersion: 1.5\n",
        "_internal/local_foundry/assets/vendor/versions.json": b'{"chart.js":"4.6.2","katex":"0.19.1"}',
        "_internal/local_foundry/assets/vendor/chart/chart.umd.js": b"chart fixture",
    }
    raw = json.dumps(
        {
            "format": 1,
            "app": "naadan.ai",
            "platform": "windows-x86_64",
            "version": "1.2.3",
            "entry": "naadan.ai.exe",
            "files": [
                {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                for name, data in files.items()
            ],
        }
    ).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", raw)
        z.writestr("manifest.sig", key.sign(raw))
        for name, data in files.items():
            z.writestr("payload/" + name, data)


def test_shipped_desktop_apk_and_setup_match_both_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(release_update, "trusted_public_key", lambda: key.public_key().public_bytes_raw())
    desktop = tmp_path / "naadan-ai-desktop-1.2.3.zip"
    sign_fixture(desktop, key)
    apk = tmp_path / "mobile.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("classes.dex", b"sample")
    setup = tmp_path / "naadan.ai Setup.exe"
    setup.write_bytes(b"installer fixture")
    output = tmp_path / "out"
    inputs = [setup, desktop, apk]
    generate("v1.2.3", inputs, output, "a" * 40)
    sums = (output / "SHA256SUMS").read_text().splitlines()
    hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs}
    assert sums == [f"{hashes[name]}  {name}" for name in sorted(hashes)]
    bom = json.loads((output / "sbom.cdx.json").read_bytes())
    assert bom["metadata"]["component"]["properties"][0]["value"] == "a" * 40
    assets = {entry["name"]: entry for entry in bom["components"]}
    assert {name: comp["hashes"][0]["content"] for name, comp in assets.items()} == hashes
    assert assets[apk.name]["components"][0]["hashes"][0]["content"] == hashlib.sha256(b"sample").hexdigest()
    assert {c["purl"] for c in assets[desktop.name]["components"] if "purl" in c} == {
        "pkg:pypi/example@1.5",
        "pkg:npm/chart.js@4.6.2",
    }
    assert bom["compositions"][0]["aggregate"] == "incomplete"


def test_untrusted_release_and_wrong_tag_cannot_emit_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = tmp_path / "naadan-ai-desktop-1.2.3.zip"
    key = Ed25519PrivateKey.generate()
    sign_fixture(desktop, key)
    output = tmp_path / "evidence"
    with pytest.raises(ValueError, match="signature"):
        generate("v1.2.3", [desktop], output)
    monkeypatch.setattr(release_update, "trusted_public_key", lambda: key.public_key().public_bytes_raw())
    with pytest.raises(ValueError, match="agree"):
        generate("v1.2.4", [desktop], output)
    renamed = desktop.rename(tmp_path / "other.zip")
    with pytest.raises(ValueError, match="agree"):
        generate("v1.2.3", [renamed], output)
    assert not output.exists()


def published_event() -> dict[str, Any]:
    return {
        "repository": {"full_name": "example/repo"},
        "action": "published",
        "release": {
            "draft": False,
            "assets": [
                {
                    "id": 12,
                    "name": "Setup.exe",
                    "state": "uploaded",
                    "size": 4,
                    "digest": "sha256:" + hashlib.sha256(b"data").hexdigest(),
                }
            ],
        },
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "../file"),
        ("name", "CON.txt"),
        ("name", "bad\nname"),
        ("size", -1),
        ("digest", None),
        ("digest", "not-a-digest"),
        ("state", "starter"),
        ("id", False),
    ],
)
def test_publication_requires_safe_names_and_complete_metadata(field: str, value: object) -> None:
    event = published_event()
    event["release"]["assets"][0][field] = value
    with pytest.raises(ValueError):
        release_assets.snapshot(event, "example/repo")


def test_wrong_repo_and_ambiguous_download_names_are_refused() -> None:
    event = published_event()
    with pytest.raises(ValueError):
        release_assets.snapshot(event, "elsewhere/repo")
    records = event["release"]["assets"]
    records.append({**records[0], "name": "setup.EXE", "id": 13})
    with pytest.raises(ValueError):
        release_assets.snapshot(event, "example/repo")


def test_download_uses_published_id_and_checks_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    event = tmp_path / "event.json"
    event.write_text(json.dumps(published_event()), encoding="utf-8")
    monkeypatch.setattr(release_assets.shutil, "which", lambda _: "gh")
    data = b"data"

    def fetch(command: list[str], **kwargs: Any) -> None:
        assert command == [
            "gh",
            "api",
            "-H",
            "Accept: application/octet-stream",
            "repos/example/repo/releases/assets/12",
        ]
        kwargs["stdout"].write(data)

    monkeypatch.setattr(subprocess, "run", fetch)
    release_assets.download(event, "example/repo", tmp_path / "ok")
    assert (tmp_path / "ok/Setup.exe").read_bytes() == data
    data = b"edit"
    with pytest.raises(ValueError, match="differ"):
        release_assets.download(event, "example/repo", tmp_path / "changed")


def test_source_only_release_inventories_the_archive(tmp_path: Path) -> None:
    event = published_event()
    event["release"]["assets"] = []
    assert release_assets.snapshot(event, "example/repo") == []
    src = tmp_path / "naadan-ai-source.zip"
    with zipfile.ZipFile(src, "w") as archive:
        archive.writestr("README.md", b"# Project\n")
    output = tmp_path / "out"
    generate("v1.0", [src], output)
    bom = json.loads((output / "sbom.cdx.json").read_bytes())
    assert bom["components"][0]["components"][0]["name"] == "README.md"
    with pytest.raises(FileExistsError):
        generate("v1.0", [src], output)
