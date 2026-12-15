"""Test native audio boundaries without ever opening a microphone or loudspeaker."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QBuffer, QIODevice

from local_foundry.call_speech import check_recognizer, recognize
from local_foundry.events import Cancellation
from local_foundry.offline_speech import DesktopVoice, SpeechUnavailable
from local_foundry.ui import call_audio


def test_capture_adapter_reads_only_its_buffer_and_releases_device(monkeypatch):
    from PySide6 import QtMultimedia

    source_events = []
    stream = QBuffer()
    stream.setData(b"synthetic data")
    assert stream.open(QIODevice.OpenModeFlag.ReadOnly)
    source = SimpleNamespace(
        start=lambda: stream,
        error=lambda: QtMultimedia.QAudio.Error.NoError,
        state=lambda: QtMultimedia.QAudio.State.ActiveState,
        reset=lambda: source_events.append("reset"),
        stop=lambda: source_events.append("stop"),
        deleteLater=lambda: source_events.append("delete"),
    )
    monkeypatch.setattr(call_audio, "_input", lambda: (None, None))
    monkeypatch.setattr(QtMultimedia, "QAudioSource", lambda *_: source)
    microphone = call_audio.Microphone()
    microphone.check()
    microphone.start()
    assert microphone.read() == b"synthetic data"
    source.error = lambda: QtMultimedia.QAudio.Error.IOError
    with pytest.raises(SpeechUnavailable):
        microphone.read()
    microphone.close()
    microphone.close()
    assert source_events == ["reset", "stop", "delete"]
    assert microphone._source is None and microphone._stream is None


@pytest.mark.parametrize("missing", [True, False])
def test_input_metadata_only_reports_unsupported_hardware(monkeypatch, missing):
    from PySide6 import QtMultimedia

    device = SimpleNamespace(isNull=lambda: missing, isFormatSupported=lambda fmt: False)
    monkeypatch.setattr(QtMultimedia, "QMediaDevices", SimpleNamespace(defaultAudioInput=lambda: device))
    with pytest.raises(SpeechUnavailable, match="microphone"):
        call_audio.Microphone().check()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows SAPI integration only")
def test_installed_desktop_speech_round_trip_in_memory():
    from win32com.client.dynamic import Dispatch

    try:
        check_recognizer()
        voice = DesktopVoice()
        voice.check_english()
    except SpeechUnavailable as error:
        pytest.skip(str(error))
    output = Dispatch("SAPI.SpMemoryStream")
    fmt = Dispatch("SAPI.SpAudioFormat")
    fmt.Type = 18
    output.Format = fmt
    voice._speaker.AllowAudioOutputFormatChangesOnNextSet = False
    voice._speaker.AudioOutputStream = output
    voice.speak("What is the color of the sky?")
    deadline = time.monotonic() + 10
    while not voice.done():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    audio = bytes(output.GetData())
    assert audio
    with ThreadPoolExecutor(1) as pool:
        text = pool.submit(recognize, audio, Cancellation()).result(timeout=25)
    # SAPI vocabulary and punctuation vary by Windows profile.
    assert text.strip() and any(char.isalpha() for char in text)
