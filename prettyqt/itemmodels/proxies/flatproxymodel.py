import contextlib
import dataclasses
from typing import TYPE_CHECKING, Any

from prettyqt import core


if TYPE_CHECKING:
    _Base = core.AbstractProxyModel
else:
    _Base = object


@dataclasses.dataclass(frozen=True)
class _Unhashable:
    """Dict key standing in for an unhashable value (equal reprs: same key)."""

    type: type
    repr: str


def hashable_key(value: Any) -> Any:
    """Return given value as a dict key (unhashable values by their repr)."""
    try:
        hash(value)
    except TypeError:
        return _Unhashable(type(value), repr(value))
    return value


class FlatProxyMixin(_Base):
    """Mixin for proxies which reshape a source table into another flat table.

    Provides index() / parent() for a flat (non-hierarchical) model and resets the
    proxy whenever the source model changes, since any source change may reshape the
    whole proxy. (No signals of the source get forwarded "as-is", which also makes it
    possible to use this mixin together with QIdentityProxyModel subclasses.)

    The reset begins on the "about to" signal of a source change (rowsAboutToBeRemoved
    & co.), while the source still has its old shape, and ends on the matching "done"
    signal. Nested source changes give one reset; a "done" signal without its "about
    to" signal (the source was set during the change) and a signal without "about to"
    partner (dataChanged, headerDataChanged) reset at once.

    Subclasses need to implement rowCount, columnCount, data, mapToSource
    and mapFromSource.
    The `_update_cache` hook gets called on every reset, subclasses can use it to
    recompute cached mappings. Setters of subclasses reset with `reset_model()`,
    which joins a reset already open for a source change instead of nesting one.
    Subclasses which can forward some source signals (like dataChanged) override
    `_structure_signals` / `_source_connections`.
    """

    # "about to" signals of the source whose "done" signal is still to come
    _pending_source_changes = 0
    # whether beginResetModel was called and endResetModel is still to come
    _resetting = False

    def setSourceModel(self, model: core.QAbstractItemModel | None):
        if (old := self.sourceModel()) is not None:
            for signal, slot in self._source_connections(old):
                signal.disconnect(slot)
        # a reset begun for a change of the old source covers the switch
        self._begin_reset()
        try:
            # Explicitly use the QAbstractProxyModel implementation, this way
            # QIdentityProxyModel does not connect its signal forwarding.
            core.QAbstractProxyModel.setSourceModel(self, model)  # ty: ignore[invalid-argument-type]  # None unsets
        finally:
            self._end_reset()
        if model is not None:
            for signal, slot in self._source_connections(model):
                signal.connect(slot)

    @staticmethod
    def _about_to_signal_pairs(model: core.QAbstractItemModel) -> list[tuple]:
        """Return the ("done" signal, "about to" signal) pairs of the source."""
        return [
            (model.rowsInserted, model.rowsAboutToBeInserted),
            (model.rowsRemoved, model.rowsAboutToBeRemoved),
            (model.rowsMoved, model.rowsAboutToBeMoved),
            (model.columnsInserted, model.columnsAboutToBeInserted),
            (model.columnsRemoved, model.columnsAboutToBeRemoved),
            (model.columnsMoved, model.columnsAboutToBeMoved),
            (model.modelReset, model.modelAboutToBeReset),
            (model.layoutChanged, model.layoutAboutToBeChanged),
        ]

    def _source_connections(self, model: core.QAbstractItemModel) -> list:
        """Return the (signal, slot) pairs to connect to the source model.

        By default every signal of `_structure_signals` resets the proxy: from its
        "about to" signal on, if it has one. A deleted source model also resets it
        (Qt silently swaps in an empty model).
        """
        pairs = self._about_to_signal_pairs(model)
        connections = []
        for signal in self._structure_signals(model):
            about_to = next((before for done, before in pairs if done == signal), None)
            if about_to is None:
                connections.append((signal, self._on_source_changed))
            else:
                connections += [
                    (about_to, self._on_source_about_to_change),
                    (signal, self._on_source_change_done),
                ]
        return [*connections, (model.destroyed, self._on_source_destroyed)]

    @staticmethod
    def _shape_signals(model: core.QAbstractItemModel):
        """Return the source signals which can change the shape of every reshape."""
        return [
            model.rowsInserted,
            model.rowsRemoved,
            model.rowsMoved,
            model.columnsInserted,
            model.columnsRemoved,
            model.columnsMoved,
            model.modelReset,
            model.layoutChanged,
            model.headerDataChanged,
        ]

    @staticmethod
    def _structure_signals(model: core.QAbstractItemModel):
        # values can affect the shape (for example for unmelt), so we reset.
        return [*FlatProxyMixin._shape_signals(model), model.dataChanged]

    def _update_cache(self):
        """Hook to recompute cached data, called on every source change."""

    @contextlib.contextmanager
    def reset_model(self):
        """Reset the proxy around a change of its settings.

        Joins a reset which is already open (a setter called from a slot of a source
        signal, during the source change), so resets never nest. The cache gets
        recomputed when the reset ends.
        """
        if self._resetting:
            yield
            return
        self._begin_reset()
        try:
            yield
        finally:
            self._end_reset()

    def _begin_reset(self):
        if not self._resetting:
            self._resetting = True
            self.beginResetModel()

    def _end_reset(self):
        """Recompute the cache and end the reset (begun by _begin_reset)."""
        self._pending_source_changes = 0
        try:
            self._update_cache()
        finally:
            self._resetting = False
            self.endResetModel()

    def _on_source_about_to_change(self, *_args):
        self._begin_reset()
        self._pending_source_changes += 1

    def _on_source_change_done(self, *_args):
        if self._pending_source_changes == 0:  # the "about to" signal was missed
            self._on_source_changed()
        elif self._pending_source_changes == 1:
            self._end_reset()
        else:  # nested change, the outer one ends the reset
            self._pending_source_changes -= 1

    def _on_source_changed(self, *_args):
        """Reset the proxy now (or when the ongoing source change is done)."""
        if self._resetting:
            return
        self._begin_reset()
        self._end_reset()

    def _on_source_destroyed(self, *_args):
        # ends a reset of a change which will never be done, too
        self._begin_reset()
        self._end_reset()

    def index(
        self, row: int, column: int = 0, parent: core.ModelIndex | None = None
    ) -> core.ModelIndex:
        parent = parent or core.ModelIndex()
        if parent.isValid() or not self.hasIndex(row, column, parent):
            return core.ModelIndex()
        return self.createIndex(row, column)

    def parent(self, *args) -> core.ModelIndex | core.QObject | None:
        if not args:  # QObject.parent()
            return core.QObject.parent(self)
        return core.ModelIndex()

    def hasChildren(self, parent: core.ModelIndex | None = None) -> bool:
        parent = parent or core.ModelIndex()
        if parent.isValid():
            return False
        return self.rowCount() > 0 and self.columnCount() > 0

    def sibling(self, row: int, column: int, idx: core.ModelIndex) -> core.ModelIndex:
        return self.index(row, column)


class FlatProxyModel(FlatProxyMixin, core.AbstractProxyModel):
    """Base class for proxies which reshape a source table into another flat table."""
