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
app.exec()  # aboutToQuit collects once more and restores automatic gc
```

What changes, and what doesn't:

- Only cyclic garbage moves to the GUI thread. Objects freed by reference counting
  are still freed on the thread that drops the last reference, and an explicit
  `gc.collect()` still collects on the calling thread.
- Collections need a running event loop (nested loops of modal dialogs and menus
  count: they run on the GUI thread too). While the GUI thread is busy, garbage
  waits for the next tick.
- At most one collection per tick. Full collections (generation 2, their cost
  grows with the heap) take at most about a tenth of the GUI thread's time: after
  one that took `t`, the next waits at least `9 * t` (generation 1 runs instead).
  CPython limits them by the ratio of new to surviving objects, which Python code
  can't read.
- `gc.freeze()` works as before: frozen objects are left out of every collection.
- If code calls `gc.enable()` while the helper is active, the next tick turns
  automatic collection off again. Call `disable()` to hand collection back.
- Free-threaded builds (3.14t, 3.15t) have no generations: every collection is a
  full one and runs stop-the-world on the calling thread, which is the GUI thread
  here. Like CPython there, the helper collects once the young count exceeds both
  the threshold and a quarter of the objects alive after the last collection
  (counted with `gc.get_objects()` after each collection).
"""

import contextlib
import gc
import logging
import sysconfig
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
        self.was_enabled = gc.isenabled()
        self.next_full = 0.0  # perf_counter time before which no full collection runs
        self.heap_size = 0  # free-threaded: objects alive after the last collection
        gc.disable()
        self.timer = QtCore.QTimer()  # Python-owned, lives on the GUI thread
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.check)
        app.aboutToQuit.connect(_on_app_quit)
        app.destroyed.connect(_on_app_destroyed)
        self.timer.start()

    def check(self):
        if gc.isenabled():
            logger.debug("Automatic gc was enabled again, disabling it.")
            gc.disable()
        if (generation := self.pick_generation()) is None:
            return
        start = time.perf_counter()
        gc.collect(generation)
        end = time.perf_counter()
        if _FREE_THREADED:
            self.heap_size = len(gc.get_objects())
        elif generation == len(gc.get_threshold()) - 1:
            self.next_full = end + (end - start) * (1 / _MAX_FULL_GC_SHARE - 1)

    def pick_generation(self) -> int | None:
        """The generation CPython's automatic collection would collect now, or None."""
        thresholds = gc.get_threshold()
        counts = gc.get_count()
        limit = thresholds[0]
        if _FREE_THREADED:
            # one generation: scale the trigger with the heap like CPython does
            limit = max(limit, self.heap_size // 4)
        if not thresholds[0] or counts[0] <= limit:
            return None
        if _FREE_THREADED:
            return 0  # every collection is a full one
        # the oldest generation over its threshold; full collections (whose cost
        # grows with the heap) are rate-limited instead of CPython's survivor ratio
        oldest = min(len(counts), len(thresholds)) - 1
        for generation in range(oldest, 0, -1):
            if counts[generation] <= thresholds[generation]:
                continue
            if generation == oldest and time.perf_counter() < self.next_full:
                continue
            return generation
        return 0

    def stop(self, *, collect: bool):
        with contextlib.suppress(RuntimeError, TypeError):  # C++ object already gone
            self.timer.stop()
            self.timer.timeout.disconnect(self.check)
        if (app := self.app()) is not None:
            for signal, slot in (
                (app.aboutToQuit, _on_app_quit),
                (app.destroyed, _on_app_destroyed),
            ):
                with contextlib.suppress(RuntimeError, TypeError):  # not connected
                    signal.disconnect(slot)
        if collect:
            gc.collect()
        if self.was_enabled:
            gc.enable()


_collector: _Collector | None = None


def _require_gui_thread(app: QtCore.QCoreApplication, action: str):
    if not app.thread().isCurrentThread():
        msg = f"guithreadgc.{action}() must be called on the GUI thread."
        raise RuntimeError(msg)


def enable(interval: int = DEFAULT_INTERVAL):
    """Run automatic garbage collection only on the GUI thread.

    Disables automatic collection (`gc.disable()`) and checks `gc.get_count()`
    against `gc.get_threshold()` every `interval` ms from a timer on the GUI
    thread, collecting the oldest generation over its threshold. Calling it again
    only changes the interval.

    Automatic collection comes back (if it was on before) on `disable()`, when the
    application is about to quit, or when it is destroyed.

    Args:
        interval: Milliseconds between two threshold checks.

    Raises:
        RuntimeError: No QCoreApplication exists yet, or not called on its thread.
            Without an application there is no event loop to run the timer, so
            collection would stop altogether.
    """
    global _collector
    app = QtCore.QCoreApplication.instance()
    if app is None:
        msg = "guithreadgc.enable() needs a QCoreApplication: create it first."
        raise RuntimeError(msg)
    _require_gui_thread(app, "enable")
    if _collector is not None and _collector.app() is not app:
        _collector.stop(collect=False)  # left over from an earlier application
        _collector = None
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
    app = QtCore.QCoreApplication.instance()
    if app is not None:
        _require_gui_thread(app, "disable")
    collector, _collector = _collector, None
    collector.stop(collect=True)


def is_enabled() -> bool:
    """Whether garbage collection currently runs from the GUI thread timer."""
    return _collector is not None


def _on_app_quit():
    disable()


def _on_app_destroyed():
    # the application (and its event loop) is gone: never leave gc switched off
    global _collector
    if _collector is not None:
        collector, _collector = _collector, None
        collector.stop(collect=False)
