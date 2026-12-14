"""Missing assets remain real failures until the three-file site is corrected."""

import json

import pytest

from local_foundry.config import Config
from local_foundry.events import State, Task
from local_foundry.sites import SiteBuilder, SiteLibrary
from local_foundry.webcheck import static_check
from tests.test_sites import sources


class AssetModel:
    def __init__(self, candidates):
        self.candidates = candidates
        self.generated = 0
        self.repair_messages = []

    def structured(self, model, messages, schema, cancel, **kwargs):
        cancel.check()
        if "acceptance" in schema["properties"]:
            return {
                "title": "Local portfolio",
                "summary": "A local portfolio with clearly marked missing information.",
                "acceptance": [
                    {"selector": "main", "action": "visible"},
                    {"selector": "#hours", "action": "click"},
                ],
            }
        if self.generated:
            self.repair_messages.append(messages[-1]["content"])
        value = self.candidates[min(self.generated, len(self.candidates) - 1)]
        self.generated += 1
        return {"files": [{"path": name, "content": text} for name, text in value.items()]}


def setup_builder(tmp_path, monkeypatch, candidates):
    library = SiteLibrary(tmp_path / "projects")
    site = library.create_site("Local portfolio", "Keep the existing working page.")
    original = sources("Existing page")
    with library.build_guard(site["id"]):
        attempt, folder = library.begin_attempt(site["id"], "Keep the existing working page.")
        library.save_sources(folder / "round-1", original)
        previous = library.promote(
            site["id"], attempt, original, "Previously checked page.", {"passed": True}
        )
    model = AssetModel(candidates)
    builder = SiteBuilder(Config(home=tmp_path / "data", project_root=tmp_path / "projects"), model, library)
    monkeypatch.setattr(builder, "_prerequisites", lambda folder: None)
    audits = []

    def check(folder, acceptance, task):
        # Until a corrected candidate passes, the checked version stays current.
        assert library.get_site(site["id"])["current_version_id"] == previous["current_version_id"]
        audit = static_check(folder)
        audits.append(audit)
        return {"passed": audit["passed"], "reports": {"static": audit}}

    monkeypatch.setattr(builder, "check", check)
    return library, site, previous, original, model, builder, audits


@pytest.mark.parametrize(
    "missing,element,label",
    [
        (
            "images/portrait.jpg",
            '<img src="images/portrait.jpg" alt="Portrait">',
            "Photo placeholder — add your photograph",
        ),
        (
            "resume.pdf",
            '<a href="resume.pdf" download>Download resume</a>',
            "Resume placeholder — no resume has been added",
        ),
    ],
)
def test_missing_asset_is_rejected_then_placeholder_repair_is_promoted(
    tmp_path, monkeypatch, missing, element, label
):
    broken = sources("Local portfolio")
    broken["index.html"] = broken["index.html"].replace("</main>", element + "\n</main>")
    corrected = dict(broken)
    corrected["index.html"] = corrected["index.html"].replace(
        element, f'<p class="asset-placeholder">{label}</p>'
    )
    library, site, previous, original, model, builder, audits = setup_builder(
        tmp_path, monkeypatch, [broken, corrected]
    )
    request = "Add my photo and resume. Missing information must be clearly labelled, never invented."
    try:
        outcome = builder.run(site["id"], request, Task())
        assert [audit["passed"] for audit in audits] == [False, True]
        assert f"Broken link: {missing}" in audits[0]["errors"]
        assert outcome["passed"] and outcome["rounds"] == 2
        assert model.generated == 2 and missing in model.repair_messages[0]
        saved = library.get_site(site["id"])
        assert len(saved["versions"]) == 2
        assert library.get_bundle(site["id"], previous["current_version_id"]) == original
        assert library.get_bundle(site["id"]) == corrected
        assert corrected["app.js"] == original["app.js"]  # Existing interaction is preserved.
        folder = library.root / site["id"] / "attempts" / saved["last_attempt"]["id"]
        assert missing in (folder / "round-1/index.html").read_text(encoding="utf-8")
        assert label in (folder / "round-2/index.html").read_text(encoding="utf-8")
        assert json.loads((folder / "attempt.json").read_text(encoding="utf-8"))["prompt"] == request
    finally:
        builder.close_preview()


def test_repeated_missing_photo_never_overwrites_checked_version(tmp_path, monkeypatch):
    broken = sources("Broken photo")
    broken["index.html"] = broken["index.html"].replace(
        "</main>", '<img src="images/portrait.jpg" alt="Portrait">\n</main>'
    )
    library, site, previous, original, model, builder, audits = setup_builder(tmp_path, monkeypatch, [broken])
    task = Task()
    request = "Add my photo using a clearly marked placeholder if it is unavailable."
    try:
        outcome = builder.run(site["id"], request, task)
        assert not outcome["passed"] and task.state == State.FAILED
        assert model.generated == 5 and len(audits) == 5
        assert all(not audit["passed"] for audit in audits)
        saved = library.get_site(site["id"])
        assert saved["current_version_id"] == previous["current_version_id"]
        assert len(saved["versions"]) == 1 and library.get_bundle(site["id"]) == original
        folder = library.root / site["id"] / "attempts" / saved["last_attempt"]["id"]
        assert (folder / "round-5/index.html").exists()
        assert json.loads((folder / "attempt.json").read_text(encoding="utf-8"))["prompt"] == request
    finally:
        builder.close_preview()
