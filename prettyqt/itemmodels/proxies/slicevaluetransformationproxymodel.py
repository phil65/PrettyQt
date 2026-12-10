import dataclasses
import logging
from typing import TYPE_CHECKING, Any

from prettyqt import constants, itemmodels


if TYPE_CHECKING:
    from collections.abc import Callable

    from prettyqt import core


logger = logging.getLogger(__name__)


@dataclasses.dataclass
class Transformer:
    fn: Callable[[Any], Any]
    role: int | constants.ItemDataRole
    selector: Callable[[Any], bool] | None
    selector_role: int | constants.ItemDataRole


class SliceValueTransformationProxyModel(itemmodels.SliceIdentityProxyModel):
    """A proxy model which transforms cell contents based on a Callable.

    ### Example:
    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[::2, 2:].modify(xyz)
    table.show()
    ```

    or

    ```py
    indexer = (slice(None, None, 2), slice(2, None))
    proxy = itemmodels.SliceValueTransformationProxyModel(indexer=indexer)
    proxy.set_source_model(model)
    proxy.add_transformer(lambda x: x + "something", selector=lambda x: "abc" in x)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "value_transformation"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._transformers: list[Transformer] = []

    def _slice_roles(self) -> list[int]:
        return list(dict.fromkeys(t.role for t in self._transformers))

    def clear(self):
        """Clear all transformers."""
        roles = self._slice_roles()
        self._transformers = []
        if roles:
            self._emit_slice_data_changed(roles)

    def add_transformer(
        self,
        fn: Callable[[Any], Any],
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
        selector: Callable[[Any], bool] | None = None,
        selector_role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        """Add a transformer for given role.

        If a selector callable is given, the transformer will only be applied if the
        selector returns True.
        Both the selector and the transformer receive the content of the selector
        role (default: DisplayRole) as an argument, so a transformer for the
        BackgroundRole can compute a color from the displayed value.
        Transformers for the same role do not chain: the last one which applies
        wins. A transformer or selector which raises is skipped.

        Arguments:
            fn: Callable which returns the data for given role
            role: Data role to transform
            selector: Callable to filter the indexes which should be transformed
            selector_role: Role to use for the selector callable
        """
        tr = Transformer(
            fn=fn,
            role=role,
            selector=selector,
            selector_role=selector_role,
        )
        self._transformers.append(tr)
        self._emit_slice_data_changed([role])

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        val = super().data(index, role)
        transformers = [t for t in self._transformers if t.role == role]
        if not transformers or not self.indexer_contains(index):
            return val
        for t in transformers:
            # exceptions escaping data() are fatal on PyQt6: skip the transformer.
            try:
                selector_val = super().data(index, t.selector_role)
                if t.selector is None or t.selector(selector_val):
                    val = t.fn(selector_val)
            except Exception:
                logger.debug("Transformer %r failed", t, exc_info=True)
        return val


if __name__ == "__main__":
    from prettyqt import debugging, widgets
    from prettyqt.qt import QtGui

    app = widgets.app()
    view = debugging.example_table()
    model = view.proxifier.get_proxy("value_transformation")
    model.add_transformer(lambda x: f"{x}test")
    model.add_transformer(
        lambda x: QtGui.QColor("red"),
        role=constants.BACKGROUND_ROLE,
        selector=lambda x: True,
    )
    model.set_column_slice(slice(0, 2))
    view.show()
    with app.debug_mode():
        app.exec()
