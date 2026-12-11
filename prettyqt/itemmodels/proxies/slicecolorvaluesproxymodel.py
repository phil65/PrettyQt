import enum
import logging
import math
from typing import TYPE_CHECKING, Any, Literal, cast

from prettyqt import constants, core, gui, itemmodels
from prettyqt.utils import bidict, colors, helpers


if TYPE_CHECKING:
    from collections.abc import Sequence

    from prettyqt import widgets
    from prettyqt.utils import datatypes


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


class SliceColorValuesProxyModel(itemmodels.SliceIdentityProxyModel):
    """Model to color cells of a numerical table based on their value.

    By default, "high" numbers are colored red, "low" are colored green. A cell's
    color is its magnitude relative to the largest magnitude of the reference cells:

    * All: all cells of the slice (computed once, again after source changes).
    * Visible (default): the slice's cells visible in the view which is the proxy's
      parent and shows it; without such a view the same as "all".
    * Seen: all cells requested so far (the reference grows while scrolling).
    * Range: not implemented yet, cells stay uncolored.

    Only finite int / float values get colored.

    ### Example

    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    proxy = table.proxifier[:, :3].color_values()
    proxy.set_color_mode("all")
    table.show()
    # or
    indexer = (slice(None), slice(None, 3))
    proxy = itemmodels.SliceColorValuesProxyModel(indexer=indexer)
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```

    === "Without proxy"

        ```py
        val_range = range(0, 100, 10)
        data = dict(
            a=random.sample(val_range, k=10),
            b=random.sample(val_range, k=10),
            c=random.sample(val_range, k=10),
        )
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        # table.proxifier[:, :].color_values()
        ```
        <figure markdown>
          ![Image title](../../images/slicecolorvaluesproxymodel_before.png)
        </figure>

    === "With proxy"

        ```py
        val_range = range(0, 100, 10)
        data = dict(
            a=random.sample(val_range, k=10),
            b=random.sample(val_range, k=10),
            c=random.sample(val_range, k=10),
        )
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.proxifier[:, :].color_values()
        ```
        <figure markdown>
          ![Image title](../../images/slicecolorvaluesproxymodel_after.png)
        </figure>


    """

    ID = "color_values"
    ICON = "mdi.palette-outline"
    ColorMode = ColorMode
    core.Enum(ColorMode)

    color_mode_changed = core.Signal(ColorMode)
    low_color_changed = core.Signal(gui.QColor)
    high_color_changed = core.Signal(gui.QColor)

    def __init__(
        self, *args, mode: ColorMode | ColorModeStr = ColorMode.Visible, **kwargs
    ):
        self._mode = COLOR_MODE.get_enum_value(mode)
        self._low_color = gui.QColor("green")
        self._high_color = gui.QColor("red")
        self._max = 0.0  # largest magnitude seen (mode "seen")
        self._all_max: float | None = None  # cache for mode "all"
        self._role = constants.EDIT_ROLE
        self._last_span = ((-1, -1), (-1, -1))
        super().__init__(*args, **kwargs)
        self.dataChanged.connect(self._on_data_changed)
        for signal in (
            self.rowsInserted,
            self.rowsRemoved,
            self.rowsMoved,
            self.columnsInserted,
            self.columnsRemoved,
            self.columnsMoved,
            self.layoutChanged,
        ):
            signal.connect(self._invalidate)
        self.modelReset.connect(self._on_reset)

    def _get_map(self):
        maps = super()._get_map()
        maps |= {"colorMode": COLOR_MODE}
        return maps

    def _invalidate(self, *_args):
        """Forget the cached reference values (the source changed)."""
        self._all_max = None
        self._last_span = ((-1, -1), (-1, -1))

    def _on_data_changed(self, top_left, bottom_right, roles: Any = ()):
        # our own color updates only touch the background: nothing to recompute
        if roles and all(role == constants.BACKGROUND_ROLE for role in roles):
            return
        self._invalidate()

    def _on_reset(self):
        self._max = 0.0
        self._invalidate()

    @staticmethod
    def _magnitude(value: Any) -> float | None:
        """Return abs(value) for finite numbers, else None (cell stays uncolored)."""
        if not isinstance(value, int | float):
            return None
        magnitude = abs(float(value))
        return magnitude if math.isfinite(magnitude) else None

    def _magnitude_at(self, index: core.ModelIndex) -> float | None:
        return self._magnitude(super().data(index, self._role))

    def _max_magnitude(self, rows: Sequence[int], columns: Sequence[int]) -> float:
        """Largest magnitude of the given (top level) cells."""
        magnitudes = (
            self._magnitude_at(self.index(row, column))
            for row in rows
            for column in columns
        )
        return max((m for m in magnitudes if m is not None), default=0.0)

    def _emit_changed(self, rows: Sequence[int], columns: Sequence[int]):
        if not rows or not columns:
            return
        top_left = self.index(min(rows), min(columns))
        bottom_right = self.index(max(rows), max(columns))
        self.dataChanged.emit(top_left, bottom_right, [constants.BACKGROUND_ROLE])

    def _emit_slice_changed(self):
        self._emit_slice_data_changed([constants.BACKGROUND_ROLE], recursive=False)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role == constants.BACKGROUND_ROLE and self.indexer_contains(index):
            color = self.get_color_for_index(index)
            if color is not None:  # else the cell holds no number
                return color
        return super().data(index, role)

    def get_color_for_index(self, index: core.ModelIndex) -> gui.QColor | None:
        """Return the color for given index (None if it holds no finite number)."""
        if (value := self._magnitude_at(index)) is None:
            return None
        match self._mode:
            case ColorMode.Seen:
                if value > self._max:
                    self._max = value
                    self._emit_slice_changed()  # the others get relatively lower
                max_ = self._max
            case ColorMode.Visible:
                max_ = self._get_visible_max()
            case ColorMode.All:
                max_ = self._get_all_max()
            case _:  # Range: no way to set a range yet
                return None
        ratio = 0.0 if max_ == 0 else min(value / max_, 1.0)
        return self.get_color_for_value(ratio)

    def _get_all_max(self) -> float:
        if self._all_max is None:
            rows, columns = self.get_row_range(), self.get_column_range()
            self._all_max = self._max_magnitude(rows, columns)
        return self._all_max

    def _get_visible_max(self) -> float:
        # only a view showing this proxy tells which of our cells are visible
        if not hasattr(self.parent(), "get_visible_section_span"):
            return self._get_all_max()
        view = cast("widgets.AbstractItemViewMixin", self.parent())
        if view.model() is not self:
            return self._get_all_max()
        h_span = view.get_visible_section_span("horizontal")
        v_span = view.get_visible_section_span("vertical")
        # the spans end exclusive, like range()
        if v_span[1] <= v_span[0] or h_span[1] <= h_span[0]:
            return self._get_all_max()  # nothing visible (yet)
        if (span := (h_span, v_span)) != self._last_span:
            self._last_span = span
            row_range, column_range = self.get_row_range(), self.get_column_range()
            rows = [row for row in range(*v_span) if row in row_range]
            columns = [column for column in range(*h_span) if column in column_range]
            self._max = self._max_magnitude(rows, columns)
            self._emit_changed(rows, columns)
        return self._max

    def get_color_for_value(self, value: float) -> gui.QColor:
        col = helpers.get_color_percentage(
            self._low_color.getRgb(),  # ty: ignore[invalid-argument-type]  # stub: object
            self._high_color.getRgb(),  # ty: ignore[invalid-argument-type]
            min(max(value, 0.0), 1.0) * 100,
        )
        return gui.QColor(*col)

    def set_low_color(self, color: datatypes.ColorType):
        color = colors.get_color(color).as_qt()
        if color == self._low_color:
            return
        self._low_color = color
        self._emit_slice_changed()
        self.low_color_changed.emit(color)

    def set_high_color(self, color: datatypes.ColorType):
        color = colors.get_color(color).as_qt()
        if color == self._high_color:
            return
        self._high_color = color
        self._emit_slice_changed()
        self.high_color_changed.emit(color)

    def get_low_color(self) -> gui.QColor:
        return self._low_color

    def get_high_color(self) -> gui.QColor:
        return self._high_color

    def set_color_mode(self, mode: SliceColorValuesProxyModel.ColorMode | ColorModeStr):
        mode = COLOR_MODE.get_enum_value(mode)
        if mode == self._mode:
            return
        self._mode = mode
        self._invalidate()
        self._emit_slice_changed()
        self.color_mode_changed.emit(mode)

    def get_color_mode(self) -> SliceColorValuesProxyModel.ColorMode:
        return self._mode

    color_mode = core.Property(
        ColorMode,
        get_color_mode,
        set_color_mode,
        notify=color_mode_changed,
        doc="Mode to use for coloring",
    )
    low_color = core.Property(
        gui.QColor,
        get_low_color,
        set_low_color,
        notify=low_color_changed,
        doc="Color for lower end of color spectrum",
    )
    high_color = core.Property(
        gui.QColor,
        get_high_color,
        set_high_color,
        notify=high_color_changed,
        doc="Color for upper end of color spectrum",
    )


if __name__ == "__main__":
    import random

    from prettyqt import widgets

    app = widgets.app()

    val_range = range(0, 100, 10)
    data = dict(
        a=random.sample(val_range, k=10),
        b=random.sample(val_range, k=10),
        c=random.sample(val_range, k=10),
    )
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    # table.proxifier[:, :].color_values()
    table.set_size_adjust_policy("content")
    table.setWindowTitle("Color values")
    table.set_icon("mdi.palette")
    table.show()
    table.adjustSize()
    with app.debug_mode():
        app.exec()
