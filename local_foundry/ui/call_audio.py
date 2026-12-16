"""One explicitly started microphone stream on the Qt GUI thread."""

from __future__ import annotations

import math
import time
from array import array
from typing import TYPE_CHECKING

from local_foundry.call_speech import MAX_AUDIO, SAMPLE_RATE
from local_foundry.offline_speech import SpeechUnavailable

if TYPE_CHECKING:
    from PySide6.QtCore import QIODevice
    from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource

_INPUT_ERROR = "Naadan couldn't open the default microphone. Check your Windows Sound input."
_START_WAIT = 0.75
_READ_BYTES = 32768
_MAX_CHANNELS = 8
_MIN_RATE = 8000
_MAX_RATE = 192000
_SAMPLE_TYPES = {"UInt8": "B", "Int16": "h", "Int32": "i", "Float": "f"}


def _input() -> tuple[QAudioDevice, list[QAudioFormat]]:
    try:
        from PySide6.QtMultimedia import QAudioFormat, QMediaDevices
    except ImportError as error:
        raise SpeechUnavailable("Windows audio support is unavailable in this build.") from error
    device = QMediaDevices.defaultAudioInput()
    if device.isNull():
        raise SpeechUnavailable("Connect a microphone and select it as the default Windows input.")
    pcm = QAudioFormat()
    pcm.setSampleRate(SAMPLE_RATE)
    pcm.setChannelCount(1)
    pcm.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    preferred = device.preferredFormat()
    formats = []
    for fmt in (preferred, pcm):
        if (
            fmt.sampleFormat().name in _SAMPLE_TYPES
            and 1 <= fmt.channelCount() <= _MAX_CHANNELS
            and _MIN_RATE <= fmt.sampleRate() <= _MAX_RATE
            and fmt not in formats
            and device.isFormatSupported(fmt)
        ):
            formats.append(fmt)
    if not formats:
        raise SpeechUnavailable("The Windows default microphone has no compatible input format.")
    return device, formats


class _PCM:
    """Bounded in-memory conversion from interleaved device audio to 16 kHz mono."""

    def __init__(self, fmt: QAudioFormat) -> None:
        self.kind = fmt.sampleFormat().name
        self.code = _SAMPLE_TYPES[self.kind]
        self.channels = fmt.channelCount()
        self.rate = fmt.sampleRate()
        self.size = array(self.code).itemsize * self.channels
        self.tail = b""
        self.weight = 0
        self.total = 0.0

    def _signed(self, value: float) -> int:
        if self.kind == "Float":
            value = value * 32768 if math.isfinite(value) else 0
        elif self.kind == "UInt8":
            value = (value - 128) * 256
        elif self.kind == "Int32":
            value /= 65536
        return int(max(-32768, min(32767, value)))

    def convert(self, block: bytes) -> bytes:
        data = self.tail + block
        end = len(data) // self.size * self.size
        self.tail = data[end:]
        if self.code == "h" and self.channels == 1 and self.rate == SAMPLE_RATE:
            return data[:end]
        samples = memoryview(data)[:end].cast(self.code)
        output = array("h")
        for i in range(0, len(samples), self.channels):
            value = self._signed(sum(samples[i : i + self.channels]) / self.channels)
            remaining = SAMPLE_RATE
            while remaining:
                weight = min(remaining, self.rate - self.weight)
                self.total += weight * value
                self.weight += weight
                remaining -= weight
                if self.weight == self.rate:
                    output.append(int(self.total / self.rate))
                    self.weight = 0
                    self.total = 0.0
        return output.tobytes()


class Microphone:
    def __init__(self) -> None:
        self._source: QAudioSource | None = None
        self._stream: QIODevice | None = None
        self._pcm: _PCM | None = None
        self._start_until = 0.0

    def check(self) -> None:
        _input()

    def start(self) -> None:
        from PySide6.QtMultimedia import QAudio, QAudioSource

        self.close()
        device, formats = _input()
        for fmt in formats:
            self._source = QAudioSource(device, fmt)
            self._stream = self._source.start()
            if self._stream is not None and self._source.error() == QAudio.Error.NoError:
                self._pcm = _PCM(fmt)
                self._start_until = time.monotonic() + _START_WAIT
                return
            self.close()
        raise SpeechUnavailable(_INPUT_ERROR)

    def read(self) -> bytes:
        from PySide6.QtMultimedia import QAudio

        if (
            self._source is None
            or self._stream is None
            or self._pcm is None
            or self._source.error() != QAudio.Error.NoError
        ):
            raise SpeechUnavailable(_INPUT_ERROR)
        if self._source.state() == QAudio.State.StoppedState:
            if time.monotonic() < self._start_until:
                return b""
            raise SpeechUnavailable(_INPUT_ERROR)
        self._start_until = 0.0
        return self._pcm.convert(bytes(self._stream.read(min(MAX_AUDIO, _READ_BYTES)).data()))

    def close(self) -> None:
        source, self._source = self._source, None
        self._stream = None
        self._pcm = None
        self._start_until = 0.0
        if source is not None:
            source.reset()
            source.stop()
            source.deleteLater()
