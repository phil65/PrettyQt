import bisect
import contextlib

from prettyqt import constants, core, itemmodels
from prettyqt.itemmodels.proxies.flatproxymodel import FlatProxyMixin


def _positions(rng: range, lo: int, hi: int) -> range:
    """Return the positions in rng whose values lie within lo..hi.

    Since a range is monotonic, these positions are contiguous.
    """
    if rng.step > 0:
        return range(bisect.bisect_left(rng, lo), bisect.bisect_right(rng, hi))
    ascending = rng[::-1]
    start = bisect.bisect_left(ascending, lo)
    stop = bisect.bisect_right(ascending, hi)
    return range(len(rng) - stop, len(rng) - start)


def _blocks(values: range) -> list[tuple[int, int]]:
    """Split the values of a range into (first, last) blocks of contiguous values.

    The blocks are sorted descending, so they can get removed one after another.
    """
    if not values:
        return []
    if abs(values.step) == 1:
        return [(min(values), max(values))]
    return [(v, v) for v in sorted(values, reverse=True)]


class SliceFilterProxyModel(FlatProxyMixin, itemmodels.SliceIdentityProxyModel):
    """Proxy model to filter an item view based on python slicing syntax.

    Since slicing operations are bijective, this model can filter without
    looping through rows or columns. Thus, this should perform much better than a
    SortFilterProxyModel with a column filter. (O(1) instead of O(n))

    Data and header changes of the source get forwarded; structural changes (rows
    or columns inserted, removed or moved, layout changes) reset the proxy, since
    they can shift which source items the slice shows. Inserts, removals, moves
    and drops on the proxy go to the source items shown at the given positions.

    ### Example

    To filter out every second row, and cut off the the first two columns:

    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[::2, 2:].filter()
    table.show()
    # or
    indexer = (slice(None, None, 2), slice(2, None))
    proxy = itemmodels.SliceFilterProxyModel(indexer=indexer)
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "slice_filter"
    ICON = "mdi.table-filter"
    _in_slice_change = False

    @staticmethod
    def _structure_signals(model: core.QAbstractItemModel):
        # data and header changes do not change the shape, they get forwarded.
        return [
            model.rowsInserted,
            model.rowsRemoved,
            model.rowsMoved,
            model.columnsInserted,
            model.columnsRemoved,
            model.columnsMoved,
            model.modelReset,
            model.layoutChanged,
        ]

    def setSourceModel(self, model: core.QAbstractItemModel):
        if (old := self.sourceModel()) is not None:
            old.dataChanged.disconnect(self._on_source_data_changed)
            old.headerDataChanged.disconnect(self._on_source_header_data_changed)
        super().setSourceModel(model)
        if model is not None:
            model.dataChanged.connect(self._on_source_data_changed)
            model.headerDataChanged.connect(self._on_source_header_data_changed)

    def _on_source_data_changed(
        self,
        top_left: core.ModelIndex,
        bottom_right: core.ModelIndex,
        roles: list[int] | None = None,
    ):
        if top_left.parent().isValid():
            return
        rows = _positions(self.get_row_range(), top_left.row(), bottom_right.row())
        cols = _positions(
            self.get_column_range(), top_left.column(), bottom_right.column()
        )
        if rows and cols:
            self.dataChanged.emit(
                self.index(rows[0], cols[0]),
                self.index(rows[-1], cols[-1]),
                roles or [],
            )

    def _on_source_header_data_changed(
        self, orientation: constants.Orientation, first: int, last: int
    ):
        is_horizontal = orientation == constants.HORIZONTAL
        rng = self.get_column_range() if is_horizontal else self.get_row_range()
        if sections := _positions(rng, first, last):
            self.headerDataChanged.emit(orientation, sections[0], sections[-1])

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if parent.isValid() or self.sourceModel() is None:
            return 0
        return len(self.get_row_range())

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if parent.isValid() or self.sourceModel() is None:
            return 0
        return len(self.get_column_range())

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        """Map header data to proxy by calculating position from slice values.

        source pos = slice start + proxy pos * slice step)
        """
        is_horizontal = orientation == constants.HORIZONTAL
        rng = self.get_column_range() if is_horizontal else self.get_row_range()
        if not 0 <= section < len(rng) or self.sourceModel() is None:
            return None
        return self.sourceModel().headerData(rng[section], orientation, role)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        return self.mapToSource(index).data(role) if index.isValid() else None

    def setData(
        self,
        index: core.ModelIndex,
        value,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        source_index = self.mapToSource(index)
        if not source_index.isValid():
            return False
        return self.sourceModel().setData(source_index, value, role)

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        source_index = self.mapToSource(index)
        if not source_index.isValid():
            return constants.NO_FLAGS
        return self.sourceModel().flags(source_index)

    def mapToSource(self, proxy_idx: core.ModelIndex) -> core.ModelIndex:
        """Map index to source by calculating position from slice values.

        source pos = slice start + proxy pos * slice step)
        """
        source = self.sourceModel()
        if source is None or not proxy_idx.isValid():
            return core.ModelIndex()
        col_range = self.get_column_range()
        row_range = self.get_row_range()
        if proxy_idx.row() >= len(row_range) or proxy_idx.column() >= len(col_range):
            return core.ModelIndex()
        return source.index(row_range[proxy_idx.row()], col_range[proxy_idx.column()])

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        """Map index from source by calculating position based on slice values.

        proxy pos = source pos - slice start / slice step
        """
        if self.sourceModel() is None or not source_index.isValid():
            return core.ModelIndex()
        if source_index.parent().isValid():
            return core.ModelIndex()
        row_range = self.get_row_range()
        col_range = self.get_column_range()
        if source_index.row() not in row_range or source_index.column() not in col_range:
            return core.ModelIndex()
        return self.index(
            row_range.index(source_index.row()), col_range.index(source_index.column())
        )

    def sort(
        self,
        column: int,
        order: constants.SortOrder = constants.ASCENDING,
    ):
        """Sort the source by the source column shown at given proxy column."""
        source = self.sourceModel()
        if source is None:
            return
        rng = self.get_column_range()
        if column < 0:  # restores the source order
            source.sort(column, order)
        elif column < len(rng):
            source.sort(rng[column], order)

    def mapSelectionToSource(self, selection: core.QItemSelection) -> core.QItemSelection:
        result = core.QItemSelection()
        source = self.sourceModel()
        if source is None:
            return result
        row_range = self.get_row_range()
        col_range = self.get_column_range()
        for sel_range in selection:  # ty: ignore[not-iterable]  # stub lacks __iter__
            if sel_range.parent().isValid() or sel_range.model() is not self:
                continue
            top, bottom = max(sel_range.top(), 0), sel_range.bottom()
            left, right = max(sel_range.left(), 0), sel_range.right()
            for first_row, last_row in _blocks(row_range[top : bottom + 1]):
                for first_col, last_col in _blocks(col_range[left : right + 1]):
                    result.select(
                        source.index(first_row, first_col),
                        source.index(last_row, last_col),
                    )
        return result

    def mapSelectionFromSource(
        self, selection: core.QItemSelection
    ) -> core.QItemSelection:
        result = core.QItemSelection()
        if self.sourceModel() is None:
            return result
        row_range = self.get_row_range()
        col_range = self.get_column_range()
        for sel_range in selection:  # ty: ignore[not-iterable]  # stub lacks __iter__
            if sel_range.parent().isValid():
                continue
            rows = _positions(row_range, sel_range.top(), sel_range.bottom())
            cols = _positions(col_range, sel_range.left(), sel_range.right())
            if rows and cols:
                result.select(
                    self.index(rows[0], cols[0]), self.index(rows[-1], cols[-1])
                )
        return result

    def _remove(self, first: int, count: int, parent: core.ModelIndex | None, *, rows):
        source = self.sourceModel()
        rng = self.get_row_range() if rows else self.get_column_range()
        parent = parent or core.ModelIndex()
        if source is None or parent.isValid() or count < 1 or first < 0:
            return False
        if first + count > len(rng):
            return False
        remove = source.removeRows if rows else source.removeColumns
        results = [remove(a, b - a + 1) for a, b in _blocks(rng[first : first + count])]
        return all(results)

    def _source_position(self, position: int, *, rows: bool) -> int | None:
        """Map a proxy insert position (0..count) to a source position.

        In front of the source row / column shown at that position, or behind the
        last shown one. None for slices with a negative step (no clear "in front").
        """
        source = self.sourceModel()
        rng = self.get_row_range() if rows else self.get_column_range()
        if source is None or rng.step < 0 or not 0 <= position <= len(rng):
            return None
        if position < len(rng):  # in front of the source item shown at that position
            return rng[position]
        if rng:  # behind the last shown source item
            return rng[-1] + 1
        source_count = source.rowCount() if rows else source.columnCount()
        return min(max(rng.start, 0), source_count)

    def _insert(self, first: int, count: int, parent: core.ModelIndex | None, *, rows):
        source = self.sourceModel()
        parent = parent or core.ModelIndex()
        if source is None or parent.isValid() or count < 1:
            return False
        if (source_pos := self._source_position(first, rows=rows)) is None:
            return False
        insert = source.insertRows if rows else source.insertColumns
        return insert(source_pos, count)

    def _move(
        self,
        parent: core.ModelIndex,
        first: int,
        count: int,
        destination_parent: core.ModelIndex,
        destination: int,
        *,
        rows: bool,
    ) -> bool:
        source = self.sourceModel()
        rng = self.get_row_range() if rows else self.get_column_range()
        if source is None or parent.isValid() or destination_parent.isValid():
            return False
        if count < 1 or first < 0 or first + count > len(rng):
            return False
        shown = rng[first : first + count]
        if shown.step != 1 and count > 1:  # not one block of source items
            return False
        if (source_dest := self._source_position(destination, rows=rows)) is None:
            return False
        move = source.moveRows if rows else source.moveColumns
        return move(core.ModelIndex(), shown[0], count, core.ModelIndex(), source_dest)

    def moveRows(
        self,
        source_parent: core.ModelIndex,
        source_row: int,
        count: int,
        destination_parent: core.ModelIndex,
        destination_child: int,
    ) -> bool:
        """Move the source rows shown at the given proxy rows.

        They go in front of the source row shown at destination_child (behind the
        last shown one for rowCount()). Several rows only if they are one block in
        the source; not supported for slices with a negative step.
        """
        return self._move(
            source_parent,
            source_row,
            count,
            destination_parent,
            destination_child,
            rows=True,
        )

    def moveColumns(
        self,
        source_parent: core.ModelIndex,
        source_column: int,
        count: int,
        destination_parent: core.ModelIndex,
        destination_child: int,
    ) -> bool:
        """Move the source columns shown at the given proxy columns (see moveRows)."""
        return self._move(
            source_parent,
            source_column,
            count,
            destination_parent,
            destination_child,
            rows=False,
        )

    def _map_drop(
        self, row: int, column: int, parent: core.ModelIndex
    ) -> tuple[int, int, core.ModelIndex] | None:
        """Map drop coordinates to the source (None: can't drop there).

        A drop onto an item goes onto its source item. A drop between rows goes in
        front of the source row shown at that row; row -1 (onto the empty area)
        behind the last shown row. Columns get mapped the same way.
        """
        if parent.isValid():  # onto an item, the proxy has no child levels
            if row != -1 or column != -1:
                return None
            return -1, -1, self.mapToSource(parent)
        source_row = self._source_position(
            self.rowCount() if row == -1 else row, rows=True
        )
        source_column = -1 if column == -1 else self._source_position(column, rows=False)
        if source_row is None or source_column is None:
            return None
        return source_row, source_column, core.ModelIndex()

    def canDropMimeData(
        self,
        data: core.QMimeData,
        action: constants.DropAction,
        row: int,
        column: int,
        parent: core.ModelIndex,
    ) -> bool:
        source = self.sourceModel()
        if source is None or (mapped := self._map_drop(row, column, parent)) is None:
            return False
        return source.canDropMimeData(data, action, *mapped)

    def dropMimeData(
        self,
        data: core.QMimeData,
        action: constants.DropAction,
        row: int,
        column: int,
        parent: core.ModelIndex,
    ) -> bool:
        """Drop onto the source, at the source position of the proxy position."""
        source = self.sourceModel()
        if source is None or (mapped := self._map_drop(row, column, parent)) is None:
            return False
        return source.dropMimeData(data, action, *mapped)

    def removeRows(
        self, row: int, count: int, parent: core.ModelIndex | None = None
    ) -> bool:
        """Remove the source rows shown at the given proxy rows."""
        return self._remove(row, count, parent, rows=True)

    def removeColumns(
        self, column: int, count: int, parent: core.ModelIndex | None = None
    ) -> bool:
        """Remove the source columns shown at the given proxy columns."""
        return self._remove(column, count, parent, rows=False)

    def insertRows(
        self, row: int, count: int, parent: core.ModelIndex | None = None
    ) -> bool:
        """Insert source rows in front of the source row shown at given proxy row.

        Only supported for slices with a positive step.
        """
        return self._insert(row, count, parent, rows=True)

    def insertColumns(
        self, column: int, count: int, parent: core.ModelIndex | None = None
    ) -> bool:
        """Insert source columns in front of the one shown at given proxy column.

        Only supported for slices with a positive step.
        """
        return self._insert(column, count, parent, rows=False)

    @contextlib.contextmanager
    def _slice_change(self):
        """Reset the proxy around a change of the slices (once when nested)."""
        # model might not be initialized yet when called from __init__
        if self._in_slice_change or self.sourceModel() is None:
            yield
            return
        self._in_slice_change = True
        try:
            with self.reset_model():
                yield
        finally:
            self._in_slice_change = False

    def set_indexer(self, indexer):
        with self._slice_change():
            super().set_indexer(indexer)

    def set_column_slice(
        self, value: slice | int | tuple[int | None, int | None, int | None] | None
    ):
        with self._slice_change():
            super().set_column_slice(value)

    def set_row_slice(
        self, value: slice | int | tuple[int | None, int | None, int | None] | None
    ):
        with self._slice_change():
            super().set_row_slice(value)

    # redeclared so that the properties use the setters which reset the proxy.
    column_slice = core.Property(
        list,
        itemmodels.SliceIdentityProxyModel.get_column_tuple,
        set_column_slice,
        doc="Column slice to include for the proxy",
    )
    row_slice = core.Property(
        list,
        itemmodels.SliceIdentityProxyModel.get_row_tuple,
        set_row_slice,
        doc="Row slice to include for the proxy",
    )


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app()
    table = debugging.example_table()
    model = SliceFilterProxyModel(parent=table)
    model.set_column_slice(slice(1, 4))
    model.setSourceModel(table.model())
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
