"""POSIX supervision for portable helper tests; the desktop remains Windows-only."""

import logging
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import IO, cast

from local_foundry.events import Cancellation


def run(
    argv: list[str],
    cwd: Path,
    cancel: Cancellation,
    timeout: float,
    environment: dict[str, str],
    output: IO[bytes],
    started: float,
) -> int:
    process = subprocess.Popen(  # noqa: S603 -- Registry-approved argv, isolated process group, no shell.
        argv, cwd=cwd, env=environment, stdout=output, stderr=subprocess.STDOUT, start_new_session=True
    )

    def kill() -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)  # type: ignore[attr-defined]  # POSIX-only branch.
        except ProcessLookupError:
            logging.getLogger(__name__).debug("Owned process group already ended")

    cancel.add(kill)
    try:
        while process.poll() is None:
            cancel.check()
            if time.monotonic() - started > timeout:
                raise TimeoutError(f"Process exceeded {timeout}s")
            time.sleep(0.05)
        cancel.check()
        return cast(int, process.returncode)
    finally:
        kill()
        process.wait()
        cancel.remove(kill)
