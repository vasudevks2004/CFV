"""Offline portfolio starter for explicitly authorized desktop requests."""

import hashlib
import re
from contextlib import ExitStack
from pathlib import Path

from local_foundry.security import Approvals, FolderPolicy, PolicyError
from local_foundry.stark_windows import interactive_stark
from local_foundry.stark_workflows import _pinned, project_target

ACTION = "stark.create_portfolio"
SLUG = "my-portfolio"
_REQUEST = re.compile(
    r"(?:please )?(?:build|create|make) "
    r"(?:my (?:personal |portfolio )?website|(?:a |me a )(?:personal|portfolio) website(?: for me)?)"
    r"[.!]?", re.ASCII,
)
_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>My Portfolio</title>
  <link rel="stylesheet" href="styles.css">
</head>
<body>
  <header><p class="eyebrow">PORTFOLIO</p><h1>Your name</h1><p>Write a short introduction here.</p></header>
  <main>
    <section aria-labelledby="projects"><h2 id="projects">Selected work</h2>
      <article><h3>Project title</h3><p>Describe the problem, what you built, and the result.</p></article>
    </section>
    <section aria-labelledby="about">
      <h2 id="about">About</h2><p>Share the skills and interests that guide your work.</p>
    </section>
  </main>
</body>
</html>
"""
_CSS = """* { box-sizing: border-box; }
body { margin: 0; background: #151815; color: #f5f5f5; font: 1rem/1.6 system-ui, sans-serif; }
header, main { max-width: 70rem; margin: auto; padding: 3rem clamp(1rem, 6vw, 5rem); }
header { border-bottom: 1px solid #343d32; }
h1 { margin: 0; font-size: clamp(2.5rem, 8vw, 6rem); line-height: 1; }
.eyebrow { color: #d8ef66; letter-spacing: .15em; }
section { margin-bottom: 3rem; }
article { padding: 1.25rem; border: 1px solid #343d32; border-radius: .75rem; }
"""
_FILES = (("index.html", _HTML), ("styles.css", _CSS))


def requested(text: str) -> bool:
    return _REQUEST.fullmatch(text.strip().casefold()) is not None


def target_folder(parent: Path) -> Path:
    return project_target(parent, SLUG)


def plan(target: Path) -> dict:
    return {
        "device": "STARK",
        "folder": str(target),
        "files": [
            {"path": str(target / name), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
            for name, text in _FILES
        ],
    }


def content_preview() -> str:
    return "\n\n".join(f"{name}\n{text}" for name, text in _FILES)


def create(approvals: Approvals, grant: str, parent: Path, payload: dict) -> Path:
    if payload != plan(target_folder(parent)):
        raise PolicyError("The portfolio destination or file contents changed.")
    approvals.consume(grant, ACTION, payload)
    if not interactive_stark():
        raise PolicyError("An unlocked interactive STARK session is required.")
    with ExitStack() as locks:
        for directory in (*reversed(parent.parents), parent):
            locks.enter_context(_pinned(directory))
        target = target_folder(parent)
        if payload != plan(target):
            raise PolicyError("The portfolio destination changed.")
        target.mkdir()
        locks.enter_context(_pinned(target))
        policy = FolderPolicy([parent])
        for name, text in _FILES:
            data = text.encode("utf-8")
            with policy.path(target / name).open("x+b") as stream:
                stream.write(data)
                stream.flush()
                stream.seek(0)
                if stream.read(len(data) + 1) != data:
                    raise OSError("Portfolio file verification failed.")
        if sorted(child.name for child in target.iterdir()) != sorted(name for name, _ in _FILES):
            raise OSError("Portfolio folder verification failed.")
    return target
