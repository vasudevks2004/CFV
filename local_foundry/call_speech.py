"""Offline English dictation. The in-process recognizer receives only a bounded memory stream."""

import time
from pathlib import PureWindowsPath
from typing import Any

from local_foundry.events import Cancellation
from local_foundry.offline_speech import SpeechUnavailable
from local_foundry.platform_services import is_windows

SAMPLE_RATE = 16000
BYTES_PER_SECOND = SAMPLE_RATE * 2
MAX_SECONDS = 20
MAX_AUDIO = MAX_SECONDS * BYTES_PER_SECOND
_NEEDS_SPEECH = "Install the Windows English (US) desktop speech recognizer to use Call."
_RETRY = "I couldn't understand that. Try speaking again in a quiet space."
_CATEGORY = PureWindowsPath("HKEY_LOCAL_MACHINE", "SOFTWARE", "Microsoft", "Speech", "Recognizers")
_ENGINE = str(_CATEGORY / "Tokens" / "MS-1033-80-DESK")
_FORMAT_16KHZ_MONO = 18


def _token(dispatch: Any) -> Any:
    category = dispatch("SAPI.SpObjectTokenCategory")
    category.SetId(str(_CATEGORY), False)
    tokens = category.EnumerateTokens()
    for index in range(tokens.Count):
        token = tokens.Item(index)
        if (
            token.Id.casefold() == _ENGINE.casefold()
            and token.GetAttribute("Vendor") == "Microsoft"
            and "409" in token.GetAttribute("Language").split(";")
        ):
            return token
    raise SpeechUnavailable(_NEEDS_SPEECH)


class _Dictation:
    """ISpeechRecoContextEvents via late binding, without a writable COM type cache."""

    _public_methods_ = ["end", "recognized", "rejected"]
    _dispid_to_func_ = {2: "end", 7: "recognized", 11: "rejected"}

    def __init__(self) -> None:
        import pywintypes

        self.CLSID = pywintypes.IID("{7B8FCB42-0E9D-4F00-A048-7B04D6179D3D}")
        self.finished = False
        self.failed = False
        self.parts: list[str] = []

    def _query_interface_(self, iid: Any) -> Any:
        from win32com.server.util import wrap

        return wrap(self) if iid == self.CLSID else 0

    def end(self, *args: Any) -> None:
        self.finished = True

    def rejected(self, *args: Any) -> None:
        self.failed = True

    def recognized(self, *args: Any) -> None:
        import pywintypes
        from win32com.client.dynamic import Dispatch

        try:
            self.parts.append(str(Dispatch(args[-1]).PhraseInfo.GetText()))
        except (pywintypes.com_error, pywintypes.error, AttributeError, TypeError, ValueError, IndexError):
            self.failed = True

    def wait(self, cancel: Cancellation) -> str:
        import pythoncom

        deadline = time.monotonic() + 15
        while not self.finished:
            cancel.check()
            if time.monotonic() >= deadline:
                raise SpeechUnavailable("Speech recognition timed out. Try a shorter question.")
            pythoncom.PumpWaitingMessages()
            cancel.event.wait(0.015)
        cancel.check()
        result = " ".join(self.parts).strip()
        if self.failed or not result:
            raise SpeechUnavailable(_RETRY)
        return result


def _decode(pcm: bytes, token: Any, cancel: Cancellation) -> str:
    import pythoncom
    from win32com.client import VARIANT
    from win32com.client.connect import SimpleConnection
    from win32com.client.dynamic import Dispatch

    audio = Dispatch("SAPI.SpMemoryStream")
    fmt = Dispatch("SAPI.SpAudioFormat")
    fmt.Type = _FORMAT_16KHZ_MONO
    audio.Format = fmt
    # Silence before and after the utterance lets SAPI finalize the last phrase.
    padded = bytes(BYTES_PER_SECOND // 4) + pcm + bytes(BYTES_PER_SECOND)
    audio.SetData(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_UI1, padded))
    engine = Dispatch("SAPI.SpInprocRecognizer")
    engine.State = 0
    engine.Recognizer = token
    engine.AudioInputStream = audio
    context = engine.CreateRecoContext()
    context.EventInterests = 1 | 16 | 512  # End stream, recognition, false recognition
    grammar = context.CreateGrammar(1)
    sink = _Dictation()
    connection = SimpleConnection(context, sink)
    try:
        grammar.DictationLoad()
        grammar.DictationSetState(1)
        cancel.check()
        engine.State = 1
        return sink.wait(cancel)
    finally:
        try:
            engine.State = 3  # Inactive with purge
        finally:
            connection.Disconnect()


def _windows_speech() -> None:
    if not is_windows():
        raise SpeechUnavailable(_NEEDS_SPEECH)
    try:
        import pythoncom  # noqa: F401
        import pywintypes  # noqa: F401
        from win32com.client import dynamic  # noqa: F401
    except ImportError as error:
        raise SpeechUnavailable(_NEEDS_SPEECH) from error


def check_recognizer() -> None:
    """Inspect installed tokens only. Never initialize a shared microphone recognizer."""
    _windows_speech()
    import pywintypes
    from win32com.client.dynamic import Dispatch

    try:
        _token(Dispatch)
    except (pywintypes.com_error, pywintypes.error, AttributeError, OSError, ValueError) as error:
        raise SpeechUnavailable(_NEEDS_SPEECH) from error


def recognize(pcm: bytes, cancel: Cancellation) -> str:
    cancel.check()
    if not pcm or len(pcm) > MAX_AUDIO or len(pcm) % 2:
        raise SpeechUnavailable(_RETRY)
    _windows_speech()
    import pythoncom
    import pywintypes
    from win32com.client.dynamic import Dispatch

    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        try:
            return _decode(pcm, _token(Dispatch), cancel)
        finally:
            pythoncom.CoUninitialize()
    except (pywintypes.com_error, pywintypes.error, AttributeError, TypeError, OSError, ValueError) as error:
        raise SpeechUnavailable("Windows dictation failed. Check English (US) speech and retry.") from error
