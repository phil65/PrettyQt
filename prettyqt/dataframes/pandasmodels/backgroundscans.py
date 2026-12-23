"""`BackgroundScans`: whole-column scans of a frame off the GUI thread."""

from collections import deque
import logging
import threading
from typing import TYPE_CHECKING, Any

from prettyqt import core


if TYPE_CHECKING:
    from collections.abc import Callable, Hashable


logger = logging.getLogger(__name__)

SYNC_SCAN_ROWS = 200_000
"""Frames up to this many rows are scanned right away (a few ms per column)."""
START_DELAY_MS = 50
"""The worker starts this long after the first request, so the paint that asked
for the values finishes first: a busy worker competes with it for the GIL."""


class BackgroundScans(core.Object):
    """Computes keyed values (value ranges, null counts) in one worker thread.

    `get(key, fn)` returns the value if it is known; otherwise it queues `fn` (once
    per key) and returns `PENDING`. When `fn` has run, `ready(key, value)` is
    emitted on the GUI thread and `get` returns the value from then on. Requests are
    served in order, one at a time (a frame's scans don't compete for every core),
    starting `START_DELAY_MS` after the first request.

    `reset()` (the frame changed) forgets the values, drops queued work and makes
    the results of a scan still running stale: they are never emitted. `discard(key)`
    does the same for one key (e.g. an edited column).

    Use it from the GUI thread; `fn` runs in the worker and must be thread-safe.
    """

    PENDING: Any = object()
    """Returned by `get` while the value is being computed."""

    ready = core.Signal(object, object)
    """(key, value) of a finished scan of the current frame (GUI thread)."""
    # (generation, key, key version, value) from the worker, queued to the GUI thread
    _finished = core.Signal(int, object, int, object)

    def __init__(self, parent: core.QObject | None = None):
        super().__init__(parent=parent)
        self._values: dict[Hashable, Any] = {}
        self._pending: set[Hashable] = set()
        self._versions: dict[Hashable, int] = {}  # bumped by discard()
        self._generation = 0
        self._lock = threading.Lock()
        self._queue: deque[tuple[int, Hashable, int, Callable[[], Any]]] = deque()
        self._worker: threading.Thread | None = None
        self._start_timer = core.QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.setInterval(START_DELAY_MS)
        self._start_timer.timeout.connect(self._start_worker)
        self._finished.connect(self._on_finished)

    def get(self, key: Hashable, fn: Callable[[], Any]) -> Any:
        """The value of `key`, or `PENDING` after queueing `fn` to compute it."""
        if key in self._values:
            return self._values[key]
        if key not in self._pending:
            self._pending.add(key)
            version = self._versions.get(key, 0)
            with self._lock:
                self._queue.append((self._generation, key, version, fn))
                idle = self._worker is None
            if idle and not self._start_timer.isActive():
                self._start_timer.start()
        return self.PENDING

    def set(self, key: Hashable, value: Any):
        """Store a value computed elsewhere (e.g. synchronously for a small frame).

        A scan of the key still queued or running is dropped.
        """
        self._versions[key] = self._versions.get(key, 0) + 1
        self._values[key] = value
        self._pending.discard(key)

    def discard(self, key: Hashable):
        """Forget one value; a scan of it still queued or running is dropped."""
        self._versions[key] = self._versions.get(key, 0) + 1
        self._values.pop(key, None)
        self._pending.discard(key)

    def is_pending(self) -> bool:
        """True while scans of the current frame are queued or running."""
        return bool(self._pending)

    def reset(self):
        """Forget all values; queued and running scans of the old frame are dropped."""
        with self._lock:
            self._generation += 1
            self._queue.clear()
        self._values.clear()
        self._pending.clear()
        self._versions.clear()

    def _start_worker(self):
        with self._lock:
            if self._worker is None and self._queue:
                self._worker = threading.Thread(
                    target=self._run, name="prettyqt-scan", daemon=True
                )
                self._worker.start()

    def _run(self):
        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                generation, key, version, fn = self._queue.popleft()
            if version != self._versions.get(key, 0):  # discarded while queued
                continue
            try:
                value = fn()
            except Exception:
                logger.exception("Background scan %r failed", key)
                value = None
            try:
                self._finished.emit(generation, key, version, value)
            except RuntimeError:  # the owner was deleted meanwhile
                return

    def _on_finished(self, generation: int, key: Hashable, version: int, value: Any):
        if generation != self._generation:  # a previous frame
            return
        if version != self._versions.get(key, 0):  # discarded meanwhile
            return
        self.set(key, value)
        self.ready.emit(key, value)
