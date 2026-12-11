"""Review round O: the convenience item widgets (List/Tree/TableWidget, UndoView)."""

import gc

import pytest

from prettyqt import gui, widgets


def make_list(qtbot, *texts: str) -> widgets.ListWidget:
    widget = widgets.ListWidget()
    qtbot.addWidget(widget)
    for text in texts:
        widget.add(text)
    return widget


def make_tree(qtbot, *texts: str) -> widgets.TreeWidget:
    widget = widgets.TreeWidget()
    qtbot.addWidget(widget)
    for text in texts:
        widget.addTopLevelItem(widgets.TreeWidgetItem([text]))
    return widget


def texts(items) -> list[str]:
    return [item.text() for item in items]


def tree_texts(items) -> list[str]:
    return [item.text(0) for item in items]


# TreeWidgetItem constructors


def test_treewidgetitem_with_item_parent_attaches(qapp):
    # PySide6 took a (childless) TreeWidgetItem for the `strings` overload: the item
    # stayed an orphan, and `TreeWidgetItem(parent, [...])` raised TypeError.
    parent = widgets.TreeWidgetItem(["p"])
    first = widgets.TreeWidgetItem(parent)
    assert first.parent() is parent
    second = widgets.TreeWidgetItem(parent, ["second"])
    assert second.parent() is parent
    assert second.text(0) == "second"
    after_first = widgets.TreeWidgetItem(parent, first)
    assert parent.indexOfChild(after_first) == 1
    typed = widgets.TreeWidgetItem(parent, ["typed"], 1001)
    assert typed.type() == 1001  # noqa: PLR2004
    assert typed.parent() is parent
    typed_kw = widgets.TreeWidgetItem(parent, type=1002)
    assert typed_kw.type() == 1002  # noqa: PLR2004
    assert tree_texts(parent) == ["", "", "second", "typed", ""]


def test_treewidgetitem_child_belongs_to_parent(qapp):
    parent = widgets.TreeWidgetItem(["p"])

    def add_child():
        widgets.TreeWidgetItem(parent, ["child"])

    add_child()
    gc.collect()
    assert parent.childCount() == 1
    assert parent.child(0).text(0) == "child"


def test_treewidgetitem_with_tree_parent(qtbot):
    # PySide6 took the `after` item for the `strings` overload and appended the item.
    tree = make_tree(qtbot)
    first = widgets.TreeWidgetItem(tree, ["a"])
    widgets.TreeWidgetItem(tree, ["c"])
    widgets.TreeWidgetItem(tree, first).setText(0, "b")

    def add_item():
        widgets.TreeWidgetItem(tree, ["d"], 1001)

    add_item()
    gc.collect()
    assert tree_texts(tree.get_items()) == ["a", "b", "c", "d"]
    assert tree.topLevelItem(3).type() == 1001  # noqa: PLR2004


def test_treewidgetitem_is_truthy_without_children(qapp):
    # __len__ counts the children: a leaf was falsy (`if item := tree.currentItem()`).
    assert widgets.TreeWidgetItem(["leaf"])


# Indexing and iteration


def test_listwidget_indexing(qtbot):
    widget = make_list(qtbot, "a", "b", "c", "d", "e")
    assert widget[-1].text() == "e"
    assert widget[-5].text() == "a"
    assert texts(widget[0:-1]) == ["a", "b", "c", "d"]
    assert texts(widget[1:10]) == ["b", "c", "d", "e"]
    assert texts(widget[::2]) == ["a", "c", "e"]
    assert texts(widget[-2:]) == ["d", "e"]
    for index in (5, -6):
        with pytest.raises(KeyError):
            widget[index]
    empty = make_list(qtbot)
    assert list(empty[:]) == []
    with pytest.raises(KeyError):
        empty[0]
    with pytest.raises(KeyError):
        empty[-1]


def test_listwidget_delitem(qtbot):
    widget = make_list(qtbot, "a", "b", "c")
    del widget[-1]
    assert texts(widget) == ["a", "b"]
    with pytest.raises(KeyError):
        del widget[5]
    assert texts(widget) == ["a", "b"]


def test_treewidget_indexing_and_iteration(qtbot):
    widget = make_tree(qtbot, "a", "b", "c")
    assert tree_texts(widget) == ["a", "b", "c"]
    assert widget[-1].text(0) == "c"
    assert tree_texts(widget[0:-1]) == ["a", "b"]
    assert tree_texts(widget[1:10]) == ["b", "c"]
    with pytest.raises(KeyError):
        widget[3]
    with pytest.raises(KeyError):
        widget[-4]
    assert list(make_tree(qtbot)) == []


def test_treewidgetitem_indexing(qapp):
    parent = widgets.TreeWidgetItem(["p"])
    parent.addChildren([widgets.TreeWidgetItem([t]) for t in "abc"])
    assert parent[-1].text(0) == "c"
    assert tree_texts(parent[0:-1]) == ["a", "b"]
    assert tree_texts(parent[1:10]) == ["b", "c"]
    with pytest.raises(KeyError):
        parent[3]
    with pytest.raises(KeyError):
        parent[-4]
    del parent[-1]
    assert tree_texts(parent) == ["a", "b"]
    with pytest.raises(KeyError):
        del parent[5]


# ListWidget helpers


def test_listwidget_find_items(qtbot):
    # QListWidget.findItems has no column argument: find_items raised TypeError.
    widget = make_list(qtbot, "apple", "banana", "Apple pie")
    assert texts(widget.find_items("apple")) == ["apple"]
    assert texts(widget.find_items("apple", mode="contains")) == ["apple", "Apple pie"]
    found = widget.find_items("apple", mode="contains", case_sensitive=True)
    assert texts(found) == ["apple"]


def test_listwidget_add_item_user_type(qtbot):
    widget = make_list(qtbot)
    item = widget.add_item("x", is_user_type=True)
    assert item.type() == widgets.QListWidgetItem.ItemType.UserType.value


def test_listwidget_add_item_returns_given_item(qtbot):
    widget = make_list(qtbot)
    item = widgets.ListWidgetItem("given")
    assert widget.add_item(item) is item
    assert widget[0] is item


def test_listwidget_set_value_multi_selection(qtbot):
    widget = make_list(qtbot, "a", "b", "c")
    widget.set_selection_mode("multi")
    widget.set_value(["a", "c"])
    assert sorted(widget.get_value()) == ["a", "c"]
    widget.set_value(widget.get_value())
    assert sorted(widget.get_value()) == ["a", "c"]
    widget.set_value(["b"])
    assert widget.get_value() == ["b"]
    widget.set_value([])
    assert widget.get_value() == []


def test_listwidget_set_value_single(qtbot):
    # A single value was matched by substring ("a" in "ab").
    widget = make_list(qtbot, "a", "ab")
    widget.set_value("ab")
    assert widget.get_value() == ["ab"]
    widget.set_value(["a"])
    assert widget.get_value() == ["a"]
    assert widget.currentItem() is widget[0]


# scroll_to_item and persistent editors


def test_scroll_to_item_accepts_enum(qtbot):
    hint = widgets.QAbstractItemView.ScrollHint.EnsureVisible
    tree = make_tree(qtbot, "a")
    tree.scroll_to_item(tree[0], hint)
    table = widgets.TableWidget(1, 1)
    qtbot.addWidget(table)
    table[0, 0] = widgets.TableWidgetItem("a")
    table.scroll_to_item(table[0, 0], hint)


def test_tablewidget_persistent_editor_on_empty_cell(qtbot):
    # A plain QModelIndex went to the item overload: no editor for a cell without item.
    table = widgets.TableWidget(2, 2)
    qtbot.addWidget(table)
    index = table.model().index(1, 1)
    table.openPersistentEditor(index)
    assert table.isPersistentEditorOpen(index)
    assert table.indexWidget(index) is not None
    table.closePersistentEditor(index)
    assert not table.isPersistentEditorOpen(index)


def test_tablewidget_persistent_editor_on_item(qtbot):
    table = widgets.TableWidget(2, 2)
    qtbot.addWidget(table)
    item = widgets.TableWidgetItem("a")
    table[0, 0] = item
    table.openPersistentEditor(item)
    assert table.isPersistentEditorOpen(item)
    assert table.isPersistentEditorOpen(table.model().index(0, 0))
    table.closePersistentEditor(table.model().index(0, 0))
    assert not table.isPersistentEditorOpen(item)


# TableWidgetSelectionRange


def test_selection_range_intersection_of_disjoint_ranges(qapp):
    rng = widgets.TableWidgetSelectionRange
    result = rng(0, 0, 1, 1) & rng(5, 5, 6, 6)
    assert result.rowCount() == 0
    assert result.columnCount() == 0
    # rows overlap, columns don't
    assert (rng(0, 0, 3, 1) & rng(1, 5, 2, 6)).rowCount() == 0
    assert rng(0, 0, 3, 3) & rng(2, 2, 5, 5) == rng(2, 2, 3, 3)


def test_selection_range_equals_qt_range(qapp):
    # QTableWidget.selectedRanges() returns Qt's class
    qt_range = widgets.QTableWidgetSelectionRange(0, 0, 1, 1)
    assert widgets.TableWidgetSelectionRange(0, 0, 1, 1) == qt_range
    assert widgets.TableWidgetSelectionRange(0, 0, 1, 2) != qt_range


# UndoView


def test_undoview_getitem(qtbot):
    view = widgets.UndoView()
    qtbot.addWidget(view)
    with pytest.raises(IndexError):
        view[0]  # no stack
    stack = gui.UndoStack()
    view.set_value(stack)
    with pytest.raises(IndexError):
        view[0]  # empty stack
    first = stack.add_command("first", redo=lambda: None, undo=lambda: None)
    second = stack.add_command("second", redo=lambda: None, undo=lambda: None)
    assert view[0] is first
    assert view[-1] is second
    with pytest.raises(IndexError):
        view[2]


def test_undoview_follows_group(qtbot):
    from prettyqt.debugging import dump_model

    view = widgets.UndoView()
    qtbot.addWidget(view)
    group = gui.UndoGroup()
    stack_a = gui.UndoStack()
    stack_b = gui.UndoStack()
    group.addStack(stack_a)
    group.addStack(stack_b)
    stack_a.add_command("a1", redo=lambda: None, undo=lambda: None)
    stack_b.add_command("b1", redo=lambda: None, undo=lambda: None)
    view.set_value(group)
    with pytest.raises(IndexError):
        view[0]  # no active stack yet
    group.setActiveStack(stack_a)
    assert view[0].text() == "a1"
    assert "a1" in dump_model(view)
    group.setActiveStack(stack_b)
    assert view[0].text() == "b1"
    assert "b1" in dump_model(view)


# TreeWidgetItemIterator


def test_treewidgetitemiterator_iterates_items(qtbot):
    tree = make_tree(qtbot)
    for text in "ab":
        widgets.TreeWidgetItem(widgets.TreeWidgetItem(tree, [text]), [f"{text}1"])
    assert tree_texts(widgets.TreeWidgetItemIterator(tree)) == ["a", "a1", "b", "b1"]
    parents = widgets.TreeWidgetItemIterator(tree, has_children=True)
    assert tree_texts(parents) == ["a", "b"]
    leaves = widgets.TreeWidgetItemIterator(tree, flags="no_children")
    assert tree_texts(leaves) == ["a1", "b1"]
    assert list(widgets.TreeWidgetItemIterator(make_tree(qtbot))) == []
