import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from enum import StrEnum
from threading import Event, Lock


class State(StrEnum):
    IDLE = "idle"
    WORKING = "working"
    WAITING = "waiting"
    FINISHED = "finished"
    FAILED = "failed"
    STOPPED = "stopped"


class Cancelled(Exception):
    pass


class Cancellation:
    def __init__(self) -> None:
        self.event = Event()
        self._callbacks: list[Callable[[], None]] = []
        self._lock = Lock()

    def add(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if self.event.is_set():
                callback()
            else:
                self._callbacks.append(callback)

    def remove(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)

    def stop(self) -> None:
        with self._lock:
            self.event.set()
            callbacks = self._callbacks[:]
            self._callbacks.clear()
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass

    def check(self) -> None:
        if self.event.is_set():
            raise Cancelled("Stopped by user")


@dataclass
class TaskEvent:
    state: str
    kind: str
    text: str
    timestamp: float


class Task:
    def __init__(self, sink: Callable[[dict], None] | None = None) -> None:
        self.state = State.IDLE
        self.cancel = Cancellation()
        self.sink = sink or (lambda event: None)
        self.events: list[TaskEvent] = []

    def emit(self, kind: str, text: str) -> None:
        event = TaskEvent(self.state.value, kind, text, time.time())
        self.events.append(event)
        self.sink(asdict(event))

    def transition(self, state: State, text: str = "") -> None:
        allowed = {
            State.IDLE: {State.WORKING, State.FAILED, State.STOPPED},
            State.WORKING: {State.WAITING, State.FINISHED, State.FAILED, State.STOPPED},
            State.WAITING: {State.WORKING, State.FAILED, State.STOPPED},
        }
        if state not in allowed.get(self.state, set()):
            raise ValueError(f"Invalid task transition {self.state} -> {state}")
        self.state = state
        self.emit("state", text or state.value)
