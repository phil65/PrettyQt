import logging
import logging.config
import re
from typing import TYPE_CHECKING

import numpy as np


if TYPE_CHECKING:
    from collections.abc import Iterable


logger = logging.getLogger(__name__)

# A cell of tab-separated text: quoted (only up to the next separator), or as it is.
_CELL = re.compile(r'"((?:[^"]|"")*+)"(?=[\t\r\n]|\Z)|([^\t\r\n]*)')
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def to_clipboard_text(rows: Iterable[Iterable[str]]) -> str:
    """Join cells to tab-separated text as spreadsheets do.

    Cells with a tab or line break (or which look quoted) are quoted, all others are
    written as they are.
    """
    return "\n".join("\t".join(_quoted(cell) for cell in row) for row in rows)


def _quoted(cell: str) -> str:
    if cell.startswith('"') or any(c in cell for c in "\t\r\n"):
        return '"' + cell.replace('"', '""') + '"'
    return cell


def from_clipboard_text(text: str) -> list[list[str]]:
    """Split tab-separated text into rows of cells, see `to_clipboard_text`."""
    rows: list[list[str]] = [[]]
    pos = 0
    while match := _CELL.match(text, pos):
        quoted, plain = match.groups()
        rows[-1].append(plain if quoted is None else quoted.replace('""', '"'))
        pos = match.end()
        if pos == len(text):
            break
        if line_break := _LINE_BREAK.match(text, pos):
            pos = line_break.end()
            if pos == len(text):  # the last row ends with a line break, too
                break
            rows.append([])
        else:
            pos += 1  # the tab
    return rows


def infer_type(text: str):
    try:
        if float(text).is_integer():
            return int(text)
        return float(text)
    except TypeError, ValueError:
        return text


def format_name(name) -> str:
    if isinstance(name, tuple | list):
        return " | ".join(str(i) for i in name)
    return str(name)


def is_nan(obj) -> bool:
    try:
        return np.isnan(obj) if isinstance(obj, float) else False
    except TypeError:
        return False
