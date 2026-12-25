from collections.abc import Iterable
from typing import TYPE_CHECKING, cast

from prettyqt import constants, core, widgets


if TYPE_CHECKING:
    from prettyqt.qt import QtWidgets

    _TreeViewBase = QtWidgets.QTreeView
else:
    _TreeViewBase = object


class TreeViewMixin(widgets.AbstractItemViewMixin, _TreeViewBase):
    def __init__(
        self,
        *args,
        root_is_decorated: bool = True,
        all_columns_show_focus: bool = True,
        uniform_row_heights: bool = True,
        alternating_row_colors: bool = True,
        selection_mode: str = "extended",
        **kwargs,
    ):
        super().__init__(
            *args,
            root_is_decorated=root_is_decorated,
            all_columns_show_focus=all_columns_show_focus,
            uniform_row_heights=uniform_row_heights,
            alternating_row_colors=alternating_row_colors,
            selection_mode=selection_mode,
            **kwargs,
        )
        if not self.styleSheet():  # keep a style sheet passed as kwarg
            self.setStyleSheet("QTreeView::item { padding: 5px }")
        header_hidden = self.isHeaderHidden()
        self.h_header = widgets.HeaderView("horizontal", parent=self)
        self.setHeaderHidden(header_hidden)

    @property
    def h_header(self) -> widgets.HeaderView:
        # prettyqt installs its own HeaderView on construction
        return cast("widgets.HeaderView", self.header())

    @h_header.setter
    def h_header(self, header: widgets.QHeaderView):
        self.setHeader(header)

    def show_root(self, value: bool):
        self.setRootIndex(core.QModelIndex())
        if not value:
            self.setRootIndex(self.model().index(0, 0))

    def set_expanded(
        self, index: core.ModelIndex | Iterable[core.ModelIndex], expanded: bool = True
    ):
        """Set expaned state of an index or an Iterable of indexes."""
        match index:
            case Iterable():
                for idx in index:
                    self.setExpanded(idx, expanded)
            case _:
                self.setExpanded(index, expanded)

    def expand_all(self, depth: int | None = None):
        if depth is None:
            super().expandAll()
        else:
            model = self.model()
            if not isinstance(model, core.AbstractItemModelMixin):
                # plain Qt models have no iter_tree: depth 1 = top-level items expanded
                self.expandToDepth(depth - 1)
                return
            for idx in model.iter_tree(parent_index=self.rootIndex(), depth=depth):
                self.setExpanded(idx, True)

    def set_sorting_enabled(self, enabled: bool, do_sort: bool = False):
        """Hack to avoid direct sort when setting sorting enabled."""
        model = self.model()
        if not do_sort and model is not None:
            backup = model.sort
            model.sort = lambda x, y: None  # ty: ignore[invalid-assignment]
        self.setSortingEnabled(enabled)
        if not do_sort and model is not None:
            model.sort = backup

    def set_indentation(self, indentation: int):
        self.setIndentation(indentation)

    def setup_list_style(self):
        self.setSelectionBehavior(self.SelectionBehavior.SelectRows)
        self.h_header.setStretchLastSection(True)

    def adapt_sizes(self):
        model = self.model()
        if model is not None and (model.rowCount() * model.columnCount()) < 1000:  # noqa: PLR2004
            self.h_header.resizeSections(self.h_header.ResizeMode.ResizeToContents)
        else:
            self.h_header.resize_sections("interactive")

    def sort_by_column(self, column: int | None, ascending: bool = True):
        column = -1 if column is None else column
        order = constants.ASCENDING if ascending else constants.DESCENDING
        self.sortByColumn(column, order)


class TreeView(TreeViewMixin, widgets.QTreeView):
    """Default model/view implementation of a tree view."""


if __name__ == "__main__":
    app = widgets.app()
    dlg = widgets.MainWindow()
    status_bar = TreeView()
    dlg.show()
    app.exec()
