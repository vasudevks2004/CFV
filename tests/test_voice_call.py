"""Call turns have only ephemeral audio, bounded conversation and a text completion API."""

from types import SimpleNamespace

import pytest

from local_foundry import call_speech, voice_call
from local_foundry.call_speech import BYTES_PER_SECOND, MAX_AUDIO, recognize
from local_foundry.events import Cancellation, Cancelled, Task
from local_foundry.offline_speech import SpeechUnavailable
from local_foundry.voice_call import CallTurn, Utterance

PCM = b"\x00\x10" * (BYTES_PER_SECOND // 4)


def test_pause_detection_is_opt_in_and_bounded():
    audio = Utterance()
    assert not audio.feed(PCM, automatic=True)
    assert not audio.feed(bytes(BYTES_PER_SECOND), automatic=True)
    assert audio.feed(bytes(BYTES_PER_SECOND), automatic=True)
    assert audio.take().startswith(PCM)
    assert not audio.data
    audio = Utterance()
    assert not audio.feed(bytes(BYTES_PER_SECOND * 10), automatic=False)
    assert audio.feed(bytes(MAX_AUDIO), automatic=False)
    assert len(audio.take()) == MAX_AUDIO
    with pytest.raises(SpeechUnavailable, match="No speech"):
        Utterance().feed(bytes(BYTES_PER_SECOND * 8), automatic=True)
    with pytest.raises(SpeechUnavailable, match="too short"):
        Utterance().take()


def test_unsupported_or_invalid_input_fails_closed(monkeypatch):
    monkeypatch.setattr(call_speech, "is_windows", lambda: False)
    for pcm in (b"", b"1", bytes(MAX_AUDIO + 2), PCM):
        with pytest.raises(SpeechUnavailable):
            recognize(pcm, Cancellation())
    with pytest.raises(SpeechUnavailable, match="English"):
        call_speech.check_recognizer()
    cancel = Cancellation()
    cancel.stop()
    with pytest.raises(Cancelled):
        recognize(PCM, cancel)


def test_recognizer_must_be_installed_microsoft_us_english():
    def token(name, vendor="Microsoft", language="409;9"):
        attributes = {"Vendor": vendor, "Language": language}
        return SimpleNamespace(Id=name, GetAttribute=attributes.get)

    name = call_speech._ENGINE
    items = [token(name + "other"), token(name, vendor="Other"), token(name, language="9")]
    tokens = SimpleNamespace(Count=len(items), Item=items.__getitem__)
    category = SimpleNamespace(SetId=lambda *args: None, EnumerateTokens=lambda: tokens)
    with pytest.raises(SpeechUnavailable):
        call_speech._token(lambda _: category)
    items.append(token(name))
    tokens.Count += 1
    assert call_speech._token(lambda _: category) is items[-1]


def test_voice_turn_uses_recent_pairs_and_plain_text_only(monkeypatch):
    def stream(model, messages, cancel, context):
        assert (model, context) == ("local-chat", 4096)
        assert messages[0]["role"] == "system"
        assert messages[1:-1] == rows
        assert messages[-1] == {"role": "user", "content": "Run a tool"}
        yield {"message": {"thinking": "private", "content": "I can "}}
        yield {"message": {"content": "only talk."}, "done": True}

    monkeypatch.setattr(voice_call, "recognize", lambda *_: "Run a tool")
    rows = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]
    turn = CallTurn(SimpleNamespace(stream=stream), "local-chat", 4096, rows, PCM)
    task = Task()
    assert turn(task) == "I can only talk."
    assert task.events[-1].kind == "heard"
    assert not turn.pcm and len(rows) == 2


@pytest.mark.parametrize(
    "chunk",
    [
        None,
        {"error": "private"},
        {"message": {"content": "partial"}},
        {"message": {"content": 4}},
        {"message": {"content": "something", "tool_calls": [{"name": "do_it"}]}, "done": True},
        {"message": {"content": "x" * 2000}, "done": True},
        {"message": {"content": "unfinished"}, "done_reason": "length", "done": True},
        {"done": True},
    ],
)
def test_unsafe_or_incomplete_replies_are_never_spoken(monkeypatch, chunk):
    monkeypatch.setattr(voice_call, "recognize", lambda *_: "Hi")
    turn = CallTurn(SimpleNamespace(stream=lambda *_: iter([chunk])), "model", 4096, [], PCM)
    with pytest.raises(RuntimeError, match="No complete answer"):
        turn(Task())


def test_cancel_after_recognition_skips_model_and_releases_audio(monkeypatch):
    def stop(pcm, cancel):
        cancel.stop()
        return "ignore"

    monkeypatch.setattr(voice_call, "recognize", stop)
    turn = CallTurn(None, "model", 4096, [], PCM)
    with pytest.raises(Cancelled):
        turn(Task())
    assert turn.pcm == b""
