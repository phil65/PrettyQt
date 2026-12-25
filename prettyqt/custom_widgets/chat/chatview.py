"""A scrolling view of chat messages, thinking blocks, tool calls and cards."""

import itertools
import time
from typing import TYPE_CHECKING, Any, Literal
import weakref

from prettyqt import core, iconprovider, widgets
from prettyqt.custom_widgets.chat.chatcards import (
    ChatCard,
    PermissionCard,
    PlanCard,
    ToolCallCard,
)
from prettyqt.custom_widgets.chat.chatentries import (
    ChatEntry,
    ChatMessageWidget,
    MessageBrowser,
    ThinkingBlock,
    translated,
)
from prettyqt.qt import QtCore, QtGui, QtWidgets


if TYPE_CHECKING:
    from collections.abc import Iterable

    from prettyqt.custom_widgets.chat.chatcards import (
        LocationSpec,
        PermissionOptionSpec,
        PlanItemSpec,
    )
    from prettyqt.custom_widgets.chat.chatentries import RoleStr, Translator
    from prettyqt.custom_widgets.chat.markdownrenderer import MarkdownRenderer


MARGIN = 10
SPACING = 10
UNKNOWN_HEIGHT = 60
"""Height assumed for an entry not measured yet (until it is)."""
IDLE_BUDGET = 0.012
"""Seconds an idle pass may spend measuring entries."""
BOTTOM_SLACK = 4
JUMP_TEXT = "Jump to latest"
"""Text of the button shown while scrolled up (a msgid, passed through `translate`)."""


def _measure(widget: QtWidgets.QWidget, width: int) -> int:
    if widget.isHidden():
        return 0
    if widget.hasHeightForWidth():
        height = widget.heightForWidth(width)
    else:
        height = widget.sizeHint().height()
    return max(min(height, widget.maximumHeight()), widget.minimumHeight())


class _Column(QtWidgets.QWidget):
    """Stacks the entries; measures only what is visible right away.

    A width change measures the entries in and near the visible area at once, the
    others in idle passes (their heights are estimated until then), so resizing
    a long conversation stays fast. The visible content keeps its place while
    heights above it are corrected, or stays at the bottom when the view follows it.
    """

    def __init__(self, view: ChatView):
        super().__init__(view)
        self._view_ref = weakref.ref(view)  # weak: no reference cycle with the view
        self.entries: list[QtWidgets.QWidget] = []
        self._heights: list[int] = []
        self._exact: list[bool] = []
        self._width = 0
        self._pending = False
        self._idle = QtCore.QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(0)
        self._idle.timeout.connect(self._measure_idle)
        self._relayout_timer = QtCore.QTimer(self)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(0)
        self._relayout_timer.timeout.connect(self.relayout)
        self.layout_count = 0
        """Number of layout passes (tests, profiling)."""

    @property
    def _view(self) -> ChatView:
        view = self._view_ref()
        assert view is not None
        return view

    def _alive(self) -> bool:
        return self._view_ref() is not None

    # --- entries -----------------------------------------------------------------

    def insert(self, widget: QtWidgets.QWidget, index: int | None = None):
        index = len(self.entries) if index is None else index
        widget.setParent(self)
        widget.installEventFilter(self)
        self.entries.insert(index, widget)
        self._heights.insert(index, UNKNOWN_HEIGHT)
        self._exact.insert(index, False)
        widget.show()
        self.schedule()

    def remove(self, widget: QtWidgets.QWidget):
        if widget not in self.entries:
            return
        index = self.entries.index(widget)
        widget.removeEventFilter(self)
        del self.entries[index], self._heights[index], self._exact[index]
        self.schedule()

    def clear(self):
        for widget in self.entries:
            widget.removeEventFilter(self)
        self.entries.clear()
        self._heights.clear()
        self._exact.clear()
        self.resize(self.width(), 0)

    def content_width(self) -> int:
        return max(self._width - 2 * MARGIN, 40)

    def set_width(self, width: int):
        if width == self._width:
            return
        anchor = self._view._scroll_anchor()  # from the positions before the change
        old = self.content_width()
        self._width = width
        new = self.content_width()
        # estimate: text reflows about inversely to the width
        self._heights = [max(int(h * old / new), 1) if h else h for h in self._heights]
        self._exact = [False] * len(self.entries)
        self.resize(width, self.height())
        self._relayout(anchor)

    def is_measured(self, widget: QtWidgets.QWidget) -> bool:
        return self._exact[self.entries.index(widget)]

    def pending_count(self) -> int:
        """Number of entries not measured for the current width yet."""
        return self._exact.count(False)

    # --- layout ------------------------------------------------------------------

    def schedule(self):
        if not self._pending:
            self._pending = True
            self._relayout_timer.start()

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() in (QtCore.QEvent.Type.Show, QtCore.QEvent.Type.Hide):
            self.schedule()
        return False

    def event(self, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.LayoutRequest:
            self.schedule()
        return super().event(event)

    def _positions(self) -> list[int]:
        y = MARGIN
        positions = []
        for height in self._heights:
            positions.append(y)
            y += height + SPACING if height else 0
        return positions

    def relayout(self):
        """Measure what is needed, place the entries, keep the scroll position."""
        if self._alive():
            self._relayout(self._view._scroll_anchor())

    def _relayout(self, anchor: tuple[int, int] | None):
        """Relayout, then restore anchor ((entry index, offset), None: the bottom)."""
        self._pending = False
        if self._width <= 0:
            return
        self.layout_count += 1
        width = self.content_width()
        # measured entries: their size hints are cached, re-reading them is cheap
        for i, widget in enumerate(self.entries):
            if self._exact[i]:
                self._heights[i] = _measure(widget, width)
        self._measure_window(width, anchor)
        self._place(width)
        self._view._restore_anchor(anchor)
        if not all(self._exact):
            self._idle.start()

    def _measure_window(self, width: int, anchor: tuple[int, int] | None):
        """Measure the unmeasured entries in and near the visible area."""
        viewport_height = self._view.viewport().height()
        reach = viewport_height + viewport_height // 2
        if anchor is None:  # following the bottom
            total = 0
            for i in reversed(range(len(self.entries))):
                if not self._exact[i]:
                    self._heights[i] = _measure(self.entries[i], width)
                    self._exact[i] = True
                total += self._heights[i] + SPACING
                if total > reach:
                    break
            return
        index, _offset = anchor
        total = 0
        for i in range(max(index - 2, 0), len(self.entries)):
            if not self._exact[i]:
                self._heights[i] = _measure(self.entries[i], width)
                self._exact[i] = True
            total += self._heights[i] + SPACING
            if total > reach:
                break

    def _place(self, width: int):
        positions = self._positions()
        for i, widget in enumerate(self.entries):
            if not self._exact[i]:
                widget.move(MARGIN, positions[i])  # resized once measured
                continue
            rect = QtCore.QRect(MARGIN, positions[i], width, self._heights[i])
            if widget.geometry() != rect:
                widget.setGeometry(rect)
        if self.entries:
            last = len(self.entries) - 1
            total = positions[last] + self._heights[last] + MARGIN
        else:
            total = 0
        if self.height() != total or self.width() != self._width:
            # a shrinking column clamps the scroll value: not a scroll by the user
            adjusting = self._view._adjusting
            self._view._adjusting = True
            try:
                self.resize(self._width, total)
            finally:
                self._view._adjusting = adjusting

    def _measure_idle(self):
        if not self._alive():
            return
        width = self.content_width()
        deadline = time.perf_counter() + IDLE_BUDGET
        anchor = self._view._scroll_anchor()
        for i in reversed(range(len(self.entries))):
            if not self._exact[i]:
                self._heights[i] = _measure(self.entries[i], width)
                self._exact[i] = True
                if time.perf_counter() > deadline:
                    break
        self._place(width)
        self._view._restore_anchor(anchor)
        if not all(self._exact):
            self._idle.start()

    def top_of(self, widget: QtWidgets.QWidget) -> int:
        return self._positions()[self.entries.index(widget)]

    def flush(self):
        """Measure everything and place it now (tests, export)."""
        width = self.content_width()
        anchor = self._view._scroll_anchor()
        for i, widget in enumerate(self.entries):
            self._heights[i] = _measure(widget, width)
            self._exact[i] = True
        self._place(width)
        self._view._restore_anchor(anchor)
        self._pending = False


class ChatView(widgets.ScrollArea):
    """A conversation: messages (Markdown), thinking blocks, tool calls and cards.

    Generic: no agent framework, no model. A backend feeds it through ids:

    ```py
    view = ChatView()
    view.add_message("user", "Plot the prices")
    msg = view.add_message("assistant")
    for chunk in stream:
        view.append_text(msg, chunk)    # rendered at most ~25 times a second
    view.finish(msg)
    call = view.add_tool_call("read_file", input='{"path": "data.csv"}')
    view.update_tool_call(call, status="done", output="3 rows")
    card = ChatCard("Apply the filter?", "Keeps 120 of 400 rows")
    card.add_action("Apply", apply, primary=True)
    view.add_card(card)
    view.link_activated.connect(open_url)  # links never navigate inside the view
    ```

    The view follows new content while it is scrolled to the bottom; when the user
    scrolled up, it stays put and shows a "Jump to latest" button.

    `translate` (e.g. `gettext`) translates the view's own texts and those of the
    entries it adds (role names, tool statuses, "Thinking…", ...; listed in
    `chat.MESSAGES`), also of a `ChatCard` given to `add_card` without its own.
    `retranslate()` re-applies it after a language change.
    """

    link_activated = core.Signal(str)
    """(url) a link in a message was clicked."""
    copied = core.Signal(str)
    """(text) a message or a code block was copied to the clipboard."""
    following_changed = core.Signal(bool)
    """The view started (True) or stopped (False) following the bottom."""
    permission_selected = core.Signal(str, str)
    """(request id, option id) the user answered a permission request."""

    def __init__(
        self,
        parent: QtWidgets.QWidget | None = None,
        *,
        renderer: MarkdownRenderer | None = None,
        render_rate: float = 25.0,
        translate: Translator | None = None,
        **kwargs: Any,
    ):
        super().__init__(parent, **kwargs)
        self.setObjectName(self.objectName() or "chat_view")
        self._translate = translate
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setWidgetResizable(False)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundRole(QtGui.QPalette.ColorRole.Base)
        if viewport := self.viewport():
            viewport.setBackgroundRole(QtGui.QPalette.ColorRole.Base)
            viewport.setAutoFillBackground(True)
        self._renderer = renderer
        self._column = _Column(self)
        self._column.setObjectName("chat_column")
        self.setWidget(self._column)
        self._entries: dict[str, ChatEntry] = {}
        self._counter = itertools.count(1)
        self._role_names: dict[str, str] = {}
        self._following = True
        self._adjusting = False
        self._dirty: set[str] = set()
        self._base_interval = 40
        self._interval = 40
        self._render_timer = QtCore.QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_dirty)
        self.set_render_rate(render_rate)
        bar = self.verticalScrollBar()
        assert bar is not None
        bar.valueChanged.connect(self._on_scrolled)
        bar.rangeChanged.connect(self._on_range_changed)
        self.jump_button = QtWidgets.QToolButton(self)
        self.jump_button.setObjectName("chat_jump_button")
        self._update_texts()
        self.jump_button.setIcon(iconprovider.get_icon("mdi.arrow-down", as_qicon=True))
        self.jump_button.setToolButtonStyle(
            QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.jump_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.jump_button.clicked.connect(self.scroll_to_bottom)
        self.jump_button.hide()

    def __repr__(self):
        return f"{type(self).__name__}({len(self._entries)} entries)"

    def _tr(self, text: str) -> str:
        return translated(self._translate, text)

    def _update_texts(self):
        self.jump_button.setText(self._tr(JUMP_TEXT))
        if not self.jump_button.isHidden():
            self._place_jump_button()

    def get_translate(self) -> Translator | None:
        return self._translate

    def retranslate(self):
        """Re-apply `translate` to the view's texts and all entries."""
        self._update_texts()
        for entry in self._entries.values():
            if isinstance(entry, _CardContainer):
                if callable(retranslate := getattr(entry.widget, "retranslate", None)):
                    retranslate()
            else:
                entry.retranslate()

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.LanguageChange:
            self._update_texts()  # the entries get the event, too

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, entry_id: str) -> bool:
        return entry_id in self._entries

    # --- adding entries ----------------------------------------------------------

    def _new_id(self, prefix: str, entry_id: str | None) -> str:
        if entry_id is None:
            entry_id = f"{prefix}-{next(self._counter)}"
            while entry_id in self._entries:
                entry_id = f"{prefix}-{next(self._counter)}"
        elif entry_id in self._entries:
            msg = f"Duplicate chat entry id {entry_id!r}"
            raise ValueError(msg)
        return entry_id

    def _add(self, entry: ChatEntry):
        self._entries[entry.entry_id] = entry
        text_label = entry.text_label if isinstance(entry, ChatCard) else None
        for browser in entry.findChildren(MessageBrowser):
            if browser is not text_label:  # a card's text: through the card's signal
                browser.link_activated.connect(self.link_activated)
            browser.copied.connect(self.copied)
        if isinstance(entry, (ToolCallCard, ChatCard)):
            entry.link_activated.connect(self.link_activated)
        self._column.insert(entry)

    def add_message(
        self,
        role: RoleStr,
        text: str = "",
        id: str | None = None,  # noqa: A002
        *,
        name: str | None = None,
        markdown: bool | None = None,
    ) -> str:
        """Add a message, return its id.

        Args:
            role: "user", "assistant", "system" or "tool"
            text: the text (Markdown, plain text for "user" unless markdown=True);
                  more can follow with `append_text`
            id: the id (default: a new one, "msg-<n>")
            name: shown above the text (default: the role's name)
            markdown: render the text as Markdown (default: all roles but "user")
        """
        entry_id = self._new_id("msg", id)
        entry = ChatMessageWidget(
            entry_id,
            role,
            text,
            name=name or self._role_names.get(role),
            markdown=markdown,
            renderer=self._renderer,
            translate=self._translate,
        )
        self._add(entry)
        return entry_id

    def add_thinking(self, text: str = "", id: str | None = None) -> str:  # noqa: A002
        """Add a (collapsed) thinking block, return its id; stream it like a message."""
        entry_id = self._new_id("thinking", id)
        block = ThinkingBlock(
            entry_id, text, renderer=self._renderer, translate=self._translate
        )
        self._add(block)
        return entry_id

    def add_tool_call(
        self,
        title: str,
        id: str | None = None,  # noqa: A002
        *,
        kind: str | None = None,
        status: str = "running",
        input: str = "",  # noqa: A002
        output: str = "",
        locations: Iterable[LocationSpec] = (),
        expanded: bool = False,
    ) -> str:
        """Add a tool call card, return its id.

        Args:
            title: what the call does ("Read data.csv")
            id: the id (default: a new one, "tool-<n>"), e.g. the protocol's call id
            kind: the tool kind for the icon (read, edit, delete, move, search,
                  execute, think, fetch, switch_mode, other)
            status: pending, running (in_progress), paused, done (completed),
                    failed, cancelled
            input: the call's input (e.g. JSON arguments)
            output: its output so far
            locations: files it touches: paths or (path, line)
            expanded: show input and output right away
        """
        entry_id = self._new_id("tool", id)
        card = ToolCallCard(
            entry_id,
            title,
            kind=kind,
            status=status,
            input=input,
            output=output,
            locations=locations,
            expanded=expanded,
            translate=self._translate,
        )
        self._add(card)
        return entry_id

    def update_tool_call(
        self,
        id: str,  # noqa: A002
        *,
        title: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        input: str | None = None,  # noqa: A002
        output: str | None = None,
        append_output: str | None = None,
        diff: str | None = None,
        locations: Iterable[LocationSpec] | None = None,
    ):
        """Change a tool call card (only the given fields; diff: a unified diff)."""
        card = self._get(id, ToolCallCard)
        if title is not None:
            card.set_title(title)
        if kind is not None:
            card.set_kind(kind)
        if locations is not None:
            card.set_locations(locations)
        if diff is not None:
            card.set_diff(diff)
        if status is not None:
            card.set_status(status)
        if input is not None:
            card.set_input(input)
        if output is not None:
            card.set_output(output)
        if append_output:
            card.append_output(append_output)

    def upsert_tool_call(
        self,
        id: str,  # noqa: A002
        title: str | None = None,
        *,
        kind: str | None = None,
        status: str | None = None,
        input: str | None = None,  # noqa: A002
        output: str | None = None,
        append_output: str | None = None,
        diff: str | None = None,
        locations: Iterable[LocationSpec] | None = None,
        expanded: bool | None = None,
    ) -> str:
        """Add the tool call if it is new, else update it (None: leave unchanged).

        For incremental protocol updates (e.g. ACP's tool_call_update).
        """
        if id not in self._entries:
            self.add_tool_call(title or "", id, kind=kind, status=status or "pending")
            title = None
        self.update_tool_call(
            id,
            title=title,
            kind=kind,
            status=status,
            input=input,
            output=output,
            append_output=append_output,
            diff=diff,
            locations=locations,
        )
        if expanded is not None:
            self._get(id, ToolCallCard).set_expanded(expanded)
        return id

    def set_plan(
        self,
        items: Iterable[PlanItemSpec] | None = None,
        *,
        markdown: str | None = None,
        id: str = "plan",  # noqa: A002
        title: str | None = None,
    ) -> str:
        """Show or update a plan card (a checklist, or Markdown text), return its id.

        items: `PlanItem`s, strings, (content, status[, priority]) or mappings;
        status: pending, in_progress, completed, cancelled; priority: high,
        medium, low. The first call adds the card, later ones update it in place.
        title: None: "Plan" (translated).
        """
        if id in self._entries:
            card = self._get(id, PlanCard)
            card.set_title(title)
            if markdown is not None:
                card.set_markdown(markdown)
            else:
                card.set_items(items or ())
            return id
        card = PlanCard(
            id,
            items or (),
            title=title,
            markdown=markdown,
            renderer=self._renderer,
            translate=self._translate,
        )
        self._add(card)
        return id

    def add_permission_request(
        self,
        title: str,
        options: Iterable[PermissionOptionSpec],
        id: str | None = None,  # noqa: A002
        *,
        description: str = "",
    ) -> str:
        """Ask the user for permission: a card with one button per option.

        options: `PermissionOption`s, (option_id, name, kind) tuples or mappings;
        kind: allow_once, allow_always, reject_once, reject_always. The choice is
        emitted by `permission_selected` (request id, option id). title and
        description are shown as plain text, exactly as given.
        """
        entry_id = self._new_id("permission", id)
        card = PermissionCard(
            title, options, description=description, translate=self._translate
        )
        card.entry_id = entry_id
        card.answered.connect(self.permission_selected)
        self._add(card)
        return entry_id

    def resolve_permission(self, id: str, option_id: str | None = None):  # noqa: A002
        """Resolve a permission request: with option_id as if chosen, else cancelled."""
        card = self._get(id, PermissionCard)
        if option_id is None:
            card.set_cancelled()
        else:
            card.select(option_id)

    def add_card(self, widget: QtWidgets.QWidget, id: str | None = None) -> str:  # noqa: A002
        """Add any widget as a card (e.g. a `ChatCard`: Apply / Discard), return its id.

        The view sets the widget's width; its height comes from its
        `heightForWidth` or `sizeHint`. A `ChatEntry` without a `translate` function
        gets the view's.
        """
        entry_id = self._new_id("card", id)
        if isinstance(widget, ChatEntry):
            widget.entry_id = entry_id
            if widget.get_translate() is None and self._translate is not None:
                widget.set_translate(self._translate)
            if isinstance(widget, ChatCard) and self._renderer is not None:
                widget.text_label.set_renderer(self._renderer)
            entry = widget
        else:
            entry = _CardContainer(entry_id, widget)
        self._add(entry)
        return entry_id

    # --- text --------------------------------------------------------------------

    def _get[T](self, entry_id: str, kind: type[T]) -> T:
        entry = self._entries.get(entry_id)
        if entry is None:
            msg = f"No chat entry {entry_id!r}"
            raise KeyError(msg)
        if not isinstance(entry, kind):
            name = type(entry).__name__
            msg = f"Chat entry {entry_id!r} is a {name}, not {kind.__name__}"
            raise TypeError(msg)
        return entry

    def _text_entry(self, entry_id: str) -> ChatMessageWidget | ThinkingBlock:
        entry = self._get(entry_id, ChatEntry)
        if not isinstance(entry, (ChatMessageWidget, ThinkingBlock)):
            msg = f"Chat entry {entry_id!r} is a {type(entry).__name__}, it has no text"
            raise TypeError(msg)
        return entry

    def append_text(
        self,
        id: str,  # noqa: A002
        chunk: str,
        role: RoleStr | Literal["thinking"] | None = None,
    ):
        """Append a chunk to a message or thinking block (rendered throttled).

        With a role, an unknown id adds the message (or a thinking block for
        "thinking") first, so a protocol's chunks can be fed as they come.
        """
        if role is not None and id not in self._entries:
            if role == "thinking":
                self.add_thinking(id=id)
            else:
                self.add_message(role, id=id)
        entry = self._text_entry(id)
        browser = entry.browser
        browser.set_message_text(browser.get_message_text() + chunk, render=False)
        self._set_streaming(entry, True)
        self._mark_dirty(id)

    def set_text(self, id: str, text: str):  # noqa: A002
        """Replace the text of a message or thinking block."""
        entry = self._text_entry(id)
        if entry.streaming:
            entry.browser.set_message_text(text, render=False)
            self._mark_dirty(id)
        else:
            entry.set_text(text)

    def upsert_message(
        self,
        id: str,  # noqa: A002
        role: RoleStr | Literal["thinking"],
        text: str,
    ) -> str:
        """Add the message (or thinking block) if it is new, else replace its text."""
        if id not in self._entries:
            if role == "thinking":
                self.add_thinking(text, id=id)
            else:
                self.add_message(role, text, id=id)
        else:
            self.set_text(id, text)
        return id

    def add_image(
        self,
        id: str,  # noqa: A002
        image: QtGui.QImage | bytes,
        *,
        name: str = "",
    ):
        """Show an image (QImage or encoded bytes, e.g. PNG) below a message's text."""
        self._get(id, ChatMessageWidget).add_image(image, name=name)

    def add_resource_link(
        self,
        id: str,  # noqa: A002
        uri: str,
        name: str = "",
        *,
        description: str = "",
    ):
        """Show a link chip below a message's text (clicked: `link_activated`)."""
        self._get(id, ChatMessageWidget).add_resource_link(
            uri, name, description=description
        )

    def get_text(self, id: str) -> str:  # noqa: A002
        """The full text of a message or thinking block (also the unrendered part)."""
        return self._text_entry(id).browser.get_message_text()

    def finish(self, id: str):  # noqa: A002
        """End the streaming of a message or thinking block: render it now."""
        entry = self._text_entry(id)
        self._dirty.discard(id)
        entry.set_text(entry.browser.get_message_text())
        self._set_streaming(entry, False)

    def finish_all(self):
        """Finish every streaming message and thinking block (e.g. the turn ended)."""
        for entry_id, entry in list(self._entries.items()):
            if isinstance(entry, (ChatMessageWidget, ThinkingBlock)) and entry.streaming:
                self.finish(entry_id)

    def is_streaming(self, id: str) -> bool:  # noqa: A002
        return self._text_entry(id).streaming

    @staticmethod
    def _set_streaming(entry: ChatMessageWidget | ThinkingBlock, streaming: bool):
        if isinstance(entry, ThinkingBlock):
            entry.set_streaming(streaming)
        else:
            entry.streaming = streaming

    def _mark_dirty(self, entry_id: str):
        self._dirty.add(entry_id)
        if not self._render_timer.isActive():
            self._render_timer.start(self._interval)

    def _render_dirty(self):
        start = time.perf_counter()
        for entry_id in list(self._dirty):
            if (entry := self._entries.get(entry_id)) is None:
                continue
            assert isinstance(entry, (ChatMessageWidget, ThinkingBlock))
            entry.set_text(entry.browser.get_message_text())
        self._dirty.clear()
        elapsed_ms = (time.perf_counter() - start) * 1000
        # long messages render slower: render them less often (at most ~1/3 busy)
        self._interval = max(self._base_interval, int(elapsed_ms * 3))

    def set_render_rate(self, rate: float):
        """Re-render a streaming message at most rate times a second."""
        self._base_interval = max(int(1000 / rate), 1)
        self._interval = self._base_interval

    def get_render_rate(self) -> float:
        return 1000 / self._base_interval

    def flush(self):
        """Render pending text and lay out everything now."""
        if self._dirty:
            self._render_timer.stop()
            self._render_dirty()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.LayoutRequest)
        self._column.flush()

    # --- entries -----------------------------------------------------------------

    def remove(self, id: str):  # noqa: A002
        """Remove an entry."""
        entry = self._entries.pop(id)
        self._dirty.discard(id)
        self._column.remove(entry)
        entry.hide()
        entry.deleteLater()

    def clear(self):
        """Remove all entries."""
        self._dirty.clear()
        for entry in self._entries.values():
            entry.hide()
            entry.deleteLater()
        self._entries.clear()
        self._column.clear()
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._set_following(True)

    def get_ids(self) -> list[str]:
        """Ids of all entries, top to bottom."""
        return [e.entry_id for e in self._column.entries if isinstance(e, ChatEntry)]

    def get_widget(self, id: str) -> ChatEntry:  # noqa: A002
        """The widget of an entry (a `_CardContainer` wraps a foreign card widget)."""
        return self._entries[id]

    def get_role(self, id: str) -> RoleStr:  # noqa: A002
        return self._get(id, ChatMessageWidget).role

    def set_role_name(self, role: RoleStr, name: str):
        """Name shown above messages of a role from now on (e.g. the agent's name)."""
        self._role_names[role] = name

    def set_renderer(self, renderer: MarkdownRenderer | None):
        """Set the Markdown renderer (None: the default) and render all text again."""
        self._renderer = renderer
        for browser in self._column.findChildren(MessageBrowser):
            browser.set_renderer(renderer)

    def to_markdown(self) -> str:
        """The conversation as Markdown (e.g. to copy or save it)."""
        parts = [
            e.to_markdown() for e in self._column.entries if isinstance(e, ChatEntry)
        ]
        return "\n\n---\n\n".join(p for p in parts if p)

    # --- scrolling -----------------------------------------------------------------

    def is_following(self) -> bool:
        """Whether the view follows new content (it is scrolled to the bottom)."""
        return self._following

    def scroll_to_bottom(self):
        """Scroll to the end and follow new content again."""
        self._set_following(True)
        self._column.relayout()
        bar = self.verticalScrollBar()
        assert bar is not None
        self._adjusting = True
        bar.setValue(bar.maximum())
        self._adjusting = False

    def scroll_to(self, id: str):  # noqa: A002
        """Scroll so that an entry is at the top."""
        entry = self._entries[id]
        self._column.flush()
        bar = self.verticalScrollBar()
        assert bar is not None
        bar.setValue(self._column.top_of(entry) - MARGIN)

    def _set_following(self, following: bool):
        if following != self._following:
            self._following = following
            self.following_changed.emit(following)
        self._update_jump_button()

    def _on_scrolled(self, value: int):
        if self._adjusting:
            return
        bar = self.verticalScrollBar()
        assert bar is not None
        self._set_following(value >= bar.maximum() - BOTTOM_SLACK)

    def _on_range_changed(self, _minimum: int, maximum: int):
        if self._following:
            bar = self.verticalScrollBar()
            assert bar is not None
            self._adjusting = True
            bar.setValue(maximum)
            self._adjusting = False
        self._update_jump_button()

    def _scroll_anchor(self) -> tuple[int, int] | None:
        """(index of the first visible entry, offset into it); None: following."""
        if self._following or not self._column.entries:
            return None
        bar = self.verticalScrollBar()
        assert bar is not None
        top = bar.value()
        positions = self._column._positions()
        heights = self._column._heights
        for i, y in enumerate(positions):
            if y + heights[i] + SPACING > top:
                return i, top - y
        return len(positions) - 1, top - positions[-1]

    def _restore_anchor(self, anchor: tuple[int, int] | None):
        self._update_scrollbar_policy()
        bar = self.verticalScrollBar()
        assert bar is not None
        self._adjusting = True
        if anchor is None:
            bar.setValue(bar.maximum())
        else:
            index, offset = anchor
            if index < len(self._column.entries):
                bar.setValue(self._column._positions()[index] + offset)
        self._adjusting = False

    def _update_scrollbar_policy(self):
        # the scroll bar stays once needed: no width ping-pong at the threshold
        viewport = self.viewport()
        assert viewport is not None
        policy = self.verticalScrollBarPolicy()
        if (
            policy == QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            and self._column.height() > viewport.height()
        ):
            self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

    def _update_jump_button(self):
        bar = self.verticalScrollBar()
        visible = not self._following and bar is not None and bar.maximum() > 0
        self.jump_button.setVisible(visible)
        if visible:
            self._place_jump_button()
            self.jump_button.raise_()

    def _place_jump_button(self):
        viewport = self.viewport()
        assert viewport is not None
        self.jump_button.adjustSize()
        size = self.jump_button.size()
        geometry = viewport.geometry()
        x = geometry.x() + (geometry.width() - size.width()) // 2
        y = geometry.bottom() - size.height() - 10
        self.jump_button.move(x, y)

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        self._place_jump_button()

    def showEvent(self, event: QtGui.QShowEvent):
        super().showEvent(event)
        viewport = self.viewport()
        assert viewport is not None
        self._column.set_width(viewport.width())

    def viewportEvent(self, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.Resize:
            viewport = self.viewport()
            assert viewport is not None
            self._column.set_width(viewport.width())
        return super().viewportEvent(event)

    def scrollContentsBy(self, dx: int, dy: int):
        super().scrollContentsBy(dx, dy)
        if self._column.pending_count():
            self._column.schedule()


class _CardContainer(ChatEntry):
    """Holds a foreign widget given to `ChatView.add_card`."""

    def __init__(self, entry_id: str, widget: QtWidgets.QWidget):
        super().__init__(entry_id)
        self.setObjectName("chat_card_container")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget)
        self.widget = widget

    def to_markdown(self) -> str:
        return ""


__all__ = ["ChatView"]
