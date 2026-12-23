"""`FrameSource` adapter for pandas DataFrames (the first-class backend)."""

from functools import cached_property
import math
import time
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
from pandas.api import types as ptypes
import pyarrow as pa

from prettyqt.dataframes.frames import sampling
from prettyqt.dataframes.frames.arrowsource import (
    arrow_argsort,
    kind_for_arrow_type,
    pc,
    take_rows,
    top_counts,
    value_counts,
)
from prettyqt.dataframes.frames.source import ColumnChunk, ColumnInfo, ColumnStats, Kind


if TYPE_CHECKING:
    from collections.abc import Sequence


def kind_for_pandas_dtype(dtype: Any) -> Kind:  # noqa: PLR0911
    """Map a pandas / NumPy dtype (incl. `pd.ArrowDtype`, or its name) to a `Kind`."""
    if isinstance(dtype, str):
        dtype = ptypes.pandas_dtype(dtype)
    if isinstance(dtype, pd.ArrowDtype):
        return kind_for_arrow_type(dtype.pyarrow_dtype)
    if isinstance(dtype, pd.CategoricalDtype):
        return Kind.CATEGORICAL
    if ptypes.is_bool_dtype(dtype):
        return Kind.BOOLEAN
    if ptypes.is_integer_dtype(dtype):
        return Kind.INTEGER
    if ptypes.is_float_dtype(dtype) or ptypes.is_complex_dtype(dtype):
        return Kind.FLOAT
    if ptypes.is_datetime64_any_dtype(dtype) or isinstance(dtype, pd.PeriodDtype):
        return Kind.DATETIME
    if ptypes.is_timedelta64_dtype(dtype):
        return Kind.DURATION
    if isinstance(dtype, pd.StringDtype):
        return Kind.STRING
    return Kind.OBJECT


_GIL_STEP = 1 << 14
"""Rows per step of scans that hold the GIL (well below a millisecond each)."""


def _object_null_count(values: np.ndarray) -> int:
    """Missing values of an object array, yielding the GIL between steps.

    isna of Python objects holds the GIL for its whole loop, and a thread waiting
    for the GIL gets it only after the 5 ms switch interval: a GUI thread would wait
    that long for each call into Python while this runs in a worker. Steps with a
    `sleep(0)` in between hand the GIL over right away.
    """
    count = 0
    for start in range(0, len(values), _GIL_STEP):
        count += int(pd.isna(values[start : start + _GIL_STEP]).sum())
        time.sleep(0)
    return count


def _is_arrow_backed(dtype: Any) -> bool:
    return isinstance(dtype, pd.ArrowDtype) or (
        isinstance(dtype, pd.StringDtype) and dtype.storage == "pyarrow"
    )


def _arrow_data(series: pd.Series) -> pa.ChunkedArray | None:
    """The Arrow data of an Arrow-backed series (no copy), else None."""
    if not _is_arrow_backed(series.dtype):
        return None
    data = getattr(series.array, "_pa_array", None)
    return data if isinstance(data, pa.ChunkedArray) else None


def _is_plain_arrow(data: pa.ChunkedArray) -> bool:
    """Numbers, booleans, strings: Arrow's results equal pandas' (no timestamps)."""
    typ = data.type
    return (
        pa.types.is_integer(typ)
        or pa.types.is_floating(typ)
        or pa.types.is_decimal(typ)
        or pa.types.is_boolean(typ)
        or pa.types.is_string(typ)
        or pa.types.is_large_string(typ)
    )


def _count_values(
    series: pd.Series, top: int
) -> tuple[np.ndarray, list[tuple[Any, Any]]] | None:
    """Count of each distinct non-null value (first seen first) and the `top` ones.

    One hash pass (no full sort), in Arrow for Arrow numbers and strings. None for
    unhashable objects.
    """
    data = _arrow_data(series)
    if data is not None and _is_plain_arrow(data):
        arrow_counts = value_counts(data)  # in Arrow: no pandas index of all values
        counts = arrow_counts.field("counts").to_numpy(zero_copy_only=False)
        return counts, top_counts(arrow_counts, top)  # NaN: None (by `_python`)
    try:
        value_counts_ = series.value_counts(dropna=True, sort=False)
    except TypeError:  # unhashable objects
        return None
    value_counts_ = value_counts_[value_counts_ > 0]  # unused categories: count 0
    top_values = list(value_counts_.nlargest(top, keep="first").items())
    return value_counts_.to_numpy(dtype=np.int64), top_values


def numpy_argsort(values: np.ndarray, descending: bool = False) -> np.ndarray:
    """Stable argsort of a NumPy array (numbers, bools, datetimes), NaN / NaT last."""
    if not descending:
        return np.argsort(values, kind="stable")  # NumPy sorts NaN / NaT last
    # Descending and stable: sort the reversed array ascending and reverse the
    # result (ties end up in their original order), then move the nulls (now in
    # front) to the end.
    n = len(values)
    positions = (n - 1) - np.argsort(values[::-1], kind="stable")[::-1]
    match values.dtype.kind:
        case "f" | "c":
            nulls = int(np.isnan(values).sum())
        case "m" | "M":
            nulls = int(np.isnat(values).sum())
        case _:
            nulls = 0
    if nulls:
        positions = np.concatenate((positions[nulls:], positions[:nulls]))
    return positions.astype(np.intp, copy=False)


def _python(value: Any) -> Any:
    """NumPy scalars to builtins (pandas results of min / max / mean)."""
    if isinstance(value, np.generic):
        value = value.item()
    if value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _chunk(series: pd.Series) -> ColumnChunk:
    nulls = series.isna().to_numpy(dtype=bool)
    values = series.tolist()
    if nulls.any():
        values = [None if n else v for v, n in zip(values, nulls)]
    return ColumnChunk(values, nulls)


class PandasSource:
    """Source over a pandas DataFrame (a Series is shown as a one-column frame).

    Supports every pandas dtype, incl. pyarrow-backed ones (`string[pyarrow]`,
    `pd.ArrowDtype`). Implements the optional `SortableSource`, `PermutableSource` and
    `EditableSource` hooks: `set_value` writes in place (`DataFrame.iat`).
    """

    backend = "pandas"

    def __init__(self, df: pd.DataFrame | pd.Series):
        self._df = df.to_frame() if isinstance(df, pd.Series) else df

    @property
    def native(self) -> pd.DataFrame:
        return self._df

    @property
    def row_count(self) -> int:
        return len(self._df)

    @cached_property
    def columns(self) -> Sequence[ColumnInfo]:
        return [
            ColumnInfo(name, str(dtype), kind_for_pandas_dtype(dtype), dtype)
            for name, dtype in zip(self._df.columns, self._df.dtypes)
        ]

    def _column(self, column: int) -> pd.Series:
        return self._df.iloc[:, column]

    def fetch(self, start: int, stop: int, columns: Sequence[int]) -> list[ColumnChunk]:
        window = self._df.iloc[start:stop]  # a view (copy-on-write)
        return [_chunk(window.iloc[:, j]) for j in columns]

    def fetch_rows(self, rows: np.ndarray, columns: Sequence[int]) -> list[ColumnChunk]:
        chunks = []
        for j in columns:
            series = self._column(j)
            if _is_arrow_backed(series.dtype):
                # pandas' take on a chunked Arrow array concatenates all chunks
                chunks.append(take_rows(pa.array(series.array), rows))
            else:
                chunks.append(_chunk(series.iloc[rows]))
        return chunks

    def fetch_arrow(self, start: int, stop: int, columns: Sequence[int]) -> pa.Table:
        window = self._df.iloc[start:stop, list(columns)]
        names = [str(c) for c in window.columns]
        arrays = [pa.array(window.iloc[:, j]) for j in range(window.shape[1])]
        return pa.table(arrays, names=names)

    def null_count(self, column: int) -> int:
        series = self._column(column)
        if (data := _arrow_data(series)) is not None:
            return data.null_count  # Arrow keeps it per chunk: no scan
        if series.dtype == object:
            return _object_null_count(series.to_numpy())
        return int(series.isna().sum())

    def nbytes(self, column: int) -> int:
        return int(self._column(column).nbytes)

    def value_range(self, column: int) -> tuple[float, float] | None:
        info = self.columns[column]
        if not (info.kind.is_numeric or info.kind == Kind.BOOLEAN):
            return None
        series = self._column(column)
        if ptypes.is_complex_dtype(series.dtype):
            series = series.abs()
        try:
            lo, hi = self._min_max(series)
        except TypeError:
            return None
        if lo is None or hi is None:
            return None
        return float(lo), float(hi)

    def value_counts(
        self, column: int, limit: int | None = None
    ) -> list[tuple[Any, int]]:
        counts = self._column(column).value_counts(dropna=True, sort=True)
        if limit is not None:
            counts = counts.head(limit)
        return [(_python(k), int(v)) for k, v in counts.items()]

    def categories(self, column: int) -> list[Any] | None:
        dtype = self._column(column).dtype
        if isinstance(dtype, pd.CategoricalDtype):
            return [_python(c) for c in dtype.categories]
        if isinstance(dtype, pd.ArrowDtype) and pa.types.is_dictionary(
            dtype.pyarrow_dtype
        ):
            return _arrow_dictionary(self._column(column))
        return None

    @staticmethod
    def _min_max(series: pd.Series) -> tuple[Any, Any]:
        """Smallest and largest value (one pass for Arrow numbers / strings).

        NumPy numbers are reduced in place (pandas copies a float column to skip
        NaN); NumPy releases the GIL there, so a worker doesn't stall the GUI.
        """
        data = _arrow_data(series)
        if data is not None and _is_plain_arrow(data):
            result = pc.min_max(data)  # like pandas: nulls and NaN skipped
            return result["min"].as_py(), result["max"].as_py()
        dtype = series.dtype
        if isinstance(dtype, np.dtype) and dtype.kind in "iuf" and len(series):
            values = series.to_numpy()
            if dtype.kind == "f":  # fmin / fmax skip NaN (NaN only if all are)
                lo, hi = np.fmin.reduce(values), np.fmax.reduce(values)
            else:
                lo, hi = values.min(), values.max()
            return _python(lo), _python(hi)
        return _python(series.min()), _python(series.max())

    def describe(
        self, column: int, top: int = 10, *, sample: bool = False
    ) -> ColumnStats:
        info = self.columns[column]
        series = self._column(column)
        lo = hi = mean = std = None
        orderable = info.kind.is_numeric or info.kind.is_temporal
        if orderable or info.kind == Kind.STRING:
            try:
                lo, hi = self._min_max(series)
            except TypeError:
                lo = hi = None
        if info.kind.is_numeric and not ptypes.is_complex_dtype(series.dtype):
            mean, std = _python(series.mean()), _python(series.std())
        null_count = self.null_count(column)
        unique: int | None = None
        top_values: list[tuple[Any, Any]] = []
        sample_size = None
        if sample and len(series) >= sampling.SAMPLE_MIN_ROWS:
            positions = sampling.sample_positions(len(series))
            counted = _count_values(series.take(positions), top)
            if counted is not None and sampling.is_near_unique(counted[0]):
                valid = len(series) - null_count
                unique = sampling.estimate_distinct(counted[0], valid)
                top_values, sample_size = counted[1], len(positions)
        if sample_size is None and (counted := _count_values(series, top)) is not None:
            unique, top_values = len(counted[0]), counted[1]
        return ColumnStats(
            count=len(series),
            null_count=null_count,
            unique=unique,
            min=lo,
            max=hi,
            mean=None if mean is None else float(mean),
            std=None if std is None else float(std),
            top=[(_python(k), int(v)) for k, v in top_values],
            sample_size=sample_size,
        )

    def argsort(self, column: int, descending: bool = False) -> np.ndarray:
        # By position (labels are ambiguous for duplicate columns) and stable, so
        # sorting by one column after another keeps the earlier order for ties.
        series = self._column(column)
        dtype = series.dtype
        if _is_arrow_backed(dtype):
            # Arrow-backed (the default `str` dtype of pandas 3): Arrow's sort kernel,
            # on the column's own buffers (no conversion).
            return arrow_argsort(pa.array(series.array), descending)
        if isinstance(dtype, np.dtype) and dtype.kind in "biufmM":
            return numpy_argsort(series.to_numpy(copy=False), descending)
        if not descending:
            positions = series.argsort(kind="stable").to_numpy()  # NaN last
        else:
            # argsort can't sort descending; this keeps ties stable and NaN last
            ranked = series.reset_index(drop=True)
            ranked = ranked.sort_values(ascending=False, kind="stable")
            positions = ranked.index.to_numpy()
        return np.asarray(positions, dtype=np.intp)

    def sort(self, column: int, descending: bool = False) -> pd.DataFrame:
        return self._df.take(self.argsort(column, descending))

    def set_value(self, row: int, column: int, value: Any) -> None:
        self._df.iat[row, column] = value


def _arrow_dictionary(series: pd.Series) -> list[Any]:
    array = pa.array(series)
    if isinstance(array, pa.ChunkedArray):
        if array.num_chunks == 0:
            return []
        array = array.unify_dictionaries().chunk(0)
    return array.dictionary.to_pylist()
