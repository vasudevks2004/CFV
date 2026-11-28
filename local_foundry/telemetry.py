import os
import threading

import psutil


def sample() -> dict:
    result = {"app_ram_mb": psutil.Process(os.getpid()).memory_info().rss / 2**20,
              "system_ram_mb": psutil.virtual_memory().used / 2**20,
              "ram_total_mb": psutil.virtual_memory().total / 2**20,
              "vram_mb": None, "vram_total_mb": None}
    try:
        import pynvml
        pynvml.nvmlInit()
        try:
            memory = pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0))
            result.update(vram_mb=memory.used / 2**20, vram_total_mb=memory.total / 2**20)
        finally:
            pynvml.nvmlShutdown()
    except Exception:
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

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()
