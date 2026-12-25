import decimal
import enum
import logging
import numbers
from typing import TYPE_CHECKING, Any

from prettyqt import constants, core
from prettyqt.utils import classhelpers


if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence


logger = logging.getLogger(__name__)


def coerce_edit_value(old: Any, new: Any) -> Any:
    """Convert an edited value to the type of the current field value.

    Editors can only deliver what they know: Qt's default delegate edits values of
    unknown type (lists, dicts, enums, nested objects, ...) with a line edit, and
    committing it would overwrite the value with a string. Strings are converted for
    int, float and enum values and refused for every other non-str value.

    Raises:
        ValueError: if the value can't be converted.
    """
    match old:
        case enum.Enum() if not isinstance(new, type(old)):
            enum_cls = type(old)
            if isinstance(new, str) and (name := new.rpartition(".")[2]) in (
                enum_cls.__members__
            ):
                return enum_cls[name]
            return enum_cls(new)  # raises ValueError for unknown values
        case enum.Enum() | None | str():
            return new
        case _ if not isinstance(new, str):
            return new
        case bool():
            msg = f"Can't set a bool from {new!r}"
            raise ValueError(msg)
        case int():
            return int(new)
        case float():
            return float(new)
    msg = f"Can't set a {type(old).__name__} value from {new!r}"
    raise ValueError(msg)


def describe_error(error: Exception) -> str:
    """Reason for a rejected edit, for the log (no traceback)."""
    return f"{type(error).__name__}: {error}"


def get_field_description(field: Any) -> str | None:
    """Return the docs of a field (pydantic `description`, dataclass `doc`)."""
    return getattr(field, "description", None) or getattr(field, "doc", None) or None


def get_value_tooltip(value: Any) -> str | None:
    """Return the repr() of values whose display text doesn't tell everything.

    Display text is plain (`RED`, `[1, 2]`, empty for None); the tooltip names the
    exact value for enums, None, containers and other objects.
    """
    match value:
        case enum.Enum():
            return repr(value)
        case str() | bool() | int() | float():
            return None
    return repr(value)


def _fallback_sort_key(value: Any) -> tuple:
    """Sort key for values which can't be compared with each other.

    Numbers sort before everything else, the rest by its display text.
    """
    match value:
        case bool() | int() | float():
            return (0, value, "")
    return (1, 0, core.AbstractItemModelMixin.to_display_text(value))


def _is_missing(value: Any) -> bool:
    """Whether the value is None or a NaN of any number type (also decimal, NumPy)."""
    match value:
        case None:
            return True
        case decimal.Decimal():
            return value.is_nan()
        case numbers.Number():
            return bool(value != value)  # noqa: PLR0124
    return False


def sorted_rows(values: Sequence[Any], *, descending: bool = False) -> list[int]:
    """Return the row numbers of `values` in sorted order.

    The sort is stable and never raises: values which can't be compared with each
    other (mixed types) fall back to `_fallback_sort_key`. None and NaN values always
    go last, also in descending order.
    """
    present, missing = [], []
    for row, value in enumerate(values):
        (missing if _is_missing(value) else present).append(row)
    try:
        present = sorted(present, key=lambda row: values[row], reverse=descending)
    except TypeError:
        present = sorted(
            present,
            key=lambda row: _fallback_sort_key(values[row]),
            reverse=descending,
        )
    return present + missing


class BaseDataclassModel(core.AbstractTableModel):
    """Base table model for a list of dataclass-like instances.

    Rows are the instances, columns are the fields of their closest common ancestor.
    Cells show plain text (`to_display_text()`: enums by name, no quotes around
    strings), the tooltip the repr() of non-plain values, EditRole the value itself.
    Bool fields are check boxes.
    The model keeps its own copy of the list: use `set_items()` to replace the rows,
    `sort()` (or a view with sorting enabled) reorders only that copy, never the
    caller's list. The instances themselves are shared, edits write through to them.

    Subclasses need to implement `get_fields` and should implement `_is_frozen`.
    """

    DELEGATE_DEFAULT = "editor"

    def __init__(self, items: Sequence, **kwargs):
        super().__init__(**kwargs)
        self._set_items(items)

    def _set_items(self, items: Iterable):
        self.items = list(items)
        types = [type(i) for i in self.items]
        self.Class = classhelpers.lca_type(types) if self.items else None
        logger.debug("%s: found common ancestor %s", type(self).__name__, self.Class)
        self._fields = self.get_fields() if self.Class is not None else {}
        self._field_names = list(self._fields.keys())

    def set_items(self, items: Iterable):
        """Replace all rows with the given instances (the model keeps a copy).

        Resets the model; the common class and its fields (the columns) are
        determined again.
        """
        with self.reset_model():
            self._set_items(items)

    def sort(self, column: int, order: constants.SortOrder = constants.ASCENDING):
        """Sort the rows by the value of the field in given column.

        Reorders the model's own list (never the caller's), stable. None values go
        last, values of mixed types are compared by their display text.
        """
        if not 0 <= column < len(self._field_names) or not self.items:
            return
        field_name = self._field_names[column]
        values = [getattr(item, field_name, None) for item in self.items]
        rows = sorted_rows(values, descending=order == constants.DESCENDING)
        # no arguments: PySide6 does not accept parents / hint for the emit call.
        self.layoutAboutToBeChanged.emit()
        new_row_for_old = {old: new for new, old in enumerate(rows)}
        old_persistent = self.persistentIndexList()
        self.items = [self.items[row] for row in rows]
        new_persistent = [
            self.index(new_row_for_old[idx.row()], idx.column()) for idx in old_persistent
        ]
        self.changePersistentIndexList(old_persistent, new_persistent)
        self.layoutChanged.emit()

    def get_fields(self) -> Mapping[str, Any]:
        raise NotImplementedError

    def _is_frozen(self) -> bool | None:
        """Return whether the common class is frozen. None means "unknown"."""
        return None

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() else len(self._fields)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> str | None:
        match orientation, role:
            case constants.VERTICAL, constants.DISPLAY_ROLE if section < len(self.items):
                return type(self.items[section]).__name__
            case constants.HORIZONTAL, constants.DISPLAY_ROLE if section < len(
                self._field_names
            ):
                return self._field_names[section]
            case constants.HORIZONTAL, constants.TOOLTIP_ROLE if section < len(
                self._field_names
            ):
                return get_field_description(self._fields[self._field_names[section]])
        return None

    def _get_value(self, index: core.ModelIndex) -> tuple[Any, str, Any]:
        field_name = self._field_names[index.column()]
        instance = self.items[index.row()]
        return instance, field_name, getattr(instance, field_name)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        _instance, _field_name, value = self._get_value(index)
        match role:
            case constants.DISPLAY_ROLE if not isinstance(value, bool):
                return self.to_display_text(value)
            case constants.TOOLTIP_ROLE:
                return get_value_tooltip(value)
            case constants.CHECKSTATE_ROLE if isinstance(value, bool):
                return self.to_checkstate(value)
            case constants.USER_ROLE | constants.EDIT_ROLE:
                return value
        return None

    def setData(
        self,
        index: core.ModelIndex,
        value: Any,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        """Set a field value; EditRole values are converted by `coerce_edit_value`.

        Rejected edits (read-only field, conversion or validation error) return False
        and log a warning with field name, value and reason.
        """
        if not index.isValid():
            return False
        instance, field_name, old = self._get_value(index)
        match role:
            case constants.EDIT_ROLE | constants.USER_ROLE:
                pass
            case constants.CHECKSTATE_ROLE if isinstance(old, bool):
                value = self.from_checkstate(value)
            case _:
                return False
        if not self._is_writable(instance, field_name, old):
            logger.warning("Could not set %r to %r: read-only", field_name, value)
            return False
        try:
            setattr(instance, field_name, coerce_edit_value(old, value))
        except Exception as e:  # noqa: BLE001  # rejected edits are logged, not raised
            reason = describe_error(e)
            logger.warning("Could not set %r to %r: %s", field_name, value, reason)
            return False
        # the whole row: other fields may depend on this one (computed fields).
        self.update_row(index.row())
        return True

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        """Override for AbstractitemModel base method."""
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() else len(self.items)

    def _is_writable(self, instance, field_name: str, value) -> bool:
        match self._is_frozen():
            case True:
                return False
            case False:
                return True
        # Unknown: try to set the same value again.
        try:
            setattr(instance, field_name, value)
        except Exception:  # noqa: BLE001
            return False
        return True

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        flags = super().flags(index)
        if not index.isValid():
            return flags
        instance, field_name, value = self._get_value(index)
        if not self._is_writable(instance, field_name, value):
            return flags
        if isinstance(value, bool):
            return flags | constants.IS_CHECKABLE
        return flags | constants.IS_EDITABLE
