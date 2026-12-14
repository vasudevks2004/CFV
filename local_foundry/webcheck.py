import json
import os
import re
import shutil
import socket
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import BaseServer
from threading import Thread
from urllib.parse import unquote, urlsplit

from local_foundry.config import ROOT
from local_foundry.events import Cancellation, Cancelled
from local_foundry.processes import run_process, worker_command
from local_foundry.security import FolderPolicy, PolicyError

MIN_VIEWPORT_WIDTH = 320
MAX_VIEWPORT_WIDTH = 1920
MIN_VIEWPORT_HEIGHT = 400
MAX_VIEWPORT_HEIGHT = 1400


def lint_commands(folder: Path) -> dict[str, list[str]]:
    node = shutil.which("node") or "node"
    root = Path(os.environ.get("NAADAN_TOOL_HOME", str(ROOT)))
    tooling = root / "node_modules"
    return {
        "js_policy": [node, str(root / "web-tools/source-guard.cjs"), str(folder / "app.js")],
        "js_syntax": [node, "--check", str(folder / "app.js")],
        "js_types": [
            node,
            str(tooling / "typescript/bin/tsc"),
            "--noEmit",
            "--allowJs",
            "--checkJs",
            "--strict",
            "--lib",
            "es2022,dom",
            "--typeRoots",
            str(root / "web-tools/empty-types"),
            str(folder / "app.js"),
        ],
        "html_lint": [
            node,
            str(tooling / "html-validate/bin/html-validate.mjs"),
            "--config",
            str(root / "web-tools/htmlvalidate.json"),
            str(folder / "index.html"),
        ],
        "css_lint": [
            node,
            str(tooling / "stylelint/bin/stylelint.mjs"),
            "--config",
            str(root / "web-tools/stylelint.json"),
            str(folder / "style.css"),
        ],
    }


def source_guard(folder: Path) -> dict:
    errors: list[str] = []
    for name in ("app.js", "style.css", "index.html"):
        path = folder / name
        if not path.exists():
            continue
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(folder.resolve()):
            errors.append(f"Source file escapes project: {name}")
            continue
        if path.stat().st_size > 2**20:
            errors.append(f"Source exceeds the 1 MB limit: {name}")
            continue
        source = path.read_text(encoding="utf-8-sig").replace("\ufeff", "")
        lowered = source.lower()
        if any(
            marker in lowered
            for marker in (
                "@ts-ignore",
                "@ts-nocheck",
                "@ts-expect-error",
                "stylelint-disable",
                "html-validate-disable",
            )
        ):
            errors.append(f"Checker suppression is forbidden: {name}")
        if name == "app.js" and (
            re.search(r"\bimport\b|\brequire\s*\(", source) or re.search(r"^\s*///", source, re.M)
        ):
            errors.append(
                "Self-contained JavaScript only: imports, require and compiler references are forbidden"
            )
    return {"passed": not errors, "errors": errors}


class HTMLAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ids: set[str] = set()
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        element_id = attributes.get("id")
        if element_id:
            self.ids.add(element_id)
        for key in ("src", "href"):
            value = attributes.get(key)
            if value:
                self.links.append(value)
                if urlsplit(value).scheme not in {"", "mailto", "tel"}:
                    self.errors.append(f"External resource is not offline: {value}")
        if tag == "script" and not attributes.get("src"):
            self.errors.append("Inline scripts are disallowed; use app.js")
        if any(key.lower().startswith("on") for key in attributes):
            self.errors.append("Inline event handlers are disallowed")


def static_check(folder: Path) -> dict:
    guard = source_guard(folder)
    errors: list[str] = guard["errors"]
    if not guard["passed"]:
        return guard
    index = folder / "index.html"
    if not index.is_file():
        return {"passed": False, "errors": ["Missing index.html"]}
    for candidate in folder.glob("*.html"):
        policy = FolderPolicy([folder])
        try:
            file = policy.path(candidate)
        except PolicyError as exc:
            errors.append(str(exc))
            continue
        if file.stat().st_size > 2**20:
            errors.append("HTML exceeds the 1 MB limit")
            continue
        parser = HTMLAudit()
        parser.feed(file.read_text(encoding="utf-8"))
        errors.extend(parser.errors)
        for link in parser.links:
            parsed = urlsplit(link)
            if parsed.netloc:
                errors.append(f"External host is not offline: {link}")
                continue
            if parsed.scheme:
                continue
            try:
                target = policy.path(file.parent / unquote(parsed.path)) if parsed.path else file
            except PolicyError:
                errors.append(f"Link escapes project or reaches protected metadata: {link}")
                continue
            if not target.exists():
                errors.append(f"Broken link: {link}")
            elif parsed.fragment and target.suffix == ".html":
                if target.stat().st_size > 2**20:
                    errors.append("Linked HTML exceeds the 1 MB limit")
                    continue
                dest = HTMLAudit()
                dest.feed(target.read_text(encoding="utf-8"))
                if parsed.fragment not in dest.ids:
                    errors.append(f"Missing anchor: {link}")
    return {"passed": not errors, "errors": errors, "checks": ["HTML policy", "local links", "anchors"]}


class SafeHandler(SimpleHTTPRequestHandler):
    # Platform associations can mislabel modules as plain text. Serve the
    # standard web media types without relaxing the browser's nosniff policy.
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html",
        ".css": "text/css",
        ".js": "text/javascript",
        ".mjs": "text/javascript",
    }

    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: BaseServer,
        *,
        public_files: set[str] | None = None,
        directory: str | None = None,
    ) -> None:
        self.public_files = public_files
        super().__init__(request, client_address, server, directory=directory)

    def log_message(self, format: str, *args: object) -> None:
        pass

    def _allowed_target(self) -> bool:
        path = unquote(urlsplit(self.path).path).lstrip("/") or "index.html"
        if self.public_files is not None and path not in self.public_files:
            self.send_error(404)
            return False
        root = Path(self.directory).resolve()
        try:
            target = FolderPolicy([root]).path(Path(self.translate_path(self.path)))
            if self.public_files is not None and target == root:
                target = FolderPolicy([root]).path(Path(self.directory) / "index.html")
        except PolicyError:
            self.send_error(403)
            return False
        if not target.is_relative_to(root) or any(
            part.startswith(".") for part in target.relative_to(root).parts
        ):
            self.send_error(403)
            return False
        if self.public_files is not None and target.relative_to(root).as_posix() not in self.public_files:
            self.send_error(404)
            return False
        if target.is_dir() and not (target / "index.html").exists():
            self.send_error(403)
            return False
        return True

    def do_GET(self) -> None:
        if self._allowed_target():
            super().do_GET()

    def do_HEAD(self) -> None:
        if self._allowed_target():
            super().do_HEAD()

    def end_headers(self) -> None:
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'none'; object-src 'none'; frame-src 'none'; "
            "form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


class Preview:
    def __init__(self, folder: Path, *, public_files: set[str] | None = None) -> None:
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(SafeHandler, directory=str(folder), public_files=public_files)
        )
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def _viewport_payload(viewport: tuple[int, int] | None, payload: dict) -> None:
    if viewport is not None:
        width, height = viewport
        if (
            type(width) is not int
            or type(height) is not int
            or not MIN_VIEWPORT_WIDTH <= width <= MAX_VIEWPORT_WIDTH
            or not MIN_VIEWPORT_HEIGHT <= height <= MAX_VIEWPORT_HEIGHT
        ):
            raise ValueError("Choose a bounded website preview size.")
        payload["viewport"] = {"width": width, "height": height}


def browser_check(
    folder: Path,
    url: str,
    checks: list[dict],
    cancel: Cancellation,
    *,
    viewport: tuple[int, int] | None = None,
    artifact_dir: Path | None = None,
) -> dict:
    target = artifact_dir or folder
    target.mkdir(parents=True, exist_ok=True)
    payload: dict = {"url": url, "checks": checks}
    _viewport_payload(viewport, payload)
    spec = target / "browser-checks.json"
    spec.write_text(json.dumps(payload), encoding="utf-8")
    try:
        command, environment = worker_command("local_foundry.browser_worker", str(spec))
    except RuntimeError as exc:
        return {"passed": False, "errors": [str(exc)], "infrastructure_error": "browser"}
    try:
        result = run_process(command, folder, cancel, 90, environment)
    except Cancelled:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        return {"passed": False, "errors": [str(exc)], "infrastructure_error": "worker"}
    try:
        report = json.loads(result["output"].strip().splitlines()[-1])
        if (
            not isinstance(report, dict)
            or type(report.get("passed")) is not bool
            or not isinstance(report.get("errors"), list)
            or any(not isinstance(error, str) for error in report["errors"])
            or (report["passed"] and result.get("returncode") != 0)
        ):
            raise ValueError("Invalid browser result")
        return report
    except (ValueError, IndexError):
        return {
            "passed": False,
            "errors": [result["output"] or "Browser worker returned no result"],
            "infrastructure_error": "worker",
        }
