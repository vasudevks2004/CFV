"""Real-process activation, slow-start and hidden-host lifecycle contracts."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

ROOT = Path(__file__).resolve().parents[1]
OWNER = r"""
import ctypes, json, os, sys, time
from pathlib import Path
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication, QWidget
from local_foundry.desktop_lifecycle import SingleInstance
root, mode = Path(sys.argv[1]), sys.argv[2]
app = QApplication([]); app.setQuitOnLastWindowClosed(False)
guard = SingleInstance(root)
assert guard.acquire()
count = 0
class HiddenHost(QWidget):
    def closeEvent(self, event):
        self.hide(); event.ignore()
window = HiddenHost(); window.setWindowTitle('naadan lifecycle test fixture')
window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
window.move(-10000, -10000); window.resize(300, 160)
def save():
    native = (
        bool(ctypes.windll.user32.IsWindowVisible(int(window.winId())))
        if os.name == 'nt' else window.isVisible()
    )
    temporary = root/'state.tmp'
    temporary.write_text(json.dumps({
        'visible': window.isVisible(), 'native_visible': native,
        'count': count, 'pid': os.getpid(),
    }))
    # On Windows the parent polling state.json can briefly prevent replacement.
    # Retry only publishing the same snapshot, never the action being tested.
    deadline = time.monotonic() + 0.5
    while True:
        try:
            temporary.replace(root/'state.json')
            break
        except PermissionError:
            if os.name != 'nt' or time.monotonic() >= deadline:
                raise
            time.sleep(0.005)
def show():
    global count
    count += 1; window.showNormal(); save()
def ready():
    guard.show_requested.connect(show); guard.window_ready(); save()
def control():
    path = root/'command'
    if not path.exists(): return
    command = path.read_text()
    if command == 'close':
        path.unlink(); window.close(); save()
    elif command == 'quit':
        path.unlink(); guard.server.close(); app.quit()
timer = QTimer(); timer.timeout.connect(control); timer.start(20)
if mode == 'delayed':
    QTimer.singleShot(1100, ready)
else:
    ready()
def start():
    save(); (root/'ready').write_text('yes')
    if mode == 'blocked': time.sleep(2)
QTimer.singleShot(0, start)
QTimer.singleShot(15000, app.quit)
app.exec()
"""
CLIENT = r"""
import json, sys, time
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from local_foundry.desktop_lifecycle import ActivationUnconfirmed, SingleInstance
app = QCoreApplication([])
guard = SingleInstance(Path(sys.argv[1]), activation_timeout_ms=int(sys.argv[3]))
started = time.monotonic()
try:
    acquired = guard.acquire(activate=sys.argv[2] == 'show')
    result = {'acquired': acquired, 'confirmed': not acquired}
except ActivationUnconfirmed:
    result = {'acquired': False, 'confirmed': False, 'unconfirmed': True}
result['seconds'] = round(time.monotonic() - started, 3)
print(json.dumps(result))
"""
RAW_CLIENT = r"""
from pathlib import Path
import json, sys
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket
from local_foundry.desktop_lifecycle import SingleInstance
app = QCoreApplication([]); name = SingleInstance(Path(sys.argv[1])).name
client = QLocalSocket(); client.connectToServer(name); assert client.waitForConnected(1000)
body = {
    'invalid': b'unknown\n', 'extra': b'show\nextra',
    'oversize': b'x'*100+b'\n', 'legacy': b'show\n',
}[sys.argv[2]]
client.write(body); client.flush()
if client.bytesToWrite(): client.waitForBytesWritten(500)
if sys.argv[2] == 'legacy': client.disconnectFromServer()
else: client.waitForReadyRead(700)
client.abort(); print(json.dumps({'sent': True}))
"""


def wait_for(operation, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = operation()
            if result:
                return result
        except (OSError, ValueError):
            pass
        time.sleep(0.02)
    raise AssertionError("Isolated lifecycle fixture did not reach the expected state")


def state(profile):
    return json.loads((profile / "state.json").read_text())


@pytest.fixture
def owner(tmp_path):
    processes = []

    def create(mode="normal", profile=None):
        profile = profile or tmp_path / str(len(processes))
        profile.mkdir(exist_ok=True)
        environment = os.environ.copy()
        if sys.platform == "win32":
            # These isolated children assert IsWindowVisible on a native HWND.
            # The parent suite remains offscreen; Qt's offscreen plugin cannot
            # implement this Windows lifecycle contract.
            environment["QT_QPA_PLATFORM"] = "windows"
        # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
        process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", OWNER, str(profile), mode],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        processes.append((process, profile))
        wait_for(lambda: (profile / "ready").exists() or process.poll() is not None)
        assert process.poll() is None, process.stderr.read().decode(errors="replace")
        return process, profile

    yield create
    for process, profile in processes:
        if process.poll() is None:
            command(profile, "quit")
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                # Windows' venv python.exe can be a launcher with a real Python
                # child. Stop only the tree created by this fixture.
                children = psutil.Process(process.pid).children(recursive=True)
                for child in children:
                    child.terminate()
                psutil.wait_procs(children, timeout=3)
                process.terminate()
                process.wait(timeout=5)
        if process.stderr:
            process.stderr.close()


def request(profile, *, activate=True, timeout=1800):
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", CLIENT, str(profile), "show" if activate else "ping", str(timeout)],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=8,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def command(profile, value):
    temporary = profile / "command.tmp"
    temporary.write_text(value)
    temporary.replace(profile / "command")


def test_hidden_owner_reopens_repeatedly_without_starting_a_second_writer(owner):
    process, profile = owner()
    original_pid = state(profile)["pid"]
    assert not state(profile)["visible"]
    for count in range(1, 4):
        result = request(profile)
        assert result["confirmed"] and not result["acquired"]
        # The fixture callback completes before this loop advances.
        observed = wait_for(lambda: state(profile) if state(profile)["count"] == count else None)  # noqa: B023
        assert observed["visible"] and observed["native_visible"]
        assert observed["pid"] == original_pid
        command(profile, "close")
        wait_for(lambda: not state(profile)["visible"])
    assert process.poll() is None


def test_background_duplicate_checks_liveness_without_showing_the_window(owner):
    process, profile = owner()
    result = request(profile, activate=False)
    assert result["confirmed"] and not result["acquired"]
    assert state(profile)["count"] == 0 and not state(profile)["visible"]
    assert process.poll() is None


def test_request_during_window_initialization_is_queued_until_ready(owner):
    process, profile = owner("delayed")
    result = request(profile, timeout=2400)
    assert result["confirmed"] and not result["acquired"]
    observed = wait_for(lambda: state(profile) if state(profile)["count"] == 1 else None)
    assert observed["visible"] and observed["native_visible"]
    assert process.poll() is None


def test_blocked_gui_is_reported_without_claiming_open_or_stealing_ownership(owner):
    process, profile = owner("blocked")
    original_pid = state(profile)["pid"]
    result = request(profile, timeout=500)
    assert result.get("unconfirmed") and not result["confirmed"] and not result["acquired"]
    assert result["seconds"] < 1.5
    assert not state(profile)["visible"] and state(profile)["count"] == 0
    assert process.poll() is None
    # Once the original GUI becomes responsive, another normal launch works.
    time.sleep(1.8)
    assert request(profile)["confirmed"]
    assert state(profile)["pid"] == original_pid


def test_only_complete_known_requests_activate_and_legacy_show_remains_supported(owner):
    _, profile = owner()
    for frame in ("invalid", "extra", "oversize"):
        # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-c", RAW_CLIENT, str(profile), frame],
            check=False,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert result.returncode == 0, result.stderr
        assert state(profile)["count"] == 0
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", RAW_CLIENT, str(profile), "legacy"],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=5,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert result.returncode == 0, result.stderr
    wait_for(lambda: state(profile)["count"] == 1)
    assert state(profile)["visible"]


def test_quitting_releases_ownership_for_the_next_launch(owner):
    process, profile = owner()
    command(profile, "quit")
    assert process.wait(timeout=5) == 0
    result = request(profile)
    assert result["acquired"] and not result["confirmed"]
