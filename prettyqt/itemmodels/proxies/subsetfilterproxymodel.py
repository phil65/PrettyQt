from collections.abc import Callable, Container

from prettyqt import core
from prettyqt.utils import get_repr


type SubsetFilter = slice | range | int | Container[int] | Callable[[int], bool] | None


def _check_filter(value: SubsetFilter) -> SubsetFilter:
    match value:
        case str() | bytes() | float():
            raise TypeError(value)
        case None | slice() | range() | int() | Container() | Callable():
            return value
        case _:
            raise TypeError(value)


def _accepts(subset: SubsetFilter, pos: int, count: Callable[[], int]) -> bool:
    match subset:
        case None:
            return True
        case slice():
            return pos in range(*subset.indices(count()))
        case int():
            return pos == (count() + subset if subset < 0 else subset)
        case Container():  # also ranges
            return pos in subset
        case _:
            return bool(subset(pos))


class SubsetFilterProxyModel(core.SortFilterProxyModel):
    """A FilterProxyModel to filter based on slices, ranges, indexes or Callables.

    Slices and negative ints count from the end, like Python indexing does.
    Since the filters work on positions, the proxy filters again whenever the
    rows or columns of the source get inserted, removed or moved.

    ### Example

    ```py
    proxy = itemmodels.SubsetFilterProxyModel()
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```

    !!! note
        If you only need filtering based on slices or a single column / row,
        the SliceFilterProxymodel should be preferred for performance reasons.
    """

    ID = "subset"

    def __init__(
        self,
        row_filter: SubsetFilter = None,
        column_filter: SubsetFilter = None,
        **kwargs,
    ):
        self._row_filter = _check_filter(row_filter)
        self._column_filter = _check_filter(column_filter)
        super().__init__(**kwargs)

    def __repr__(self):
        return get_repr(self, self.row_filter, self.column_filter)

    def setSourceModel(self, model: core.QAbstractItemModel):
        if (old := self.sourceModel()) is not None:
            for signal in self._position_signals(old):
                signal.disconnect(self._on_source_positions_changed)
        super().setSourceModel(model)
        if model is not None:
            for signal in self._position_signals(model):
                signal.connect(self._on_source_positions_changed)

    @staticmethod
    def _position_signals(model: core.QAbstractItemModel):
        return [
            model.rowsInserted,
            model.rowsRemoved,
            model.rowsMoved,
            model.columnsInserted,
            model.columnsRemoved,
            model.columnsMoved,
            model.layoutChanged,
        ]

    def _on_source_positions_changed(self, *_args):
        # Qt only filters the new rows, but the positions of all others moved.
        if self._row_filter is not None or self._column_filter is not None:
            with self.change_filter("both"):
                pass

    def get_row_filter(self) -> SubsetFilter:
        return self._row_filter

    def set_row_filter(self, value: SubsetFilter):
        """Set the rows to show (slice, range, index, container of indexes, callable)."""
        value = _check_filter(value)
        with self.change_filter("rows"):
            self._row_filter = value

    def get_column_filter(self) -> SubsetFilter:
        return self._column_filter

    def set_column_filter(self, value: SubsetFilter):
        """Set the columns to show (slice, range, index, container, callable)."""
        value = _check_filter(value)
        with self.change_filter("columns"):
            self._column_filter = value

    row_filter = property(get_row_filter, set_row_filter)
    column_filter = property(get_column_filter, set_column_filter)

    def filterAcceptsColumn(self, source_column: int, parent: core.ModelIndex) -> bool:
        source = self.sourceModel()
        return _accepts(
            self._column_filter, source_column, lambda: source.columnCount(parent)
        )

    def filterAcceptsRow(self, source_row: int, parent: core.ModelIndex) -> bool:
        source = self.sourceModel()
        return _accepts(self._row_filter, source_row, lambda: source.rowCount(parent))


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    proxy = SubsetFilterProxyModel(1, 2)
