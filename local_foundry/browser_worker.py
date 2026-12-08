"""Spawned under a Job Object; browser HTTP requests are limited to the preview origin."""

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

MAX_BROWSER_ERRORS = 100
MIN_VIEWPORT_WIDTH = 320
MAX_VIEWPORT_WIDTH = 1920
MIN_VIEWPORT_HEIGHT = 400
MAX_VIEWPORT_HEIGHT = 1400
HTTP_ERROR_STATUS = 400


class BrowserUnavailable(RuntimeError):
    pass


def probe() -> dict:
    """Fixed inert page proves the installed worker can actually launch Chromium."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--disable-background-networking"])
        try:
            page = browser.new_page(service_workers="block")
            page.route("**/*", lambda route: route.abort())
            page.set_content(
                '<!doctype html><html lang="en"><title>Local readiness</title>'
                "<body><main>Browser ready</main></body></html>"
            )
            if page.locator("main").inner_text() != "Browser ready":
                raise RuntimeError("Browser readiness content did not match")
        finally:
            browser.close()
    return {"passed": True, "probe": "browser-ready"}


def audit(spec: dict) -> dict:
    try:
        from playwright.sync_api import Route, ViewportSize, sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable(str(exc)) from exc
    errors: list[str] = []

    def error(message: object) -> None:
        if len(errors) < MAX_BROWSER_ERRORS:
            errors.append(str(message)[:1000])

    origin = urlsplit(spec["url"])
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True, args=["--disable-background-networking"])
        except Exception as exc:
            raise BrowserUnavailable(str(exc)) from exc
        viewport = spec.get("viewport", {"width": 1280, "height": 720})
        if (
            not isinstance(viewport, dict)
            or set(viewport) != {"width", "height"}
            or type(viewport["width"]) is not int
            or type(viewport["height"]) is not int
            or not MIN_VIEWPORT_WIDTH <= viewport["width"] <= MAX_VIEWPORT_WIDTH
            or not MIN_VIEWPORT_HEIGHT <= viewport["height"] <= MAX_VIEWPORT_HEIGHT
        ):
            raise ValueError("Invalid website preview dimensions")
        size: ViewportSize = {"width": viewport["width"], "height": viewport["height"]}
        context = browser.new_context(service_workers="block", viewport=size)

        def route(request_route: Route) -> None:
            target = urlsplit(request_route.request.url)
            if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                request_route.continue_()
            else:
                error(f"Blocked network request: {request_route.request.url}")
                request_route.abort()

        context.route("**/*", route)
        page = context.new_page()
        page.on("pageerror", error)
        page.on("console", lambda msg: error(msg.text) if msg.type == "error" else None)
        page.on(
            "response",
            lambda response: (
                error(f"HTTP {response.status}: {response.url}")
                if response.status >= HTTP_ERROR_STATUS
                else None
            ),
        )
        page.goto(spec["url"], wait_until="networkidle")
        for check in spec["checks"]:
            try:
                locator = page.locator(check["selector"])
                locator.first.wait_for(state="visible", timeout=3000)
                if check["action"] == "click":
                    theme_state = (
                        "() => JSON.stringify([document.documentElement.className,document"
                        ".body.className,document.documentElement.getAttribute('style'),do"
                        "cument.body.getAttribute('style'),getComputedStyle(document.body)"
                        ".backgroundColor])"
                    )
                    before = page.evaluate(theme_state) if check["selector"] == "#theme-toggle" else None
                    locator.first.click(timeout=3000)
                    if before is not None:
                        page.wait_for_timeout(150)
                        if before == page.evaluate(theme_state):
                            error("Theme toggle did not change the page class, style, or background")
                if check.get("expected_text") and check["expected_text"] not in locator.first.inner_text():
                    error(f"Expected text {check['expected_text']!r} at {check['selector']}")
            except Exception as exc:
                error(exc)
        links = page.locator("a[href]").evaluate_all("els => els.map(e => e.href)")
        for link in links:
            parsed = urlsplit(link)
            if parsed.scheme in {"mailto", "tel"}:
                continue
            if parsed.netloc != origin.netloc:
                error(f"External link: {link}")
            else:
                response = context.request.get(link.split("#")[0])
                if response.status >= HTTP_ERROR_STATUS:
                    error(f"Broken link {response.status}: {link}")
        page.screenshot(path=str(Path(spec["artifact_dir"]) / "preview.png"))
        browser.close()
    return {"passed": not errors, "errors": errors, "checks": spec["checks"]}


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--probe":
            result = probe()
        else:
            path = Path(sys.argv[1])
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["artifact_dir"] = str(path.parent)
            result = audit(payload)
    except Exception as exc:
        result = {"passed": False, "errors": [str(exc)]}
        if isinstance(exc, BrowserUnavailable) or sys.argv[1:] == ["--probe"]:
            result["infrastructure_error"] = "browser"
    print(json.dumps(result))
    raise SystemExit(0 if result["passed"] else 1)
