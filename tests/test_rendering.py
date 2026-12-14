import json

import pytest
from jsonschema import Draft202012Validator, ValidationError
from playwright.sync_api import sync_playwright

from local_foundry.diagrams import CHART_SCHEMA
from local_foundry.theme import ASSETS
from local_foundry.webcheck import Preview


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
            page.on(
                "console",
                lambda message: (
                    outcomes.append(json.loads(message.text.split(":", 1)[1]))
                    if message.text.startswith("FOUNDRY_RENDER:")
                    else None
                ),
            )
            page.goto(preview.url + "/renderer.html")
            # The module registers at page load. wait_for_function uses eval,
            # which the local renderer deliberately forbids.
            assert page.evaluate('() => typeof window.renderFoundry === "function"')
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
