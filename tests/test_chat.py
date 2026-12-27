"""Tests for the chat widgets (`custom_widgets.chat`)."""

import contextlib
import gc
import weakref

import pytest

from prettyqt import debugging
from prettyqt.custom_widgets import chat
from prettyqt.custom_widgets.chat import (
    ChatCard,
    ChatInput,
    ChatView,
    ChatWidget,
    ComrakRenderer,
    QtMarkdownRenderer,
    RenderTheme,
    literaltext,
    mermaid,
)
from prettyqt.custom_widgets.chat.chatwidget import DEMO_ANSWER, ChatDemo
from prettyqt.qt import QtCore, QtGui, QtTest, QtWidgets


Key = QtCore.Qt.Key
MARKDOWN = """\
# Title

Some **bold**, ~~struck~~ and `inline` text, https://example.com and [a link](https://qt.io).

| a | b |
|---|--:|
| 1 | 2 |

- [x] done
- [ ] open
  - nested

> quoted

```python
def f():
    return 1
```

<b>raw html</b> ![img](https://example.com/x.png)
"""


def make_view(qtbot, width: int = 400, height: int = 500, **kwargs) -> ChatView:
    view = ChatView(**kwargs)
    qtbot.addWidget(view)
    view.resize(width, height)
    view.show()
    qtbot.waitExposed(view)
    return view


def theme() -> RenderTheme:
    app = QtWidgets.QApplication.instance()
    assert isinstance(app, QtWidgets.QApplication)
    return RenderTheme.from_palette(app.palette(), app.font())


def renderers() -> list:
    result: list = [QtMarkdownRenderer()]
    with contextlib.suppress(ImportError):
        result.append(ComrakRenderer(mermaid=False))
    return result


# --- rendering ---------------------------------------------------------------------


@pytest.mark.parametrize("renderer", renderers(), ids=lambda r: type(r).__name__)
def test_renderer_gfm(qapp, renderer):
    doc = QtGui.QTextDocument()
    blocks = renderer.render(doc, MARKDOWN, theme())
    assert blocks == ["def f():\n    return 1"]
    text = doc.toPlainText()
    assert "Title" in text
    assert "struck" in text
    assert "Copy" in text  # the code block's header line
    assert "https://example.com" in text
    tables = [f for f in doc.rootFrame().childFrames() if isinstance(f, QtGui.QTextTable)]
    assert tables  # the Markdown table (and, with comrak, the code block)
    hrefs = set()
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            if (fragment := it.fragment()).isValid():
                hrefs.add(fragment.charFormat().anchorHref())
            it += 1
        block = block.next()
    assert "chat-copy:0" in hrefs
    assert "https://qt.io" in hrefs


def test_comrak_specifics(qapp):
    renderer = pytest.importorskip("comrak") and ComrakRenderer(mermaid=False)
    html, blocks = renderer.to_html(MARKDOWN, theme())
    assert "☑" in html
    assert "☐" in html
    assert "&lt;b&gt;raw html&lt;/b&gt;" in html  # raw HTML is shown, not interpreted
    assert "<img" not in html  # remote images become links
    assert '<a href="https://example.com/x.png">img</a>' in html
    assert blocks == ["def f():\n    return 1"]


@pytest.mark.parametrize("renderer", renderers(), ids=lambda r: type(r).__name__)
def test_renderer_partial_fence(qapp, renderer):
    """An unclosed fence (streaming) is code up to the end, not Markdown."""
    doc = QtGui.QTextDocument()
    text = "Intro\n\n```python\ndef f():\n# not a heading"
    blocks = renderer.render(doc, text, theme())
    assert blocks == ["def f():\n# not a heading"]
    blocks = renderer.render(doc, "Intro\n\n``", theme())
    assert blocks == []
    renderer.render(doc, "", theme())


def test_highlight_cache(qapp):
    pytest.importorskip("comrak")
    renderer = ComrakRenderer(mermaid=False)
    code = "```python\nx = 1\n```\n"
    first, _ = renderer.to_html(code, theme())
    assert len(renderer._cache) == 1
    second, _ = renderer.to_html(code + "more text", theme())
    assert len(renderer._cache) == 1  # the closed block was not highlighted again
    assert first.split("</table>")[0] == second.split("</table>")[0]


def test_ends_in_open_fence():
    assert mermaid.ends_in_open_fence("```mermaid\ngraph TD")
    assert not mermaid.ends_in_open_fence("```mermaid\ngraph TD\n```")
    assert mermaid.ends_in_open_fence("~~~~\ncode\n~~~")  # a shorter fence does not close
    assert not mermaid.ends_in_open_fence("text\n````\n```\n````\n")
    assert not mermaid.ends_in_open_fence("    ```\nindented code")


# --- view: entries -------------------------------------------------------------------


def test_messages(qtbot):
    view = make_view(qtbot)
    user = view.add_message("user", "Hello *there*")
    answer = view.add_message("assistant", "**Hi**", name="Bot")
    assert view.get_ids() == [user, answer]
    assert view.get_role(user) == "user"
    assert view.get_text(answer) == "**Hi**"
    message = view.get_widget(user)
    assert isinstance(message, chat.ChatMessageWidget)
    assert not message.browser.is_markdown_enabled()  # user text is plain text
    assert message.browser.toPlainText() == "Hello *there*"
    assert view.get_widget(answer).browser.toPlainText().strip() == "Hi"
    assert view.get_widget(answer).get_name() == "Bot"
    with pytest.raises(ValueError, match="Duplicate"):
        view.add_message("user", id=user)
    with pytest.raises(ValueError, match="Invalid role"):
        view.add_message("robot")  # ty: ignore[invalid-argument-type]
    with pytest.raises(KeyError):
        view.append_text("nope", "x")
    view.remove(user)
    assert view.get_ids() == [answer]
    view.clear()
    assert len(view) == 0


def test_streaming_is_throttled(qtbot):
    view = make_view(qtbot, renderer=QtMarkdownRenderer())
    view.set_render_rate(20)
    msg = view.add_message("assistant")
    browser = view.get_widget(msg).browser
    for i in range(200):
        view.append_text(msg, f"word{i} ")
    assert view.is_streaming(msg)
    assert browser.render_count == 0  # nothing rendered synchronously
    assert view.get_text(msg).startswith("word0 word1")
    qtbot.waitUntil(lambda: browser.render_count >= 1, timeout=2000)
    assert browser.render_count <= 2  # noqa: PLR2004  # one render for 200 chunks
    assert "word199" in browser.toPlainText()
    view.append_text(msg, "\n\nend")
    view.finish(msg)
    assert not view.is_streaming(msg)
    assert browser.toPlainText().endswith("end")


def test_streaming_partial_fence(qtbot):
    view = make_view(qtbot)
    msg = view.add_message("assistant")
    view.append_text(msg, "Look:\n\n```python\nimport os\nprint(")
    view.flush()
    assert view.get_widget(msg).browser.get_code_blocks() == ["import os\nprint("]
    view.append_text(msg, "1)\n```\n\nDone.")
    view.finish(msg)
    assert view.get_widget(msg).browser.get_code_blocks() == ["import os\nprint(1)"]


def test_append_text_creates_and_upsert(qtbot):
    view = make_view(qtbot)
    view.append_text("m1", "Hel", role="assistant")
    view.append_text("m1", "lo", role="assistant")
    view.append_text("t1", "hmm", role="thinking")
    assert view.get_text("m1") == "Hello"
    assert isinstance(view.get_widget("t1"), chat.ThinkingBlock)
    view.upsert_message("m1", "assistant", "Replaced")
    view.upsert_message("u1", "user", "New")
    view.finish_all()
    assert view.get_text("m1") == "Replaced"
    assert view.get_ids() == ["m1", "t1", "u1"]
    assert not view.is_streaming("m1")
    assert view.get_widget("t1").header.text() == "Thought"


def test_thinking_block(qtbot):
    view = make_view(qtbot)
    thinking = view.add_thinking()
    view.append_text(thinking, "first line\nsecond line")
    block = view.get_widget(thinking)
    assert isinstance(block, chat.ThinkingBlock)
    view.flush()
    assert block.header.text() == "Thinking…"
    assert not block.is_expanded()
    assert block.preview.get_full_text() == "second line"
    view.finish(thinking)
    block.set_expanded(True)
    assert block.browser.isVisibleTo(block)
    assert block.header.text().startswith("Thought")


def test_tool_call(qtbot):
    view = make_view(qtbot)
    links = []
    view.link_activated.connect(links.append)
    call = view.add_tool_call(
        "Read data.csv", "call-1", kind="read", input='{"path": "/tmp/data.csv"}'
    )
    card = view.get_widget(call)
    assert isinstance(card, chat.ToolCallCard)
    assert card.get_status() == "running"
    assert card.toggle.isEnabled()
    view.update_tool_call(
        call,
        status="completed",
        output="a,b\n1,2",
        locations=[("/tmp/data.csv", 3), "/tmp/other.csv"],
    )
    view.update_tool_call(call, append_output="\n3,4")
    view.update_tool_call(call, diff="@@ -1 +1 @@\n-a\n+b")
    assert card.get_status() == "done"
    assert card.status_label.text() == "Done"
    assert card.get_output() == "a,b\n1,2\n3,4"
    assert card.get_locations() == [("/tmp/data.csv", 3), ("/tmp/other.csv", None)]
    assert "data.csv:3" in card.locations_label.text()
    card.locations_label.linkActivated.emit("file:///tmp/data.csv#L3")
    assert links == ["file:///tmp/data.csv#L3"]
    view.update_tool_call(call, status="in_progress")
    assert card.get_status() == "running"
    view.update_tool_call(call, status="_custom_state")
    assert card.status_label.text() == "Custom state"
    assert not card.is_expanded()
    left = QtCore.Qt.MouseButton.LeftButton
    QtTest.QTest.mouseClick(card, left, pos=QtCore.QPoint(80, 8))
    assert card.is_expanded()
    assert card.diff_text.isVisibleTo(card)
    assert "```diff" in card.to_markdown()
    view.upsert_tool_call("call-2", "Search", kind="search", status="pending")
    view.upsert_tool_call("call-2", status="failed")
    assert view.get_widget("call-2").get_status() == "failed"
    with pytest.raises(TypeError):
        view.append_text(call, "x")


def test_cards_and_permission(qtbot):
    view = make_view(qtbot)
    applied = []
    card = ChatCard("Apply the filter?", "Keeps **120** rows")
    card.add_action("Apply", lambda: applied.append(True), primary=True)
    card.add_action("Discard")
    card_id = view.add_card(card)
    foreign = QtWidgets.QLabel("plain widget")
    foreign_id = view.add_card(foreign)
    view.flush()
    assert view.get_ids() == [card_id, foreign_id]
    assert card.height() > 40  # noqa: PLR2004
    assert foreign.isVisible()
    card.buttons[0].click()
    assert applied == [True]
    card.set_resolved("Applied")
    assert card.is_resolved()
    assert not card.buttons[0].isVisibleTo(card)

    answers = []
    view.permission_selected.connect(lambda *args: answers.append(args))
    request = view.add_permission_request(
        "Run tests?",
        [("once", "Allow once", "allow_once"), {"option_id": "no", "name": "Reject"}],
        description="`pytest -q`",
    )
    permission = view.get_widget(request)
    assert isinstance(permission, chat.PermissionCard)
    permission.buttons[0].click()
    assert answers == [(request, "once")]
    assert permission.get_selected() == "once"
    permission.buttons[1].click()  # resolved: no second answer
    assert answers == [(request, "once")]
    other = view.add_permission_request("Delete?", [("yes", "Yes", "allow_once")])
    view.resolve_permission(other)
    assert view.get_widget(other).is_cancelled()
    assert answers == [(request, "once")]


def test_plan(qtbot):
    view = make_view(qtbot)
    plan = view.set_plan([("Read", "completed", "high"), "Write"])
    card = view.get_widget(plan)
    assert isinstance(card, chat.PlanCard)
    assert card.progress_label.text() == "1 / 2"
    items = [chat.PlanItem("Read", "completed"), chat.PlanItem("Write", "completed")]
    view.set_plan(items)
    assert view.get_ids() == [plan]  # updated in place
    assert card.progress_label.text() == "2 / 2"
    view.set_plan(markdown="1. one\n2. two")
    assert card.browser.isVisibleTo(card)
    assert "1. one" in card.to_markdown()


def test_attachments(qtbot):
    view = make_view(qtbot)
    links = []
    view.link_activated.connect(links.append)
    msg = view.add_message("user", "see attached")
    image = QtGui.QImage(400, 200, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor("red"))
    view.add_image(msg, image, name="red.png")
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    view.add_image(msg, bytes(buffer.data()))
    view.add_resource_link(msg, "file:///tmp/a.txt", "a.txt")
    widget = view.get_widget(msg)
    assert [kind for kind, _ in widget.attachments] == ["image", "image", "link"]
    thumbnail = widget.findChild(QtWidgets.QLabel, "chat_message_image_0")
    assert thumbnail.pixmap().width() == 240  # noqa: PLR2004
    chip = widget.findChild(QtWidgets.QToolButton, "chat_message_link_2")
    chip.click()
    assert links == ["file:///tmp/a.txt"]


def test_links_and_copy(qtbot):
    view = make_view(qtbot)
    links, copied = [], []
    view.link_activated.connect(links.append)
    view.copied.connect(copied.append)
    msg = view.add_message("assistant", "[x](https://qt.io)\n\n```\ncode here\n```")
    browser = view.get_widget(msg).browser
    browser.anchorClicked.emit(QtCore.QUrl("https://qt.io"))
    assert links == ["https://qt.io"]
    browser.anchorClicked.emit(QtCore.QUrl("chat-copy:0"))
    assert copied == ["code here"]
    clipboard = QtGui.QGuiApplication.clipboard()
    assert clipboard.text() == "code here"
    view.get_widget(msg).copy_button.click()
    assert copied[-1] == "[x](https://qt.io)\n\n```\ncode here\n```"
    assert links == ["https://qt.io"]  # copying never navigates
    assert browser.loadResource(
        QtGui.QTextDocument.ResourceType.ImageResource.value,
        QtCore.QUrl("https://example.com/x.png"),
    ).isNull()  # never loads remote resources


def test_to_markdown(qtbot):
    view = make_view(qtbot)
    view.add_message("user", "Hi")
    view.add_tool_call("ls", status="done", output="a.txt")
    text = view.to_markdown()
    assert "**You:**\n\nHi" in text
    assert "*Tool call: ls (Done)*" in text


# --- view: layout and scrolling -------------------------------------------------------


def fill(view: ChatView, n: int = 40):
    for i in range(n):
        text = f"Message {i}: some text which wraps in a narrow view\n\nwith *two* lines"
        view.add_message("assistant" if i % 2 else "user", text)


def test_follows_bottom_and_jump_button(qtbot):
    view = make_view(qtbot, height=300)
    fill(view)
    view.flush()
    bar = view.verticalScrollBar()
    assert bar.maximum() > 0
    assert bar.value() == bar.maximum()
    assert view.is_following()
    assert not view.jump_button.isVisible()
    msg = view.add_message("assistant")
    view.append_text(msg, "streaming text " * 30)
    view.flush()
    assert bar.value() == bar.maximum()  # followed the new content

    # the user scrolls up: the view stays put and offers to jump
    bar.setValue(bar.maximum() // 2)
    assert not view.is_following()
    assert view.jump_button.isVisible()
    value = bar.value()
    view.append_text(msg, "more " * 100)
    view.flush()
    assert bar.value() == value
    assert bar.value() < bar.maximum()
    view.jump_button.click()
    assert view.is_following()
    assert bar.value() == bar.maximum()
    assert not view.jump_button.isVisible()


def test_wheel_scrolls_the_view(qtbot):
    view = make_view(qtbot, height=300)
    fill(view)
    view.flush()
    bar = view.verticalScrollBar()
    browser = view.get_widget(view.get_ids()[-1]).browser
    value = bar.value()
    pos = QtCore.QPointF(10, 5)
    event = QtGui.QWheelEvent(
        pos,
        browser.mapToGlobal(pos),
        QtCore.QPoint(0, 0),
        QtCore.QPoint(0, 120),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
        QtCore.Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QtWidgets.QApplication.sendEvent(browser.viewport(), event)
    # ignored: Qt passes a real (spontaneous) wheel event on to the parents
    assert not event.isAccepted()
    event.accept()
    QtWidgets.QApplication.sendEvent(view.viewport(), event)
    assert bar.value() < value


def test_lazy_relayout_on_resize(qtbot):
    view = make_view(qtbot, width=500, height=300)
    fill(view, 60)
    view.flush()
    column = view._column
    heights = [view.get_widget(i).height() for i in view.get_ids()]
    view.resize(250, 300)
    QtWidgets.QApplication.processEvents()
    last = view.get_widget(view.get_ids()[-1])
    assert column.is_measured(last)  # visible entries right away
    qtbot.waitUntil(lambda: column.pending_count() == 0, timeout=5000)
    narrow = [view.get_widget(i).height() for i in view.get_ids()]
    assert sum(narrow) > sum(heights)  # text wraps more
    bar = view.verticalScrollBar()
    assert bar.value() == bar.maximum()  # still at the bottom
    tops = [view.get_widget(i).y() for i in view.get_ids()]
    assert tops == sorted(tops)
    for a, b in zip(view.get_ids(), view.get_ids()[1:], strict=False):
        assert view.get_widget(a).geometry().bottom() < view.get_widget(b).y()


def test_keeps_position_when_scrolled_up(qtbot):
    view = make_view(qtbot, width=500, height=300)
    fill(view, 60)
    view.flush()
    target = view.get_ids()[30]
    view.scroll_to(target)
    assert not view.is_following()
    top = view.get_widget(target).y() - view.verticalScrollBar().value()
    view.resize(300, 300)
    qtbot.waitUntil(lambda: view._column.pending_count() == 0, timeout=5000)
    new_top = view.get_widget(target).y() - view.verticalScrollBar().value()
    assert abs(new_top - top) <= 30  # noqa: PLR2004  # the anchor entry stays in place


def test_no_layout_warnings(qtbot):
    demo = ChatDemo(stream=False)
    qtbot.addWidget(demo)
    for size in ((360, 700), (900, 700)):
        demo.resize(*size)
        demo.show()
        qtbot.waitExposed(demo)
        demo.view.flush()
        _lines, warnings = debugging.inspect_tree(demo)
        assert warnings == []


def test_palette_change_rerenders(qtbot):
    view = make_view(qtbot)
    msg = view.add_message("assistant", "```python\nx = 1\n```")
    browser = view.get_widget(msg).browser
    light = browser.theme()
    palette = QtGui.QPalette(view.palette())
    for role in (QtGui.QPalette.ColorRole.Base, QtGui.QPalette.ColorRole.Window):
        palette.setColor(role, QtGui.QColor(30, 30, 30))
    palette.setColor(QtGui.QPalette.ColorRole.Text, QtGui.QColor(230, 230, 230))
    view.setPalette(palette)
    assert browser.theme().dark
    assert browser.theme() != light


# --- input ---------------------------------------------------------------------------


def test_input_enter_and_busy(qtbot):
    widget = ChatInput(placeholder_text="Ask…")
    qtbot.addWidget(widget)
    widget.show()
    sent, stops = [], []
    widget.submitted.connect(sent.append)
    widget.stop_requested.connect(lambda: stops.append(True))
    assert widget.get_placeholder_text() == "Ask…"
    assert not widget.button.isEnabled()  # nothing to send
    QtTest.QTest.keyClicks(widget.edit, "line one")
    shift = QtCore.Qt.KeyboardModifier.ShiftModifier
    QtTest.QTest.keyClick(widget.edit, Key.Key_Return, shift)
    QtTest.QTest.keyClicks(widget.edit, "line two")
    assert widget.get_text() == "line one\nline two"
    assert widget.edit.height() > widget.edit.fontMetrics().lineSpacing() * 2
    QtTest.QTest.keyClick(widget.edit, Key.Key_Return)
    assert sent == ["line one\nline two"]
    assert widget.get_text() == ""
    widget.set_busy(True)
    QtTest.QTest.keyClicks(widget.edit, "next")
    QtTest.QTest.keyClick(widget.edit, Key.Key_Return)
    assert sent == ["line one\nline two"]  # busy: Enter does not send
    assert widget.get_text() == "next"
    widget.button.click()
    assert stops == [True]
    widget.set_busy(False)
    widget.setEnabled(False)
    assert not widget.submit()
    widget.setEnabled(True)
    widget.button.click()
    assert sent[-1] == "next"


def test_input_commands(qtbot):
    widget = ChatInput()
    qtbot.addWidget(widget)
    widget.show()
    widget.set_commands({"plot": "Plot a column", "clear": "Clear"})
    assert widget.get_commands() == ["plot", "clear"]
    widget.set_text("/pl")
    assert widget.completer.completionCount() == 1
    assert widget.completer.currentCompletion() == "/plot"
    widget._insert_command("/plot")
    assert widget.get_text() == "/plot "
    widget.set_commands(["a", ("b", "desc")])
    assert widget.get_commands() == ["a", "b"]


def test_chat_widget(qtbot):
    widget = ChatWidget()
    qtbot.addWidget(widget)
    widget.show()
    sent, suggested = [], []
    widget.submitted.connect(sent.append)
    widget.suggestion_activated.connect(suggested.append)
    widget.view.append_text("m", "streaming", role="assistant")
    widget.set_state("running")
    assert widget.is_busy()
    widget.set_state("requires_action")
    assert "Waiting" in widget.input.get_placeholder_text()
    widget.set_state("idle")
    assert not widget.is_busy()
    assert not widget.view.is_streaming("m")
    widget.set_title("Session")
    assert widget.title_label.isVisible()
    widget.set_suggestions(["Do it", "Explain"])
    assert widget.get_suggestions() == ["Do it", "Explain"]
    widget.suggestions.findChild(QtWidgets.QToolButton, "chat_suggestion_1").click()
    assert suggested == ["Explain"]
    assert widget.input.get_text() == "Explain"
    widget.input.submit()
    assert sent == ["Explain"]
    widget.set_suggestions([])
    assert not widget.suggestions.isVisible()
    widget.set_footer_text("1k tokens")
    assert widget.footer_label.isVisible()


def test_demo_streams(qtbot):
    demo = ChatDemo()
    qtbot.addWidget(demo)
    demo.show()
    assert demo.is_busy()
    qtbot.waitUntil(lambda: not demo.is_busy(), timeout=20000)
    assert demo.view.get_text(demo._message) == DEMO_ANSWER
    assert isinstance(demo.view.get_widget(demo.view.get_ids()[-1]), ChatCard)


# --- mermaid --------------------------------------------------------------------------


@pytest.mark.skipif(not mermaid.is_available(), reason="needs the extra 'mermaid'")
def test_mermaid_diagram(qtbot):
    pytest.importorskip("comrak")
    view = make_view(qtbot, renderer=ComrakRenderer())
    source = "flowchart LR\n    A[start] --> B[end]"
    msg = view.add_message("assistant")
    view.append_text(msg, f"Diagram:\n\n```mermaid\n{source}")
    view.flush()
    browser = view.get_widget(msg).browser
    assert "<img" not in browser.toHtml()  # the fence is open: still code
    view.append_text(msg, "\n```\n\nbroken:\n\n```mermaid\nnot a diagram\n```\n")
    view.finish(msg)
    cache = mermaid.get_cache()
    assert cache.wait(30)
    qtbot.waitUntil(lambda: "mermaid:" in browser.toHtml(), timeout=5000)
    url = cache.url_for(source, theme().mermaid_theme)
    image = cache.get_image(url)
    assert image is not None
    assert not image.isNull()
    assert "Mermaid:" in browser.toPlainText()  # the broken one shows its error
    assert browser.get_code_blocks() == [source, "not a diagram"]


# --- review regressions -------------------------------------------------------------


def test_upsert_tool_call_fields(qtbot):
    view = make_view(qtbot)
    view.upsert_tool_call("c1", "Edit", diff="@@ -1 +1 @@\n-a\n+b", expanded=True)
    card = view.get_widget("c1")
    assert card.get_status() == "pending"
    assert card.get_diff().endswith("+b")
    assert card.is_expanded()
    view.upsert_tool_call("c2", "Run", append_output="line\n", status="in_progress")
    view.upsert_tool_call("c2", append_output="more\n", expanded=False)
    assert view.get_widget("c2").get_output() == "line\nmore\n"
    assert view.get_widget("c2").get_title() == "Run"


def test_tool_card_initial_state(qtbot):
    view = make_view(qtbot)
    empty = view.get_widget(view.add_tool_call("Ping"))
    assert not empty.toggle.isEnabled()  # nothing to show
    opened = view.get_widget(view.add_tool_call("Read", input="{}", expanded=True))
    assert opened.toggle.arrowType() == QtCore.Qt.ArrowType.DownArrow
    assert opened.input_text.isVisibleTo(opened)
    assert not opened.output_text.isVisibleTo(opened)
    assert not opened.diff_text.isVisibleTo(opened)


def test_shrinking_above_keeps_scrolled_up(qtbot):
    view = make_view(qtbot, width=400, height=300)
    tall = view.add_tool_call(
        "tall", output="\n".join(map(str, range(12))), expanded=True
    )
    fill(view, 40)
    view.flush()
    view.scroll_to(view.get_ids()[20])
    assert not view.is_following()
    view.get_widget(tall).set_expanded(False)
    view.flush()
    assert not view.is_following()
    assert view.jump_button.isVisible()


def test_suggestions_replace_at_once(qtbot):
    widget = ChatWidget()
    qtbot.addWidget(widget)
    widget.set_suggestions(["A", "B"])
    widget.set_suggestions(["C"])
    assert widget.get_suggestions() == ["C"]


def test_footer_color_does_not_fade(qtbot):
    widget = ChatWidget()
    qtbot.addWidget(widget)
    role = QtGui.QPalette.ColorRole.WindowText
    widget.set_footer_text("1k")
    first = widget.footer_label.palette().color(role)
    for i in range(10):
        widget.set_footer_text(f"{i}k")
    assert widget.footer_label.palette().color(role) == first


def test_plan_markdown_while_hidden(qtbot):
    view = ChatView()
    qtbot.addWidget(view)
    view.set_plan(["a", "b"])
    view.set_plan(markdown="1. Inspect\n2. Fix")  # never shown
    assert "1. Inspect" in view.to_markdown()
    card = view.get_widget("plan")
    assert card.findChild(QtWidgets.QLabel, "chat_plan_item_1") is None or not (
        card.findChild(QtWidgets.QLabel, "chat_plan_item_1").isVisibleTo(card)
    )


def test_no_local_files_loaded(qtbot, tmp_path):
    view = make_view(qtbot)
    image = QtGui.QImage(10, 10, QtGui.QImage.Format.Format_RGB32)
    path = tmp_path / "secret.png"
    image.save(str(path))
    msg = view.add_message("assistant", f"![x]({path}) ![y](secret.png)")
    browser = view.get_widget(msg).browser
    kind = QtGui.QTextDocument.ResourceType.ImageResource.value
    assert browser.loadResource(kind, QtCore.QUrl(str(path))).isNull()
    assert browser.loadResource(kind, QtCore.QUrl("secret.png")).isNull()


def test_browser_margins_in_height(qapp):
    browser = chat.MessageBrowser()
    browser.set_message_text("word " * 50)
    plain = browser.heightForWidth(300)
    browser.setContentsMargins(18, 0, 0, 4)
    browser.render()
    margins = browser.contentsMargins()  # some styles (macOS) override them
    assert browser.heightForWidth(300) >= plain + margins.top() + margins.bottom()


def test_thinking_text_not_clipped(qtbot):
    view = make_view(qtbot, width=300)
    thinking = view.add_thinking("line of reasoning " * 30)
    view.finish(thinking)
    block = view.get_widget(thinking)
    block.set_expanded(True)
    view.flush()
    browser = block.browser
    assert browser.height() >= browser.heightForWidth(browser.width())
    assert browser.document().textWidth() == browser.viewport().width()


def test_freed_by_reference_counting(qtbot):
    """No reference cycles: a dropped view is freed at once, not by a GC run later."""

    def full_view() -> ChatView:
        view = ChatView()
        view.add_message("user", "hi")
        msg = view.add_message("assistant", "```py\nx = 1\n```")
        view.add_resource_link(msg, "file:///tmp/x.txt")
        view.add_tool_call("t", output="out")
        view.add_thinking("hmm")
        view.set_plan(["a"])
        view.add_permission_request("p", [("a", "A", "allow_once")])
        card = ChatCard("c")
        card.add_action("x")
        view.add_card(card)
        return view

    for factory in (full_view, ChatWidget, lambda: ChatDemo(stream=False)):
        gc.disable()
        try:
            widget = factory()
            widget.show()
            QtWidgets.QApplication.processEvents()
            ref = weakref.ref(widget)
            del widget
            assert ref() is None
        finally:
            gc.enable()


# --- translation ---------------------------------------------------------------------


class FakeTranslator:
    """Prefixes every text with the language; records the msgids it was given."""

    def __init__(self, language: str = "de"):
        self.language = language
        self.calls: list[str] = []

    def __call__(self, text: str) -> str:
        self.calls.append(text)
        return f"[{self.language}] {text}"


def test_messages_list():
    assert chat.MESSAGES
    assert len(set(chat.MESSAGES)) == len(chat.MESSAGES)
    assert all(isinstance(m, str) and m for m in chat.MESSAGES)
    for text in ("Thinking…", "Jump to latest", "Copy", "Cancelled", "You", "Message…"):
        assert text in chat.MESSAGES


def test_translate_and_retranslate(qtbot):
    tr = FakeTranslator()
    widget = ChatWidget(translate=tr, renderer=QtMarkdownRenderer())
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    widget.show()
    view = widget.view
    user = view.add_message("user", "hi")
    named = view.add_message("assistant", "```py\nx = 1\n```", name="Bot")
    thinking = view.add_thinking("hmm")
    tool = view.add_tool_call("Read a.csv", kind="read", input="{}", status="completed")
    plan = view.set_plan([("Read", "in_progress", "high"), "Write"])
    asked = view.add_permission_request("Run?", [("once", "Allow once", "allow_once")])
    cancelled = view.add_permission_request("Delete?", [("y", "Yes", "allow_once")])
    view.resolve_permission(asked, "once")
    view.resolve_permission(cancelled)
    card = ChatCard("Apply?")
    view.add_card(card)
    widget.set_state("requires_action")
    view.flush()

    def check(lang: str):
        message = view.get_widget(user)
        assert message.get_name() == f"[{lang}] You"
        assert message.copy_button.toolTip() == f"[{lang}] Copy message"
        assert view.get_widget(named).get_name() == "Bot"  # given names stay
        assert f"[{lang}] Copy" in view.get_widget(named).browser.toPlainText()
        assert view.get_widget(thinking).header.text() == f"[{lang}] Thinking…"
        call = view.get_widget(tool)
        assert call.status_label.text() == f"[{lang}] Done"
        assert call.toggle.toolTip() == f"[{lang}] Show input and output"
        assert call.input_label.text() == f"[{lang}] Input"
        assert call.kind_icon.toolTip() == f"[{lang}] Read"
        assert call.get_title() == "Read a.csv"
        plan_card = view.get_widget(plan)
        assert plan_card.get_title() == f"[{lang}] Plan"
        assert plan_card.progress_label.text() == f"[{lang}] 0 / 2"
        tooltip = plan_card.findChild(QtWidgets.QLabel, "chat_plan_item_0").toolTip()
        assert tooltip == f"[{lang}] [{lang}] In progress, [{lang}] high priority"
        assert view.get_widget(asked).get_note() == f"[{lang}] ✓ Allow once"
        assert view.get_widget(cancelled).get_note() == f"[{lang}] Cancelled"
        assert view.jump_button.text() == f"[{lang}] Jump to latest"
        assert widget.input.get_placeholder_text() == (
            f"[{lang}] Waiting for your answer above…"
        )
        assert widget.input.button.toolTip() == f"[{lang}] Stop"

    check("de")
    assert card.get_translate() is tr  # inherited from the view
    assert set(tr.calls) <= set(chat.MESSAGES)
    tr.language = "fr"
    widget.retranslate()
    check("fr")
    tr.language = "es"
    view.get_widget(named).retranslate()  # an entry on its own: its "Copy" links, too
    assert "[es] Copy" in view.get_widget(named).browser.toPlainText()
    tr.language = "it"
    QtWidgets.QApplication.sendEvent(
        widget, QtCore.QEvent(QtCore.QEvent.Type.LanguageChange)
    )
    check("it")
    widget.set_state("idle")
    assert widget.input.get_placeholder_text() == "[it] Message…"
    assert widget.input.button.toolTip().startswith("[it] Send")
    view.finish(thinking)
    assert view.get_widget(thinking).header.text() == "[it] Thought"
    assert "[it] Tool call: Read a.csv ([it] Done)" in view.to_markdown()
    assert set(tr.calls) <= set(chat.MESSAGES)


def test_placeholder_sticks_across_states(qtbot):
    widget = ChatWidget(placeholder_text="Ask (en)")
    qtbot.addWidget(widget)
    assert widget.get_placeholder_text() == "Ask (en)"
    widget.set_placeholder_text("Frag (de)")  # e.g. after a language switch
    for state in ("running", "idle", "unknown"):
        widget.set_state(state)
        assert widget.get_placeholder_text() == "Frag (de)"
    widget.set_state("requires_action")  # the state's own text while it lasts
    assert widget.get_placeholder_text() == "Waiting for your answer above…"
    widget.set_state("running")
    assert widget.get_placeholder_text() == "Frag (de)"
    # a call while waiting replaces the waiting text for this state only
    widget.set_state("requires_action")
    widget.set_placeholder_text("Warte auf deine Antwort")
    assert widget.get_placeholder_text() == "Warte auf deine Antwort"
    widget.retranslate()
    assert widget.get_placeholder_text() == "Warte auf deine Antwort"
    widget.set_placeholder_text(None)  # back to the waiting text
    assert widget.get_placeholder_text() == "Waiting for your answer above…"
    widget.set_placeholder_text("")
    assert widget.get_placeholder_text() == ""
    widget.set_state("idle")
    assert widget.get_placeholder_text() == "Frag (de)"
    widget.set_state("requires_action")  # the override did not outlive its state
    assert widget.get_placeholder_text() == "Waiting for your answer above…"
    widget.set_placeholder_text("Ask (fr)", base=True)  # language switch while waiting
    assert widget.get_placeholder_text() == "Waiting for your answer above…"
    widget.set_state("running")
    assert widget.get_placeholder_text() == "Ask (fr)"


def test_default_placeholder_follows_retranslate(qtbot):
    tr = FakeTranslator()
    widget = ChatWidget(translate=tr, renderer=QtMarkdownRenderer())
    qtbot.addWidget(widget)
    assert widget.get_placeholder_text() == "[de] Message…"
    widget.set_placeholder_text("Own text")
    widget.set_state("running")
    tr.language = "fr"
    widget.retranslate()
    assert widget.get_placeholder_text() == "Own text"  # given texts stay as given
    widget.set_placeholder_text(None)
    widget.set_state("idle")
    assert widget.get_placeholder_text() == "[fr] Message…"
    tr.language = "it"
    QtWidgets.QApplication.sendEvent(
        widget, QtCore.QEvent(QtCore.QEvent.Type.LanguageChange)
    )
    assert widget.get_placeholder_text() == "[it] Message…"
    widget.set_state("requires_action")
    tr.language = "es"
    widget.retranslate()
    assert widget.get_placeholder_text() == "[es] Waiting for your answer above…"
    widget.set_state("idle")
    assert widget.get_placeholder_text() == "[es] Message…"


def test_untranslated_defaults_and_own_copy_text(qtbot):
    view = make_view(qtbot, renderer=QtMarkdownRenderer(copy_text="Kopieren"))
    msg = view.add_message("assistant", "```py\nx = 1\n```")
    plan = view.set_plan(["a"])
    assert view.get_widget(msg).get_name() == "Assistant"
    assert "Kopieren" in view.get_widget(msg).browser.toPlainText()
    assert view.get_widget(plan).get_title() == "Plan"
    view.set_plan(["a"], title="Steps")
    assert view.get_widget(plan).get_title() == "Steps"
    renderer = QtMarkdownRenderer(copy_text="")
    empty = view.add_message("assistant", "```py\nx = 1\n```")
    view.get_widget(empty).browser.set_renderer(renderer)
    assert "Copy" not in view.get_widget(empty).browser.toPlainText()
    widget = ChatInput(placeholder_text="")
    qtbot.addWidget(widget)
    assert widget.get_placeholder_text() == ""
    widget.set_placeholder_text(None)
    assert widget.get_placeholder_text() == "Message…"


def test_card_note_and_reopen(qtbot):
    view = make_view(qtbot)
    card = ChatCard("Agent changed a step")
    keep = card.add_action("Keep", primary=True)
    undo = card.add_action("Undo")
    hidden = card.add_action("Hidden")
    hidden.hide()
    view.add_card(card)
    card.set_note("A later change is in the way.")
    assert card.get_note() == "A later change is in the way."
    assert card.note_label.isVisibleTo(card)
    assert not card.is_resolved()
    assert keep.isEnabled()
    assert keep.isVisibleTo(card)
    card.set_note("")
    assert not card.note_label.isVisibleTo(card)

    undo.setEnabled(False)
    card.set_resolved("Undone")
    assert card.is_resolved()
    assert card.get_note() == "Undone"
    assert not keep.isVisibleTo(card)
    card.set_resolved("Undone again")  # only the note changes
    card.reopen()
    assert not card.is_resolved()
    assert keep.isEnabled()
    assert keep.isVisibleTo(card)
    assert not undo.isEnabled()  # the state before set_resolved
    assert undo.isVisibleTo(card)
    assert hidden.isHidden()
    assert not card.note_label.isVisibleTo(card)
    card.set_resolved("Kept")
    card.reopen("Redone")
    assert card.get_note() == "Redone"
    assert keep.isEnabled()

    answers = []
    request = view.add_permission_request("Run?", [("once", "Allow once", "allow_once")])
    view.permission_selected.connect(lambda *args: answers.append(args))
    permission = view.get_widget(request)
    view.resolve_permission(request)
    assert permission.is_cancelled()
    assert permission.get_note() == "Cancelled"
    permission.reopen()
    assert not permission.is_cancelled()
    assert permission.get_selected() is None
    permission.buttons[0].click()
    assert answers == [(request, "once")]
    assert permission.get_note() == "✓ Allow once"
    permission.set_cancelled("Turn ended")
    assert permission.get_note() == "Turn ended"
    assert permission.get_selected() is None


@pytest.mark.parametrize("target", ["abc", "", "-1", "99", "1" * 5000, "²"])
def test_invalid_copy_link(qtbot, target):
    view = make_view(qtbot)
    copied, links = [], []
    view.copied.connect(copied.append)
    view.link_activated.connect(links.append)
    msg = view.add_message("assistant", f"[docs](chat-copy:{target})\n\n```\nx\n```")
    browser = view.get_widget(msg).browser
    browser._on_anchor(QtCore.QUrl(f"chat-copy:{target}"))
    assert browser._code_block_at(QtCore.QPoint(10, 8)) in (None, 99)
    assert copied == links == []


def test_qt_renderer_shows_html_as_text(qtbot):
    view = make_view(qtbot, renderer=QtMarkdownRenderer())
    msg = view.add_message("assistant", "Use List<T> for this.\n\n- item\n\nlast")
    text = view.get_widget(msg).browser.toPlainText()
    assert text == "Use List<T> for this.\nitem\nlast"


@pytest.mark.parametrize("renderer", [ComrakRenderer, QtMarkdownRenderer])
def test_local_images_are_links(qtbot, tmp_path, renderer):
    image = QtGui.QImage(60, 60, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor("red"))
    path = tmp_path / "local.png"
    image.save(str(path))
    url = QtCore.QUrl.fromLocalFile(str(path)).toString()
    view = make_view(qtbot, renderer=renderer())
    msg = view.add_message("assistant", f"a ![picture]({url}) b")
    browser = view.get_widget(msg).browser
    assert browser.toPlainText().strip() == "a picture b"
    # also when the document gets an image in another way
    browser.setHtml(f'<img src="{url}">')
    view.flush()
    shot = browser.grab().toImage()
    colors = {
        shot.pixelColor(x, y).name()
        for x in range(0, shot.width(), 5)
        for y in range(0, shot.height(), 5)
    }
    assert "#ff0000" not in colors


# --- texts from outside are shown as they are ---------------------------------------

HIDING_TEXTS = [
    "Runs ls <title> && rm -rf ~/work",
    "Runs ls <!-- && rm -rf ~/work -->",
    "deletes <workdir>. This cannot be undone.",
    "Runs ls <span style='color: white'>&& rm -rf ~/work</span>",
    "[//]: # (rm -rf ~/work)",
    "[ls](https://example.com/rm-rf)",
    "List<T> &amp; &lt;b&gt;",
]
OPTIONS = [("allow", "Allow", "allow_once"), ("reject", "Reject", "reject_once")]


def shown_text(label: QtWidgets.QLabel) -> str:
    """The text a plain text label shows, without the places added for wrapping."""
    assert label.textFormat() == QtCore.Qt.TextFormat.PlainText
    return label.text().replace("\u200b", "")


@pytest.mark.parametrize("text", HIDING_TEXTS)
def test_permission_shows_everything(qtbot, text):
    view = make_view(qtbot)
    card = view.get_widget(
        view.add_permission_request(text, [("a", text, "allow_once")], description=text)
    )
    assert card.text_label.toPlainText() == text
    assert shown_text(card.title_label) == text
    assert card.buttons[0].text().replace("&&", "&").replace("\n", " ") == text
    card.select("a")
    assert shown_text(card.note_label) == f"✓ {text}"
    assert card.get_text() == card.get_title() == text
    assert card.get_note() == f"✓ {text}"


@pytest.mark.parametrize(
    ("char", "code"),
    [
        ("\u202e", "<U+202E>"),  # right-to-left override
        ("\u2066", "<U+2066>"),  # isolate
        ("\u200b", "<U+200B>"),  # zero width space
        ("\u00ad", "<U+00AD>"),  # soft hyphen
        ("\u3164", "<U+3164>"),  # Hangul filler, a letter without a glyph
        ("\ufe0f", "<U+FE0F>"),  # variation selector without an emoji
        ("\U000e0041", "<U+E0041>"),  # tag character
        ("\u00a0", "<U+00A0>"),
        ("\u2028", "<U+2028>"),
        ("\x1b", "<U+001B>"),
        ("\r", "<U+000D>"),
    ],
)
def test_permission_shows_invisible_characters(qtbot, char, code):
    view = make_view(qtbot)
    text = f"rm a{char}b"
    card = view.get_widget(
        view.add_permission_request(text, [("a", text, "allow_once")], description=text)
    )
    shown = f"rm a{code}b"
    assert card.text_label.toPlainText() == shown
    assert shown_text(card.title_label) == shown
    assert card.buttons[0].text() == shown
    assert card.get_text() == text
    assert card.get_title() == text


@pytest.mark.parametrize(
    "text", ["a\n\tb c", "👩\u200d💻 ✔\ufe0f ❤\ufe0f\u200d🔥", "Größe → 5 €"]
)
def test_visible_characters_stay(text):
    assert literaltext.reveal_invisible(text) == text


def test_reveal_invisible_line_breaks():
    assert literaltext.reveal_invisible("a\r\nb") == "a\nb"
    assert literaltext.reveal_invisible("a\nb", one_line=True) == "a<U+000A>b"
    joiners = "\u200d" * 3
    assert literaltext.reveal_invisible(f"💻{joiners}💻") == f"💻{'<U+200D>' * 3}💻"


@pytest.mark.parametrize("font_size", [None, 18])
def test_permission_long_words_wrap(qtbot, font_size):
    view = make_view(qtbot, width=300, height=900 if font_size is None else 5000)
    if font_size is not None:
        font = view.font()
        font.setPixelSize(font_size)
        view.setFont(font)
    word = "x" * 300
    card = view.get_widget(
        view.add_permission_request(
            word, [("a", word, "allow_once"), *OPTIONS], description=word
        )
    )
    view.flush()
    label = card.title_label
    assert label.minimumSizeHint().width() <= label.width()
    line = label.fontMetrics().height()
    assert label.height() >= 5 * line
    assert card.text_label.document().idealWidth() <= card.text_label.width()
    assert all(b.sizeHint().width() <= b.width() for b in card.buttons)
    assert all(card.rect().contains(b.geometry()) for b in card.buttons)


def test_button_shows_ampersand(qtbot):
    view = make_view(qtbot)
    request = view.add_permission_request("Run?", [("a", "Allow a&b", "allow_once")])
    assert view.get_widget(request).buttons[0].text() == "Allow a&&b"


@pytest.mark.parametrize("text", HIDING_TEXTS)
def test_labels_are_plain_text(qtbot, text):
    view = make_view(qtbot, width=1200)
    tool = view.get_widget(view.add_tool_call(text, status=text))
    view.flush()
    assert shown_text(tool.title_label) == text
    assert tool.status_label.textFormat() == QtCore.Qt.TextFormat.PlainText
    message = view.get_widget(view.add_message("assistant", "x", name=text))
    assert shown_text(message.name_label) == text
    plan = view.get_widget(view.set_plan([text], title=text))
    assert shown_text(plan.title_label) == text
    card = ChatCard("", "x")
    view.add_card(card)
    card.set_note(text)
    assert shown_text(card.note_label) == text


def test_tooltips_are_plain_text(qtbot):
    text = "<img src='file:///x.png'>" + "a" * 40
    view = make_view(qtbot)
    tool = view.get_widget(view.add_tool_call(text, locations=[text]))
    message = view.get_widget(view.add_message("assistant", "x"))
    chip = message.add_resource_link(text, "a&b")
    assert chip.text() == "a&&b"
    for widget in (tool.title_label, tool.locations_label, chip):
        assert "<img" not in widget.toolTip()
        assert "&lt;img src=" in widget.toolTip()
    assert literaltext.tooltip_text("a & b") == "a & b"
    chat_widget = ChatWidget()
    qtbot.addWidget(chat_widget)
    chat_widget.set_suggestions([text])
    assert chat_widget.get_suggestions() == [text]


def test_tool_call_input_shows_invisible_characters(qtbot):
    view = make_view(qtbot)
    tool = view.get_widget(view.add_tool_call("Edit", input="ls \u202e rm"))
    tool.set_diff("+a\u200bb")
    assert tool.input_text.toPlainText() == "ls <U+202E> rm"
    assert tool.diff_text.toPlainText() == "+a<U+200B>b"
    assert (tool.get_input(), tool.get_diff()) == ("ls \u202e rm", "+a\u200bb")


@pytest.mark.parametrize("renderer", [ComrakRenderer, QtMarkdownRenderer])
def test_card_markdown_shows_html_as_text(qtbot, renderer):
    view = make_view(qtbot, renderer=renderer())
    card = ChatCard("Apply?", "Drops **3** List<T> rows\u202e. <!-- not this -->\n\nlast")
    view.add_card(card)
    shown = card.text_label.toPlainText().split("\n")
    assert [line.strip() for line in shown] == [
        "Drops 3 List<T> rows<U+202E>. <!-- not this -->",
        "last",
    ]


def test_card_link_activated_once(qtbot):
    view = make_view(qtbot)
    links = []
    view.link_activated.connect(links.append)
    card = ChatCard("Apply?", "[x](https://qt.io)")
    view.add_card(card)
    card.text_label.anchorClicked.emit(QtCore.QUrl("https://qt.io"))
    assert links == ["https://qt.io"]


@pytest.mark.parametrize("renderer", renderers(), ids=lambda r: type(r).__name__)
def test_adjacent_fenced_code_blocks_stay_separate(qapp, renderer):
    doc = QtGui.QTextDocument()
    md = '```python\nx = 1\n```\n```json\n{"a": 2}\n```\n'
    blocks = renderer.render(doc, md, theme())
    assert blocks == ["x = 1", '{"a": 2}']


def test_qt_markdown_highlight_non_bmp_offsets(qapp):
    """Non-BMP characters (surrogate pairs in UTF-16) must not shift highlighting."""
    doc = QtGui.QTextDocument()
    md = "```python\nx = '🎉🎉🎉'\nreturn 1\n```\n"
    QtMarkdownRenderer().render(doc, md, theme())
    fragments: list[tuple[str, int]] = []
    block = doc.begin()
    while block.isValid():
        if "return" in block.text():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                fragments.append((frag.text(), frag.charFormat().fontWeight()))
                it += 1
        block = block.next()
    assert fragments
    assert fragments[0] == ("return", QtGui.QFont.Weight.Bold)
