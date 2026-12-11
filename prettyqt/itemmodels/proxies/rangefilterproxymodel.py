import contextlib

from prettyqt import core
from prettyqt.utils import get_repr


class RangeFilterProxyModel(core.SortFilterProxyModel):
    ID = "range_filter"

    def __init__(self, min_value=None, max_value=None, **kwargs):
        self._min_value = min_value
        self._max_value = max_value
        super().__init__(**kwargs)

    def __repr__(self):
        return get_repr(self, self.get_range())

    def filterAcceptsRow(self, source_row: int, parent: core.ModelIndex) -> bool:
        """Accept a row if the filtered cell (column -1: any cell) is in range."""
        if self._min_value is None and self._max_value is None:
            return True
        role = self.filterRole()
        return any(
            self._in_range(index.data(role))
            for index in self.get_filter_indexes(source_row, parent)
        )

    def _in_range(self, value) -> bool:
        if not isinstance(value, int | float):
            # also allow numeric strings (DisplayRole often contains strings),
            # other values (dates, ...) get compared as they are.
            with contextlib.suppress(TypeError, ValueError):
                value = float(value)
        # values which can't be compared with the bounds (None, ...) get rejected.
        # (an exception escaping filterAcceptsRow is fatal on PyQt6)
        try:
            if self._min_value is not None and value < self._min_value:
                return False
            return self._max_value is None or bool(value <= self._max_value)
        except TypeError:
            return False

    def set_min_value(self, value: float | None):
        with self.change_filter("rows"):
            self._min_value = value

    def get_min_value(self) -> float | int:
        if self._min_value is None:
            return -float("inf")
        return self._min_value

    def set_max_value(self, value: float):
        with self.change_filter("rows"):
            self._max_value = value

    def get_max_value(self) -> float | int:
        if self._max_value is None:
            return float("inf")
        return self._max_value

    def set_range(self, rng: tuple[float | int | None, float | int | None]):
        with self.change_filter("rows"):
            self._min_value, self._max_value = rng

    def get_range(self) -> tuple[float | int | None, float | int | None]:
        return (self._min_value, self._max_value)

    min_value = core.Property(
        float,
        get_min_value,
        set_min_value,
        doc="Minimum allowed value",
    )
    max_value = core.Property(
        float,
        get_max_value,
        set_max_value,
        doc="Maximum allowed value",
    )


if __name__ == "__main__":
    from prettyqt import constants, widgets

    app = widgets.app()
    proxy = RangeFilterProxyModel(True, filter_role=constants.CHECKSTATE_ROLE)
