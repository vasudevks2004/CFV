"""Copy installed open-license web assets into the Python package, including notices."""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "node_modules"
TARGET = ROOT / "local_foundry/assets/vendor"


def copy(source: str, target: str):
    src, dst = SOURCE / source, TARGET / target
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def main():
    TARGET.mkdir(parents=True, exist_ok=True)
    copy("mermaid/dist", "mermaid")
    copy("chart.js/dist/chart.umd.js", "chart/chart.umd.js")
    copy("katex/dist", "katex")
    for font in ("inter", "jetbrains-mono"):
        copy(f"@fontsource/{font}/files/{font}-latin-400-normal.woff2", f"fonts/{font}.woff2")
        # Qt font loader needs an OpenType/TrueType font, not WOFF2. Downloaded separately by setup.
        copy(f"@fontsource/{font}/LICENSE", f"licenses/{font}-OFL.txt")
    for name in ("mermaid", "chart.js", "katex", "lucide-static"):
        package = SOURCE / name
        license_file = next(
            (file for file in package.iterdir() if file.name.lower().startswith("license")), None
        )
        if license_file is None:
            raise FileNotFoundError(f"Missing license for {name}")
        copy(f"{name}/{license_file.name}", f"licenses/{name}-LICENSE.txt")
    for icon in (
        "message-square",
        "folder-code",
        "brain",
        "settings",
        "square",
        "send",
        "image",
        "cpu",
        "sparkles",
    ):
        copy(f"lucide-static/icons/{icon}.svg", f"icons/{icon}.svg")
    versions = {
        name: json.loads((SOURCE / name / "package.json").read_text())["version"]
        for name in (
            "mermaid",
            "chart.js",
            "katex",
            "lucide-static",
            "@fontsource/inter",
            "@fontsource/jetbrains-mono",
        )
    }
    (TARGET / "versions.json").write_text(json.dumps(versions, indent=2), encoding="utf-8")
    print(json.dumps(versions, indent=2))


if __name__ == "__main__":
    main()
