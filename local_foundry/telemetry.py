import os
import threading
from typing import Self

import psutil


def sample() -> dict:
    result = {
        "app_ram_mb": psutil.Process(os.getpid()).memory_info().rss / 2**20,
        "system_ram_mb": psutil.virtual_memory().used / 2**20,
        "ram_total_mb": psutil.virtual_memory().total / 2**20,
        "vram_mb": None,
        "vram_total_mb": None,
    }
    ollama_ram = 0.0
    for process in psutil.process_iter(["name", "memory_info"]):
        try:
            name = (process.info["name"] or "").lower()
            if ("ollama" in name or name in {"llama-server", "llama-server.exe"}) and process.info[
                "memory_info"
            ]:
                ollama_ram += process.info["memory_info"].rss / 2**20
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    result["ollama_ram_mb"] = ollama_ram
    try:
        import pynvml

        pynvml.nvmlInit()
        try:
            memory = pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0))
            result.update(vram_mb=memory.used / 2**20, vram_total_mb=memory.total / 2**20)
        finally:
            pynvml.nvmlShutdown()
    except Exception:  # noqa: S110 -- Optional GPU metrics must not break CPU-only operation.
        pass
    return result


class PeakSampler:
    def __init__(self) -> None:
        self.stop = threading.Event()
        self.peaks: dict[str, float] = {}
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self.stop.is_set():
            for key, value in sample().items():
                if value is not None:
                    self.peaks[key] = max(self.peaks.get(key, 0), value)
            self.stop.wait(0.1)

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.stop.set()
        self.thread.join()
