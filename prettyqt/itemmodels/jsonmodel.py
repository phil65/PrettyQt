from collections.abc import Mapping, MutableMapping, MutableSequence
from dataclasses import dataclass
from typing import Any, ClassVar

from prettyqt import constants, core, itemmodels


class NameColumn(itemmodels.ColumnItem):
    name = "Name"
    doc = "Name"

    def get_data(self, item, role):
        match role:
            case constants.DISPLAY_ROLE:
                return str(item.obj.key)


class ValueColumn(itemmodels.ColumnItem):
    name = "Value"
    doc = "Value"
    editable = True

    def get_data(self, item, role):
        match role:
            case constants.DISPLAY_ROLE:
                return repr(item.obj.value)
            case constants.EDIT_ROLE:
                return item.obj.value

    def get_flags(self, tree_item):
        flags = super().get_flags(tree_item)
        if not _is_editable(tree_item):
            return flags & ~constants.IS_EDITABLE
        return flags

    def set_data(self, item, value, role):
        match role:
            case constants.EDIT_ROLE if _is_editable(item):
                # write through to the original data structure
                container = _parent_container(item)
                if container is not None:
                    container[item.obj.key] = value
                item.obj.value = value
                item.obj.typ = type(value)
                # a container gets its children fetched again.
                item.children_fetched = False
                return True
        return False


class TypeColumn(itemmodels.ColumnItem):
    name = "Type"
    doc = "Type"

    def get_data(self, item, role):
        match role:
            case constants.DISPLAY_ROLE:
                return repr(item.obj.typ)


def _is_container(value: Any) -> bool:
    return isinstance(value, Mapping | list | tuple | set | frozenset)


def _parent_container(item) -> Any:
    """Return the container holding the item's value (None for the top item)."""
    parent = item.parent_item
    return parent.obj.value if parent is not None and parent.obj is not None else None


def _is_editable(item) -> bool:
    """Leaves in mutable containers (or a top-level leaf) can be edited."""
    if _is_container(item.obj.value):
        return False
    container = _parent_container(item)
    return container is None or isinstance(container, MutableMapping | MutableSequence)


@dataclass
class JsonItem:
    key: str | int
    value: Any
    typ: type | None = None


class JsonModel(itemmodels.ColumnItemModel):
    COLUMNS: ClassVar = [NameColumn, ValueColumn, TypeColumn]
    SUPPORTS = Mapping

    def __init__(
        self,
        obj: Any,
        show_root: bool = True,
        **kwargs,
    ):
        super().__init__(
            obj=JsonItem(key="", value=obj, typ=type(obj)),
            columns=self.COLUMNS,
            show_root=show_root,
            **kwargs,
        )

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, Mapping)

    def set_root_item(self, obj: Any):
        """Set new data to display. Resets the model."""
        if not isinstance(obj, JsonItem):
            obj = JsonItem(key="", value=obj, typ=type(obj))
        super().set_root_item(obj)

    def setData(
        self,
        index: core.ModelIndex,
        value: Any,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if not super().setData(index, value, role):
            return False
        # the type column changes too, and the parents show the container's repr.
        last = self.columnCount() - 1
        self.dataChanged.emit(index.siblingAtColumn(0), index.siblingAtColumn(last))
        parent = index.parent()
        while parent.isValid():
            self.dataChanged.emit(parent.siblingAtColumn(1), parent.siblingAtColumn(last))
            parent = parent.parent()
        return True

    def _has_children(self, item: JsonModel.TreeItem) -> bool:
        return _is_container(item.obj.value) and bool(item.obj.value)

    def _fetch_object_children(
        self, item: JsonModel.TreeItem
    ) -> list[JsonModel.TreeItem]:
        """Fetch the children of a Python object.

        Returns: list of treeitem.TreeItems
        """
        # items = []
        match item.obj.value:
            case Mapping():
                return [
                    self.TreeItem(obj=JsonItem(key=k, value=v, typ=type(v)))
                    for k, v in item.obj.value.items()
                ]

            case _ if _is_container(item.obj.value):
                return [
                    self.TreeItem(obj=JsonItem(key=k, value=v, typ=type(v)))
                    for k, v in enumerate(item.obj.value)
                ]
        return []


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    dist = [dict(a=2, b={"a": 4, "b": [1, 2, 3], "jkjkjk": "tekjk"}), 6, "jkjk"]
    table = widgets.TreeView()
    model = JsonModel(dist, parent=table)
    table.set_model(model)
    table.proxifier[0].modify(lambda x: x * 2)
    table.proxifier[1].modify(lambda x: x * 4)
    table.setRootIsDecorated(True)
    # table.setSortingEnabled(True)
    table.show()
    app.exec()
