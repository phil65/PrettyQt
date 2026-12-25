"""Tests for SingleApplicationMixin, on a plain QObject (one application only)."""

import pathlib
import socket
import subprocess
import sys
import uuid

import pytest

from prettyqt import core
from prettyqt.utils.singleapplication import SingleApplicationMixin


class Instance(SingleApplicationMixin, core.Object):
    def __init__(self, name: str):
        self._name = name
        super().__init__()

    def applicationName(self):
        return self._name


def _send(instance: Instance, message: str):
    if sys.platform == "win32":
        # A pipe is only written once the other end reads it, here in the same thread:
        # waiting for it in `_send_message` would fail.
        instance._out_stream << message << "\n"
        instance._out_stream.flush()
    else:
        assert instance._send_message(message)


@pytest.fixture
def name(qapp):
    return uuid.uuid4().hex


def test_second_instance_sends_a_message(qtbot, name):
    first = Instance(name)
    assert not first.is_running()
    second = Instance(name)
    assert second.is_running()
    with qtbot.waitSignal(first.message_received, timeout=5000) as blocker:
        _send(second, "öpen file.txt")
    assert blocker.args == ["öpen file.txt"]


@pytest.mark.skipif(sys.platform == "win32", reason="no socket files")
def test_socket_file_of_a_crashed_instance(qtbot, name):
    path = f"{core.QDir.tempPath()}/{Instance.__name__}{name}"
    with socket.socket(socket.AF_UNIX) as crashed:
        crashed.bind(path)  # stays behind, nobody listens
    first = Instance(name)
    assert not first.is_running()
    assert first._server.isListening()
    assert Instance(name).is_running()


def test_messages_of_several_instances(qtbot, name):
    """None is lost if others connect before the first one is served."""
    first = Instance(name)
    messages = []
    first.message_received.connect(messages.append)
    others = [Instance(name) for _ in range(3)]
    for i, other in enumerate(others):
        _send(other, f"file {i}")
    others[0]._out_socket.disconnectFromServer()
    qtbot.waitUntil(lambda: len(messages) >= 3, timeout=5000)  # noqa: PLR2004
    assert sorted(messages) == ["file 0", "file 1", "file 2"]
    _send(others[1], "later")
    qtbot.waitUntil(lambda: messages[3:] == ["later"], timeout=5000)
    # closed connections are dropped with the next one
    others += [Instance(name)]
    _send(others[-1], "last")
    qtbot.waitUntil(lambda: messages[4:] == ["last"], timeout=5000)
    assert len(first._in_streams) == 3  # noqa: PLR2004


# Between "nobody answers" and listening, it waits for the other one to get there, too.
SCRIPT = """
import pathlib, sys, time
from prettyqt import core, network
from prettyqt.utils.singleapplication import SingleApplicationMixin

folder, name, role, other = sys.argv[1:]

class Socket(network.LocalSocket):
    def waitForConnected(self, *args):
        if connected := super().waitForConnected(*args):
            return connected
        pathlib.Path(folder, role).touch()
        end = time.monotonic() + 1
        while time.monotonic() < end and not pathlib.Path(folder, other).exists():
            time.sleep(0.01)
        return connected

network.LocalSocket = Socket

class App(SingleApplicationMixin, core.CoreApplication):
    def applicationName(self):
        return name

while not pathlib.Path(folder, "go").exists():
    time.sleep(0.01)
app = App([])
print("second" if app.is_running() else "first", flush=True)
sys.stdin.read()
"""


def test_two_starts_at_the_same_moment(tmp_path, name):
    """Only one of them is the first instance, it does not lose its name."""
    cmd = [sys.executable, "-c", SCRIPT, str(tmp_path), name]
    processes = [
        subprocess.Popen(
            [*cmd, *roles],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            cwd=pathlib.Path(__file__).parents[1],
        )
        for roles in (("a", "b"), ("b", "a"))
    ]
    try:
        (tmp_path / "go").touch()
        # the pipes stay open meanwhile: the first one must not quit before the second
        lines = [process.stdout.readline().strip() for process in processes]
    finally:
        for process in processes:
            process.communicate("", timeout=30)
    assert sorted(lines) == ["first", "second"]
