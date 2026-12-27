from typing import TYPE_CHECKING
import weakref

from prettyqt import core


if TYPE_CHECKING:
    from prettyqt.qt import QtGui, QtWidgets


class Spin:
    def __init__(
        self, parent_widget: QtWidgets.QWidget, interval: int = 10, step: int = 1
    ):
        self._parent_widget = weakref.ref(parent_widget)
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
