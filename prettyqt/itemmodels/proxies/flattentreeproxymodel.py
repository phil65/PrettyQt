from prettyqt import constants, core
from prettyqt.itemmodels.proxies.flatproxymodel import FlatProxyMixin


class FlattenTreeProxyModel(FlatProxyMixin, core.AbstractProxyModel):
    """Proxy model to flatten a tree to appear like a table.

    ### Example

    Original model:

    === "Without proxy"

        ```py
        table = widgets.TreeView()
        source_model = itemmodels.ParentClassTreeModel(widgets.Frame)
        table.set_model(source_model)
        # table.proxifier.flatten()
        ```
        <figure markdown>
          ![Image title](../../images/flattentreeproxymodel_without.png)
        </figure>

    === "With proxy"

        ```py
        table = widgets.TreeView()
        source_model = itemmodels.ParentClassTreeModel(widgets.Frame)
        table.set_model(source_model)
        table.proxifier.flatten()
        ```
        <figure markdown>
          ![Image title](../../images/flattentreeproxymodel.png)
        </figure>

    === "Path mode"

        ```py
        table = widgets.TreeView()
        source_model = itemmodels.ParentClassTreeModel(widgets.Frame)
        table.set_model(source_model)
        table.proxifier.flatten(show_path=True)
        ```
        <figure markdown>
          ![Image title](../../images/flattentreeproxymodel_path.png)
        </figure>

    === "Leaves only mode"

        ```py
        table = widgets.TreeView()
        source_model = itemmodels.ParentClassTreeModel(widgets.Frame)
        table.set_model(source_model)
        table.proxifier.flatten(leaves_only=True)
        ```
        <figure markdown>
          ![Image title](../../images/flattentreeproxymodel_leaves_only.png)
        </figure>

    Lazy source models (canFetchMore / fetchMore, like QFileSystemModel) get loaded
    as needed: the proxy can fetch more as long as a shown source node can, and
    each fetchMore() fetches the children of the first such node, so views load
    the tree while it gets scrolled (in leaves-only mode, nodes still waiting for
    their children are no leaves yet).
    When the root index gets removed from the source, the proxy is empty.

    ```py
    table.proxifier.flatten()
    # or
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.set_source_model(model)
    table.set_model(proxy)
    ```
    """

    ID = "flatten_tree"

    def __init__(self, parent: core.QObject | None = None, **kwargs):
        self._leaves_only = False
        self._show_path = False
        self._source_column = 0
        self.PATH_SEPARATOR = " / "
        self._source_root_index = core.QPersistentModelIndex()
        # whether a root index was set (when it gets removed, nothing is shown)
        self._has_root = False
        # row paths of the source nodes which can fetch more, in proxy order
        self._fetchable: list[tuple[int, ...]] = []
        # proxy row -> row path below the root index
        self._source_key: list[tuple[int, ...]] = []
        # row path below the root index -> proxy row
        self._source_offset: dict[tuple[int, ...], int] = {}
        super().__init__(parent, **kwargs)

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

    def _source_connections(self, model: core.QAbstractItemModel) -> list:
        return [
            *super()._source_connections(model),
            (model.dataChanged, self._source_data_changed),
            (model.headerDataChanged, self._source_header_data_changed),
        ]

    def setSourceModel(self, model: core.QAbstractItemModel | None):
        # the root index is reset within the reset of the source switch
        self._begin_reset()
        self._source_root_index = core.QPersistentModelIndex()
        self._has_root = False
        super().setSourceModel(model)

    def _update_cache(self):
        self._update_mapping()

    def set_source_column(self, column: int):
        with self.reset_model():
            self._source_column = column

    def get_source_column(self) -> int:
        return self._source_column

    def set_root_index(self, root_index: core.ModelIndex):
        """Only show the descendants of given source index.

        An invalid index shows the whole tree. Once the root index gets removed
        from the source, the proxy shows nothing.
        """
        with self.reset_model():
            self._source_root_index = core.QPersistentModelIndex(root_index)
            self._has_root = root_index.isValid()

    def get_root_index(self) -> core.ModelIndex:
        return core.ModelIndex(
            self._source_root_index  # ty: ignore[invalid-argument-type]  # stub lacks overload
        )

    def set_leaves_only(self, leaves_only: bool):
        if leaves_only != self._leaves_only:
            with self.reset_model():
                self._leaves_only = leaves_only

    def is_leaves_only(self) -> bool:
        return self._leaves_only

    def set_show_path(self, show: bool):
        if show != self._show_path:
            with self.reset_model():
                self._show_path = show

    def is_path_shown(self) -> bool:
        return self._show_path

    def _get_source_key(self, source_index: core.ModelIndex) -> tuple[int, ...] | None:
        """Return the row path of given source index below the root index.

        Returns None if the index is not a descendant of the root index.
        """
        root = self.get_root_index()
        if self._has_root and not root.isValid():  # the root got removed
            return None
        key: list[int] = []
        while source_index.isValid():
            if source_index == root:
                break
            key.append(source_index.row())
            source_index = source_index.parent()
        else:
            if root.isValid():
                return None
        return tuple(reversed(key))

    def mapFromSource(self, source_index: core.ModelIndex) -> core.ModelIndex:
        if not source_index.isValid() or source_index.column() != self._source_column:
            return core.ModelIndex()
        key = self._get_source_key(source_index)
        if key is None or (row := self._source_offset.get(key)) is None:
            return core.ModelIndex()
        return self.index(row, 0)

    def _source_index_for_key(
        self, key: tuple[int, ...], column: int = 0
    ) -> core.ModelIndex:
        """Return the source index for given row path below the root index."""
        model = self.sourceModel()
        source_index = self.get_root_index()
        if model is None or not key:
            return source_index
        *parent_rows, last_row = key
        for source_row in parent_rows:
            source_index = model.index(source_row, 0, source_index)
        return model.index(last_row, column, source_index)

    def mapToSource(self, index: core.ModelIndex) -> core.ModelIndex:
        if self.sourceModel() is None or not index.isValid():
            return core.ModelIndex()
        if not 0 <= (row := index.row()) < len(self._source_key):
            return core.ModelIndex()
        return self._source_index_for_key(self._source_key[row], self._source_column)

    def _next_fetchable(self) -> core.ModelIndex | None:
        """Return the first shown source node which can fetch more children."""
        if (model := self.sourceModel()) is None:
            return None
        for key in self._fetchable:
            source_index = self._source_index_for_key(key)
            if (source_index.isValid() or not key) and model.canFetchMore(source_index):
                return source_index
        return None

    def canFetchMore(self, parent: core.ModelIndex | None = None) -> bool:
        parent = parent or core.ModelIndex()
        return not parent.isValid() and self._next_fetchable() is not None

    def fetchMore(self, parent: core.ModelIndex | None = None):
        """Fetch the children of the first shown source node waiting for them."""
        parent = parent or core.ModelIndex()
        if not parent.isValid() and (source_index := self._next_fetchable()) is not None:
            self.sourceModel().fetchMore(source_index)

    def index(
        self, row: int, column: int = 0, parent: core.ModelIndex | None = None
    ) -> core.ModelIndex:
        parent = parent or core.ModelIndex()
        if parent.isValid() or not self.hasIndex(row, column, parent):
            return core.ModelIndex()
        return self.createIndex(row, column, row)

    def rowCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() else len(self._source_key)

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        parent = parent or core.ModelIndex()
        return 0 if parent.isValid() or self.sourceModel() is None else 1

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        model = self.sourceModel()
        if orientation == constants.HORIZONTAL:
            if section != 0 or model is None:
                return None
            return model.headerData(self._source_column, orientation, role)
        # source row numbers would repeat, so number the flattened rows.
        return core.QAbstractItemModel.headerData(self, section, orientation, role)

    def sort(self, column: int, order: constants.SortOrder = constants.ASCENDING):
        if (source := self.sourceModel()) is not None and column == 0:
            source.sort(self._source_column, order)

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        return super().flags(index)
        # this would disable non-leave items
        # index = self.mapToSource(index)
        # model = self.sourceModel()
        # enabled = flags & constants.ItemFlag.ItemIsEnabled
        # if model is not None and model.rowCount(index) > 0 and enabled:
        #     flags ^= constants.ItemFlag.ItemIsEnabled
        # return flags

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role == constants.DISPLAY_ROLE and self._show_path:
            source_index = self.mapToSource(index)
            if not source_index.isValid():
                return None
            root = self.get_root_index()
            pieces = []
            while source_index.isValid() and source_index != root:
                pieces.append(source_index.siblingAtColumn(self._source_column).data())
                source_index = source_index.parent()
            return self.PATH_SEPARATOR.join(str(i) for i in reversed(pieces))
        return super().data(index, role)

    def _update_mapping(self):
        self._source_key = []
        self._source_offset = {}
        self._fetchable = []
        if (model := self.sourceModel()) is None:
            return
        root = self.get_root_index()
        if self._has_root and not root.isValid():  # the root got removed
            return
        # iterative depth-first walk, parents before their children.
        stack: list[tuple[core.ModelIndex, tuple[int, ...]]] = [(root, ())]
        while stack:
            parent, parent_key = stack.pop()
            rowcount = model.rowCount(parent)
            # (QFileSystemModel can "fetch more" for files, which have no children)
            if waiting := model.canFetchMore(parent) and model.hasChildren(parent):
                self._fetchable.append(parent_key)
            # a node waiting for its children is no leaf (yet)
            is_leaf = rowcount == 0 and not waiting
            if parent_key and (is_leaf or not self._leaves_only):
                self._source_offset[parent_key] = len(self._source_key)
                self._source_key.append(parent_key)
            stack.extend(
                (model.index(row, 0, parent), (*parent_key, row))
                for row in reversed(range(rowcount))
            )

    def _source_data_changed(
        self,
        top_left: core.ModelIndex,
        bottom_right: core.ModelIndex,
        roles: list[int] | None = None,
    ):
        if not top_left.column() <= self._source_column <= bottom_right.column():
            return
        if self._show_path:
            # paths of all descendants may have changed.
            if self.rowCount():
                self.dataChanged.emit(
                    self.index(0, 0), self.index(self.rowCount() - 1, 0), roles or []
                )
            return
        for row in range(top_left.row(), bottom_right.row() + 1):
            mapped = self.mapFromSource(top_left.sibling(row, self._source_column))
            if mapped.isValid():
                self.dataChanged.emit(mapped, mapped, roles or [])

    def _source_header_data_changed(
        self, orientation: constants.Orientation, first: int, last: int
    ):
        if orientation == constants.HORIZONTAL and first <= self._source_column <= last:
            self.headerDataChanged.emit(orientation, 0, 0)

    leaves_only = core.Property(
        bool,
        is_leaves_only,
        set_leaves_only,
        doc="Whether to only show the tree leaves",
    )
    show_path = core.Property(
        bool,
        is_path_shown,
        set_show_path,
        doc="Show the complete path in first column",
    )


if __name__ == "__main__":
    from prettyqt import itemmodels, widgets

    app = widgets.app()
    table = widgets.TreeView()
    source_model = itemmodels.ParentClassTreeModel(widgets.Frame)
    table.set_model(source_model)
    table.expandAll()
    table.proxifier.flatten(leaves_only=True)
    table.show()
    table.resize(600, 500)
    table.h_header.resize_sections("stretch")
    table.set_icon("mdi6.table-pivot")
    table.set_title("Flatten")
    app.exec()
