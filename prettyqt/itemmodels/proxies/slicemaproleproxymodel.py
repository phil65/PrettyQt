import contextlib
import logging
from typing import TYPE_CHECKING

from bidict import bidict

from prettyqt import constants, core, itemmodels


if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


logger = logging.getLogger(__name__)


class SliceMapRoleProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model for mapping one role to another.

    Mapping can be changed by passing a dictionary with source role as key and target_role
    as value.
    Py passing an optional converter function, values which are mapped can be modified.

    ### Example

    ```py
    source_model = FsSpecTreemodel("file")
    table = widgets.TableView()
    mapping = {source_model.Roles.ProtocolPathRole: constants.DISPLAY_ROLE}
    model = SliceMapRoleProxyModel(mapping, indexer=0, parent=table)
    model.setSourceModel(source_model)
    table.set_model(model)
    table.show()
    # or
    table.proxifier.map_role(source_model.Roles.ProtocolPathRole, constants.DISPLAY_ROLE)
    ```
    """

    ID = "map_role"
    ICON = "mdi.directions-fork"

    def __init__(
        self,
        mapping: Mapping[constants.ItemDataRole, constants.ItemDataRole],
        converter: Callable | None = None,
        **kwargs,
    ):
        self._mapping = bidict(mapping)
        self._converter = converter
        super().__init__(**kwargs)

    def setSourceModel(self, model: core.QAbstractItemModel):
        if (old := self.sourceModel()) is not None:
            with contextlib.suppress(TypeError, RuntimeError):
                old.dataChanged.disconnect(self._on_source_data_changed)
        super().setSourceModel(model)
        if model is not None:
            model.dataChanged.connect(self._on_source_data_changed)

    def _on_source_data_changed(
        self,
        top_left: core.ModelIndex,
        bottom_right: core.ModelIndex,
        roles: list[int] | None = None,
    ):
        """Announce the target roles too when mapped source roles change."""
        roles = roles or []
        targets = [target for source, target in self._mapping.items() if source in roles]
        if targets:
            self.dataChanged.emit(
                self.mapFromSource(top_left), self.mapFromSource(bottom_right), targets
            )

    def _slice_roles(self) -> list[int]:
        return list(self._mapping.values())

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role in self._mapping.inverse and self.indexer_contains(index):
            value = super().data(index, self._mapping.inverse[role])
            if self._converter is None:
                return value
            try:
                return self._converter(value)
            except Exception:
                # an exception escaping data() is fatal on PyQt6: show the raw value.
                logger.debug("Converter failed for %r", value, exc_info=True)
                return value
        return super().data(index, role)

    def setData(
        self,
        index: core.ModelIndex,
        value,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        """Write a mapped role to its source role.

        Refused for mapped roles when a converter is set (it can not be inverted).
        """
        if role in self._mapping.inverse and self.indexer_contains(index):
            if self._converter is not None:
                return False
            role = self._mapping.inverse[role]
        return super().setData(index, value, role)

    def set_mapping(
        self,
        mapping: Mapping[constants.ItemDataRole, constants.ItemDataRole],
    ):
        roles = self._slice_roles()
        self._mapping = bidict(mapping)
        roles = list(dict.fromkeys([*roles, *self._slice_roles()]))
        if roles:
            self._emit_slice_data_changed(roles)

    def get_mapping(self) -> Mapping[constants.ItemDataRole, constants.ItemDataRole]:
        return self._mapping

    mapping = core.Property(
        dict,
        get_mapping,
        set_mapping,
        doc="Mapping of ItemRoles",
    )


if __name__ == "__main__":
    from prettyqt import widgets
    from prettyqt.itemmodels import fsspecmodel

    source_model = fsspecmodel.FSSpecTreeModel("file")
    app = widgets.app()
    table = widgets.TableView()
    mapping = {
        source_model.Roles.ProtocolPathRole: constants.DISPLAY_ROLE,
    }
    # IntEnum roles work at runtime
    # IntEnum roles work at runtime (Mapping keys are invariant)
    model = SliceMapRoleProxyModel(mapping, indexer=0, parent=table)  # ty: ignore[invalid-argument-type]
    model.setSourceModel(source_model)
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
