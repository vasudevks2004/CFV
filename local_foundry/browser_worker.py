"""Spawned under a Job Object; all external browser traffic is aborted."""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def audit(spec: dict) -> dict:
    from playwright.sync_api import sync_playwright
    errors: list[str] = []
    origin = urlsplit(spec["url"])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--disable-background-networking"])
        context = browser.new_context(service_workers="block")
        def route(request_route):
            target = urlsplit(request_route.request.url)
            if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                request_route.continue_()
            else:
                errors.append(f"Blocked network request: {request_route.request.url}")
                request_route.abort()
        context.route("**/*", route)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda response: errors.append(f"HTTP {response.status}: {response.url}")
                if response.status >= 400 else None)
        page.goto(spec["url"], wait_until="networkidle")
        for check in spec["checks"]:
            try:
                locator = page.locator(check["selector"])
                locator.wait_for(state="visible", timeout=3000)
                if check["action"] == "click":
                    locator.first.click(timeout=3000)
                if check.get("text") and check["text"] not in locator.first.inner_text():
                    errors.append(f"Expected text {check['text']!r} at {check['selector']}")
            except Exception as exc:
                errors.append(str(exc)[:1000])
        links = page.locator("a[href]").evaluate_all("els => els.map(e => e.href)")
        for link in links:
            parsed = urlsplit(link)
            if parsed.scheme in {"mailto", "tel"}:
                continue
            if parsed.netloc != origin.netloc:
                errors.append(f"External link: {link}")
            else:
                response = context.request.get(link.split("#")[0])
                if response.status >= 400:
                    errors.append(f"Broken link {response.status}: {link}")
        page.screenshot(path=str(Path(spec["artifact_dir"]) / "preview.png"))
        browser.close()
    return {"passed": not errors, "errors": errors, "checks": spec["checks"]}


if __name__ == "__main__":
    path = Path(sys.argv[1])
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["artifact_dir"] = str(path.parent)
        result = audit(payload)
    except Exception as exc:
        result = {"passed": False, "errors": [str(exc)]}
    print(json.dumps(result))
    raise SystemExit(0 if result["passed"] else 1)
