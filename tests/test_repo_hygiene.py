"""Public documents and exported evidence must be safe to distribute."""

import json
from pathlib import Path

import pytest

from scripts.check_readme_links import destinations, resolve
from scripts.scrub_evidence import clean_text, inputs, scrub


def test_readme_includes_rendered_links_but_excludes_code(tmp_path: Path) -> None:
    doc = tmp_path / "README.md"
    doc.write_text(
        "[See][guide] ![diagram](graph.svg) `[example](missing.txt)`\n\n"
        '[guide]: notes.md#next-steps\n\n<a href="more.md">more</a>\n',
        encoding="utf-8",
    )
    assert destinations(doc) == ["notes.md#next-steps", "graph.svg", "more.md"]
    (tmp_path / "notes.md").write_text("## Next steps\n", encoding="utf-8")
    assert resolve(tmp_path, doc, "notes.md#next-steps", "group/repo") is None
    for target in ("missing.txt", "notes.md#missing", "../../../private", "http://example.com"):
        with pytest.raises(ValueError):
            resolve(tmp_path, doc, target, "group/repo")
    for source, target in ((doc, "../../releases"), (tmp_path / "mobile/README.md", "../../../releases")):
        assert resolve(tmp_path, source, target, "group/repo") == "https://github.com/group/repo/releases"


def test_redaction_preserves_public_hashes_and_is_idempotent(tmp_path: Path) -> None:
    export = tmp_path / "results.json"
    account = "fixture-name"
    profile = "C:" + "\\Users\\" + account
    original = {
        "checks": [{"prompt": "private", "file": profile + r"\AppData\Local\app", "passed": True}],
        "sha256": "f" * 64,
        "lan": "192.168.1.2",
        "network": {"subnet": "private"},
        "nested": json.dumps({"user": profile + r"\Desktop\demo"}),
    }
    export.write_text(json.dumps(original), encoding="utf-8")
    cleaned = scrub(export, (account,))
    assert all(value not in cleaned for value in (b"private", b"fixture-name", b"192.168.1.2"))
    result = json.loads(cleaned)
    assert result["sha256"] == original["sha256"]
    assert result["checks"][0]["passed"] is True
    assert result["checks"][0]["file"] == r"%LOCALAPPDATA%\app"
    export.write_bytes(cleaned)
    assert scrub(export, (account,)) == cleaned


def test_redaction_refuses_ambiguous_records_and_unreviewed_files(tmp_path: Path) -> None:
    source = tmp_path / "data.json"
    source.write_text('{"192.168.1.2":1,"192.168.1.3":2}', encoding="utf-8")
    with pytest.raises(ValueError, match="merge"):
        scrub(source, ())
    (tmp_path / "screen.png").write_bytes(b"image")
    with pytest.raises(ValueError):
        inputs([tmp_path])
    with pytest.raises(ValueError, match="Export"):
        inputs([Path(__file__).resolve().parents[1] / "artifacts"])


def test_redaction_removes_secrets_and_preserves_generic_examples() -> None:
    assert clean_text("owner@company.example Bearer sample-token") == "[email] [authorization]"
    assert clean_text("http://127.0.0.1:11434") == "http://127.0.0.1:11434"
    assert clean_text("/home/fixture/doc and /Users/fixture/file") == "<home>/doc and <home>/file"
