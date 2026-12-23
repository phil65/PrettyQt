"""Sampled statistics of large, mostly distinct columns (`frames.sampling`)."""

import numpy as np
import pandas as pd
import pyarrow as pa
import pytest

from prettyqt.dataframes import frames, pandaswidgets
from prettyqt.dataframes.frames import sampling


def test_sample_positions_are_distinct_sorted_and_reproducible():
    positions = sampling.sample_positions(1000, 100)
    assert len(set(positions.tolist())) == 100
    assert (np.diff(positions) > 0).all()
    assert (positions == sampling.sample_positions(1000, 100)).all()
    assert len(sampling.sample_positions(10, 100)) == 10


@pytest.mark.parametrize(
    ("copies", "tolerance"),
    [(1, 0.0), (2, 0.1), (10, 0.2)],  # all distinct: exact
)
def test_estimate_distinct_of_evenly_repeated_values(copies, tolerance):
    rng = np.random.default_rng(1)
    rows = 1_000_000
    column = rng.permutation(np.repeat(np.arange(rows // copies), copies))
    _, counts = np.unique(column[sampling.sample_positions(rows)], return_counts=True)
    assert sampling.is_near_unique(counts)
    estimate = sampling.estimate_distinct(counts, rows)
    assert estimate == pytest.approx(rows // copies, rel=tolerance)


def test_estimate_distinct_counts_frequent_values_once():
    # 3 frequent values (10 % of the rows each) plus distinct ones
    counts = np.r_[[1000, 1000, 1000], np.ones(7000, dtype=np.int64)]
    assert sampling.estimate_distinct(counts, 100_000) == 3 + 70_000
    assert sampling.estimate_distinct(np.array([], dtype=np.int64), 10) == 0


@pytest.fixture
def small_sampling(monkeypatch):
    """Sample from 1000 rows on, 200 rows per sample."""
    monkeypatch.setattr(sampling, "SAMPLE_MIN_ROWS", 1000)
    monkeypatch.setattr(sampling, "SAMPLE_ROWS", 200)


@pytest.mark.parametrize("backend", ["pandas", "pandas-arrow", "pyarrow"])
def test_describe_samples_near_unique_columns(small_sampling, backend):
    rows = 5000
    df = pd.DataFrame({
        "id": np.arange(rows, dtype=np.float64),  # distinct: sampled
        "few": np.arange(rows) % 7,  # 7 values: counted exactly
    })
    df.loc[::10, "id"] = np.nan
    frame = {
        "pandas": df,
        "pandas-arrow": df.convert_dtypes(dtype_backend="pyarrow"),
        "pyarrow": pa.Table.from_pandas(df, preserve_index=False),
    }[backend]
    src = frames.as_source(frame)
    stats = src.describe(0, top=5, sample=True)
    assert stats.sample_size == 200
    assert stats.unique == rows - rows // 10  # all distinct: the estimate is exact
    assert stats.null_count == rows // 10
    assert len(stats.top) == 5
    assert all(count == 1 for _, count in stats.top)
    assert (stats.min, stats.max) == (1.0, float(rows - 1))  # still exact
    default = src.describe(0, top=5)  # exact unless asked for
    assert default.sample_size is None
    assert default.unique == rows - rows // 10
    exact = src.describe(1, top=3, sample=True)
    assert exact.sample_size is None
    assert exact.unique == 7
    assert sum(count for _, count in src.describe(1, top=7, sample=True).top) == rows


def test_describe_small_column_is_exact():
    stats = frames.as_source(pd.DataFrame({"a": np.arange(100.0)})).describe(
        0, sample=True
    )
    assert stats.sample_size is None
    assert stats.unique == 100


def test_profile_widget_marks_sampled_statistics(qtbot, small_sampling):
    df = pd.DataFrame({"id": np.arange(5000)})
    widget = pandaswidgets.ColumnProfileWidget(df, "id", sample_top_values=True)
    qtbot.addWidget(widget)
    widget.show()
    assert widget.value_labels["Unique"].text() == "≈5000"
    assert widget.sample_note.isVisible()
    assert "200" in widget.sample_note.text()
    model = widget.top_table.model()
    share = model.data(model.index(0, 2))
    assert share == "0.5%"  # of the 200 sampled rows
    widget.set_column(pd.DataFrame({"a": [1, 1, 2]}), "a")
    assert not widget.sample_note.isVisible()
    assert widget.value_labels["Unique"].text() == "2"


def test_profile_widget_is_exact_by_default(qtbot, small_sampling):
    df = pd.DataFrame({"id": np.arange(5000)})
    widget = pandaswidgets.ColumnProfileWidget(df, "id")
    qtbot.addWidget(widget)
    assert widget.value_labels["Unique"].text() == "5000"
    assert widget.sample_note.isHidden()
    widget.sample_top_values = True
    widget.set_column(df, "id")
    assert widget.value_labels["Unique"].text() == "≈5000"


def test_mostly_null_column_is_counted_exactly(small_sampling):
    column = np.full(5000, np.nan)
    column[::100] = 1.0  # 50 times the same value, 2 or so of them in the sample
    stats = frames.as_source(pd.DataFrame({"a": column})).describe(0, sample=True)
    assert stats.sample_size is None
    assert stats.unique == 1
    assert stats.top == [(1.0, 50)]
