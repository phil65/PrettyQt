"""A bar showing a message with optional buttons (like KMessageWidget / GtkInfoBar)."""

from typing import TYPE_CHECKING, Literal

from prettyqt import constants, core, gui, iconprovider, widgets


if TYPE_CHECKING:
    from collections.abc import Callable

    from prettyqt.utils import datatypes


KindStr = Literal["info", "positive", "warning", "error"]

# Breeze colours; "info" uses the palette's highlight colour.
KIND_COLORS: dict[KindStr, tuple[int, int, int] | None] = {
    "info": None,
    "positive": (39, 174, 96),
    "warning": (246, 116, 0),
    "error": (218, 68, 83),
}

KIND_ICONS: dict[KindStr, str] = {
    "info": "mdi.information-outline",
    "positive": "mdi.check-circle-outline",
    "warning": "mdi.alert-outline",
    "error": "mdi.alert-circle-outline",
}

QWIDGETSIZE_MAX = 16777215


def kind_color(kind: KindStr, palette: gui.QPalette) -> gui.QColor:
    """Return the base colour of a message kind ("info": the palette's highlight)."""
    if kind not in KIND_COLORS:
        msg = f"Invalid kind {kind!r}, use one of {list(KIND_COLORS)}"
        raise ValueError(msg)
    if (rgb := KIND_COLORS[kind]) is None:
        return palette.color(gui.QPalette.ColorRole.Highlight)
    return gui.QColor(*rgb)


def blend(base: gui.QColor, color: gui.QColor, amount: float) -> gui.QColor:
    """Mix color into base (amount 0: base, 1: color)."""
    return gui.QColor.fromRgbF(
        base.redF() + (color.redF() - base.redF()) * amount,
        base.greenF() + (color.greenF() - base.greenF()) * amount,
        base.blueF() + (color.blueF() - base.blueF()) * amount,
    )


def readable_color(color: gui.QColor, background: gui.QColor) -> gui.QColor:
    """Return color made lighter on a dark background, darker on a light one."""
    if background.lightness() < 128:  # noqa: PLR2004
        return color.lighter(135)
    return color.darker(120)


class _ActionButton(widgets.PushButton):
    """A button which follows an action (text, icon, tooltip, enabled state)."""

    def __init__(self, action: gui.QAction, parent: widgets.QWidget):
        super().__init__(parent)
        self._action: gui.QAction = action
        action.changed.connect(self._sync)
        self.clicked.connect(action.trigger)
        self._sync()

    def _sync(self):
        action = self._action
        self.setText(action.text())
        self.setIcon(action.icon())
        self.setToolTip(action.toolTip())
        self.setEnabled(action.isEnabled())
        self.setVisible(action.isVisible())


class InfoBar(widgets.Frame):
    """A bar with a message, an optional icon, buttons and a close button.

    Like KDE's KMessageWidget or GTK's GtkInfoBar: put it above (or below) the
    content it is about, e.g. "Preview, not applied" with Apply / Discard buttons.
    The kind (info / positive / warning / error) sets its colours, which are
    derived from the palette, so the bar is readable in light and dark themes.
    The bar also has a dynamic property "kind" for style sheets.

    ```py
    bar = InfoBar("Preview, not applied", kind="warning", icon=True)
    bar.add_action("Apply", apply)
    bar.add_action("Discard", discard)
    layout.insertWidget(0, bar)
    bar.animated_show()
    ```

    <figure markdown>
      ![Image title](../../images/infobar_light.png)
      ![Image title](../../images/infobar_dark.png)
      <figcaption>InfoBar kinds in a light and a dark palette</figcaption>
    </figure>
    """

    closed = core.Signal()
    """The user closed the bar with its close button (the bar hides itself)."""
    link_activated = core.Signal(str)
    """A link in the text was clicked."""

    def __init__(
        self,
        text: str = "",
        kind: KindStr = "info",
        *,
        icon: datatypes.IconType | bool = False,
        closable: bool = False,
        parent: widgets.QWidget | None = None,
        **kwargs,
    ):
        """Create an info bar.

        Args:
            text: the message (plain or rich text)
            kind: "info", "positive", "warning" or "error"
            icon: an icon, True for the icon of the kind, False / None for no icon
            closable: show a close button
            parent: the parent widget
            kwargs: passed on to the Frame
        """
        super().__init__(parent=parent, **kwargs)
        self._kind: KindStr = "info"
        self._icon: datatypes.IconType | bool = False
        self._buttons: list[widgets.QPushButton] = []
        self._animation: core.VariantAnimation | None = None
        self.setSizePolicy(
            widgets.QSizePolicy.Policy.Preferred, widgets.QSizePolicy.Policy.Maximum
        )
        self._icon_label = widgets.Label(parent=self, object_name="infobar_icon")
        self._icon_label.setAlignment(constants.ALIGN_CENTER)
        self._icon_label.hide()
        self._text_label = widgets.Label(parent=self, object_name="infobar_text")
        self._text_label.setWordWrap(True)
        self._text_label.setTextInteractionFlags(
            constants.TextInteractionFlag.TextSelectableByMouse
            | constants.TextInteractionFlag.LinksAccessibleByMouse
        )
        self._text_label.linkActivated.connect(self.link_activated)
        self._close_button = widgets.ToolButton(parent=self, object_name="infobar_close")
        self._close_button.setAutoRaise(True)
        self._close_button.setToolTip("Close")
        self._close_button.clicked.connect(self._on_close_clicked)
        self._button_layout = widgets.QHBoxLayout()
        self._button_layout.setSpacing(6)
        layout = widgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 6)
        layout.setSpacing(8)
        layout.addWidget(self._icon_label, 0, constants.ALIGN_V_CENTER)
        layout.addWidget(self._text_label, 1)
        layout.addLayout(self._button_layout)
        layout.addWidget(self._close_button, 0, constants.ALIGN_V_CENTER)
        self.set_text(text)
        self.set_kind(kind)
        self.set_icon(icon)
        self.set_closable(closable)

    # --- text, kind, icon -------------------------------------------------

    def set_text(self, text: str):
        """Set the message (plain or rich text)."""
        self._text_label.setText(text)

    def get_text(self) -> str:
        return self._text_label.text()

    def set_kind(self, kind: KindStr):
        """Set the kind: "info", "positive", "warning" or "error"."""
        kind_color(kind, self.palette())  # validates
        self._kind = kind
        self.setProperty("kind", kind)
        self._update_icon()
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def get_kind(self) -> KindStr:
        return self._kind

    def set_icon(self, icon: datatypes.IconType | bool):
        """Set the icon: an icon, True for the icon of the kind, False / None for none."""
        self._icon = icon
        self._update_icon()

    def set_closable(self, closable: bool):
        """Show or hide the close button."""
        self._close_button.setVisible(closable)

    def is_closable(self) -> bool:
        return not self._close_button.isHidden()

    def get_color(self) -> gui.QColor:
        """Return the base colour of the bar's kind."""
        return kind_color(self._kind, self.palette())

    def _update_icon(self):
        if not hasattr(self, "_icon_label"):
            return
        palette = self.palette()
        text_color = palette.color(gui.QPalette.ColorRole.WindowText)
        self._close_button.setIcon(
            iconprovider.get_icon("mdi.close", color=text_color.name(), as_qicon=True)
        )
        icon = self._icon
        if icon is False or icon is None:
            self._icon_label.hide()
            return
        if icon is True:
            color = readable_color(self.get_color(), self._background_color())
            qicon = iconprovider.get_icon(
                KIND_ICONS[self._kind], color=color.name(), as_qicon=True
            )
        else:
            qicon = iconprovider.get_icon(icon, as_qicon=True)
        size = self.style().pixelMetric(widgets.QStyle.PixelMetric.PM_SmallIconSize)
        size = max(size, 16)
        self._icon_label.setPixmap(qicon.pixmap(size, size))
        self._icon_label.setFixedSize(size, size)
        self._icon_label.show()

    def _background_color(self) -> gui.QColor:
        window = self.palette().color(gui.QPalette.ColorRole.Window)
        return blend(window, self.get_color(), 0.2)

    # --- actions ----------------------------------------------------------

    def add_action(
        self,
        text_or_action: str | gui.QAction,
        callback: Callable[[], object] | None = None,
    ) -> widgets.QPushButton:
        """Add a button.

        Args:
            text_or_action: the text of the button, or an action which the button
                            follows (text, icon, enabled state) and triggers
            callback: called without arguments when the button is clicked

        Returns:
            The button.
        """
        if isinstance(text_or_action, gui.QAction):
            button: widgets.QPushButton = _ActionButton(text_or_action, self)
        else:
            button = widgets.PushButton(text_or_action, parent=self)
        if callback is not None:
            button.clicked.connect(lambda _checked=False: callback())
        self._button_layout.addWidget(button, 0, constants.ALIGN_V_CENTER)
        self._buttons.append(button)
        return button

    def get_buttons(self) -> list[widgets.QPushButton]:
        """Return the buttons added with `add_action()`."""
        return list(self._buttons)

    def clear_actions(self):
        """Remove all buttons added with `add_action()`."""
        for button in self._buttons:
            self._button_layout.removeWidget(button)
            button.hide()
            button.deleteLater()
        self._buttons = []

    # --- showing and hiding -----------------------------------------------

    def animated_show(self, duration: int = 150) -> core.QAbstractAnimation | None:
        """Show the bar, growing it from zero height.

        Returns:
            The animation, None if the bar is already shown.
        """
        if self.isVisible() and self._animation is None:
            return None
        self._stop_animation()
        start = self.height() if self.isVisible() else 0
        self.setMaximumHeight(start)
        self.show()
        layout = self.layout()
        assert layout is not None
        width = self.width() if self.isVisible() and self.width() > 0 else None
        if width is not None and layout.hasHeightForWidth():
            end = layout.totalHeightForWidth(width)
        else:
            end = self.sizeHint().height()
        return self._animate(start, end, duration, hide=False)

    def animated_hide(self, duration: int = 150) -> core.QAbstractAnimation | None:
        """Hide the bar, shrinking it to zero height.

        Returns:
            The animation, None if the bar is already hidden.
        """
        if self.isHidden():
            return None
        self._stop_animation()
        return self._animate(self.height(), 0, duration, hide=True)

    def _animate(
        self, start: int, end: int, duration: int, *, hide: bool
    ) -> core.QAbstractAnimation:
        animation = core.VariantAnimation(self)
        animation.setDuration(duration)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(core.QEasingCurve.Type.InOutQuad)
        animation.valueChanged.connect(lambda value: self.setMaximumHeight(int(value)))

        def done():
            if hide:
                self.hide()
            self.setMaximumHeight(QWIDGETSIZE_MAX)
            if self._animation is animation:
                self._animation = None
            animation.deleteLater()

        animation.finished.connect(done)
        self._animation = animation
        animation.start()
        return animation

    def _stop_animation(self):
        if self._animation is not None:
            animation, self._animation = self._animation, None
            animation.stop()
            animation.deleteLater()
            self.setMaximumHeight(QWIDGETSIZE_MAX)

    def _on_close_clicked(self):
        self.animated_hide()
        self.closed.emit()

    # --- painting ---------------------------------------------------------

    def changeEvent(self, event: core.QEvent):
        super().changeEvent(event)
        if event.type() == core.QEvent.Type.PaletteChange:
            self._update_icon()
            self.update()

    def paintEvent(self, event):
        color = self.get_color()
        background = self._background_color()
        border = blend(background, color, 0.6)
        with gui.Painter(self) as painter:
            painter.use_antialiasing()
            painter.setPen(gui.QPen(border, 1))
            painter.setBrush(gui.QBrush(background))
            rect = core.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.drawRoundedRect(rect, 4, 4)
        super().paintEvent(event)


if __name__ == "__main__":
    app = widgets.app()
    container = widgets.Widget()
    layout = container.set_layout("vertical")
    for kind in KIND_COLORS:
        bar = InfoBar(f"This is an {kind} message.", kind=kind, icon=True, closable=True)
        bar.add_action("Apply", lambda: print("apply"))
        bar.add_action("Discard")
        layout.add(bar)
    layout.addStretch()
    container.resize(600, 300)
    container.show()
    app.exec()
