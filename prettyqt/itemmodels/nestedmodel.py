from prettyqt import constants, core, itemmodels


class Root:
    def __init__(self, name="Root", children=None):
        self.children = children or []
        self.name = name


class NestedModel(itemmodels.ListMixin, itemmodels.ModelMixin, core.AbstractItemModel):
    DEFAULT_FLAGS = (
        constants.DRAG_ENABLED | constants.IS_ENABLED | constants.IS_SELECTABLE
    )

    def __init__(self, *args, **kwargs):
        # created first: ListMixin.__init__ assigns the items to root.children.
        self.root = Root()
        super().__init__(*args, **kwargs)

    @property
    def items(self) -> list:
        """The top-level items (the children of the invisible root)."""
        return self.root.children

    @items.setter
    def items(self, value: list):
        self.root.children = value

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        if not index.isValid():
            return constants.NO_FLAGS
        flags = self.DEFAULT_FLAGS
        if index.column() in self.SET_DATA:
            flags |= constants.IS_EDITABLE
        # drag & drop (ListMixin) moves top-level rows only.
        if not self._is_top_level(index.internalPointer()):
            flags &= ~constants.DRAG_ENABLED
        return flags

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        if parent.column() > 0:
            return 0
        return (
            len(parent.internalPointer().children)
            if parent.isValid()
            else len(self.items)
        )

    def index(
        self, row: int, column: int, parent: core.ModelIndex | None = None
    ) -> core.ModelIndex:
        parent = parent or core.ModelIndex()
        if not self.hasIndex(row, column, parent):
            return core.ModelIndex()

        parent_item = parent.internalPointer()
        if not parent_item:
            parent_item = self.root

        return self.createIndex(row, column, parent_item.children[row])

    def parent(self, index: core.ModelIndex | None = None) -> core.ModelIndex:
        # hacky way to let the case without any arguments get through.
        # not really nice, a proper dispatch library would be better.
        # functools.singledispatchmethod doesnt work here.
        if index is None:
            return super().parent()  # ty: ignore[invalid-explicit-return]  # QObject.parent()
        if not index.isValid():
            return core.ModelIndex()

        item = index.internalPointer()
        if item is None or self._is_top_level(item):
            return core.ModelIndex()
        parent_item = item.parent
        return self.createIndex(self._row_for_item(parent_item), 0, parent_item)

    def _is_top_level(self, item) -> bool:
        # items added via the list interface have no parent set.
        return item.parent is None or item.parent is self.root

    def _row_for_item(self, item) -> int:
        siblings = self.items if self._is_top_level(item) else item.parent.children
        return next(i for i, sibling in enumerate(siblings) if sibling is item)

    def data_by_index(self, index):
        return index.internalPointer()
