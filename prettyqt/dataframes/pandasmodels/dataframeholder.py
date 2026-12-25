"""A shared, observable container for one frame (pandas, polars, pyarrow)."""

import json
from typing import Any
import uuid

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from prettyqt import core
from prettyqt.dataframes.frames import FrameSource, as_source


def _as_numpy(marks: Any) -> np.ndarray:
    """NumPy values of a mask / positions; nullable booleans with nulls as False.

    pandas (nullable or Arrow-backed), pyarrow and polars boolean arrays with nulls would
    become object arrays through `np.asarray`.
    """
    if isinstance(marks, pd.Series | pd.Index | pd.api.extensions.ExtensionArray):
        if pd.api.types.is_bool_dtype(marks.dtype):
            return np.asarray(marks.to_numpy(dtype=np.bool_, na_value=False))
        return np.asarray(marks.to_numpy())
    if isinstance(marks, pa.Array | pa.ChunkedArray):
        if pa.types.is_boolean(marks.type):
            marks = pc.fill_null(marks, False)
        return np.asarray(marks.to_numpy(zero_copy_only=False))
    module = type(marks).__module__
    if module.startswith("polars") and hasattr(marks, "fill_null"):  # a polars Series
        if str(marks.dtype) == "Boolean":
            marks = marks.fill_null(False)
        return np.asarray(marks.to_numpy())
    return np.asarray(marks)


def _row_mask(marks: Any, rows: int) -> np.ndarray:
    """A boolean mask of `rows` flags from a mask or from row positions."""
    marks = _as_numpy(marks)
    if marks.dtype == np.bool_:
        if marks.ndim != 1 or len(marks) != rows:
            msg = f"Row marks need {rows} flags, got shape {marks.shape}"
            raise ValueError(msg)
        return marks
    if marks.ndim != 1 or not (marks.size == 0 or np.issubdtype(marks.dtype, np.integer)):
        msg = f"Row marks must be a boolean mask or row positions, got {marks.dtype}"
        raise TypeError(msg)
    positions = marks.astype(np.intp, copy=False)
    if positions.size and (positions.min() < 0 or positions.max() >= rows):
        msg = "Row marks contain positions outside the frame"
        raise ValueError(msg)
    mask = np.zeros(rows, dtype=np.bool_)
    mask[positions] = True
    return mask


class DataFrameHolder(core.Object):
    """Holds the current frame for several models / widgets (GUI thread only).

    Frame operations like `rename` or `astype` return a new frame instead of changing
    the old one. Models that share a holder always see the current frame: replacing it
    emits `about_to_change` and `changed`, and every model except the one that made the
    change (the `origin`) resets itself.

    Accepts a pandas DataFrame / Series (a Series is stored as a one-column frame), a
    pyarrow Table, a polars DataFrame or any `FrameSource`. `df` is the native frame,
    `source` the backend-agnostic adapter the table models read through.

    `row_order` is an optional display order (row positions, see `set_row_order`):
    a sort that only changes what the views show, without copying the frame.
    Replacing the frame clears it.

    `row_marks` is an optional set of marked rows (a boolean mask by row position, see
    `set_row_marks`): display only, e.g. to highlight the rows of a selection made
    elsewhere. The models paint marked rows with their `mark_color`. Replacing the frame
    clears it.
    """

    about_to_change = core.Signal(object)
    changed = core.Signal(object)
    row_order_about_to_change = core.Signal(object)
    row_order_changed = core.Signal(object)
    row_marks_changed = core.Signal(object)

    def __init__(self, df: Any = None, **kwargs):
        super().__init__(**kwargs)
        self._df: Any = None
        self._source: FrameSource | None = None
        self._row_order: np.ndarray | None = None
        self._row_marks: np.ndarray | None = None
        self.drag_id = uuid.uuid4().hex
        """Names this holder in the MIME data of its models."""
        self._store(df)

    def _store(self, df: Any):
        self._row_order = None
        self._row_marks = None
        if isinstance(df, pd.Series):
            df = df.to_frame()
        if df is None:
            self._df, self._source = None, None
        elif isinstance(df, FrameSource) and not isinstance(df, pd.DataFrame):
            self._df, self._source = df.native, df
        else:
            self._df, self._source = df, None  # adapter created on first use

    @property
    def df(self) -> Any:
        """The native frame (pandas DataFrame, pyarrow Table, polars DataFrame)."""
        return self._df

    @df.setter
    def df(self, df: Any):
        self.set_df(df)

    @property
    def source(self) -> FrameSource | None:
        if self._source is None and self._df is not None:
            self._source = as_source(self._df)
        return self._source

    def set_df(self, df: Any, origin: Any = None):
        """Replace the frame. `origin` is passed on with the signals."""
        self.about_to_change.emit(origin)
        self._store(df)
        self.changed.emit(origin)

    @property
    def row_order(self) -> np.ndarray | None:
        """Display order of the rows (row positions), None for the frame's order."""
        return self._row_order

    def set_row_order(self, order: Any, origin: Any = None):
        """Show the rows in another order without touching the frame.

        Args:
            order: One row position per row (a permutation, e.g. from
                `PermutableSource.argsort`), or None for the frame's own order.
                Stored as an integer array: 8 bytes per row.
            origin: Passed on with the signals.
        """
        if order is not None:
            order = np.asarray(order, dtype=np.intp)
            rows = 0 if self.source is None else self.source.row_count
            if order.ndim != 1 or len(order) != rows:
                msg = f"Row order needs {rows} positions, got shape {order.shape}"
                raise ValueError(msg)
            if rows and (order.min() < 0 or order.max() >= rows):
                msg = "Row order contains positions outside the frame"
                raise ValueError(msg)
        self.row_order_about_to_change.emit(origin)
        self._row_order = order
        self.row_order_changed.emit(origin)

    @property
    def row_marks(self) -> np.ndarray | None:
        """Marked rows: a boolean mask by row position (frame order), or None."""
        return self._row_marks

    def set_row_marks(self, marks: Any, origin: Any = None):
        """Mark rows for display (e.g. highlight them) without touching the frame.

        Positions are frame row positions (not display rows): the marks follow a
        display-only sort. The frame and `row_order` stay as they are.

        Args:
            marks: A boolean mask with one entry per row (1 byte per row; NumPy, or a
                pandas / pyarrow / polars boolean array, whose nulls count as not
                marked), integer row positions (converted to a mask), or None to clear
                the marks.
            origin: Passed on with the signal.
        """
        if marks is not None:
            rows = 0 if self.source is None else self.source.row_count
            marks = _row_mask(marks, rows)
        self._row_marks = marks
        self.row_marks_changed.emit(origin)


class DataFrameHolderMixin:
    """Model mixin: keeps `self.df` in a (possibly shared) DataFrameHolder.

    Call `_init_holder` from `__init__` after the Qt base class is initialized.
    Assigning `self.df` replaces the holder's frame; the model itself is then expected
    to emit the matching signals (e.g. inside `change_layout()`), while all other
    models of the holder are reset.
    """

    _holder: DataFrameHolder

    def _init_holder(self, df: Any):
        if isinstance(df, DataFrameHolder):
            holder = df
        else:
            holder = DataFrameHolder(df, parent=self)
        self._holder = holder
        holder.about_to_change.connect(self._on_holder_about_to_change)
        holder.changed.connect(self._on_holder_changed)

    @property
    def holder(self) -> DataFrameHolder:
        return self._holder

    @property
    def df(self) -> Any:
        return self._holder.df

    @df.setter
    def df(self, df: Any):
        self._holder.set_df(df, origin=self)

    @property
    def source(self) -> FrameSource | None:
        return self._holder.source

    # drag and drop: rows only mean something for the frame they were dragged from

    def _get_drag_source(self) -> str:
        """Id for the MIME data, the same for all models of the holder."""
        return self._holder.drag_id

    def _rows_to_mime(self, mime_type: str, rows: list[int]) -> core.MimeData:
        mime_data = core.MimeData()
        data = {"source": self._get_drag_source(), "rows": rows}
        mime_data.set_json_data(mime_type, data)
        return mime_data

    def _rows_from_mime(
        self, mime_data: core.QMimeData, mime_type: str, count: int
    ) -> list[int]:
        """The dragged rows; [] for another frame, column or type of data.

        Args:
            mime_data: The dragged data
            mime_type: MIME type to read
            count: Number of rows there are, for a frame which changed meanwhile
        """
        if not mime_data.hasFormat(mime_type):
            return []
        try:
            data = json.loads(bytes(mime_data.data(mime_type).data()))
        except ValueError:
            return []
        if not isinstance(data, dict) or data.get("source") != self._get_drag_source():
            return []
        rows = data.get("rows")
        if not isinstance(rows, list) or not all(row in range(count) for row in rows):
            return []
        return rows

    def _on_holder_about_to_change(self, origin: Any):
        if origin is not self:
            self.beginResetModel()  # ty: ignore[missing-attribute]

    def _on_holder_changed(self, origin: Any):
        if origin is not self:
            self.endResetModel()  # ty: ignore[missing-attribute]
