from collections.abc import Hashable, Mapping
import logging
import pathlib
from typing import TYPE_CHECKING, ClassVar

from prettyqt import constants, itemmodels


if TYPE_CHECKING:
    from prettyqt import core


logger = logging.getLogger(__name__)


class TupleTreeModel(itemmodels.TreeModel):
    """Base Tree Model to display a dict[tuple[Any], str] data structure.

    The dictionary keys are tuples of path parts, like ("path", "to", "something")

    ```py
    mapping = {("a",): "test2", ("a", "b"): "test", ("a", "b", "c"): "test3"}
    model = TupleTreeModel(mapping)
    table = widgets.TreeView()
    table.set_model(model)
    table.show()
    ```

    The children of each node come from an index built when the mapping is set
    (constructor / `set_root_item`). After changing `model.mapping` directly, call
    `model.set_root_item(model.mapping)` to rebuild it.
    """

    SUPPORTS = dict[tuple[Hashable, ...] | pathlib.PurePath, str]
    HEADER: ClassVar = ["Name"]

    def __init__(self, mapping: Mapping, **kwargs):
        self._set_mapping(mapping)
        super().__init__((), **kwargs)

    def set_root_item(self, obj: Mapping | tuple | pathlib.PurePath):
        """Show a new mapping, or the subtree of a key of the current one.

        Rebuilds the child index from the mapping in both cases. Resets the model.
        """
        if isinstance(obj, Mapping):
            self._set_mapping(obj)
            obj = ()
        else:
            self._set_mapping(self.mapping)
            obj = _to_tuple(obj)
        super().set_root_item(obj)

    def _set_mapping(self, mapping: Mapping):
        self.mapping = {(): "root"} | {_to_tuple(k): v for k, v in mapping.items()}
        # parent key -> child keys; a dict keeps insertion order and removes duplicates
        index: dict[tuple, dict[tuple, None]] = {}
        for key in self.mapping:
            for depth in range(len(key)):
                index.setdefault(key[:depth], {})[key[: depth + 1]] = None
        self._children_index = index

    def columnCount(self, parent: core.ModelIndex | None = None):
        return len(self.HEADER)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> str | None:
        match orientation, role, section:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE, _ if (
                0 <= section < len(self.HEADER)
            ):
                return self.HEADER[section]
        return None

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        tup = self.data_by_index(index).obj
        match role, index.column():
            case constants.DISPLAY_ROLE, 0:
                # intermediate nodes may not be part of the mapping.
                value = self.mapping.get(tup)
                return str(tup[-1] if value is None and tup else value)
            case constants.USER_ROLE, _:
                return tup
        return None

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case dict() if instance and all(
                isinstance(k, pathlib.PurePath | tuple) for k in instance
            ):
                return True
        return False

    def _child_keys(self, parts: tuple) -> list[tuple]:
        return list(self._children_index.get(parts, ()))

    def _fetch_object_children(
        self, item: TupleTreeModel.TreeItem
    ) -> list[TupleTreeModel.TreeItem]:
        return [self.TreeItem(obj=k) for k in self._child_keys(item.obj)]

    def _has_children(self, item: TupleTreeModel.TreeItem) -> bool:
        return bool(self._children_index.get(item.obj))


def _to_tuple(key) -> tuple:
    match key:
        case pathlib.PurePath():
            return key.parts
        case tuple():
            return key
    return (key,)


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    view = widgets.TreeView()
    view.setRootIsDecorated(True)
    mapping = {"a": "test", ("a", "b"): "test", ("a", "b", "c"): "test"}
    model = TupleTreeModel(mapping)
    view.set_model(model)
    view.setEditTriggers(view.EditTrigger.AllEditTriggers)
    view.set_delegate("editor")
    view.resize(1000, 1000)
    view.show()
    with app.debug_mode():
        app.exec()
