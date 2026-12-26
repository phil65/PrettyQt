Since this library is huge, I will try to give an overview about some modules and mention some of the included "highlights".


- All setters and getters for Enum properties have an equivalent method taking a string:

```py
widget = QtWidgets.QComboBox()
widget.setSizeAdjustPolicy(widget.SizeAdjustPolicy.AdjustToContents)
```
becomes:

```py
widget = widgets.ComboBox()
widget.set_size_adjust_policy("content")
```

Everything is fully typed with Literals, so you should get a very nice IDE experience.

The same also applies to getters, with the rule that everything is prefixed with "get_" in order to avoid name collisions.

```py
assert widget.sizeAdjustPolicy() == widget.SizeAdjustPolicy.AdjustToContents
```
becomes
```py
assert widget.get_size_adjust_policy() == "content"
```

Note that these new setters and getters are "optional" to use. The "old" methods are still fully accessible. As a general rule, the library tries to be 100% "backwards-compatible".




Slicing:

A lot of QObjects fully support slicing via __getitem__.
To allow easy batch manipulation, the returned list can delegate method calls to all of its members.

## Some Examples:
```py
model = AVeryNiceTableModel()

# get indexes of first row:
indexes = model[:, 0]

# get indexes of very second column
indexes = model[:, ::2]

# batch operations:
# return list containing data from UserRole for given slice.
data = model[2:5, 1:10:2].data(constants.USER_ROLE)

# now we check out the same for widgets.
# lets say we have a HBoxLayout containing many items.

layout = widgets.HBoxLayout()
... # populate it with many widgets.

# Only show first 5 widgets.
layout[5:].set_visible(False)

# get a list containing the width of every 2nd widget in the layout.
widths = layout[::2].width()

# trigger a fade-in animation for first 3 widgets
layout[:3].fx.fade_in(duration=1000)
```


## Drawing attention and showing an edit state

These helpers take any `QWidget` (plain Qt classes, too):

```py
from prettyqt import animations, custom_widgets, widgets

# show the dock if closed, select its tab, activate it if floating,
# then focus its first field (or the given widget) on the next event-loop turn
widgets.activate_dock(params_dock, focus=True)
params_dock.activate()  # the same, as a DockWidget method

# a border in the highlight colour fades in and out (an overlay, no QGraphicsEffect)
animations.flash_attention(params_dock, pulses=2)
animations.flash_attention(button, mode="tint")  # tints the widget (FlashEffect)

# a message bar like KMessageWidget / GtkInfoBar, colours derived from the palette
bar = custom_widgets.InfoBar("Preview, not applied", kind="warning", icon=True)
bar.add_action("Apply", apply)
bar.add_action("Discard", discard)
bar.animated_show()

# a message panel over a view, e.g. while it has no data yet
overlay = custom_widgets.MessageOverlay(table_view)
overlay.show_message("Computing…", "1 000 000 rows", busy=True)
overlay.show_message("Failed", str(error), [("Retry", retry)], kind="error")
```


## Filtering a tree of commands

`custom_widgets.FilterTree` is a search field over grouped two-line rows (icon, title,
description), e.g. for a list of operations or tools. Every typed word must match
(title, description or keywords), matches are highlighted and the best one is selected;
disabled rows say why in the tooltip; a "recently used" group hides while searching.
Keys: Down / Up between field and tree, typing in the tree goes to the field, Enter
activates, Esc clears.

```py
from prettyqt import custom_widgets
from prettyqt.custom_widgets import FilterTreeGroup, FilterTreeItem

tree = custom_widgets.FilterTree(
    [
        ("Files", "mdi.file-outline", [
            FilterTreeItem("open", "Open…", "Open a file from disk", "mdi.folder-open"),
            FilterTreeItem("export", "Export as PDF", "Render all pages", "mdi.file-pdf-box",
                           keywords="print"),
        ]),
        FilterTreeGroup("Edit", [FilterTreeItem("undo", "Undo")], icon="mdi.pencil",
                        expanded=False),
    ],
    recent=["export"],
)
tree.item_activated.connect(run_command)          # item id
tree.blocked_item_activated.connect(show_reason)  # item id, reason
tree.set_disabled_reasons({"undo": "Nothing to undo"})
tree.set_matcher(custom_widgets.FuzzyMatcher())   # characters in order, like CommandPalette
```


## Chat

`custom_widgets.ChatWidget` is a conversation view (`ChatView`) above a prompt field
(`ChatInput`), for agent and assistant UIs. It knows no agent framework or model: a
backend feeds it through ids. Messages are Markdown (GitHub flavour: tables, task lists,
fenced code with Pygments highlighting and a "Copy" link per block), streamed text is
rendered at most ~25 times a second, links never navigate inside the view
(`link_activated`). Tool calls, thinking blocks, plans, permission requests and any
widget (e.g. Apply / Discard) are native cards between the messages.

```py
from prettyqt.custom_widgets import ChatCard, ChatWidget

chat = ChatWidget()
chat.submitted.connect(on_prompt)          # Enter sends, Shift+Enter: new line
chat.stop_requested.connect(cancel)        # the Send button is Stop while busy
view = chat.view
view.add_message("user", "Clean up the data")
chat.set_state("running")
msg = view.add_message("assistant")
view.append_text(msg, "Here is **what I found**…")   # streaming
view.finish(msg)
call = view.add_tool_call("Read sales.csv", kind="read", locations=["/data/sales.csv"])
view.update_tool_call(call, status="completed", output="3 rows")
view.set_plan([("Read the file", "completed"), ("Propose a step", "in_progress")])
request = view.add_permission_request(
    "Run clean.py?", [("once", "Allow once", "allow_once"), ("no", "Reject", "reject_once")]
)
view.permission_selected.connect(answer)   # (request id, option id)
card = ChatCard("Apply the cleaning step?", "Drops **3** rows")
card.add_action("Apply", apply, primary=True)
card.add_action("Discard", lambda: card.set_resolved("Discarded"))
view.add_card(card)
card.set_note("Another change is in the way")  # a note, the buttons stay
card.reopen()                                  # after set_resolved: the buttons again
chat.set_state("idle")
```

Demo: `python -m prettyqt.custom_widgets.chat`.

- Markdown: with the extra `markdown` (comrak, Rust) the text becomes HTML, styled by a
  palette-derived style sheet; without it Qt's own parser (md4c) is used and the document
  is styled afterwards. An unclosed code fence (while streaming) is shown as code.
- Texts from outside are shown as they are: HTML in Markdown is text, images are links, and
  names, titles and notes are plain text. A `PermissionCard` is plain text altogether.
  Cards show invisible and direction-changing characters as codes (`<U+202E>`).
- Mermaid: with the extra `mermaid` (merman + resvg-py), ```` ```mermaid ```` fences become
  diagrams once the fence is closed, rendered on a worker thread (the source is shown
  until then) and cached.
- The view follows new content while it is scrolled to the bottom; when the user scrolled
  up it keeps its place and shows "Jump to latest". After a width change only the visible
  entries are measured at once, the rest in idle passes, so long conversations resize
  fast.
- The entries map to the Agent Client Protocol's session updates: `append_text(id, chunk,
  role=...)` creates a message on its first chunk, `upsert_message` / `upsert_tool_call`
  take whole-message and tool call updates, `set_plan`, `add_permission_request`,
  `add_image` / `add_resource_link` (content blocks), `ChatWidget.set_state` (running /
  idle / requires_action), `set_commands` (slash commands), `set_suggestions`,
  `set_footer_text` (usage) and `set_title`.
- Translation: `ChatWidget(translate=gettext)` (also `ChatView` / `ChatInput`) passes the
  widgets' own texts through `translate`: role names, tool statuses and section
  headings, "Thinking…", the plan's title, "Cancelled", "Jump to latest", the "Copy"
  links, tooltips and placeholders. `chat.MESSAGES` lists these msgids for a message
  catalog. Texts the application passes (messages, titles, card texts and notes) are
  shown as given. `retranslate()` re-applies `translate` after a language change; a Qt
  `LanguageChange` event (a `QTranslator` installed) does it, too. A renderer's own
  `copy_text` wins over the translated "Copy".
- Placeholder: `ChatWidget.set_placeholder_text()` sets the input's placeholder, which
  stays across `set_state()` (None: the default "Message…", which follows
  `retranslate()`). While the state is "requires_action" the input says "Waiting for
  your answer above…" (translated); a `set_placeholder_text()` call during that state
  replaces this text until the next `set_state()` and keeps the base placeholder;
  `base=True` (for a language switch) sets the base placeholder in every state.

<figure markdown>
  ![Image title](../../images/chatwidget_light.png)
  ![Image title](../../images/chatwidget_dark.png)
  <figcaption>ChatWidget in a side dock, in a light and a dark palette</figcaption>
</figure>
