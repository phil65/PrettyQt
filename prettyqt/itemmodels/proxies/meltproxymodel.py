import logging

from prettyqt import constants, core
from prettyqt.itemmodels.proxies.flatproxymodel import FlatProxyModel


logger = logging.getLogger(__name__)


class MeltProxyModel(FlatProxyModel):
    """Proxy model to unpivot a table from wide format to long format.

    Works same way as [pandas.melt](https://shorturl.at/bhGI3).

    === "Without proxy"

        ```py
        app = widgets.app()
        data = dict(
            first=["John", "Mary"],
            last=["Doe", "Bo"],
            height=[5.5, 6.0],
            weight=[130, 150],
        )
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        # table.proxifier.melt(id_columns=[0, 1])
        table.show()
        ```
        <figure markdown>
          ![Image title](../../images/meltproxymodel_before.png)
        </figure>

    === "With proxy"

        ```py
        app = widgets.app()
        data = dict(
            first=["John", "Mary"],
            last=["Doe", "Bo"],
            height=[5.5, 6.0],
            weight=[130, 150],
        )
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.proxifier.melt(id_columns=[0, 1])
        table.show()
        ```
        <figure markdown>
          ![Image title](../../images/meltproxymodel_after.png)
        </figure>

    ```py
    table.proxifier.melt(id_columns=[0, 1])
    # equals
    proxy = itemmodels.MeltProxyModel(id_columns=[0, 1])
    proxy.set_source_model(table.model())
    table.set_model(proxy)
    ```
    """

    ID = "melt"
    ICON = "mdi6.table-pivot"

    def __init__(
        self,
        id_columns: list[int],
        var_name: str = "Variable",
        value_name: str = "Value",
        **kwargs,
    ):
        self._id_columns = id_columns
        self._var_name = var_name
        self._value_name = value_name
        self._value_columns: list[int] = []
        # source column -> position in value_columns (= block of proxy rows)
        self._value_blocks: dict[int, int] = {}
        super().__init__(**kwargs)

    def _update_cache(self):
        source = self.sourceModel()
        colcount = 0 if source is None else source.columnCount()
        self._value_columns = [i for i in range(colcount) if i not in self._id_columns]
        self._value_blocks = {col: i for i, col in enumerate(self._value_columns)}

    @staticmethod
    def _structure_signals(model: core.QAbstractItemModel):
        # data changes cannot reshape a melted table, they get forwarded.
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
        source = self.sourceModel()
        if source is None or top_left.parent().isValid():
            return
        top, bottom = top_left.row(), bottom_right.row()
        left, right = top_left.column(), bottom_right.column()
        row_count = source.rowCount()
        # id columns are repeated in every block of proxy rows.
        id_cols = [i for i, col in enumerate(self._id_columns) if left <= col <= right]
        value_col = self.columnCount() - 1
        for block, source_col in enumerate(self._value_columns):
            cols = [*id_cols, value_col] if left <= source_col <= right else id_cols
            if cols:
                offset = block * row_count
                self.dataChanged.emit(
                    self.index(offset + top, min(cols)),
                    self.index(offset + bottom, max(cols)),
                    roles or [],
                )

    @property
    def value_columns(self) -> list[int]:
        return self._value_columns

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if parent.isValid() or self.sourceModel() is None:
            return 0
        return self.sourceModel().rowCount() * len(self._value_columns)

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if parent.isValid() or self.sourceModel() is None:
            return 0
        return len(self._id_columns) + 2

    def is_source_column(self, column: int) -> bool:
        return 0 <= column < self.columnCount() - 2

    def is_variable_column(self, column: int) -> bool:
        return column == self.columnCount() - 2

    def is_value_column(self, column: int) -> bool:
        return column == self.columnCount() - 1

    def _get_block(self, row: int) -> int | None:
        """Return the position in value_columns for given proxy row."""
        source = self.sourceModel()
        if source is None or (row_count := source.rowCount()) == 0:
            return None
        block = row // row_count
        return block if 0 <= block < len(self._value_columns) else None

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid() or (source := self.sourceModel()) is None:
            return None
        # Handle variable column
        if self.is_variable_column(index.column()):
            if role not in (constants.DISPLAY_ROLE, constants.EDIT_ROLE):
                return None
            if (block := self._get_block(index.row())) is None:
                return None
            col = self._value_columns[block]
            header = source.headerData(col, constants.HORIZONTAL)
            return None if header is None else str(header)
        return self.mapToSource(index).data(role)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role != constants.DISPLAY_ROLE or (source := self.sourceModel()) is None:
            return None
        if orientation != constants.HORIZONTAL:
            # number the rows from 1, like Qt does (source row numbers repeat)
            return section + 1 if 0 <= section < self.rowCount() else None
        if self.is_variable_column(section):
            return self._var_name or "Variable"
        if self.is_value_column(section):
            return self._value_name or "Value"
        if not self.is_source_column(section):
            return None
        section = self.get_source_column_for_proxy_column(section)
        return source.headerData(section, orientation, role)

    def get_source_column_for_proxy_column(self, column: int) -> int:
        return self._id_columns[column]

    def get_proxy_column_for_source_column(self, column: int) -> int:
        return self._id_columns.index(column)

    def mapToSource(self, proxy_index: core.ModelIndex) -> core.ModelIndex:
        source = self.sourceModel()
        if source is None or not proxy_index.isValid():
            return core.ModelIndex()
        row, column = proxy_index.row(), proxy_index.column()
        if self.is_variable_column(column) or (block := self._get_block(row)) is None:
            return core.ModelIndex()
        source_row = row % source.rowCount()
        if self.is_value_column(column):
            return source.index(source_row, self._value_columns[block])
        if not self.is_source_column(column):
            return core.ModelIndex()
        return source.index(source_row, self.get_source_column_for_proxy_column(column))

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        if not source_index.isValid() or source_index.parent().isValid():
            return core.ModelIndex()
        if (source := self.sourceModel()) is None:
            return core.ModelIndex()
        source_row = source_index.row()
        source_col = source_index.column()
        # Handle ID columns (they are repeated, map to the first block)
        if source_col in self._id_columns:
            proxy_col = self.get_proxy_column_for_source_column(source_col)
            return self.index(source_row, proxy_col)
        # Handle value columns
        if (block := self._value_blocks.get(source_col)) is not None:
            proxy_row = source_row + block * source.rowCount()
            return self.index(proxy_row, self.columnCount() - 1)
        return core.ModelIndex()

    def sort(self, column: int, order: constants.SortOrder = constants.ASCENDING):
        """Sort the source by an id column (other columns can not get sorted)."""
        if (source := self.sourceModel()) is not None and self.is_source_column(column):
            source.sort(self.get_source_column_for_proxy_column(column), order)

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        if index.isValid() and self.is_variable_column(index.column()):
            return constants.IS_SELECTABLE | constants.IS_ENABLED
        return super().flags(index)

    def get_id_columns(self) -> list[int]:
        """Get list of identifier columns."""
        return self._id_columns

    def set_id_columns(self, columns: list[int]):
        """Set identifier variable columns."""
        with self.reset_model():
            self._id_columns = list(columns)

    def get_var_name(self) -> str:
        """Get variable column header."""
        return self._var_name

    def set_var_name(self, name: str):
        """Set header for variable column."""
        self._var_name = name
        section = self.columnCount() - 2
        self.headerDataChanged.emit(constants.HORIZONTAL, section, section)

    def get_value_name(self) -> str:
        """Get value column header."""
        return self._value_name

    def set_value_name(self, name: str):
        """Set header for value column."""
        self._value_name = name
        section = self.columnCount() - 1
        self.headerDataChanged.emit(constants.HORIZONTAL, section, section)

    id_columns = core.Property(
        list,
        get_id_columns,
        set_id_columns,
        doc="Columns to use as identifier variables",
    )
    var_name = core.Property(
        str,
        get_var_name,
        set_var_name,
        doc="Header for variable column",
    )
    value_name = core.Property(
        str,
        get_value_name,
        set_value_name,
        doc="Header for value column",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app(style="Windows")
    data = dict(
        first=["John", "Mary"],
        last=["Doe", "Bo"],
        height=[5.5, 6.0],
        weight=[130, 150],
    )
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    table.setWindowTitle("MeltProxyModel example")
    table.set_icon("mdi6.table-pivot")
    table.show()
    table.resize(600, 130)
    table.h_header.resize_sections("stretch")
    table.proxifier.melt(id_columns=[0, 1])
    with app.debug_mode():
        app.exec()
