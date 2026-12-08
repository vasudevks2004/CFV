"""Run the final host checks on the real model-generated portfolio without regenerating it."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.config import ROOT, Config
from local_foundry.events import State, Task
from local_foundry.ollama import Ollama
from local_foundry.storage import Store
from local_foundry.workflow import PortfolioWorkflow

report = json.loads((ROOT / "artifacts/portfolio-acceptance-diagnostic.json").read_text(encoding="utf-8"))
folder = Path(report["checks"]["portfolio_real_model"]["result"]["folder"])
spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
config = Config(home=ROOT / "data/verification")
store = Store(config.home / "recheck.sqlite")
workflow = PortfolioWorkflow(config, Ollama(), store)
task = Task()
task.transition(State.WORKING)
try:
    result = workflow.check(folder, spec["acceptance"], task)
finally:
    workflow.close_preview()
    store.close()
(ROOT / "artifacts/portfolio-recheck.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(json.dumps(result, indent=2))
raise SystemExit(0 if result["passed"] else 1)
