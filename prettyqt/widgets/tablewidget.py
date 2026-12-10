from typing import TYPE_CHECKING

from prettyqt import constants, core, widgets


if TYPE_CHECKING:
    from prettyqt.qt import QtWidgets

    _TableWidgetBase = QtWidgets.QTableWidget
else:
    _TableWidgetBase = object


class TableWidgetMixin(widgets.TableViewMixin, _TableWidgetBase):
    def __getitem__(self, index: tuple[int, int]) -> widgets.QTableWidgetItem:
        item = self.item(*index)
        if item is None:
            raise KeyError(index)
        return item

    def __setitem__(self, index: tuple[int, int], value: widgets.QTableWidgetItem):
        self.setItem(index[0], index[1], value)

    def __delitem__(self, index: tuple[int, int]):
        self.takeItem(*index)

    def sort(self, column: int = 0, reverse: bool = False):
        order = constants.DESCENDING if reverse else constants.ASCENDING
        self.sortItems(column, order)

    # A model index goes to QAbstractItemView: QTableWidget's own overloads take an
    # item, and a cell without item (the usual empty cell) has none.
    def openPersistentEditor(self, index: core.QModelIndex | widgets.QTableWidgetItem):
        if isinstance(index, core.QModelIndex):
            widgets.QAbstractItemView.openPersistentEditor(self, index)
        else:
            super().openPersistentEditor(index)

    def closePersistentEditor(self, index: core.QModelIndex | widgets.QTableWidgetItem):
        if isinstance(index, core.QModelIndex):
            widgets.QAbstractItemView.closePersistentEditor(self, index)
        else:
            super().closePersistentEditor(index)

    def isPersistentEditorOpen(
        self, index: core.QModelIndex | widgets.QTableWidgetItem
    ) -> bool:
        if isinstance(index, core.QModelIndex):
            return widgets.QAbstractItemView.isPersistentEditorOpen(self, index)
        return super().isPersistentEditorOpen(index)

    def scroll_to_item(
        self,
        item: widgets.QTableWidgetItem,
        scroll_hint: widgets.abstractitemview.ScrollHintStr
        | widgets.QAbstractItemView.ScrollHint = "ensure_visible",
    ):
        hint = widgets.abstractitemview.SCROLL_HINT.get_enum_value(scroll_hint)
        self.scrollToItem(item, hint)


class TableWidget(TableWidgetMixin, widgets.QTableWidget):
    pass


if __name__ == "__main__":
    app = widgets.app()
    widget = TableWidget()
    widget.setHorizontalHeaderLabels(["testus"])
    widget.setColumnCount(1)
    widget.insertRow(0)
    widget[0, 0] = widgets.TableWidgetItem("test")
    widget.show()
    app.exec()
