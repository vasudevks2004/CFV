"""Bounded, inert check summaries for the Sites presentation layer."""

from __future__ import annotations

import ast

from local_foundry.ui.site_formatting import _value

MAX_ASSET_NAME_LENGTH = 160
CONTROL_CHARACTER_LIMIT = 32


def static_check_reason(detail: str) -> str:
    if detail.startswith("["):
        try:
            values = ast.literal_eval(detail)
        except (SyntaxError, ValueError, TypeError, RecursionError):
            values = None
        detail = values[0] if isinstance(values, list) and values and isinstance(values[0], str) else ""
    if detail.startswith("Broken link: "):
        asset = detail.removeprefix("Broken link: ").strip()
        safe_asset = (
            0 < len(asset) <= MAX_ASSET_NAME_LENGTH
            and (not asset.startswith("/"))
            and (not any(character in asset for character in ("\\", ":", "?", "#")))
            and (not any(ord(character) < CONTROL_CHARACTER_LIMIT for character in asset))
            and all(part not in ("", ".", "..") for part in asset.split("/"))
        )
        missing = (
            f"The draft links to a missing local file: {asset}."
            if safe_asset
            else "The draft links to a file that is not available locally."
        )
        return missing + " Replace the missing asset with a clearly labelled placeholder."
    if detail.startswith("Missing anchor: "):
        return "A page navigation link points to a section that does not exist. Repair the link or section."
    if detail.startswith(("External resource is not offline:", "External host is not offline:")):
        return "The draft uses an external resource. Replace it with local content or a labelled placeholder."
    return ""


def build_check_reason(report: object) -> str:
    if not isinstance(report, dict) or report.get("passed") is True:
        return ""
    errors = report.get("errors")
    if not isinstance(errors, list):
        return ""
    first = next((item[:1200] for item in errors[:8] if isinstance(item, str) and item.strip()), "")
    category, separator, detail = first.partition(":")
    if not separator:
        return ""
    category, detail = (category.strip(), detail.strip())
    if category == "static":
        specific = static_check_reason(detail)
        if specific:
            return specific
    labels = {
        "static": "Local files or navigation links need repair.",
        "js_policy": "The generated code uses features that are not allowed in a local site.",
        "js_syntax": "The page has a JavaScript syntax error that needs repair.",
        "js_types": "The page has a JavaScript code error that needs repair.",
        "html_lint": "The page’s HTML structure needs repair.",
        "css_lint": "The page’s styles need repair.",
        "browser": "The page did not pass its desktop browser checks.",
        "browser_phone": "The page did not pass its phone layout checks.",
    }
    return labels.get(category, "")


def check_details(report: object) -> str:
    if not isinstance(report, dict):
        return "No saved check details yet."
    lines = ["Checks passed." if report.get("passed") is True else "Checks have not all passed."]
    labels = {
        "static": "Local files and links",
        "js_policy": "Local code rules",
        "js_syntax": "JavaScript syntax",
        "js_types": "JavaScript types",
        "html_lint": "HTML structure",
        "css_lint": "CSS styles",
        "browser": "Desktop browser",
        "browser_phone": "Phone layout",
    }
    checks = report.get("checks")
    if isinstance(checks, dict):
        for name, passed in list(checks.items())[:12]:
            title = labels.get(name, _value(name, 60).replace("_", " ").capitalize())
            lines.append(title + ": " + ("Passed" if passed is True else "Not passed"))
    errors = report.get("errors")
    if isinstance(errors, list):
        lines.extend(_value(error, 1200) for error in errors[:8])
    return "\n".join(lines)
