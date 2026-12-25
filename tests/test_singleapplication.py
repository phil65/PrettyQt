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
