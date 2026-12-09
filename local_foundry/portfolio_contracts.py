"""Bounded schemas for the existing offline portfolio workflow."""

from local_foundry.tools import STRING, object_schema

CHECK_SCHEMA = object_schema(
    {
        "selector": {
            "type": "string",
            "maxLength": 100,
            "pattern": r"^(?:[#.][A-Za-z_][\w-]*|main|nav|header|footer|h1|h2|button|a)$",
            "description": (
                "A single visible element ID/class selector or listed visible "
                "tag. Never script, style, img or metadata."
            ),
        },
        "action": {"enum": ["visible", "click"]},
        "description": {
            "type": "string",
            "maxLength": 500,
            "description": "Human-readable explanation of the check, not expected DOM text.",
        },
        "expected_text": {
            "type": "string",
            "maxLength": 80,
            "description": (
                "Optional exact literal element text AFTER the action. Omit if "
                "unsure. Never describe behavior here."
            ),
        },
    },
    ["selector", "action"],
)

SPEC_SCHEMA = object_schema(
    {
        "title": STRING,
        "summary": STRING,
        "acceptance": {"type": "array", "minItems": 2, "maxItems": 6, "items": CHECK_SCHEMA},
    },
    ["title", "summary", "acceptance"],
)

FILES_SCHEMA = object_schema(
    {
        "files": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": object_schema(
                {
                    "path": {"enum": ["index.html", "style.css", "app.js"]},
                    "content": {"type": "string", "maxLength": 100000},
                },
                ["path", "content"],
            ),
        }
    },
    ["files"],
)
