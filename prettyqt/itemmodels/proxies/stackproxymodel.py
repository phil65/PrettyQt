import logging
from typing import Any

from prettyqt import constants, core
from prettyqt.itemmodels.proxies.flatproxymodel import FlatProxyModel


logger = logging.getLogger(__name__)


def _key(value: Any) -> Any:
    """Return a dict key for given header value (repr for unhashable ones)."""
    try:
        hash(value)
    except TypeError:
        return ("unhashable", type(value), repr(value))
    return value


class StackProxyModel(FlatProxyModel):
    """Proxy model to stack columns into rows.

    Transforms wide format with multiple columns into long format
    by stacking columns vertically. Similar to pandas.DataFrame.stack().

    Without a level, every source column gets stacked: the result has a
    "Variable" column (the source header) and a "Value" column, one row per
    source cell (grouped by source row).

    With a level and multi-level column headers (the header levels come from
    `constants.HEADER_LEVELS_ROLE` as a tuple, as `gui.StandardItemModel.from_dict`
    sets them for tuple keys; other headers count as one level), that header level
    moves into the rows like `DataFrame.stack(level)`: the "Variable" column shows
    its value, the remaining levels stay as columns. Negative levels count from the
    innermost level. Combinations missing in the source give empty cells.
    For the data below, `stack(level=1)` gives the columns "Variable", "Sales" and
    "Costs" and per source row one row for "2020" and one for "2021".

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

    === "Stack a level"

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
        table.proxifier.stack(level=1)
        table.show()
        ```
    """

    ID = "stack"
    ICON = "mdi6.table-pivot"

    def __init__(self, level: int | None = None, **kwargs: Any):
        """Initialize StackProxyModel.

        Args:
            level: Header level to stack (negative ones count from the innermost
                   level). None stacks all columns.
            kwargs: Additional keyword arguments.

        Raises:
            ValueError: The headers of the source model have no such level.
        """
        self._level = level
        # labels of the "Variable" column (one per stacked value)
        self._labels: list[Any] = []
        # remaining header levels, one tuple per value column
        self._value_columns: list[tuple] = [()]
        # (stacked value, value column) -> source column and back
        self._source_columns: dict[tuple[int, int], int] = {}
        self._cells: dict[int, tuple[int, int]] = {}
        super().__init__(**kwargs)
        self._check_level(level)

    @staticmethod
    def _header_levels(source: core.QAbstractItemModel, column: int) -> tuple:
        levels = source.headerData(
            column, constants.HORIZONTAL, constants.HEADER_LEVELS_ROLE
        )
        if isinstance(levels, tuple | list) and levels:
            return tuple(levels)
        return (source.headerData(column, constants.HORIZONTAL),)

    def _level_count(self) -> int | None:
        """Return the number of header levels of the source (None: no columns)."""
        if (source := self.sourceModel()) is None or source.columnCount() == 0:
            return None
        return min(
            len(self._header_levels(source, c)) for c in range(source.columnCount())
        )

    def _check_level(self, level: int | None):
        if level is None or (count := self._level_count()) is None:
            return
        if not -count <= level < count:
            msg = f"No header level {level}: the source headers have {count} level(s)"
            raise ValueError(msg)

    def get_level(self) -> int | None:
        return self._level

    def set_level(self, level: int | None):
        """Set the header level to stack (None: all columns).

        Raises:
            ValueError: The headers of the source model have no such level.
        """
        self._check_level(level)
        with self.reset_model():
            self._level = level

    def _update_cache(self):
        self._labels, self._value_columns = [], [()]
        self._source_columns, self._cells = {}, {}
        if (source := self.sourceModel()) is None:
            return
        if self._level is None:
            for col in range(source.columnCount()):
                header = source.headerData(col, constants.HORIZONTAL)
                self._labels.append(None if header is None else str(header))
                self._source_columns[col, 0] = col
                self._cells[col] = (col, 0)
            return
        count = self._level_count()
        if count is None or not -count <= self._level < count:
            if count is not None:
                logger.warning("StackProxyModel: no header level %s", self._level)
            self._value_columns = []
            return
        level = self._level % count
        labels: dict[Any, int] = {}
        value_columns: dict[Any, int] = {}
        self._value_columns = []
        for col in range(source.columnCount()):
            levels = self._header_levels(source, col)
            label, rest = levels[level], levels[:level] + levels[level + 1 :]
            if (i := labels.get(label_key := _key(label))) is None:
                i = labels[label_key] = len(self._labels)
                self._labels.append(None if label is None else str(label))
            if (j := value_columns.get(rest_key := _key(rest))) is None:
                j = value_columns[rest_key] = len(self._value_columns)
                self._value_columns.append(rest)
            # duplicate headers: the first column wins
            if (i, j) not in self._source_columns:
                self._source_columns[i, j] = col
                self._cells[col] = (i, j)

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
        if self.sourceModel() is None or top_left.parent().isValid():
            return
        cells = [
            cell
            for col in range(top_left.column(), bottom_right.column() + 1)
            if (cell := self._cells.get(col)) is not None
        ]
        if not cells:
            return
        labels, columns = [i for i, _ in cells], [j for _, j in cells]
        count = len(self._labels)
        self.dataChanged.emit(
            self.index(top_left.row() * count + min(labels), 1 + min(columns)),
            self.index(bottom_right.row() * count + max(labels), 1 + max(columns)),
            roles or [],
        )

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        """Return number of rows in stacked format."""
        parent = parent or core.ModelIndex()
        source = self.sourceModel()
        if source is None or parent.isValid():
            return 0
        return source.rowCount() * len(self._labels)

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        """Return number of columns (the "Variable" column and the value columns)."""
        parent = parent or core.ModelIndex()
        if parent.isValid() or self.sourceModel() is None:
            return 0
        return 1 + len(self._value_columns)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return data for given index and role."""
        if not index.isValid() or not 0 <= index.row() < self.rowCount():
            return None
        # First column shows the stacked header (level)
        if index.column() == 0:
            if role not in (constants.DISPLAY_ROLE, constants.EDIT_ROLE):
                return None
            return self._labels[index.row() % len(self._labels)]
        source_index = self.mapToSource(index)
        return source_index.data(role) if source_index.isValid() else None

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return header data."""
        if orientation != constants.HORIZONTAL:
            # number the rows from 1, like Qt does
            in_range = 0 <= section < self.rowCount()
            return section + 1 if in_range and role == constants.DISPLAY_ROLE else None
        if not 0 <= section < self.columnCount():
            return None
        if section == 0:
            return "Variable" if role == constants.DISPLAY_ROLE else None
        levels = self._value_columns[section - 1]
        match role:
            case constants.DISPLAY_ROLE:
                return " / ".join(str(i) for i in levels) if levels else "Value"
            case constants.HEADER_LEVELS_ROLE:
                return levels or None
        return None

    def mapToSource(self, proxy_index: core.ModelIndex) -> core.ModelIndex:
        """Map proxy index to source index."""
        source = self.sourceModel()
        if source is None or not proxy_index.isValid() or proxy_index.column() < 1:
            return core.ModelIndex()
        if not 0 <= proxy_index.row() < self.rowCount():
            return core.ModelIndex()
        source_row, label = divmod(proxy_index.row(), len(self._labels))
        col = self._source_columns.get((label, proxy_index.column() - 1))
        return core.ModelIndex() if col is None else source.index(source_row, col)

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        """Map source index to proxy index."""
        if not source_index.isValid() or source_index.parent().isValid():
            return core.ModelIndex()
        if (cell := self._cells.get(source_index.column())) is None:
            return core.ModelIndex()
        label, column = cell
        return self.index(source_index.row() * len(self._labels) + label, 1 + column)

    def sort(self, column: int, order: constants.SortOrder = constants.ASCENDING):
        """Do nothing: stacked rows can not get sorted by sorting the source."""

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        if not index.isValid():
            return super().flags(index)
        if index.column() == 0 or not self.mapToSource(index).isValid():
            # the variable column and missing combinations: selectable, not editable
            return constants.IS_SELECTABLE | constants.IS_ENABLED
        return super().flags(index)

    level = core.Property(
        object,
        get_level,
        set_level,
        doc="Header level to stack (None: all columns)",
    )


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
