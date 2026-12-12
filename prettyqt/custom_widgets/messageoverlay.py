"""A message panel (title, detail, buttons, busy spinner) over another widget."""

from collections.abc import Callable, Sequence

from prettyqt import constants, core, gui, widgets
from prettyqt.custom_widgets.infobar import KindStr, blend, kind_color, readable_color
from prettyqt.custom_widgets.overlayborder import BaseOverlayWidget
from prettyqt.custom_widgets.waitingspinner import WaitingSpinner


ButtonSpec = tuple[str, Callable[[], object]] | gui.QAction


class MessagePanel(widgets.Frame):
    """The rounded panel in the middle of a MessageOverlay."""

    def __init__(self, overlay: MessageOverlay):
        super().__init__(parent=overlay, object_name="messageoverlay_panel")
        self._overlay = overlay

    def paintEvent(self, event):
        palette = self.palette()
        window = palette.color(gui.QPalette.ColorRole.Window)
        kind = self._overlay.get_kind()
        if kind == "info":
            border = palette.color(gui.QPalette.ColorRole.Mid)
        else:
            border = blend(window, kind_color(kind, palette), 0.7)
        with gui.Painter(self) as painter:
            painter.use_antialiasing()
            painter.setPen(gui.QPen(border, 1))
            painter.setBrush(gui.QBrush(window))
            painter.drawRoundedRect(
                self.rect().toRectF().adjusted(0.5, 0.5, -0.5, -0.5), 8, 8
            )
        super().paintEvent(event)


class MessageOverlay(BaseOverlayWidget):
    """A see-through layer over a widget with a message panel in its middle.

    The panel shows a title, an optional detail text, optional buttons and an
    optional busy spinner, e.g. "Computing…" while a view has no data yet, or an
    error with a "Retry" button. The overlay follows its parent's size and blocks
    mouse input to it. Colours come from the palette; for kinds other than "info"
    the title and the panel's border take the kind's colour.

    ```py
    overlay = MessageOverlay(table_view)
    overlay.show_message("Computing…", "1 000 000 rows", busy=True)
    overlay.show_message("Failed", str(error), [("Retry", retry)], kind="error")
    overlay.hide_message()
    ```

    <figure markdown>
      ![Image title](../../images/messageoverlay_light.png)
      ![Image title](../../images/messageoverlay_dark.png)
      <figcaption>MessageOverlay: busy (light) and an error (dark)</figcaption>
    </figure>
    """

    def __init__(self, parent: widgets.QWidget, **kwargs):
        super().__init__(parent, **kwargs)
        # unlike other overlays: block the widget below and make the buttons work
        self.setAttribute(constants.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._kind: KindStr = "info"
        self._buttons: list[widgets.QPushButton] = []
        self.panel = MessagePanel(self)
        self.panel.setMinimumWidth(260)
        self.panel.setMaximumWidth(440)
        self.spinner = WaitingSpinner(
            self.panel, center_on_parent=False, disable_parent=False
        )
        self.spinner.set_line_num(12)
        self.spinner.set_line_length(6)
        self.spinner.set_line_width(2)
        self.spinner.set_inner_radius(6)
        self.title_label = widgets.Label(
            parent=self.panel, object_name="messageoverlay_title"
        )
        font = self.title_label.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.title_label.setFont(font)
        self.title_label.setWordWrap(True)
        self.title_label.setAlignment(constants.ALIGN_CENTER)
        self.detail_label = widgets.Label(
            parent=self.panel, object_name="messageoverlay_detail"
        )
        self.detail_label.setWordWrap(True)
        self.detail_label.setAlignment(constants.ALIGN_CENTER)
        self.detail_label.setForegroundRole(gui.QPalette.ColorRole.PlaceholderText)
        self.detail_label.setTextInteractionFlags(
            constants.TextInteractionFlag.TextSelectableByMouse
        )
        self._button_layout = widgets.QHBoxLayout()
        self._button_layout.setSpacing(8)
        self._button_layout.addStretch()
        self._button_layout.addStretch()
        panel_layout = widgets.QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(24, 20, 24, 20)
        panel_layout.setSpacing(8)
        panel_layout.addWidget(self.spinner, 0, constants.ALIGN_H_CENTER)
        panel_layout.addWidget(self.title_label)
        panel_layout.addWidget(self.detail_label)
        panel_layout.addLayout(self._button_layout)
        row = widgets.QHBoxLayout()
        row.addStretch()
        row.addWidget(self.panel)
        row.addStretch()
        layout = widgets.QVBoxLayout(self)
        layout.addStretch()
        layout.addLayout(row)
        layout.addStretch()
        self.hide()

    def show_message(
        self,
        title: str,
        detail: str = "",
        buttons: Sequence[ButtonSpec] = (),
        kind: KindStr = "info",
        busy: bool = False,
    ):
        """Show the overlay with a message.

        Args:
            title: the title (bold)
            detail: a text below the title (hidden if empty)
            buttons: (text, callback) tuples or actions, one button each
            kind: "info", "positive", "warning" or "error"
            busy: show a spinner above the title
        """
        kind_color(kind, self.palette())  # validates
        self._kind = kind
        self.title_label.setText(title)
        self.detail_label.setText(detail)
        self.detail_label.setVisible(bool(detail))
        self._update_title_color()
        self._set_buttons(buttons)
        if busy:
            self.spinner.set_color(
                self.palette().color(gui.QPalette.ColorRole.WindowText)
            )
            self.spinner.start()
        else:
            self.spinner.stop()
        self._do_resize()
        self.show()
        self.raise_()
        self.panel.update()

    def hide_message(self):
        """Hide the overlay (and stop the spinner)."""
        self.spinner.stop()
        self.hide()

    def get_kind(self) -> KindStr:
        return self._kind

    def is_busy(self) -> bool:
        return self.spinner.is_spinning()

    def get_buttons(self) -> list[widgets.QPushButton]:
        """Return the buttons of the current message."""
        return list(self._buttons)

    def get_button(self, text: str) -> widgets.QPushButton | None:
        """Return the button with the given text (None if there is none)."""
        return next((b for b in self._buttons if b.text() == text), None)

    def _set_buttons(self, buttons: Sequence[ButtonSpec]):
        for button in self._buttons:
            self._button_layout.removeWidget(button)
            button.hide()
            button.deleteLater()
        self._buttons = []
        for spec in buttons:
            if isinstance(spec, gui.QAction):
                button = widgets.PushButton(spec.text(), parent=self.panel)
                button.setIcon(spec.icon())
                button.setEnabled(spec.isEnabled())
                button.clicked.connect(spec.trigger)
            else:
                text, callback = spec
                button = widgets.PushButton(text, parent=self.panel)
                button.clicked.connect(lambda _checked=False, fn=callback: fn())
            self._button_layout.insertWidget(self._button_layout.count() - 1, button)
            self._buttons.append(button)

    def _update_title_color(self):
        palette = gui.QPalette(self.palette())
        if self._kind != "info":
            window = palette.color(gui.QPalette.ColorRole.Window)
            color = readable_color(kind_color(self._kind, palette), window)
            palette.setColor(gui.QPalette.ColorRole.WindowText, color)
        self.title_label.setPalette(palette)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == core.QEvent.Type.PaletteChange:
            self._update_title_color()

    def paintEvent(self, event):
        color = gui.QColor(self.palette().color(gui.QPalette.ColorRole.Window))
        color.setAlpha(150)
        with gui.Painter(self) as painter:
            painter.fillRect(self.rect(), color)


if __name__ == "__main__":
    app = widgets.app()
    table = widgets.TableWidget(20, 5)
    overlay = MessageOverlay(table)
    overlay.show_message(
        "Computing…",
        "1 000 000 rows, 12 columns",
        busy=True,
        buttons=[("Cancel", app.quit)],
    )
    table.resize(600, 400)
    table.show()
    app.exec()
