import logging
from typing import Any

from prettyqt import constants, core
from prettyqt.itemmodels.proxies.flatproxymodel import FlatProxyModel


logger = logging.getLogger(__name__)


class StackProxyModel(FlatProxyModel):
    """Proxy model to stack columns into rows.

    Transforms wide format with multiple columns into long format
    by stacking columns vertically. Similar to pandas.DataFrame.stack().

    === "Without proxy"

        ```py
        app = widgets.app()
        data = {
            ("Sales", "2020"): [100, 200],
            ("Sales", "2021"): [150, 250],
            ("Costs", "2020"): [80, 160],
            ("Costs", "2021"): [90, 180],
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
            ("Sales", "2020"): [100, 200],
            ("Sales", "2021"): [150, 250],
            ("Costs", "2020"): [80, 160],
            ("Costs", "2021"): [90, 180],
        }
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.proxifier.stack()
        table.show()
        ```
    """

    ID = "stack"
    ICON = "mdi6.table-pivot"

    def __init__(self, level: int | None = None, **kwargs: Any):
        """Initialize StackProxyModel.

        Args:
            level: If headers are multi-level, which level to stack by.
                  None means stack all columns.
            kwargs: Additional keyword arguments.
        """
        self._level = level
        super().__init__(**kwargs)

    @staticmethod
    def _structure_signals(model: core.QAbstractItemModel):
        # data changes cannot reshape a stacked table, they get forwarded.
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
        col_count = source.columnCount()
        first = top_left.row() * col_count + top_left.column()
        last = bottom_right.row() * col_count + bottom_right.column()
        self.dataChanged.emit(self.index(first, 1), self.index(last, 1), roles or [])

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        """Return number of rows in stacked format."""
        parent = parent or core.ModelIndex()
        source = self.sourceModel()
        if source is None or parent.isValid():
            return 0
        return source.rowCount() * source.columnCount()

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        """Return number of columns (always 2 - index and values)."""
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() or self.sourceModel() is None else 2

    def _get_source_cell(self, row: int) -> tuple[int, int] | None:
        """Return (source row, source column) for given proxy row."""
        source = self.sourceModel()
        if source is None or not 0 <= row < self.rowCount():
            return None
        return divmod(row, source.columnCount())

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return data for given index and role."""
        if not index.isValid() or (cell := self._get_source_cell(index.row())) is None:
            return None
        source = self.sourceModel()
        source_row, source_col = cell
        # First column shows the header name
        if index.column() == 0:
            if role not in (constants.DISPLAY_ROLE, constants.EDIT_ROLE):
                return None
            header = source.headerData(source_col, constants.HORIZONTAL)
            return None if header is None else str(header)
        # Second column shows the value
        return source.index(source_row, source_col).data(role)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return header data."""
        if orientation != constants.HORIZONTAL or role != constants.DISPLAY_ROLE:
            return None

        return ["Variable", "Value"][section] if section in (0, 1) else None

    def mapToSource(self, proxy_index: core.ModelIndex) -> core.ModelIndex:
        """Map proxy index to source index."""
        if not proxy_index.isValid() or proxy_index.column() != 1:
            return core.ModelIndex()
        if (cell := self._get_source_cell(proxy_index.row())) is None:
            return core.ModelIndex()
        return self.sourceModel().index(*cell)

    def sort(self, column: int, order: constants.SortOrder = constants.ASCENDING):
        """Do nothing: stacked rows can not get sorted by sorting the source."""

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        if index.isValid() and index.column() == 0:
            return constants.IS_SELECTABLE | constants.IS_ENABLED
        return super().flags(index)

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        """Map source index to proxy index."""
        if not source_index.isValid() or source_index.parent().isValid():
            return core.ModelIndex()
        if (source := self.sourceModel()) is None:
            return core.ModelIndex()
        proxy_row = source_index.row() * source.columnCount() + source_index.column()
        return self.index(proxy_row, 1)


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app(style="Windows")
    data = {
        ("Sales", "2020"): [100, 200],
        ("Sales", "2021"): [150, 250],
        ("Costs", "2020"): [80, 160],
        ("Costs", "2021"): [90, 180],
    }
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    table.setWindowTitle("StackProxyModel example")
    table.set_icon("mdi6.table-pivot")
    table.show()
    table.resize(600, 400)
    table.h_header.resize_sections("stretch")

    # Stack columns into rows
    table.proxifier.stack()

    with app.debug_mode():
        app.exec()
