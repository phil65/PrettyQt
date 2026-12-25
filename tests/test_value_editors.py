"""The editors for single values and the EditorDelegate which uses them."""

import dataclasses
import re

import numpy as np
import pytest

from prettyqt import constants, core, custom_widgets, itemdelegates, itemmodels, widgets
from prettyqt.utils import datatypes


VALUES = [
    0,
    -3,
    2**40,
    -(2**40),
    1.5,
    -0.00012345,
    1e-20,
    -1e20,
    0.1 + 0.2,
    np.int64(-(2**40)),
    np.float64(-1.25),
    core.QPoint(-5, 3),
    core.QSize(-1, -1),
    core.QRect(-1, -2, 3, 4),
    slice(-3, None),
    slice(None, None, -1),
    range(5),
    range(5, -5, -2),
    re.compile("[a-z]", re.IGNORECASE | re.MULTILINE),
    [1, 2],
    [2**60 + 1, -1],
    [1.5, -2.0],
    ["a", "b"],
]


@pytest.mark.parametrize("value", VALUES, ids=repr)
def test_editor_keeps_the_value(qtbot, value):
    editor = datatypes.get_editor_for_value(value)
    qtbot.addWidget(editor)
    editor.set_value(value)
    assert editor.get_value() == value


@pytest.mark.parametrize("value", [["a,b"], [1, "a"], [True], [[1]]], ids=repr)
def test_no_editor_for_lists_it_can_not_show(qtbot, value):
    assert datatypes.get_editor_for_value(value) is None


def test_list_input_keeps_other_numbers(qtbot):
    """`typ` limits what can be typed, not what an application sets."""
    editor = custom_widgets.ListInput(typ=int)
    qtbot.addWidget(editor)
    for value in ([1, 2.5], [2**60 + 1, -0.5]):
        editor.set_value(value)
        assert editor.get_value() == value
    editor.set_value("1,x")
    assert editor.get_value() == []


def test_editors_accept_negative_input(qtbot):
    for value, text, expected in ((1, "-5", -5), (2**40, "-5", -5), (0.5, "-1.5", -1.5)):
        editor = datatypes.get_editor_for_value(value)
        qtbot.addWidget(editor)
        editor.set_value(value)
        editor.selectAll()
        qtbot.keyClicks(editor, text)
        assert editor.get_value() == expected


def test_range_edit_step_is_never_zero(qtbot):
    editor = custom_widgets.RangeEdit()
    qtbot.addWidget(editor)
    assert editor.get_value() == range(0)
    editor.set_value(range(0, 5, 1))
    editor.spinbox_step.stepDown()
    assert editor.get_value() == range(0, 5, 1)
    editor.spinbox_step.stepDown()
    assert editor.get_value() == range(0, 5, -1)


@dataclasses.dataclass
class Settings:
    offset: int = -3
    scale: float = 0.00012345
    span: slice = slice(-(10**7), 5)  # beyond the range of the spin boxes
    items: list = dataclasses.field(default_factory=lambda: [1, 2])


def test_editordelegate_writes_only_changed_values(qtbot, monkeypatch):
    item = Settings()
    model = itemmodels.DataClassModel([item])
    delegate = itemdelegates.EditorDelegate()
    parent = widgets.Widget()
    qtbot.addWidget(parent)
    option = widgets.StyleOptionViewItem()

    def edit(column: int):
        index = model.index(0, column)
        editor = delegate.createEditor(parent, option, index)
        delegate.setEditorData(editor, index)
        return editor, index

    for column in range(model.columnCount()):
        editor, index = edit(column)
        delegate.setModelData(editor, model, index)
    assert item == Settings()

    editor, index = edit(0)
    editor.set_value(-7)
    delegate.setModelData(editor, model, index)
    editor, index = edit(1)
    editor.set_value(-0.5)
    delegate.setModelData(editor, model, index)
    assert (item.offset, item.scale) == (-7, -0.5)


def test_editordelegate_edits_a_list(qtbot):
    from prettyqt import gui

    model = gui.StandardItemModel(1, 1)
    index = model.index(0, 0)
    model.setData(index, [1, 2], constants.EDIT_ROLE)
    delegate = itemdelegates.EditorDelegate()
    parent = widgets.Widget()
    qtbot.addWidget(parent)
    editor = delegate.createEditor(parent, widgets.StyleOptionViewItem(), index)
    delegate.setEditorData(editor, index)
    editor.setText("1,2,3")
    delegate.setModelData(editor, model, index)
    assert index.data(constants.EDIT_ROLE) == [1, 2, 3]
