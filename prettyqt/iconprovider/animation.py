from typing import TYPE_CHECKING
import weakref

from prettyqt import core, qt


if TYPE_CHECKING:
    from prettyqt.qt import QtGui, QtWidgets


def _wrapper_is_kept(widget: QtWidgets.QWidget) -> bool:
    """Whether the binding keeps the Python wrapper alive as long as the widget."""
    if qt.API == "pyside6":  # does so for widgets created by Qt, too
        return True
    from PyQt6 import sip

    return sip.ispycreated(widget)  # ty: ignore[invalid-argument-type]


class Spin:
    def __init__(
        self, parent_widget: QtWidgets.QWidget, interval: int = 10, step: int = 1
    ):
        self._parent_widget = weakref.ref(parent_widget)
        # PyQt6 drops the wrapper of a widget which Qt created (like a tool bar's buttons)
        # when nobody holds it. For other widgets, a reference here would be a leak.
        self._qt_created_widget = (
            None if _wrapper_is_kept(parent_widget) else parent_widget
        )
        self.interval = interval
        self.step = step
        self.info: weakref.WeakKeyDictionary[
            QtWidgets.QWidget, tuple[core.Timer, int, int]
        ] = weakref.WeakKeyDictionary()

    @property
    def parent_widget(self) -> QtWidgets.QWidget | None:
        return self._parent_widget()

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
