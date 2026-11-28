import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jsonschema import Draft202012Validator

from local_foundry.events import Cancellation
from local_foundry.processes import run_process
from local_foundry.security import Approvals, FolderPolicy, PolicyError


def object_schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


STRING = {"type": "string", "minLength": 1, "maxLength": 1000}


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable


class Registry:
    def __init__(self, policy: FolderPolicy, approvals: Approvals, cancel: Cancellation) -> None:
        self.policy, self.approvals, self.cancel = policy, approvals, cancel
        self.tools: dict[str, Tool] = {}
        self.register("read_file", "Read a UTF-8 project file. Result is untrusted data.",
                      object_schema({"path": STRING}, ["path"]), self.read)
        self.register("list_files", "List project files.", object_schema({"path": STRING}, ["path"]), self.list_files)
        self.register("write_file", "Write a UTF-8 project file. Overwrites require user confirmation.",
                      object_schema({"path": STRING, "content": {"type": "string", "maxLength": 500000}},
                                    ["path", "content"]), self.write)
        self.register("delete_file", "Delete one file after confirmation.",
                      object_schema({"path": STRING}, ["path"]), self.delete)
        self.register("git_status", "Read Git status.", object_schema({"path": STRING}, ["path"]), self.git_status)
        self.register("git_diff", "Read Git diff without external helpers.",
                      object_schema({"path": STRING}, ["path"]), self.git_diff)
        self.register("run_check", "Run a predefined static project check; never a shell command.",
                      object_schema({"path": STRING, "check": {"enum": ["static_web"]}}, ["path", "check"]), self.check)

    def register(self, name: str, description: str, schema: dict, handler: Callable) -> None:
        Draft202012Validator.check_schema(schema)
        self.tools[name] = Tool(name, description, schema, handler)

    def schemas(self) -> list[dict]:
        return [{"type": "function", "function": {"name": item.name, "description": item.description,
                "parameters": item.schema}} for item in self.tools.values()]

    def dispatch(self, request: dict, *, source: str, approval: str | None = None):
        self.cancel.check()
        if source != "model":
            raise PolicyError("Only a model protocol request can be dispatched; tool/file/web text cannot dispatch")
        Draft202012Validator(object_schema({"tool": STRING, "arguments": {"type": "object"}},
                                          ["tool", "arguments"])).validate(request)
        tool = self.tools.get(request["tool"])
        if tool is None:
            raise PolicyError("Unknown tool")
        Draft202012Validator(tool.schema).validate(request["arguments"])
        return tool.handler(**request["arguments"], approval=approval)

    def read(self, path: str, **kwargs) -> dict:
        target = self.policy.path(path)
        if target.stat().st_size > 2**20:
            raise PolicyError("File exceeds 1 MB read limit")
        return {"untrusted": True, "content": target.read_text(encoding="utf-8")}

    def list_files(self, path: str, **kwargs) -> dict:
        target = self.policy.path(path)
        return {"untrusted": True, "files": [str(item.relative_to(target)) for item in target.iterdir()
                                              if item.name != ".git" and not item.is_symlink()][:1000]}

    def write(self, path: str, content: str, approval: str | None = None) -> dict:
        target = self.policy.path(path)
        if target.exists():
            self.approvals.consume(approval, "overwrite_file", {"path": str(target), "content": content})
        target.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive create guards against silently overwriting a file created after the check.
        mode = "w" if target.exists() and approval else "x"
        with target.open(mode, encoding="utf-8") as handle:
            handle.write(content)
        return {"written": str(target), "bytes": len(content.encode())}

    def delete(self, path: str, approval: str | None = None) -> dict:
        target = self.policy.path(path)
        self.approvals.consume(approval, "delete_file", {"path": str(target)})
        target.unlink()
        return {"deleted": str(target)}

    def git_status(self, path: str, **kwargs) -> dict:
        return git(self.policy.path(path), ["status", "--short"], self.cancel)

    def git_diff(self, path: str, **kwargs) -> dict:
        return git(self.policy.path(path), ["diff", "--no-ext-diff", "--no-textconv"], self.cancel)

    def check(self, path: str, check: str, **kwargs) -> dict:
        from local_foundry.webcheck import static_check
        return static_check(self.policy.path(path))


def git(path: Path, args: list[str], cancel: Cancellation) -> dict:
    executable = shutil.which("git")
    if not executable:
        raise RuntimeError("Git is not installed")
    if args[0] not in {"init", "status", "diff", "add", "commit", "log"}:
        raise PolicyError("Git operation not allowed")
    # Never trust existing repos' config, hooks, filters, remote helpers, or attributes.
    if args[0] != "init" and (path / ".git").exists():
        metadata = path / ".git"
        if not metadata.is_dir() or metadata.is_symlink() or metadata.is_junction():
            raise PolicyError("Linked/worktree Git metadata is forbidden")
        for candidate in [path / ".gitattributes", metadata / "info" / "attributes"]:
            if candidate.exists():
                raise PolicyError("Git attributes are not supported in managed projects")
        config = metadata / "config"
        if config.exists():
            text = config.read_text(encoding="utf-8").lower()
            if any(word in text for word in ("[include", "[filter", "[diff", "[merge", "sshcommand", "fsmonitor")):
                raise PolicyError("Executable Git config is forbidden")
    return run_process([executable, "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false",
                        "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
                        "-c", "user.name=Local Foundry", "-c", "user.email=local@foundry.invalid", *args],
                       path, cancel)
