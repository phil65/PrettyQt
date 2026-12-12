from typing import TYPE_CHECKING

from prettyqt import core, widgets
from prettyqt.qt import QtGui


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


class FlashEffect(widgets.GraphicsColorizeEffect):
    """A colorize effect which tints its widget for a moment.

    The effect can flash any number of times. It is disabled (not removed) between
    flashes: removing a graphics effect from a widget makes Qt delete it. `flash()`
    installs the effect on its parent widget if it is not installed yet (replacing
    another graphics effect of that widget).
    """

    def __init__(
        self, duration: int = 1000, color: datatypes.ColorType = "green", **kwargs
    ):
        super().__init__(**kwargs)
        self._duration = duration
        self._color = color
        self.setEnabled(False)
        self._flash_animation = core.PropertyAnimation(self, b"color")
        self._flash_animation.setDuration(duration)
        self._flash_animation.setStartValue(QtGui.QColor(0, 0, 0, 0))
        self._flash_animation.setKeyValueAt(0.1, QtGui.QColor(color))
        self._flash_animation.setEndValue(QtGui.QColor(0, 0, 0, 0))
        self._flash_animation.setLoopCount(1)
        # disable when done: a colorize effect left enabled shows the widget in
        # black and white
        self._flash_animation.finished.connect(lambda: self.setEnabled(False))

    def get_animation(self) -> core.PropertyAnimation:
        """Return the animation of the flash."""
        return self._flash_animation

    def flash(
        self,
        duration: int | None = None,
        color: datatypes.ColorType | None = None,
        pulses: int = 1,
    ) -> core.PropertyAnimation:
        """Tint the widget for a moment.

        Args:
            duration: duration of one flash in ms (default: the configured one)
            color: color of the flash (default: the configured one)
            pulses: number of flashes

        Returns:
            The running animation.
        """
        widget = self.parent()
        if isinstance(widget, widgets.QWidget) and widget.graphicsEffect() is not self:
            widget.setGraphicsEffect(self)
        qcolor = QtGui.QColor(self._color if color is None else color)
        self._flash_animation.stop()
        self._flash_animation.setDuration(
            self._duration if duration is None else duration
        )
        self._flash_animation.setKeyValueAt(0.1, qcolor)
        self._flash_animation.setLoopCount(pulses)
        self.setEnabled(True)
        self._flash_animation.start()
        return self._flash_animation


if __name__ == "__main__":
    app = widgets.app()
    btn = widgets.PushButton("Flash")
    effect = FlashEffect(parent=btn)
    btn.clicked.connect(lambda: effect.flash())
    btn.show()
    app.exec()
