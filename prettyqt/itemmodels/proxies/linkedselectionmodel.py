import logging

from prettyqt import core, itemmodels


logger = logging.getLogger(__name__)


class LinkedSelectionModel(core.ItemSelectionModel):
    """An ItemSelectionModel which link selections between item models."""

    # TODO: atm this doesnt need to inherit from ItemSelectionModel.
    # Not sure if there is any advantage in doing so...
    # Otherwise we could rename to SelectionLinker and just inherit from
    # object / core.Object
    def __init__(
        self,
        *itemviews,
        parent: core.QObject | None = None,
        **kwargs,
    ):
        # PyQt6 only takes a parent together with a model (positional overload).
        if parent is None:
            super().__init__(**kwargs)
        else:
            super().__init__(None, parent, **kwargs)
        self._itemviews = itemviews
        self._models = [w.model() for w in itemviews]
        self._mapper = itemmodels.ProxyMapper(*self._models)
        self._syncing = False  # set while we change the other views
        for w in itemviews:
            w.selectionModel().currentChanged.connect(self._on_current_change)
            w.selectionModel().selectionChanged.connect(self._on_selection_change)

    def _get_targets(self) -> tuple[int, list[tuple[int, core.QItemSelectionModel]]]:
        """Return the sending view's number and the other views' selection models.

        Skips views which got deleted or show another model than when linked.
        """
        sender = self.sender()
        if self._syncing or not isinstance(sender, core.QItemSelectionModel):
            return -1, []
        model = sender.model()
        source = next((i for i, m in enumerate(self._models) if m is model), -1)
        if source == -1:
            return -1, []
        targets = []
        for i, view in enumerate(self._itemviews):
            if i == source:
                continue
            try:
                sel_model = view.selectionModel()
            except RuntimeError:  # the view got deleted
                continue
            if sel_model is not None and sel_model.model() is self._models[i]:
                targets.append((i, sel_model))
        return source, targets

    def _on_current_change(self, new: core.ModelIndex, _):
        source, targets = self._get_targets()
        self._syncing = True
        try:
            for target, sel_model in targets:
                try:
                    mapped = self._mapper.map_index(source, target, new)
                except RuntimeError, ValueError:  # e.g. no common source anymore
                    logger.exception("Could not map current index")
                    continue
                # only the current index: the view's setCurrentIndex would replace
                # the selection
                sel_model.setCurrentIndex(mapped, sel_model.SelectionFlag.NoUpdate)
        finally:
            self._syncing = False

    def _on_selection_change(
        self, selected: core.QItemSelection, deselected: core.QItemSelection
    ):
        source, targets = self._get_targets()
        self._syncing = True
        try:
            for target, sel_model in targets:
                try:
                    to_select, to_deselect = (
                        self._mapper.map_selection(source, target, selection)
                        for selection in (selected, deselected)
                    )
                except RuntimeError, ValueError:  # e.g. no common source anymore
                    logger.exception("Could not map selection")
                    continue
                sel_model.select(to_deselect, sel_model.SelectionFlag.Deselect)
                sel_model.select(to_select, sel_model.SelectionFlag.Select)
        finally:
            self._syncing = False


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app(style="Vista")
    table = debugging.example_table()
    table.proxifier.transpose()
    table.proxifier.get_proxy("table_to_list")
    w = debugging.ProxyComparerWidget(table.model())
    tables = w.find_children(widgets.TableView)
    with app.debug_mode():
        w.show()
        app.exec()
