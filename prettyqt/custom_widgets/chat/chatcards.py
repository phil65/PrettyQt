"""Cards of a chat view: tool calls, plans, permission requests and generic cards."""

import dataclasses
import html
import textwrap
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
from prettyqt.custom_widgets.chat.literaltext import (
    button_text,
    label_text,
    reveal_invisible,
    tooltip_text,
)
from prettyqt.custom_widgets.chat.markdownrenderer import blend
from prettyqt.qt import QtCore, QtGui, QtWidgets


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from prettyqt.custom_widgets.chat.chatentries import Translator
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
# Texts of the cards (msgids, passed through `translate`). Placeholders in braces.
STATUS_TEXTS: dict[str, str] = {
    "pending": "Pending",
    "running": "Running",
    "paused": "Paused",
    "done": "Done",
    "failed": "Failed",
    "cancelled": "Cancelled",
}
"""Texts of the tool call statuses (other statuses are shown as they are)."""
TOOL_KIND_TEXTS: dict[str, str] = {
    "read": "Read",
    "edit": "Edit",
    "delete": "Delete",
    "move": "Move",
    "search": "Search",
    "execute": "Execute",
    "think": "Think",
    "fetch": "Fetch",
    "switch_mode": "Switch mode",
    "other": "Other",
}
"""Tooltips of the tool kind icons."""
TOOL_DETAILS_TOOLTIP = "Show input and output"
TOOL_SECTION_TEXTS: dict[str, str] = {
    "input": "Input",
    "output": "Output",
    "diff": "Changes",
}
"""Headings of a tool call's sections."""
TOOL_CALL_MARKDOWN = "Tool call: {title} ({status})"
"""A tool call in `to_markdown` (a transcript)."""
CANCELLED_NOTE = "Cancelled"
"""Note of a permission request resolved without a choice."""
SELECTED_NOTE = "✓ {option}"
"""Note of an answered permission request; `option`: the chosen option's name."""
PLAN_TITLE = "Plan"
PLAN_STATUS_TEXTS: dict[str, str] = {
    "pending": "Pending",
    "in_progress": "In progress",
    "completed": "Completed",
    "cancelled": "Cancelled",
}
PLAN_PRIORITY_TEXTS: dict[str, str] = {
    "high": "high priority",
    "medium": "medium priority",
    "low": "low priority",
}
PLAN_ITEM_TOOLTIP = "{status}, {priority}"
"""Tooltip of a plan item: its status and priority texts."""
PLAN_PROGRESS = "{done} / {total}"
"""Progress of a plan: completed items, all items."""
CARD_MESSAGES: tuple[str, ...] = (
    *STATUS_TEXTS.values(),
    *TOOL_KIND_TEXTS.values(),
    TOOL_DETAILS_TOOLTIP,
    *TOOL_SECTION_TEXTS.values(),
    TOOL_CALL_MARKDOWN,
    CANCELLED_NOTE,
    SELECTED_NOTE,
    PLAN_TITLE,
    *PLAN_STATUS_TEXTS.values(),
    *PLAN_PRIORITY_TEXTS.values(),
    PLAN_ITEM_TOOLTIP,
    PLAN_PROGRESS,
)
"""The texts of this module passed through `translate`."""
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
        translate: Translator | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(entry_id, parent, translate=translate)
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
        self.status_icon = StatusIcon(self)
        self.kind_icon = QtWidgets.QLabel(self)
        self.kind_icon.setObjectName("chat_tool_call_kind")
        self.title_label = ElidingLabel(title, self)
        self.title_label.setObjectName("chat_tool_call_title")
        self.status_label = QtWidgets.QLabel(self)
        self.status_label.setObjectName("chat_tool_call_status")
        self.status_label.setFont(small_font(self.font()))
        self.status_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        row.addWidget(self.toggle)
        row.addWidget(self.status_icon)
        row.addWidget(self.kind_icon)
        row.addWidget(self.title_label, 1)
        row.addWidget(self.status_label)
        layout.addLayout(row)
        self.locations_label = QtWidgets.QLabel(self)
        self.locations_label.setObjectName("chat_tool_call_locations")
        self.locations_label.setWordWrap(True)
        self.locations_label.setTextFormat(QtCore.Qt.TextFormat.RichText)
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
        self.input_label = QtWidgets.QLabel(self.body)
        self.input_text = CodeText(self.body, max_lines=8)
        self.input_text.setObjectName("chat_tool_call_input")
        self.output_label = QtWidgets.QLabel(self.body)
        self.output_text = CodeText(self.body)
        self.output_text.setObjectName("chat_tool_call_output")
        self.diff_label = QtWidgets.QLabel(self.body)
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
        self._input = ""
        self._diff = ""
        self.set_kind(kind)
        self.set_input(input)
        self.output_text.set_content(output)
        self._update_sections()
        self.set_locations(locations)
        self.set_status(status)
        self._update_texts()
        if expanded:
            self.set_expanded(True)

    def _update_texts(self):
        self.toggle.setToolTip(self._tr(TOOL_DETAILS_TOOLTIP))
        for label, key in zip(self._section_labels, TOOL_SECTION_TEXTS, strict=True):
            label.setText(self._tr(TOOL_SECTION_TEXTS[key]))

    def retranslate(self):
        self._update_texts()
        self.set_status(self._status)
        self.set_kind(self._kind)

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
        self.status_label.setText(reveal_invisible(self._status_text()))
        self._update_colors()

    def get_status(self) -> str:
        return self._status

    def _status_text(self) -> str:
        if (text := STATUS_TEXTS.get(self._status)) is not None:
            return self._tr(text)
        return self._status.strip("_").replace("_", " ").capitalize()

    def set_kind(self, kind: str | None):
        """Set the tool kind (ACP: read, edit, execute, search, fetch, ...): its icon."""
        self._kind = kind
        name = TOOL_KIND_ICONS.get(kind or "")
        if name is None:
            self.kind_icon.setVisible(False)
            return
        icon = iconprovider.get_icon(name, color=muted_color(self, 0.7).name())
        self.kind_icon.setPixmap(icon.pixmap(14, 14))
        text = TOOL_KIND_TEXTS.get(kind or "")
        self.kind_icon.setToolTip(self._tr(text) if text else kind or "")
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
            f"{html.escape(reveal_invisible(_location_text(p, line)))}</a>"
            for p, line in self._locations
        ]
        self.locations_label.setText(" · ".join(links))
        paths = "\n".join(p for p, _ in self._locations)
        self.locations_label.setToolTip(tooltip_text(paths))
        self.locations_label.setVisible(bool(links))
        self.updateGeometry()

    def get_locations(self) -> list[tuple[str, int | None]]:
        return list(self._locations)

    def set_input(self, text: str):
        self._input = text
        self.input_text.set_content(reveal_invisible(text))
        self._update_sections()

    def get_input(self) -> str:
        return self._input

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
        self._diff = text
        self.diff_text.set_diff(reveal_invisible(text))
        self._update_sections()

    def get_diff(self) -> str:
        return self._diff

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
        heading = self._tr(
            TOOL_CALL_MARKDOWN, title=self.get_title(), status=self._status_text()
        )
        parts = [f"*{heading}*"]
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

    `set_note` shows a note below the text without resolving the card. Titles, texts
    and notes are shown as given (the application translates them): titles and notes are
    plain text, HTML in the Markdown text is shown as text, images as links. Invisible
    characters and those changing the text direction are shown as codes (`<U+202E>`).
    Markdown leaves parts out (link targets, link definitions): what the user decides on
    belongs in the title, or in a `PermissionCard`.
    """

    _markdown_text = True
    """Whether the text is Markdown (else plain text)."""

    action_triggered = core.Signal(str)
    """(action text) an action button was clicked."""
    link_activated = core.Signal(str)

    def __init__(
        self,
        title: str = "",
        text: str = "",
        *,
        icon: str | QtGui.QIcon | None = None,
        translate: Translator | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__("", parent, translate=translate)
        self.setObjectName("chat_card")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.icon_label = QtWidgets.QLabel(self)
        self.icon_label.setVisible(False)
        self.title_label = QtWidgets.QLabel(self)
        self.title_label.setObjectName("chat_card_title")
        self.title_label.setWordWrap(True)
        self.title_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.set_title(title)
        row.addWidget(self.icon_label, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.title_label, 1)
        layout.addLayout(row)
        self.text_label = MessageBrowser(
            self, markdown=self._markdown_text, translate=translate
        )
        self.text_label.setObjectName("chat_card_text")
        self.text_label.link_activated.connect(self.link_activated)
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
        self.note_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._note = ""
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
        return f"{type(self).__name__}({self._title!r})"

    def set_title(self, title: str):
        self._title = title
        self.title_label.setText(label_text(title))
        self.title_label.setVisible(bool(title))

    def get_title(self) -> str:
        return self._title

    def set_text(self, text: str):
        """Set the text (Markdown)."""
        self._text = text
        self.text_label.set_message_text(reveal_invisible(text))
        self.text_label.setVisible(bool(text))

    def get_text(self) -> str:
        return self._text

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
        self._show_note(note)
        self.note_label.setVisible(bool(note))
        set_text_role_color(self.note_label, muted_color(self))
        self.updateGeometry()
        self.update()

    def _show_note(self, note: str):
        self._note = note
        self.note_label.setText(label_text(note))

    def get_note(self) -> str:
        return self._note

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
        if note := self.get_note():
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

    The user decides on what the card shows, so title, description and option names are
    shown literally and in full: as plain text (Markdown drops parts, e.g. link targets),
    invisible characters as codes.
    """

    _markdown_text = False
    _OPTION_LINE_LENGTH = 32
    """Longer option names are wrapped, the buttons stacked."""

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
        translate: Translator | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(
            title,
            description,
            icon="mdi.shield-alert-outline",
            translate=translate,
            parent=parent,
        )
        self.setObjectName("chat_permission")
        self.options = [to_permission_option(o) for o in options]
        self._selected: str | None = None
        self._cancelled = False
        self._default_note = False
        """The note is the card's own (translated, see `retranslate`)."""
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
        self._wrap_options()

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._wrap_options(self.contentsRect().width())

    def _wrap_options(self, card_width: int | None = None):
        """Wrap long option names, to shorter lines if they are wider than the card."""
        margins = self._button_row.contentsMargins()
        if (layout := self.layout()) is not None:
            margins += layout.contentsMargins()
        stacked = False
        for option, button in zip(self.options, self.buttons, strict=False):
            name = reveal_invisible(option.name, one_line=True)
            for length in range(self._OPTION_LINE_LENGTH, 3, -4):
                lines = textwrap.wrap(name, length) or [""]
                button.setText("\n".join(button_text(line) for line in lines))
                needed = button.sizeHint().width() + margins.left() + margins.right()
                if card_width is None or needed <= card_width:
                    break
            stacked = stacked or len(lines) > 1
        direction = QtWidgets.QBoxLayout.Direction
        self._button_row.setDirection(
            direction.TopToBottom if stacked else direction.LeftToRight
        )

    def _on_option(self):
        if (button := self.sender()) is not None:
            self.select(str(button.property("chat_option")))

    def select(self, option_id: str):
        """Choose an option (as if its button was clicked)."""
        option = next(o for o in self.options if o.option_id == option_id)
        if self.is_resolved():
            return
        self._selected = option_id
        self.set_resolved(self._tr(SELECTED_NOTE, option=option.name))
        self._default_note = True
        self.option_selected.emit(option_id)
        self.answered.emit(self.entry_id, option_id)

    def set_cancelled(self, note: str | None = None):
        """Resolve the request without a choice (e.g. the turn was cancelled).

        note: shown instead of the buttons (None: "Cancelled", translated).
        """
        self._cancelled = True
        self._selected = None
        self.set_resolved(self._tr(CANCELLED_NOTE) if note is None else note)
        self._default_note = note is None

    def set_note(self, note: str):
        self._default_note = False
        super().set_note(note)

    def reopen(self, note: str = ""):
        """Ask again: no choice, not cancelled, the option buttons are back."""
        self._selected = None
        self._cancelled = False
        super().reopen(note)

    def retranslate(self):
        if not self._default_note:
            return
        if self._cancelled:
            note = self._tr(CANCELLED_NOTE)
        else:
            name = next(o.name for o in self.options if o.option_id == self._selected)
            note = self._tr(SELECTED_NOTE, option=name)
        self._show_note(note)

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
        title: str | None = None,
        markdown: str | None = None,
        renderer: MarkdownRenderer | None = None,
        translate: Translator | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(entry_id, parent, translate=translate)
        self.setObjectName("chat_plan")
        self._title = title
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(3)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        icon = QtWidgets.QLabel(self)
        icon.setPixmap(iconprovider.get_icon("mdi.format-list-checks").pixmap(16, 16))
        self.title_label = QtWidgets.QLabel(self)
        self.title_label.setObjectName("chat_plan_title")
        self.title_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.title_label.setText(reveal_invisible(self.get_title()))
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
        self.browser = MessageBrowser(self, renderer=renderer, translate=translate)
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

    def set_title(self, title: str | None):
        """Set the title (None or "": "Plan", translated)."""
        self._title = title
        self.title_label.setText(reveal_invisible(self.get_title()))

    def get_title(self) -> str:
        return self._title or self._tr(PLAN_TITLE)

    def retranslate(self):
        self.set_title(self._title)
        if not self._markdown_mode:
            self.set_items(self.items)
        self.browser.retranslate()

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
            label.setText(label_text(item.content))
            font = self.font()
            font.setBold(item.priority == "high")
            font.setStrikeOut(item.status == "cancelled")
            label.setFont(font)
            label.setToolTip(tooltip_text(self._item_tooltip(item)))
            done = item.status in ("completed", "cancelled")
            if done:
                set_text_role_color(label, muted_color(self))
            else:
                label.setPalette(self.palette())
            icon.setVisible(True)
            label.setVisible(True)
        done = sum(i.status == "completed" for i in self.items)
        progress = self._tr(PLAN_PROGRESS, done=done, total=len(self.items))
        self.progress_label.setText(progress if self.items else "")
        set_text_role_color(self.progress_label, muted_color(self))
        self.updateGeometry()

    def _item_tooltip(self, item: PlanItem) -> str:
        status = PLAN_STATUS_TEXTS.get(item.status)
        priority = PLAN_PRIORITY_TEXTS.get(item.priority)
        return self._tr(
            PLAN_ITEM_TOOLTIP,
            status=self._tr(status) if status else item.status.replace("_", " "),
            priority=self._tr(priority) if priority else item.priority,
        )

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
            return f"**{self.get_title()}**\n\n{self.browser.get_message_text()}"
        lines = [f"- {marks.get(i.status, '[ ]')} {i.content}" for i in self.items]
        return f"**{self.get_title()}**\n\n" + "\n".join(lines)
