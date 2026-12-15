"""One explicitly started microphone stream on the Qt GUI thread."""

from __future__ import annotations

from typing import TYPE_CHECKING

from local_foundry.call_speech import MAX_AUDIO, SAMPLE_RATE
from local_foundry.offline_speech import SpeechUnavailable

if TYPE_CHECKING:
    from PySide6.QtCore import QIODevice
    from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource

_INPUT_ERROR = "Can't use the microphone. Check Windows microphone privacy and the default input."


def _input() -> tuple[QAudioDevice, QAudioFormat]:
    try:
        from PySide6.QtMultimedia import QAudioFormat, QMediaDevices
    except ImportError as error:
        raise SpeechUnavailable("Windows audio support is unavailable in this build.") from error
    device = QMediaDevices.defaultAudioInput()
    if device.isNull():
        raise SpeechUnavailable("Connect a microphone and select it as the default Windows input.")
    fmt = QAudioFormat()
    fmt.setSampleRate(SAMPLE_RATE)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if not device.isFormatSupported(fmt):
        raise SpeechUnavailable("Choose a microphone that supports 16 kHz mono audio in Windows.")
    return device, fmt


class Microphone:
    def __init__(self) -> None:
        self._source: QAudioSource | None = None
        self._stream: QIODevice | None = None

    def check(self) -> None:
        _input()

    def start(self) -> None:
        device, fmt = _input()
        from PySide6.QtMultimedia import QAudioSource

        self._source = QAudioSource(device, fmt)
        self._stream = self._source.start()
        self._check_stream()

    def _check_stream(self) -> None:
        from PySide6.QtMultimedia import QAudio

        if (
            self._source is None
            or self._stream is None
            or self._source.error() != QAudio.Error.NoError
            or self._source.state() == QAudio.State.StoppedState
        ):
            raise SpeechUnavailable(_INPUT_ERROR)

    def read(self) -> bytes:
        self._check_stream()
        if self._stream is None:
            raise SpeechUnavailable(_INPUT_ERROR)
        return bytes(self._stream.read(MAX_AUDIO).data())

    def close(self) -> None:
        source, self._source = self._source, None
        self._stream = None
        if source is not None:
            source.reset()
            source.stop()
            source.deleteLater()
