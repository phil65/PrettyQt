import logging
from typing import TYPE_CHECKING, Any, cast

from prettyqt import constants, core, custom_widgets, widgets


if TYPE_CHECKING:
    from collections.abc import Callable

    from prettyqt.itemmodels.proxies.multicolumnfilterproxymodel import (
        MultiColumnFilterProxyModel,
    )


logger = logging.getLogger(__name__)

BOOL_ITEMS = {
    None: "Show all",
    constants.CheckState.Checked: "Show True",
    constants.CheckState.Unchecked: "Show False",
}


def _check_state_matcher(wanted: constants.CheckState) -> Callable[[Any], bool]:
    """Filter callable comparing bools, ints or CheckState enums with `wanted`."""
    wanted_value = wanted.value

    def matches(data: Any) -> bool:
        if isinstance(data, bool):
            data = (
                constants.CheckState.Checked if data else constants.CheckState.Unchecked
            )
        return getattr(data, "value", data) == wanted_value

    return matches


def _tolerant(fn: Callable[[Any], bool] | None) -> Callable[[Any], bool] | None:
    """Wrap a filter callable: values it cannot compare (None, text) don't match.

    The proxy calls it in filterAcceptsRow, where an exception is fatal on PyQt6.
    """
    if fn is None:
        return None

    def matches(data: Any) -> bool:
        try:
            return bool(fn(data))
        except TypeError, ValueError:
            return False

    return matches


class FilterHeader(widgets.HeaderView):
    """A HeaderView subclass which includes widgets with filter possibilities.

    When setting the header view on an ItemView, a proxy model will be created which is
    linked to the filter widgets.
    The correct filter widget is automatically inferred from the content of the columns.

    So basically everything that needs to be done is the following:

    ```py
    model = MyModel()
    widget = widgets.TableView()
    widget.set_model(model)
    widget.h_header = custom_widgets.FilterHeader()  # same as setHorizontalHeader()
    ```

    and you will get filter capabilities for your table.

    !!! note
        Since the FilterHeader will infer the column content type based on the first few
        rows, it will only work correctly for tables with homogenous data.

    <figure markdown>
      ![Image title](../../images/filterheader.png)
      <figcaption>FilterHeader widget</figcaption>
    </figure>

    """

    def __init__(self, parent: widgets.TableView | widgets.TreeView):
        self._editors_visible = False
        self._editors = []
        # editors made while the model had no rows (no column types to guess yet)
        self._untyped = False
        from prettyqt import itemmodels

        # lives as long as the view: set_model re-wraps each new model in it
        self._proxy: MultiColumnFilterProxyModel = itemmodels.MultiColumnFilterProxyModel(
            parent=parent, recursive_filtering_enabled=True
        )
        self._padding = 6
        super().__init__(constants.HORIZONTAL, parent)
        self.setStretchLastSection(True)
        # self.setResizeMode(QHeaderView.Stretch)
        self.setDefaultAlignment(constants.ALIGN_CENTER_LEFT)
        # self.setSortIndicatorShown(False)
        # the header lays out its sections lazily: positions read in the slots of
        # sectionResized / sectionMoved (also emitted by hiding) are still the old
        # ones, so position the editors once more right after.
        self._position_timer = core.Timer(self, single_shot=True, interval=0)
        self._position_timer.timeout.connect(self._adjust_positions)
        self.sectionResized.connect(self._schedule_positions)
        self.sectionMoved.connect(self._schedule_positions)
        self.sectionCountChanged.connect(self._on_section_count_changed)
        # once rows arrive, the editors of an empty model get their types
        self._retype_timer = core.Timer(self, single_shot=True, interval=0)
        self._retype_timer.timeout.connect(self._retype)
        self._proxy.rowsInserted.connect(self._on_rows_changed)
        self._proxy.modelReset.connect(self._on_rows_changed)
        parent.h_scrollbar.valueChanged.connect(self._adjust_positions)
        parent.add_model_wrapper(self, self._wrap_model)
        parent.set_model(parent.model())  # put the filter proxy on top
        parent.model_changed.connect(self._on_model_changed)
        self._update_filter_boxes()
        self.updateGeometries()

    @classmethod
    def setup_example(cls):
        w = widgets.TableView()
        return cls(parent=w)

    def are_editors_visible(self) -> bool:
        return self._editors_visible

    def set_editors_visible(self, visible: bool):
        self._editors_visible = visible
        self.updateGeometries()
        # the view reads our sizeHint in its updateGeometries
        self.geometriesChanged.emit()

    def _is_filtering(self, model: core.QAbstractItemModel | None) -> bool:
        """Whether our filter proxy is part of the given model's proxy chain."""
        while model is not None:
            if model is self._proxy:
                return True
            if not isinstance(model, core.QAbstractProxyModel):
                return False
            model = model.sourceModel()
        return False

    def _wrap_model(
        self, model: core.QAbstractItemModel | None
    ) -> core.QAbstractItemModel | None:
        """Put the filter proxy on top of a model the view gets (set_model hook)."""
        if model is None:
            self._proxy.setSourceModel(None)  # ty: ignore[invalid-argument-type]
            return None
        if self._is_filtering(model):
            return model
        if self._proxy.sourceModel() is not model:
            self._proxy.setSourceModel(model)
        return self._proxy

    def _on_model_changed(self, model: core.QAbstractItemModel | None):
        self._update_filter_boxes()

    def _schedule_positions(self, *_):
        self._adjust_positions()
        self._position_timer.start()

    def _on_section_count_changed(self, old: int, new: int):
        if new != len(self._editors):
            self._update_filter_boxes()

    def _on_rows_changed(self, *_):
        if self._untyped:
            self._retype_timer.start()  # not while the proxy emits

    def _retype(self):
        if self._untyped:
            self._update_filter_boxes()

    def _update_filter_boxes(self):
        # TODO: deal with column changes by connecting to Model signals.
        # That way we wouldnt have to update all editors on change.
        while self._editors:
            editor = self._editors.pop()
            editor.hide()
            editor.deleteLater()
        self.create_editors()
        self.updateGeometries()

    def create_editors(self):
        # using parent model here bc we cant guarantee that we are already set to view.
        parent = self.parent()
        self._untyped = False
        if not isinstance(parent, widgets.QAbstractItemView):
            return
        self._proxy.clear_filters()
        raw_model = parent.model()
        if raw_model is None:
            return
        model = cast("core.AbstractItemModel", raw_model)
        self._untyped = model.rowCount() == 0
        for i in range(model.columnCount()):
            column = self._filter_column(model, i)
            typ = model.get_column_type(i)
            if typ is bool:
                # bools shown as text compare in the display role, else check states
                role = (
                    constants.DISPLAY_ROLE
                    if isinstance(model.index(0, i).data(), bool)
                    else constants.CHECKSTATE_ROLE
                )

                def set_filter(val, i=column, role=role):
                    value = None if val is None else _check_state_matcher(val)
                    self._proxy.set_filter_value(i, value, role)  # ty: ignore[invalid-argument-type]

                name = f"filter_combo_{i}"
                widget = widgets.ComboBox(margin=0, object_name=name, parent=self)
                widget.add_items(BOOL_ITEMS)
                widget.value_changed.connect(set_filter)
            elif typ in [int, float]:

                def set_filter(val, i=column):
                    self._proxy.set_filter_value(i, _tolerant(val))  # ty: ignore[invalid-argument-type]

                name = f"filter_numwidget_{i}"
                widget = custom_widgets.NumFilterWidget(
                    margin=0, object_name=name, parent=self
                )
                widget.filter_changed.connect(set_filter)
                title = model.headerData(i, constants.HORIZONTAL, constants.DISPLAY_ROLE)
                widget.lineedit.setPlaceholderText(f"Filter {title}...")
            elif typ is str:

                def set_filter(val, i=column):
                    self._proxy.set_filter_value(i, val)

                name = f"filter_lineedit_{i}"
                widget = widgets.LineEdit(margin=0, object_name=name, parent=self)
                widget.value_changed.connect(set_filter)
                title = model.headerData(i, constants.HORIZONTAL, constants.DISPLAY_ROLE)
                widget.setPlaceholderText(f"Filter {title}...")
            else:
                widget = widgets.Widget(parent=self)
            widget.setVisible(False)  # shown by _adjust_positions
            self._editors.append(widget)

    def _filter_column(self, model: core.QAbstractItemModel, column: int) -> int:
        """Map a column of the view's model to the filter proxy's column.

        Proxies above the filter proxy (a column slice, ...) can move columns; the
        first row tells where a column comes from. Without rows: the same number.
        """
        index = model.index(0, column)
        while model is not self._proxy and index.isValid():
            if not isinstance(model, core.QAbstractProxyModel):
                return column
            index = model.mapToSource(index)
            model = model.sourceModel()
        return index.column() if index.isValid() else column

    def _editor_height(self) -> int:
        if not self._editors_visible or not self._editors:
            return 0
        return self._editors[0].sizeHint().height()

    def sizeHint(self) -> core.QSize:
        size = super().sizeHint()
        if height := self._editor_height():
            size.setHeight(size.height() + height + self._padding)
        return size

    def updateGeometries(self):
        if height := self._editor_height():
            self.setViewportMargins(0, 0, 0, height + self._padding)
        else:
            self.setViewportMargins(0, 0, 0, 0)
        super().updateGeometries()
        self._adjust_positions()

    def _adjust_positions(self):
        # the editors sit in the bottom margin, below the sections
        top = self.viewport().geometry().bottom() + 1 + self._padding // 2
        for index, editor in enumerate(self._editors):
            visible = self._editors_visible and not self.isSectionHidden(index)
            editor.setVisible(visible)
            if not visible:
                continue
            height = editor.sizeHint().height()
            compensate_y = 0
            compensate_x = 0
            match editor:
                case widgets.QComboBox():
                    compensate_y = +2
                case widgets.QPushButton():
                    compensate_y = -1
                case widgets.QCheckBox():
                    compensate_y = 4
                    compensate_x = 4
                case widgets.QWidget():
                    compensate_y = -1
            editor.move(
                self.sectionViewportPosition(index) + 1 + compensate_x,
                top + compensate_y,
            )
            editor.resize(self.sectionSize(index), height)

    def set_filter_case_sensitive(self, value: bool):
        self._proxy.set_filter_case_sensitive(value)

    def clear_filters(self):
        """Reset all filter editors and remove all filters."""
        for editor in self._editors:
            match editor:
                case widgets.QComboBox():
                    editor.setCurrentIndex(0)
                case widgets.QLineEdit():
                    editor.clear()
                case custom_widgets.NumFilterWidget():
                    editor.lineedit.clear()
        self._proxy.clear_filters()

    editors_visible = core.Property(
        bool,
        are_editors_visible,
        set_editors_visible,
        doc="Whether the filter widgets are visible",
    )


if __name__ == "__main__":
    from prettyqt import itemmodels

    app = widgets.app()
    with app.debug_mode():
        view = widgets.TableView()

        model = itemmodels.QObjectPropertiesModel(view, parent=view)
        # model = model.proxifier[:, 0:3]
        view.set_selection_behavior("rows")
        view.setEditTriggers(view.EditTrigger.AllEditTriggers)
        view.set_delegate("editor", column=1)

        view.setModel(model)
        view.resize(640, 480)
        view.set_selection_behavior("rows")
        view.adapt_sizes()
        header = FilterHeader(parent=view)
        view.setHorizontalHeader(header)
        # view.h_header._update_filter_boxes()
        header.set_editors_visible(True)
        view.show()
        with app.debug_mode():
            app.exec()
            print(header._proxy._filters)
