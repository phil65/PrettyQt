"""Run Python's cyclic garbage collector on the GUI thread only.

CPython runs an automatic collection on whichever thread happens to allocate the
object that pushes the young generation over its threshold. If that is a worker
thread (an executor, an asyncio loop thread, a server thread), the collector frees
every unreachable reference cycle there, including cycles that hold Qt wrappers.
Freeing a Python-owned Qt object deletes its C++ object, so a window, widget or
timer gets destroyed off the GUI thread, which Qt does not allow and which can crash
the process.

`enable()` turns off the automatic collection and runs it from a timer on the GUI
thread instead, generation by generation, with the thresholds of `gc.get_threshold()`
(the same technique as pyqtgraph's `GarbageCollector`):

```py
from prettyqt import widgets
from prettyqt.utils import guithreadgc

app = widgets.app()
guithreadgc.enable()  # after the QApplication exists, on its thread
...
app.exec()  # aboutToQuit collects once more on the GUI thread
stop_workers()
guithreadgc.disable()  # optional: hands collection back to CPython
```

What changes, and what doesn't:

- Only cyclic garbage moves to the GUI thread. Objects freed by reference counting
  are still freed on the thread that drops the last reference, and an explicit
  `gc.collect()` still collects on the calling thread.
- Collections need a running event loop (nested loops of modal dialogs and menus
  count: they run on the GUI thread too). While the GUI thread is busy, garbage
  waits for the next tick.
- After `exec()` returns, automatic collection stays off (workers may still run
  while the app tears down) until `disable()` or until the application is
  destroyed; a later `exec()` collects from the timer again.
- At most one collection per tick. Full collections (their cost grows with the
  heap) take at most about a tenth of the GUI thread's time: after one that took
  `t`, the next waits at least `9 * t` (generation 1 runs instead). CPython limits
  them by the ratio of new to surviving objects, which Python code can't read.
- `gc.freeze()` works as before: frozen objects are left out of every collection.
- If code calls `gc.enable()` while the helper is active, the next tick turns
  automatic collection off again. Call `disable()` to hand collection back.
- Free-threaded builds (3.14t, 3.15t) have no generations: every collection is a
  full, stop-the-world one on the calling thread, which is the GUI thread here.
  The helper triggers on the young count and applies the time limit above to
  every collection. If workers produce cyclic garbage faster than that budget
  collects it, memory grows until they slow down.
"""

import contextlib
import gc
import logging
import sysconfig
import threading
import time
import weakref

from prettyqt.qt import QtCore


logger = logging.getLogger(__name__)

DEFAULT_INTERVAL = 100
"""Milliseconds between two threshold checks."""

_MAX_FULL_GC_SHARE = 0.1
"""Upper bound for the share of GUI thread time spent in full collections."""

_FREE_THREADED = bool(sysconfig.get_config_var("Py_GIL_DISABLED"))


class _Collector:
    def __init__(self, app: QtCore.QCoreApplication, interval: int):
        self.app = weakref.ref(app)  # never keep the application alive
        self.gui_thread = threading.get_ident()
        self.next_full = 0.0  # perf_counter time before which no full collection runs
        self.collecting = False
        self.timer = QtCore.QTimer()  # Python-owned, lives on the GUI thread
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.check)
        app.aboutToQuit.connect(_on_app_quit)
        app.destroyed.connect(_on_app_destroyed)
        self.was_enabled = gc.isenabled()
        gc.disable()  # last: nothing above may fail with gc left off
        self.timer.start()

    def check(self):
        if self.collecting:  # a finalizer ran a nested event loop
            return
        if gc.isenabled():
            logger.debug("Automatic gc was enabled again, disabling it.")
            gc.disable()
        if (generation := self.pick_generation()) is None:
            return
        self.collecting = True
        try:
            start = time.perf_counter()
            gc.collect(generation)
            end = time.perf_counter()
        finally:
            self.collecting = False
        if _FREE_THREADED or generation == len(gc.get_threshold()) - 1:
            self.next_full = end + (end - start) * (1 / _MAX_FULL_GC_SHARE - 1)

    def pick_generation(self) -> int | None:
        """The generation CPython's automatic collection would collect now, or None."""
        thresholds = gc.get_threshold()
        counts = gc.get_count()
        if not thresholds[0] or counts[0] <= thresholds[0]:
            return None
        full_allowed = time.perf_counter() >= self.next_full
        if _FREE_THREADED:  # every collection is a full one
            return 0 if full_allowed else None
        # the oldest generation over its threshold; full collections (whose cost
        # grows with the heap) are rate-limited instead of CPython's survivor ratio
        oldest = min(len(counts), len(thresholds)) - 1
        for generation in range(oldest, 0, -1):
            if counts[generation] <= thresholds[generation]:
                continue
            if generation == oldest and not full_allowed:
                continue
            return generation
        return 0

    def collect(self):
        """Collect everything once, unless a collection is running already."""
        if not self.collecting:
            gc.collect()

    def stop(self, *, collect: bool):
        try:
            with contextlib.suppress(RuntimeError, TypeError):  # C++ object gone
                self.timer.stop()
                self.timer.timeout.disconnect(self.check)
            with contextlib.suppress(RuntimeError, TypeError):  # app gone / not connected
                if (app := self.app()) is not None:
                    app.aboutToQuit.disconnect(_on_app_quit)
                    app.destroyed.disconnect(_on_app_destroyed)
            if collect:
                self.collect()
        finally:
            if self.was_enabled:
                gc.enable()


_collector: _Collector | None = None


def _on_gui_thread(app: QtCore.QCoreApplication) -> bool:
    # QThread.isCurrentThread() needs Qt 6.8
    return QtCore.QThread.currentThread() == app.thread()


def enable(interval: int = DEFAULT_INTERVAL):
    """Run automatic garbage collection only on the GUI thread.

    Disables automatic collection (`gc.disable()`) and checks `gc.get_count()`
    against `gc.get_threshold()` every `interval` ms from a timer on the GUI
    thread, collecting the oldest generation over its threshold. Calling it again
    only changes the interval.

    Automatic collection comes back (if it was on before) on `disable()` or when the
    application is destroyed. `aboutToQuit` collects once more on the GUI thread.

    Args:
        interval: Milliseconds between two threshold checks (a positive int).

    Raises:
        RuntimeError: No QCoreApplication exists yet, or not called on its thread.
            Without an application there is no event loop to run the timer, so
            collection would stop altogether.
        ValueError: `interval` is not a positive int.
    """
    global _collector
    if not isinstance(interval, int) or isinstance(interval, bool) or interval <= 0:
        msg = f"interval must be a positive int (milliseconds), got {interval!r}"
        raise ValueError(msg)
    app = QtCore.QCoreApplication.instance()
    if app is None:
        msg = "guithreadgc.enable() needs a QCoreApplication: create it first."
        raise RuntimeError(msg)
    if not _on_gui_thread(app):
        msg = "guithreadgc.enable() must be called on the GUI thread."
        raise RuntimeError(msg)
    if _collector is not None and _collector.app() is not app:
        collector, _collector = _collector, None
        collector.stop(collect=False)  # left over from an earlier application
    if _collector is None:
        _collector = _Collector(app, interval)
    else:
        _collector.timer.setInterval(interval)


def disable():
    """Hand garbage collection back to CPython.

    Collects once on the GUI thread, then restores automatic collection if it was
    on when `enable()` was called. Does nothing when not enabled.

    Raises:
        RuntimeError: Not called on the GUI thread.
    """
    global _collector
    if _collector is None:
        return
    if threading.get_ident() != _collector.gui_thread:
        msg = "guithreadgc.disable() must be called on the GUI thread."
        raise RuntimeError(msg)
    collector, _collector = _collector, None
    collector.stop(collect=True)


def is_enabled() -> bool:
    """Whether garbage collection currently runs from the GUI thread timer."""
    return _collector is not None


def _on_app_quit():
    # keep automatic gc off: workers may still run while the app tears down
    if _collector is not None:
        _collector.collect()


def _on_app_destroyed():
    # the application (and its event loop) is gone: never leave gc switched off
    global _collector
    if _collector is not None:
        collector, _collector = _collector, None
        collector.stop(collect=False)
