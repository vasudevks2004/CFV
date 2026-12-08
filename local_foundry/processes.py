"""No shell. On Windows assign suspended processes to kill-on-close Job Objects."""

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from local_foundry.events import Cancellation

_WORKERS = frozenset({"local_foundry.browser_worker", "local_foundry.image_worker"})
_RUNTIME_HELP = (
    "This optional tool requires a separately configured Python/browser or image runtime. "
    "Choose python.exe for optional tools in Advanced settings and install the required dependencies."
)


def worker_command(module: str, *args: str) -> tuple[list[str], dict[str, str]]:
    """Select a fixed worker interpreter without a windowed application relay.

    Frozen GUI executables have no reliable stdout relay. The selected console
    Python runs directly inside run_process's existing supervised process tree.
    Its import path comes from trusted installed workers, never generated code.
    """
    if module not in _WORKERS:
        raise ValueError("Only the browser and image workers can use the optional runtime.")
    if not getattr(sys, "frozen", False):
        return [sys.executable, "-B", "-m", module, *args], {}
    runtime = Path(os.environ.get("NAADAN_TOOL_PYTHON", ""))
    try:
        valid = (
            runtime.is_absolute()
            and runtime.is_file()
            and runtime.resolve() != Path(sys.executable).resolve()
            and (os.name != "nt" or runtime.name.casefold() == "python.exe")
        )
    except OSError:
        valid = False
    if not valid:
        raise RuntimeError(_RUNTIME_HELP)
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "tool-runtime"
    worker = root / "local_foundry" / (module.rsplit(".", 1)[1] + ".py")
    if not worker.is_file():
        raise RuntimeError(
            _RUNTIME_HELP + " The installed worker files are missing; repair the desktop installation."
        )
    # -P prevents generated code from shadowing the trusted package. -B keeps
    # workers from adding unsigned bytecode caches to the installed release.
    return [str(runtime), "-B", "-P", "-m", module, *args], {"PYTHONPATH": str(root)}


def run_process(
    argv: list[str], cwd: Path, cancel: Cancellation, timeout: float = 60, env: dict[str, str] | None = None
) -> dict:
    cancel.check()
    environment = os.environ.copy()
    environment.update(env or {})
    for name in list(environment):
        if name.startswith("GIT_"):
            del environment[name]
    environment["GIT_TERMINAL_PROMPT"] = "0"
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment.pop("GIT_EXTERNAL_DIFF", None)
    environment.pop("GIT_SSH_COMMAND", None)
    started = time.monotonic()
    with tempfile.TemporaryFile() as output, Path(os.devnull).open("rb") as input_stream:
        if os.name == "nt":
            import msvcrt

            import win32con
            import win32event
            import win32job
            import win32process

            job = win32job.CreateJobObject(None, "")
            info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
            info["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
            handle = msvcrt.get_osfhandle(output.fileno())
            os.set_handle_inheritable(handle, True)
            startup = win32process.STARTUPINFO()
            startup.dwFlags |= win32con.STARTF_USESTDHANDLES
            startup.hStdOutput = handle
            startup.hStdError = handle
            input_handle = msvcrt.get_osfhandle(input_stream.fileno())
            os.set_handle_inheritable(input_handle, True)
            startup.hStdInput = input_handle
            proc = thread = None
            try:
                proc, thread, _, _ = win32process.CreateProcess(
                    None,
                    subprocess.list2cmdline(argv),
                    None,
                    None,
                    True,
                    win32con.CREATE_SUSPENDED | win32con.CREATE_NO_WINDOW,
                    environment,
                    str(cwd),
                    startup,
                )
                win32job.AssignProcessToJobObject(job, proc)

                def kill() -> None:
                    win32job.TerminateJobObject(job, 1)

                cancel.add(kill)
                win32process.ResumeThread(thread)
                try:
                    while win32event.WaitForSingleObject(proc, 100) == win32event.WAIT_TIMEOUT:
                        cancel.check()
                        if time.monotonic() - started > timeout:
                            raise TimeoutError(f"Process exceeded {timeout}s")
                    cancel.check()
                    code = win32process.GetExitCodeProcess(proc)
                finally:
                    cancel.remove(kill)
            finally:
                # Closing the job kills remaining descendants even if their parent already exited.
                job.Close()
                if thread:
                    thread.Close()
                if proc:
                    proc.Close()
        else:
            process = subprocess.Popen(  # noqa: S603 -- Registry-approved argv; isolated process group.
                argv,
                cwd=cwd,
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

            def kill() -> None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)  # type: ignore[attr-defined]  # POSIX branch.

            cancel.add(kill)
            try:
                while process.poll() is None:
                    cancel.check()
                    if time.monotonic() - started > timeout:
                        raise TimeoutError(f"Process exceeded {timeout}s")
                    time.sleep(0.05)
                cancel.check()
                code = process.returncode
            finally:
                kill()
                process.wait()
                cancel.remove(kill)
        output.seek(0)
        text = output.read(2**20).decode("utf-8", errors="replace")
        truncated = bool(output.read(1))
    return {
        "returncode": code,
        "output": text,
        "output_truncated": truncated,
        "seconds": time.monotonic() - started,
    }
