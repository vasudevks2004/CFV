"""Native visual message contracts: safe labels, copy behavior and responsive layout."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTextBrowser

from local_foundry.chat_widgets import ChatMessage
from local_foundry.lesson_visual_widgets import LessonVisual

SPEC = {
    "version": 1,
    "title": "Render vs redirect",
    "flows": [
        {
            "title": "Render",
            "steps": ["GET /home/", "Django renders home.html", "200 HTML response"],
            "note": "The browser stays at /home/.",
        },
        {
            "title": "Redirect",
            "steps": ["GET /home/", "302 + Location: /login/", "GET /login/", "200 HTML response"],
            "note": "The browser makes another request and shows /login/.",
        },
    ],
}


def fence(spec=SPEC):
    return "```naadan-visual\n" + json.dumps(spec) + "\n```"


def ordered_flow(strip, *, vertical):
    ordered = [widget for pair in zip(strip.nodes, strip.arrows, strict=False) for widget in pair] + [
        strip.nodes[-1]
    ]
    if vertical:
        return strip.nodes[-1].geometry().bottom() < strip.height() and all(
            first.geometry().bottom() < second.geometry().top()
            for first, second in zip(ordered, ordered[1:], strict=False)
        )
    return all(
        first.geometry().right() < second.geometry().left()
        for first, second in zip(ordered, ordered[1:], strict=False)
    )


def test_visual_stays_between_explanation_and_following_text(qtbot):
    source = "Before the diagram.\n\n" + fence() + "\n\nAfter the diagram.\n\n```python\nx = 1\n```"
    message = ChatMessage("assistant", source)
    qtbot.addWidget(message)
    message.show()
    message.finish()
    children = [message.body_layout.itemAt(index).widget() for index in range(message.body_layout.count())]
    assert isinstance(children[0], QTextBrowser) and "Before" in children[0].toPlainText()
    assert isinstance(children[1], LessonVisual)
    assert isinstance(children[2], QTextBrowser) and "After" in children[2].toPlainText()
    assert len(message.findChildren(LessonVisual)) == 1
    buttons = [
        button for button in message.findChildren(QPushButton) if button.text().startswith("Copy code")
    ]
    assert len(buttons) == 1
    buttons[0].click()
    assert QApplication.clipboard().text() == "x = 1\n"
    next(button for button in message.findChildren(QPushButton) if button.text() == "Copy").click()
    assert QApplication.clipboard().text() == source


def test_user_visual_fences_are_reference_text_and_markup_never_executes(qtbot):
    spec = {**SPEC, "title": '<img src="https://example.invalid/tracker">'}
    assistant = ChatMessage("assistant", fence(spec))
    user = ChatMessage("user", fence(spec))
    qtbot.addWidget(assistant)
    qtbot.addWidget(user)
    assert not user.findChildren(LessonVisual)
    labels = assistant.findChildren(QLabel)
    title = next(label for label in labels if label.accessibleName() == spec["title"])
    assert title.textFormat() == Qt.TextFormat.PlainText
    assert all(not browser.openLinks() and not browser.openExternalLinks() for browser in assistant.browsers)


def test_partial_and_invalid_visual_source_remains_copyable(qtbot):
    message = ChatMessage("assistant", '```naadan-visual\n{"version":1,')
    qtbot.addWidget(message)
    assert not message.findChildren(LessonVisual)
    assert "version" in message.browser.toPlainText()
    message.update_text(fence())
    assert len(message.findChildren(LessonVisual)) == 1
    strip = message.findChildren(LessonVisual)[0]
    message.update_text(fence() + "\n\nThe same diagram with more explanation.")
    assert message.findChildren(LessonVisual)[0] is strip
    message.finish()
    assert message.code_layout.count() == 0
    message.update_text('```naadan-visual\n{"version":99}\n```')
    message.finish()
    assert not message.findChildren(LessonVisual)
    assert message.code_layout.count() == 1


def test_compact_and_wide_flows_keep_every_node_inside_the_card(qtbot):
    visual = LessonVisual(SPEC)
    qtbot.addWidget(visual)
    visual.setFixedWidth(300)
    visual.show()
    visual.adjustSize()
    qtbot.waitUntil(lambda: all(strip.compact for strip in visual.strips))
    visual.adjustSize()
    qtbot.waitUntil(lambda: all(ordered_flow(strip, vertical=True) for strip in visual.strips))
    qtbot.waitUntil(
        lambda: all(
            note is None or note.geometry().top() > strip.geometry().bottom()
            for _, _, strip, note in visual.panels
        )
    )
    for strip in visual.strips:
        assert all(node.width() <= strip.width() for node in strip.nodes)
        assert all(
            node.geometry().left() >= 0 and node.geometry().right() < strip.width() for node in strip.nodes
        )
        assert [arrow.text() for arrow in strip.arrows] == ["↓"] * len(strip.arrows)
        ordered = [widget for pair in zip(strip.nodes, strip.arrows, strict=False) for widget in pair] + [
            strip.nodes[-1]
        ]
        assert all(
            first.geometry().bottom() < second.geometry().top()
            for first, second in zip(ordered, ordered[1:], strict=False)
        )
        assert strip.nodes[-1].geometry().bottom() < strip.height()
    visual.setFixedWidth(440)
    visual.adjustSize()
    qtbot.waitUntil(lambda: all(strip.width() > 350 for strip in visual.strips))
    assert all(strip.compact for strip in visual.strips)
    visual.setFixedWidth(1000)
    visual.adjustSize()
    qtbot.waitUntil(lambda: all(strip.compact is False for strip in visual.strips))
    visual.adjustSize()
    qtbot.waitUntil(lambda: all(ordered_flow(strip, vertical=False) for strip in visual.strips))
    qtbot.waitUntil(
        lambda: all(
            note is None or note.geometry().top() > strip.geometry().bottom()
            for _, _, strip, note in visual.panels
        )
    )
    for strip in visual.strips:
        assert [arrow.text() for arrow in strip.arrows] == ["→"] * len(strip.arrows)
        assert all(
            node.geometry().left() >= 0 and node.geometry().right() < strip.width() for node in strip.nodes
        )
        ordered = [widget for pair in zip(strip.nodes, strip.arrows, strict=False) for widget in pair] + [
            strip.nodes[-1]
        ]
        assert all(
            first.geometry().right() < second.geometry().left()
            for first, second in zip(ordered, ordered[1:], strict=False)
        )


def test_long_identifiers_wrap_instead_of_clipping(qtbot):
    spec = {**SPEC, "flows": [{"title": "Long identifiers", "steps": ["A" * 120, "Finished"], "note": ""}]}
    visual = LessonVisual(spec)
    qtbot.addWidget(visual)
    visual.setFixedWidth(300)
    visual.show()
    visual.adjustSize()
    qtbot.waitUntil(lambda: visual.strips[0].compact)
    label = visual.strips[0].labels[0]
    assert label.accessibleName() == "A" * 120
    assert "\u200b" in label.text()
    assert label.heightForWidth(label.width()) > label.fontMetrics().height()
    qtbot.waitUntil(lambda: label.height() >= label.heightForWidth(label.width()))
