"""Cards of a chat view: tool calls, plans, permission requests and generic cards."""

import dataclasses
import html
from typing import TYPE_CHECKING, Any, Literal

from prettyqt import core, iconprovider
from prettyqt.custom_widgets.chat.chatentries import (
    CR,
    SP,
    TIF,
    ChatEntry,
    ElidingLabel,
    MessageBrowser,
    small_font,
)
from prettyqt.custom_widgets.chat.markdownrenderer import blend
from prettyqt.qt import QtCore, QtGui, QtWidgets


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from prettyqt.custom_widgets.chat.markdownrenderer import MarkdownRenderer


ToolStatusStr = Literal["pending", "running", "paused", "done", "failed", "cancelled"]
"""Status of a tool call (ACP's "in_progress" / "completed" are accepted, too)."""
PlanStatusStr = Literal["pending", "in_progress", "completed", "cancelled"]
PlanPriorityStr = Literal["high", "medium", "low"]
PermissionKindStr = Literal["allow_once", "allow_always", "reject_once", "reject_always"]

TOOL_STATUSES: tuple[ToolStatusStr, ...] = (
    "pending",
    "running",
    "paused",
    "done",
    "failed",
    "cancelled",
)
STATUS_ALIASES: dict[str, ToolStatusStr] = {
    "in_progress": "running",
    "completed": "done",
    "error": "failed",
}
"""Other names of statuses (ACP's tool call and plan statuses)."""
POSITIVE = QtGui.QColor(39, 174, 96)
NEGATIVE = QtGui.QColor(218, 68, 83)
STATUS_ICONS: dict[str, str] = {
    "pending": "mdi.clock-outline",
    "paused": "mdi.pause-circle-outline",
    "done": "mdi.check-circle-outline",
    "failed": "mdi.alert-circle-outline",
    "cancelled": "mdi.cancel",
}
STATUS_TEXTS: dict[str, str] = {
    "pending": "Pending",
    "running": "Running",
    "paused": "Paused",
    "done": "Done",
    "failed": "Failed",
    "cancelled": "Cancelled",
}
TOOL_KIND_ICONS: dict[str, str] = {
    "read": "mdi.file-eye-outline",
    "edit": "mdi.file-edit-outline",
    "delete": "mdi.delete-outline",
    "move": "mdi.file-move-outline",
    "search": "mdi.magnify",
    "execute": "mdi.console",
    "think": "mdi.head-lightbulb-outline",
    "fetch": "mdi.web",
    "switch_mode": "mdi.swap-horizontal",
    "other": "mdi.tools",
}
"""Icons of tool kinds (ACP's ToolKind values)."""
PERMISSION_ICONS: dict[str, str] = {
    "allow_once": "mdi.check",
    "allow_always": "mdi.check-all",
    "reject_once": "mdi.close",
    "reject_always": "mdi.cancel",
}


def normalize_status(status: str) -> str:
    """Map a status alias to a `ToolStatusStr` (unknown statuses are kept)."""
    return STATUS_ALIASES.get(status, status)


def muted_color(widget: QtWidgets.QWidget, amount: float = 0.6) -> QtGui.QColor:
    palette = widget.palette()
    return blend(palette.color(CR.Base), palette.color(CR.Text), amount)


def set_text_role_color(widget: QtWidgets.QWidget, color: QtGui.QColor):
    palette = widget.palette()
    palette.setColor(CR.WindowText, color)
    palette.setColor(CR.Text, color)
    palette.setColor(CR.ButtonText, color)
    widget.setPalette(palette)


class StatusIcon(QtWidgets.QWidget):
    """A status: a spinning arc while running, else an icon in the status colour."""

    def __init__(self, parent: QtWidgets.QWidget | None = None, size: int = 16):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._status = "running"
        self._angle = 0
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._rotate)

    def set_status(self, status: str):
        self._status = normalize_status(status)
        if self._status == "running" and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def get_status(self) -> str:
        return self._status

    def color(self) -> QtGui.QColor:
        match self._status:
            case "done":
                return POSITIVE
            case "failed":
                return NEGATIVE
            case "running":
                return self.palette().color(CR.Highlight)
        return muted_color(self, 0.55)

    def _rotate(self):
        self._angle = (self._angle + 30) % 360
        self.update()

    def showEvent(self, event: QtGui.QShowEvent):
        super().showEvent(event)
        if self._status == "running":
            self._timer.start()

    def hideEvent(self, event: QtGui.QHideEvent):
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, event: QtGui.QPaintEvent):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        color = self.color()
        if self._status == "running":
            pen = QtGui.QPen(color, 2)
            pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            rect = QtCore.QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
            painter.drawArc(rect, -self._angle * 16, 270 * 16)
        else:
            name = STATUS_ICONS.get(self._status, "mdi.circle-small")
            icon = iconprovider.get_icon(name, color=color.name())
            icon.paint(painter, self.rect())
        painter.end()


class CodeText(QtWidgets.QPlainTextEdit):
    """Read-only monospace text, as high as its lines (up to max_lines), no wrapping.

    With `set_diff`, lines starting with "+" / "-" get a green / red background.
    """

    def __init__(self, parent: QtWidgets.QWidget | None = None, max_lines: int = 12):
        super().__init__(parent)
        self.max_lines = max_lines
        self.setReadOnly(True)
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        if self.font().pointSizeF() > 0:
            font.setPointSizeF(max(self.font().pointSizeF() * 0.92, 6))
        self.setFont(font)
        self.setSizePolicy(SP.Preferred, SP.Fixed)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._diff = False

    def set_content(self, text: str):
        self._diff = False
        self.setPlainText(text)
        self.updateGeometry()

    def append_content(self, text: str):
        cursor = QtGui.QTextCursor(self.document())
        cursor.movePosition(QtGui.QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self.updateGeometry()

    def set_diff(self, text: str):
        """Show a unified diff: added lines green, removed lines red."""
        self.set_content(text)
        self._diff = True
        self._color_diff()

    def _color_diff(self):
        base = self.palette().color(CR.Base)
        added = QtGui.QTextBlockFormat()
        added.setBackground(blend(base, POSITIVE, 0.22))
        removed = QtGui.QTextBlockFormat()
        removed.setBackground(blend(base, NEGATIVE, 0.22))
        hunk = QtGui.QTextCharFormat()
        hunk.setForeground(muted_color(self))
        block = self.document().begin()
        while block.isValid():
            text = block.text()
            cursor = QtGui.QTextCursor(block)
            if text.startswith("+") and not text.startswith("+++"):
                cursor.setBlockFormat(added)
            elif text.startswith("-") and not text.startswith("---"):
                cursor.setBlockFormat(removed)
            elif text.startswith(("@@", "diff ", "index ", "+++", "---")):
                cursor.select(QtGui.QTextCursor.SelectionType.BlockUnderCursor)
                cursor.mergeCharFormat(hunk)
            block = block.next()

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange and self._diff:
            self._color_diff()

    def wheelEvent(self, event: QtGui.QWheelEvent):
        bar = self.verticalScrollBar()
        if bar is not None and bar.maximum() > 0:
            super().wheelEvent(event)
        else:
            event.ignore()

    def sizeHint(self) -> QtCore.QSize:
        lines = min(max(self.document().blockCount(), 1), self.max_lines)
        height = lines * self.fontMetrics().lineSpacing()
        margins = self.contentsMargins()
        height += (
            int(2 * self.document().documentMargin()) + margins.top() + margins.bottom()
        )
        longest = max((len(t) for t in self.toPlainText().splitlines()), default=0)
        if longest * self.fontMetrics().horizontalAdvance("m") > self.viewport().width():
            style = self.style()
            height += style.pixelMetric(QtWidgets.QStyle.PixelMetric.PM_ScrollBarExtent)
        return QtCore.QSize(200, height + 4)

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(40, self.sizeHint().height())

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.updateGeometry()  # the horizontal scroll bar may come or go


def _location_url(path: str, line: int | None) -> str:
    url = QtCore.QUrl.fromLocalFile(path).toString() if path.startswith("/") else path
    return f"{url}#L{line}" if line else url


def _location_text(path: str, line: int | None) -> str:
    name = path.rstrip("/").rsplit("/", 1)[-1] or path
    return f"{name}:{line}" if line else name


type LocationSpec = str | tuple[str, int | None]
"""A file path, or (path, line)."""


class ToolCallCard(ChatEntry):
    """A tool call: kind icon, title, status; opened: input, output and diff.

    Statuses follow ACP's tool calls ("in_progress" means "running", "completed"
    means "done"); unknown statuses are shown as text. File locations are links
    below the title (`file:///path#L<line>`, emitted through the view's
    `link_activated`).
    """

    toggled = core.Signal(bool)
    link_activated = core.Signal(str)

    def __init__(
        self,
        entry_id: str,
        title: str,
        *,
        kind: str | None = None,
        status: str = "running",
        input: str = "",  # noqa: A002
        output: str = "",
        locations: Iterable[LocationSpec] = (),
        expanded: bool = False,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(entry_id, parent)
        self.setObjectName("chat_tool_call")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 8, 3)
        layout.setSpacing(1)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.toggle = QtWidgets.QToolButton(self)
        self.toggle.setObjectName("chat_tool_call_toggle")
        self.toggle.setAutoRaise(True)
        self.toggle.setCheckable(True)
        self.toggle.setArrowType(QtCore.Qt.ArrowType.RightArrow)
        self.toggle.setToolTip("Show input and output")
        self.status_icon = StatusIcon(self)
        self.kind_icon = QtWidgets.QLabel(self)
        self.kind_icon.setObjectName("chat_tool_call_kind")
        self.title_label = ElidingLabel(title, self)
        self.title_label.setObjectName("chat_tool_call_title")
        self.status_label = QtWidgets.QLabel(self)
        self.status_label.setObjectName("chat_tool_call_status")
        self.status_label.setFont(small_font(self.font()))
        row.addWidget(self.toggle)
        row.addWidget(self.status_icon)
        row.addWidget(self.kind_icon)
        row.addWidget(self.title_label, 1)
        row.addWidget(self.status_label)
        layout.addLayout(row)
        self.locations_label = QtWidgets.QLabel(self)
        self.locations_label.setObjectName("chat_tool_call_locations")
        self.locations_label.setWordWrap(True)
        self.locations_label.setFont(small_font(self.font()))
        self.locations_label.setTextInteractionFlags(TIF.LinksAccessibleByMouse)
        self.locations_label.setContentsMargins(42, 0, 0, 2)
        self.locations_label.linkActivated.connect(self.link_activated)
        self.locations_label.setVisible(False)
        layout.addWidget(self.locations_label)
        self.body = QtWidgets.QWidget(self)
        self.body.setObjectName("chat_tool_call_body")
        body_layout = QtWidgets.QVBoxLayout(self.body)
        body_layout.setContentsMargins(24, 0, 0, 4)
        body_layout.setSpacing(2)
        self.input_label = QtWidgets.QLabel("Input", self.body)
        self.input_text = CodeText(self.body, max_lines=8)
        self.input_text.setObjectName("chat_tool_call_input")
        self.output_label = QtWidgets.QLabel("Output", self.body)
        self.output_text = CodeText(self.body)
        self.output_text.setObjectName("chat_tool_call_output")
        self.diff_label = QtWidgets.QLabel("Changes", self.body)
        self.diff_text = CodeText(self.body, max_lines=16)
        self.diff_text.setObjectName("chat_tool_call_diff")
        self._section_labels = (self.input_label, self.output_label, self.diff_label)
        for label in self._section_labels:
            label.setFont(small_font(self.font()))
        for widget in (
            self.input_label,
            self.input_text,
            self.output_label,
            self.output_text,
            self.diff_label,
            self.diff_text,
        ):
            body_layout.addWidget(widget)
        self.body.setVisible(False)
        layout.addWidget(self.body)
        self.toggle.toggled.connect(self.set_expanded)
        self._status = "running"
        self._kind: str | None = None
        self._locations: list[tuple[str, int | None]] = []
        self.set_kind(kind)
        self.input_text.set_content(input)
        self.output_text.set_content(output)
        self._update_sections()
        self.set_locations(locations)
        self.set_status(status)
        if expanded:
            self.set_expanded(True)

    def __repr__(self):
        return f"{type(self).__name__}({self.entry_id!r}, {self.get_title()!r})"

    def set_title(self, title: str):
        self.title_label.set_full_text(title)

    def get_title(self) -> str:
        return self.title_label.get_full_text()

    def set_status(self, status: str):
        """Set the status (`ToolStatusStr`, an ACP status, or any other text)."""
        self._status = normalize_status(status)
        self.status_icon.set_status(self._status)
        default = self._status.strip("_").replace("_", " ").capitalize()
        text = STATUS_TEXTS.get(self._status, default)
        self.status_label.setText(text)
        self._update_colors()

    def get_status(self) -> str:
        return self._status

    def set_kind(self, kind: str | None):
        """Set the tool kind (ACP: read, edit, execute, search, fetch, ...): its icon."""
        self._kind = kind
        name = TOOL_KIND_ICONS.get(kind or "")
        if name is None:
            self.kind_icon.setVisible(False)
            return
        icon = iconprovider.get_icon(name, color=muted_color(self, 0.7).name())
        self.kind_icon.setPixmap(icon.pixmap(14, 14))
        self.kind_icon.setToolTip(kind or "")
        self.kind_icon.setVisible(True)

    def get_kind(self) -> str | None:
        return self._kind

    def set_locations(self, locations: Iterable[LocationSpec]):
        """Set the files the call touches: paths or (path, line) pairs."""
        self._locations = [
            (loc, None) if isinstance(loc, str) else (loc[0], loc[1]) for loc in locations
        ]
        links = [
            f'<a href="{html.escape(_location_url(p, line))}">'
            f"{html.escape(_location_text(p, line))}</a>"
            for p, line in self._locations
        ]
        self.locations_label.setText(" · ".join(links))
        self.locations_label.setToolTip("\n".join(p for p, _ in self._locations))
        self.locations_label.setVisible(bool(links))
        self.updateGeometry()

    def get_locations(self) -> list[tuple[str, int | None]]:
        return list(self._locations)

    def set_input(self, text: str):
        self.input_text.set_content(text)
        self._update_sections()

    def get_input(self) -> str:
        return self.input_text.toPlainText()

    def set_output(self, text: str):
        self.output_text.set_content(text)
        self._update_sections()

    def append_output(self, text: str):
        """Append to the output (e.g. streamed terminal output)."""
        self.output_text.append_content(text)
        self._update_sections()

    def get_output(self) -> str:
        return self.output_text.toPlainText()

    def set_diff(self, text: str):
        """Set the changes as a unified diff (shown coloured)."""
        self.diff_text.set_diff(text)
        self._update_sections()

    def get_diff(self) -> str:
        return self.diff_text.toPlainText()

    def _update_sections(self):
        any_section = False
        for label, text in (
            (self.input_label, self.input_text),
            (self.output_label, self.output_text),
            (self.diff_label, self.diff_text),
        ):
            has = bool(text.document().characterCount() > 1)
            label.setVisible(has)
            text.setVisible(has)
            any_section |= has
        self.toggle.setEnabled(any_section)
        self.updateGeometry()

    def set_expanded(self, expanded: bool):
        if self.toggle.isChecked() != expanded:
            self.toggle.setChecked(expanded)  # calls back here
            return
        arrow = (
            QtCore.Qt.ArrowType.DownArrow if expanded else QtCore.Qt.ArrowType.RightArrow
        )
        self.toggle.setArrowType(arrow)
        self.body.setVisible(expanded)
        self.updateGeometry()
        self.toggled.emit(expanded)

    def is_expanded(self) -> bool:
        return self.toggle.isChecked()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        # a click on the header row opens / closes the card
        header_bottom = self.toggle.geometry().bottom() + 3
        if event.position().y() < header_bottom and self.toggle.isEnabled():
            self.set_expanded(not self.is_expanded())
        super().mouseReleaseEvent(event)

    def background_color(self) -> QtGui.QColor | None:
        return blend(self._base(), self._text_color(), 0.03)

    def border_color(self) -> QtGui.QColor | None:
        if self._status == "failed":
            return blend(self._base(), NEGATIVE, 0.6)
        return blend(self._base(), self._text_color(), 0.18)

    def _update_colors(self):
        muted = muted_color(self)
        for label in self._section_labels:
            set_text_role_color(label, muted)
        neutral = self._status not in ("running", "done", "failed")
        set_text_role_color(
            self.status_label, muted if neutral else self.status_icon.color()
        )
        code_bg = blend(self._base(), self._text_color(), 0.06)
        for text in (self.input_text, self.output_text, self.diff_text):
            palette = text.palette()
            palette.setColor(CR.Base, code_bg)
            text.setPalette(palette)
        self.update()

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange:
            self._update_colors()
            self.set_kind(self._kind)

    def to_markdown(self) -> str:
        status = STATUS_TEXTS.get(self._status, self._status)
        parts = [f"*Tool call: {self.get_title()} ({status})*"]
        for text, lang in (
            (self.get_input(), ""),
            (self.get_output(), ""),
            (self.get_diff(), "diff"),
        ):
            if text:
                parts.append(f"```{lang}\n{text}\n```")
        return "\n\n".join(parts)


class ChatCard(ChatEntry):
    """A card with a title, text, optional widgets and action buttons.

    For an agent's proposal, for example:

    ```py
    card = ChatCard("Rename column", "`price` → `unit_price`")
    card.add_action("Apply", apply, primary=True)
    card.add_action("Discard", discard)
    view.add_card(card)
    ...
    card.set_resolved("Applied")  # hides the buttons, shows the note
    ...
    card.reopen()  # the buttons again (e.g. the change was redone)
    ```

    `set_note` shows a note below the text without resolving the card.
    """

    action_triggered = core.Signal(str)
    """(action text) an action button was clicked."""
    link_activated = core.Signal(str)

    def __init__(
        self,
        title: str = "",
        text: str = "",
        *,
        icon: str | QtGui.QIcon | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__("", parent)
        self.setObjectName("chat_card")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.icon_label = QtWidgets.QLabel(self)
        self.icon_label.setVisible(False)
        self.title_label = QtWidgets.QLabel(title, self)
        self.title_label.setObjectName("chat_card_title")
        self.title_label.setWordWrap(True)
        self.title_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.title_label.setVisible(bool(title))
        row.addWidget(self.icon_label, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.title_label, 1)
        layout.addLayout(row)
        self.text_label = QtWidgets.QLabel(self)
        self.text_label.setObjectName("chat_card_text")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(QtCore.Qt.TextFormat.MarkdownText)
        self.text_label.setTextInteractionFlags(TIF.TextBrowserInteraction)
        self.text_label.setOpenExternalLinks(False)
        self.text_label.linkActivated.connect(self.link_activated)
        layout.addWidget(self.text_label)
        self._content_layout = QtWidgets.QVBoxLayout()
        self._content_layout.setSpacing(4)
        layout.addLayout(self._content_layout)
        self._button_row = QtWidgets.QHBoxLayout()
        self._button_row.setSpacing(6)
        self.note_label = QtWidgets.QLabel(self)
        self.note_label.setObjectName("chat_card_note")
        self.note_label.setVisible(False)
        self.note_label.setWordWrap(True)
        self._button_row.addWidget(self.note_label, 1)
        self._button_row.addStretch()
        layout.addLayout(self._button_row)
        self.buttons: list[QtWidgets.QPushButton] = []
        self._resolved = False
        self._button_states: list[tuple[bool, bool]] = []
        self.set_text(text)
        if icon is not None:
            self.set_icon(icon)

    def __repr__(self):
        return f"{type(self).__name__}({self.title_label.text()!r})"

    def set_title(self, title: str):
        self.title_label.setText(title)
        self.title_label.setVisible(bool(title))

    def get_title(self) -> str:
        return self.title_label.text()

    def set_text(self, text: str):
        """Set the text (Markdown)."""
        self.text_label.setText(text)
        self.text_label.setVisible(bool(text))

    def get_text(self) -> str:
        return self.text_label.text()

    def set_icon(self, icon: str | QtGui.QIcon | None):
        if icon is None:
            self.icon_label.setVisible(False)
            return
        qicon = iconprovider.get_icon(icon, as_qicon=True)
        self.icon_label.setPixmap(qicon.pixmap(18, 18))
        self.icon_label.setVisible(True)

    def add_widget(self, widget: QtWidgets.QWidget):
        """Add a widget below the text (e.g. a preview)."""
        self._content_layout.addWidget(widget)

    def add_action(
        self,
        text: str,
        callback: Callable[[], object] | None = None,
        *,
        primary: bool = False,
        icon: str | QtGui.QIcon | None = None,
    ) -> QtWidgets.QPushButton:
        """Add a button (right-aligned, in the order added)."""
        button = QtWidgets.QPushButton(text, self)
        button.setObjectName(f"chat_card_action_{len(self.buttons)}")
        if icon is not None:
            button.setIcon(iconprovider.get_icon(icon, as_qicon=True))
        button.setDefault(primary)
        if callback is not None:
            button.clicked.connect(lambda: callback())
        button.setProperty("chat_action", text)
        button.clicked.connect(self._on_action)  # a bound method: no reference cycle
        self._button_row.addWidget(button)
        self.buttons.append(button)
        return button

    def _on_action(self):
        if (button := self.sender()) is not None:
            self.action_triggered.emit(str(button.property("chat_action")))

    def set_resolved(self, note: str = ""):
        """Hide the action buttons and show note instead (e.g. "Applied").

        Again on a resolved card: only the note changes. `reopen` undoes it.
        """
        if not self._resolved:
            self._button_states = [(b.isEnabled(), b.isHidden()) for b in self.buttons]
            self._resolved = True
        for button in self.buttons:
            button.setEnabled(False)
            button.setVisible(False)
        self.set_note(note)

    def is_resolved(self) -> bool:
        return self._resolved

    def reopen(self, note: str = ""):
        """Un-resolve the card: its action buttons come back, the note is note.

        E.g. a resolved "Undone" card whose change was redone. The buttons get the
        enabled / hidden state they had before `set_resolved`.
        """
        if self._resolved:
            states = self._button_states
            for i, button in enumerate(self.buttons):
                enabled, hidden = states[i] if i < len(states) else (True, False)
                button.setEnabled(enabled)
                button.setHidden(hidden)
            self._resolved = False
            self._button_states = []
        self.set_note(note)

    def set_note(self, note: str):
        """Show a (muted) note in the button row, the card stays open ("": none).

        E.g. why an action cannot run right now. `set_resolved` shows its note here.
        """
        self.note_label.setText(note)
        self.note_label.setVisible(bool(note))
        set_text_role_color(self.note_label, muted_color(self))
        self.updateGeometry()
        self.update()

    def get_note(self) -> str:
        return self.note_label.text()

    def background_color(self) -> QtGui.QColor | None:
        return self._base()

    def border_color(self) -> QtGui.QColor | None:
        if self.is_resolved():
            return blend(self._base(), self._text_color(), 0.2)
        return blend(self._base(), self.palette().color(CR.Highlight), 0.55)

    def to_markdown(self) -> str:
        parts = [f"**{self.get_title()}**"] if self.get_title() else []
        if text := self.get_text():
            parts.append(text)
        if note := self.note_label.text():
            parts.append(f"*{note}*")
        return "\n\n".join(parts)


@dataclasses.dataclass(frozen=True)
class PermissionOption:
    """A choice of a permission request (like ACP's PermissionOption)."""

    option_id: str
    name: str
    kind: str = "allow_once"
    """allow_once, allow_always, reject_once, reject_always (or any other)."""


type PermissionOptionSpec = PermissionOption | tuple[str, str, str] | Mapping[str, Any]


def to_permission_option(spec: PermissionOptionSpec) -> PermissionOption:
    match spec:
        case PermissionOption():
            return spec
        case tuple():
            return PermissionOption(*spec)
        case _:
            return PermissionOption(**spec)


class PermissionCard(ChatCard):
    """The agent asks for permission: one button per option.

    Clicking an option emits `option_selected` with its id and resolves the card
    (it shows the choice); `set_cancelled` resolves it as cancelled. `reopen`
    asks again.
    """

    option_selected = core.Signal(str)
    """(option id) the user chose an option."""
    answered = core.Signal(str, str)
    """(entry id, option id) the same, with the card's id."""

    def __init__(
        self,
        title: str,
        options: Iterable[PermissionOptionSpec],
        *,
        description: str = "",
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(
            title, description, icon="mdi.shield-alert-outline", parent=parent
        )
        self.setObjectName("chat_permission")
        self.options = [to_permission_option(o) for o in options]
        self._selected: str | None = None
        self._cancelled = False
        first_allow = next((o for o in self.options if o.kind.startswith("allow")), None)
        for option in self.options:
            button = self.add_action(
                option.name,
                icon=PERMISSION_ICONS.get(option.kind),
                primary=option is first_allow,
            )
            button.setObjectName(f"chat_permission_{option.option_id}")
            button.setProperty("chat_option", option.option_id)
            button.clicked.connect(self._on_option)

    def _on_option(self):
        if (button := self.sender()) is not None:
            self.select(str(button.property("chat_option")))

    def select(self, option_id: str):
        """Choose an option (as if its button was clicked)."""
        option = next(o for o in self.options if o.option_id == option_id)
        if self.is_resolved():
            return
        self._selected = option_id
        self.set_resolved(f"✓ {option.name}")
        self.option_selected.emit(option_id)
        self.answered.emit(self.entry_id, option_id)

    def set_cancelled(self, note: str = "Cancelled"):
        """Resolve the request without a choice (e.g. the turn was cancelled)."""
        self._cancelled = True
        self.set_resolved(note)

    def reopen(self, note: str = ""):
        """Ask again: no choice, not cancelled, the option buttons are back."""
        self._selected = None
        self._cancelled = False
        super().reopen(note)

    def get_selected(self) -> str | None:
        """The chosen option's id (None: none yet, or cancelled)."""
        return self._selected

    def is_cancelled(self) -> bool:
        return self._cancelled

    def border_color(self) -> QtGui.QColor | None:
        if self.is_resolved():
            return super().border_color()
        return blend(self._base(), QtGui.QColor(246, 116, 0), 0.7)


@dataclasses.dataclass(frozen=True)
class PlanItem:
    """An entry of a plan (like ACP's PlanEntry)."""

    content: str
    status: str = "pending"
    """pending, in_progress, completed, cancelled"""
    priority: str = "medium"
    """high, medium, low"""


type PlanItemSpec = (
    PlanItem | str | tuple[str, str] | tuple[str, str, str] | Mapping[str, Any]
)


def to_plan_item(spec: PlanItemSpec) -> PlanItem:
    match spec:
        case PlanItem():
            return spec
        case str():
            return PlanItem(spec)
        case tuple():
            return PlanItem(*spec)
        case _:
            return PlanItem(**spec)


class PlanCard(ChatEntry):
    """The agent's plan: a checklist with status per item, or Markdown text.

    Updated in place (`set_items` / `set_markdown`): a live card.
    """

    def __init__(
        self,
        entry_id: str,
        items: Iterable[PlanItemSpec] = (),
        *,
        title: str = "Plan",
        markdown: str | None = None,
        renderer: MarkdownRenderer | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(entry_id, parent)
        self.setObjectName("chat_plan")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(3)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        icon = QtWidgets.QLabel(self)
        icon.setPixmap(iconprovider.get_icon("mdi.format-list-checks").pixmap(16, 16))
        self.title_label = QtWidgets.QLabel(title, self)
        self.title_label.setObjectName("chat_plan_title")
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.progress_label = QtWidgets.QLabel(self)
        self.progress_label.setObjectName("chat_plan_progress")
        self.progress_label.setFont(small_font(self.font()))
        row.addWidget(icon)
        row.addWidget(self.title_label, 1)
        row.addWidget(self.progress_label)
        layout.addLayout(row)
        self._items_layout = QtWidgets.QGridLayout()
        self._items_layout.setContentsMargins(2, 0, 0, 0)
        self._items_layout.setHorizontalSpacing(6)
        self._items_layout.setVerticalSpacing(3)
        self._items_layout.setColumnStretch(1, 1)
        layout.addLayout(self._items_layout)
        self.browser = MessageBrowser(self, renderer=renderer)
        self.browser.setObjectName("chat_plan_text")
        self.browser.setVisible(False)
        layout.addWidget(self.browser)
        self.items: list[PlanItem] = []
        self._markdown_mode = False
        self._rows: list[tuple[StatusIcon, QtWidgets.QLabel]] = []
        if markdown is not None:
            self.set_markdown(markdown)
        else:
            self.set_items(items)

    def __repr__(self):
        return f"{type(self).__name__}({self.entry_id!r}, {len(self.items)} items)"

    def set_title(self, title: str):
        self.title_label.setText(title)

    def set_items(self, items: Iterable[PlanItemSpec]):
        """Show items as a checklist (replaces the previous content)."""
        self.items = [to_plan_item(i) for i in items]
        self._markdown_mode = False
        self.browser.setVisible(False)
        while len(self._rows) > len(self.items):
            for widget in self._rows.pop():
                self._items_layout.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
        while len(self._rows) < len(self.items):
            icon = StatusIcon(self, size=14)
            label = QtWidgets.QLabel(self)
            label.setWordWrap(True)
            label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            index = len(self._rows)
            label.setObjectName(f"chat_plan_item_{index}")
            self._items_layout.addWidget(icon, index, 0, QtCore.Qt.AlignmentFlag.AlignTop)
            self._items_layout.addWidget(label, index, 1)
            self._rows.append((icon, label))
        for item, (icon, label) in zip(self.items, self._rows, strict=True):
            icon.set_status(item.status)
            label.setText(item.content)
            font = self.font()
            font.setBold(item.priority == "high")
            font.setStrikeOut(item.status == "cancelled")
            label.setFont(font)
            label.setToolTip(f"{item.status.replace('_', ' ')}, {item.priority} priority")
            done = item.status in ("completed", "cancelled")
            if done:
                set_text_role_color(label, muted_color(self))
            else:
                label.setPalette(self.palette())
            icon.setVisible(True)
            label.setVisible(True)
        done = sum(i.status == "completed" for i in self.items)
        self.progress_label.setText(f"{done} / {len(self.items)}" if self.items else "")
        set_text_role_color(self.progress_label, muted_color(self))
        self.updateGeometry()

    def set_markdown(self, text: str):
        """Show the plan as Markdown text (replaces the checklist)."""
        self.set_items([])
        self.progress_label.setText("")
        self.browser.set_message_text(text)
        self._markdown_mode = True
        self.browser.setVisible(True)
        self.updateGeometry()

    def background_color(self) -> QtGui.QColor | None:
        return blend(self._base(), self._text_color(), 0.025)

    def border_color(self) -> QtGui.QColor | None:
        return blend(self._base(), self._text_color(), 0.18)

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange and self.items:
            self.set_items(self.items)

    def to_markdown(self) -> str:
        marks = {"completed": "[x]", "cancelled": "[-]"}
        if self._markdown_mode:
            return f"**{self.title_label.text()}**\n\n{self.browser.get_message_text()}"
        lines = [f"- {marks.get(i.status, '[ ]')} {i.content}" for i in self.items]
        return f"**{self.title_label.text()}**\n\n" + "\n".join(lines)
