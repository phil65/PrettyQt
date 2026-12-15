"""Tests for prettyqt.utils.guithreadgc (cyclic gc only on the GUI thread)."""

import gc
import os
import subprocess
import sys
import threading
import weakref

import pytest

from prettyqt import core, qt
from prettyqt.utils import guithreadgc


@pytest.fixture
def gui_gc(qapp):
    guithreadgc.enable(interval=10)
    yield guithreadgc._collector
    guithreadgc.disable()


def run_script(code: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_API=qt.API)
    return subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120
    )


def test_enable_and_disable_switch_automatic_gc(qapp):
    assert gc.isenabled()
    guithreadgc.enable()
    try:
        assert not gc.isenabled()
        assert guithreadgc.is_enabled()
        guithreadgc.enable(interval=50)  # idempotent, only changes the interval
        assert guithreadgc._collector is not None
        assert guithreadgc._collector.timer.interval() == 50  # noqa: PLR2004
    finally:
        guithreadgc.disable()
    assert gc.isenabled()
    assert not guithreadgc.is_enabled()
    guithreadgc.disable()  # no-op when not enabled
    assert gc.isenabled()


def test_disable_restores_a_previously_disabled_gc(qapp):
    gc.disable()
    try:
        guithreadgc.enable()
        guithreadgc.disable()
        assert not gc.isenabled()
    finally:
        gc.enable()


def test_enable_off_the_gui_thread_raises(qapp):
    errors: list[BaseException] = []

    def call():
        try:
            guithreadgc.enable()
        except RuntimeError as e:
            errors.append(e)

    thread = threading.Thread(target=call)
    thread.start()
    thread.join()
    assert len(errors) == 1
    assert not guithreadgc.is_enabled()
    assert gc.isenabled()


def test_invalid_interval_leaves_gc_alone(qapp):
    for interval in (0, -1, 0.1, True):
        with pytest.raises(ValueError, match="positive int"):
            guithreadgc.enable(interval)  # ty: ignore[invalid-argument-type]
    assert gc.isenabled()
    assert not guithreadgc.is_enabled()


def test_disable_off_the_gui_thread_raises(qtbot, gui_gc):
    errors: list[BaseException] = []

    def call():
        try:
            guithreadgc.disable()
        except RuntimeError as e:
            errors.append(e)

    thread = threading.Thread(target=call)
    thread.start()
    thread.join()
    assert len(errors) == 1
    assert guithreadgc.is_enabled()


def test_gc_enabled_again_by_other_code_is_switched_off(qtbot, gui_gc):
    gc.enable()
    qtbot.waitUntil(lambda: not gc.isenabled(), timeout=2000)


def test_cycle_with_qobject_is_collected_on_the_gui_thread(qtbot, gui_gc):
    """Garbage produced by a worker must not make the worker collect Qt objects."""
    freed_on: list[str] = []

    class Holder:
        obj: core.Object

    class Node(core.Object):
        holder: Holder

    obj = Node()
    holder = Holder()
    holder.obj = obj
    obj.holder = holder  # cycle: only the cyclic collector frees it
    weakref.finalize(holder, lambda: freed_on.append(threading.current_thread().name))
    del obj, holder

    def allocate():
        # far more tracked cycles than the young threshold: with automatic gc on,
        # this collects (and frees the QObject) on the worker thread
        for _ in range(gc.get_threshold()[0] * 20):
            a: list = []
            a.append(a)

    worker = threading.Thread(target=allocate, name="allocator")
    worker.start()
    worker.join()
    assert freed_on == []  # the worker did not collect
    qtbot.waitUntil(lambda: freed_on != [], timeout=5000)
    assert freed_on == [threading.main_thread().name]


def test_pick_generation(monkeypatch, gui_gc):
    counts = [0, 0, 0]
    monkeypatch.setattr(guithreadgc, "_FREE_THREADED", False)
    monkeypatch.setattr(gc, "get_threshold", lambda: (2000, 10, 10))
    monkeypatch.setattr(gc, "get_count", lambda: tuple(counts))
    assert gui_gc.pick_generation() is None
    counts[:] = [2001, 0, 0]
    assert gui_gc.pick_generation() == 0
    counts[:] = [2001, 11, 0]
    assert gui_gc.pick_generation() == 1
    counts[:] = [2001, 11, 11]
    assert gui_gc.pick_generation() == 2  # noqa: PLR2004
    counts[:] = [100, 11, 11]  # only a young overflow triggers anything
    assert gui_gc.pick_generation() is None
    # a recent expensive full collection: generation 1 instead
    counts[:] = [2001, 11, 11]
    monkeypatch.setattr(gui_gc, "next_full", float("inf"))
    assert gui_gc.pick_generation() == 1
    counts[:] = [2001, 0, 11]
    assert gui_gc.pick_generation() == 0
    # threshold 0 means "never collect automatically"
    monkeypatch.setattr(gc, "get_threshold", lambda: (0, 10, 10))
    assert gui_gc.pick_generation() is None


def test_pick_generation_free_threaded(monkeypatch, gui_gc):
    counts = [3000, 0, 0]
    monkeypatch.setattr(guithreadgc, "_FREE_THREADED", True)
    monkeypatch.setattr(gc, "get_threshold", lambda: (2000, 10, 10))
    monkeypatch.setattr(gc, "get_count", lambda: tuple(counts))
    assert gui_gc.pick_generation() == 0
    counts[0] = 100
    assert gui_gc.pick_generation() is None
    # every collection is a full one: all of them are rate-limited
    counts[0] = 3000
    monkeypatch.setattr(gui_gc, "next_full", float("inf"))
    assert gui_gc.pick_generation() is None


def test_app_lifecycle():
    """Needs an application; quitting collects, destroying it restores automatic gc."""
    result = run_script("""
import gc
from prettyqt import core, widgets
from prettyqt.utils import guithreadgc

try:
    guithreadgc.enable()
except RuntimeError:
    pass
else:
    raise AssertionError("enable() without an application")
assert gc.isenabled()
app = widgets.Application([])
guithreadgc.enable()
assert not gc.isenabled()
core.Timer.singleShot(50, app.quit)
app.exec()
# workers may still run during teardown: automatic gc stays off
assert not gc.isenabled()
assert guithreadgc.is_enabled()
guithreadgc.disable()
assert gc.isenabled()
guithreadgc.enable()
del app
if widgets.Application.instance() is None:  # PyQt6 deletes it, PySide6 keeps it
    assert gc.isenabled(), "destroying the application did not restore gc"
    assert not guithreadgc.is_enabled()
print("ok")
""")
    assert result.returncode == 0, result.stderr[-2000:]
    assert "ok" in result.stdout


STRESS = """
import gc, sys, threading, time
from prettyqt import widgets
from prettyqt.qt import QtCore, QtWidgets
from prettyqt.utils import guithreadgc

app = widgets.Application([])
guithreadgc.enable()
stop = threading.Event()
freed_off_thread = []

class Marker:
    def __del__(self):
        if threading.current_thread() is not threading.main_thread():
            freed_off_thread.append(1)

def allocate():
    while not stop.is_set():
        for _ in range(2000):
            a = []
            a.append(a)
        time.sleep(0)

workers = [threading.Thread(target=allocate) for _ in range(2)]
for worker in workers:
    worker.start()
end = time.monotonic() + 2
while time.monotonic() < end:
    for _ in range(20):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.addWidget(QtWidgets.QLabel("x", w))
        QtCore.QTimer(w).start(1000)
        w.cycle = w
        w.marker = Marker()
        w.show()
        del w, layout
    app.processEvents()
stop.set()
for worker in workers:
    worker.join()
guithreadgc.disable()
assert not freed_off_thread, f"{len(freed_off_thread)} freed off the GUI thread"
print("ok")
"""


@pytest.mark.skipif(
    sys.platform == "darwin" and bool(os.environ.get("CI")),
    reason="mostly collecting under this load; macOS CI runners hit the timeout",
)
def test_stress_widgets_in_cycles_with_allocating_workers():
    """Shown widgets in cycles, dropped while two workers churn out garbage.

    Without the helper this segfaults PySide6 within a second or two (the workers'
    automatic collections delete the widgets off the GUI thread); PyQt6 survives
    but frees nearly all widgets on the workers.
    """
    result = run_script(STRESS)
    assert result.returncode == 0, result.stderr[-2000:]
    assert "ok" in result.stdout
