"""Tests for `custom_widgets.FilterTree`."""

from prettyqt import custom_widgets, debugging, gui
from prettyqt.custom_widgets import filtertree
from prettyqt.custom_widgets.filtertree import RECENT_ID, FilterTreeGroup, FilterTreeItem
from prettyqt.qt import QtCore, QtGui, QtTest, QtWidgets


Key = QtCore.Qt.Key


def make_tree(qtbot, **kwargs) -> custom_widgets.FilterTree:
    groups = [
        (
            "Rows",
            "mdi.table-row",
            [
                FilterTreeItem("filter", "Filter rows", "Keep rows matching a condition"),
                FilterTreeItem("sort", "Sort rows", "Order rows by values", "mdi.sort"),
                {
                    "id": "dedupe",
                    "title": "Drop duplicates",
                    "description": "Remove repeated rows",
                    "keywords": ["unique", "distinct"],
                },
            ],
        ),
        FilterTreeGroup(
            "Columns",
            [
                FilterTreeItem("rename", "Rename columns", "Give columns new names"),
                FilterTreeItem(
                    "split",
                    "Split column",
                    "Split text into several columns",
                    enabled=False,
                    disabled_reason="Needs a text column",
                ),
            ],
            icon="mdi.table-column",
            id="cols",
            expanded=False,
        ),
    ]
    tree = custom_widgets.FilterTree(groups, **kwargs)
    qtbot.addWidget(tree)
    tree.resize(320, 480)
    tree.show()
    tree.activateWindow()
    qtbot.waitUntil(tree.isActiveWindow)
    return tree


def test_build_and_groups(qtbot):
    tree = make_tree(qtbot)
    assert tree.visible_groups() == ["Rows", "cols"]
    assert tree.group_row("Rows").isExpanded()
    assert not tree.group_row("cols").isExpanded()
    assert tree.visible_ids() == ["filter", "sort", "dedupe", "rename", "split"]
    assert tree.get_item("dedupe").keyword_text == "unique distinct"
    assert repr(tree) == "FilterTree(2 groups, 5 items)"
    # the macOS style's focus frame sits around the focused field, outside its parent
    warnings = [w for w in debugging.inspect_tree(tree)[1] if w.widget != "QFocusFrame"]
    assert warnings == []


def test_every_word_must_match(qtbot):
    tree = make_tree(qtbot)
    tree.set_filter("rows sort")
    assert tree.visible_ids() == ["sort"]
    assert tree.search.text() == "rows sort"
    # description and keywords count, too; groups open while searching
    tree.set_filter("distinct")
    assert tree.visible_ids() == ["dedupe"]
    tree.set_filter("column")
    assert tree.visible_ids() == ["rename", "split"]
    assert tree.visible_groups() == ["cols"]
    assert tree.group_row("cols").isExpanded()
    assert tree.group_row("cols").data(0, filtertree.ROLE_COUNT) == 2  # noqa: PLR2004
    assert not tree.empty_label.isVisible()
    tree.set_filter("nothing like this")
    assert tree.visible_ids() == []
    assert tree.empty_label.isVisible()
    # clearing restores the open / closed state
    tree.clear_filter()
    assert not tree.group_row("cols").isExpanded()
    assert tree.group_row("cols").data(0, filtertree.ROLE_COUNT) is None


def test_best_match_is_selected(qtbot):
    tree = make_tree(qtbot)
    changes = []
    tree.current_changed.connect(changes.append)
    # "rows" is in three titles; "Sort rows" is no prefix match, "Filter rows" neither:
    # all rank the same, the first in tree order wins
    tree.set_filter("rows")
    assert tree.get_current_id() == "filter"
    # a title starting with the word beats one only containing it
    tree.set_filter("s")
    assert tree.get_current_id() == "sort"
    assert changes[-1] == "sort"
    tree.set_filter("rename")
    assert tree.get_current_id() == "rename"


def test_highlight_spans():
    matcher = custom_widgets.WordMatcher()
    assert matcher.spans("row so", "Sort rows") == [(0, 2), (5, 8)]
    assert matcher.spans("o", "foo") == [(1, 3)]
    fuzzy = custom_widgets.FuzzyMatcher()
    assert fuzzy.spans("srt", "Sort rows") == [(0, 1), (2, 4)]
    assert fuzzy.spans("xyz", "Sort rows") == []


def test_fuzzy_matcher(qtbot):
    tree = make_tree(qtbot, matcher=custom_widgets.FuzzyMatcher())
    tree.set_filter("rnm")
    assert tree.visible_ids() == ["rename"]
    assert tree.get_current_id() == "rename"
    tree.set_matcher(custom_widgets.WordMatcher())
    assert tree.visible_ids() == []


def test_recent_group(qtbot):
    tree = make_tree(qtbot, recent=["sort", "unknown", "rename"])
    assert tree.get_recent() == ["sort", "rename"]
    assert tree.visible_groups() == [RECENT_ID, "Rows", "cols"]
    assert tree.visible_ids(RECENT_ID) == ["sort", "rename"]
    assert tree.item_row("sort", RECENT_ID) is not tree.item_row("sort")
    # hidden while searching, the best match comes from the real groups
    tree.set_filter("sort")
    assert RECENT_ID not in tree.visible_groups()
    assert tree.tree.currentItem() is tree.item_row("sort")
    tree.clear_filter()
    assert RECENT_ID in tree.visible_groups()
    tree.set_recent([])
    assert tree.visible_groups() == ["Rows", "cols"]
    tree.set_recent_title("Zuletzt", "mdi.clock")


def test_disabled_items(qtbot):
    tree = make_tree(qtbot)
    activated, blocked = [], []
    tree.item_activated.connect(activated.append)
    tree.blocked_item_activated.connect(lambda *args: blocked.append(args))
    split = tree.item_row("split")
    assert split.data(0, filtertree.ROLE_DISABLED) == "Needs a text column"
    assert "Needs a text column" in split.toolTip(0)
    tree.activate("split")
    assert blocked == [("split", "Needs a text column")]
    assert activated == []
    tree.set_disabled_reasons({"sort": "No columns"})
    assert tree.get_item("split").enabled
    assert not tree.get_item("sort").enabled
    assert tree.item_row("sort").data(0, filtertree.ROLE_DISABLED) == "No columns"
    assert tree.item_row("split").data(0, filtertree.ROLE_DISABLED) is None
    tree.activate("split")
    assert activated == ["split"]
    tree.update_item("sort", enabled=True, title="Order rows")
    assert tree.item_row("sort").text(0) == "Order rows"
    assert tree.get_groups()[0].items[1].title == "Order rows"


def test_keyboard_navigation(qtbot):
    tree = make_tree(qtbot)
    activated = []
    tree.item_activated.connect(activated.append)
    tree.focus_search()
    assert tree.search.hasFocus()
    # typing filters, Enter in the search field activates the best match
    qtbot.keyClicks(tree.search, "drop")
    assert tree.visible_ids() == ["dedupe"]
    qtbot.keyClick(tree.search, Key.Key_Return)
    assert activated == ["dedupe"]
    # Esc clears the search
    qtbot.keyClick(tree.search, Key.Key_Escape)
    assert tree.search.text() == ""
    # Down moves into the tree, to the current row if it is shown
    qtbot.keyClick(tree.search, Key.Key_Down)
    assert tree.tree.hasFocus()
    assert tree.tree.currentItem() is tree.item_row("dedupe")
    tree.tree.setCurrentItem(tree.group_row("Rows"))
    # Enter on a group row closes / opens it
    qtbot.keyClick(tree.tree, Key.Key_Return)
    assert not tree.group_row("Rows").isExpanded()
    qtbot.keyClick(tree.tree, Key.Key_Return)
    assert tree.group_row("Rows").isExpanded()
    # Up on the first row goes back to the search field
    qtbot.keyClick(tree.tree, Key.Key_Up)
    assert tree.search.hasFocus()
    # typing in the tree goes to the search field
    qtbot.keyClick(tree.search, Key.Key_Down)
    qtbot.keyClick(tree.tree, Key.Key_Down)
    assert tree.get_current_id() == "filter"
    qtbot.keyClicks(tree.tree, "ren")
    assert tree.search.hasFocus()
    assert tree.search.text() == "ren"
    assert tree.get_current_id() == "rename"
    # Down from the search field goes to the current (best) match, Enter activates
    qtbot.keyClick(tree.search, Key.Key_Down)
    assert tree.tree.currentItem() is tree.item_row("rename")
    qtbot.keyClick(tree.tree, Key.Key_Enter)
    assert activated == ["dedupe", "rename"]
    # Esc in the tree clears the search and goes back to the field
    qtbot.keyClick(tree.tree, Key.Key_Escape)
    assert tree.search.text() == ""
    assert tree.search.hasFocus()


def test_click_activates_and_toggles(qtbot):
    tree = make_tree(qtbot)
    activated = []
    tree.item_activated.connect(activated.append)
    view = tree.tree
    rect = view.visualItemRect(tree.item_row("sort"))
    QtTest.QTest.mouseClick(
        view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=rect.center()
    )
    assert activated == ["sort"]
    group_rect = view.visualItemRect(tree.group_row("cols"))
    QtTest.QTest.mouseClick(
        view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=group_rect.center()
    )
    assert tree.group_row("cols").isExpanded()


def test_set_groups_keeps_state(qtbot):
    tree = make_tree(qtbot)
    tree.group_row("cols").setExpanded(True)
    tree.set_current_id("rename")
    tree.set_groups(tree.get_groups())
    assert tree.group_row("cols").isExpanded()
    assert tree.get_current_id() == "rename"
    tree.set_filter("sort")
    tree.set_groups(tree.get_groups())
    assert tree.visible_ids() == ["sort"]
    assert tree.set_current_id("missing") is False


def test_paint_light_and_dark(qtbot):
    tree = make_tree(qtbot, recent=["sort"])
    tree.set_match_color("red")
    assert tree.get_match_color() == QtGui.QColor("red")
    tree.set_filter("row")
    tree.set_placeholder_text("Find…")
    tree.set_empty_text("Nothing")
    for palette in (gui.Palette(), gui.Palette.create_dark_palette()):
        tree.setPalette(palette)
        image = tree.grab().toImage()
        assert not image.isNull()
    assert isinstance(tree.delegate, QtWidgets.QStyledItemDelegate)
