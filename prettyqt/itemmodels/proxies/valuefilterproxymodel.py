import enum
import logging

from prettyqt import core
from prettyqt.utils import get_repr


logger = logging.getLogger(__name__)


def _plain(value):
    """Compare enums by value: models return CheckState etc. as plain ints."""
    return value.value if isinstance(value, enum.Enum) else value


class ValueFilterProxyModel(core.SortFilterProxyModel):
    """Proxy model for filtering based on non-str values.

    Sometimes it is needed to filter for non-str values, especially when it is required
    to filter based on a different role than DisplayRole.

    Same as the Qt QSortFilterProxyModel, this proxy respects the filterRole and
    filterKeyColumn properties.
    """

    ID = "value_filter"

    def __init__(self, filter_value=None, **kwargs):
        self._filter_value = filter_value
        super().__init__(**kwargs)

    def __repr__(self):
        return get_repr(self, self._filter_value)

    def filterAcceptsRow(self, source_row: int, parent: core.ModelIndex) -> bool:
        """Accept a row if the filtered cell (column -1: any cell) has the value."""
        if self._filter_value is None:
            return True
        role = self.filterRole()
        return any(
            self._matches(index.data(role))
            for index in self.get_filter_indexes(source_row, parent)
        )

    def _matches(self, value) -> bool:
        # an exception escaping filterAcceptsRow is fatal on PyQt6.
        try:
            return bool(_plain(value) == _plain(self._filter_value))
        except Exception:
            logger.debug("Could not compare %r", value, exc_info=True)
            return False

    def set_filter_value(self, value):
        """Set the filter value."""
        with self.change_filter("rows"):
            self._filter_value = value

    def get_filter_value(self):
        """Get the filter value."""
        return self._filter_value

    filter_value = core.Property(
        object,
        get_filter_value,
        set_filter_value,
        user=True,
        doc="Value to use for filtering",
    )


if __name__ == "__main__":
    from prettyqt import constants, widgets

    app = widgets.app()
    proxy = ValueFilterProxyModel(True, filter_role=constants.CHECKSTATE_ROLE)
