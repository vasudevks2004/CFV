"""Bounded, source-only project generation with no runtime or tool access."""

import json
import os
import re
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4

from local_foundry.config import Config
from local_foundry.events import State, Task
from local_foundry.ollama import Ollama
from local_foundry.security import FolderPolicy
from local_foundry.stark_workflows import _pinned

MAX_FILES = 8
MAX_FILE_BYTES = 40_000
MAX_PROJECT_BYTES = 96_000
MAX_RESPONSE_BYTES = 144_000
MAX_PROMPT = 8_000
_MAX_DEPTH = 5
_MAX_PATH_LEN = 160
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,47}", re.ASCII)
_EXTENSIONS = {".py", ".md", ".txt", ".json", ".csv", ".toml"}
_RESERVED = {"con", "aux", "nul", "prn", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
_SCOPED_SYSTEM = """You generate a small source-only Python application or ordinary local utility.
Use the Python standard library. You have no tools. Do not execute commands or access data,
accounts, devices or the network. Do not generate exploits, offensive automation, credential
collectors, or destructive scripts. Do not install or deploy anything.
Respond with only one JSON object containing a files array. Each file has only path and content.
Use ASCII relative paths with forward slashes, and include a .py source file. Avoid hidden
files. Supported suffixes are .py, .md, .txt, .json, .csv and .toml. Write at most eight small
files. This is source for the user to review; do not claim to have run it. For unsupported
requests return an empty files list rather than repurposing the workspace.
"""
_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["files"],
    "properties": {
        "files": {
            "type": "array",
            "maxItems": MAX_FILES,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["path", "content"],
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            },
        },
    },
}


@dataclass(frozen=True)
class SourceFile:
    path: PurePosixPath
    content: bytes


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Local model repeated keys in its file response.")
        result[key] = value
    return result


def _parts(raw: str) -> tuple[str, ...]:
    parts = tuple(raw.split("/"))
    if not (0 < len(raw) <= _MAX_PATH_LEN and len(parts) <= _MAX_DEPTH):
        raise ValueError("Local model supplied an invalid file path.")
    if any(
        not _NAME.fullmatch(part) or part.endswith(".") or part.split(".", 1)[0].casefold() in _RESERVED
        for part in parts
    ):
        raise ValueError("Local model supplied an unsafe file path.")
    if PurePosixPath(raw).suffix.casefold() not in _EXTENSIONS:
        raise ValueError("Local model supplied an unsupported file type.")
    return parts


def parse_files(raw: str) -> tuple[SourceFile, ...]:
    """Validate the whole response without filesystem writes or permissive extraction."""
    try:
        if len(raw.encode("utf-8")) > MAX_RESPONSE_BYTES:
            raise ValueError("Local model returned too much code.")
        value = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as error:
        raise ValueError("Local model did not return a valid source project.") from error
    items = value.get("files") if isinstance(value, dict) and set(value) == {"files"} else None
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_FILES:
        raise ValueError("Local model did not return a small source project.")
    files = []
    names: set[tuple[str, ...]] = set()
    spelling: dict[tuple[str, ...], tuple[str, ...]] = {}
    total = 0
    for entry in items:
        if not isinstance(entry, dict) or set(entry) != {"path", "content"}:
            raise ValueError("Local model returned an invalid file record.")
        path, content = entry["path"], entry["content"]
        if not isinstance(path, str) or not isinstance(content, str) or "\x00" in content:
            raise ValueError("Local model returned non-text file data.")
        parts = _parts(path)
        key = tuple(part.casefold() for part in parts)
        if key in names or any(key[: len(old)] == old or old[: len(key)] == key for old in names):
            raise ValueError("Local model supplied overlapping or duplicate file paths.")
        names.add(key)
        for size in range(1, len(key)):
            prior = spelling.setdefault(key[:size], parts[:size])
            if prior != parts[:size]:
                raise ValueError("Local model used inconsistent directory spelling.")
        try:
            data = content.encode("utf-8")
        except UnicodeError as error:
            raise ValueError("Local model returned non-text file data.") from error
        total += len(data)
        if len(data) > MAX_FILE_BYTES or total > MAX_PROJECT_BYTES:
            raise ValueError("Local model returned too much code.")
        files.append(SourceFile(PurePosixPath(*parts), data))
    if not any(file.path.suffix.casefold() == ".py" and file.content.strip() for file in files):
        raise ValueError("Local model did not provide Python source.")
    return tuple(files)


def _collect(api: Ollama, config: Config, prompt: str, task: Task) -> tuple[SourceFile, ...]:
    messages = [{"role": "system", "content": _SCOPED_SYSTEM}, {"role": "user", "content": prompt}]
    parts = []
    total = 0
    done = False
    for chunk in api.stream(config.model, messages, task.cancel, config.context, schema=_SCHEMA):
        task.cancel.check()
        if not isinstance(chunk, dict) or chunk.get("error"):
            raise ValueError("Local model could not finish generating source.")
        message = chunk.get("message", {})
        if not isinstance(message, dict) or message.get("tool_calls"):
            raise ValueError("Local model returned an unsupported action instead of files.")
        part = message.get("content", "")
        if not isinstance(part, str):
            raise ValueError("Local model returned an invalid source response.")
        try:
            total += len(part.encode("utf-8"))
        except UnicodeError as error:
            raise ValueError("Local model returned non-text file data.") from error
        if total > MAX_RESPONSE_BYTES:
            raise ValueError("Local model returned too much code.")
        parts.append(part)
        if chunk.get("done") is True:
            done = True
            break
    if not done:
        raise ValueError("Local model stopped before finishing the source project.")
    return parse_files("".join(parts))


def _write(root: Path, files: tuple[SourceFile, ...], task: Task) -> Path:
    task.cancel.check()
    policy = FolderPolicy([root])
    policy.path(root)
    pin = _pinned if os.name == "nt" else lambda _path: nullcontext()
    with ExitStack() as locks:
        for ancestor in (*reversed(root.parents), root):
            locks.enter_context(pin(ancestor))
        code = policy.path(root / "code")
        code.mkdir(exist_ok=True)
        locks.enter_context(pin(code))
        folder = policy.path(code / str(uuid4()))
        folder.mkdir()
        locks.enter_context(pin(folder))
        pinned_dirs = {folder}
        for source in files:
            task.cancel.check()
            for index in range(1, len(source.path.parts)):
                directory = policy.path(folder.joinpath(*source.path.parts[:index]))
                if directory not in pinned_dirs:
                    directory.mkdir(exist_ok=True)
                    locks.enter_context(pin(directory))
                    pinned_dirs.add(directory)
            path = policy.path(folder.joinpath(*source.path.parts))
            with path.open("xb+") as stream:
                stream.write(source.content)
                stream.flush()
                stream.seek(0)
                if stream.read(len(source.content) + 1) != source.content:
                    raise OSError("Could not verify the saved project source.")
        task.cancel.check()
        return policy.path(folder)


def run_code(api: Ollama, config: Config, prompt: str, task: Task) -> dict[str, str]:
    """Return a verified local project directory; nothing is run or published."""
    clean = prompt.strip()
    if not clean or len(clean) > MAX_PROMPT:
        raise ValueError("Enter a short description for a local Python app.")
    task.cancel.check()
    task.transition(State.WORKING, "Generating source with the local model")
    files = _collect(api, config, clean, task)
    task.cancel.check()
    task.emit("state", "Saving verified source files locally")
    folder = _write(config.project_root, files, task)
    paths = "\n".join(f"- `{file.path.as_posix()}`" for file in files)
    text = (
        f"Created and verified {len(files)} local source files:\n\n{paths}\n\nNothing was run or published."
    )
    return {"text": text, "folder": str(folder)}
