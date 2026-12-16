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
    monkeypatch.setattr(call_audio, "_input", lambda: (None, [_format()]))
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

    device = SimpleNamespace(
        isNull=lambda: missing, preferredFormat=_format, isFormatSupported=lambda fmt: False
    )
    monkeypatch.setattr(QtMultimedia, "QMediaDevices", SimpleNamespace(defaultAudioInput=lambda: device))
    with pytest.raises(SpeechUnavailable, match="microphone"):
        call_audio.Microphone().check()


def _format(rate=16000, channels=1, kind="Int16"):
    from PySide6.QtMultimedia import QAudioFormat

    fmt = QAudioFormat()
    fmt.setSampleRate(rate)
    fmt.setChannelCount(channels)
    fmt.setSampleFormat(QAudioFormat.SampleFormat[kind])
    return fmt


def test_native_stereo_float_is_converted_to_16k_mono_across_partial_reads():
    from array import array

    fmt = _format(48000, 2, "Float")
    converter = call_audio._PCM(fmt)
    stream = array("f", [0.5, 0.25] * 12).tobytes()
    found = converter.convert(stream[:7]) + converter.convert(stream[7:37]) + converter.convert(stream[37:])
    assert array("h", found).tolist() == [12288] * 4


def test_source_tries_an_alternate_format_and_releases_failed_open(monkeypatch):
    from PySide6 import QtMultimedia

    attempts = []
    released = []
    now = [0.0]
    monkeypatch.setattr(call_audio.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(call_audio, "_input", lambda: (None, [_format(48000), _format()]))
    buffer = QBuffer()
    assert buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    state = [QtMultimedia.QAudio.State.StoppedState]

    def source(_device, fmt):
        attempts.append(fmt.sampleRate())
        failed = fmt.sampleRate() == 48000
        audio_error = QtMultimedia.QAudio.Error
        return SimpleNamespace(
            start=lambda: None if failed else buffer,
            error=lambda: audio_error.OpenError if failed else audio_error.NoError,
            state=lambda: state[0],
            reset=lambda: None,
            stop=lambda: None,
            deleteLater=lambda: released.append(fmt.sampleRate()),
        )

    monkeypatch.setattr(QtMultimedia, "QAudioSource", source)
    microphone = call_audio.Microphone()
    microphone.start()
    assert attempts == [48000, 16000]
    assert released == [48000]
    assert microphone.read() == b""
    now[0] = 2
    with pytest.raises(SpeechUnavailable):
        microphone.read()
    microphone.close()
    assert released == [48000, 16000]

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
