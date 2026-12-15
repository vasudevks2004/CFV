import json
import mimetypes

import httpx
import pytest
from jsonschema import Draft202012Validator, ValidationError
from playwright.sync_api import sync_playwright

from local_foundry.diagrams import CHART_SCHEMA
from local_foundry.theme import ASSETS, TOKENS, accent_colors
from local_foundry.webcheck import Preview


def test_preview_uses_web_media_types_despite_incorrect_file_associations(tmp_path, monkeypatch):
    types = {"html": "text/html", "css": "text/css", "js": "text/javascript", "mjs": "text/javascript"}
    mimetypes.guess_type("index.html")  # Load the platform registry before overriding it.
    for extension in types:
        monkeypatch.setitem(mimetypes.types_map, "." + extension, "text/plain")
        (tmp_path / f"sample.{extension}").write_bytes(b"")
    preview = Preview(tmp_path)
    try:
        with httpx.Client(trust_env=False) as client:
            for extension, media_type in types.items():
                response = client.get(f"{preview.url}/sample.{extension}")
                assert response.status_code == 200
                assert response.headers["content-type"] == media_type
                assert response.headers["x-content-type-options"] == "nosniff"
                policy = response.headers["content-security-policy"]
                assert "script-src 'self'" in policy and "'unsafe-eval'" not in policy
    finally:
        preview.close()


def test_real_offline_renderers_and_error_feedback():
    preview = Preview(ASSETS)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(service_workers="block")
            blocked = []

            def route(request):
                if request.request.url.startswith(preview.url + "/"):
                    request.continue_()
                else:
                    blocked.append(request.request.url)
                    request.abort()

            context.route("**/*", route)
            page = context.new_page()
            outcomes = []
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)[:240]))
            page.on("requestfailed", lambda req: errors.append((req.url, req.failure)))
            page.on("console", lambda msg: errors.append(msg.text[:240]) if msg.type == "error" else None)
            page.on(
                "console",
                lambda message: (
                    outcomes.append(json.loads(message.text.split(":", 1)[1]))
                    if message.text.startswith("FOUNDRY_RENDER:")
                    else None
                ),
            )
            response = page.goto(preview.url + "/renderer.html")
            assert response is not None and response.ok, errors[:4]
            # The module registers at page load. wait_for_function uses eval,
            # which the local renderer deliberately forbids.
            assert page.evaluate('() => typeof window.renderFoundry === "function"'), errors[:4]
            specs = [
                {
                    "kind": "mermaid",
                    "source": "flowchart LR\n  User --> Python --> Result",
                    "explanation": "Validated execution",
                },
                {
                    "kind": "chart",
                    "source": json.dumps(
                        {
                            "type": "bar",
                            "labels": ["A", "B"],
                            "datasets": [{"label": "Value", "data": [2, 4]}],
                        }
                    ),
                    "explanation": "A sample chart",
                },
                {"kind": "math", "source": r"E = mc^2", "explanation": "Mass-energy relation"},
            ]
            for spec in specs:
                page.evaluate("spec => window.renderFoundry(spec)", spec)
                assert outcomes[-1]["ok"], outcomes[-1]
                for mode in ("dark", "light"):
                    colors = {**TOKENS[mode], **accent_colors(mode, "#795100")}
                    page.evaluate("colors => window.setFoundryPalette(colors)", colors)
                    bg = page.evaluate("() => document.documentElement.style.getPropertyValue('--bg')")
                    assert bg == colors["bg"]
                    assert page.locator("#explanation").text_content() == spec["explanation"]
                    if spec["kind"] == "chart":
                        color = page.evaluate(
                            "() => Chart.getChart(document.querySelector('canvas')).data.datasets[0]"
                            ".backgroundColor"
                        )
                        assert color == colors["accent_text"]
            page.evaluate(
                "spec => window.renderFoundry(spec)",
                {"kind": "mermaid", "source": "flowchart LR\n A -->> ]broken", "explanation": "Bad source"},
            )
            assert not outcomes[-1]["ok"]
            assert blocked == []
            browser.close()
    finally:
        preview.close()


def test_chart_rejects_executable_options():
    with pytest.raises(ValidationError):
        Draft202012Validator(CHART_SCHEMA).validate(
            {
                "type": "bar",
                "labels": ["A"],
                "datasets": [{"label": "Test", "data": [1]}],
                "options": {"callback": 'fetch("https://bad.example")'},
            }
        )
