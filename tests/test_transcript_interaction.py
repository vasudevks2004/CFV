"""Exercise both real transcript widgets with synthetic streams, keys and layout changes."""

from datetime import UTC, datetime

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QScrollArea

from local_foundry.app import Window
from local_foundry.chat_widgets import MARKDOWN, ChatMessage
from local_foundry.config import Config
from local_foundry.lesson_visual_widgets import LessonVisual
from local_foundry.lesson_visuals import django_request_visual, visual_fence

LINES = "".join(f"Reading line {i} with a few words.\n\n" for i in range(45))


@pytest.fixture
def desktop(qtbot, tmp_path, monkeypatch):
    for name in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, name, lambda self: None)
    window = Window(Config(home=tmp_path / "home", project_root=tmp_path / "projects"))
    qtbot.addWidget(window)
    window.resize(860, 680)
    window.show()
    qtbot.wait(40)
    yield window
    window.close()


def token(window, text):
    window.on_event({"kind": "token", "state": "working", "text": text})


def start(window, assistant):
    if assistant:
        window.nav.setCurrentRow(8)
        a = window.assistants
        now = datetime.now(UTC)
        a.context.append("user", "Earlier question", now)
        a.context.append("assistant", LINES, now)
        a.context.append("user", "More", now)
        a.partial = ""
        a.refresh(bottom=True)
        return a.page.transcript, a.receive, a.finish
    window.add_message("assistant", LINES).finish()
    window.add_message("user", "More")
    window.active_message = window.add_message("assistant", "")
    return (
        window.chat_scroll,
        lambda text: token(window, text),
        lambda: window.show_result(window.partial + window.pending_tokens),
    )


def at_bottom(scroll: QScrollArea):
    bar = scroll.verticalScrollBar()
    return bar.maximum() > 500 and bar.value() == bar.maximum()


@pytest.mark.parametrize("assistant", [False, True])
def test_read_while_answering_and_jump_after_completion(assistant, desktop, qtbot):
    scroll, append, finish = start(desktop, assistant)
    qtbot.waitUntil(lambda: at_bottom(scroll))
    bar = scroll.verticalScrollBar()
    assert not scroll.jump.isVisible()
    append("Starting\n")
    qtbot.wait(80)
    bar.setValue(260)
    qtbot.waitUntil(scroll.jump.isVisible)
    assert scroll.jump.accessibleName() == "Jump to latest message"
    assert scroll.jump.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert scroll.viewport().rect().contains(scroll.jump.geometry())
    for part in ("A **bold** answer.\n", LINES, "മലയാളം", "\n  last "):
        append(part)
    qtbot.wait(100)
    assert bar.value() == 260
    if assistant:
        desktop.assistants.refresh()
        qtbot.wait(80)
        assert bar.value() == 260
    append("pending")
    finish()
    qtbot.wait(120)
    assert bar.value() == 260 and scroll.jump.isVisible()
    if assistant:
        assert desktop.assistants.context.messages()[-1].text.endswith("last pending")
    else:
        assert desktop.active_message.text.endswith("last pending")
    scroll.jump.setFocus()
    qtbot.keyClick(scroll.jump, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: at_bottom(scroll))
    assert not scroll.jump.isVisible()


@pytest.mark.parametrize("assistant", [False, True])
def test_resume_and_follow_only_at_end(assistant, desktop, qtbot):
    scroll, append, finish = start(desktop, assistant)
    qtbot.waitUntil(lambda: at_bottom(scroll))
    bar = scroll.verticalScrollBar()
    bar.setValue(120)
    qtbot.mouseClick(scroll.jump, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: at_bottom(scroll))
    old = bar.maximum()
    append(LINES)
    qtbot.waitUntil(lambda: bar.maximum() > old and at_bottom(scroll))
    bar.setValue(30)
    bar.setValue(bar.maximum() - 8)
    assert not scroll.jump.isVisible()
    append(LINES)
    qtbot.wait(100)
    finish()
    qtbot.wait(100)
    assert at_bottom(scroll)
    bar.setValue(60)
    scroll.setFocus()
    qtbot.keyClick(scroll, Qt.Key.Key_End, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: at_bottom(scroll))


def test_wheel_over_reply_and_new_chat_reset(desktop, qtbot):
    scroll, append, _ = start(desktop, False)
    append(LINES)
    qtbot.waitUntil(lambda: at_bottom(scroll))
    qtbot.wait(80)
    bar = scroll.verticalScrollBar()
    target = desktop.active_message.browser.viewport()
    pos = QPointF(20, target.height() - 50)
    event = QWheelEvent(
        pos,
        target.mapToGlobal(pos),
        QPoint(),
        QPoint(0, 240),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.ScrollUpdate,
        False,
    )
    QApplication.sendEvent(target, event)
    assert bar.value() < bar.maximum() and scroll.jump.isVisible()
    desktop.new_chat()
    assert scroll.following and not scroll.jump.isVisible()


def test_chunk_coalescing_render_once_and_final_parity(desktop, qtbot, monkeypatch):
    message = desktop.active_message = desktop.add_message("assistant", "")
    chunks = ["മല", "യാളം", " **bold**\n\n", "~~~python\n", 'print("x")', "\n~~~\n"]
    source = "".join(chunks)
    calls = []
    original = MARKDOWN.parse

    def parse(text, *args, **kwargs):
        calls.append(text)
        return original(text, *args, **kwargs)

    monkeypatch.setattr(MARKDOWN, "parse", parse)
    draws = []
    message.browser.textChanged.connect(lambda: draws.append(True))
    for chunk in chunks:
        token(desktop, chunk)
    assert not draws and desktop.stream_timer.isActive()
    qtbot.waitUntil(lambda: desktop.partial == source)
    assert message.text == source and calls == [] and len(draws) == 1
    assert not message.read.isVisible()
    desktop.change_theme("light")
    assert not calls
    # The model result may have post-processed diagrams absent from the raw stream.
    token(desktop, "end")
    final = source + "end\n\n" + visual_fence(django_request_visual())
    desktop.show_result(final)
    qtbot.wait(100)
    assert calls == [final]
    assert desktop.pending_tokens == "" and desktop.partial == source + "end"
    assert message.text == final and message.read.isVisible()
    spoken = message.read.content()
    assert "naadan-visual" not in spoken and django_request_visual()["title"] in spoken
    assert django_request_visual()["flows"][0]["steps"][0] in spoken
    assert message.code_layout.count() == len(message.findChildren(LessonVisual)) == 1
    history = ChatMessage("assistant", final, desktop.messages_widget)
    history.finish()
    assert [b.toPlainText() for b in message.browsers] == [b.toPlainText() for b in history.browsers]


def test_coalescing_assistant_and_preserving_last_pending_text_on_stop(desktop, qtbot):
    _, append, _ = start(desktop, True)
    a = desktop.assistants
    label = a.page.live
    for _ in range(100):
        append("പ")
    assert label.text() == "Thinking…"
    qtbot.waitUntil(lambda: label.text() == "പ" * 100)
    append("tail")
    a.finish("Reply stopped.")
    qtbot.wait(100)
    assert label.text() == "പ" * 100 + "tail\n\nReply stopped."
    assert label.text() == a.context.messages()[-1].text
    assert a.page.live is None and a.page.transcript.live_read.isVisible()
