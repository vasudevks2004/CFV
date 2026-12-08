"""Run the exact candidate benchmark without misrepresenting an online run as offline."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.benchmark import run
from local_foundry.config import CANDIDATES, ROOT

if __name__ == "__main__":
    result = run(
        ROOT / "artifacts/diagnostic-benchmark",
        "http://127.0.0.1:11435",
        CANDIDATES,
        [2048, 4096, 8192, 16384, 32768],
        require_offline=False,
    )
    print(json.dumps(result, indent=2))
