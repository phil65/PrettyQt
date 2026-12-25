"""Tests for signal hooks and unified asyncio integration."""

import asyncio
import contextvars
import gc
import os
import subprocess
import sys
import threading
import weakref

import pytest

from prettyqt import core, qt, widgets
from prettyqt.utils import signalhooks


class _Emitter(core.Object):
    ping = core.Signal()
    value_changed = core.Signal(int)
    pair_changed = core.Signal(str, int)


class _CountingHook:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.emits: list[tuple[str, tuple]] = []

    def wrap_slot(self, signal_info, slot):
        def _invoke(target, args):
            self.calls.append((signal_info.name, args))
            return target(*args)

        return signalhooks.make_safe_slot_wrapper(slot, _invoke)

    def on_emit(self, signal_info, args):
        self.emits.append((signal_info.name, args))


def test_signal_hook_arg_trimming_and_disconnect(qapp):
    manager = signalhooks.get_hook_manager()
    hook = _CountingHook()
    manager.register(hook)
    try:
        assert manager.active
        emitter = _Emitter()
        received_zero: list[str] = []
        received_one: list[int] = []
        received_var: list[tuple] = []

        def zero_arg():
            received_zero.append("ok")

        def one_arg(val):
            received_one.append(val)

        def var_args(*args):
            received_var.append(args)

        emitter.value_changed.connect(zero_arg)
        emitter.value_changed.connect(one_arg)
        emitter.pair_changed.connect(var_args)

        emitter.value_changed.emit(42)
        emitter.pair_changed.emit("a", 1)

        assert received_zero == ["ok"]
        assert received_one == [42]
        assert received_var == [("a", 1)]
        assert ("value_changed", ()) in hook.calls
        assert ("value_changed", (42,)) in hook.calls
        assert ("pair_changed", ("a", 1)) in hook.calls
        assert ("value_changed", (42,)) in hook.emits

        # Disconnecting the original function still works.
        emitter.value_changed.disconnect(zero_arg)
        emitter.value_changed.emit(99)
        assert received_zero == ["ok"]
        assert received_one == [42, 99]
    finally:
        manager.unregister(hook)
    assert not manager.active


def test_signal_hook_disconnect_after_unregister(qapp):
    """Slots connected while a hook was active can be disconnected later."""
    manager = signalhooks.get_hook_manager()
    manager._wrapped.clear()  # connections of other tests
    manager._restore_disconnect()
    original = core.SignalInstance.disconnect
    received = []

    def slot(value):
        received.append(value)

    def other_slot(value):
        received.append(-value)

    emitter = _Emitter()
    for connected in (slot, other_slot):
        hook = _CountingHook()
        manager.register(hook)
        emitter.value_changed.connect(connected)
        manager.unregister(hook)
    emitter.value_changed.emit(1)
    assert sorted(received) == [-1, 1]
    emitter.value_changed.disconnect(slot)
    emitter.value_changed.emit(2)
    assert sorted(received) == [-2, -1, 1]
    emitter.value_changed.disconnect(other_slot)
    emitter.value_changed.emit(3)
    assert sorted(received) == [-2, -1, 1]
    # nothing left to disconnect: not patched any more
    assert core.SignalInstance.disconnect is original


def test_signal_hook_disconnect_with_an_outdated_entry(qapp):
    """A wrapped slot which is not connected must not get in the way.

    The entries of a deleted sender can match a new one at the same memory address.
    """
    wrapped = []

    class KeepingHook(_CountingHook):
        def wrap_slot(self, signal_info, slot):
            wrapped.append(super().wrap_slot(signal_info, slot))
            return wrapped[-1]

    manager = signalhooks.get_hook_manager()
    hook = KeepingHook()
    received = []

    def slot(value):
        received.append(value)

    emitter = _Emitter()
    manager.register(hook)
    connection = emitter.value_changed.connect(slot)
    manager.unregister(hook)
    core.QObject.disconnect(connection)  # the entry stays, the hook keeps the wrapper
    emitter.value_changed.connect(slot)
    emitter.value_changed.emit(1)
    emitter.value_changed.disconnect(slot)
    emitter.value_changed.emit(2)
    assert received == [1]


def test_signal_hook_slot_with_type_checking_annotation(qapp):
    """Connecting must not evaluate the annotations of the slot."""

    def slot(value: OnlyImportedForTypeChecking) -> None:  # noqa: F821  # ty: ignore
        received.append(value)

    received = []
    manager = signalhooks.get_hook_manager()
    hook = _CountingHook()
    manager.register(hook)
    try:
        emitter = _Emitter()
        emitter.value_changed.connect(slot)
        emitter.pair_changed.connect(slot)
        emitter.value_changed.emit(42)
        emitter.pair_changed.emit("a", 1)
    finally:
        manager.unregister(hook)
    assert received == [42, "a"]
    assert len(hook.calls) == 2  # noqa: PLR2004


def test_signal_hook_bound_method_disconnect_and_gc(qapp):
    manager = signalhooks.get_hook_manager()
    hook = _CountingHook()
    manager.register(hook)
    try:
        emitter = _Emitter()
        calls: list[int] = []

        class Receiver(core.Object):
            def on_val(self, v: int) -> None:
                calls.append(v)

        recv = Receiver()
        emitter.value_changed.connect(recv.on_val)
        emitter.value_changed.emit(7)
        assert calls == [7]

        # Bound method disconnect works even when `recv.on_val` is a fresh method obj.
        emitter.value_changed.disconnect(recv.on_val)
        emitter.value_changed.emit(8)
        assert calls == [7]

        # Reconnect and ensure QObject receiver can still be garbage-collected.
        emitter.value_changed.connect(recv.on_val)
        wref = weakref.ref(recv)
        del recv
        gc.collect()
        assert wref() is None
        emitter.value_changed.emit(9)
        assert calls == [7]
    finally:
        manager.unregister(hook)


def test_signal_hook_skips_cpp_slots_and_signal_chaining(qapp):
    manager = signalhooks.get_hook_manager()
    hook = _CountingHook()
    manager.register(hook)
    try:
        e1 = _Emitter()
        e2 = _Emitter()
        seen: list[int] = []
        e1.value_changed.connect(e2.value_changed)
        e2.value_changed.connect(seen.append)
        e1.objectNameChanged.connect(e2.setObjectName)  # C++ builtin slot

        e1.value_changed.emit(123)
        e1.setObjectName("named")

        assert seen == [123]
        assert e2.objectName() == "named"
    finally:
        manager.unregister(hook)


def test_async_bridge_submit_and_contextvars_roundtrip(qapp, qtbot):
    var: contextvars.ContextVar[str] = contextvars.ContextVar("test_var", default="none")
    observed: dict[str, object] = {}

    with core.AsyncBridge() as bridge:
        token = var.set("from-gui")
        try:

            async def work() -> str:
                observed["in_async_thread"] = var.get()
                await asyncio.sleep(0.01)

                def on_gui() -> tuple[str, bool]:
                    return var.get(), core.QThread.currentThread() == qapp.thread()

                gui_val, is_main = await bridge.call_in_gui_thread(on_gui)
                observed["in_gui_callback"] = gui_val
                observed["is_main_thread"] = is_main
                return f"done:{gui_val}"

            fut = bridge.submit(work())
        finally:
            var.reset(token)

        qtbot.waitUntil(fut.done, timeout=3000)
        assert fut.result() == "done:from-gui"
        assert observed == {
            "in_async_thread": "from-gui",
            "in_gui_callback": "from-gui",
            "is_main_thread": True,
        }


def test_wait_for_signal_zero_one_multi_and_timeout(qapp, qtbot):
    emitter = _Emitter()
    silent = _Emitter()

    with core.AsyncBridge() as bridge:
        fut_zero = bridge.submit(core.wait_for_signal(emitter.ping, timeout=2.0))
        fut_one = bridge.submit(core.wait_for_signal(emitter.value_changed, timeout=2.0))
        fut_pair = bridge.submit(core.wait_for_signal(emitter.pair_changed, timeout=2.0))
        fut_timeout = bridge.submit(core.wait_for_signal(silent.ping, timeout=0.03))

        # Let the bridge thread register its connections before emitting.
        qtbot.wait(50)
        expected_val = 55
        emitter.ping.emit()
        emitter.value_changed.emit(expected_val)
        emitter.pair_changed.emit("hello", 9)

        qtbot.waitUntil(
            lambda: all(f.done() for f in (fut_zero, fut_one, fut_pair, fut_timeout)),
            timeout=3000,
        )
        assert fut_zero.result() is None
        assert fut_one.result() == expected_val
        assert fut_pair.result() == ("hello", 9)
        with pytest.raises(TimeoutError):
            fut_timeout.result()


def test_enable_async_slots_and_disconnect(qapp, qtbot):
    emitter = _Emitter()
    done: list[str] = []

    async def on_value() -> None:  # 0-arg slot on 1-arg signal (arg trimming!)
        await asyncio.sleep(0.01)
        val = await core.run_in_gui_thread(lambda: "gui-ok")
        done.append(val)

    try:
        with core.async_slots_enabled():
            emitter.value_changed.connect(on_value)
            emitter.value_changed.emit(1)
            qtbot.waitUntil(lambda: len(done) == 1, timeout=3000)
            assert done == ["gui-ok"]

            emitter.value_changed.disconnect(on_value)
            emitter.value_changed.emit(2)
            qtbot.wait(50)
            assert done == ["gui-ok"]
    finally:
        core.aio.stop_async_bridge()


def test_core_slot_decorator_async(qapp, qtbot):
    results: list[int] = []

    class Handler(core.Object):
        @core.Slot(int)
        async def handle(self, value: int) -> None:
            await asyncio.sleep(0.01)
            results.append(value * 2)

    emitter = _Emitter()
    handler = Handler()
    emitter.value_changed.connect(handler.handle)
    try:
        emitter.value_changed.emit(21)
        qtbot.waitUntil(lambda: results == [42], timeout=3000)
    finally:
        core.aio.stop_async_bridge()


def test_run_async_bridge_backend(qapp):
    completed: list[str] = []

    async def main_coro() -> None:
        await asyncio.sleep(0.01)
        label = await core.run_in_gui_thread(lambda: widgets.Label("hi").text())
        completed.append(label)

    exit_code = core.CoreApplication.run_async(
        main_coro(),
        backend="bridge",
        keep_running=False,
    )
    assert exit_code == 0
    assert completed == ["hi"]


def test_async_bridge_stop_serves_the_cleanup_of_tasks(qapp):
    """Tasks which need the GUI thread to clean up must not block stop()."""
    emitter = _Emitter()
    cleaned_up = []

    async def cleanup():
        try:
            await asyncio.Event().wait()
        finally:
            await core.run_in_gui_thread(cleaned_up.append, 1)

    bridge = core.AsyncBridge().start()
    futures = [
        bridge.submit(core.wait_for_signal(emitter.ping)),
        bridge.submit(cleanup()),
    ]

    async def started():
        await core.run_in_gui_thread(lambda: None)

    future = bridge.submit(started())
    while not future.done():
        qapp.processEvents()
    thread = bridge._thread
    bridge.stop(timeout=60)  # took as long as the timeout
    assert not thread.is_alive()
    assert all(future.cancelled() for future in futures)
    assert cleaned_up == [1]


def test_async_bridge_stop_during_stop(qapp):
    """The cleanup of a task calls stop() while it already waits for the task."""
    bridge = core.AsyncBridge().start()
    started = threading.Event()
    cleaned_up = []

    async def cleanup():
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            await core.run_in_gui_thread(bridge.stop)
            bridge.stop()
            await core.run_in_gui_thread(cleaned_up.append, 1)

    future = bridge.submit(cleanup())
    assert started.wait(timeout=5)
    thread = bridge._thread
    bridge.stop(timeout=60)
    assert not thread.is_alive()
    assert future.cancelled()
    assert cleaned_up == [1]
    assert not bridge.is_running
    assert bridge.start().is_running
    bridge.stop()
    assert not bridge.is_running


def test_async_bridge_stop_reports_a_thread_which_still_runs(qapp, caplog):
    started, release = threading.Event(), threading.Event()

    async def block():
        started.set()
        release.wait()

    bridge = core.AsyncBridge().start()
    thread = bridge._thread
    bridge.submit(block())
    started.wait()
    bridge.stop(timeout=0.05)
    assert "still runs" in caplog.text
    release.set()
    thread.join()


@pytest.mark.parametrize("shared", [False, True], ids=["submit", "schedule_coroutine"])
def test_cancelling_the_future_cancels_the_coroutine(qapp, shared):
    started, ended = threading.Event(), threading.Event()
    log = []

    async def job():
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            log.append("cancelled")
            raise
        finally:
            ended.set()

    bridge = core.aio.get_async_bridge() if shared else core.AsyncBridge().start()
    try:
        future = core.schedule_coroutine(job()) if shared else bridge.submit(job())
        assert started.wait(10)
        assert future.cancel()
        assert ended.wait(10)
        assert log == ["cancelled"]
    finally:
        core.aio.stop_async_bridge()
        bridge.stop()


def test_async_bridge_started_before_the_application():
    """It reaches the GUI thread as soon as there is one, and stops at exit."""
    code = """
from prettyqt import core
from prettyqt.core import aio

bridge = aio.get_async_bridge()  # e.g. at import time
app = core.CoreApplication([])


async def job():
    await core.run_in_gui_thread(print, "called")
    await core.run_in_gui_thread(app.quit)


core.schedule_coroutine(job())
core.QTimer.singleShot(10_000, app.quit)  # if job() fails
app.exec()
print("running:", bridge.is_running)
"""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_API=qt.API)
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.split() == ["called", "running:", "False"]
