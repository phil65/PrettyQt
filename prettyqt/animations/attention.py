"""Draw the user's attention to a widget."""

from typing import TYPE_CHECKING, Literal

from prettyqt import constants, core, gui, widgets
from prettyqt.animations.flasheffect import FlashEffect
from prettyqt.custom_widgets.overlayborder import OverlayBorder
from prettyqt.utils import colors


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


AttentionModeStr = Literal["border", "tint"]


class AttentionBorder(OverlayBorder):
    """The overlay of `flash_attention(mode="border")`.

    A border (and a faint fill) over its parent; `strength` (0 to 1) scales its
    opacity.
    """

    def __init__(self, parent: widgets.QWidget, color: gui.QColor, width: int = 3):
        super().__init__(parent, object_name="attention_border")
        self._border_width = width
        self._border_color = gui.Color(color)
        self._strength = 0.0

    def set_strength(self, strength: float):
        self._strength = strength
        self.update()

    def get_strength(self) -> float:
        return self._strength

    def paintEvent(self, event):
        if self._strength <= 0:
            return
        border = self._border_color.toRgb()
        border.setAlphaF(border.alphaF() * self._strength)
        fill = self._border_color.toRgb()
        fill.setAlphaF(fill.alphaF() * self._strength * 0.12)
        half = self._border_width / 2
        rect = core.QRectF(self.rect()).adjusted(half, half, -half, -half)
        with gui.Painter(self) as painter:
            pen = gui.QPen(border, self._border_width)
            pen.setJoinStyle(constants.PenJoinStyle.MiterJoin)
            painter.setPen(pen)
            painter.setBrush(gui.QBrush(fill))
            painter.drawRect(rect)


def flash_attention(
    widget: widgets.QWidget,
    *,
    color: datatypes.ColorType = None,
    duration: int = 600,
    pulses: int = 1,
    mode: AttentionModeStr = "border",
) -> core.QAbstractAnimation:
    """Flash a widget for a moment to draw the user's attention to it.

    Works with any QWidget, e.g. a dock widget after `widgets.activate_dock()`.

    Modes:

    - "border": a border over the widget fades in and out. It is an overlay
      widget (no QGraphicsEffect, which would render the whole widget off screen
      and replace an effect already set on it) and is removed when the animation
      stops. A new flash replaces a running one.
    - "tint": tints the whole widget with a `FlashEffect` (a QGraphicsEffect: it
      replaces another graphics effect of the widget).

    Args:
        widget: the widget to flash
        color: the color, by default the palette's highlight color
        duration: duration of one pulse in ms
        pulses: number of pulses
        mode: "border" or "tint"

    Returns:
        The running animation. For "border" it deletes itself when it stops.
    """
    if pulses < 1:
        msg = f"pulses must be at least 1, got {pulses}"
        raise ValueError(msg)
    if color is None:
        qcolor = widget.palette().color(gui.QPalette.ColorRole.Highlight)
    else:
        qcolor = colors.get_color(color)
    match mode:
        case "border":
            return _flash_border(widget, qcolor, duration, pulses)
        case "tint":
            effect = widget.graphicsEffect()
            if not isinstance(effect, FlashEffect):
                effect = FlashEffect(duration=duration, color=qcolor, parent=widget)
            return effect.flash(duration=duration, color=qcolor, pulses=pulses)
        case _:
            msg = f"Invalid mode {mode!r}, use 'border' or 'tint'"
            raise ValueError(msg)


def _flash_border(
    widget: widgets.QWidget, color: gui.QColor, duration: int, pulses: int
) -> core.QAbstractAnimation:
    direct = constants.FindChildOption.FindDirectChildrenOnly
    for old in widget.findChildren(AttentionBorder, options=direct):
        old.hide()
        old.deleteLater()
    overlay = AttentionBorder(widget, color)
    animation = core.VariantAnimation(overlay)
    animation.setDuration(duration)
    animation.setLoopCount(pulses)
    animation.setStartValue(0.0)
    animation.setKeyValueAt(0.5, 1.0)
    animation.setEndValue(0.0)
    animation.setEasingCurve(core.QEasingCurve.Type.InOutSine)
    animation.valueChanged.connect(overlay.set_strength)

    def on_state_changed(new_state, _old_state):
        if new_state != core.QAbstractAnimation.State.Stopped:
            return
        try:
            overlay.hide()
            overlay.deleteLater()
        except RuntimeError:  # stopped because the widget is being deleted
            pass

    animation.stateChanged.connect(on_state_changed)
    overlay.show()
    overlay.raise_()
    animation.start()
    return animation


if __name__ == "__main__":
    app = widgets.app()
    window = widgets.MainWindow()
    window.set_widget(widgets.PlainTextEdit())
    dock = widgets.DockWidget(window_title="Params")
    form = widgets.Widget()
    form_layout = widgets.FormLayout(form)
    form_layout.addRow("Name", widgets.LineEdit())
    form_layout.addRow("Count", widgets.SpinBox())
    dock.set_widget(form)
    window.add_dockwidget(dock, "left")
    button = widgets.PushButton("Activate the dock")
    button.clicked.connect(lambda: dock.activate() and flash_attention(dock, pulses=2))
    window.statusBar().addWidget(button)
    window.show()
    app.exec()
