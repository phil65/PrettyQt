from typing import TYPE_CHECKING
import weakref

from prettyqt import core, qt


if TYPE_CHECKING:
    from prettyqt.qt import QtGui, QtWidgets


def _needs_reference(widget: QtWidgets.QWidget) -> bool:
    """Whether the Python wrapper can go although the widget is still there.

    PyQt6 drops the wrapper of a widget which Qt created and owns (like a tool bar's
    buttons) when nobody holds it. For other widgets, a reference would be a leak.
    """
    if qt.API == "pyside6":
        return False
    from PyQt6 import sip

    return not (sip.ispycreated(widget) or sip.ispyowned(widget))  # ty: ignore[invalid-argument-type]


def _is_deleted(widget: QtWidgets.QWidget) -> bool:
    """Whether Qt deleted the widget and only its Python wrapper is left."""
    if qt.API == "pyside6":
        import shiboken6

        return not shiboken6.isValid(widget)
    from PyQt6 import sip

    return sip.isdeleted(widget)  # ty: ignore[invalid-argument-type]


class Spin:
    def __init__(
        self, parent_widget: QtWidgets.QWidget, interval: int = 10, step: int = 1
    ):
        self._parent_widget = weakref.ref(parent_widget)
        self._reference = parent_widget if _needs_reference(parent_widget) else None
        self.interval = interval
        self.step = step
        self.info: weakref.WeakKeyDictionary[
            QtWidgets.QWidget, tuple[core.Timer, int, int]
        ] = weakref.WeakKeyDictionary()

    @property
    def parent_widget(self) -> QtWidgets.QWidget | None:
        widget = self._parent_widget()
        if widget is None or _is_deleted(widget):
            self._reference = None
            return None
        return widget

    def _update(self):
        parent_widget = self.parent_widget
        if parent_widget is None or parent_widget not in self.info:
            return
        timer, angle, step = self.info[parent_widget]

        if angle >= 360:  # noqa: PLR2004
            angle = 0

        angle += step
        self.info[parent_widget] = timer, angle, step
        parent_widget.update()

    def setup(self, painter: QtGui.QPainter, rect: core.QRect):
        parent_widget = self.parent_widget
        if parent_widget is None:
            return
        if parent_widget not in self.info:
            timer = core.Timer(parent_widget, timeout=self._update)
            self.info[parent_widget] = timer, 0, self.step
            timer.start(self.interval)
        else:
            timer, angle, self.step = self.info[parent_widget]
            x_offset = rect.width() * 0.5
            y_offset = rect.height() * 0.5
            painter.translate(x_offset, y_offset)
            painter.rotate(angle)
            painter.translate(-x_offset, -y_offset)


class Pulse(Spin):
    def __init__(self, parent_widget: QtWidgets.QWidget):
        super().__init__(parent_widget, interval=300, step=45)
