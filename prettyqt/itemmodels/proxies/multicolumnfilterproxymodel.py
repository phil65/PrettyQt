from collections.abc import Callable
import dataclasses
import functools
import logging
from typing import Any

import sublime_search

from prettyqt import constants, core


logger = logging.getLogger(__name__)


def _inserted(first: int, last: int, column: int) -> int | None:
    return column + last - first + 1 if column >= first else column


def _removed(first: int, last: int, column: int) -> int | None:
    if column < first:
        return column
    return None if column <= last else column - (last - first + 1)


def _moved(start: int, end: int, destination: int, column: int) -> int | None:
    count = end - start + 1
    if start <= column <= end:  # the column itself moved
        new_start = destination if destination < start else destination - count
        return column + new_start - start
    if destination <= column < start:  # a block moved left over it
        return column + count
    if end < column < destination:  # a block moved right over it
        return column - count
    return column


@dataclasses.dataclass
class Filter:
    column: int
    value: Any
    role: constants.ItemDataRole


class MultiColumnFilterProxyModel(core.SortFilterProxyModel):
    """A SortFilterProxyModel which filters based on multiple columns in one go.

    This proxy uses seperate search term / values for each column in order to filter
    the source model, thus avoiding to layer proxy models in case you want to filter
    based on several columns. That way it is less demanding since filtering
    for all columns is done in one go.

    This model is used by the [FilterHeader](filterheader.md) widget in order to filter
    a table in one go, avoiding the need to layer multiple proxy models.

    Filters follow their source column when top-level columns of the source get
    inserted, removed or moved (the filter of a removed column is dropped).
    `columns_remapped` tells where the old columns went
    (`{old column: new column or None}`), before the proxy forwards the change.


    ### Example

    ```py
    proxy = itemmodels.MultiColumnFilterProxyModel()
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "multi_column_filter"

    columns_remapped = core.Signal(object)

    def __init__(self, parent=None, **kwargs):
        self._filters: dict[int, Filter] = {}
        self._refilter_pending = False
        self._changing_columns = False
        super().__init__(parent, **kwargs)
        self.setRecursiveFilteringEnabled(True)
        self.filter_mode_changed.connect(self._on_filter_mode_changed)

    def setSourceModel(self, model: core.QAbstractItemModel | None):
        if (old := self.sourceModel()) is not None:
            for signal, slot in self._connections(old, before=True):
                signal.disconnect(slot)
            for signal, slot in self._connections(old, before=False):
                signal.disconnect(slot)
        # connected before QSortFilterProxyModel connects its own handling: the
        # filters follow before the proxy forwards the change.
        if model is not None:
            for signal, slot in self._connections(model, before=True):
                signal.connect(slot)
        super().setSourceModel(model)  # ty: ignore[invalid-argument-type]  # None unsets
        # connected after: re-filter once the proxy has processed the change
        if model is not None:
            for signal, slot in self._connections(model, before=False):
                signal.connect(slot)

    def _connections(self, model: core.QAbstractItemModel, *, before: bool) -> list:
        if not before:
            return [
                (model.columnsInserted, self._on_columns_changed),
                (model.columnsRemoved, self._on_columns_changed),
                (model.columnsMoved, self._on_columns_changed),
            ]
        return [
            (model.columnsAboutToBeInserted, self._on_columns_about_to_change),
            (model.columnsAboutToBeRemoved, self._on_columns_about_to_change),
            (model.columnsAboutToBeMoved, self._on_columns_about_to_change),
            (model.columnsInserted, self._on_source_columns_inserted),
            (model.columnsRemoved, self._on_source_columns_removed),
            (model.columnsMoved, self._on_source_columns_moved),
        ]

    def is_changing_columns(self) -> bool:
        """Whether source columns get inserted, removed or moved right now."""
        return self._changing_columns

    def _on_columns_about_to_change(self, *_args):
        self._changing_columns = True

    def _on_columns_changed(self, *_args):
        self._changing_columns = False
        if self._refilter_pending:
            self._refilter_pending = False
            self.invalidate_rows_filter()

    def _on_source_columns_inserted(self, parent: core.ModelIndex, first: int, last: int):
        if not parent.isValid():
            count = self.sourceModel().columnCount() - (last - first + 1)
            self._remap(functools.partial(_inserted, first, last), count)

    def _on_source_columns_removed(self, parent: core.ModelIndex, first: int, last: int):
        if not parent.isValid():
            count = self.sourceModel().columnCount() + (last - first + 1)
            self._remap(functools.partial(_removed, first, last), count)

    def _on_source_columns_moved(
        self,
        parent: core.ModelIndex,
        start: int,
        end: int,
        destination: core.ModelIndex,
        column: int,
    ):
        count = end - start + 1
        if not parent.isValid() and not destination.isValid():
            mapper = functools.partial(_moved, start, end, column)
            self._remap(mapper, self.sourceModel().columnCount())
        elif not parent.isValid():  # moved away from the root: like a removal
            self._on_source_columns_removed(parent, start, end)
        elif not destination.isValid():  # moved into the root: like an insert
            self._on_source_columns_inserted(destination, column, column + count - 1)

    def _remap(self, mapper: Callable[[int], int | None], old_count: int):
        """Move the filters to their new columns, drop those of removed columns."""
        filters = {}
        for column, filter_ in self._filters.items():
            if (new := mapper(column)) is not None:
                filters[new] = dataclasses.replace(filter_, column=new)
        if filters != self._filters:
            self._filters = filters
            self._refilter_pending = True
        self.columns_remapped.emit({
            column: mapper(column) for column in range(old_count)
        })

    def _on_filter_mode_changed(self, _mode: str):
        self.invalidate_rows_filter()

    def clear_filters(self):
        with self.change_filter("rows"):
            self._filters = {}

    def set_filter_value(
        self,
        column: int,
        value: str,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        with self.change_filter("rows"):
            if value == "" or value is None:  # False is a valid value.
                self._filters.pop(column, None)
            else:
                self._filters[column] = Filter(column=column, value=value, role=role)

    def setFilterKeyColumn(self, column: int):
        msg = "Not supported."
        raise NotImplementedError(msg)

    def setFilterRole(self, column: int):
        msg = "Not supported."
        raise NotImplementedError(msg)

    def filterAcceptsRow(self, row, parent):
        source = self.sourceModel()
        for k, v in self._filters.items():
            index = source.index(row, k, parent)
            data = source.data(index, v.role)
            search_val = v.value
            match search_val:
                case str():
                    data = "" if data is None else str(data)
                    if self.filterMode == "fuzzy":
                        if not sublime_search.fuzzy_match_simple(
                            search_val,
                            data,
                            case_sensitive=self.is_filter_case_sensitive(),
                        ):
                            return False
                    else:
                        if not self.is_filter_case_sensitive():
                            search_val = search_val.lower()
                            data = data.lower()
                        if not data.startswith(search_val):
                            return False
                case Callable():
                    if not search_val(data):
                        return False
                case _:
                    if data != search_val:
                        return False
        return True


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app()
    table = debugging.example_tree()
    model = MultiColumnFilterProxyModel()
    model.setSourceModel(table.model())
    table.setRootIsDecorated(True)
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
