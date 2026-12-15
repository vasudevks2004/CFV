"""Exercise real Qt and cancellation with synthetic input only. Never read a hardware microphone."""

from threading import Event

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt

from local_foundry import voice_call
from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.offline_speech import SpeechUnavailable
from local_foundry.ui import call_dialog
from local_foundry.ui.views.call import Phase

PCM = b"\0\x10" * 8000


class Microphone:
    def __init__(self):
        self.live = False
        self.starts = 0
        self.block = PCM

    def check(self):
        assert not self.live

    def start(self):
        assert not self.live
        self.live = True
        self.starts += 1

    def read(self):
        assert self.live
        return self.block

    def close(self):
        self.live = False


class Voice:
    def __init__(self):
        self.spoken = []
        self.playing = False

    def check_english(self):
        assert not self.playing

    def speak(self, text):
        self.playing = True
        self.spoken.append(text)

    def done(self):
        return not self.playing

    def stop(self):
        self.playing = False


@pytest.fixture
def call(qtbot, monkeypatch, tmp_path):
    for name in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, name, lambda self: None)
    voice = Voice()
    monkeypatch.setattr(call_dialog, "DesktopVoice", lambda: voice)
    monkeypatch.setattr(call_dialog, "check_recognizer", lambda: None)
    monkeypatch.setattr(call_dialog, "Microphone", Microphone)
    monkeypatch.setattr(voice_call, "recognize", lambda *_: "remind me tomorrow")
    w = Window(Config(home=tmp_path / "home", project_root=tmp_path / "projects"))
    qtbot.addWidget(w)
    w.resize(860, 680)
    w.show()
    qtbot.wait(50)
    w.composer.setPlainText("untouched draft")
    w.call_button.click()
    c = w.voice_call
    c.test_voice = voice
    monkeypatch.setattr(c, "_foreground", lambda: True)
    c.requests = []

    def stream(model, messages, cancel, context):
        assert (model, context) == (w.config.model, w.config.context)
        c.requests.append(messages)
        yield {"message": {"content": "<tag>Plain text</tag>"}, "done": True}

    monkeypatch.setattr(w.api, "stream", stream)
    yield c
    c.reject()
    qtbot.waitUntil(lambda: c.runner.worker is None)
    w.close()


def send_turn(c):
    c.action.click()
    assert c.phase == Phase.LISTENING and c.microphone.live
    c._poll()
    c.action.click()
    assert not c.microphone.live and c.phase == Phase.DECODING


def test_call_controls_transcript_and_isolated_history(call, qtbot):
    c = call
    assert c.isVisible() and c.phase == Phase.OFF and c.microphone.starts == 0
    c.action.click()
    assert c.phase == Phase.READY and not c.microphone.live
    send_turn(c)
    qtbot.waitUntil(lambda: c.phase == Phase.SPEAKING and c.runner.worker is None)
    assert c.test_voice.spoken == ["<tag>Plain text</tag>"]
    assert "<tag>" in c.transcript.toPlainText()
    assert len(c.requests[0]) == 2 and not c.microphone.live
    c.action.click()
    assert c.phase == Phase.READY and not c.test_voice.playing
    qtbot.keyPress(c.action, Qt.Key.Key_V)
    assert c.microphone.live
    c._poll()
    qtbot.keyRelease(c.action, Qt.Key.Key_V)
    qtbot.waitUntil(lambda: c.phase == Phase.SPEAKING and c.runner.worker is None)
    assert c.requests[-1][1:-1] == c.history[:2]
    c.test_voice.playing = False
    c._poll()
    assert c.phase == Phase.READY and not c.resume.isActive()
    c.end.click()
    assert not c.isVisible() and not c.history and not c.transcript.toPlainText()
    assert not c.owner.conversation_id and c.owner.composer.toPlainText() == "untouched draft"
    assert c.owner.worker is None and c.owner.send_button.isEnabled()


def test_hands_free_waits_for_silence_and_playback_then_mutes_on_focus_loss(call, qtbot, monkeypatch):
    c = call
    c.automatic.setChecked(True)
    c.action.click()
    c._poll()
    assert c.microphone.starts == 1 and c.phase == Phase.LISTENING
    c.microphone.block = bytes(40000)
    c._poll()
    qtbot.waitUntil(lambda: c.phase == Phase.SPEAKING and c.runner.worker is None)
    assert not c.microphone.live and not c.resume.isActive()
    c.test_voice.playing = False
    c._poll()
    assert c.resume.isActive()
    c.microphone.block = PCM
    qtbot.waitUntil(lambda: c.microphone.starts == 2)
    monkeypatch.setattr(c, "_foreground", lambda: False)
    c._poll()
    assert c.phase == Phase.MUTED and not c.microphone.live and not c.audio.data
    assert not c.tick.isActive() and not c.resume.isActive()
    c.mute.click()
    assert c.phase == Phase.READY and not c.microphone.live
    c.action.click()
    assert c.phase == Phase.MUTED and c.microphone.starts == 2
    c.reject()
    assert not c.automatic.isChecked()


def test_muting_and_ending_drop_audio_and_disarm_talk(call):
    c = call
    c.action.click()
    c.action.click()
    c._poll()
    c.layout().activate()
    button_width = c.mute.width()
    c.mute.click()
    assert c.mute.width() == button_width >= c.mute.sizeHint().width()
    assert not c.microphone.live and not c.audio.data and not c.action.isEnabled()
    c.mute.click()
    assert not c.microphone.live
    c.action.click()
    assert c.microphone.live
    c.shutdown()
    assert not c.microphone.live and not c.tick.isActive() and not c.requests


@pytest.mark.parametrize("control", ["mute", "end", "action"])
def test_queued_model_output_is_discarded_on_interrupt_or_end(call, qtbot, monkeypatch, control):
    c = call
    cancelled = Event()

    def waiting(model, messages, cancel, context):
        cancel.add(cancelled.set)
        cancel.event.wait(3)
        yield {"message": {"content": "stale"}, "done": True}

    monkeypatch.setattr(c.owner.api, "stream", waiting)
    c.action.click()
    send_turn(c)
    qtbot.waitUntil(lambda: c.phase == Phase.THINKING)
    getattr(c, control).click()
    qtbot.waitUntil(lambda: c.runner.worker is None and cancelled.is_set())
    assert not c.test_voice.spoken and not c.history and not c.transcript.toPlainText()
    assert not c.microphone.live and c.owner.worker is None
    if control == "end":
        c.owner.call_button.click()
        assert c.phase == Phase.OFF and not c.history


def test_end_during_dictation_releases_worker_without_sending(call, qtbot, monkeypatch):
    def waiting(pcm, cancel):
        cancel.event.wait(2)
        return "late result"

    monkeypatch.setattr(voice_call, "recognize", waiting)
    call.action.click()
    send_turn(call)
    call.end.click()
    qtbot.waitUntil(lambda: call.runner.worker is None)
    assert not call.requests and not call.test_voice.spoken


def test_missing_speech_busy_and_capture_failure_never_leave_a_live_input(call, monkeypatch):
    def unavailable():
        raise SpeechUnavailable("Offline speech missing")

    c = call
    with monkeypatch.context() as patch:
        patch.setattr(call_dialog, "check_recognizer", unavailable)
        c.action.click()
        assert c.phase == Phase.OFF and c.microphone.starts == 0 and "missing" in c.notice.text()
    with monkeypatch.context() as patch:
        patch.setattr(c.owner, "is_busy", lambda: True)
        c.action.click()
        assert c.phase == Phase.OFF and "task" in c.notice.text()
    c.action.click()
    c.action.click()
    monkeypatch.setattr(c.microphone, "read", unavailable)
    c._poll()
    assert not c.microphone.live and not c.tick.isActive() and c.phase == Phase.READY


def test_model_error_stays_private_and_never_resumes_capture(call, monkeypatch, qtbot):
    def failed(*args):
        raise RuntimeError("private driver detail")

    c = call
    monkeypatch.setattr(c.owner.api, "stream", failed)
    c.action.click()
    send_turn(c)
    qtbot.waitUntil(lambda: c.runner.worker is None)
    assert c.notice.text() == voice_call.MODEL_FAILED
    assert not c.test_voice.spoken and not c.resume.isActive()
    assert "private" not in c.transcript.toPlainText()


def test_mute_stops_playback_and_no_automatic_restart(call, qtbot):
    call.action.click()
    send_turn(call)
    qtbot.waitUntil(lambda: call.phase == Phase.SPEAKING)
    call.mute.click()
    assert not call.test_voice.playing and call.voice is None
    assert not call.tick.isActive() and not call.resume.isActive()


def test_window_deactivation_immediately_mutes_and_escape_ends_call(call, qtbot):
    call.automatic.setChecked(True)
    call.action.click()
    assert call.microphone.live
    QCoreApplication.sendEvent(call, QEvent(QEvent.Type.WindowDeactivate))
    assert not call.microphone.live and call.phase == Phase.MUTED
    QCoreApplication.sendEvent(call, QEvent(QEvent.Type.WindowActivate))
    assert not call.microphone.live
    qtbot.keyClick(call, Qt.Key.Key_Escape)
    assert not call.isVisible() and call.phase == Phase.OFF


def test_playback_failure_keeps_the_answer_and_disarms_hands_free(call, qtbot, monkeypatch):
    def failed(text):
        raise SpeechUnavailable("No voice available")

    monkeypatch.setattr(call.test_voice, "speak", failed)
    call.automatic.setChecked(True)
    call.action.click()
    call._poll()
    call.action.click()
    qtbot.waitUntil(lambda: call.runner.worker is None)
    assert call.phase == Phase.READY and "No voice" in call.notice.text()
    assert "Plain text" in call.transcript.toPlainText()
    assert not call.resume.isActive() and not call.microphone.live


def test_shutdown_joins_a_running_dictation_worker(call, monkeypatch):
    def waiting(pcm, cancel):
        cancel.event.wait(2)
        return "ignored"

    monkeypatch.setattr(voice_call, "recognize", waiting)
    call.action.click()
    send_turn(call)
    worker = call.runner.worker
    call.shutdown()
    assert not worker.isRunning()
    assert not call.test_voice.playing and not call.microphone.live and not call.requests
