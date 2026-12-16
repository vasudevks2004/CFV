"""Exercise the trusted Work binding against the unchanged light and dark boards."""

import json
from pathlib import Path

import pytest

from local_foundry.ui.exact_work_design import WORK_SCRIPT


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_work_board_keeps_the_panels_and_uses_real_state(theme):
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWidgets import QApplication

    QtWebEngine = pytest.importorskip("PySide6.QtWebEngineCore")
    app = QApplication.instance() or QApplication([])
    assert app
    page = QtWebEngine.QWebEnginePage()
    directory = Path(__file__).resolve().parents[1] / "local_foundry/assets/exact_design"
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    loaded = []
    page.loadFinished.connect(lambda ok: (loaded.append(ok), loop.quit()))
    timer.start(8000)
    page.load(QUrl.fromLocalFile(str(directory / f"work-{theme}.html")))
    loop.exec()
    assert loaded == [True]

    def run(js):
        result = []
        timer.start(4000)
        page.runJavaScript(js, lambda value: (result.append(value), loop.quit()))
        loop.exec()
        assert result
        return result[0]

    def paint(state):
        return json.loads(
            run(f"""
            ({WORK_SCRIPT})({json.dumps(state)});
            JSON.stringify({{
              text: document.querySelector('.pg').textContent,
              buttons: [...document.querySelectorAll('button[data-naadan-action]')]
                .map(b => [b.dataset.naadanAction,b.disabled]),
              icons: [...document.querySelectorAll('.pg .ck')].map(n => n.className),
              imgs: document.querySelectorAll('.pg img').length,
              panels: document.querySelectorAll('.pg > .pnl').length
            }})
        """)
        )

    empty = paint({"busy": False})
    assert "No saved plan yet." in empty["text"]
    assert "No saved draft yet." in empty["text"]
    assert "Wi-Fi" not in empty["text"]
    assert empty["buttons"] == [["workspace-back-to-chat", False], ["workspace-new-task", False]]

    live = paint(
        {
            "busy": False,
            "title": "Actual project",
            "model": "local model",
            "steps": [
                {"title": "Inspect", "state": "finished"},
                {"title": "Write", "state": "working"},
                {"title": "Review", "state": "queued"},
            ],
            "result": "result.md",
            "can_copy": True,
            "can_export": True,
            "preview": "# Finished draft\n\n## Summary\n\nBlocked <img src=x onerror=alert(1)>.",
        }
    )
    assert live["panels"] == 2
    assert live["icons"] == ["ck done", "ck now", "ck todo"]
    assert "Actual project" in live["text"]
    assert "Finished draft" in live["text"]
    assert "<img src=x onerror=alert(1)>" in live["text"] and live["imgs"] == 0
    assert live["buttons"] == [
        ["workspace-back-to-chat", False],
        ["workspace-new-task", False],
        ["workspace-result", False],
        ["workspace-copy-result", False],
        ["workspace-export-result", False],
    ]
