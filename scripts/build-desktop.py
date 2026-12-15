"""Build a self-contained desktop and a signed, non-destructive per-user installer."""

import argparse
import base64
import hashlib
import importlib.metadata
import json
import subprocess
import sys
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent


def stage_workers(work: Path) -> Path:
    """Bundle the isolated helpers and their local dependencies for the external interpreter."""
    tools = work / "tool-runtime/local_foundry"
    tools.mkdir(parents=True, exist_ok=True)
    for name in ("__init__.py", "image_worker.py", "browser_worker.py", "telemetry.py", "diagnostics.py"):
        (tools / name).write_bytes((ROOT / "local_foundry" / name).read_bytes())
    return tools.parent


def signing_key() -> Ed25519PrivateKey:
    import win32crypt

    folder = ROOT / "data/desktop-signing"
    folder.mkdir(parents=True, exist_ok=True)
    protected = folder / "release-key.dpapi"
    public_path = ROOT / "scripts/desktop-release-public.key"
    if protected.exists():
        raw = win32crypt.CryptUnprotectData(protected.read_bytes(), None, None, None, 0)[1]
        key = Ed25519PrivateKey.from_private_bytes(raw)
    else:
        if public_path.exists():
            raise RuntimeError(
                "The release signing identity is missing. Restore it instead of replacing the trusted key."
            )
        key = Ed25519PrivateKey.generate()
        raw = key.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
        )
        protected.write_bytes(
            win32crypt.CryptProtectData(raw, "naadan.ai release signing", None, None, None, 1)
        )
    public = (
        base64.b64encode(
            key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        )
        + b"\n"
    )
    if public_path.exists() and public_path.read_bytes().strip() != public.strip():
        raise RuntimeError("The protected release key does not match the trusted public anchor.")
    if not public_path.exists():
        public_path.write_bytes(public)
    return key


def build(version: str, skip_app: bool = False, skip_setup: bool = False) -> Path:
    lock = json.loads((ROOT / "scripts/desktop-build.lock.json").read_text())
    for package, expected in [("PyInstaller", lock["pyinstaller"]), ("PySide6", lock["pyside6"])]:
        if importlib.metadata.version(package) != expected:
            raise RuntimeError(f"{package} must match desktop-build.lock.json ({expected}).")
    sys.path.insert(0, str(ROOT))
    from local_foundry.release_update import VERSION, verify_release

    if not VERSION.fullmatch(version):
        raise ValueError("Choose a semantic release version.")
    key = signing_key()
    work = ROOT / ".runtime/desktop-build"
    output = ROOT / "dist"
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(exist_ok=True)
    common = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--paths",
        str(ROOT),
        "--workpath",
        str(work / "work"),
        "--specpath",
        str(work),
        "--distpath",
        str(output),
        "--add-data",
        f"{ROOT / 'scripts/desktop-release-public.key'};scripts",
    ]
    if not skip_app:
        command = [
            *common,
            "--onedir",
            "--windowed",
            "--name",
            "naadan.ai",
            "--icon",
            str(ROOT / "local_foundry/assets/brand/naadan.ico"),
            "--add-data",
            f"{ROOT / 'local_foundry/assets'};local_foundry/assets",
            "--add-data",
            f"{ROOT / 'templates'};templates",
            "--add-data",
            f"{ROOT / 'scripts/phone-network.ps1'};scripts",
            "--collect-submodules",
            "pygments.lexers",
            "--hidden-import",
            "win32timezone",
            "--hidden-import",
            "PySide6.QtWebEngineWidgets",
            "--hidden-import",
            "PySide6.QtSvg",
            "--hidden-import",
            "PySide6.QtNetwork",
            "--hidden-import",
            "win32com.shell.shell",
            "--hidden-import",
            "win32com.shell.shellcon",
            "--hidden-import",
            "win32com.propsys.propsys",
            "--hidden-import",
            "win32com.propsys.pscon",
        ]
        for name in [
            "torch",
            "torchvision",
            "torchaudio",
            "diffusers",
            "transformers",
            "accelerate",
            "huggingface_hub",
            "bitsandbytes",
            "playwright",
            "pytest",
            "matplotlib",
            "numpy",
            "scipy",
            "pandas",
            "sympy",
            "IPython",
            "notebook",
            "tensorboard",
            "triton",
        ]:
            command.extend(["--exclude-module", name])
        if (output / "naadan-ai-android.apk").is_file():
            command.extend(["--add-data", f"{output / 'naadan-ai-android.apk'};dist"])
        tools = stage_workers(work)
        command.extend(["--add-data", f"{tools};tool-runtime", str(ROOT / "scripts/desktop_entry.py")])
        # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
        subprocess.run(command, check=True, cwd=ROOT)  # noqa: S603
    if not skip_setup:
        setup_entry = work / "setup_entry.py"
        setup_entry.write_text(
            "from local_foundry.release_update import setup_main\nraise SystemExit(setup_main())\n",
            encoding="utf-8",
        )
        # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
        subprocess.run(  # noqa: S603
            [
                *common,
                "--onefile",
                "--windowed",
                "--name",
                "naadan.ai Setup",
                "--icon",
                str(ROOT / "local_foundry/assets/brand/naadan.ico"),
                "--exclude-module",
                "PySide6",
                "--exclude-module",
                "torch",
                "--exclude-module",
                "playwright",
                "--hidden-import",
                "win32timezone",
                str(setup_entry),
            ],
            check=True,
            cwd=ROOT,
        )
    payload = output / "naadan.ai"
    if not (payload / "naadan.ai.exe").is_file():
        raise RuntimeError("The desktop executable was not produced.")
    records = []
    for path in sorted(payload.rglob("*")):
        if path.is_file():
            records.append(
                {
                    "path": path.relative_to(payload).as_posix(),
                    "size": path.stat().st_size,
                    "sha256": hashlib.file_digest(path.open("rb"), "sha256").hexdigest(),
                }
            )
    manifest = {
        "format": 1,
        "app": "naadan.ai",
        "version": version,
        "platform": "windows-x86_64",
        "entry": "naadan.ai.exe",
        "optional_runtime_bundled": False,
        "external_components": lock["external_components"],
        "files": records,
    }
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    package = output / f"naadan-ai-desktop-{version}.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("manifest.json", raw)
        archive.writestr("manifest.sig", key.sign(raw))
        for item in records:
            archive.write(payload / item["path"], "payload/" + item["path"])
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    verify_release(package, public)
    report = {
        "version": version,
        "package": package.name,
        "bytes": package.stat().st_size,
        "sha256": hashlib.file_digest(package.open("rb"), "sha256").hexdigest(),
        "files": len(records),
        "signature_verified": True,
        "authenticode_signed": False,
        "optional_runtime_bundled": False,
    }
    (output / "DESKTOP-RELEASE.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (output / "DESKTOP-SETUP.txt").write_text(
        "Keep naadan.ai Setup.exe beside the signed naadan-ai-desktop ZIP. "
        "Run Setup for a per-user installation.\n"
        "The local Ed25519 signature is verified before activation; this is not Windows Authenticode.\n"
        "Previous releases and app data are retained. Ollama/model weights are installed separately.\n"
        "Image generation, browser automation and website validators require "
        "their optional external runtimes.\n",
        encoding="utf-8",
    )
    print(json.dumps(report), flush=True)
    return package


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="1.5.0")
    parser.add_argument("--skip-app", action="store_true")
    parser.add_argument("--skip-setup", action="store_true")
    options = parser.parse_args()
    build(options.version, options.skip_app, options.skip_setup)
