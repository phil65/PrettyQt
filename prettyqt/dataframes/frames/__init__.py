"""Backend-agnostic, Qt-free access to dataframes.

`FrameSource` is the protocol the Qt models of `prettyqt.dataframes` are built on.
`as_source` wraps a pandas DataFrame / Series, a pyarrow Table / RecordBatch or a
polars DataFrame (polars is only imported when a polars frame is passed). Objects that
already follow the protocol (e.g. a lazy source of an application) are returned unchanged.
"""

from typing import Any

import pandas as pd
import pyarrow as pa

from prettyqt.dataframes.frames.arrowsource import ArrowSource, kind_for_arrow_type
from prettyqt.dataframes.frames.chunkcache import ChunkCache
from prettyqt.dataframes.frames.formatters import (
    FormatOptions,
    format_chunk,
    formatter_for,
)
from prettyqt.dataframes.frames.pandassource import PandasSource, kind_for_pandas_dtype
from prettyqt.dataframes.frames.source import (
    ColumnChunk,
    ColumnInfo,
    ColumnStats,
    EditableSource,
    FrameSource,
    Kind,
    PermutableSource,
    SortableSource,
    format_name,
)


def is_polars_frame(obj: Any) -> bool:
    """True for a polars DataFrame, without importing polars."""
    cls = type(obj)
    return cls.__module__.startswith("polars") and cls.__name__ == "DataFrame"


def as_source(obj: Any) -> FrameSource:
    """Wrap a supported frame in its `FrameSource` adapter."""
    if isinstance(obj, pd.DataFrame | pd.Series):
        return PandasSource(obj)
    if isinstance(obj, pa.Table | pa.RecordBatch):
        return ArrowSource(obj)
    if is_polars_frame(obj):
        from prettyqt.dataframes.frames.polarssource import PolarsSource

        return PolarsSource(obj)
    if isinstance(obj, FrameSource):
        return obj
    msg = f"Unsupported frame type: {type(obj).__qualname__}"
    raise TypeError(msg)


__all__ = [
    "ArrowSource",
    "ChunkCache",
    "ColumnChunk",
    "ColumnInfo",
    "ColumnStats",
    "EditableSource",
    "FormatOptions",
    "FrameSource",
    "Kind",
    "PandasSource",
    "PermutableSource",
    "SortableSource",
    "as_source",
    "format_chunk",
    "format_name",
    "formatter_for",
    "is_polars_frame",
    "kind_for_arrow_type",
    "kind_for_pandas_dtype",
]
