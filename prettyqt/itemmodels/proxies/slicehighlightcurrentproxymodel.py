import contextlib
from typing import TYPE_CHECKING, Literal
import weakref

from prettyqt import constants, core, debugging, itemmodels
from prettyqt.qt import QtGui
from prettyqt.utils import colors


if TYPE_CHECKING:
    from prettyqt import widgets
    from prettyqt.utils import datatypes


HighlightModeStr = Literal["column", "row", "all"]


class SliceHighlightCurrentProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model which highlights all cells with same data as current index.

    Highlights all cells with same content in given role as currently focused cell
    with a user-specified color.

    Possible modes are:

    * `all`: Highlight all cells with same value.
    * `column`: Highlight all cells with same value and same column as current.
    * `row`: Highlight all cells with same value and same row as current.

    === "Without proxy"

        ```py
        dct = dict(
            a=["a", "b", "a", "b"],
            b=["a", "b", "a", "b"],
            c=["a", "b", "a", "b"],
            d=["b", "a", "b", "a"],
            e=["a", "b", "a", "a"],
        )
        model = gui.StandardItemModel.from_dict(dct)
        table = widgets.TableView()
        table.set_model(model)
        # apply proxy to every 2nd column
        # table.proxifier[:, ::2].highlight_current(mode="column")
        ```
        <figure markdown>
          ![Image title](../../images/slicehighlightcurrentproxymodel_none.png)
        </figure>

    === "Row mode"

        ```py
        dct = dict(
            a=["a", "b", "a", "b"],
            b=["a", "b", "a", "b"],
            c=["a", "b", "a", "b"],
            d=["b", "a", "b", "a"],
            e=["a", "b", "a", "a"],
        )
        model = gui.StandardItemModel.from_dict(dct)
        table = widgets.TableView()
        table.set_model(model)
        # apply proxy to every 2nd column
        table.proxifier[:, ::2].highlight_current(mode="row")
        ```
        <figure markdown>
          ![Image title](../../images/slicehighlightcurrentproxymodel_row.png)
        </figure>

    === "Column mode"

        ```py
        dct = dict(
            a=["a", "b", "a", "b"],
            b=["a", "b", "a", "b"],
            c=["a", "b", "a", "b"],
            d=["b", "a", "b", "a"],
            e=["a", "b", "a", "a"],
        )
        model = gui.StandardItemModel.from_dict(dct)
        table = widgets.TableView()
        table.set_model(model)
        # apply proxy to every 2nd column
        table.proxifier[:, ::2].highlight_current(mode="column")
        ```
        <figure markdown>
          ![Image title](../../images/slicehighlightcurrentproxymodel_column.png)
        </figure>

    === "All mode"

        ```py
        dct = dict(
            a=["a", "b", "a", "b"],
            b=["a", "b", "a", "b"],
            c=["a", "b", "a", "b"],
            d=["b", "a", "b", "a"],
            e=["a", "b", "a", "a"],
        )
        model = gui.StandardItemModel.from_dict(dct)
        table = widgets.TableView()
        table.set_model(model)
        # apply proxy to every 2nd column
        table.proxifier[:, ::2].highlight_current(mode="all")
        ```
        <figure markdown>
          ![Image title](../../images/slicehighlightcurrentproxymodel_all.png)
        </figure>


    ### Example

    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[:, :3].highlight_current(mode="all")
    table.show()
    # or
    indexer = (slice(None), slice(None, 3))
    proxy = itemmodels.SliceHighlightCurrentProxyModel(indexer=indexer, mode="all")
    proxy.set_source_model(model)
    table.set_model(proxy)
    proxy.follow_view(table)
    table.show()
    ```

    `highlight_index` accepts indexes of this proxy, of its source model and of
    proxies stacked on top of it (like a view's current index). An invalid index
    clears the highlighting. The value to compare with is taken when the current
    index changes.
    """

    ID = "highlight_current"

    def __init__(
        self,
        role=constants.DISPLAY_ROLE,
        mode: HighlightModeStr = "column",
        highlight_color: datatypes.ColorType = "red",
        **kwargs,
    ):
        self._highlight_mode = mode
        self._current_value = ...  # Sentinel value
        self._data_role = role
        self._current_column = None
        self._current_row = None
        self._highlight_color = colors.get_color(highlight_color).as_qt()
        self._followed_view: weakref.ref[widgets.AbstractItemViewMixin] | None = None
        self._followed_selection: core.QItemSelectionModel | None = None
        super().__init__(**kwargs)

    def _slice_roles(self) -> list[int]:
        return [constants.BACKGROUND_ROLE]

    def _refresh(self):
        # highlighted cells can be anywhere in the slice; a dataChanged range makes
        # views repaint their viewport, so child levels of trees are not walked.
        self._emit_slice_data_changed(recursive=False)

    def set_highlight_color(self, color: datatypes.ColorType):
        """Set color used for highlighting cells."""
        self._highlight_color = colors.get_color(color).as_qt()
        self._refresh()

    def get_highlight_color(self) -> QtGui.QColor:
        """Get color used for higlighting cells."""
        return self._highlight_color

    def set_highlight_mode(self, mode: HighlightModeStr):
        """Set highlight mode."""
        self._highlight_mode = mode
        self._refresh()

    def get_highlight_mode(self) -> HighlightModeStr:
        """Get highlight mode."""
        return self._highlight_mode

    def set_highlight_role(self, role: constants.ItemDataRole):
        """Set the role whose value is compared."""
        self._data_role = role
        self._refresh()

    def get_highlight_role(self) -> constants.ItemDataRole:
        """Get the role whose value is compared."""
        return self._data_role

    def set_highlight_column(self, column: int):
        self._current_column = column
        self._refresh()

    def get_highlight_column(self) -> int | None:
        return self._current_column

    def set_highlight_row(self, row: int):
        self._current_row = row
        self._refresh()

    def get_highlight_row(self) -> int | None:
        return self._current_row

    def set_current_value(self, value):
        self._current_value = value
        self._refresh()

    def _to_own_index(self, index: core.ModelIndex) -> core.ModelIndex:
        """Map an index of a proxy on top of us or of our source to our index."""
        model = index.model()
        # an index of a proxy (chain) on top of this one
        while index.isValid() and model is not self:
            if not isinstance(model, core.QAbstractProxyModel):
                break
            index = model.mapToSource(index)
            model = index.model()
        if not index.isValid() or model is self:
            return index
        if model is self.sourceModel():
            return self.mapFromSource(index)
        return core.ModelIndex()

    def highlight_index(self, index: core.ModelIndex):
        """Highlight cells with the same value as given index (invalid: clear)."""
        index = self._to_own_index(index)
        if index.isValid():
            self._current_value = super().data(index, self._data_role)
            self._current_row = index.row()
            self._current_column = index.column()
        else:
            self._current_value = ...  # Sentinel value
            self._current_row = None
            self._current_column = None
        self._refresh()

    def follow_view(self, view: widgets.AbstractItemViewMixin):
        """Highlight the current index of given view.

        `set_model` gives the view a new selection model (also when another proxy
        gets stacked on top of this one): the proxy then follows the new one.
        It stops following when the view shows a model chain without this proxy.
        Only a weak reference to the view is kept.
        """
        self._unfollow_view()
        self._followed_view = weakref.ref(view)
        view.model_changed.connect(self._on_view_model_changed)
        self._follow_selection(view.selectionModel())

    def _follow_selection(self, selection: core.QItemSelectionModel | None):
        old = self._followed_selection
        if old is not None and not debugging.is_deleted(old):
            with contextlib.suppress(TypeError, RuntimeError):
                old.currentChanged.disconnect(self.highlight_index)
        self._followed_selection = selection
        if selection is not None:
            selection.currentChanged.connect(self.highlight_index)

    def _get_followed_view(self) -> widgets.AbstractItemViewMixin | None:
        if self._followed_view is None:
            return None
        view = self._followed_view()
        return None if view is None or debugging.is_deleted(view) else view

    def _unfollow_view(self):
        if (view := self._get_followed_view()) is not None:
            with contextlib.suppress(TypeError, RuntimeError):
                view.model_changed.disconnect(self._on_view_model_changed)
        self._followed_view = None
        self._follow_selection(None)

    def _on_view_model_changed(self, model: core.QAbstractItemModel | None):
        if (view := self._get_followed_view()) is None:
            self._unfollow_view()
            return
        while model is not None and model is not self:  # walk down the chain
            is_proxy = isinstance(model, core.QAbstractProxyModel)
            model = model.sourceModel() if is_proxy else None
        if model is None:  # not shown by the view anymore
            self._unfollow_view()
            return
        selection = view.selectionModel()
        self._follow_selection(selection)
        self.highlight_index(
            core.ModelIndex() if selection is None else selection.currentIndex()
        )

    def _is_highlighted(self, index: core.ModelIndex) -> bool:
        match self._highlight_mode:
            case "column" if index.column() != self._current_column:
                return False
            case "row" if index.row() != self._current_row:
                return False
            case "column" | "row" | "all":
                pass
            case _:
                return False
        if self._current_value is ... or not self.indexer_contains(index):
            return False
        try:
            return bool(super().data(index, self._data_role) == self._current_value)
        except Exception:  # noqa: BLE001
            # comparing exotic values (arrays) can raise, fatal in data() on PyQt6.
            return False

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role == constants.BACKGROUND_ROLE and self._is_highlighted(index):
            return self._highlight_color
        return super().data(index, role)

    highlightMode = core.Property(  # noqa: N815
        str,
        get_highlight_mode,
        set_highlight_mode,
        doc="Highlight mode",
    )
    highlightColor = core.Property(  # noqa: N815
        QtGui.QColor,
        get_highlight_color,
        set_highlight_color,
        doc="Color to use for highlighting",
    )
    highlightRole = core.Property(  # noqa: N815
        constants.ItemDataRole,
        get_highlight_role,
        set_highlight_role,
        doc="ItemRole to use for highlighting",
    )

    # int properties can not hold None: -1 means "no highlighted column / row".
    def _get_highlight_column_property(self) -> int:
        return -1 if self._current_column is None else self._current_column

    def _get_highlight_row_property(self) -> int:
        return -1 if self._current_row is None else self._current_row

    highlight_column = core.Property(
        int,
        _get_highlight_column_property,
        set_highlight_column,
        doc="Currently highlighted column (-1: none)",
    )
    highlight_row = core.Property(
        int,
        _get_highlight_row_property,
        set_highlight_row,
        doc="Currently highlighted row (-1: none)",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app(style="Windows")
    dct = dict(
        a=["a", "b", "a", "b"],
        b=["a", "b", "a", "b"],
        c=["a", "b", "a", "b"],
        d=["b", "a", "b", "a"],
        e=["a", "b", "a", "a"],
    )
    model = gui.StandardItemModel.from_dict(dct)
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[:, ::2].highlight_current(mode="column")
    table.resize(500, 200)
    table.set_title("Example")
    table.set_icon("mdi.cursor-default-click-outline")
    table.show()
    table.h_header.resize_sections("stretch")
    with app.debug_mode():
        app.exec()
