"""Windows child supervision: suspended creation, job assignment, then resume."""

import os
import subprocess
import time
from pathlib import Path
from typing import IO, Any, cast

from local_foundry.events import Cancellation


def _create_job() -> Any:
    import win32job

    job = win32job.CreateJobObject(None, "")
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    info["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    return job


def _startup(output: IO[bytes], input_stream: IO[bytes]) -> Any:
    import msvcrt

    import win32con
    import win32process

    handle = msvcrt.get_osfhandle(output.fileno())
    os.set_handle_inheritable(handle, True)
    startup = win32process.STARTUPINFO()
    startup.dwFlags |= win32con.STARTF_USESTDHANDLES
    startup.hStdOutput = handle
    startup.hStdError = handle
    input_handle = msvcrt.get_osfhandle(input_stream.fileno())
    os.set_handle_inheritable(input_handle, True)
    startup.hStdInput = input_handle
    return startup


def _create_suspended(argv: list[str], cwd: Path, environment: dict[str, str], startup: Any) -> tuple:
    import win32con
    import win32process

    return cast(
        tuple,
        win32process.CreateProcess(
            None,
            subprocess.list2cmdline(argv),
            None,
            None,
            True,
            win32con.CREATE_SUSPENDED | win32con.CREATE_NO_WINDOW,
            environment,
            str(cwd),
            startup,
        ),
    )


def _wait(proc: Any, cancel: Cancellation, started: float, timeout: float) -> int:
    import win32event
    import win32process

    while win32event.WaitForSingleObject(proc, 100) == win32event.WAIT_TIMEOUT:
        cancel.check()
        if time.monotonic() - started > timeout:
            raise TimeoutError(f"Process exceeded {timeout}s")
    cancel.check()
    return cast(int, win32process.GetExitCodeProcess(proc))


def run(
    argv: list[str],
    cwd: Path,
    cancel: Cancellation,
    timeout: float,
    environment: dict[str, str],
    output: IO[bytes],
    input_stream: IO[bytes],
    started: float,
) -> int:
    import win32job
    import win32process

    job = _create_job()
    startup = _startup(output, input_stream)
    proc = thread = None
    try:
        proc, thread, _, _ = _create_suspended(argv, cwd, environment, startup)
        win32job.AssignProcessToJobObject(job, proc)

        def kill() -> None:
            win32job.TerminateJobObject(job, 1)

        cancel.add(kill)
        win32process.ResumeThread(thread)
        try:
            return _wait(proc, cancel, started, timeout)
        finally:
            cancel.remove(kill)
    finally:
        job.Close()
        if thread:
            thread.Close()
        if proc:
            proc.Close()
