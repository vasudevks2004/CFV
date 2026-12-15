"""Windows desktop speech. Only installed Microsoft SAPI tokens, always plain text."""

import re
from typing import Any, Protocol

from local_foundry.platform_services import is_windows

_ASYNC = 1
_PURGE = 2
_NOT_XML = 16
_MALAYALAM = re.compile("[\u0d00-\u0d7f]")
_LOCAL_TOKEN = re.compile(
    r"HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices\\Tokens\\TTS_MS_[\w.-]+", re.I
)
UNAVAILABLE = "Read aloud needs an installed Microsoft desktop voice on Windows."
MISSING_MALAYALAM = "No offline Malayalam desktop voice is available on this PC."
FAILED = "Windows could not play this reply. Check your offline speech voice and audio output."


class SpeechUnavailable(RuntimeError):
    """Only user-safe messages, never synthesis inputs or driver diagnostics."""


class SpeechDevice(Protocol):
    def speak(self, text: str) -> None: ...
    def stop(self) -> None: ...
    def done(self) -> bool: ...


def _select_voice(speaker: Any, text: str) -> Any:
    malayalam = bool(_MALAYALAM.search(text))
    voices = speaker.GetVoices()
    for index in range(voices.Count):
        voice = voices.Item(index)
        if not _LOCAL_TOKEN.fullmatch(voice.Id) or voice.GetAttribute("Vendor") != "Microsoft":
            continue
        languages = voice.GetAttribute("Language").split(";")
        # SAPI uses hexadecimal Windows LCIDs. Match the primary language.
        desired = 0x4C if malayalam else 0x09
        if any(int(language, 16) & 0x3FF == desired for language in languages):
            return voice
    raise SpeechUnavailable(MISSING_MALAYALAM if malayalam else UNAVAILABLE)


class DesktopVoice:
    def __init__(self) -> None:
        if not is_windows():
            raise SpeechUnavailable(UNAVAILABLE)
        try:
            import pywintypes
            from win32com.client.dynamic import Dispatch
        except ImportError as error:
            raise SpeechUnavailable(UNAVAILABLE) from error
        self._errors = (pywintypes.com_error, pywintypes.error, OSError, AttributeError, ValueError)
        try:
            self._speaker = Dispatch("SAPI.SpVoice")
        except self._errors as error:
            raise SpeechUnavailable(UNAVAILABLE) from error

    def check_english(self) -> None:
        try:
            _select_voice(self._speaker, "English")
        except self._errors as error:
            raise SpeechUnavailable(UNAVAILABLE) from error

    def speak(self, text: str) -> None:
        try:
            self._speaker.Voice = _select_voice(self._speaker, text)
            # Never let angle brackets, XML voice tags or file references change the engine.
            self._speaker.Speak(text.replace("\x00", " "), _ASYNC | _PURGE | _NOT_XML)
        except self._errors as error:
            raise SpeechUnavailable(FAILED) from error

    def stop(self) -> None:
        try:
            self._speaker.Speak("", _ASYNC | _PURGE | _NOT_XML)
        except self._errors as error:
            raise SpeechUnavailable(FAILED) from error

    def done(self) -> bool:
        try:
            return bool(self._speaker.WaitUntilDone(0))
        except self._errors as error:
            raise SpeechUnavailable(FAILED) from error
