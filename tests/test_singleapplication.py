"""Tests for SingleApplicationMixin, on a plain QObject (one application only)."""

import socket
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


@pytest.fixture
def name(qapp):
    return uuid.uuid4().hex


def test_second_instance_sends_a_message(qtbot, name):
    first = Instance(name)
    assert not first.is_running()
    second = Instance(name)
    assert second.is_running()
    with qtbot.waitSignal(first.message_received, timeout=5000) as blocker:
        assert second._send_message("öpen file.txt")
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
        assert other._send_message(f"file {i}")
    others[0]._out_socket.disconnectFromServer()
    qtbot.waitUntil(lambda: len(messages) >= 3, timeout=5000)  # noqa: PLR2004
    assert sorted(messages) == ["file 0", "file 1", "file 2"]
    assert others[1]._send_message("later")
    qtbot.waitUntil(lambda: messages[3:] == ["later"], timeout=5000)
    # closed connections are dropped with the next one
    others += [Instance(name)]
    assert others[-1]._send_message("last")
    qtbot.waitUntil(lambda: messages[4:] == ["last"], timeout=5000)
    assert len(first._in_streams) == 3  # noqa: PLR2004
