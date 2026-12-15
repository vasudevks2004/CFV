"""Start this specific local preview snapshot with its own profile and Windows identity."""

import os
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from local_foundry import desktop, preview

    if Path(desktop.__file__).resolve().parent != root / "local_foundry":
        desktop._show_error("The preview files could not be found. The installed app was left alone.")
        return 1
    try:
        preview.activate()
    except OSError:
        desktop._show_error("Naadan AI Preview cannot safely open its separate profile. Check folder access.")
        return 1
    tools = Path(sys.prefix).parent
    if (tools / "web-tools/source-guard.cjs").is_file():
        os.environ["NAADAN_TOOL_HOME"] = str(tools)
    if (tools / "models").is_dir():
        os.environ["NAADAN_MODEL_HOME"] = str(tools / "models")
    return desktop.main()


if __name__ == "__main__":
    raise SystemExit(main())
