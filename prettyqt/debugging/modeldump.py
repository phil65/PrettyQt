"""Item model contents as indented text.

`dump_model()` prints what a view would show (rows, columns, headers, chosen roles and
optionally the item flags) for any `QAbstractItemModel` or item view, so a model can be
checked without looking at a screen: in a terminal, a test failure or an agent's context.
"""

from typing import TYPE_CHECKING, Any

from prettyqt.qt import QtCore


if TYPE_CHECKING:
    from collections.abc import Sequence


Role = QtCore.Qt.ItemDataRole
Flag = QtCore.Qt.ItemFlag

ROLES: dict[str, Role] = {
    "display": Role.DisplayRole,
    "edit": Role.EditRole,
    "tooltip": Role.ToolTipRole,
    "statustip": Role.StatusTipRole,
    "whatsthis": Role.WhatsThisRole,
    "decoration": Role.DecorationRole,
    "checkstate": Role.CheckStateRole,
    "font": Role.FontRole,
    "foreground": Role.ForegroundRole,
    "background": Role.BackgroundRole,
    "alignment": Role.TextAlignmentRole,
    "sizehint": Role.SizeHintRole,
    "user": Role.UserRole,
}
FLAGS: dict[Flag, str] = {
    Flag.ItemIsSelectable: "select",
    Flag.ItemIsEditable: "edit",
    Flag.ItemIsDragEnabled: "drag",
    Flag.ItemIsDropEnabled: "drop",
    Flag.ItemIsUserCheckable: "check",
    Flag.ItemIsEnabled: "enabled",
    Flag.ItemIsAutoTristate: "tristate",
    Flag.ItemNeverHasChildren: "leaf",
    Flag.ItemIsUserTristate: "usertristate",
}
INDENT = "  "


def _role(role: str | int | Role) -> tuple[str, int]:
    if isinstance(role, str):
        try:
            value = ROLES[role.lower()]
        except KeyError:
            msg = f"Unknown role {role!r}, use one of {', '.join(ROLES)} or an int"
            raise ValueError(msg) from None
        return role.lower(), int(value.value)
    value = int(role.value) if isinstance(role, Role) else int(role)
    name = next((n for n, r in ROLES.items() if int(r.value) == value), str(value))
    return name, value


def format_value(value: Any, max_width: int = 40) -> str:
    """Short, unambiguous text for a value returned by `QAbstractItemModel.data()`."""
    match value:
        case None:
            return "None"
        case bool() | int() | float():
            text = repr(value)
        case str():
            text = repr(value)
        case _ if (name := getattr(value, "name", None)) and isinstance(name, str):
            # Qt enums (CheckState, alignment, ...)
            text = name
        case _ if type(value).__name__ == "QColor":
            text = f"QColor({value.name()})"
        case _ if type(value).__name__ in {"QIcon", "QPixmap", "QImage", "QFont"}:
            is_null = getattr(value, "isNull", None)
            text = type(value).__name__ + (" (null)" if is_null and is_null() else "")
        case _:
            text = repr(value)
    text = text.replace("\n", "\\n")
    return text if len(text) <= max_width else text[: max_width - 1] + "…"


def _column_count(model: QtCore.QAbstractItemModel, parent: QtCore.QModelIndex) -> int:
    try:
        return model.columnCount(parent)
    except TypeError:  # private in QAbstractListModel: one column, flat
        return 0 if parent.isValid() else 1


def _has_children(model: QtCore.QAbstractItemModel, index: QtCore.QModelIndex) -> bool:
    try:
        return model.hasChildren(index)
    except TypeError:  # private in QAbstractTableModel / QAbstractListModel
        return QtCore.QAbstractItemModel.hasChildren(model, index)


def _flags(model: QtCore.QAbstractItemModel, index: QtCore.QModelIndex) -> str:
    flags = model.flags(index)
    names = [name for flag, name in FLAGS.items() if flags & flag]
    return ",".join(names) or "none"


def dump_model(
    source: Any,
    *,
    root: QtCore.QModelIndex | None = None,
    roles: Sequence[str | int | Role] = ("display",),
    columns: Sequence[int] | None = None,
    max_depth: int | None = None,
    max_rows: int = 50,
    max_width: int = 40,
    flags: bool = False,
    fetch_more: bool = False,
) -> str:
    """Return the contents of an item model (or of an item view's model) as text.

    One line per row, children indented under their parent row:
    `[row] cell | cell | ...`, each cell the chosen roles' values (`repr()`-style, so
    `''` and `None` differ). The first lines name the model, its size and its column
    headers (`number=header`).

    Args:
        source: A `QAbstractItemModel`, or an item view: then its model, its root
            index and its visible columns are used.
        root: Parent index to start from (default: the view's root index, else the
            invisible root).
        roles: Roles to show per cell, by name (`display`, `edit`, `tooltip`,
            `checkstate`, `decoration`, `user`, ...) or number.
        columns: Columns to show (default: all, minus the ones a view hides).
        max_depth: Levels below `root` to show (default: all).
        max_rows: Rows shown per parent; the rest are counted.
        max_width: Characters per value before it is cut.
        flags: Append each row's item flags (of its first shown column).
        fetch_more: Call `fetchMore()` while `canFetchMore()` (lazy models).
    """
    view = source if hasattr(source, "rootIndex") else None
    model: QtCore.QAbstractItemModel = view.model() if view is not None else source
    if model is None:
        return f"{type(source).__name__}: no model"
    if root is None:
        root = view.rootIndex() if view is not None else QtCore.QModelIndex()
    role_list = [_role(r) for r in roles]
    if columns is None:
        columns = range(_column_count(model, root))
        if view is not None and hasattr(view, "isColumnHidden"):
            columns = [c for c in columns if not view.isColumnHidden(c)]
    columns = list(columns)

    def header(column: int) -> str:
        text = model.headerData(column, QtCore.Qt.Orientation.Horizontal)
        return f"{column}={format_value(text, max_width)}"

    size = f"rows={model.rowCount(root)}, columns={_column_count(model, root)}"
    lines = [
        f"{type(model).__name__}: {size}",
        "columns: " + " | ".join(header(c) for c in columns),
    ]

    def value(index: QtCore.QModelIndex, name: str, role: int) -> str:
        data = model.data(index, role)
        if name == "checkstate" and isinstance(data, int):  # PyQt: plain int
            data = QtCore.Qt.CheckState(data)
        return format_value(data, max_width)

    def cell(index: QtCore.QModelIndex) -> str:
        values = [(n, value(index, n, r)) for n, r in role_list]
        if len(values) == 1:
            return values[0][1]
        return " ".join(f"{name}={value}" for name, value in values)

    def visit(parent: QtCore.QModelIndex, depth: int) -> None:
        if fetch_more:
            while model.canFetchMore(parent):
                model.fetchMore(parent)
        rows = model.rowCount(parent)
        prefix = INDENT * depth
        for row in range(min(rows, max_rows)):
            cells = [model.index(row, c, parent) for c in columns]
            first = model.index(row, 0, parent)
            line = f"{prefix}[{row}] " + " | ".join(cell(i) for i in cells)
            if flags and cells:
                line += f"  ({_flags(model, cells[0])})"
            lines.append(line)
            if not _has_children(model, first):
                continue
            if max_depth is not None and depth + 1 >= max_depth:
                lines.append(f"{prefix}{INDENT}… children not shown (max_depth)")
            else:
                visit(first, depth + 1)
        if rows > max_rows:
            lines.append(f"{prefix}… {rows - max_rows} more rows")
        if not fetch_more and model.canFetchMore(parent):
            lines.append(f"{prefix}… more rows to fetch (canFetchMore)")

    visit(root, 0)
    return "\n".join(lines)
