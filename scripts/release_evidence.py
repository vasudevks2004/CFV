"""Produce offline CycloneDX and SHA-256 evidence for the release files supplied."""

import argparse
import hashlib
import json
import re
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path
from typing import Any

from cyclonedx.schema import SchemaVersion
from cyclonedx.validation.json import JsonValidator
from packageurl import PackageURL

from local_foundry.release_update import MAX_BYTES, MAX_FILES, verify_release
from scripts.release_assets import check_filename, file_digest

Component = dict[str, Any]
MAX_METADATA = 2 * 1024**2
VENDOR = "_internal/local_foundry/assets/vendor/"
VENDOR_ANCHORS = {
    "mermaid": "mermaid/mermaid.esm.min.mjs",
    "chart.js": "chart/chart.umd.js",
    "katex": "katex/katex.min.js",
    "lucide-static": "icons/send.svg",
    "@fontsource/inter": "fonts/inter.woff2",
    "@fontsource/jetbrains-mono": "fonts/jetbrains-mono.woff2",
}


def file_component(name: str, digest: str) -> Component:
    return {"type": "file", "name": name, "hashes": [{"alg": "SHA-256", "content": digest}]}


def library(ecosystem: str, name: str, version: str) -> Component:
    namespace, _, package = name.rpartition("/")
    purl = PackageURL(type=ecosystem, namespace=namespace or None, name=package, version=version)
    return {"type": "library", "name": name, "version": version, "purl": purl.to_string()}


def small_member(archive: zipfile.ZipFile, path: str) -> bytes:
    if archive.getinfo(path).file_size > MAX_METADATA:
        raise ValueError("Release dependency metadata exceeds the size limit.")
    return archive.read(path)


def desktop_inventory(path: Path, tag: str) -> list[Component]:
    manifest = verify_release(path)
    version = manifest["version"]
    if tag not in (version, f"v{version}") or path.name != f"naadan-ai-desktop-{version}.zip":
        raise ValueError("The desktop filename, signed version and release tag must agree.")
    records = {item["path"]: item["sha256"] for item in manifest["files"]}
    components = [file_component(name, digest) for name, digest in sorted(records.items())]
    with zipfile.ZipFile(path) as archive:
        for name in sorted(records):
            if name.endswith(".dist-info/METADATA"):
                meta = BytesHeaderParser().parsebytes(small_member(archive, "payload/" + name))
                if meta["Name"] and meta["Version"]:
                    components.append(library("pypi", meta["Name"], meta["Version"]))
        catalog = VENDOR + "versions.json"
        if catalog in records:
            versions = json.loads(small_member(archive, "payload/" + catalog))
            for package, anchor in sorted(VENDOR_ANCHORS.items()):
                if VENDOR + anchor in records and isinstance(versions.get(package), str):
                    components.append(library("npm", package, versions[package]))
    return components


def archive_inventory(path: Path) -> list[Component]:
    components = []
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_FILES or sum(entry.file_size for entry in entries) > MAX_BYTES:
            raise ValueError("Archive exceeds the release inventory limits.")
        seen = set()
        for entry in sorted(entries, key=lambda item: item.filename):
            if entry.is_dir():
                continue
            if entry.filename in seen:
                raise ValueError("A release archive contains a duplicate file.")
            seen.add(entry.filename)
            digest = hashlib.sha256()
            with archive.open(entry) as member:
                while chunk := member.read(1024 * 1024):
                    digest.update(chunk)
            components.append(file_component(entry.filename, digest.hexdigest()))
    return components


def generate(tag: str, assets: list[Path], output: Path, commit: str | None = None) -> None:
    if not tag or not assets:
        raise ValueError("A release tag and at least one asset are required.")
    names = {asset.name.casefold() for asset in assets}
    if len(names) != len(assets) or names.intersection({"sha256sums", "sbom.cdx.json"}):
        raise ValueError("Release filenames collide with each other or the evidence outputs.")
    root: Component = {"type": "application", "name": "naadan.ai", "version": tag}
    if commit is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("Invalid release commit.")
        root["properties"] = [{"name": "naadan.ai:source-commit", "value": commit}]
    components = []
    checksums = []
    for asset in sorted(assets, key=lambda item: item.name):
        check_filename(asset.name)
        digest = file_digest(asset)
        component = file_component(asset.name, digest)
        desktop = asset.name.lower().startswith("naadan-ai-desktop-") and asset.suffix.lower() == ".zip"
        if not desktop and asset.suffix.lower() == ".zip":
            with zipfile.ZipFile(asset) as archive:
                desktop = (
                    "manifest.sig" in archive.NameToInfo or "payload/naadan.ai.exe" in archive.NameToInfo
                )
        if desktop:
            component["components"] = desktop_inventory(asset, tag)
        elif asset.suffix.lower() in {".apk", ".zip"}:
            component["components"] = archive_inventory(asset)
        components.append(component)
        checksums.append(f"{digest}  {asset.name}\n")
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {"component": root},
        "components": components,
        "compositions": [{"aggregate": "incomplete"}],
    }
    serialized = json.dumps(bom, ensure_ascii=True, indent=2) + "\n"
    if JsonValidator(SchemaVersion.V1_6).validate_str(serialized) is not None:
        raise ValueError("The release SBOM failed CycloneDX 1.6 schema validation.")
    output.mkdir(parents=True, exist_ok=False)
    (output / "sbom.cdx.json").write_bytes(serialized.encode())
    (output / "SHA256SUMS").write_bytes("".join(checksums).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--commit")
    parser.add_argument("assets", type=Path, nargs="+")
    args = parser.parse_args()
    generate(args.tag, args.assets, args.output, args.commit)
