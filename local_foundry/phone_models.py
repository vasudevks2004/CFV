from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps
from threading import Thread
from typing import TYPE_CHECKING, Concatenate

from local_foundry.events import Cancellation

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

MAX_TCP_PORT = 65535
DEFAULT_HTTPS_PORT = 443
CHECKPOINT_INTERVAL_SECONDS = 0.25
MAX_PHONE_REQUEST_BYTES = 350000
MAX_PHONE_WORK_STEPS = 5
MAX_PHONE_STEP_TITLE_CHARS = 128
MAX_BODY_BYTES = 32 * 1024
MAX_PROMPT_CHARS = 12000
MAX_REPLY_CHARS = 65536
MAX_JOBS = 64
SOCKET_TIMEOUT = 5
STOP_TIMEOUT = 20


def _serialized_binding[**P, R](
    method: Callable[Concatenate[MobileBridge, P], R],
) -> Callable[Concatenate[MobileBridge, P], R]:
    @wraps(method)
    def invoke(self: MobileBridge, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._binding_lock:
            return method(self, *args, **kwargs)

    return invoke


@dataclass(frozen=True)
class ConnectionInfo:
    url: str
    pairing_code: str = field(repr=False)
    fingerprint: str


@dataclass
class _Job:
    id: str
    conversation_id: int
    state: str = "working"
    text: str = ""
    error: str = ""
    mode: str = "chat"
    steps: list[dict] = field(default_factory=list)
    cancel: Cancellation = field(default_factory=Cancellation, repr=False)
    thread: Thread | None = field(default=None, repr=False)
    checkpoint_at: float = field(default=0, repr=False)


class _APIError(Exception):
    def __init__(self, status: int, message: str, retry_after: int = 0) -> None:
        self.status, self.message = status, message
        self.retry_after = retry_after
