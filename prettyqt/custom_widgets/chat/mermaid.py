"""Mermaid diagrams for the chat widgets (extra `mermaid`: merman + resvg-py).

merman (Rust) lays out the diagram as SVG (~1-30 ms), resvg (Rust) rasterizes it
to PNG (~50-150 ms; QtSvg cannot draw merman's style sheets). Both run on a worker
thread; until the image is ready the renderer shows the source as a code block,
then the messages using it render again (`ready`). Images are cached by source,
theme and scale. A code fence still open (a message streaming) is not rendered.
"""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import functools
import hashlib
import importlib.util
import json
import logging
import threading
from typing import TYPE_CHECKING
import weakref

from prettyqt import core
from prettyqt.qt import QtCore, QtGui


if TYPE_CHECKING:
    from collections.abc import Callable


logger = logging.getLogger(__name__)

SCHEME = "mermaid"
SCALE = 2.0
"""Zoom of the PNG (2: sharp on screens with a device pixel ratio up to 2)."""
LIGHT_THEME = "default"
DARK_THEME = "dark"


@functools.cache
def is_available() -> bool:
    """Whether merman and resvg-py are installed (extra `mermaid`)."""
    return all(importlib.util.find_spec(m) is not None for m in ("merman", "resvg_py"))


def options_json(theme: str) -> str:
    """Options for merman: plain SVG text labels (no HTML in foreignObject)."""
    config = {"theme": theme, "htmlLabels": False, "flowchart": {"htmlLabels": False}}
    return json.dumps({"version": 4, "site_config": config})


_local = threading.local()
"""One merman instance per thread (freed when its thread ends)."""
MAX_IMAGES = 64


def render_png(source: str, theme: str, scale: float = SCALE) -> bytes:
    """Render Mermaid source to PNG bytes (blocking; raises on a diagram error)."""
    import merman
    import resvg_py

    if (renderer := getattr(_local, "merman", None)) is None:
        renderer = _local.merman = merman.Merman()
    svg = renderer.render_svg(source, options_json(theme))
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, zoom=scale))


def _error_text(error: Exception) -> str:
    message = getattr(error, "message", None) or str(error)
    return " ".join(str(message).split())[:300]


class MermaidCache(core.Object):
    """Renders diagrams on a worker thread and keeps the images (by URL)."""

    ready = core.Signal(str)
    """(url) an image (or an error) for url is available."""
    _finished = core.Signal(str, object, str)

    def __init__(self, parent: QtCore.QObject | None = None):
        super().__init__(parent)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mermaid")
        self._images: OrderedDict[str, QtGui.QImage] = OrderedDict()
        self._errors: dict[str, str] = {}
        self._pending: set[str] = set()
        self._listeners: dict[str, list[weakref.WeakMethod]] = {}
        self._closing = False
        app = QtCore.QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)
        self._finished.connect(self._on_finished)
        self.render_count = 0
        """Number of diagrams rendered (tests)."""

    @staticmethod
    def url_for(source: str, theme: str, scale: float = SCALE) -> str:
        digest = hashlib.sha1(
            f"{theme}\0{scale}\0{source}".encode(), usedforsecurity=False
        )
        return f"{SCHEME}:{digest.hexdigest()[:20]}"

    def request(self, source: str, theme: str, scale: float = SCALE) -> str:
        """Return the URL of the diagram, start rendering it if needed."""
        url = self.url_for(source, theme, scale)
        if url in self._images or url in self._errors or url in self._pending:
            return url
        if self._closing:
            return url
        self._pending.add(url)
        self._executor.submit(self._work, url, source, theme, scale)
        return url

    def add_listener(self, url: str, callback: Callable[[str], object]):
        """Call callback (a bound method, held weakly) once url is ready."""
        listeners = self._listeners.setdefault(url, [])
        listeners.append(weakref.WeakMethod(callback))

    def shutdown(self):
        """Stop the worker (pending diagrams are dropped)."""
        self._closing = True
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _work(self, url: str, source: str, theme: str, scale: float):
        if self._closing:
            return
        try:
            png = render_png(source, theme, scale)
        except Exception as error:  # noqa: BLE001  # a diagram error is shown, not raised
            self._finished.emit(url, None, _error_text(error))
        else:
            self._finished.emit(url, png, "")

    def _on_finished(self, url: str, png: bytes | None, error: str):
        self._pending.discard(url)
        self.render_count += 1
        if png is not None:
            self._images[url] = QtGui.QImage.fromData(png)
            while len(self._images) > MAX_IMAGES:
                self._images.popitem(last=False)
        else:
            self._errors[url] = error or "unknown error"
        self.ready.emit(url)
        for ref in self._listeners.pop(url, []):
            if (callback := ref()) is None:
                continue
            try:
                callback(url)
            except RuntimeError:  # its widget was deleted meanwhile
                logger.debug("listener of %s is gone", url)

    def get_image(self, url: str) -> QtGui.QImage | None:
        if (image := self._images.get(url)) is not None:
            self._images.move_to_end(url)
        return image

    def get_error(self, url: str) -> str | None:
        return self._errors.get(url)

    def is_pending(self, url: str) -> bool:
        return url in self._pending

    def wait(self, timeout: float = 10.0) -> bool:
        """Wait until all requested diagrams are done (tests); True if they are."""
        deadline = QtCore.QDeadlineTimer(int(timeout * 1000))
        while self._pending and not deadline.hasExpired():
            QtCore.QCoreApplication.processEvents(
                QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 50
            )
        return not self._pending

    def clear(self):
        self._images.clear()
        self._errors.clear()


_CACHE: list[MermaidCache] = []


def get_cache() -> MermaidCache:
    """The shared cache (created on first use)."""
    if not _CACHE:
        _CACHE.append(MermaidCache())
    return _CACHE[0]


def get_image(url: str) -> QtGui.QImage | None:
    return get_cache().get_image(url) if _CACHE else None


def ends_in_open_fence(text: str) -> bool:
    """Whether text ends inside a fenced code block (it is still streaming)."""
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.lstrip(" ")
        if len(line) - len(stripped) > 3:  # noqa: PLR2004
            continue
        if fence is None:
            for char in "`~":
                if stripped.startswith(char * 3):
                    fence = stripped[: len(stripped) - len(stripped.lstrip(char))]
                    break
        elif stripped.startswith(fence) and not stripped.lstrip(fence[0]).strip():
            fence = None
    return fence is not None
