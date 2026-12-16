"""Frozen desktop entry point; worker mode never accidentally launches a GUI."""

import contextlib
import json
import multiprocessing
import os
import subprocess
import sys
from pathlib import Path

WORKER_ARGUMENT_INDEX = 2
COMPOSER_MIN_HEIGHT = 38
COMPOSER_MAX_SINGLE_LINE_HEIGHT = 48
COMPOSER_MAX_HEIGHT = 126


def main() -> int:
    multiprocessing.freeze_support()
    if len(sys.argv) > WORKER_ARGUMENT_INDEX and sys.argv[1] == "-m":
        worker = sys.argv[2]
        allowed = {"local_foundry.browser_worker", "local_foundry.image_worker"}
        runtime = os.environ.get("NAADAN_TOOL_PYTHON", "")
        if (
            worker not in allowed
            or not runtime
            or not Path(runtime).is_file()
            or Path(runtime).resolve() == Path(sys.executable).resolve()
        ):
            result = {
                "passed": False,
                "errors": [
                    "This optional tool requires a separately configured Python/browser or image runtime. "
                    "Chat and Work drafting remain available."
                ],
            }
            if sys.stdout:
                print(json.dumps(result))
            return 1
        environment = os.environ.copy()
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        environment["PYTHONPATH"] = str(root / "tool-runtime")
        # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
        process = subprocess.run(  # noqa: S603
            [runtime, "-B", "-P", "-m", worker, *sys.argv[3:]],
            check=False,
            env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return process.returncode
    if "--self-check" in sys.argv:
        import PySide6.QtCore
        import PySide6.QtGui
        import PySide6.QtSvg
        import PySide6.QtWebEngineWidgets
        import PySide6.QtWidgets

        from local_foundry.config import ROOT
        from local_foundry.release_update import trusted_public_key

        required = [
            ROOT / "local_foundry/assets/brand/naadan.ico",
            ROOT / "scripts/phone-network.ps1",
            ROOT / "templates/portfolio/index.html",
        ]
        missing = [str(path) for path in required if not path.is_file()]
        application = PySide6.QtWidgets.QApplication.instance() or PySide6.QtWidgets.QApplication([])
        icon_ok = not PySide6.QtGui.QIcon(str(required[0])).isNull()
        from local_foundry.chat_widgets import ChatMessage, Composer
        from local_foundry.lesson_visual_widgets import LessonVisual
        from local_foundry.lesson_visuals import django_request_visual, visual_fence

        message = ChatMessage("assistant", visual_fence(django_request_visual()))
        visual_ok = len(message.findChildren(LessonVisual)) == 1
        message.deleteLater()
        composer = Composer()
        short_height = composer.height()
        composer.setPlainText("First line\nSecond line\nThird line\nFourth line")
        composer_ok = (
            COMPOSER_MIN_HEIGHT <= short_height <= COMPOSER_MAX_SINGLE_LINE_HEIGHT
            and short_height < composer.height() <= COMPOSER_MAX_HEIGHT
        )
        composer.clear()
        composer_ok = composer_ok and composer.height() == short_height
        composer.deleteLater()
        from local_foundry.answer_preferences import initial_record, normalize_profile
        from local_foundry.preferences_ui import AnswerPreferencesDialog, PreferenceQuestion
        from local_foundry.work_ui import WorkStatusPanel

        preferences = AnswerPreferencesDialog(initial_record()["profile"])
        preferences.style_choice.setCurrentIndex(preferences.style_choice.findData("concise"))
        selected = normalize_profile(preferences.profile())
        preference_ok = (
            selected["style"] == "concise"
            and selected["length"] == "brief"
            and not selected["examples"]
            and not selected["visuals"]
            and not preferences.for_new_chats.isChecked()
        )
        question = PreferenceQuestion()
        choices = []
        question.chosen.connect(choices.append)
        skip = next(
            button
            for button in question.findChildren(PySide6.QtWidgets.QPushButton)
            if button.text() == "Skip"
        )
        skip.click()
        preference_ok = preference_ok and choices == ["Skip and answer using the default style"]
        work = WorkStatusPanel()
        work.set_steps(
            [
                {"title": "Draft the result", "state": "working"},
                {"title": "Save the result", "state": "queued"},
            ]
        )
        work_ok = work.summary.text() == "Current step: Draft the result"
        work.finish("stopped")
        work_ok = work_ok and work.summary.text().startswith("Work stopped.")
        work.set_steps(
            [
                {"title": "Draft the result", "state": "finished"},
                {"title": "Save the result", "state": "finished"},
            ]
        )
        work.set_result("work/self-check/result.md")
        opened = []
        work.open_result.connect(lambda: opened.append(True))
        work.open_button.click()
        work_ok = (
            work_ok
            and work.summary.text() == "Steps completed"
            and work.open_button.isEnabled()
            and opened == [True]
        )
        from local_foundry.sites import SOURCE_NAMES
        from local_foundry.sites_ui import SitesPage

        sites = SitesPage()
        sites.new_site()
        sites.name.setText("Desktop self-check")
        sites.prompt.setPlainText("Create a small local website.")
        sites_ok = (
            sites.site_id == ""
            and sites.prompt.toPlainText() == "Create a small local website."
            and set(SOURCE_NAMES) == {"index.html", "style.css", "app.js"}
        )
        sites.set_preview("https://example.invalid/")
        sites_ok = sites_ok and not sites._preview_url
        sites.show_preview_unavailable("No checked version yet.")
        sites.set_readiness(True, False, "Self-check: website tools need setup")
        sites_ok = (
            sites_ok
            and not sites.submit_button.isEnabled()
            and sites.prompt.isEnabled()
            and sites.image_mode.itemText(0) == "Fit width"
            and sites.image_mode.itemText(1) == "Actual size"
            and sites.detach_gallery() is sites.gallery_widget
        )
        from local_foundry.update_activation import UpdateActivationMonitor

        exact_ok = True
        if (ROOT / "local_foundry/assets/exact_design/manifest.json").is_file():
            from local_foundry.ui.exact_design_view import smoke_exact_design

            exact_ok = smoke_exact_design()
        running_release = UpdateActivationMonitor().running_identity()
        for widget in (preferences, question, work, sites):
            widget.deleteLater()
        result = {
            "ok": not missing
            and icon_ok
            and visual_ok
            and preference_ok
            and work_ok
            and composer_ok
            and sites_ok
            and exact_ok,
            "frozen": bool(getattr(sys, "frozen", False)),
            "qt_version": PySide6.QtCore.qVersion(),
            "missing": missing,
            "qt_platform": application.platformName(),
            "brand_icon_loaded": icon_ok,
            "inline_visual_rendered": visual_ok,
            "answer_preference_controls_functional": preference_ok,
            "work_progress_and_result_controls_functional": work_ok,
            "compact_expanding_composer_functional": composer_ok,
            "sites_controls_and_local_preview_boundary_functional": sites_ok,
            "exact_uploaded_frontend_functional": exact_ok,
            "running_version": running_release.version,
            "running_build_id": running_release.build_id,
            "trusted_release_key_bytes": len(trusted_public_key()),
            "optional_image_browser_runtime_bundled": False,
        }
        if "--result" in sys.argv:
            Path(sys.argv[sys.argv.index("--result") + 1]).write_text(json.dumps(result), encoding="utf-8")
        if sys.stdout:
            print(json.dumps(result))
        return 0 if result["ok"] else 1
    if "--wait-for-exit" in sys.argv:
        import psutil

        try:
            target = int(sys.argv[sys.argv.index("--wait-for-exit") + 1])
            if target <= 0 or target == os.getpid():
                raise ValueError("Invalid previous app process.")
            with contextlib.suppress(psutil.NoSuchProcess):
                psutil.Process(target).wait(timeout=60)
        except (ValueError, IndexError, psutil.TimeoutExpired):
            from local_foundry.desktop import _show_error

            _show_error(
                "The previous naadan.ai is still closing. Open the new version again after it has finished. "
                "No process was terminated."
            )
            return 2
    from local_foundry.desktop import main as run

    return run()


if __name__ == "__main__":
    raise SystemExit(main())
