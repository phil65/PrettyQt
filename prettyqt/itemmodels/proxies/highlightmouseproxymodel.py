import logging
from typing import TYPE_CHECKING, Literal

from prettyqt import constants, core
from prettyqt.qt import QtGui
from prettyqt.utils import colors


if TYPE_CHECKING:
    from prettyqt import widgets
    from prettyqt.utils import datatypes


HighlightModeStr = Literal["column", "row", "both", "single"]

logger = logging.getLogger(__name__)


class HighlightMouseProxyModel(core.IdentityProxyModel):
    """Proxy model which highlights all cells with same row / column as mouse position.

    The proxy can work in four different modes.

    * column: The column the mouse is currently hovering over is highlighted.
    * row: The row the mouse is currently hovering over is highlighted.
    * both: Combination of column and row mode.
    * single: only the hovered cell is highlighted.
    """

    ID = "highlight_mouse"
    ICON = "mdi.cursor-default-click-outline"

    def __init__(
        self,
        parent: widgets.QAbstractItemView,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
        mode: HighlightModeStr = "both",
        highlight_color: datatypes.ColorType = "red",
        **kwargs,
    ):
        self._highlight_mode = mode
        self._current_value = ...  # Sentinel value
        self._data_role = role
        # the hovered cell of this model, kept with its row on inserts / sorting
        self._hovered = core.QPersistentModelIndex()
        self._highlight_color = colors.get_color(highlight_color).as_qt()
        super().__init__(parent, **kwargs)
        # TODO: this should be done in proxifier I think,
        # ItemModel shouldnt know about widget.
        parent.setMouseTracking(True)
        parent.entered.connect(self.cell_entered)
        # the view emits viewportEntered when the mouse moves over an empty area
        parent.viewportEntered.connect(self._clear_hovered)
        # the viewport gets Leave also when the mouse moves on to a header
        parent.viewport().installEventFilter(self)

    def eventFilter(self, source, event):
        if event.type() == core.Event.Type.Leave:
            self._clear_hovered()
        return False

    def _map_from_view(self, index: core.ModelIndex) -> core.ModelIndex:
        """Map an index of the view's model (maybe a proxy on top of this one)."""
        model = index.model()
        while index.isValid() and model is not self:
            if not isinstance(model, core.QAbstractProxyModel):
                return core.ModelIndex()  # this proxy is no longer in the view's chain
            index = model.mapToSource(index)
            model = model.sourceModel()
        return index

    def cell_entered(self, index: core.ModelIndex):
        self._set_hovered(self._map_from_view(index))

    def _clear_hovered(self):
        self._set_hovered(core.ModelIndex())

    def _set_hovered(self, index: core.ModelIndex):
        old = self._hovered
        new = core.QPersistentModelIndex(index)
        if new == old:
            return
        self._hovered = new
        self._emit_highlight_changed(old)
        self._emit_highlight_changed(self._hovered)

    def _emit_highlight_changed(
        self,
        hovered: core.QPersistentModelIndex,
        mode: HighlightModeStr | None = None,
    ):
        """Emit dataChanged (background role) for the cells highlighted for hovered."""
        if not hovered.isValid():
            return
        row, column, parent = hovered.row(), hovered.column(), hovered.parent()
        roles = [constants.BACKGROUND_ROLE]
        match mode or self._highlight_mode:
            case "single":
                index = self.index(row, column, parent)
                self.dataChanged.emit(index, index, roles)
                return
            case "row" | "both" as mode:
                last_column = self.columnCount(parent) - 1
                self.dataChanged.emit(
                    self.index(row, 0, parent),
                    self.index(row, last_column, parent),
                    roles,
                )
                if mode == "row":
                    return
        # the column: views repaint more than one cell at once anyway, so the
        # top-level range is enough for the children of a tree, too
        if (last_row := self.rowCount() - 1) >= 0 and column < self.columnCount():
            self.dataChanged.emit(
                self.index(0, column), self.index(last_row, column), roles
            )

    def set_highlight_color(self, color: datatypes.ColorType):
        """Set color used for highlighting cells."""
        self._highlight_color = colors.get_color(color).as_qt()
        self._emit_highlight_changed(self._hovered)

    def get_highlight_color(self) -> QtGui.QColor:
        """Get color used for higlighting cells."""
        return self._highlight_color

    def set_highlight_mode(self, mode: HighlightModeStr):
        """Set highlight mode."""
        old_mode = self._highlight_mode
        self._highlight_mode = mode
        self._emit_highlight_changed(self._hovered, old_mode)
        self._emit_highlight_changed(self._hovered)

    def get_highlight_mode(self) -> HighlightModeStr:
        """Get highlight mode."""
        return self._highlight_mode

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role != constants.BACKGROUND_ROLE or not (hovered := self._hovered).isValid():
            return super().data(index, role)
        is_in_column = index.column() == hovered.column()
        is_in_row = index.row() == hovered.row() and index.parent() == hovered.parent()
        match self._highlight_mode:
            case "column" if is_in_column:
                return self._highlight_color
            case "row" if is_in_row:
                return self._highlight_color
            case "both" if is_in_row or is_in_column:
                return self._highlight_color
            case "single" if is_in_row and is_in_column:
                return self._highlight_color
            case _:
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


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app()
    table = debugging.example_table()
    table.proxifier.get_proxy("highlight_mouse")
    table.show()
    with app.debug_mode():
        app.exec()
