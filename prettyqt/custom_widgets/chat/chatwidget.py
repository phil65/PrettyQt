"""A chat: a `ChatView` above a `ChatInput`."""

from typing import TYPE_CHECKING, Any, Literal

from prettyqt import core, widgets
from prettyqt.custom_widgets.chat.chatcards import ChatCard
from prettyqt.custom_widgets.chat.chatentries import small_font, translated
from prettyqt.custom_widgets.chat.chatinput import ChatInput
from prettyqt.custom_widgets.chat.chatview import ChatView
from prettyqt.custom_widgets.chat.literaltext import button_text, tooltip_text
from prettyqt.custom_widgets.chat.markdownrenderer import blend
from prettyqt.qt import QtCore, QtGui, QtWidgets


if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from prettyqt.custom_widgets.chat.chatentries import Translator
    from prettyqt.custom_widgets.chat.markdownrenderer import MarkdownRenderer


SessionStateStr = Literal["idle", "running", "requires_action"]
WAITING_PLACEHOLDER = "Waiting for your answer above…"
"""Placeholder while the session waits for the user ("requires_action"; a msgid)."""


class ChatWidget(widgets.Widget):
    """A `ChatView` (the conversation) above a `ChatInput` (the prompt field).

    The widget adds nothing on its own: the application adds the user's message
    when `submitted` arrives, streams the answer into the view and toggles the busy
    state (Send / Stop):

    ```py
    chat = ChatWidget()

    def on_prompt(text: str):
        chat.view.add_message("user", text)
        chat.set_busy(True)
        msg = chat.view.add_message("assistant")
        backend.ask(text, on_chunk=lambda c: chat.view.append_text(msg, c),
                    on_done=lambda: (chat.view.finish(msg), chat.set_busy(False)))

    chat.submitted.connect(on_prompt)
    chat.stop_requested.connect(backend.cancel)
    chat.link_activated.connect(open_url)
    ```

    Translation: pass `translate` (e.g. `gettext`) to translate the widgets' own
    texts (role names, tool statuses, "Thinking…", tooltips, placeholders, ...;
    `chat.MESSAGES` lists them for a message catalog). Texts the application passes
    (messages, titles, card texts) are shown as given. `retranslate()` re-applies
    `translate` after a language change (a Qt `LanguageChange` event does it, too).

    Placeholder of the input, highest precedence first:

    1. text passed to `set_placeholder_text()` while the state is "requires_action":
       shown until the next `set_state()` (it replaces the waiting text only);
    2. the waiting text of "requires_action" ("Waiting for your answer above…",
       translated);
    3. the base placeholder: the last `set_placeholder_text()` made in another state
       or with `base=True`, else the constructor's `placeholder_text`. It stays
       across `set_state()`; None is the input's default ("Message…"), which
       follows `retranslate()`.

    A language switch passes `base=True`, so it does not hide the waiting text:
    `chat.set_placeholder_text(_("Ask…"), base=True)`.

    <figure markdown>
      ![Image title](../../images/chatwidget_light.png)
      ![Image title](../../images/chatwidget_dark.png)
      <figcaption>ChatWidget in a side dock, in a light and a dark palette</figcaption>
    </figure>
    """

    submitted = core.Signal(str)
    """(text) the user sent a message."""
    stop_requested = core.Signal()
    """The user clicked Stop while busy."""
    link_activated = core.Signal(str)
    """(url) a link in a message was clicked (the view never navigates)."""
    suggestion_activated = core.Signal(str)
    """(text) a prompt suggestion was clicked (it is put into the input, too)."""

    def __init__(
        self,
        parent: QtWidgets.QWidget | None = None,
        *,
        renderer: MarkdownRenderer | None = None,
        placeholder_text: str | None = None,
        translate: Translator | None = None,
        **kwargs: Any,
    ):
        super().__init__(parent, **kwargs)
        self.setObjectName(self.objectName() or "chat_widget")
        self._placeholder = placeholder_text
        self._state_placeholder: str | None = None
        self._translate = translate
        self._state: str = "idle"
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.title_label = QtWidgets.QLabel(self)
        self.title_label.setObjectName("chat_title")
        self.title_label.setContentsMargins(10, 6, 10, 4)
        self.title_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.title_label.setVisible(False)
        self.view = ChatView(self, renderer=renderer, translate=translate)
        self.input = ChatInput(
            self, placeholder_text=placeholder_text, translate=translate
        )
        layout.addWidget(self.title_label)
        layout.addWidget(self.view, 1)
        bottom = QtWidgets.QVBoxLayout()
        bottom.setContentsMargins(8, 4, 8, 6)
        bottom.setSpacing(4)
        self.suggestions = QtWidgets.QWidget(self)
        self.suggestions.setObjectName("chat_suggestions")
        from prettyqt.custom_widgets.layouts.flowlayout import FlowLayout

        FlowLayout(self.suggestions).setContentsMargins(0, 0, 0, 0)
        self.suggestions.setVisible(False)
        self.footer_label = QtWidgets.QLabel(self)
        self.footer_label.setObjectName("chat_footer")
        self.footer_label.setVisible(False)
        self.footer_label.setContentsMargins(4, 0, 4, 0)
        bottom.addWidget(self.suggestions)
        bottom.addWidget(self.input)
        bottom.addWidget(self.footer_label)
        layout.addLayout(bottom)
        self.input.submitted.connect(self.submitted)
        self.input.stop_requested.connect(self.stop_requested)
        self.view.link_activated.connect(self.link_activated)
        self.setFocusProxy(self.input)

    def __repr__(self):
        return f"{type(self).__name__}({len(self.view)} entries)"

    def set_busy(self, busy: bool):
        """Busy while an answer streams: the input's button stops it."""
        self.input.set_busy(busy)

    def set_state(self, state: SessionStateStr | str):
        """Set the session state: "running" and "requires_action" are busy.

        "requires_action" (e.g. a permission request is open) also says so in the
        input's placeholder; the other states show the base placeholder (see the
        class docs). Other states (ACP's "unknown") count as idle.
        """
        self._state = state
        self._state_placeholder = None
        self.input.set_busy(state in ("running", "requires_action"))
        self._apply_placeholder()
        if state == "idle":
            self.view.finish_all()

    def get_state(self) -> str:
        return self._state

    def set_title(self, title: str):
        """Show a title (e.g. the session's) above the conversation ("" hides it)."""
        self.title_label.setText(title)
        self.title_label.setVisible(bool(title))

    def get_title(self) -> str:
        return self.title_label.text()

    def set_commands(self, commands: Mapping[str, str] | Iterable[str | tuple[str, str]]):
        """Set the slash commands the input completes (name -> description)."""
        self.input.set_commands(commands)

    def set_suggestions(self, suggestions: Iterable[str]):
        """Show prompt suggestions as chips above the input (empty: none)."""
        layout = self.suggestions.layout()
        assert layout is not None
        while (item := layout.takeAt(0)) is not None:
            if widget := item.widget():
                widget.hide()
                widget.setParent(None)  # gone from findChildren at once
                widget.deleteLater()
        texts = list(suggestions)
        for i, text in enumerate(texts):
            chip = QtWidgets.QToolButton(self.suggestions)
            chip.setObjectName(f"chat_suggestion_{i}")
            label = text if len(text) <= 60 else f"{text[:57]}…"  # noqa: PLR2004
            chip.setText(button_text(label))
            chip.setToolTip(tooltip_text(text))
            chip.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            chip.setProperty("chat_suggestion", text)
            chip.clicked.connect(self._on_suggestion_clicked)
            layout.addWidget(chip)
        self.suggestions.setVisible(bool(texts))

    def get_suggestions(self) -> list[str]:
        chips = self.suggestions.findChildren(QtWidgets.QToolButton)
        return [str(chip.property("chat_suggestion")) for chip in chips]

    def _on_suggestion_clicked(self):
        if (chip := self.sender()) is not None:
            self._on_suggestion(str(chip.property("chat_suggestion")))

    def _on_suggestion(self, text: str):
        self.input.set_text(text)
        self.input.setFocus()
        self.suggestion_activated.emit(text)

    def _update_footer_color(self):
        palette = QtGui.QPalette(self.palette())  # derived from ours: no compounding
        role = palette.ColorRole
        muted = blend(palette.color(role.Window), palette.color(role.WindowText), 0.6)
        palette.setColor(role.WindowText, muted)
        self.footer_label.setPalette(palette)

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange:
            self._update_footer_color()
        elif event.type() == QtCore.QEvent.Type.LanguageChange:
            self._update_texts()  # the view and the input get the event, too

    def get_translate(self) -> Translator | None:
        return self._translate

    def _update_texts(self):
        self._apply_placeholder()

    def _apply_placeholder(self):
        text = self._placeholder  # None: the input's default, translated by it
        if self._state == "requires_action":
            text = self._state_placeholder
            if text is None:
                text = translated(self._translate, WAITING_PLACEHOLDER)
        self.input.set_placeholder_text(text)

    def retranslate(self):
        """Re-apply `translate` to the texts of the input, the view and its entries."""
        self.input.retranslate()
        self._update_texts()
        self.view.retranslate()

    def set_footer_text(self, text: str):
        """Small text below the input (e.g. token usage; "" hides it)."""
        self.footer_label.setText(text)
        self.footer_label.setVisible(bool(text))
        self._update_footer_color()
        self.footer_label.setFont(small_font(self.font()))

    def is_busy(self) -> bool:
        return self.input.is_busy()

    def set_input_enabled(self, enabled: bool):
        self.input.setEnabled(enabled)

    def set_placeholder_text(self, text: str | None, *, base: bool = False):
        """Set the input's placeholder (None: the default "Message…", translated).

        It stays across `set_state()`. While the state is "requires_action" the text
        replaces the waiting text until the next `set_state()` instead (None: the
        waiting text again), and the base placeholder is kept; `base=True` sets the
        base placeholder in every state (the waiting text stays while it lasts).
        """
        if self._state == "requires_action" and not base:
            self._state_placeholder = text
        else:
            self._placeholder = text
        self._apply_placeholder()

    def get_placeholder_text(self) -> str:
        """Return the placeholder the input shows now."""
        return self.input.get_placeholder_text()


DEMO_ANSWER = """\
Here is what I found in **sales.csv** (4 columns, 1 204 rows). Some values are \
missing, and `qty` has a few ~~negative~~ suspicious entries. See the \
[pandas docs](https://pandas.pydata.org/docs/) for details.

## Columns

| Column | Type | Nulls | Mean |
|--------|------|------:|-----:|
| price | float64 | 0 | 12.50 |
| qty | int64 | 3 | 4.02 |
| region | string | 0 | — |

## Next steps

- [x] load the file
- [ ] drop the rows with missing `qty`
  - or fill them with the median
- [ ] add a `total` column

> Negative quantities are usually returns, keep them in a separate table.

```python
import pandas as pd

def load(path: str) -> pd.DataFrame:
    \"\"\"Load the sales and add the total.\"\"\"
    df = pd.read_csv(path).dropna(subset=["qty"])
    df["total"] = df["price"] * df["qty"]
    return df[df["qty"] > 0]
```

The flow of the cleaning step:

```mermaid
flowchart LR
    A[sales.csv] --> B{qty missing?}
    B -- yes --> C[drop row]
    B -- no --> D[compute total]
```

1. Run the cell above.
2. Check the totals.
"""


def _chunks(text: str, size: int = 7) -> Iterator[str]:
    for i in range(0, len(text), size):
        yield text[i : i + size]


class ChatDemo(ChatWidget):
    """The demo: a scripted conversation with fake streaming."""

    def __init__(self, parent: QtWidgets.QWidget | None = None, *, stream: bool = True):
        super().__init__(parent, placeholder_text="Ask about the data…")
        self.setWindowTitle("ChatWidget demo")
        self.set_title("Sales cleanup")
        self.set_commands({"clear": "Clear the conversation", "plot": "Plot a column"})
        self.set_footer_text("12.4k / 200k tokens")
        view = self.view
        view.set_role_name("assistant", "Data assistant")
        view.add_message("system", "Connected to *sales.csv* (read-only preview).")
        user = view.add_message("user", "Can you check the sales data and clean it up?")
        view.add_resource_link(user, "file:///data/sales.csv", "sales.csv")
        thinking = view.add_thinking(
            "The user wants a quick look at the data.\n\n"
            "I should read the file first, then propose a cleaning step."
        )
        view.finish(thinking)
        view.set_plan([
            ("Read sales.csv", "completed", "high"),
            ("Find missing and negative values", "in_progress"),
            ("Propose a cleaning step", "pending"),
        ])
        self._tool = view.add_tool_call(
            "Read sales.csv",
            kind="read",
            input='{"path": "/data/sales.csv", "rows": 5}',
            locations=[("/data/sales.csv", 1)],
        )
        view.update_tool_call(
            self._tool,
            status="completed",
            output="price,qty,region\n12.5,4,north\n9.0,,south\n…",
        )
        edit = view.add_tool_call("Edit clean.py", kind="edit", status="failed")
        view.update_tool_call(
            edit,
            diff="@@ -1,2 +1,2 @@\n-df = load(p)\n+df = load(p).dropna()\n df.info()",
        )
        permission = view.add_permission_request(
            "Run python clean.py?",
            [
                ("once", "Allow once", "allow_once"),
                ("always", "Always allow", "allow_always"),
                ("reject", "Reject", "reject_once"),
            ],
            description="The script writes sales_clean.csv.",
        )
        view.resolve_permission(permission, "once")
        self._message = self.view.add_message("assistant")
        self._chunks = _chunks(DEMO_ANSWER)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._step)
        self.submitted.connect(self._on_submitted)
        self.stop_requested.connect(self._stop)
        self.link_activated.connect(lambda url: print("link:", url))
        if stream:
            self.set_busy(True)
            self._timer.start()
        else:
            self.view.append_text(self._message, DEMO_ANSWER)
            self._done()

    def _step(self):
        try:
            chunk = next(self._chunks)
        except StopIteration:
            self._done()
            return
        self.view.append_text(self._message, chunk)

    def _stop(self):
        self.view.append_text(self._message, "\n\n*(stopped)*")
        self._done()

    def _done(self):
        self._timer.stop()
        self.view.finish(self._message)
        self.set_busy(False)
        self.view.set_plan([
            ("Read sales.csv", "completed", "high"),
            ("Find missing and negative values", "completed"),
            ("Propose a cleaning step", "in_progress"),
        ])
        self.set_suggestions(["Apply it", "Show the negative rows"])
        card = ChatCard(
            "Apply the cleaning step?",
            "Drops **3** rows with missing `qty` and adds a `total` column.",
            icon="mdi.table-edit",
        )
        card.add_action("Apply", lambda: card.set_resolved("Applied"), primary=True)
        card.add_action("Discard", lambda: card.set_resolved("Discarded"))
        self.view.add_card(card)

    def _on_submitted(self, text: str):
        self.view.add_message("user", text)
        msg = self.view.add_message("assistant")
        self._message = msg
        self._chunks = _chunks(
            f"You said: *{text}*. This is only a demo.\n\n" + DEMO_ANSWER
        )
        self.set_busy(True)
        self._timer.timeout.disconnect()
        self._timer.timeout.connect(self._step_plain)
        self._timer.start()

    def _step_plain(self):
        try:
            chunk = next(self._chunks)
        except StopIteration:
            self._timer.stop()
            self.view.finish(self._message)
            self.set_busy(False)
            return
        self.view.append_text(self._message, chunk)


def run():
    app = widgets.app()
    demo = ChatDemo()
    demo.resize(420, 760)
    demo.show()
    app.exec()


if __name__ == "__main__":
    run()
