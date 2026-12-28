"""Per-kind display formatters (Qt-free, applied to one chunk at a time)."""

from collections.abc import Callable
from dataclasses import dataclass
import math
from typing import TYPE_CHECKING, Any

from prettyqt.dataframes.frames.source import Kind


if TYPE_CHECKING:
    import numpy as np


Formatter = Callable[[Any], str]
_MAX_UNROUNDED_LENGTH = 15


@dataclass(frozen=True, slots=True)
class FormatOptions:
    """How cell values are turned into display text."""

    float_precision: int | None = None
    """Significant digits for floats.

    By default all digits of values up to 15 characters (without the noise of
    calculations: `0.1 + 0.2` is `0.3`), and six digits of longer ones.
    """
    thousands_separator: bool = False
    """Group digits of integers and floats (`1,234,567`)."""
    null_text: str = ""
    """Text shown for missing values."""
    max_text_length: int = 200
    """Longer texts are cut and end with an ellipsis (the tooltip shows all)."""


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def formatter_for(kind: Kind, options: FormatOptions) -> Formatter:
    """Return a function that formats one non-null value of the given kind."""
    limit = options.max_text_length
    sep = "," if options.thousands_separator else ""
    match kind:
        case Kind.FLOAT:
            precision = options.float_precision
            spec = f"{sep}.{6 if precision is None else precision}g"

            def fmt_float(value: Any) -> str:
                if not isinstance(value, float):
                    return str(value)  # complex
                if math.isnan(value):
                    return "NaN"
                if precision is None:
                    # 15 digits keep every number typed in or read from a file, without
                    # the noise of calculations: 299999.97000000003, 110.00000000000001
                    text = format(value, ".15g")
                    if len(text) <= _MAX_UNROUNDED_LENGTH:
                        text = format(value, ",.15g") if sep else text
                        return text if any(c in text for c in ".ei") else text + ".0"
                text = format(value, spec)
                if value.is_integer() and "." not in text and "e" not in text:
                    return text + ".0"
                return text

            return fmt_float
        case Kind.INTEGER if sep:
            return lambda value: format(value, sep)
        case Kind.INTEGER | Kind.DECIMAL:
            return str
        case Kind.STRING | Kind.CATEGORICAL | Kind.OBJECT | Kind.NESTED | Kind.BINARY:
            return lambda value: _truncate(str(value), limit)
        case _:
            return str


def format_chunk(
    values: list[Any], nulls: np.ndarray, formatter: Formatter, null_text: str
) -> list[str]:
    """Format a chunk of values; missing values become `null_text`."""
    if nulls.any():
        return [
            null_text if is_null else formatter(value)
            for value, is_null in zip(values, nulls.tolist())
        ]
    return [formatter(value) for value in values]
