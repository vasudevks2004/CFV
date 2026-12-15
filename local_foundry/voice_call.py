"""Temporary audio turns. No access to chat storage, tools, actions or memory."""

from array import array
from dataclasses import dataclass, field

from local_foundry.call_speech import BYTES_PER_SECOND, MAX_AUDIO, recognize
from local_foundry.dialogue import recent_turns, size
from local_foundry.events import State, Task
from local_foundry.offline_speech import SpeechUnavailable
from local_foundry.ollama import Ollama

_POLICY = (
    "You are Naadan. This is a live voice call, so only speak short English answers. "
    "No tools or actions are available. Your task: Infer the intended question from the imperfect "
    "speech transcript and conversation, then answer it. Only say the answer. "
    "No corrections, no follow-up questions unless essential."
)
_MAX_REPLY = 1600
_QUIET_LIMIT = 8 * BYTES_PER_SECOND
_PAUSE = int(1.2 * BYTES_PER_SECOND)
_MIN_VOICE = BYTES_PER_SECOND // 10
_MIN_VOLUME = 300
_SAMPLE_BYTES = 2
_SILENT = "No speech detected. Check your microphone and try again."
MODEL_FAILED = "No complete answer. Check the local model in Settings and try again."


@dataclass
class Utterance:
    """16-bit mono PCM, at most one short turn held in RAM."""

    data: bytearray = field(default_factory=bytearray, repr=False)
    voiced: int = 0
    last_voice: int = 0

    def feed(self, block: bytes, *, automatic: bool) -> bool:
        incoming = block[: MAX_AUDIO - len(self.data)]
        self.data.extend(incoming)
        if automatic and len(incoming) >= _SAMPLE_BYTES:
            samples = array("h", incoming[: len(incoming) // 2 * 2])
            if sum(abs(s) for s in samples) > len(samples) * _MIN_VOLUME:
                self.voiced += len(incoming)
                self.last_voice = len(self.data)
            if self.voiced >= _MIN_VOICE and len(self.data) - self.last_voice >= _PAUSE:
                return True
            if self.voiced < _MIN_VOICE and len(self.data) >= _QUIET_LIMIT:
                raise SpeechUnavailable(_SILENT)
        return len(self.data) >= MAX_AUDIO

    def take(self) -> bytes:
        if len(self.data) < _MIN_VOICE:
            raise SpeechUnavailable("That was too short. Talk for a moment before sending.")
        result = bytes(self.data[: len(self.data) // 2 * 2])
        self.data.clear()
        return result


def _answer(api: Ollama, model: str, context: int, messages: list[dict], task: Task) -> str:
    answer = ""
    for chunk in api.stream(model, messages, task.cancel, context):
        task.cancel.check()
        if not isinstance(chunk, dict) or chunk.get("error"):
            break
        message = chunk.get("message", {})
        if not isinstance(message, dict) or message.get("tool_calls"):
            break
        part = message.get("content", "")
        if not isinstance(part, str) or len(answer) + len(part) > _MAX_REPLY:
            break
        answer += part
        if chunk.get("done") is True:
            if chunk.get("done_reason") in (None, "stop") and answer.strip():
                return answer.strip()
            break
    raise RuntimeError(MODEL_FAILED)


@dataclass(repr=False)
class CallTurn:
    api: Ollama
    model: str
    context: int
    history: list[dict]
    pcm: bytes

    def __call__(self, task: Task) -> str:
        task.transition(State.WORKING)
        try:
            question = recognize(self.pcm, task.cancel)
        finally:
            self.pcm = b""
        task.cancel.check()
        task.emit("heard", question)
        budget = self.context - size(_POLICY) - size(question) - 512
        messages = [
            {"role": "system", "content": _POLICY},
            *recent_turns(self.history[::-1], max(0, budget)),
            {"role": "user", "content": question},
        ]
        return _answer(self.api, self.model, self.context, messages, task)
