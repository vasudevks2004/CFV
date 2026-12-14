"""The Windows builder and hosted Android jobs need the same SDK as Gradle."""

import re
from pathlib import Path


def test_signing_helper_and_ci_match_android_compile_sdk() -> None:
    root = Path(__file__).resolve().parents[1]
    gradle = (root / "mobile/android/app/build.gradle").read_text(encoding="utf-8")
    helper = (root / "scripts/build-mobile.ps1").read_text(encoding="utf-8")
    workflow = (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    sdk = re.search(r"^\s*compileSdk\s*=\s*(\d+)\s*$", gradle, re.MULTILINE)
    assert sdk
    platforms = set(re.findall(r'platforms;(android-[\d.]+)"', workflow))
    assert len(platforms) == 1
    platform = platforms.pop()
    assert platform.split(".")[0] == f"android-{sdk.group(1)}"
    assert re.findall(r"platforms\\(android-[\d.]+)\\android\.jar", helper) == [platform]
