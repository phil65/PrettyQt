import dataclasses
import logging
from typing import TYPE_CHECKING, Any, ClassVar

from prettyqt import constants, core, gui
from prettyqt.itemmodels.basedataclassmodel import (
    coerce_edit_value,
    describe_error,
    get_field_description,
    get_value_tooltip,
)


if TYPE_CHECKING:
    from collections.abc import Mapping


logger = logging.getLogger(__name__)


class BaseFieldsModel(core.AbstractTableModel):
    """Base table model showing the fields of a single dataclass-like instance.

    Each row is a field (field name in the vertical header), column 0 contains the
    (editable) value, the other columns contain field metadata. The value shows as
    plain text (`to_display_text()`: enums by name, no quotes around strings), its
    tooltip as repr() for non-plain values, EditRole is the value itself. Bool values
    are check boxes.
    """

    HEADER: ClassVar[list[str]] = []
    DELEGATE_DEFAULT = "editor"

    def __init__(self, instance, **kwargs):
        super().__init__(**kwargs)
        self._instance = instance
        self._fields = self.get_fields(instance)
        self._field_names = list(self._fields.keys())

    def get_fields(self, instance) -> Mapping[str, Any]:
        raise NotImplementedError

    def set_instance(self, instance):
        with self.reset_model():
            self._instance = instance
            self._fields = self.get_fields(instance)
            self._field_names = list(self._fields.keys())

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() else len(self.HEADER)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> str | None:
        match orientation, role:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE if section < len(
                self.HEADER
            ):
                return self.HEADER[section]
            case constants.VERTICAL, constants.DISPLAY_ROLE if section < len(
                self._field_names
            ):
                return self._field_names[section]
            case constants.VERTICAL, constants.TOOLTIP_ROLE if section < len(
                self._field_names
            ):
                return get_field_description(self._fields[self._field_names[section]])
        return None

    @staticmethod
    def _to_display(value: Any) -> str:
        """Display text for metadata values (types, defaults, ...)."""
        if value is None or value is dataclasses.MISSING or repr(value) in _MISSING_REPRS:
            return ""
        if isinstance(value, type):
            return value.__name__
        return core.AbstractItemModelMixin.to_display_text(value)

    def _get_value_data(self, value: Any, role: constants.ItemDataRole):
        """Data for the value column (column 0)."""
        match role:
            case constants.DISPLAY_ROLE if not isinstance(value, bool):
                return self.to_display_text(value)
            case constants.TOOLTIP_ROLE:
                return get_value_tooltip(value)
            case constants.CHECKSTATE_ROLE if isinstance(value, bool):
                return self.to_checkstate(value)
            case constants.EDIT_ROLE | constants.USER_ROLE:
                return value
            case constants.FONT_ROLE:
                font = gui.QFont()
                font.setBold(True)
                return font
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
        if not index.isValid() or index.column() != 0:
            return False
        field_name = self._field_names[index.row()]
        old = getattr(self._instance, field_name)
        match role:
            case constants.USER_ROLE | constants.EDIT_ROLE:
                pass
            case constants.CHECKSTATE_ROLE if isinstance(old, bool):
                value = self.from_checkstate(value)
            case _:
                return False
        if not self._is_writable(field_name):
            logger.warning("Could not set %r to %r: read-only", field_name, value)
            return False
        try:
            setattr(self._instance, field_name, coerce_edit_value(old, value))
        except Exception as e:  # noqa: BLE001  # rejected edits are logged, not raised
            reason = describe_error(e)
            logger.warning("Could not set %r to %r: %s", field_name, value, reason)
            return False
        # all values: other fields may depend on this one (computed fields).
        last = self.index(len(self._field_names) - 1, 0)
        self.dataChanged.emit(self.index(0, 0), last)
        return True

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        """Override for AbstractitemModel base method."""
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() else len(self._field_names)

    def _is_writable(self, field_name: str) -> bool:
        """Dumb check, set same value and check if it works.

        Should be overridden by subclasses if possible.
        """
        val = getattr(self._instance, field_name)
        try:
            setattr(self._instance, field_name, val)
        except Exception:  # noqa: BLE001
            return False
        return True

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        flags = super().flags(index)
        if not index.isValid() or index.column() != 0:
            return flags
        field_name = self._field_names[index.row()]
        if not self._is_writable(field_name):
            return flags
        if isinstance(getattr(self._instance, field_name), bool):
            return flags | constants.IS_CHECKABLE
        return flags | constants.IS_EDITABLE


# reprs of the "no default" sentinels of attrs and pydantic
_MISSING_REPRS = {"NOTHING", "PydanticUndefined"}
