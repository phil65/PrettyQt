from typing import TYPE_CHECKING, cast

from prettyqt import constants, core


if TYPE_CHECKING:
    from collections.abc import Sequence


def _runs(numbers: list[int]) -> list[tuple[int, int]]:
    """Runs of consecutive numbers, sorted: [4, 0, 3] -> [(0, 0), (3, 4)]."""
    runs: list[tuple[int, int]] = []
    for number in sorted(set(numbers)):
        if runs and runs[-1][1] == number - 1:
            runs[-1] = (runs[-1][0], number)
        else:
            runs.append((number, number))
    return runs


class ColumnOrderProxyModel(core.IdentityProxyModel):
    """Proxy model which reorders the columns of the source model.

    Proxy model which reorders / hides the columns of the source model by passing a list
    containing the new order. Order indexes can either be an integer or the Column header.
    If not all indexes are part of the list, then the missing sections will be hidden.
    Entries for columns the source does not have (yet) are skipped. The order follows
    source column inserts, removes and moves (a removed column leaves the order).

    ### Example

    ```py
    table.proxifier.reorder_columns(order=[3, 2, 0])
    table.show()
    # or
    model = MyModel()
    proxy = ColumnOrderProxyModel(order=[3, 2, 0])
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "column_order"
    ICON = "mdi.reorder-vertical"

    def __init__(self, order: Sequence[int | str], **kwargs):
        # str entries get resolved to column numbers once a source model is set
        self._column_order = cast("list[int]", list(order))
        # entries of the order which exist in the source: the proxy columns
        self._visible: list[int] = []
        self._pending_order: list[int] | None = None
        self._pending_reset = False
        self._move_mode: str | None = None
        self._layout_indexes: list[
            tuple[core.ModelIndex, core.QPersistentModelIndex]
        ] = []
        super().__init__(**kwargs)
        self.set_column_order(self._column_order)

    def get_column_order(self) -> list[int]:
        return self._column_order

    def setSourceModel(self, model: core.QAbstractItemModel | None):
        if (old := self.sourceModel()) is not None:
            for signal, slot in self._source_connections(old):
                signal.disconnect(slot)
        with self.reset_model():
            # The QAbstractProxyModel implementation: QIdentityProxyModel would
            # forward the source signals with the source column numbers.
            core.QAbstractProxyModel.setSourceModel(self, model)  # ty: ignore[invalid-argument-type]  # None unsets
            self._resolve_string_indexes()
            self._update_visible()
        if model is not None:
            for signal, slot in self._source_connections(model):
                signal.connect(slot)

    def _source_connections(self, model: core.QAbstractItemModel) -> list[tuple]:
        return [
            (model.dataChanged, self._on_data_changed),
            (model.headerDataChanged, self._on_header_data_changed),
            (model.rowsAboutToBeInserted, self._on_rows_about_to_be_inserted),
            (model.rowsInserted, self._on_rows_inserted),
            (model.rowsAboutToBeRemoved, self._on_rows_about_to_be_removed),
            (model.rowsRemoved, self._on_rows_removed),
            (model.rowsAboutToBeMoved, self._on_rows_about_to_be_moved),
            (model.rowsMoved, self._on_rows_moved),
            (model.columnsAboutToBeInserted, self._on_columns_about_to_be_inserted),
            (model.columnsInserted, self._on_columns_changed),
            (model.columnsAboutToBeRemoved, self._on_columns_about_to_be_removed),
            (model.columnsRemoved, self._on_columns_changed),
            (model.columnsMoved, self._on_columns_moved),
            (model.layoutAboutToBeChanged, self._on_layout_about_to_be_changed),
            (model.layoutChanged, self._on_layout_changed),
            (model.modelAboutToBeReset, self._on_model_about_to_be_reset),
            (model.modelReset, self._on_model_reset),
        ]

    def _resolve_string_indexes(self):
        source = self.sourceModel()
        if source is None:
            return
        new_order = []
        for index in self._column_order:
            if isinstance(index, str):
                for i in range(source.columnCount()):
                    v = source.headerData(i, constants.HORIZONTAL, constants.DISPLAY_ROLE)
                    if v == index:
                        index = i
                        break
                else:
                    raise ValueError(index)
            new_order.append(index)
        self._column_order = new_order

    def _update_visible(self):
        source = self.sourceModel()
        count = 0 if source is None else source.columnCount()
        # (unresolved str entries without a source are no columns either)
        self._visible = [
            c for c in self._column_order if isinstance(c, int) and 0 <= c < count
        ]

    def set_column_order(self, order: Sequence[int | str]):
        with self.reset_model():
            self._column_order = cast("list[int]", list(order))
            self._resolve_string_indexes()
            self._update_visible()

    # Proxy indexes carry the internalId of the corresponding source index
    # (like QIdentityProxyModel does), so the C++ implementation of
    # QIdentityProxyModel.mapToSource can be used to build the source index.
    # (Never use internalPointer() here, source indexes may come from C++ models.)
    # Parents always are proxy column 0, built from the source parent (column 0).

    def mapToSource(self, proxy_index: core.ModelIndex) -> core.ModelIndex:
        if not proxy_index.isValid() or self.sourceModel() is None:
            return core.ModelIndex()
        if proxy_index.column() >= len(self._visible):
            return core.ModelIndex()
        source_column = self._visible[proxy_index.column()]
        helper = self.createIndex(
            proxy_index.row(), source_column, proxy_index.internalId()
        )
        return super().mapToSource(helper)

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        if not source_index.isValid() or source_index.column() not in self._visible:
            return core.ModelIndex()
        proxy_column = self._visible.index(source_index.column())
        return self.createIndex(
            source_index.row(), proxy_column, source_index.internalId()
        )

    def sibling(self, row: int, column: int, index: core.ModelIndex) -> core.ModelIndex:
        if column >= len(self._visible):
            return core.ModelIndex()
        return self.index(row, column, index.parent())

    def mapSelectionToSource(self, selection: core.QItemSelection) -> core.QItemSelection:
        result = core.QItemSelection()
        source = self.sourceModel()
        if source is None:
            return result
        for sel_range in selection:  # ty: ignore[not-iterable]  # stub lacks __iter__
            if sel_range.model() is not self:
                continue
            parent = self._source_parent(sel_range.parent())
            left, right = max(sel_range.left(), 0), sel_range.right()
            for first, last in _runs(self._visible[left : right + 1]):
                result.select(
                    source.index(sel_range.top(), first, parent),
                    source.index(sel_range.bottom(), last, parent),
                )
        return result

    def mapSelectionFromSource(
        self, selection: core.QItemSelection
    ) -> core.QItemSelection:
        result = core.QItemSelection()
        if self.sourceModel() is None:
            return result
        for sel_range in selection:  # ty: ignore[not-iterable]  # stub lacks __iter__
            if not self._is_shown(sel_range.parent()):
                continue
            parent = self._proxy_parent(sel_range.parent())
            left, right = sel_range.left(), sel_range.right()
            columns = [i for i, c in enumerate(self._visible) if left <= c <= right]
            for first, last in _runs(columns):
                result.select(
                    self.index(sel_range.top(), first, parent),
                    self.index(sel_range.bottom(), last, parent),
                )
        return result

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if self.sourceModel() is None:
            return None
        if orientation == constants.HORIZONTAL:
            if not 0 <= section < len(self._visible):
                return None
            section = self._visible[section]
        return self.sourceModel().headerData(section, orientation, role)

    def _source_parent(self, parent: core.ModelIndex) -> core.ModelIndex:
        """Source index of the first column of given proxy parent."""
        if not parent.isValid():
            return core.ModelIndex()
        return self.mapToSource(parent).siblingAtColumn(0)

    def _proxy_parent(self, source_parent: core.ModelIndex) -> core.ModelIndex:
        """Proxy parent for given source parent (counterpart of _source_parent)."""
        if not source_parent.isValid():
            return core.ModelIndex()
        return self.createIndex(source_parent.row(), 0, source_parent.internalId())

    def _is_shown(self, source_parent: core.ModelIndex) -> bool:
        """Whether the children of given source parent are part of the proxy.

        Only children of column 0 are, and only if the proxy has columns.
        """
        if source_parent.isValid() and not self._visible:
            return False
        while source_parent.isValid():
            if source_parent.column() != 0:
                return False
            source_parent = source_parent.parent()
        return True

    def hasChildren(self, parent: core.ModelIndex | None = None) -> bool:
        parent = parent or core.ModelIndex()
        if self.sourceModel() is None or parent.column() > 0:
            return False
        return self.sourceModel().hasChildren(self._source_parent(parent))

    def parent(self, *args) -> core.ModelIndex | core.QObject | None:
        if not args:  # QObject.parent()
            return core.QObject.parent(self)
        index = args[0]
        if not index.isValid():
            return core.ModelIndex()
        return self._proxy_parent(self.mapToSource(index).parent())

    def index(
        self, row: int, column: int = 0, parent: core.ModelIndex | None = None
    ) -> core.ModelIndex:
        parent = parent or core.ModelIndex()
        if parent.column() > 0 or self.sourceModel() is None:
            return core.ModelIndex()
        if not 0 <= column < len(self._visible):
            return core.ModelIndex()
        source_index = self.sourceModel().index(
            row, self._visible[column], self._source_parent(parent)
        )
        if not source_index.isValid():
            return core.ModelIndex()
        return self.createIndex(row, column, source_index.internalId())

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if self.sourceModel() is None or parent.column() > 0:
            return 0
        return len(self._visible)

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if self.sourceModel() is None or parent.column() > 0:
            return 0
        return self.sourceModel().rowCount(self._source_parent(parent))

    # source signal handling

    def _on_data_changed(
        self, top_left: core.ModelIndex, bottom_right: core.ModelIndex, roles=()
    ):
        if not top_left.isValid() or not self._is_shown(top_left.parent()):
            return
        first, last = top_left.column(), bottom_right.column()
        columns = [i for i, c in enumerate(self._visible) if first <= c <= last]
        if not columns:
            return
        parent = self._proxy_parent(top_left.parent())
        proxy_top_left = self.index(top_left.row(), min(columns), parent)
        proxy_bottom_right = self.index(bottom_right.row(), max(columns), parent)
        if proxy_top_left.isValid() and proxy_bottom_right.isValid():
            self.dataChanged.emit(proxy_top_left, proxy_bottom_right, roles)

    def _on_header_data_changed(
        self, orientation: constants.Orientation, first: int, last: int
    ):
        if orientation != constants.HORIZONTAL:
            self.headerDataChanged.emit(orientation, first, last)
            return
        sections = [i for i, c in enumerate(self._visible) if first <= c <= last]
        if sections:
            self.headerDataChanged.emit(orientation, min(sections), max(sections))

    def _on_rows_about_to_be_inserted(self, parent: core.ModelIndex, first, last):
        if self._is_shown(parent):
            self.beginInsertRows(self._proxy_parent(parent), first, last)

    def _on_rows_inserted(self, parent: core.ModelIndex, *_args):
        if self._is_shown(parent):
            self.endInsertRows()

    def _on_rows_about_to_be_removed(self, parent: core.ModelIndex, first, last):
        if self._is_shown(parent):
            self.beginRemoveRows(self._proxy_parent(parent), first, last)

    def _on_rows_removed(self, parent: core.ModelIndex, *_args):
        if self._is_shown(parent):
            self.endRemoveRows()

    def _on_rows_about_to_be_moved(
        self, parent: core.ModelIndex, first, last, dest: core.ModelIndex, row
    ):
        match self._is_shown(parent), self._is_shown(dest):
            case True, True:
                self._move_mode = "move"
                self.beginMoveRows(
                    self._proxy_parent(parent), first, last, self._proxy_parent(dest), row
                )
            case False, False:
                self._move_mode = None
            case _:
                self._move_mode = "reset"
                self.beginResetModel()

    def _on_rows_moved(self, *_args):
        match self._move_mode:
            case "move":
                self.endMoveRows()
            case "reset":
                self.endResetModel()
        self._move_mode = None

    def _on_columns_about_to_be_inserted(self, parent: core.ModelIndex, first, last):
        if parent.isValid():  # the proxy columns are the ones of the source root
            return
        old_count = self.sourceModel().columnCount()
        count = last - first + 1
        # entries for columns which did not exist yet are kept as they are
        new_order = [
            c + count if first <= c < old_count else c for c in self._column_order
        ]
        self._pending_order = new_order
        visible = [c for c in new_order if 0 <= c < old_count + count]
        # if no column appears, the proxy columns just get renumbered
        self._pending_reset = len(visible) != len(self._visible)
        if self._pending_reset:
            self.beginResetModel()

    def _on_columns_about_to_be_removed(self, parent: core.ModelIndex, first, last):
        if parent.isValid():
            return
        old_count = self.sourceModel().columnCount()
        count = last - first + 1
        self._pending_order = [
            c - count if last < c < old_count else c
            for c in self._column_order
            if not first <= c <= last
        ]
        self._pending_reset = any(first <= c <= last for c in self._visible)
        if self._pending_reset:
            self.beginResetModel()

    def _on_columns_changed(self, parent: core.ModelIndex, *_args):
        if parent.isValid() or self._pending_order is None:
            return
        self._column_order = self._pending_order
        self._pending_order = None
        self._update_visible()
        if self._pending_reset:
            self._pending_reset = False
            self.endResetModel()

    def _on_columns_moved(
        self, parent: core.ModelIndex, first, last, dest: core.ModelIndex, column
    ):
        if parent.isValid() or dest.isValid():
            return
        columns = list(range(self.sourceModel().columnCount()))
        block = columns[first : last + 1]
        rest = columns[:first] + columns[last + 1 :]
        position = column - len(block) if column > last else column
        moved = rest[:position] + block + rest[position:]
        new_position = {old: new for new, old in enumerate(moved)}
        # the proxy keeps showing the same columns, it only maps them differently
        self._column_order = [new_position.get(c, c) for c in self._column_order]
        self._update_visible()

    def _on_layout_about_to_be_changed(self, *_args):
        self.layoutAboutToBeChanged.emit()
        self._layout_indexes = [
            (index, core.QPersistentModelIndex(self.mapToSource(index)))
            for index in self.persistentIndexList()
        ]

    def _on_layout_changed(self, *_args):
        for index, persistent in self._layout_indexes:
            # a plain index (PyQt6's QPersistentModelIndex lacks internalId())
            source_index = persistent.sibling(persistent.row(), persistent.column())
            new = (
                self.createIndex(
                    source_index.row(), index.column(), source_index.internalId()
                )
                if source_index.isValid()
                else core.ModelIndex()
            )
            self.changePersistentIndex(index, new)
        self._layout_indexes = []
        self.layoutChanged.emit()

    def _on_model_about_to_be_reset(self):
        self.beginResetModel()

    def _on_model_reset(self):
        self._update_visible()
        self.endResetModel()

    order = core.Property(
        list,
        get_column_order,
        set_column_order,
        doc="Column order",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    data = dict(
        a=["abcdedf", "abcdedf", "abcdedf", "abcdedf", "abcdedf", "abcdedfaa"],
        b=[10000000, 2, 3, 4, 5, 6],
        c=[1, 2, 3, 4, 5, 6],
        d=[100000000, 2, 3, 4, 5, 6],
        e=[1000000, 2, 3, 4, 5, 6],
    )
    source_model = gui.StandardItemModel.from_dict(data)
    app = widgets.app()
    table = widgets.TableView()
    model = ColumnOrderProxyModel(
        order=["b", "c"], parent=table, source_model=source_model
    )
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
