"""Cell values as text to edit, and back (Qt-free)."""

import datetime as dt
import decimal
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from prettyqt.dataframes.frames.source import Kind


if TYPE_CHECKING:
    from collections.abc import Iterable


_ISO_TYPES = (dt.date, dt.time, pd.Period, decimal.Decimal)
_NOT_AS_TEXT = {Kind.BINARY, Kind.NESTED}


def edit_text(value: Any, kind: Kind) -> str | None:
    """Return the exact text of a cell value, None if it can't be edited as text."""
    if isinstance(value, np.number):
        value = value.item()
    match value:
        case None:
            return None if kind in _NOT_AS_TEXT else ""
        case str():
            return value
        case int() | float() | complex():
            return repr(value)
        case dt.timedelta():
            return str(pd.Timedelta(value))
        case _ if isinstance(value, _ISO_TYPES):  # incl. datetime and Timestamp
            return str(value)
    return None


def parse_edit_text(  # noqa: PLR0911
    text: str, value: Any, kind: Kind, dtype: Any = None
) -> Any:
    """Return the new cell value for an edited text.

    The type is the one of the old `value`, for a missing value the column's. An empty
    text means a missing value, unless the old value is a string.

    Raises:
        ValueError: The text is no value of this type
        ArithmeticError: The text is no decimal number
    """
    if isinstance(value, str) and kind != Kind.CATEGORICAL:
        return text
    if not text:
        return None
    if (categories := getattr(dtype, "categories", None)) is not None:
        return _parse_category(text, categories)
    match value:
        case None:
            return _parse_kind(text, kind, dtype)
        case str():
            return text
        case bool() | np.bool():
            return _parse_bool(text)
        case int() | np.integer():
            return int(text)
        case float() | np.floating():
            return float(text)
        case complex() | np.complexfloating():
            return complex(text)
        case decimal.Decimal():
            return decimal.Decimal(text)
        case pd.Timestamp():
            return _parse_timestamp(text, value.tz)
        case dt.datetime():
            return _parse_timestamp(text, value.tzinfo).to_pydatetime()
        case dt.date():
            return dt.date.fromisoformat(text)
        case dt.time():
            return dt.time.fromisoformat(text)
        case pd.Timedelta():
            return pd.Timedelta(text)
        case dt.timedelta():
            delta = pd.Timedelta(text)
            return delta.to_pytimedelta() if isinstance(delta, pd.Timedelta) else None
        case pd.Period():
            return pd.Period(text, freq=value.freq)
    msg = f"Can't edit a {type(value).__name__} as text"
    raise ValueError(msg)


def _parse_kind(text: str, kind: Kind, dtype: Any) -> Any:  # noqa: PLR0911
    """The value for a cell without one: only the column tells the type."""
    match kind:
        case Kind.INTEGER:
            return int(text)
        case Kind.FLOAT:
            return complex(text) if getattr(dtype, "kind", "") == "c" else float(text)
        case Kind.DECIMAL:
            return decimal.Decimal(text)
        case Kind.BOOLEAN:
            return _parse_bool(text)
        case Kind.DATETIME if isinstance(dtype, pd.PeriodDtype):
            return pd.Period(text, freq=dtype.freq)
        case Kind.DATETIME:
            if isinstance(dtype, pd.ArrowDtype):
                dtype = dtype.pyarrow_dtype
            return _parse_timestamp(text, getattr(dtype, "tz", None))
        case Kind.DATE:
            return dt.date.fromisoformat(text)
        case Kind.TIME:
            return dt.time.fromisoformat(text)
        case Kind.DURATION:
            return pd.Timedelta(text)
    return text


def _parse_category(text: str, categories: Iterable[Any]) -> Any:
    for category in categories:
        if edit_text(category, Kind.CATEGORICAL) == text:
            return category
    msg = f"{text!r} is no category"
    raise ValueError(msg)


def _parse_bool(text: str) -> bool:
    match text.strip().lower():
        case "true" | "1":
            return True
        case "false" | "0":
            return False
    msg = f"{text!r} is no boolean"
    raise ValueError(msg)


def _parse_timestamp(text: str, tz: Any) -> Any:
    """A timestamp in the time zone (which a text without one gets)."""
    stamp = pd.Timestamp(text)
    if stamp is pd.NaT or tz is None:
        return stamp
    return stamp.tz_localize(tz) if stamp.tz is None else stamp.tz_convert(tz)
