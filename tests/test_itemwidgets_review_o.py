"""Review round O: the convenience item widgets (List/Tree/TableWidget, UndoView)."""

import gc

from prettyqt import widgets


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
