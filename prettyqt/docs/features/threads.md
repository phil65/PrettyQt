## Garbage collection and worker threads

Python's cyclic garbage collector runs on whichever thread allocates the object that
pushes the young generation over its threshold. In an app with worker threads (an
executor, an asyncio loop thread, a server thread), that is often not the GUI thread.
The collector then frees every unreachable reference cycle on the worker, including
cycles holding Qt objects: a closed window or a widget with a timer gets deleted off
the GUI thread, which Qt does not allow. PySide6 apps typically segfault; PyQt6 apps
destroy the objects on the wrong thread.

`prettyqt.utils.guithreadgc` moves the automatic collection to the GUI thread: it turns
off CPython's automatic collection and runs it from a timer on the GUI thread instead,
generation by generation, with the thresholds of `gc.get_threshold()`.

```py
from prettyqt import widgets
from prettyqt.utils import guithreadgc

app = widgets.app()
guithreadgc.enable()  # after the application exists, on its thread
window = widgets.MainWindow()
window.show()
app.exec()  # aboutToQuit collects once more and restores automatic gc
```

- `enable(interval=100)` raises `RuntimeError` without a `QCoreApplication` or off its
  thread (no event loop would run the timer). Calling it again only changes the
  interval.
- `disable()` collects once on the GUI thread and restores automatic collection (if it
  was on before `enable()`). Quitting or destroying the application does the same.
- `is_enabled()` tells whether the helper is active.
- Only cyclic garbage moves: objects freed by reference counting still die on the
  thread that drops the last reference, and an explicit `gc.collect()` still collects
  on the calling thread. Keep Qt objects out of worker threads all the same.
- Collections need a running event loop (modal dialogs and menus run nested loops on
  the GUI thread, so they count). While the GUI thread is busy, garbage waits.
- Full collections take at most about a tenth of the GUI thread's time; `gc.freeze()`
  works as before.
- Free-threaded Python (3.14t, 3.15t): every collection is a full, stop-the-world one on
  the calling thread. The helper triggers like CPython there (young count above the
  threshold and above a quarter of the objects alive after the last collection), on the
  GUI thread.
