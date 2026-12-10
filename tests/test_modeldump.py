"""prettyqt.debugging.dump_model: item model contents as text."""

import dataclasses

import pytest

from prettyqt import debugging, gui, itemmodels, widgets


def _table() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(5):
        item = gui.StandardItem(f"row {row}")
        item.setCheckable(True)
        model.appendRow([item, gui.StandardItem(str(row * 2)), gui.StandardItem("x")])
    model.setHorizontalHeaderLabels(["Name", "Double", "Secret"])
    return model


def test_rows_columns_and_headers(qapp):
    text = debugging.dump_model(_table(), max_rows=2)
    assert text.splitlines() == [
        "StandardItemModel: rows=5, columns=3",
        "columns: 0='Name' | 1='Double' | 2='Secret'",
        "[0] 'row 0' | '0' | 'x'",
        "[1] 'row 1' | '2' | 'x'",
        "… 3 more rows",
    ]


def test_several_roles_and_flags(qapp):
    text = debugging.dump_model(
        _table(), roles=["display", "checkstate"], columns=[0], max_rows=1, flags=True
    )
    line = text.splitlines()[2]
    assert line.startswith("[0] display='row 0' checkstate=Unchecked  (")
    assert "check" in line
    assert "edit" in line


def test_a_view_shows_its_visible_columns_from_its_root(qapp):
    model = gui.StandardItemModel()
    parent = gui.StandardItem("parent")
    parent.appendRow([gui.StandardItem("child"), gui.StandardItem("hidden")])
    model.appendRow([parent, gui.StandardItem("hidden")])
    view = widgets.TreeView()
    view.set_model(model)
    view.setColumnHidden(1, True)
    view.setRootIndex(model.index(0, 0))
    assert debugging.dump_model(view).splitlines()[1:] == [
        "columns: 0=1",
        "[0] 'child'",
    ]


def test_lazy_models_say_what_is_not_fetched(qapp):
    model = itemmodels.JsonModel({"a": [1, 2]})
    assert "more rows to fetch (canFetchMore)" in debugging.dump_model(model)
    text = debugging.dump_model(model, fetch_more=True)
    assert "[0] 'a'" in text
    assert "canFetchMore" not in text


def test_max_depth_marks_hidden_children(qapp):
    text = debugging.dump_model(
        itemmodels.JsonModel({"a": [1, 2]}), fetch_more=True, max_depth=1
    )
    assert text.splitlines()[-1] == "  … children not shown (max_depth)"


def test_values_are_short_and_unambiguous():
    assert debugging.modeldump.format_value(None) == "None"
    assert debugging.modeldump.format_value("") == "''"
    assert debugging.modeldump.format_value("a\nb") == "'a\\nb'"
    assert debugging.modeldump.format_value("x" * 50, max_width=10) == "'xxxxxxxx…"
    assert debugging.modeldump.format_value(gui.QColor("red")) == "QColor(#ff0000)"
    assert debugging.modeldump.format_value(gui.QIcon()) == "QIcon (null)"


def test_unknown_role_names_are_rejected():
    with pytest.raises(ValueError, match="Unknown role"):
        debugging.dump_model(gui.StandardItemModel(), roles=["nope"])


def test_table_and_list_models(qapp):
    # hasChildren() is private in QAbstractTableModel / QAbstractListModel
    from prettyqt import core

    @dataclasses.dataclass
    class Point:
        x: int
        y: int

    text = debugging.dump_model(itemmodels.DataClassModel([Point(1, 2)]))
    assert text.splitlines()[2] == "[0] '1' | '2'"
    strings = core.QStringListModel(["a", "b"])
    assert debugging.dump_model(strings).splitlines()[2:] == ["[0] 'a'", "[1] 'b'"]


def test_an_empty_view_is_still_a_view(qapp):
    # prettyqt views define __len__: an empty one is falsy
    view = widgets.TableView()
    view.set_model(gui.StandardItemModel(0, 2))
    assert len(view) == 0
    assert debugging.dump_model(view).startswith("StandardItemModel: rows=0, columns=2")
