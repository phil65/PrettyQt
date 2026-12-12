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
