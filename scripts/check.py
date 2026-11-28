"""Record real check output with separate phase headings; stop on any failure."""
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = [
    ('Lint', ['-m','ruff','check','local_foundry','tests','scripts']),
    ('Type checking', ['-m','mypy','local_foundry']),
    ('Phase 0 — benchmark fixtures and policy', ['-m','pytest','tests/test_phase0.py','-q']),
    ('Phases 1 and 3 — native chat, events, pets, Stop', ['-m','pytest','tests/test_ui.py','-q']),
    ('Phase 2 — real portfolio lint, types, Git and Chromium', ['-m','pytest','tests/test_workflow.py','-q']),
    ('Phase 4 — storage, capabilities, process trees and recipes', ['-m','pytest','tests/test_core.py','-q']),
    ('Model tool protocol and verified readback', ['-m','pytest','tests/test_agent.py','-q']),
    ('Registry browser and controlled subprocess tools', ['-m','pytest','tests/test_registry_browser.py','-q']),
    ('Offline explanation rendering — real Chromium', ['-m','pytest','tests/test_rendering.py','-q']),
    ('Embedded Qt explanation renderer', ['-m','pytest','tests/test_embedded_diagram.py','-q']),
]


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    log = ROOT / 'artifacts/checks.txt'
    log.parent.mkdir(exist_ok=True)
    with log.open('w', encoding='utf-8') as handle:
        handle.write('Real check output · ' + datetime.now(timezone.utc).isoformat() + '\n')
        for heading, args in COMMANDS:
            title = '\n## ' + heading + '\n'
            print(title, flush=True)
            result = subprocess.run([sys.executable,*args],cwd=ROOT,stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            print(result.stdout,flush=True)
            handle.write(title + result.stdout + f'\nExit code: {result.returncode}\n')
            handle.flush()
            if result.returncode:
                return result.returncode
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
