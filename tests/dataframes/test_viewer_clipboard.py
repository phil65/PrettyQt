"""Copy and paste of the DataFrame viewers."""

import csv
import io

import pandas as pd
import pytest

from prettyqt import gui
from prettyqt.dataframes.pandaswidgets import (
    DataFrameViewer,
    GridDataFrameViewer,
    SimpleDataFrameViewer,
)
from prettyqt.dataframes.utils import helpers


ROWS = [
    ["line1\nline2", "a\tb", "x"],
    ['"quoted"', 'say "hi"', '"'],
    ["", "a\r\nb", ""],
    ["", "", "end"],
]


def test_clipboard_text_round_trip():
    text = helpers.to_clipboard_text(ROWS)
    assert helpers.from_clipboard_text(text) == ROWS
    # as a spreadsheet reads it
    assert list(csv.reader(io.StringIO(text, newline=""), delimiter="\t")) == ROWS


@pytest.mark.parametrize(
    ("text", "rows"),
    [
        ("a\tb\nc\td", [["a", "b"], ["c", "d"]]),
        ("a\r\nb\r\n", [["a"], ["b"]]),
        ("a\n\nb", [["a"], [""], ["b"]]),
        ("a\t\n\tb", [["a", ""], ["", "b"]]),
        ('say "hi"\t5"', [['say "hi"', '5"']]),
        ('"open\tb\nc', [['"open', "b"], ["c"]]),  # no end: no quoted cell
        ('"a" b\tc', [['"a" b', "c"]]),
    ],
)
def test_from_clipboard_text(text, rows):
    assert helpers.from_clipboard_text(text) == rows


@pytest.mark.parametrize(
    "viewer_cls", [DataFrameViewer, GridDataFrameViewer, SimpleDataFrameViewer]
)
def test_copied_cells_keep_their_place(qtbot, viewer_cls):
    df = pd.DataFrame({"note": ["line1\nline2", "tab\there", "x"], "n": [1, 2, 3]})
    target = pd.DataFrame({"note": ["", "", ""], "n": [0, 0, 0]})
    viewer, other = viewer_cls(df), viewer_cls(target)
    qtbot.addWidget(viewer)
    qtbot.addWidget(other)
    table = getattr(viewer, "table_data", viewer)
    table.selectAll()
    table.copy()
    text = gui.GuiApplication.clipboard().text()
    assert text == '"line1\nline2"\t1\n"tab\there"\t2\nx\t3'
    table = getattr(other, "table_data", other)
    table.setCurrentIndex(table.model().index(0, 0))
    table.paste()
    assert other.df.values.tolist() == df.values.tolist()
