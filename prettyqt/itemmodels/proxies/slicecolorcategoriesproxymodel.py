import enum
import itertools
import logging
from typing import Literal

from prettyqt import constants, core, gui, itemmodels
from prettyqt.utils import bidict


logger = logging.getLogger(__name__)

ColorModeStr = Literal["all", "visible", "seen", "range"]


class ColorMode(enum.IntEnum):
    All = 1
    Visible = 2
    Seen = 3
    Range = 4


COLOR_MODE = bidict(
    all=ColorMode.All,
    visible=ColorMode.Visible,
    seen=ColorMode.Seen,
    range=ColorMode.Range,
)


class SliceColorCategoriesProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model to apply coloring to categories.

    ### Example

    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[:, :3].color_categories()
    table.show()
    # or
    indexer = (slice(None), slice(None, 3))
    proxy = itemmodels.SliceColorCategoriesProxyModel(indexer=indexer)
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "color_categories"
    ICON = "mdi.palette-outline"

    color_none_changed = core.Signal(bool)
    cast_to_str_changed = core.Signal(bool)

    def __init__(self, *args, **kwargs):
        self._role = constants.DISPLAY_ROLE
        self._color_map = {}
        self.color_generator = itertools.cycle(gui.Palette().iter_colors())
        self._color_none = False
        self._cast_to_str = False
        super().__init__(*args, **kwargs)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role == constants.BACKGROUND_ROLE and self.indexer_contains(index):
            return self.get_color_for_index(index)
        return super().data(index, role)

    def get_color_for_index(self, index: core.ModelIndex) -> gui.QColor | None:
        value = super().data(index, self._role)
        if value is None and not self._color_none:
            return None
        key = str(value) if self._cast_to_str else value
        try:
            hash(key)
        except TypeError:  # lists, dicts, ...: equal values give equal reprs
            key = (type(value), repr(value))
        if key not in self._color_map:
            self._color_map[key] = next(self.color_generator)
        return self._color_map[key]

    def _emit_slice_changed(self):
        """Tell views that the background of the slice changed."""
        rows, columns = self.get_row_range(), self.get_column_range()
        if not rows or not columns:
            return
        top_left = self.index(min(rows), min(columns))
        bottom_right = self.index(max(rows), max(columns))
        self.dataChanged.emit(top_left, bottom_right, [constants.BACKGROUND_ROLE])

    def is_none_colored(self) -> bool:
        return self._color_none

    def set_none_colored(self, val: bool):
        if val == self._color_none:
            return
        self._color_none = val
        self._emit_slice_changed()
        self.color_none_changed.emit(val)

    def is_casted_to_str(self) -> bool:
        return self._cast_to_str

    def set_cast_to_str(self, val: bool):
        if val == self._cast_to_str:
            return
        self._color_map = {}
        self.color_generator = itertools.cycle(gui.Palette().iter_colors())
        self._cast_to_str = val
        self._emit_slice_changed()
        self.cast_to_str_changed.emit(val)

    color_none = core.Property(
        bool,
        is_none_colored,
        set_none_colored,
        notify=color_none_changed,
        doc="Whether None-values should also get colored",
    )
    """Color ItemData with value `None`."""

    cast_to_str = core.Property(
        bool,
        is_casted_to_str,
        set_cast_to_str,
        notify=cast_to_str_changed,
        doc="Cast values to string in order to color / group them",
    )
    """Cast all values to a string for deciding whether cells are in same category."""


if __name__ == "__main__":
    import random

    from prettyqt import debugging, widgets

    app = widgets.app()

    val_range = range(0, 50, 10)
    data = dict(
        a=random.sample(val_range, k=5),
        b=random.sample(val_range, k=5),
        c=random.sample(val_range, k=5),
    )
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[:, :].color_categories()
    table.set_size_adjust_policy("content")
    table.setWindowTitle("Color values")
    table.set_icon("mdi.palette")
    # table.show()
    table.adjustSize()
    widget = debugging.ProxyComparerWidget(table.model())

    widget.show()
    with app.debug_mode():
        app.exec()
