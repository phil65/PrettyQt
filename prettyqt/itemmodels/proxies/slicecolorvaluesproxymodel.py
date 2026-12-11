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

ColorScaleStr = Literal["minmax", "magnitude"]


class ColorScale(enum.IntEnum):
    MinMax = 1
    Magnitude = 2


COLOR_SCALE = bidict(minmax=ColorScale.MinMax, magnitude=ColorScale.Magnitude)

# smallest and largest value of the reference cells (None: no number among them)
Bounds = tuple[float, float] | None


def _merge(bounds: Bounds, value: float) -> tuple[float, float]:
    if bounds is None:
        return (value, value)
    return (min(bounds[0], value), max(bounds[1], value))


class SliceColorValuesProxyModel(itemmodels.SliceIdentityProxyModel):
    """Model to color cells of a numerical table based on their value.

    By default, "high" numbers are colored red, "low" are colored green. The color
    mode chooses the reference the cells are compared to:

    * All: all cells of the slice (computed once, again after source changes).
    * Visible (default): the slice's cells visible in the view which is the proxy's
      parent and shows it; without such a view the same as "all".
    * Seen: all cells requested so far (the reference grows while scrolling).
    * Range: a fixed range set with `set_range(low, high)`; values outside of it
      get the color of the nearest end. Without a range, cells stay uncolored.

    The scale chooses how a value becomes a position between low and high color:

    * MinMax (default): `(value - min) / (max - min)` over the reference cells,
      signs kept (the smallest value is low, the largest high). When all reference
      values are equal, the cells get the color in the middle.
    * Magnitude: `abs(value) / max(abs(reference values))` (0 is low, the largest
      magnitude high, -5 colors like 5). All zeros get the low color.

    In range mode, the range replaces min and max (scale "magnitude" compares
    `abs(value)` with it).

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
    ColorScale = ColorScale
    core.Enum(ColorScale)

    color_mode_changed = core.Signal(ColorMode)
    scale_changed = core.Signal(ColorScale)
    low_color_changed = core.Signal(gui.QColor)
    high_color_changed = core.Signal(gui.QColor)

    def __init__(
        self,
        *args,
        mode: ColorMode | ColorModeStr = ColorMode.Visible,
        scale: ColorScale | ColorScaleStr = ColorScale.MinMax,
        value_range: tuple[float, float] | None = None,
        **kwargs,
    ):
        self._mode = COLOR_MODE.get_enum_value(mode)
        self._scale = COLOR_SCALE.get_enum_value(scale)
        self._range: tuple[float, float] | None = None
        if value_range is not None:
            self._range = self._check_range(*value_range)
        self._low_color = gui.QColor("green")
        self._high_color = gui.QColor("red")
        # min / max of the values seen (mode "seen") or visible (mode "visible")
        self._bounds: Bounds = None
        self._all_bounds: Bounds = None  # cache for mode "all"
        self._all_valid = False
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
        maps |= {"colorMode": COLOR_MODE, "scale": COLOR_SCALE}
        return maps

    def _invalidate(self, *_args):
        """Forget the cached reference values (the source changed)."""
        self._all_bounds = None
        self._all_valid = False
        self._last_span = ((-1, -1), (-1, -1))

    def _on_data_changed(self, top_left, bottom_right, roles: Any = ()):
        # our own color updates only touch the background: nothing to recompute
        if roles and all(role == constants.BACKGROUND_ROLE for role in roles):
            return
        self._invalidate()

    def _on_reset(self):
        self._bounds = None
        self._invalidate()

    @staticmethod
    def _number(value: Any) -> float | None:
        """Return value as float for finite numbers, else None (stays uncolored)."""
        if not isinstance(value, int | float):
            return None
        number = float(value)
        return number if math.isfinite(number) else None

    def _number_at(self, index: core.ModelIndex) -> float | None:
        return self._number(super().data(index, self._role))

    def _get_bounds(self, rows: Sequence[int], columns: Sequence[int]) -> Bounds:
        """Smallest and largest value of the given (top level) cells."""
        bounds: Bounds = None
        for row in rows:
            for column in columns:
                if (value := self._number_at(self.index(row, column))) is not None:
                    bounds = _merge(bounds, value)
        return bounds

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
        if (value := self._number_at(index)) is None:
            return None
        match self._mode:
            case ColorMode.Seen:
                bounds = _merge(self._bounds, value)
                if bounds != self._bounds:
                    self._bounds = bounds
                    self._emit_slice_changed()  # the others move relatively
            case ColorMode.Visible:
                bounds = self._get_visible_bounds()
            case ColorMode.All:
                bounds = self._get_all_bounds()
            case _:  # Range
                if self._range is None:
                    return None
                bounds = self._range
        return self.get_color_for_value(self._get_ratio(value, bounds))

    def _get_ratio(self, value: float, bounds: Bounds) -> float:
        """Position of value between the reference bounds (0.0 - 1.0)."""
        if bounds is None:  # the value lies outside of the reference cells
            bounds = (value, value)
        if self._scale == ColorScale.Magnitude:
            value = abs(value)
            if self._mode != ColorMode.Range:
                bounds = (0.0, max(abs(bounds[0]), abs(bounds[1])))
            if bounds[1] == bounds[0]:  # all zeros
                return 0.0
        elif bounds[1] == bounds[0]:  # all values are equal
            return 0.5
        low, high = bounds
        return (min(max(value, low), high) - low) / (high - low)

    def _get_all_bounds(self) -> Bounds:
        if not self._all_valid:
            rows, columns = self.get_row_range(), self.get_column_range()
            self._all_bounds = self._get_bounds(rows, columns)
            self._all_valid = True
        return self._all_bounds

    def _get_visible_bounds(self) -> Bounds:
        # only a view showing this proxy tells which of our cells are visible
        if not hasattr(self.parent(), "get_visible_section_span"):
            return self._get_all_bounds()
        view = cast("widgets.AbstractItemViewMixin", self.parent())
        if view.model() is not self:
            return self._get_all_bounds()
        h_span = view.get_visible_section_span("horizontal")
        v_span = view.get_visible_section_span("vertical")
        # the spans end exclusive, like range()
        if v_span[1] <= v_span[0] or h_span[1] <= h_span[0]:
            return self._get_all_bounds()  # nothing visible (yet)
        if (span := (h_span, v_span)) != self._last_span:
            self._last_span = span
            row_range, column_range = self.get_row_range(), self.get_column_range()
            rows = [row for row in range(*v_span) if row in row_range]
            columns = [column for column in range(*h_span) if column in column_range]
            self._bounds = self._get_bounds(rows, columns)
            self._emit_changed(rows, columns)
        return self._bounds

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

    def set_scale(self, scale: SliceColorValuesProxyModel.ColorScale | ColorScaleStr):
        """Set how values map to colors ("minmax" or "magnitude")."""
        scale = COLOR_SCALE.get_enum_value(scale)
        if scale == self._scale:
            return
        self._scale = scale
        self._emit_slice_changed()
        self.scale_changed.emit(scale)

    def get_scale(self) -> SliceColorValuesProxyModel.ColorScale:
        return self._scale

    @staticmethod
    def _check_range(low: float, high: float) -> tuple[float, float]:
        low, high = float(low), float(high)
        if not (math.isfinite(low) and math.isfinite(high)) or low >= high:
            msg = f"Need finite low < high, got low={low}, high={high}"
            raise ValueError(msg)
        return (low, high)

    def set_range(self, low: float, high: float):
        """Set the value range for color mode "range" (values clamp to it)."""
        value_range = self._check_range(low, high)
        if value_range == self._range:
            return
        self._range = value_range
        if self._mode == ColorMode.Range:
            self._emit_slice_changed()

    def get_range(self) -> tuple[float, float] | None:
        """Return the range of color mode "range" (None: not set)."""
        return self._range

    color_mode = core.Property(
        ColorMode,
        get_color_mode,
        set_color_mode,
        notify=color_mode_changed,
        doc="Mode to use for coloring",
    )
    scale = core.Property(
        ColorScale,
        get_scale,
        set_scale,
        notify=scale_changed,
        doc="How values map to colors (min-max or magnitude)",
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
