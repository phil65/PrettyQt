import contextlib
import logging

from prettyqt import core


logger = logging.getLogger(__name__)


class SliceIdentityProxyModel(core.IdentityProxyModel):
    """Base model for slice proxy models.

    By itself, this proxy does nothing.
    It just provides all needed helper functions to deal with slices.
    `indexer_contains` should be used by subclasses in order to check whether the proxy
    should be applied.

    The slice is applied to every level of a tree: the row slice is resolved against
    the row count of each parent, the column slice against the column count of the root.

    Changing the slice emits `dataChanged` for the area of the old and the new slice
    (for every tree level), with the roles from `_slice_roles()`. Subclasses whose
    options change cells inside the slice call `_emit_slice_data_changed()`.
    Subclasses which reset the model around a slice change set `_in_slice_change`
    meanwhile; no `dataChanged` is emitted then, the reset refreshes everything.
    """

    _indexer: tuple[slice, slice] = (slice(None), slice(None))
    # set by subclasses which reset the model while the slice changes.
    _in_slice_change = False
    _slice_update_active = False
    _slice_ready = False

    def __init__(self, indexer=None, **kwargs):
        super().__init__(**kwargs)
        if indexer is not None:
            self.set_indexer(indexer)
        self._slice_ready = True

    def indexer_contains(self, index: core.ModelIndex | tuple[int, int]) -> bool:
        """Check whether given ModelIndex is included in our Indexer."""
        if isinstance(index, core.ModelIndex):
            parent = self.mapToSource(index.parent()) if index.isValid() else None
            row, column = index.row(), index.column()
        else:
            parent = None
            row, column = index
        return row in self.get_row_range(parent) and column in self.get_column_range()

    def update_slice_boundaries(self, sl: slice, count: int) -> slice:
        """Update slice boundaries by resolving negative indexes."""
        return slice(*sl.indices(count))

    def _slice_roles(self) -> list[int]:
        """Roles the proxy changes inside the slice (empty list: all roles)."""
        return []

    def _emit_slice_data_changed(
        self,
        roles: list[int] | None = None,
        indexers: list[tuple[slice, slice]] | None = None,
        *,
        recursive: bool = True,
    ):
        """Emit dataChanged for the area of given indexers (default: current one).

        One signal per tree level, spanning the rows and columns of all given
        indexers. Child levels are found by checking every row for children
        (O(rows), skipped for table and list models and with recursive=False;
        views repaint the whole viewport for a dataChanged range anyway).
        """
        source = self.sourceModel()
        if not self._slice_ready or source is None:
            return
        flat = isinstance(source, core.QAbstractTableModel | core.QAbstractListModel)
        indexers = indexers or [self._indexer]
        roles = self._slice_roles() if roles is None else roles
        source_parents = [core.ModelIndex()]  # walked in the source (faster)
        while source_parents:
            source_parent = source_parents.pop()
            parent = self.mapFromSource(source_parent)
            row_count = self.rowCount(parent)
            col_count = self.columnCount(parent)
            if row_count == 0 or col_count == 0:
                continue
            rows = [range(*r.indices(row_count)) for r, _ in indexers]
            cols = [range(*c.indices(col_count)) for _, c in indexers]
            # first and last value of a range are its bounds (min() would iterate)
            row_bounds = [b for r in rows if r for b in (r[0], r[-1])]
            col_bounds = [b for c in cols if c for b in (c[0], c[-1])]
            if row_bounds and col_bounds:
                self.dataChanged.emit(
                    self.index(min(row_bounds), min(col_bounds), parent),
                    self.index(max(row_bounds), max(col_bounds), parent),
                    roles,
                )
            if not recursive or flat:
                break
            source_parents.extend(
                idx
                for row in range(source.rowCount(source_parent))
                if source.hasChildren(idx := source.index(row, 0, source_parent))
            )

    @contextlib.contextmanager
    def _slice_update(self):
        """Emit dataChanged for old and new slice after the slice changed (once)."""
        if self._slice_update_active or self._in_slice_change:
            yield
            return
        old = self._indexer
        self._slice_update_active = True
        try:
            yield
        finally:
            self._slice_update_active = False
        if self._indexer != old:
            self._emit_slice_data_changed(indexers=[old, self._indexer])

    def set_indexer(self, indexer):
        """Set the slice, takes basically anything which is common for __getitem__.

        Note the asymmetry for single values (kept for compatibility):

        * `None`: everything (all rows, all columns)
        * `int`: a single COLUMN (all rows), like `proxifier[0]`
        * `slice`: a ROW slice (all columns), like `proxifier[1:3]`
        * `(rows, columns)`: each one an int, a slice, a (start, stop, step) tuple
          or None.
        """
        with self._slice_update():
            match indexer:
                case None:
                    self._indexer = (slice(None), slice(None))
                case int() as column:
                    self.set_column_slice(column)
                case slice() as row_slice:
                    self._indexer = (row_slice, slice(None))
                case row_slice, col_slice:
                    self.set_column_slice(col_slice)
                    self.set_row_slice(row_slice)
                case _:
                    raise TypeError(indexer)

    def get_column_slice(self) -> slice:
        match self._indexer:
            case None | (_, None):
                return slice(None)
            case (_, slice() as col_slice):
                return col_slice
            case _:
                raise TypeError(self._indexer)

    def get_row_slice(self) -> slice:
        match self._indexer:
            case None | (None, _):
                return slice(None)
            case (slice() as row_slice, _):
                return row_slice
            case _:
                raise TypeError(self._indexer)

    def set_column_slice(
        self, value: slice | int | tuple[int | None, int | None, int | None] | None
    ):
        """Throw anything at this method in order to set the column slice."""
        match value:
            case slice() as col_slice:
                sl = col_slice
            case int() as col:
                sl = slice(col, col + 1 if col != -1 else None)
            case None:
                sl = slice(None)
            case (
                int() | None as start,
                int() | None as stop,
                int() | None as step,
            ):
                sl = slice(start, stop, step)
            case _:
                raise TypeError(value)
        with self._slice_update():
            self._indexer = (self.get_row_slice(), sl)

    def set_row_slice(
        self, value: slice | int | tuple[int | None, int | None, int | None] | None
    ):
        """Throw anything at this method in order to set the row slice."""
        match value:
            case slice() as row_slice:
                sl = row_slice
            case int() as row:
                sl = slice(row, row + 1 if row != -1 else None)
            case None:
                sl = slice(None)
            case (
                int() | None as start,
                int() | None as stop,
                int() | None as step,
            ):
                sl = slice(start, stop, step)
            case _:
                raise TypeError(value)
        with self._slice_update():
            self._indexer = (sl, self.get_column_slice())

    def get_row_range(self, parent: core.ModelIndex | None = None) -> range:
        """Return a range for the row slice with valid start / stop / step values.

        Arguments:
            parent: source parent index to get the range for (default: root)
        """
        source = self.sourceModel()
        row_count = 0 if source is None else source.rowCount(parent or core.ModelIndex())
        return range(*self.get_row_slice().indices(row_count))

    def get_column_range(self) -> range:
        """Return a range for the column slice with valid start / stop / step values."""
        source = self.sourceModel()
        col_count = 0 if source is None else source.columnCount()
        return range(*self.get_column_slice().indices(col_count))

    def position_in_column_slice(self, col: int) -> int:
        """Can be interpreted as slice.index(col) if slice would be a list."""
        return self.get_column_range().index(col)

    def position_in_row_slice(
        self, row: int, parent: core.ModelIndex | None = None
    ) -> int:
        """Can be interpreted as slice.index(row) if slice would be a list."""
        return self.get_row_range(parent).index(row)

    # The Qt typesystems dont like slices (or ranges / tuples)
    # seems what works is to throw tuples at a QtProperty declared as list.
    # otherwise change this to list getters/setters.

    def get_column_tuple(self) -> tuple[int | None, int | None, int | None]:
        """Get tuple representation of the column slice."""
        sl = self.get_column_slice()
        return (sl.start, sl.stop, sl.step)

    def get_row_tuple(self) -> tuple[int | None, int | None, int | None]:
        """Get tuple representation of the row slice."""
        sl = self.get_row_slice()
        return (sl.start, sl.stop, sl.step)

    column_slice = core.Property(
        list,
        get_column_tuple,
        set_column_slice,
        doc="Column slice to include for the proxy",
    )
    row_slice = core.Property(
        list,
        get_row_tuple,
        set_row_slice,
        doc="Row slice to include for the proxy",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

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
    table.proxifier[-1].change_flags(enabled=False)
    model.insertColumn(0, [gui.StandardItem("new"), gui.StandardItem("new")])
    table.show()
    with app.debug_mode():
        app.exec()
