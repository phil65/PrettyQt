import logging
from typing import Any

from prettyqt import constants, core
from prettyqt.itemmodels.proxies.flatproxymodel import FlatProxyModel, hashable_key


logger = logging.getLogger(__name__)


class UnmeltProxyModel(FlatProxyModel):
    """Proxy model to pivot a table from long format to wide format.

    Reverses the MeltProxyModel operation. Each distinct combination of the id
    columns gives a row, each distinct variable a column. Id values which can't be
    hashed (lists, ...) get compared by their repr. If an (id, variable) pair occurs
    in several source rows, the last one is shown (like a dict update, where
    pandas.pivot raises); the earlier rows map to no proxy cell.

    === "Without proxy"

        ```py
        app = widgets.app()
        data = {
            "ID": ["A", "A", "B", "B"] * 2,
            "Variable": ["height", "weight"] * 4,
            "Value": [5.5, 130, 6.0, 150, 5.7, 140, 5.9, 145],
        }
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.show()
        ```

    === "With proxy"

        ```py
        app = widgets.app()
        data = {
            "ID": ["A", "A", "B", "B"] * 2,
            "Variable": ["height", "weight"] * 4,
            "Value": [5.5, 130, 6.0, 150, 5.7, 140, 5.9, 145],
        }
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.proxifier.unmelt(id_columns=[0], variable_column=1, value_column=2)
        table.show()
        ```
    """

    ID = "unmelt"
    ICON = "mdi6.table-pivot"

    def __init__(
        self,
        id_columns: list[int],
        variable_column: int,
        value_column: int,
        **kwargs,
    ):
        """Initialize UnmeltProxyModel.

        Args:
            id_columns: List of column indices that identify unique rows
            variable_column: Column index containing variable names
            value_column: Column index containing values
            kwargs: Additional keyword arguments.
        """
        self._id_columns = id_columns
        self._variable_column = variable_column
        self._value_column = value_column
        self._unique_vars: list[str] = []
        # id keys (see _get_ids), in order of first appearance
        self._unique_ids: list[tuple] = []
        # (id key, variable name) -> (last) source row
        self._lookup: dict[tuple[tuple, str], int] = {}
        # id key -> first source row with these ids
        self._id_rows: dict[tuple, int] = {}
        # id key -> proxy row, variable name -> proxy column
        self._id_positions: dict[tuple, int] = {}
        self._var_positions: dict[str, int] = {}
        super().__init__(**kwargs)

    def _get_ids(self, source_row: int) -> tuple:
        """Return the id values of given source row as a (hashable) dict key."""
        source = self.sourceModel()
        return tuple(
            hashable_key(source.index(source_row, col).data()) for col in self._id_columns
        )

    def _update_cache(self):
        """Update internal cache of unique variables and IDs."""
        self._lookup.clear()
        self._id_rows.clear()
        self._id_positions.clear()
        self._var_positions.clear()
        source = self.sourceModel()
        if source is None:
            self._unique_vars, self._unique_ids = [], []
            return
        variables: dict[str, None] = {}
        for row in range(source.rowCount()):
            var = str(source.index(row, self._variable_column).data())
            ids = self._get_ids(row)
            variables[var] = None
            self._id_rows.setdefault(ids, row)
            self._lookup[ids, var] = row  # duplicates: the last row wins
        self._unique_vars = sorted(variables)
        # keep order of first appearance (ids may not be sortable)
        self._unique_ids = list(self._id_rows)
        self._id_positions = {ids: i for i, ids in enumerate(self._unique_ids)}
        offset = len(self._id_columns)
        self._var_positions = {var: offset + i for i, var in enumerate(self._unique_vars)}

    @staticmethod
    def _structure_signals(model: core.QAbstractItemModel):
        # only changes of id or variable cells reshape, see _on_source_data_changed.
        return FlatProxyModel._shape_signals(model)

    def _source_connections(self, model: core.QAbstractItemModel) -> list:
        connections = super()._source_connections(model)
        return [*connections, (model.dataChanged, self._on_source_data_changed)]

    def _on_source_data_changed(
        self,
        top_left: core.ModelIndex,
        bottom_right: core.ModelIndex,
        roles: list[int] | None = None,
    ):
        if top_left.parent().isValid() or (source := self.sourceModel()) is None:
            return
        left, right = top_left.column(), bottom_right.column()
        shape_columns = [*self._id_columns, self._variable_column]
        if any(left <= col <= right for col in shape_columns):
            self._on_source_changed()
            return
        if not left <= self._value_column <= right:
            return
        mapped = [
            self.mapFromSource(source.index(row, self._value_column))
            for row in range(top_left.row(), bottom_right.row() + 1)
        ]
        if not (cells := [(i.row(), i.column()) for i in mapped if i.isValid()]):
            return
        rows, cols = [r for r, _ in cells], [c for _, c in cells]
        self.dataChanged.emit(
            self.index(min(rows), min(cols)),
            self.index(max(rows), max(cols)),
            roles or [],
        )

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        """Return number of rows in the model."""
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() else len(self._unique_ids)

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        """Return number of columns in the model."""
        parent = parent or core.ModelIndex()
        if parent.isValid() or self.sourceModel() is None:
            return 0
        return len(self._id_columns) + len(self._unique_vars)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return header data for given section and orientation."""
        if orientation != constants.HORIZONTAL or role != constants.DISPLAY_ROLE:
            return None
        if (source := self.sourceModel()) is None or section < 0:
            return None
        if section < len(self._id_columns):
            # Return original header for ID columns
            return source.headerData(
                self._id_columns[section], constants.HORIZONTAL, role
            )
        # Return variable name for value columns
        var_idx = section - len(self._id_columns)
        return self._unique_vars[var_idx] if var_idx < len(self._unique_vars) else None

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return data for given index and role."""
        source_index = self.mapToSource(index)
        return source_index.data(role) if source_index.isValid() else None

    def mapToSource(self, proxy_index: core.ModelIndex) -> core.ModelIndex:
        """Map proxy index to source index."""
        if not proxy_index.isValid() or self.sourceModel() is None:
            return core.ModelIndex()
        row, col = proxy_index.row(), proxy_index.column()
        if not 0 <= row < len(self._unique_ids):
            return core.ModelIndex()
        ids = self._unique_ids[row]
        if col < len(self._id_columns):
            source_row = self._id_rows[ids]
            return self.sourceModel().index(source_row, self._id_columns[col])
        var_name = self._unique_vars[col - len(self._id_columns)]
        if (source_row := self._lookup.get((ids, var_name))) is None:
            return core.ModelIndex()
        return self.sourceModel().index(source_row, self._value_column)

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        """Map source index to proxy index."""
        if not source_index.isValid() or source_index.parent().isValid():
            return core.ModelIndex()
        source_row, source_col = source_index.row(), source_index.column()
        ids = self._get_ids(source_row)
        if (proxy_row := self._id_positions.get(ids)) is None:
            return core.ModelIndex()
        if source_col in self._id_columns:
            return self.index(proxy_row, self._id_columns.index(source_col))
        if source_col != self._value_column:
            return core.ModelIndex()
        var = str(self.sourceModel().index(source_row, self._variable_column).data())
        if self._lookup.get((ids, var)) != source_row:  # shadowed by a duplicate
            return core.ModelIndex()
        proxy_col = self._var_positions.get(var, -1)  # invalid index if unknown
        return self.index(proxy_row, proxy_col)

    def sort(self, column: int, order: constants.SortOrder = constants.ASCENDING):
        """Sort the source by an id column (other columns can not get sorted)."""
        if (source := self.sourceModel()) is not None and (
            0 <= column < len(self._id_columns)
        ):
            source.sort(self._id_columns[column], order)

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        if not index.isValid():
            return super().flags(index)
        source_index = self.mapToSource(index)
        if not source_index.isValid():
            # missing id / variable combination: an empty cell, selectable like the
            # others (like the variable column of MeltProxyModel)
            return constants.IS_SELECTABLE | constants.IS_ENABLED
        return self.sourceModel().flags(source_index)


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app(style="Windows")
    data = {
        "ID": ["A", "A", "B", "B"] * 2,
        "Variable": ["height", "weight"] * 4,
        "Value": [5.5, 130, 6.0, 150, 5.7, 140, 5.9, 145],
    }
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    table.setWindowTitle("UnmeltProxyModel example")
    table.set_icon("mdi6.table-pivot")
    table.show()
    table.resize(600, 130)
    table.h_header.resize_sections("stretch")
    table.proxifier.unmelt(id_columns=[0], variable_column=1, value_column=2)
    with app.debug_mode():
        app.exec()
