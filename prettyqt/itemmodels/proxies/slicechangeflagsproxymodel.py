import logging

from prettyqt import constants, core, itemmodels


logger = logging.getLogger(__name__)


class SliceChangeFlagsProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model to selectively change the ItemFlags of the source model.

    === "Without proxy"

        ```py
        table = widgets.TreeView()
        data = dict(
            first=["John", "Mary"],
            last=["Doe", "Bo"],
            height=[5.5, 6.0],
            weight=[130, 150],
        )
        source_model = gui.StandardItemModel.from_dict(data)
        table.set_model(source_model)
        # table.proxifier.change_flags(enabled=False)
        ```
        <figure markdown>
          ![Image title](../../images/slicechangeflagsproxymodel_before.png)
        </figure>

    === "With proxy"

        ```py
        table = widgets.TreeView()
        data = dict(
            first=["John", "Mary"],
            last=["Doe", "Bo"],
            height=[5.5, 6.0],
            weight=[130, 150],
        )
        source_model = gui.StandardItemModel.from_dict(data)
        table.set_model(source_model)
        table.proxifier.change_flags(enabled=False)
        ```
        <figure markdown>
          ![Image title](../../images/slicechangeflagsproxymodel_after.png)
        </figure>


    Flags in `flags_to_add` get set, flags in `flags_to_remove` get unset for all
    cells inside the slice. `view.proxifier[...].change_flags()` takes them as
    keyword arguments:

    * `selectable`: ItemFlag.ItemIsSelectable,
    * `editable`: ItemFlag.ItemIsEditable,
    * `drag_enabled`: ItemFlag.ItemIsDragEnabled,
    * `drop_enabled`: ItemFlag.ItemIsDropEnabled,
    * `user_checkable`: ItemFlag.ItemIsUserCheckable,
    * `enabled`: ItemFlag.ItemIsEnabled,
    * `auto_tristate`: ItemFlag.ItemIsAutoTristate,
    * `never_has_children`: ItemFlag.ItemNeverHasChildren,
    * `user_tristate`: ItemFlag.ItemIsUserTristate,

    ### Example

    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[::2, 2:].change_flags(editable=False)
    table.show()
    ```

    or

    ```py
    indexer = (slice(None, None, 2), slice(2, None))
    proxy = itemmodels.SliceChangeFlagsProxyModel(
        indexer=indexer, flags_to_remove=constants.IS_EDITABLE
    )
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "change_flags"
    ICON = "mdi.flag"

    flags_to_add_changed = core.Signal(constants.ItemFlag)
    flags_to_remove_changed = core.Signal(constants.ItemFlag)

    def __init__(
        self,
        *args,
        flags_to_add: constants.ItemFlag | None = None,
        flags_to_remove: constants.ItemFlag | None = None,
        **kwargs,
    ):
        self._flags_to_remove: constants.ItemFlag = constants.ItemFlag(0)
        self._flags_to_add: constants.ItemFlag = constants.ItemFlag(0)
        super().__init__(*args, **kwargs)
        # after the base init: the setters need the slice
        if flags_to_add is not None:
            self.set_flags_to_add(flags_to_add)
        if flags_to_remove is not None:
            self.set_flags_to_remove(flags_to_remove)

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        flags = super().flags(index)
        if self.indexer_contains(index):
            flags = (flags & ~self._flags_to_remove) | self._flags_to_add
        return flags

    def _emit_slice_changed(self):
        """Tell views that the cells of the slice changed (flags have no role)."""
        rows, columns = self.get_row_range(), self.get_column_range()
        if not rows or not columns:
            return
        top_left = self.index(min(rows), min(columns))
        bottom_right = self.index(max(rows), max(columns))
        self.dataChanged.emit(top_left, bottom_right, [])

    def set_flags_to_add(self, flags: constants.ItemFlag):
        flags = constants.ItemFlag(flags)
        if flags == self._flags_to_add:
            return
        self._flags_to_add = flags
        self._emit_slice_changed()
        self.flags_to_add_changed.emit(flags)

    def get_flags_to_add(self) -> constants.ItemFlag:
        return self._flags_to_add

    def set_flags_to_remove(self, flags: constants.ItemFlag):
        flags = constants.ItemFlag(flags)
        if flags == self._flags_to_remove:
            return
        self._flags_to_remove = flags
        self._emit_slice_changed()
        self.flags_to_remove_changed.emit(flags)

    def get_flags_to_remove(self) -> constants.ItemFlag:
        return self._flags_to_remove

    flags_to_add = core.Property(
        constants.ItemFlag,
        get_flags_to_add,
        set_flags_to_add,
        notify=flags_to_add_changed,
        doc="Flags to set",
    )
    flags_to_remove = core.Property(
        constants.ItemFlag,
        get_flags_to_remove,
        set_flags_to_remove,
        notify=flags_to_remove_changed,
        doc="Flags to unset",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    data = dict(
        first=["John", "Mary"],
        last=["Doe", "Bo"],
        height=[5.5, 6.0],
        weight=[130, 150],
    )
    model = gui.StandardItemModel.from_dict(data)
    app = widgets.app()
    table = widgets.TableView()
    table.set_model(model)
    # proxy = table.proxifier[:, 2:].change_flags(enabled=False)
    table.show()
    table.resize(600, 150)
    table.h_header.resize_sections("stretch")
    table.set_title("Change flags")
    table.set_icon("mdi.flag")
    with app.debug_mode():
        app.exec()
