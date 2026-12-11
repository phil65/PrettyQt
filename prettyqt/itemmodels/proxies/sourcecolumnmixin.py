from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from prettyqt import core

    _Base = core.IdentityProxyModel
else:
    _Base = object


class SourceColumnMixin(_Base):
    """Mixin for proxies which compute one source column (stored in `_column`).

    Keeps `_column` at its source column when columns of the source (below the root)
    get inserted, removed or moved. If the column gets removed, `_column` becomes -1
    (no column gets computed anymore).

    The column follows before the proxy forwards the change, so views reading the
    proxy on columnsInserted & co. see the computed column at its new position.
    """

    _column: int

    def setSourceModel(self, model: core.QAbstractItemModel | None):
        if (old := self.sourceModel()) is not None:
            for signal, slot in self._column_connections(old):
                signal.disconnect(slot)
        # connected before QIdentityProxyModel connects its forwarding
        if model is not None:
            for signal, slot in self._column_connections(model):
                signal.connect(slot)
        super().setSourceModel(model)  # ty: ignore[invalid-argument-type]  # None unsets

    def _column_connections(self, model: core.QAbstractItemModel) -> list[tuple]:
        return [
            (model.columnsInserted, self._on_source_columns_inserted),
            (model.columnsRemoved, self._on_source_columns_removed),
            (model.columnsMoved, self._on_source_columns_moved),
        ]

    def _on_source_columns_inserted(self, parent: core.ModelIndex, first: int, last: int):
        if not parent.isValid() and 0 <= first <= self._column:
            self._column += last - first + 1

    def _on_source_columns_removed(self, parent: core.ModelIndex, first: int, last: int):
        if parent.isValid() or self._column < first:
            return
        if self._column <= last:
            self._column = -1
        else:
            self._column -= last - first + 1

    def _on_source_columns_moved(
        self,
        parent: core.ModelIndex,
        start: int,
        end: int,
        destination: core.ModelIndex,
        column: int,
    ):
        if self._column < 0:
            return
        if parent.isValid() or destination.isValid():
            if not parent.isValid():  # moved away from the root: like a removal
                self._on_source_columns_removed(parent, start, end)
            elif not destination.isValid():  # moved into the root: like an insert
                self._on_source_columns_inserted(
                    destination, column, column + end - start
                )
            return
        count = end - start + 1
        if start <= self._column <= end:  # the column itself moved
            new_start = column if column < start else column - count
            self._column += new_start - start
        elif column <= self._column < start:  # a block moved left over it
            self._column += count
        elif end < self._column < column:  # a block moved right over it
            self._column -= count
