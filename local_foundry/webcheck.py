import json
import sys
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import unquote, urlsplit

from local_foundry.events import Cancellation
from local_foundry.processes import run_process


class HTMLAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ids: set[str] = set()
        self.errors: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if attributes.get("id"):
            self.ids.add(attributes["id"])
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
    errors: list[str] = []
    index = folder / "index.html"
    if not index.is_file():
        return {"passed": False, "errors": ["Missing index.html"]}
    for file in folder.glob("*.html"):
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
            target = (file.parent / unquote(parsed.path)).resolve() if parsed.path else file
            if not target.is_relative_to(folder.resolve()):
                errors.append(f"Link escapes project: {link}")
            elif not target.exists():
                errors.append(f"Broken link: {link}")
            elif parsed.fragment and target.suffix == ".html":
                dest = HTMLAudit()
                dest.feed(target.read_text(encoding="utf-8"))
                if parsed.fragment not in dest.ids:
                    errors.append(f"Missing anchor: {link}")
    return {"passed": not errors, "errors": errors, "checks": ["HTML policy", "local links", "anchors"]}


class SafeHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        target = Path(self.translate_path(self.path)).resolve()
        root = Path(self.directory).resolve()
        if not target.is_relative_to(root) or any(part.startswith(".") for part in target.relative_to(root).parts):
            self.send_error(403)
            return
        if target.is_dir() and not (target / "index.html").exists():
            self.send_error(403)
            return
        super().do_GET()

    def do_HEAD(self):
        self.do_GET()

    def end_headers(self):
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; connect-src 'none'; object-src 'none'; frame-src 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


class Preview:
    def __init__(self, folder: Path) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SafeHandler, directory=str(folder)))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def browser_check(folder: Path, url: str, checks: list[dict], cancel: Cancellation) -> dict:
    spec = folder / "browser-checks.json"
    spec.write_text(json.dumps({"url": url, "checks": checks}), encoding="utf-8")
    result = run_process([sys.executable, "-m", "local_foundry.browser_worker", str(spec)], folder, cancel, 90)
    try:
        return json.loads(result["output"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"passed": False, "errors": [result["output"] or "Browser worker returned no result"]}
