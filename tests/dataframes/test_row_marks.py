"""Row marks: display-only highlighted rows (`DataFrameHolder.row_marks`)."""

import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute
import pytest

from prettyqt import constants, gui
from prettyqt.dataframes import pandasmodels, pandaswidgets
from prettyqt.dataframes.pandasmodels.dataframemodel import DEFAULT_MARK_COLOR


pl = pytest.importorskip("polars")

BACKGROUND = constants.BACKGROUND_ROLE


def base_frame() -> pd.DataFrame:
    return pd.DataFrame({"n": [3, 1, 2, 5, 4], "s": ["c", "a", "b", "e", "d"]})


@pytest.fixture(params=["pandas", "pandas-arrow", "pyarrow", "polars"])
def frame(request):
    df = base_frame()
    match request.param:
        case "pandas-arrow":
            return df.convert_dtypes(dtype_backend="pyarrow")
        case "pyarrow":
            return pa.Table.from_pandas(df, preserve_index=False)
        case "polars":
            return pl.from_pandas(df)
    return df


def marked(model) -> list[int]:
    """Model rows whose cells have the mark colour (every column)."""
    rows = []
    for row in range(model.rowCount()):
        colors = [model.data(model.index(row, c), BACKGROUND) for c in range(2)]
        if colors == [model.mark_color] * 2:
            rows.append(row)
        else:
            assert colors == [None, None]
    return rows


def test_marks_by_mask_and_positions(frame):
    model = pandasmodels.DataFrameModel(frame)
    assert not model.has_row_marks()
    assert marked(model) == []
    model.set_row_marks(np.array([False, True, False, True, False]))
    assert model.has_row_marks()
    assert marked(model) == [1, 3]
    assert model.mark_color == gui.QColor(*DEFAULT_MARK_COLOR)
    model.set_row_marks([4, 0])  # row positions
    assert model.row_marks is not None
    assert model.row_marks.tolist() == [True, False, False, False, True]
    assert marked(model) == [0, 4]
    model.clear_row_marks()
    assert model.row_marks is None
    assert marked(model) == []


def test_marks_follow_a_display_sort(frame):
    model = pandasmodels.DataFrameModel(frame, sort_mode="permutation")
    model.set_row_marks([1, 3])  # n = 1 and n = 5
    model.sort(0, constants.ASCENDING)  # n: 1, 2, 3, 4, 5
    assert [model.source_row(r) for r in range(5)] == [1, 2, 0, 4, 3]
    assert marked(model) == [0, 4]
    assert model.next_marked_row() == 0
    assert model.next_marked_row(0) == 4
    assert model.next_marked_row(4) is None
    model.clear_sort()
    assert model.next_marked_row(1) == 3


def test_marks_are_shared_and_cleared_with_the_frame(qtbot, frame):
    holder = pandasmodels.DataFrameHolder(frame)
    model = pandasmodels.DataFrameModel(holder)
    other = pandasmodels.DataFrameModel(holder)
    with qtbot.waitSignal(other.dataChanged) as signal:
        holder.set_row_marks([2])
    assert signal.args is not None
    assert signal.args[2] == [BACKGROUND]  # only the background changed
    assert marked(model) == marked(other) == [2]
    holder.df = base_frame()  # a new frame: the marks belonged to the old one
    assert holder.row_marks is None
    assert marked(model) == []


def test_marks_over_value_colours():
    model = pandasmodels.DataFrameModel(base_frame(), color_values=True)
    plain = model.data(model.index(0, 0), BACKGROUND)
    assert plain is not None  # value colour
    model.set_row_marks([0])
    assert model.data(model.index(0, 0), BACKGROUND) == model.mark_color
    assert model.data(model.index(1, 0), BACKGROUND) is not None  # still value colours
    model.mark_color = gui.QColor("red")
    assert model.data(model.index(0, 0), BACKGROUND) == gui.QColor("red")


def test_bad_marks_are_rejected():
    holder = pandasmodels.DataFrameHolder(base_frame())
    with pytest.raises(ValueError, match="5 flags"):
        holder.set_row_marks(np.array([True, False]))
    with pytest.raises(ValueError, match="outside"):
        holder.set_row_marks([0, 5])
    with pytest.raises(TypeError, match="boolean mask or row positions"):
        holder.set_row_marks([0.5])
    holder.set_row_marks(np.array([], dtype=np.int64))  # no positions: nothing marked
    assert holder.row_marks is not None
    assert not holder.row_marks.any()


def test_viewer_paints_marked_rows(qtbot):
    viewer = pandaswidgets.DataFrameViewer(base_frame())
    qtbot.addWidget(viewer)
    viewer.resize(400, 300)
    viewer.show()
    model = viewer.table_data.get_model(skip_proxies=True)
    model.set_row_marks([0])
    image = viewer.table_data.grab().toImage()
    rect = viewer.table_data.visualRect(model.index(0, 0))
    unmarked = viewer.table_data.visualRect(model.index(2, 0))
    marked_color = image.pixelColor(rect.center().x(), rect.top() + 2)
    plain_color = image.pixelColor(unmarked.center().x(), unmarked.top() + 2)
    assert marked_color != plain_color


def test_marks_lookup_is_cheap_on_many_rows():
    """One array index per `data()` call: the same cost on 2M rows as on a few."""
    rows = 2_000_000
    model = pandasmodels.DataFrameModel(pd.DataFrame({"n": np.arange(rows)}))
    mask = np.zeros(rows, dtype=bool)
    mask[::3] = True
    started = time.perf_counter()
    model.set_row_marks(mask)
    assert time.perf_counter() - started < 0.5
    index = model.index(rows - 1, 0)
    started = time.perf_counter()
    for _ in range(1000):
        model.data(index, BACKGROUND)
    assert time.perf_counter() - started < 0.5
    assert model.next_marked_row(rows - 3) == rows - 2  # 1_999_998 = 3 * 666_666


def test_marks_set_while_the_frame_is_replaced_wait_for_the_new_frame():
    """Marks of a new, shorter frame set inside the reset: no read past its end."""
    holder = pandasmodels.DataFrameHolder(pd.DataFrame({"n": range(10)}))
    # connected before the model: runs between the model's beginReset and its new state
    holder.changed.connect(lambda _origin: holder.set_row_marks([0, 2]))
    model = pandasmodels.DataFrameModel(holder)
    reads: list[object] = []

    def read_all(*_args):  # what a view does on dataChanged
        rows = model.rowCount()
        reads.extend(model.data(model.index(r, 0), BACKGROUND) for r in range(rows))

    model.dataChanged.connect(read_all)
    holder.df = pd.DataFrame({"n": range(3)})  # raised IndexError before
    assert model.rowCount() == 3
    assert [model.data(model.index(r, 0), BACKGROUND) is not None for r in range(3)] == [
        True,
        False,
        True,
    ]
    assert model.next_marked_row(0) == 2


def test_next_marked_row_scans_a_display_order_in_steps(monkeypatch):
    from prettyqt.dataframes.pandasmodels import dataframemodel

    monkeypatch.setattr(dataframemodel, "MARK_SCAN_ROWS", 4)  # several steps on 10 rows
    rows = 10
    model = pandasmodels.DataFrameModel(pd.DataFrame({"n": np.arange(rows)[::-1]}))
    model.set_sort_mode("permutation")
    model.sort(0, constants.ASCENDING)  # display row r = frame row 9 - r
    model.set_row_marks([9, 2])  # display rows 0 and 7
    assert model.next_marked_row() == 0
    assert model.next_marked_row(0) == 7  # in the second step
    assert model.next_marked_row(7) is None
    model.set_row_marks([0])  # display row 9: the last step
    assert model.next_marked_row(3) == 9
    model.set_row_marks(np.zeros(rows, dtype=bool))
    assert model.next_marked_row() is None


def test_nullable_boolean_masks(frame):
    """Masks from a frame's own columns (nulls = not marked), on every backend."""
    data = pd.DataFrame({"n": [3, None, 2, 5, 4]})
    masks = [
        data["n"].convert_dtypes() > 2,  # pandas nullable boolean
        data["n"].convert_dtypes(dtype_backend="pyarrow") > 2,  # bool[pyarrow]
        pa.compute.greater(pa.array([3, None, 2, 5, 4]), 2),  # pyarrow
        pa.chunked_array([pa.array([True, None]), pa.array([False, True, True])]),
        pl.Series([3, None, 2, 5, 4]) > 2,  # polars
    ]
    model = pandasmodels.DataFrameModel(frame)
    for mask in masks:
        model.set_row_marks(mask)
        assert model.row_marks is not None
        assert model.row_marks.dtype == np.bool_
        assert model.row_marks.tolist() == [True, False, False, True, True], mask
    model.set_row_marks(pd.Series([1, 3]))  # positions as a Series
    assert model.row_marks.tolist() == [False, True, False, True, False]
