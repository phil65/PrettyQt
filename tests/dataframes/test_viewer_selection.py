"""The selections of the data and header tables of the viewers stay in sync."""

import numpy as np
import pandas as pd
import pytest

from prettyqt import constants, gui
from prettyqt.dataframes.pandaswidgets import DataFrameViewer, GridDataFrameViewer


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
