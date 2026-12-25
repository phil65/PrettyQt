from collections.abc import Callable, Sequence
import functools
import logging
import sys
from typing import TYPE_CHECKING, Any, Literal, overload

from prettyqt import constants, core, qt, widgets
from prettyqt.utils import bidict, classhelpers, datatypes, listdelegators


if TYPE_CHECKING:
    from collections.abc import Generator


DelegateStr = Literal[
    "widget",
    "editor",
    "html",
    "markdown",
    "button",
    "no_focus",
    "render_link",
    "star",
    "radio",
    "progress_bar",
]

logger = logging.getLogger(__name__)

type ModelWrapper = Callable[
    [core.QAbstractItemModel | None], core.QAbstractItemModel | None
]


def _data_changed_receivers(model: core.QAbstractItemModel) -> int:
    """Number of connections to the model's dataChanged signal.

    Views and proxies connect to it, selection models don't. Unknown (a model
    made in C++ on PyQt6): a large number, so the model counts as in use.
    """
    try:
        if qt.API == "pyside6":
            signal = core.SIGNAL("dataChanged(QModelIndex,QModelIndex,QList<int>)")
            return model.receivers(signal)
        # PyQt6 takes the signal, the PySide6 stub only a signature string
        return model.receivers(model.dataChanged)  # ty: ignore[invalid-argument-type]
    except RuntimeError, TypeError:
        return sys.maxsize


EditTriggerStr = Literal[
    "none",
    "current_changed",
    "double_clicked",
    "selected_clicked",
    "edit_key_pressed",
    "any_key_pressed",
    "all",
]

EDIT_TRIGGERS: bidict[EditTriggerStr, widgets.QAbstractItemView.EditTrigger] = bidict(
    none=widgets.QAbstractItemView.EditTrigger.NoEditTriggers,
    current_changed=widgets.QAbstractItemView.EditTrigger.CurrentChanged,
    double_clicked=widgets.QAbstractItemView.EditTrigger.DoubleClicked,
    selected_clicked=widgets.QAbstractItemView.EditTrigger.SelectedClicked,
    edit_key_pressed=widgets.QAbstractItemView.EditTrigger.EditKeyPressed,
    any_key_pressed=widgets.QAbstractItemView.EditTrigger.AnyKeyPressed,
    all=widgets.QAbstractItemView.EditTrigger.AllEditTriggers,
)

SelectionBehaviourStr = Literal["rows", "columns", "items"]

SELECTION_BEHAVIOR: bidict[
    SelectionBehaviourStr, widgets.QAbstractItemView.SelectionBehavior
] = bidict(
    rows=widgets.QAbstractItemView.SelectionBehavior.SelectRows,
    columns=widgets.QAbstractItemView.SelectionBehavior.SelectColumns,
    items=widgets.QAbstractItemView.SelectionBehavior.SelectItems,
)

SelectionModeStr = Literal["single", "extended", "multi", "contiguous", "none"]

SELECTION_MODE: bidict[SelectionModeStr, widgets.QAbstractItemView.SelectionMode] = (
    bidict(
        single=widgets.QAbstractItemView.SelectionMode.SingleSelection,
        extended=widgets.QAbstractItemView.SelectionMode.ExtendedSelection,
        multi=widgets.QAbstractItemView.SelectionMode.MultiSelection,
        contiguous=widgets.QAbstractItemView.SelectionMode.ContiguousSelection,
        none=widgets.QAbstractItemView.SelectionMode.NoSelection,
    )
)

ScrollModeStr = Literal["item", "pixel"]

SCROLL_MODE: bidict[ScrollModeStr, widgets.QAbstractItemView.ScrollMode] = bidict(
    item=widgets.QAbstractItemView.ScrollMode.ScrollPerItem,
    pixel=widgets.QAbstractItemView.ScrollMode.ScrollPerPixel,
)


ScrollHintStr = Literal[
    "ensure_visible", "position_at_top", "position_at_bottom", "position_at_center"
]

SCROLL_HINT: bidict[ScrollHintStr, widgets.QAbstractItemView.ScrollHint] = bidict(
    ensure_visible=widgets.QAbstractItemView.ScrollHint.EnsureVisible,
    position_at_top=widgets.QAbstractItemView.ScrollHint.PositionAtTop,
    position_at_bottom=widgets.QAbstractItemView.ScrollHint.PositionAtBottom,
    position_at_center=widgets.QAbstractItemView.ScrollHint.PositionAtCenter,
)

DragDropModeStr = Literal["none", "drag", "drop", "drag_drop", "internal_move"]

DRAG_DROP_MODE: bidict[DragDropModeStr, widgets.QAbstractItemView.DragDropMode] = bidict(
    none=widgets.QAbstractItemView.DragDropMode.NoDragDrop,
    drag=widgets.QAbstractItemView.DragDropMode.DragOnly,
    drop=widgets.QAbstractItemView.DragDropMode.DropOnly,
    drag_drop=widgets.QAbstractItemView.DragDropMode.DragDrop,
    internal_move=widgets.QAbstractItemView.DragDropMode.InternalMove,
)


DropIndicatorPositionStr = Literal["on_item", "above_item", "below_item", "on_viewport"]

DROP_INDICATOR_POSITION: bidict[
    DropIndicatorPositionStr, widgets.QAbstractItemView.DropIndicatorPosition
] = bidict(
    on_item=widgets.QAbstractItemView.DropIndicatorPosition.OnItem,
    above_item=widgets.QAbstractItemView.DropIndicatorPosition.AboveItem,
    below_item=widgets.QAbstractItemView.DropIndicatorPosition.BelowItem,
    on_viewport=widgets.QAbstractItemView.DropIndicatorPosition.OnViewport,
)


StateStr = Literal[
    "none",
    "dragging",
    "drag_selecting",
    "editing",
    "expanding",
    "collapsing",
    "animating",
]

STATE: bidict[StateStr, widgets.QAbstractItemView.State] = bidict(
    none=widgets.QAbstractItemView.State.NoState,
    dragging=widgets.QAbstractItemView.State.DraggingState,
    drag_selecting=widgets.QAbstractItemView.State.DragSelectingState,
    editing=widgets.QAbstractItemView.State.EditingState,
    expanding=widgets.QAbstractItemView.State.ExpandingState,
    collapsing=widgets.QAbstractItemView.State.CollapsingState,
    animating=widgets.QAbstractItemView.State.AnimatingState,
)


if TYPE_CHECKING:
    from prettyqt.qt import QtWidgets

    _AbstractItemViewBase = QtWidgets.QAbstractItemView
else:
    _AbstractItemViewBase = object


class AbstractItemViewMixin(widgets.AbstractScrollAreaMixin, _AbstractItemViewBase):
    model_changed = core.Signal(core.QAbstractItemModel)

    def __init__(
        self,
        *args,
        horizontal_scroll_mode="pixel",
        vertical_scroll_mode="pixel",
        **kwargs,
    ):
        # models / proxies prettyqt made or adopted for this view: id -> (object,
        # its dataChanged receiver count before anything used it)
        self._own_models: dict[int, tuple[core.QAbstractItemModel, int]] = {}
        # (owner, wrapper) pairs: set_model passes a new model through each wrapper
        self._model_wrappers: list[tuple[core.QObject, ModelWrapper]] = []
        super().__init__(
            *args,
            horizontal_scroll_mode=horizontal_scroll_mode,
            vertical_scroll_mode=vertical_scroll_mode,
            **kwargs,
        )
        from prettyqt.utils import proxifier

        self.proxifier = proxifier.Proxifier(self)

    def __len__(self) -> int:
        return model.rowCount() if (model := self.model()) is not None else 0

    def _get_map(self):
        maps = super()._get_map()
        maps |= {
            "dragDropMode": DRAG_DROP_MODE,
            "horizontalScrollMode": SCROLL_MODE,
            "verticalScrollMode": SCROLL_MODE,
            "selectionMode": SELECTION_MODE,
            "selectionBehavior": SELECTION_BEHAVIOR,
            "defaultDropAction": constants.DROP_ACTION,
            "textElideMode": constants.TEXT_ELIDE_MODE,
            "editTriggers": EDIT_TRIGGERS,
        }
        return maps

    def selectAll(self):
        """Override, we dont want to selectAll for too many items bc of performance."""
        model = self.model()
        if model is None:
            return
        root = self.rootIndex()
        rows = model.rowCount(root)
        if isinstance(self, widgets.QListView):
            cols = 1
        elif isinstance(self, widgets.QTreeView):
            header = self.header()
            cols = header.count() if header is not None else 1
        elif isinstance(self, widgets.QTableView):
            header = self.horizontalHeader()
            cols = header.count() if header is not None else 1
        elif isinstance(model, core.QAbstractListModel):
            cols = 1
        else:
            cols = model.columnCount(root)
        if rows * cols > 1_000_000:  # noqa: PLR2004
            logger.warning("Too many cells to select.")
            return
        super().selectAll()

    def set_model(self, model: core.QAbstractItemModel | None):
        """Set the model of this View.

        A model without a parent gets the view as parent (PySide6 needs one for
        proxying); a model owned by someone else keeps its owner. The view gets a
        new `core.ItemSelectionModel`. The previous selection models are deleted
        if the view owns them (Qt creates one per `setModel`); selection models
        owned by someone else (e.g. shared with another view) are left alone.

        Model wrappers (e.g. a `FilterHeader`'s filter proxy) put themselves on top
        of the given model first; `model_changed` fires once, with the model the
        view finally shows.

        The previous model chain is released: what prettyqt made for the view
        (proxies from `view.proxifier`, the model of `set_model_for`) and a model
        the view adopted as an orphan get deleted (deleteLater), unless the new
        chain or something else (another view, a proxy) still uses them. Models
        with another owner and models passed in with a parent (also the view) are
        never deleted. To reuse an orphan model after a swap, give it a parent.
        """
        old_model = self.model()
        old_chain = self._model_chain(old_model)
        if model is not None and model.parent() is None:
            if all(m is not model for m in old_chain):  # not yet used by this view
                self._own_model(model)  # before the view or a wrapper connects to it
            model.setParent(self)
        model = self._wrap_model(model)
        if old_model is None and model is None:
            return None
        old_sel_model = self.selectionModel()
        self.setModel(model)
        qt_sel_model = self.selectionModel()  # the one setModel() created
        if model is not None:
            self.setSelectionModel(core.ItemSelectionModel(model, self))
        current = self.selectionModel()
        if qt_sel_model is old_sel_model:  # setModel() was a no-op (same model)
            qt_sel_model = None
        for sel_model in (old_sel_model, qt_sel_model):
            if (
                sel_model is not None
                and sel_model is not current
                and sel_model.parent() is self
            ):
                sel_model.deleteLater()
        self._release_models(old_chain)
        self.model_changed.emit(model)
        return model

    @staticmethod
    def _model_chain(
        model: core.QAbstractItemModel | None,
    ) -> list[core.QAbstractItemModel]:
        """The model and its source models, top-down."""
        chain = []
        while model is not None:
            chain.append(model)
            if not isinstance(model, core.QAbstractProxyModel):
                break
            model = model.sourceModel()
        return chain

    def _own_model(self, model: core.QAbstractItemModel):
        """Mark a model / proxy as made or adopted by prettyqt for this view.

        set_model releases it once a later swap leaves it unused. Call this before
        anything (the view, a proxy) uses the model.
        """
        self._own_models[id(model)] = (model, _data_changed_receivers(model))

    def _release_models(self, old_chain: list[core.QAbstractItemModel]):
        """Delete what prettyqt made or adopted in the old chain and nobody uses.

        Walks the old chain top-down. A model stays if it is part of the new
        chain, if prettyqt didn't make / adopt it for this view, if it has another
        parent now, or if something still uses it: more dataChanged receivers than
        before it was used (another view, a proxy, also a proxy kept above it).
        """
        from prettyqt import debugging

        self._own_models = {
            k: v for k, v in self._own_models.items() if not debugging.is_deleted(v[0])
        }
        new_chain = {id(m) for m in self._model_chain(self.model())}
        for model in old_chain:
            entry = self._own_models.get(id(model))
            if (
                id(model) in new_chain
                or entry is None
                or model.parent() is not self
                or _data_changed_receivers(model) > entry[1]
            ):
                continue
            del self._own_models[id(model)]
            model.deleteLater()
            if isinstance(model, core.QAbstractProxyModel):
                try:  # stop using the source, so its receivers tell if it's in use
                    model.setSourceModel(None)  # ty: ignore[invalid-argument-type]  # stub lacks None
                except Exception:
                    logger.exception("Could not detach %r from its source", model)
                    return

    def add_model_wrapper(self, owner: core.QObject, wrapper: ModelWrapper):
        """Let `wrapper` put a proxy on top of every model set via set_model.

        The wrapper gets the model (or None) and returns the model to show. It
        is dropped when `owner` is deleted. Used by `FilterHeader`.
        """
        self._model_wrappers.append((owner, wrapper))

    def _wrap_model(
        self, model: core.QAbstractItemModel | None
    ) -> core.QAbstractItemModel | None:
        from prettyqt import debugging

        self._model_wrappers = [
            (owner, fn)
            for owner, fn in self._model_wrappers
            if not debugging.is_deleted(owner)
        ]
        for _owner, wrapper in self._model_wrappers:
            model = wrapper(model)
        return model

    def set_model_for(self, data: Any):
        """Set model for given data type.

        Pass any data structure and an appropriate model will be chosen automatically.

        Args:
            data: data to choose model for.
        """
        # we import to collect the models
        from prettyqt import itemmodels  # noqa: F401

        for kls in classhelpers.get_subclasses(core.QAbstractItemModel):
            if (
                "supports" in kls.__dict__
                and callable(supports := getattr(kls, "supports", None))
                and supports(data)
                and kls.__name__ != "PythonObjectTreeModel"
            ):
                logger.debug("found model for data structure %r", data)
                break
        else:
            msg = "No suiting model found."
            raise TypeError(msg)
        model = kls(data, parent=self)
        self._own_model(model)
        self.set_model(model)

    @overload
    def get_model(self, skip_proxies: bool = False) -> core.QAbstractItemModel: ...

    @overload
    def get_model[M: core.QAbstractItemModel](
        self, skip_proxies: bool = False, *, model_type: type[M]
    ) -> M: ...

    def get_model(
        self,
        skip_proxies: bool = False,
        *,
        model_type: type[core.QAbstractItemModel] | None = None,
    ) -> core.QAbstractItemModel:
        """Get current model of the ItemView.

        Arguments:
            skip_proxies: Whether to get current model or the non-proxy sourceModel.
            model_type: The class the model must have: the return value is typed
                as it, a model of another class (or no model) raises TypeError.
        """
        model = self.model()
        if skip_proxies:
            while isinstance(model, core.QAbstractProxyModel):
                model = model.sourceModel()
        if model_type is not None and not isinstance(model, model_type):
            msg = f"Expected a {model_type.__name__} model, got {type(model).__name__}"
            raise TypeError(msg)
        return model

    def get_models(
        self, proxies_only: bool = False
    ) -> listdelegators.ListDelegator[core.QAbstractProxyModel]:
        """Get a list of all (proxy) models connected to this view.

        Arguments:
            proxies_only: whether the non-proxy sourceModel should be included.
        """
        model = self.model()
        models = []
        while isinstance(model, core.QAbstractProxyModel):
            models.append(model)
            model = model.sourceModel()
        if (not proxies_only) and model is not None:
            models.append(model)
        return listdelegators.ListDelegator(models)

    def set_current_index(
        self,
        index: core.QModelIndex | tuple | None,
        operation: Literal["select", "deselect", "toggle"] = "select",
        *,
        clear: bool = True,
        current: bool = False,
        expand: Literal["rows", "columns"] | None = None,
    ):
        """Set current index.

        Arguments:
            index: Index to set.
            operation: Whether to select, deselect or toggle the current state.
            clear: Clear Whether to clear previously selected indexes.
            current: Current selection will be updated.
            expand: Whether to expand selection to whole column / row.
        """
        match index:
            case None:
                self.selectionModel().setCurrentIndex(
                    core.ModelIndex(), core.ItemSelectionModel.SelectionFlag.Clear
                )
                return
            case tuple():
                index = self.model().index(*index)
            case core.QModelIndex():
                pass
            case _:
                raise ValueError(index)
        match operation:
            case "select":
                flag = core.ItemSelectionModel.SelectionFlag.Select
            case "deselect":
                flag = core.ItemSelectionModel.SelectionFlag.Deselect
            case "toggle":
                flag = core.ItemSelectionModel.SelectionFlag.Toggle
            case _:
                raise ValueError(operation)
        if clear:
            flag |= core.ItemSelectionModel.SelectionFlag.Clear
        if current:
            flag |= core.ItemSelectionModel.SelectionFlag.Current
        match expand:
            case "rows":
                flag |= core.ItemSelectionModel.SelectionFlag.Rows
            case "columns":
                flag |= core.ItemSelectionModel.SelectionFlag.Columns
            case None:
                pass
            case _:
                raise ValueError(expand)
        self.selectionModel().setCurrentIndex(index, flag)

    def select_index(
        self,
        index: core.QModelIndex | tuple | None,
        operation: Literal["select", "deselect", "toggle"] = "select",
        *,
        clear: bool = True,
        current: bool = False,
        expand: Literal["rows", "columns"] | None = None,
    ):
        # index = self.model().index(self._selected_index)
        match index:
            case None:
                self.selectionModel().setCurrentIndex(
                    core.ModelIndex(), core.ItemSelectionModel.SelectionFlag.Clear
                )
                return
            case tuple():
                index = self.model().index(*index)
            case core.QModelIndex():
                pass
            case _:
                raise ValueError(index)
        match operation:
            case "select":
                flag = core.ItemSelectionModel.SelectionFlag.Select
            case "deselect":
                flag = core.ItemSelectionModel.SelectionFlag.Deselect
            case "toggle":
                flag = core.ItemSelectionModel.SelectionFlag.Toggle
            case _:
                raise ValueError(operation)
        if clear:
            flag |= core.ItemSelectionModel.SelectionFlag.Clear
        if current:
            flag |= core.ItemSelectionModel.SelectionFlag.Current
        match expand:
            case "rows":
                flag |= core.ItemSelectionModel.SelectionFlag.Rows
            case "columns":
                flag |= core.ItemSelectionModel.SelectionFlag.Columns
            case None:
                pass
            case _:
                raise ValueError(expand)
        self.selectionModel().select(index, flag)

    # def move_selection(self, row_offset: int = 0, column_offset: int = 0):
    #     """Move selection by an offset."""
    #     for index in self.selectedIndexes():
    #         new_idx = self.model().index(
    #             index.row() + row_offset, index.column() + column_offset, index.parent()
    #         )
    #         if new_idx.isValid():
    #             self.set_current_index(new_idx, current=True, expand="rows")

    def move_row_selection(self, dy: int):
        """Move the selected rows by dy rows (each one under its own parent)."""
        targets = [idx.siblingAtRow(idx.row() + dy) for idx in self.selected_indexes()]
        targets = [idx for idx in targets if idx.isValid()]
        if not targets:
            return
        for i, idx in enumerate(targets):
            self.select_index(idx, expand="rows", clear=i == 0)
        current = targets[-1] if dy > 0 else targets[0]
        self.selectionModel().setCurrentIndex(
            current, core.ItemSelectionModel.SelectionFlag.NoUpdate
        )

    def set_delegate(
        self,
        delegate: widgets.QAbstractItemDelegate | DelegateStr | None,
        *,
        column: int | Sequence | None = None,
        row: int | Sequence | None = None,
        persistent: bool = False,
        **kwargs: Any,
    ):
        """Set a item delegate for the view.

        Arguments:
            delegate: Delegate to set. Can also be the id of the delegate.
            column: Column the delegate should be set for.
            row: Row the column should be set for.
            persistent: If True, open persistent editors for given area.
            kwargs: Keyword args to pass to the Delegate ctor if delegate is set by id.
        """
        match delegate:
            case widgets.QAbstractItemDelegate():
                dlg = delegate
            # case "editor":
            #     delegate = itemdelegates.EditorDelegate(parent=self, **kwargs)
            # case "widget":
            #     delegate = itemdelegates.WidgetDelegate(parent=self, **kwargs)
            # case "html":
            #     delegate = itemdelegates.HtmlItemDelegate(parent=self, **kwargs)
            # case "button":
            #     delegate = itemdelegates.ButtonDelegate(parent=self, **kwargs)
            case str():
                kls = classhelpers.get_class_for_id(widgets.StyledItemDelegate, delegate)
                dlg = kls(parent=self, **kwargs)
            case None:
                dlg = widgets.StyledItemDelegate(parent=self)
            case _:
                raise ValueError(delegate)
        # one delegate instance serves all given columns / rows
        model = self.model() if persistent else None
        match column, row:
            case None, None:
                self.setItemDelegate(dlg)
                if model is not None:
                    for i in range(model.rowCount()):
                        for j in range(model.columnCount()):
                            self.openPersistentEditor(model.index(i, j))
            case int() | Sequence(), None:
                for col in [column] if isinstance(column, int) else column:
                    self.setItemDelegateForColumn(col, dlg)
                    if model is not None:
                        for i in range(model.rowCount()):
                            self.openPersistentEditor(model.index(i, col))
            case None, int() | Sequence():
                for r in [row] if isinstance(row, int) else row:
                    self.setItemDelegateForRow(r, dlg)
                    if model is not None:
                        for i in range(model.columnCount()):
                            self.openPersistentEditor(model.index(r, i))
            case _:
                msg = "Only set column or row, not both."
                raise ValueError(msg)
        return dlg

    def toggle_select_all(self):
        """Select all items from list (deselect when all selected)."""
        if self.selectionModel() is None:
            return
        if self.selectionModel().hasSelection():
            self.clearSelection()
        else:
            self.selectAll()

    def set_table_color(self, color: str):
        with self.edit_stylesheet() as ss:
            ss.QHeaderView.section.backgroundColor.setValue(color)

    def current_index(self) -> core.QModelIndex | None:
        if (model := self.selectionModel()) is not None:
            return model.currentIndex()
        return None

    def current_data(self, role=constants.USER_ROLE):
        if (model := self.selectionModel()) is not None:
            idx = model.currentIndex()
            return idx.data(role)
        return None

    def current_row(self) -> int | None:
        if (model := self.selectionModel()) is not None:
            return model.currentIndex().row()
        return None

    def current_column(self) -> int | None:
        if (model := self.selectionModel()) is not None:
            return model.currentIndex().column()
        return None

    def selected_indexes(self) -> listdelegators.ListDelegator[core.QModelIndex]:
        """Return list of selected indexes in first column (also when it is hidden)."""
        if (sel_model := self.selectionModel()) is None:
            return listdelegators.ListDelegator([])
        indexes = (x for x in sel_model.selectedIndexes() if x.column() == 0)
        indexes = sorted(indexes, key=lambda x: x.row())
        return listdelegators.ListDelegator(indexes)

    def selected_names(self) -> Generator[Any]:
        """Return generator yielding item names."""
        return (x.data(constants.NAME_ROLE) for x in self.selected_indexes())

    def selected_rows(self) -> Generator[int]:
        """Return generator yielding row nums."""
        return (x.row() for x in self.selected_indexes())

    def selected_data(
        self, role: constants.ItemDataRole = constants.USER_ROLE
    ) -> Generator[Any]:
        """Return generator yielding selected userData.

        Arguments:
            role: ItemRole to return data for.
        """
        return (x.data(role) for x in self.selected_indexes())

    def setup_dragdrop_move(self):
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(self.DragDropMode.DragDrop)
        self.setDefaultDropAction(constants.MOVE_ACTION)
        self.setDropIndicatorShown(True)

    def set_edit_triggers(self, *triggers: EditTriggerStr | None):
        items = ["none" if t is None else t for t in triggers]
        flags = EDIT_TRIGGERS.merge_flags(items)
        self.setEditTriggers(flags)

    def get_edit_triggers(self) -> list[EditTriggerStr]:
        return EDIT_TRIGGERS.get_list(self.editTriggers())

    def set_selection_behavior(
        self,
        behavior: SelectionBehaviourStr | widgets.QAbstractItemView.SelectionBehavior,
    ):
        """Set selection behavior for given item view.

        Arguments:
            behavior: Selection behavior
        """
        self.setSelectionBehavior(SELECTION_BEHAVIOR.get_enum_value(behavior))

    def get_selection_behavior(self) -> SelectionBehaviourStr:
        """Return current selection behavior.

        Returns:
            selection behavior
        """
        return SELECTION_BEHAVIOR.inverse[self.selectionBehavior()]

    def get_drop_indicator_position(self) -> DropIndicatorPositionStr:
        """Return position of the drop indicator in relation to the closest item."""
        return DROP_INDICATOR_POSITION.inverse[self.dropIndicatorPosition()]

    def set_drag_drop_mode(
        self, mode: DragDropModeStr | widgets.QAbstractItemView.DragDropMode
    ):
        """Set drag-drop mode for given item view.

        Args:
            mode: drag-drop mode to use
        """
        self.setDragDropMode(DRAG_DROP_MODE.get_enum_value(mode))

    def get_drag_drop_mode(self) -> DragDropModeStr:
        """Return current drag-drop mode."""
        return DRAG_DROP_MODE.inverse[self.dragDropMode()]

    def set_state(self, state: StateStr | widgets.QAbstractItemView.State):
        """Set state for given item view.

        Args:
            state: state to use
        """
        self.setState(STATE.get_enum_value(state))

    def get_state(self) -> StateStr:
        """Return current state."""
        return STATE.inverse[self.state()]

    def set_selection_mode(
        self, mode: SelectionModeStr | widgets.QAbstractItemView.SelectionMode | None
    ):
        """Set selection mode for given item view.

        Args:
            mode: selection mode to use
        """
        if mode is None:
            mode = "none"
        self.setSelectionMode(SELECTION_MODE.get_enum_value(mode))

    def get_selection_mode(self) -> SelectionModeStr:
        """Return current selection mode."""
        return SELECTION_MODE.inverse[self.selectionMode()]

    def set_scroll_mode(self, mode: ScrollModeStr | widgets.QAbstractItemView.ScrollMode):
        """Set the scroll mode for both directions.

        Args:
            mode: mode to set
        """
        self.setHorizontalScrollMode(SCROLL_MODE.get_enum_value(mode))
        self.setVerticalScrollMode(SCROLL_MODE.get_enum_value(mode))

    def set_horizontal_scroll_mode(
        self, mode: ScrollModeStr | widgets.QAbstractItemView.ScrollMode
    ):
        """Set the horizontal scroll mode.

        Args:
            mode: mode to set
        """
        self.setHorizontalScrollMode(SCROLL_MODE.get_enum_value(mode))

    def get_horizontal_scroll_mode(self) -> ScrollModeStr:
        """Return current horizontal scroll mode."""
        return SCROLL_MODE.inverse[self.horizontalScrollMode()]

    def set_vertical_scroll_mode(
        self, mode: ScrollModeStr | widgets.QAbstractItemView.ScrollMode
    ):
        """Set the vertical scroll mode.

        Args:
            mode: mode to set
        """
        self.setVerticalScrollMode(SCROLL_MODE.get_enum_value(mode))

    def get_vertical_scroll_mode(self) -> ScrollModeStr:
        """Return current vertical scroll mode."""
        return SCROLL_MODE.inverse[self.verticalScrollMode()]

    def num_selected(self) -> int:
        """Return amount of selected rows.

        Returns:
            amount of selected rows
        """
        if (model := self.selectionModel()) is not None:
            return len(model.selectedRows())
        return 0

    def jump_to_column(self, col_num: int):
        """Make sure column at given index is visible.

        scrolls to column at given index

        Args:
            col_num: column to scroll to
        """
        if (model := self.model()) is not None:
            idx = model.index(0, col_num)
            self.scrollTo(idx)

    def scroll_to_top(self):
        """Override to use abstractitemview-way of scrolling to top."""
        self.scrollToTop()

    def scroll_to_bottom(self):
        """Override to use abstractitemview-way of scrolling to bottom."""
        self.scrollToBottom()

    def select_last_row(self):
        if (model := self.model()) is None:
            return
        idx = model.index(model.rowCount(self.rootIndex()) - 1, 0, self.rootIndex())
        self.setCurrentIndex(idx)

    def select_first_row(self):
        if (model := self.model()) is None:
            return
        idx = model.index(0, 0, self.rootIndex())
        self.set_current_index(idx, current=True, expand="rows")

    def scroll_to(
        self,
        index: core.QModelIndex,
        mode: ScrollHintStr | widgets.QAbstractItemView.ScrollHint = "ensure_visible",
    ):
        self.scrollTo(index, SCROLL_HINT.get_enum_value(mode))

    def highlight_when_inactive(self):
        """Highlight items when widget does not have focus."""
        p = self.get_palette()
        p.highlight_inactive()
        self.setPalette(p)

    def set_icon_size(self, size: datatypes.SizeType):
        self.setIconSize(datatypes.to_size(size))

    def get_size_hint_for_column(self, col: int, row_limit: int = 25) -> int:
        """Get a size hint for given column by finding widest cell.

        Arguments:
            col: columnt to get size hint for.
            row_limit: number of rows to check.
        """
        if (model := self.model()) is None:
            return 0
        to_check = min(row_limit, model.rowCount())
        return max(
            (
                self.sizeHintForIndex(model.index(row, col)).width()
                for row in range(to_check)
            ),
            default=0,
        )

    def sync_with(
        self: widgets.TableViewMixin,
        table_to_sync: widgets.TableViewMixin,
        orientation: constants.OrientationStr | constants.Orientation,
    ) -> list[core.QMetaObject.Connection]:
        orientation = constants.ORIENTATION.get_enum_value(orientation)
        """Sync ItemView cell widths and scrollbars with another ItemView.

        Arguments:
            table_to_sync: Table to sync with
            orientation: Whether to sync horizontal or vertical orientation.
        """

        def _table_resized(col, _, new_size, table, orientation):
            if orientation == constants.HORIZONTAL:
                table.setColumnWidth(col, new_size)
            else:
                table.setRowHeight(col, new_size)

        _table_1_resized = functools.partial(
            _table_resized, table=self, orientation=orientation
        )
        _table_2_resized = functools.partial(
            _table_resized, table=table_to_sync, orientation=orientation
        )
        if orientation == constants.VERTICAL:
            h1 = self.v_scrollbar.valueChanged.connect(table_to_sync.v_scrollbar.setValue)
            h2 = table_to_sync.v_scrollbar.valueChanged.connect(self.v_scrollbar.setValue)
            h3 = self.v_header.sectionResized.connect(_table_2_resized)
            h4 = table_to_sync.v_header.sectionResized.connect(_table_1_resized)
        else:
            h1 = self.h_scrollbar.valueChanged.connect(table_to_sync.h_scrollbar.setValue)
            h2 = table_to_sync.h_scrollbar.valueChanged.connect(self.h_scrollbar.setValue)
            h3 = self.h_header.sectionResized.connect(_table_2_resized)
            h4 = table_to_sync.h_header.sectionResized.connect(_table_1_resized)
        return [h1, h2, h3, h4]

    def get_visible_section_span(
        self, orientation: constants.OrientationStr | constants.Orientation
    ) -> tuple[int, int]:
        """Get range of visible sections.

        Arguments:
            orientation: Whether to get section span for horizontal or vertical header.
        """
        orientation = constants.ORIENTATION.get_enum_value(orientation)
        if self.model() is None:
            return (-1, -1)
        rect = self.viewport().rect()
        # the first section sits at the top right in right-to-left layouts
        if self.isRightToLeft():
            first, last = rect.topRight(), rect.bottomLeft()
        else:
            first, last = rect.topLeft(), rect.bottomRight()
        if orientation == constants.HORIZONTAL:
            start = self.indexAt(first).column()
            count = self.model().columnCount()
            end = self.indexAt(last).column()
        else:
            start = self.indexAt(first).row()
            count = self.model().rowCount()
            end = self.indexAt(last).row()
        if count == 0:
            return (-1, -1)
        end = count if end == -1 else end + 1
        return (start, end)


class AbstractItemView(AbstractItemViewMixin, widgets.QAbstractItemView):
    """The basic functionality for item view classes."""


if __name__ == "__main__":
    import pandas as pd

    df = pd.DataFrame(dict(a=[1]))
    app = widgets.app()
    table = widgets.TableView()
    table.set_model_for(df)
    table.show()
    app.exec()
