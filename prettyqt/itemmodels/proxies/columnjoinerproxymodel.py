import dataclasses
import logging
import string
from typing import TYPE_CHECKING, Any

from prettyqt import constants, core


if TYPE_CHECKING:
    from collections.abc import Callable


logger = logging.getLogger(__name__)


@dataclasses.dataclass
class ColumnMapping:
    formatter: str | Callable
    header: str
    flags: constants.ItemFlag | None = None


class _ColumnFormatter(string.Formatter):
    """str.format() whose positional fields are the texts of the source columns."""

    def __init__(self, get_text: Callable[[int], str]):
        super().__init__()
        self._get_text = get_text

    def get_value(self, key, args, kwargs):
        if isinstance(key, int):
            return self._get_text(key)
        raise KeyError(key)


class ColumnJoinerProxyModel(core.IdentityProxyModel):
    """Proxy model which joins the contents of several columns.

    The columns are joined based on a formatter and appended to the end of the model
    as a new column.

    The formatter must look like `{0} - {1}: {4}`.
    The format codes are then populated with the content of given columns,
    in this case it would be `{Text of column 0} - {Text of Column 1}: {Text of Column 4}`
    (`str.format()` syntax, so format specs like `{0:>5}` work). Fields which are not
    a source column are empty. A formatter can also be a callable which gets the
    proxy index and returns the cell text.

    ### Example

    ```py
    table.proxifier.add_column(formatter="{0} - {2}", header="New column")
    table.show()
    # or
    model = MyModel()
    proxy = ColumnJoinerProxyModel()
    proxy.set_source_model(model)
    proxy.add_mapping(formatter="{0} - {2}", header="New column")
    proxy.add_mapping(formatter="{4}: {5}", header="Another column")
    table.set_model(proxy)
    table.show()
    ```

    === "Without proxy"

        ```py
        data = dict(first=["John", "Mary"], last=["Doe", "Bo"])
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        # table.proxifier.add_column(header="Full name", formatter="{1}, {0}")
        table.show()
        ```
        <figure markdown>
          ![Image title](../../images/columnjoinerproxymodel_before.png)
        </figure>

    === "With proxy"

        ```py
        data = dict(first=["John", "Mary"], last=["Doe", "Bo"])
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.proxifier.add_column(header="Full name", formatter="{1}, {0}")
        table.show()
        ```
        <figure markdown>
          ![Image title](../../images/columnjoinerproxymodel_after.png)
        </figure>
    """

    ID = "column_join"
    ICON = "mdi.table-column-plus-before"

    def __init__(self, *args, **kwargs):
        self.mapping: list[ColumnMapping] = []
        # persistent indexes during a source layout change: (proxy index, column 0
        # of its row in the source, proxy column)
        self._layout_indexes: list[
            tuple[core.ModelIndex, core.QPersistentModelIndex, int]
        ] = []
        super().__init__(*args, **kwargs)

    def setSourceModel(self, model: core.QAbstractItemModel | None):
        if (old := self.sourceModel()) is not None:
            for signal, slot in self._source_connections(old):
                signal.disconnect(slot)
        # QIdentityProxyModel would invalidate the persistent indexes of the joined
        # columns on layout changes (they map to no source index), so we do it.
        self.setHandleSourceLayoutChanges(False)
        super().setSourceModel(model)  # ty: ignore[invalid-argument-type]  # None unsets
        if model is not None:
            for signal, slot in self._source_connections(model):
                signal.connect(slot)

    def _source_connections(self, model: core.QAbstractItemModel) -> list[tuple]:
        return [
            (model.dataChanged, self._on_source_data_changed),
            (model.layoutAboutToBeChanged, self._on_source_layout_about_to_be_changed),
            (model.layoutChanged, self._on_source_layout_changed),
        ]

    def _on_source_layout_about_to_be_changed(self, *_args):
        # forwarded without parents and hint (a full layout change): PySide6 can
        # not emit the overloads with arguments.
        self.layoutAboutToBeChanged.emit()
        # like QIdentityProxyModel, but the joined cells follow column 0 of their row
        self._layout_indexes = []
        for index in self.persistentIndexList():
            column = index.column()
            if self.is_additional_column(column):
                source = self.mapToSource(self.sibling(index.row(), 0, index))
            else:
                source = self.mapToSource(index)
            persistent = core.QPersistentModelIndex(source)
            self._layout_indexes.append((index, persistent, column))

    def _on_source_layout_changed(self, *_args):
        old_indexes, new_indexes = [], []
        for index, source, column in self._layout_indexes:
            new = self.mapFromSource(
                core.ModelIndex(source)  # ty: ignore[invalid-argument-type]  # stub lacks overload
            )
            if new.isValid() and self.is_additional_column(column):
                new = self.index(new.row(), column, self._parent_index(new))
            old_indexes.append(index)
            new_indexes.append(new)
        self._layout_indexes = []
        self.changePersistentIndexList(old_indexes, new_indexes)
        self.layoutChanged.emit()

    def _on_source_data_changed(
        self, top_left: core.ModelIndex, bottom_right: core.ModelIndex, roles=()
    ):
        """The joined columns may show any source column, so they change too."""
        if not self.mapping or not top_left.isValid():
            return
        parent = self.mapFromSource(top_left.parent())
        first = self.index(top_left.row(), self._source_column_count(), parent)
        last = self.index(bottom_right.row(), self.columnCount() - 1, parent)
        if first.isValid() and last.isValid():
            self.dataChanged.emit(first, last, roles)

    def _source_column_count(self) -> int:
        source = self.sourceModel()
        return 0 if source is None else source.columnCount()

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if self.sourceModel() is None or parent.column() > 0:
            return 0
        return self._source_column_count() + len(self.mapping)

    def is_additional_column(self, column: int) -> bool:
        return column >= self._source_column_count()

    def _get_mapping(self, column: int) -> ColumnMapping:
        return self.mapping[column - self._source_column_count()]

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        if index.isValid() and self.is_additional_column(index.column()):
            flags = self._get_mapping(index.column()).flags
            return (
                flags
                if flags is not None
                else constants.IS_ENABLED | constants.IS_SELECTABLE
            )
        return super().flags(index)

    # Indexes of the additional columns carry the internalId of the source index of
    # the same row (like QIdentityProxyModel indexes do), so parent() still works.

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if parent.isValid() and self.is_additional_column(parent.column()):
            return 0
        return super().rowCount(parent)

    def hasChildren(self, parent: core.ModelIndex | None = None) -> bool:
        parent = parent or core.ModelIndex()
        if parent.isValid() and self.is_additional_column(parent.column()):
            return False
        return super().hasChildren(parent)

    def index(
        self, row: int, column: int = 0, parent: core.ModelIndex | None = None
    ) -> core.ModelIndex:
        parent = parent or core.ModelIndex()
        if parent.isValid() and self.is_additional_column(parent.column()):
            return core.ModelIndex()  # joined cells have no children
        if not self.is_additional_column(column):
            return super().index(row, column, parent)
        if not self.hasIndex(row, column, parent):
            return core.ModelIndex()
        first_col = super().index(row, 0, parent)
        return self.createIndex(row, column, first_col.internalId())

    def parent(self, *args) -> core.ModelIndex | core.QObject | None:
        if not args:  # QObject.parent()
            return core.QObject.parent(self)
        index = args[0]
        if index.isValid() and self.is_additional_column(index.column()):
            index = self.createIndex(index.row(), 0, index.internalId())
        return super().parent(index)

    def _parent_index(self, index: core.ModelIndex) -> core.ModelIndex:
        parent = self.parent(index)
        assert isinstance(parent, core.ModelIndex)
        return parent

    def sibling(self, row: int, column: int, idx: core.ModelIndex) -> core.ModelIndex:
        return self.index(row, column, self._parent_index(idx))

    def _get_text(self, index: core.ModelIndex, column: int) -> str:
        if not 0 <= column < self._source_column_count():
            return ""  # missing column, or a joined one (would recurse)
        data = self.index(index.row(), column, self._parent_index(index)).data()
        return "" if data is None else str(data)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        if not self.is_additional_column(index.column()):
            return super().data(index, role)
        if role != constants.DISPLAY_ROLE:
            return None
        return self._format(index, self._get_mapping(index.column()).formatter)

    def _format(self, index: core.ModelIndex, formatter: str | Callable):
        """Text of a joined cell. Never raises (fatal in data() on PyQt6)."""
        if isinstance(formatter, str):
            col_formatter = _ColumnFormatter(lambda col: self._get_text(index, col))
            try:
                return col_formatter.format(formatter)
            except ValueError, KeyError, IndexError, AttributeError, TypeError:
                logger.debug("Invalid formatter %r", formatter, exc_info=True)
                return ""
        try:
            return formatter(index)
        except Exception:
            logger.exception("Formatter %r failed", formatter)
            return None

    def setData(
        self,
        index: core.ModelIndex,
        value,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if index.isValid() and self.is_additional_column(index.column()):
            return False
        return super().setData(index, value, role)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if orientation == constants.HORIZONTAL and self.is_additional_column(section):
            if role == constants.DISPLAY_ROLE and section < self.columnCount():
                return self._get_mapping(section).header
            return None
        return super().headerData(section, orientation, role)

    def mapToSource(self, proxy_index: core.ModelIndex) -> core.ModelIndex:
        if not proxy_index.isValid() or self.is_additional_column(proxy_index.column()):
            return core.ModelIndex()
        return super().mapToSource(proxy_index)

    def add_mapping(
        self,
        header: str,
        formatter: str | Callable[[core.ModelIndex], Any],
        flags: constants.ItemFlag | None = None,
    ):
        """Add a new column to the table.

        Arguments:
            header: Label used for the section header.
            formatter: String formatter (example "{0}: {1}"), or a callable which
                       gets the proxy index and returns the cell text
            flags: ItemFlags for new column
        """
        col = self.columnCount()
        with self.insert_columns(col, col):
            self.mapping.append(ColumnMapping(formatter, header, flags))


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app()
    data = dict(first=["John", "Mary"], last=["Doe", "Bo"])
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier.add_column(header="Full name", formatter="{1}, {0}")
    table.show()
    table.resize(400, 130)
    table.h_header.resize_sections("stretch")
    table.set_title("ColumnJoinerProxymodel")
    table.set_icon("mdi.table-column-plus-before")
    with app.debug_mode():
        app.exec()
