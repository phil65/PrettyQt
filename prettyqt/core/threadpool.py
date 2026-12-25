from collections.abc import Callable
import functools
import inspect
import logging
from typing import Self
import weakref

from prettyqt import core


logger = logging.getLogger(__name__)


class Signals(core.Object):
    finished = core.Signal()
    error = core.Signal(Exception)
    result = core.Signal(object)
    progress = core.Signal(int)


class Worker(core.Runnable):
    """Worker thread.

    Inherits from QRunnable to handler worker thread setup, signals and wrap-up.

    Arguments:
        fn:     The function callback to run on this worker thread.
                Supplied args and kwargs will be passed through to the runner.
        args:   Arguments to pass to the callback function
        kwargs: Keywords to pass to the callback function

    """

    def __init__(self, fn: Callable, *args, **kwargs):
        self.fn = fn
        self.args = args
        self.keyword_args = kwargs
        self.signals = Signals()
        super().__init__()

        # Add the callback to our kwargs
        # self.keyword_args["progress_callback"] = self.signals.progress

    def __getattr__(self, name: str) -> core.SignalInstance:
        attr = getattr(self.signals, name, None)
        if isinstance(attr, core.SignalInstance):
            return getattr(self.signals, name)
        msg = f"{type(self).__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)

    @core.Slot()
    def run(self):
        """Initialise the runner function with passed args, kwargs."""
        try:
            if inspect.isgeneratorfunction(self.fn):
                for result in self.fn(*self.args, **self.keyword_args):
                    self.signals.result.emit(result)
            else:
                result = self.fn(*self.args, **self.keyword_args)
                self.signals.result.emit(result)
            self.signals.finished.emit()
        except Exception as e:
            name = getattr(self.fn, "__name__", self.fn)
            logger.exception("Error occurred in function %r", name)
            self.signals.error.emit(e)


class _JobSignals(core.Object):
    ended = core.Signal(object)


class _Job(core.Runnable):
    """One start of a worker: reports its end, whatever the worker itself reports."""

    def __init__(self, worker: Worker, signals: _JobSignals):
        super().__init__()
        self.setAutoDelete(False)  # the pool keeps it until its end is reported
        self.worker = worker
        self.signals = signals

    def run(self):
        try:
            self.worker.run()
        finally:
            self.signals.ended.emit(self)


def run_async(
    result_fn: Callable | None = None,
    finished_fn: Callable | None = None,
    progress_fn: Callable | None = None,
    error_fn: Callable | None = None,
):
    def inner(func: Callable) -> Callable:
        @functools.wraps(func)
        def async_func(*args, **kwargs):
            pool = ThreadPool.instance()
            pool.start_worker(
                func,
                args,
                kwargs,
                result_fn=result_fn,
                finished_fn=finished_fn,
                progress_fn=progress_fn,
                error_fn=error_fn,
            )

        return async_func

    return inner


class ThreadPool(core.ObjectMixin, core.QThreadPool):
    """Manages a collection of QThreads.

    Note: signals only work correctly when exclusively using start_worker method.
    """

    __instance: Self | None = None  # a global instance

    job_num_updated = core.Signal(int)
    error_occured = core.Signal(Exception)
    busy_state_changed = core.Signal(bool)

    def _get_map(self):
        maps = super()._get_map()
        maps |= {"threadPriority": core.thread.PRIORITY}
        return maps

    def __contains__(self, other: core.QThread):
        return self.contains(other)

    def get_thread_priority(self) -> core.thread.PriorityStr:
        return core.thread.PRIORITY.inverse[self.threadPriority()]

    def set_thread_priority(self, priority: core.thread.PriorityStr):
        prio = core.thread.PRIORITY[priority]
        self.setThreadPriority(prio)

    @classmethod
    def instance(cls) -> Self:
        """Return global ThreadPool singleton. (globalInstance always returns Qt type)."""
        if cls.__instance is None:
            cls.__instance = cls()
        return cls.__instance

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._jobs: dict[_Job, None] = {}  # started, end not reported yet
        self._job_signals = _JobSignals()
        self._job_signals.ended.connect(self._on_job_ended)
        self._known_workers: weakref.WeakSet[Worker] = weakref.WeakSet()

    def start_worker(
        self,
        fn_or_worker: Callable | Worker,
        args: tuple | None = None,
        kwargs: dict | None = None,
        priority: int = 0,
        result_fn: Callable | None = None,
        finished_fn: Callable | None = None,
        progress_fn: Callable | None = None,
        error_fn: Callable | None = None,
    ):
        if isinstance(fn_or_worker, Callable):
            if args is None:
                args = ()
            if kwargs is None:
                kwargs = {}
            runnable = Worker(fn_or_worker, *args, **kwargs)
        else:
            runnable = fn_or_worker
        runnable.setAutoDelete(False)
        if runnable not in self._known_workers:  # else connected by an earlier start
            self._known_workers.add(runnable)
            runnable.signals.error.connect(self._on_exception)
        if result_fn:
            runnable.signals.result.connect(result_fn)
        if finished_fn:
            runnable.signals.finished.connect(finished_fn)
        if progress_fn:
            runnable.signals.progress.connect(progress_fn)
        if error_fn:
            runnable.signals.error.connect(error_fn)
        job = _Job(runnable, self._job_signals)
        self._jobs[job] = None
        if len(self._jobs) == 1:
            self.busy_state_changed.emit(True)
        self.job_num_updated.emit(len(self._jobs))
        super().start(job, priority)

    def clear(self):
        """Remove the jobs which did not start yet."""
        # the next ones to run last, they may start meanwhile
        for job in reversed(list(self._jobs)):
            if super().tryTake(job):
                self._on_job_ended(job)
        super().clear()

    def tryTake(self, runnable: core.QRunnable) -> bool:
        """Remove a worker which did not start yet, return whether it was removed."""
        for job in list(self._jobs):
            if job.worker is runnable and super().tryTake(job):
                self._on_job_ended(job)
                return True
        return super().tryTake(runnable)

    def _on_job_ended(self, job: _Job):
        # not activeThreadCount(): the job may or may not have left the pool by now
        del self._jobs[job]
        if not self._jobs:
            self.busy_state_changed.emit(False)
        self.job_num_updated.emit(len(self._jobs))

    _on_job_ended._prettyqt_skip_trace = True  # ty: ignore[missing-attribute]

    def _on_exception(self, exception):
        self.error_occured.emit(exception)

    _on_exception._prettyqt_skip_trace = True  # ty: ignore[missing-attribute]


if __name__ == "__main__":
    pool = ThreadPool()
