"""The selections of the data and header tables of the viewers stay in sync."""

import numpy as np
import pandas as pd
import pytest

from prettyqt import constants, core, gui
from prettyqt.dataframes.pandaswidgets import DataFrameViewer, GridDataFrameViewer
from prettyqt.dataframes.pandaswidgets.dataframeviewer import HeaderView


LEFT = constants.MouseButton.LeftButton
SHIFT = constants.KeyboardModifier.ShiftModifier
CTRL = constants.KeyboardModifier.ControlModifier


@pytest.fixture(params=[DataFrameViewer, GridDataFrameViewer], ids=["composite", "grid"])
def make_viewer(request, qtbot):
    def make(df: pd.DataFrame):
        viewer = request.param(df, sortable=False)  # a click must not sort
        qtbot.addWidget(viewer)
        viewer.resize(600, 400)
        viewer.show()
        viewer.activateWindow()
        qtbot.waitUntil(viewer.isActiveWindow, timeout=2000)
        return viewer

    return make


def columns_view(viewer):
    grid = isinstance(viewer, GridDataFrameViewer)
    return viewer.table_header if grid else viewer.table_columns


def click(qtbot, view, row: int, column: int, modifier=None):
    pos = view.visualRect(view.model().index(row, column)).center()
    view.setFocus()
    if modifier is None:
        qtbot.mouseClick(view.viewport(), LEFT, pos=pos)
    else:
        qtbot.mouseClick(view.viewport(), LEFT, modifier, pos)


def rows(view) -> list[int]:
    return sorted({ix.row() for ix in view.selectionModel().selectedIndexes()})


def columns(view) -> list[int]:
    return sorted({ix.column() for ix in view.selectionModel().selectedIndexes()})


@pytest.mark.parametrize(
    ("modifier", "expected"), [(SHIFT, [0, 1, 2]), (CTRL, [0, 2])], ids=["shift", "ctrl"]
)
def test_extended_selection_is_synced(qtbot, make_viewer, modifier, expected):
    viewer = make_viewer(pd.DataFrame(np.arange(20).reshape(5, 4), columns=list("abcd")))
    table, index, header = viewer.table_data, viewer.table_index, columns_view(viewer)

    click(qtbot, index, 0, 0)
    click(qtbot, index, 2, 0, modifier)
    assert rows(index) == rows(table) == expected
    assert columns(table) == [0, 1, 2, 3]
    table.copy()
    assert gui.GuiApplication.clipboard().text().splitlines()[0] == "0\t1\t2\t3"

    click(qtbot, header, 0, 0)
    click(qtbot, header, 0, 2, modifier)
    assert columns(header) == columns(table) == expected
    assert rows(table) == [0, 1, 2, 3, 4]

    click(qtbot, table, 0, 0)
    click(qtbot, table, 2, 2, modifier)
    assert rows(index) == expected
    assert columns(header) == expected


def test_deselected_section_is_synced(qtbot, make_viewer):
    viewer = make_viewer(pd.DataFrame({"a": range(5), "b": range(5)}))
    for row, modifier in ((0, None), (2, CTRL), (0, CTRL)):
        click(qtbot, viewer.table_index, row, 0, modifier)
    assert rows(viewer.table_index) == rows(viewer.table_data) == [2]


def test_multiindex_selection_is_synced(qtbot, make_viewer):
    index = pd.MultiIndex.from_product([["a", "b"], [1, 2]])
    viewer = make_viewer(pd.DataFrame({"x": range(4)}, index=index))
    click(qtbot, viewer.table_index, 0, 1)
    click(qtbot, viewer.table_index, 3, 1, CTRL)
    assert rows(viewer.table_data) == [0, 3]


def selected(view) -> set[tuple[int, int]]:
    return {(i.row(), i.column()) for i in view.selectionModel().selectedIndexes()}


@pytest.mark.parametrize("transpose", [False, True], ids=["index", "columns"])
@pytest.mark.parametrize("make_viewer", [DataFrameViewer], indirect=True)
def test_higher_levels_of_a_selection(qtbot, make_viewer, transpose):
    """The merged cells above a selected label are selected, too."""
    index = pd.MultiIndex.from_tuples([
        ("a", "x", 1),
        ("a", "x", 2),
        ("a", "y", 3),
        ("b", "y", 4),
        ("b", "y", 5),
    ])
    df = pd.DataFrame({"v": range(5)}, index=index)
    viewer = make_viewer(df.T if transpose else df)
    view = viewer.table_columns if transpose else viewer.table_index

    def cells(view) -> set[tuple[int, int]]:  # as (label, level)
        return {(b, a) if transpose else (a, b) for a, b in selected(view)}

    click(qtbot, view, *((2, 1) if transpose else (1, 2)))
    assert cells(view) == {(1, 2), (0, 1), (1, 1), (0, 0), (1, 0), (2, 0)}
    assert {label for label, _ in cells(viewer.table_data)} == {1}
    click(qtbot, viewer.table_data, *((0, 3) if transpose else (3, 0)))
    assert cells(view) == {(3, 2), (3, 1), (4, 1), (3, 0), (4, 0)}


def test_selecting_many_rows_of_a_multiindex(qtbot, monkeypatch):
    """The header must not extend its selection cell by cell (took minutes)."""
    count = 500
    index = pd.MultiIndex.from_product([range(count // 10), range(10)])
    viewer = DataFrameViewer(pd.DataFrame({"a": range(count)}, index=index))
    qtbot.addWidget(viewer)
    calls = []
    monkeypatch.setattr(HeaderView, "setSelection", lambda *args: calls.append(args))
    viewer.table_data.selectAll()
    assert selected(viewer.table_index) == {(r, c) for r in range(count) for c in (0, 1)}
    assert calls == []


def test_only_the_new_part_of_a_selection_is_synced(make_viewer, monkeypatch):
    """Else each cell added to a long selection takes longer than the one before."""
    viewer = make_viewer(pd.DataFrame({"a": range(200), "b": range(200)}))
    synced = []

    class Selection(core.ItemSelection):
        def select(self, *args):
            synced.append(args)
            super().select(*args)

    monkeypatch.setattr(core, "ItemSelection", Selection)
    table = viewer.table_data
    flag = core.ItemSelectionModel.SelectionFlag
    for row in range(0, 200, 2):
        table.selectionModel().select(table.model().index(row, 0), flag.Select)
    assert len(synced) == 101  # 100 rows and a column
    assert rows(viewer.table_index) == list(range(0, 200, 2))
    assert columns(columns_view(viewer)) == [0]


def test_any_change_of_the_selection_is_synced(make_viewer):
    viewer = make_viewer(pd.DataFrame(np.zeros((12, 6))))
    views = (viewer.table_index, columns_view(viewer))
    table = viewer.table_data
    model = table.model()
    flag = core.ItemSelectionModel.SelectionFlag
    flags = [flag.Select] * 4 + [flag.Deselect, flag.Toggle, flag.ClearAndSelect]
    rng = np.random.default_rng(0)
    for _ in range(200):
        (top, bottom), (left, right) = (np.sort(rng.integers(0, n, 2)) for n in (12, 6))
        selection = core.QItemSelection(
            model.index(int(top), int(left)), model.index(int(bottom), int(right))
        )
        table.selectionModel().select(selection, flags[rng.integers(len(flags))])
        if rng.random() < 0.1:  # headers can differ from the table
            section = views[0].model().index(int(top), 0)
            views[0].selectionModel().select(section, flag.ClearAndSelect)
        else:
            assert rows(views[0]) == rows(table)
            assert columns(views[1]) == columns(table)
