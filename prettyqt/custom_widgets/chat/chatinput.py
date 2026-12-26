"""The input area of a chat: a growing text field and a Send / Stop button."""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from prettyqt import core, iconprovider, widgets
from prettyqt.custom_widgets.chat.chatentries import translated
from prettyqt.custom_widgets.chat.literaltext import tooltip_text
from prettyqt.custom_widgets.chat.markdownrenderer import blend
from prettyqt.qt import QtCore, QtGui, QtWidgets


if TYPE_CHECKING:
    from collections.abc import Iterable

    from prettyqt.custom_widgets.chat.chatentries import Translator

CR = QtGui.QPalette.ColorRole
COMMAND_ROLE = QtCore.Qt.ItemDataRole.UserRole + 1
# Texts of the input (msgids, passed through `translate`).
PLACEHOLDER_TEXT = "Message…"
"""Default placeholder of the text field."""
SEND_TOOLTIP = "Send (Enter); new line: Shift+Enter"
STOP_TOOLTIP = "Stop"
INPUT_MESSAGES: tuple[str, ...] = (PLACEHOLDER_TEXT, SEND_TOOLTIP, STOP_TOOLTIP)
"""The texts of this module passed through `translate`."""


Key = QtCore.Qt.Key
Modifier = QtCore.Qt.KeyboardModifier


class _InputEdit(QtWidgets.QPlainTextEdit):
    """Plain text field which grows with its lines (up to max_lines)."""

    send_requested = core.Signal()

    def __init__(self, parent: QtWidgets.QWidget, max_lines: int = 8):
        super().__init__(parent)
        self.max_lines = max_lines
        self.setTabChangesFocus(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setAutoFillBackground(False)
        if viewport := self.viewport():
            viewport.setAutoFillBackground(False)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        self.document().documentLayout().documentSizeChanged.connect(self._on_size)
        self._height = 0
        self._on_size()

    def _visual_lines(self) -> int:
        lines = 0
        block = self.document().begin()
        while block.isValid():
            layout = block.layout()
            lines += max(layout.lineCount() if layout else 1, 1)
            block = block.next()
        return max(lines, 1)

    def _on_size(self, *_: object):
        lines = min(self._visual_lines(), self.max_lines)
        margins = self.contentsMargins()
        height = (
            lines * self.fontMetrics().lineSpacing()
            + int(2 * self.document().documentMargin())
            + margins.top()
            + margins.bottom()
        )
        if height != self._height:
            self._height = height
            self.setFixedHeight(height)
        policy = (
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if self._visual_lines() > self.max_lines
            else QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.setVerticalScrollBarPolicy(policy)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        completer = getattr(self.parentWidget(), "completer", None)
        popup = completer.popup() if completer is not None else None
        if popup is not None and popup.isVisible():
            keys = (Key.Key_Return, Key.Key_Enter, Key.Key_Tab, Key.Key_Escape)
            if event.key() in keys:
                event.ignore()  # the completer handles it
                return
        if event.key() in (Key.Key_Return, Key.Key_Enter):
            modifiers = event.modifiers()
            if modifiers & Modifier.ShiftModifier:
                self.insertPlainText("\n")
                return
            if not modifiers & (Modifier.ControlModifier | Modifier.AltModifier):
                self.send_requested.emit()
                return
        super().keyPressEvent(event)


class ChatInput(widgets.Frame):
    """A multi-line text field with a Send button which becomes Stop while busy.

    Enter sends, Shift+Enter starts a new line. While busy (an answer streams),
    Enter does not send (the text stays), the button stops the answer.

    ```py
    chat_input = ChatInput(placeholder_text="Ask about the data…")
    chat_input.submitted.connect(on_prompt)
    chat_input.stop_requested.connect(cancel)
    chat_input.set_busy(True)
    ```

    `translate` translates the input's own texts (default placeholder, tooltips);
    `retranslate()` re-applies it.
    """

    submitted = core.Signal(str)
    """(text) the user sent a message (the field is cleared)."""
    stop_requested = core.Signal()
    """The user clicked Stop while busy."""

    def __init__(
        self,
        parent: QtWidgets.QWidget | None = None,
        *,
        placeholder_text: str | None = None,
        max_lines: int = 8,
        translate: Translator | None = None,
        **kwargs: Any,
    ):
        super().__init__(parent, **kwargs)
        self.setObjectName(self.objectName() or "chat_input")
        self._translate = translate
        self._placeholder = placeholder_text
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed
        )
        self._busy = False
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 5, 5)
        layout.setSpacing(4)
        self.edit = _InputEdit(self, max_lines=max_lines)
        self.edit.setObjectName("chat_input_edit")
        self.edit.send_requested.connect(self.submit)
        self.edit.textChanged.connect(self._update_button)
        self.button = QtWidgets.QToolButton(self)
        self.button.setObjectName("chat_input_button")
        self.button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.button.setIconSize(QtCore.QSize(18, 18))
        self.button.setAutoRaise(True)
        self.button.clicked.connect(self._on_button)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.button, 0, QtCore.Qt.AlignmentFlag.AlignBottom)
        self.setFocusProxy(self.edit)
        self.edit.installEventFilter(self)
        self.completer = QtWidgets.QCompleter(self)
        self.completer.setObjectName("chat_input_completer")
        self._commands = QtGui.QStandardItemModel(self)
        self.completer.setModel(self._commands)
        self.completer.setCompletionRole(COMMAND_ROLE)
        self.completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setWidget(self.edit)
        self.completer.activated.connect(self._insert_command)
        self.edit.textChanged.connect(self._update_completion)
        self.retranslate()
        self._update_placeholder_color()

    def _tr(self, text: str) -> str:
        return translated(self._translate, text)

    def get_translate(self) -> Translator | None:
        return self._translate

    def retranslate(self):
        """Re-apply `translate` to the default placeholder and the tooltips."""
        self.set_placeholder_text(self._placeholder)
        self._update_button()

    def set_commands(self, commands: Mapping[str, str] | Iterable[str | tuple[str, str]]):
        """Set the slash commands completed after "/" (name -> description)."""
        pairs: list[tuple[str, str]] = []
        if isinstance(commands, Mapping):
            pairs = [(str(k), str(v)) for k, v in commands.items()]
        else:
            for command in commands:
                pairs.append((command, "") if isinstance(command, str) else command)
        self._commands.clear()
        for command_name, description in pairs:
            name = command_name.removeprefix("/")
            item = QtGui.QStandardItem(f"/{name}   {description}".rstrip())
            item.setData(f"/{name}", COMMAND_ROLE)
            item.setToolTip(tooltip_text(description))
            self._commands.appendRow(item)

    def get_commands(self) -> list[str]:
        model = self._commands
        return [model.item(row).data(COMMAND_ROLE)[1:] for row in range(model.rowCount())]

    def _update_completion(self):
        text = self.get_text()
        popup = self.completer.popup()
        if (
            not text.startswith("/")
            or " " in text
            or "\n" in text
            or not self._commands.rowCount()
        ):
            if popup is not None:
                popup.hide()
            return
        self.completer.setCompletionPrefix(text)
        if self.completer.completionCount() == 0:
            if popup is not None:
                popup.hide()
            return
        rect = self.edit.cursorRect()
        rect.setWidth(max(self.edit.width() - rect.x(), 200))
        self.completer.complete(rect)

    def _insert_command(self, command: object):
        if isinstance(command, QtCore.QModelIndex):  # the other overload
            command = command.data(COMMAND_ROLE)
        self.set_text(f"{command} ")
        self.edit.setFocus()

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() in (QtCore.QEvent.Type.FocusIn, QtCore.QEvent.Type.FocusOut):
            self.update()
        return super().eventFilter(watched, event)

    def paintEvent(self, event: QtGui.QPaintEvent):
        palette = self.palette()
        base = palette.color(CR.Base)
        if self.edit.hasFocus():
            border = palette.color(CR.Highlight)
        else:
            border = blend(base, palette.color(CR.Text), 0.25)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(border, 1))
        painter.setBrush(base if self.isEnabled() else palette.color(CR.Window))
        painter.drawRoundedRect(
            QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8
        )
        painter.end()

    def __repr__(self):
        return f"{type(self).__name__}(busy={self._busy})"

    def set_busy(self, busy: bool):
        """Busy: the button shows Stop, Enter does not send."""
        self._busy = busy
        self._update_button()

    def is_busy(self) -> bool:
        return self._busy

    def set_text(self, text: str):
        self.edit.setPlainText(text)
        self.edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)

    def get_text(self) -> str:
        return self.edit.toPlainText()

    def set_placeholder_text(self, text: str | None):
        """Set the placeholder (None: "Message…", translated)."""
        self._placeholder = text
        if text is None:
            text = self._tr(PLACEHOLDER_TEXT)
        self.edit.setPlaceholderText(text)

    def get_placeholder_text(self) -> str:
        return self.edit.placeholderText()

    def submit(self) -> bool:
        """Send the text (emit submitted, clear the field); False if nothing was sent."""
        text = self.get_text()
        if self._busy or not text.strip() or not self.isEnabled():
            return False
        self.edit.clear()
        self.submitted.emit(text)
        return True

    def _on_button(self):
        if self._busy:
            self.stop_requested.emit()
        else:
            self.submit()

    def _update_button(self):
        if self._busy:
            icon, tip, enabled = "mdi.stop-circle-outline", self._tr(STOP_TOOLTIP), True
        else:
            icon, tip = "mdi.send", self._tr(SEND_TOOLTIP)
            enabled = bool(self.get_text().strip())
        self.button.setIcon(iconprovider.get_icon(icon, as_qicon=True))
        self.button.setToolTip(tip)
        self.button.setEnabled(enabled)

    def _update_placeholder_color(self):
        # some palettes have no readable placeholder colour (e.g. a dark one)
        palette = self.edit.palette()
        base, text = self.palette().color(CR.Base), self.palette().color(CR.Text)
        palette.setColor(CR.PlaceholderText, blend(base, text, 0.5))
        self.edit.setPalette(palette)

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.EnabledChange:
            self._update_button()
        elif event.type() == QtCore.QEvent.Type.PaletteChange:
            self._update_placeholder_color()
        elif event.type() == QtCore.QEvent.Type.LanguageChange:
            self.retranslate()
