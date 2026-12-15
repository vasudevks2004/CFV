"""Offline-only voice selection and deliberate user playback."""

from pathlib import PureWindowsPath
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMainWindow, QVBoxLayout, QWidget

from local_foundry import offline_speech
from local_foundry.chat_widgets import ChatMessage
from local_foundry.offline_speech import DesktopVoice, SpeechUnavailable
from local_foundry.ui.read_aloud import ReadAloud, ReadButton
from local_foundry.ui.views.assistant_feed import Feed


class Voice:
    def __init__(self):
        self.spoken = []
        self.completed = False
        self.stops = 0

    def speak(self, text):
        self.spoken.append(text)

    def done(self):
        return self.completed

    def stop(self):
        self.stops += 1


@pytest.fixture
def playback(qtbot):
    window = QMainWindow()
    qtbot.addWidget(window)
    window.setCentralWidget(QWidget())
    window.resize(680, 600)
    layout = QVBoxLayout(window.centralWidget())
    voice = Voice()
    reader = ReadAloud(window, lambda: voice)
    chat = ChatMessage("assistant", "**Hello**", reader=reader)
    user = ChatMessage("user", "Unspoken", reader=reader)
    feed = Feed("Assistant conversation", follow=True)
    feed.reader = reader
    feed._message("Second reply", user=False)
    for widget in (chat, user, feed):
        layout.addWidget(widget)
    window.show()
    qtbot.wait(20)
    assert not user.findChildren(ReadButton)
    assert not chat.read.isVisible() and not voice.spoken
    chat.finish()
    assert chat.read.isVisible() and not voice.spoken
    yield window, reader, voice, chat.read, feed.findChild(ReadButton)
    reader.stop()


def test_explicit_switch_stop_hide_and_completion(playback, qtbot):
    _, reader, voice, first, second = playback
    first.click()
    assert voice.spoken == ["Hello"]
    assert first.text() == "Stop" and "Stop" in first.accessibleName()
    second.click()
    assert first.text() == "Read aloud" and second.text() == "Stop"
    assert voice.spoken == ["Hello", "Second reply"] and voice.stops == 1
    second.click()
    assert reader.active is None and voice.stops == 2 and not reader.timer.isActive()
    first.click()
    voice.completed = True
    qtbot.waitUntil(lambda: first.text() == "Read aloud")
    assert reader.active is None and voice.stops == 2
    second.click()
    second.hide()
    assert reader.active is None and voice.stops == 3


@pytest.mark.parametrize("stage", ["speak", "done", "stop"])
def test_voice_failure_resets_controls(playback, monkeypatch, stage):
    window, reader, voice, button, _ = playback

    def unavailable(*_args):
        raise SpeechUnavailable("Offline voice unavailable")

    monkeypatch.setattr(voice, stage, unavailable)
    button.click()
    if stage == "done":
        reader._poll()
    elif stage == "stop":
        button.click()
    assert button.text() == "Read aloud" and reader.active is None
    assert not reader.timer.isActive()
    assert window.statusBar().currentMessage() == "Offline voice unavailable"


def _token(language, name="TTS_MS_TEST", vendor="Microsoft"):
    attrs = {"Vendor": vendor, "Language": language}
    return SimpleNamespace(
        Id=str(
            PureWindowsPath("HKEY_LOCAL_MACHINE", "SOFTWARE", "Microsoft", "Speech", "Voices", "Tokens", name)
        ),
        GetAttribute=attrs.__getitem__,
    )


def _device(tokens):
    calls = []
    device = object.__new__(DesktopVoice)
    device._errors = (OSError,)
    device._speaker = SimpleNamespace(
        GetVoices=lambda: SimpleNamespace(Count=len(tokens), Item=tokens.__getitem__),
        Speak=lambda *args: calls.append(args),
        WaitUntilDone=lambda delay: delay == 0,
    )
    return device, calls


def test_installed_voices_only_and_xml_is_inert_plain_text():
    english = _token("409")
    voices = [_token("409", "Online"), _token("409", vendor="Unknown"), english]
    device, calls = _device(voices)
    text = '<voice required="language=invalid"><audio src="https://example.invalid"/></voice>'
    device.speak(text)
    assert device._speaker.Voice == english
    assert calls == [(text, 19)]  # async, purge pending audio, never interpret XML
    assert device.done()
    device.stop()
    assert calls[-1] == ("", 19)
    with pytest.raises(SpeechUnavailable, match="Malayalam"):
        device.speak("Hello മലയാളം")
    assert len(calls) == 2
    malayalam = _token("44c")
    voices.append(malayalam)
    device.speak("മലയാളം")
    assert device._speaker.Voice == malayalam
    voices.clear()
    with pytest.raises(SpeechUnavailable, match="installed"):
        device.speak("test")


def test_unsupported_platform_has_no_service_fallback(monkeypatch):
    monkeypatch.setattr(offline_speech, "is_windows", lambda: False)
    with pytest.raises(SpeechUnavailable, match="Windows"):
        DesktopVoice()


def test_platform_diagnostics_do_not_echo_content():
    device, _ = _device([_token("409")])

    def fail(*_args):
        raise OSError("synthetic private content")

    device._speaker.Speak = device._speaker.WaitUntilDone = fail
    for action in (lambda: device.speak("synthetic private content"), device.done, device.stop):
        with pytest.raises(SpeechUnavailable) as error:
            action()
        assert "private" not in str(error.value)
