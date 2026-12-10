import logging
from typing import TYPE_CHECKING, Any

from prettyqt import core


if TYPE_CHECKING:
    from collections.abc import Callable


logger = logging.getLogger(__name__)


class PredicateFilterProxyModel(core.SortFilterProxyModel):
    """A simple filter proxy model with settable filter predicates.

    ### Example:
    ```py
    proxy = PredicateFilterProxyModel()
    proxy.add_filter(lambda value: value < 1)
    ```
    """

    ID = "predicate_filter"

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self._filters: list[Callable[[Any], bool]] = []

    def clear_filters(self):
        with self.change_filter("rows"):
            self._filters = []

    def add_filter(self, predicate: Callable[[Any], bool]):
        with self.change_filter("rows"):
            self._filters.append(predicate)

    def filterAcceptsRow(self, row, parent):
        source = self.sourceModel()
        col = self.filterKeyColumn()
        role = self.filterRole()
        index = source.index(row, col, parent)
        data = source.data(index, role)

        def apply(f: Callable):
            # an exception escaping filterAcceptsRow is fatal on PyQt6.
            try:
                return f(data)
            except Exception:
                logger.debug("Predicate %r failed for %r", f, data, exc_info=True)
                return False

        return all(apply(f) for f in self._filters)


if __name__ == "__main__":
    from prettyqt import widgets
    from prettyqt.itemmodels import JsonModel

    app = widgets.app()
    dist = [
        dict(
            assss=2,
            bffff={
                "a": 4,
                "b": [1, 2, 3],
                "jkjkjk": "tekjk",
                "sggg": "tekjk",
                "fdfdf": "tekjk",
                "xxxx": "xxx",
            },
        ),
        6,
        "jkjk",
    ]

    _source_model = JsonModel(dist)
    model = PredicateFilterProxyModel()
    model.setFilterKeyColumn(1)
    model.setSourceModel(_source_model)
    table = widgets.TreeView()
    table.setRootIsDecorated(True)
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
