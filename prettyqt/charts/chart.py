from typing import TYPE_CHECKING, Literal

from prettyqt import charts, constants, core, gui, widgets
from prettyqt.utils import bidict, datatypes


ThemeStr = Literal[
    "Light",
    "Blue Cerulean",
    "Dark",
    "Brown Sand",
    "Blue NCS",
    "High Contrast",
    "Blue Icy",
    "Qt",
]

THEMES: bidict[ThemeStr, charts.QChart.ChartTheme] = bidict({
    "Light": charts.QChart.ChartTheme.ChartThemeLight,
    "Blue Cerulean": charts.QChart.ChartTheme.ChartThemeBlueCerulean,
    "Dark": charts.QChart.ChartTheme.ChartThemeDark,
    "Brown Sand": charts.QChart.ChartTheme.ChartThemeBrownSand,
    "Blue NCS": charts.QChart.ChartTheme.ChartThemeBlueNcs,
    "High Contrast": charts.QChart.ChartTheme.ChartThemeHighContrast,
    "Blue Icy": charts.QChart.ChartTheme.ChartThemeBlueIcy,
    "Qt": charts.QChart.ChartTheme.ChartThemeQt,
})


AnimationOptionStr = Literal["none", "grid_axis", "series", "all"]

ANIMATION_OPTIONS: bidict[AnimationOptionStr, charts.QChart.AnimationOption] = bidict(
    none=charts.QChart.AnimationOption.NoAnimation,
    grid_axis=charts.QChart.AnimationOption.GridAxisAnimations,
    series=charts.QChart.AnimationOption.SeriesAnimations,
    all=charts.QChart.AnimationOption.AllAnimations,
)

ChartTypeStr = Literal["undefined", "cartesian", "polar"]

CHART_TYPES: bidict[ChartTypeStr, charts.QChart.ChartType] = bidict(
    undefined=charts.QChart.ChartType.ChartTypeUndefined,
    cartesian=charts.QChart.ChartType.ChartTypeCartesian,
    polar=charts.QChart.ChartType.ChartTypePolar,
)


if TYPE_CHECKING:
    from prettyqt.qt import QtCharts

    _ChartBase = QtCharts.QChart
else:
    _ChartBase = object


class ChartMixin(widgets.GraphicsWidgetMixin, _ChartBase):
    def __init__(self, *args, **kwargs):
        has_theme = "theme" in kwargs
        super().__init__(*args, **kwargs)
        self.max_x: float | None = None
        self.max_y: float | None = None
        self.min_x: float | None = None
        self.min_y: float | None = None
        if not has_theme:
            self.adjust_style_to_palette()
        gui.GuiApplication.styleHints().colorSchemeChanged.connect(
            self.adjust_style_to_palette
        )

    def _get_map(self):
        maps = super()._get_map()
        maps |= {
            "animationOptions": ANIMATION_OPTIONS,
            "theme": THEMES,
        }
        return maps

    def adjust_style_to_palette(self):
        """Adjusts the chart theme to current Palette.

        Checks if palette is dark-ish and applies an appropriate theme to the chart.
        """
        pal = gui.GuiApplication.get_palette()
        style = "Dark" if pal.is_dark() else "Light"
        self.set_theme(style)

    def get_axes(
        self,
        orientation: constants.OrientationStr | constants.Orientation | None = None,
        series: charts.QAbstractSeries | None = None,
    ) -> list[charts.QAbstractAxis]:
        """Get axes of chart.

        Arguments:
            orientation: Orientation of the axes that should get returned.
            series: Series to return axes for. Returns all axes if None.
        """
        if orientation is None:
            orientation = constants.HORIZONTAL | constants.VERTICAL
        return self.axes(constants.ORIENTATION.get_enum_value(orientation), series)

    def _get_value_axes(
        self, orientation: constants.OrientationStr | None = None
    ) -> list[charts.QValueAxis]:
        axes = self.get_axes(orientation) if orientation else self.get_axes()
        return [i for i in axes if isinstance(i, charts.QValueAxis)]

    def reset_boundaries(self):
        """Clear cached axis boundaries so the next zoom re-reads them."""
        self.max_x = None
        self.max_y = None
        self.min_x = None
        self.min_y = None

    def addSeries(self, series: charts.QAbstractSeries):
        super().addSeries(series)
        if not self.isZoomed():  # else the axes have the zoomed range
            self.reset_boundaries()

    def removeSeries(self, series: charts.QAbstractSeries):
        super().removeSeries(series)
        if not self.isZoomed():
            self.reset_boundaries()

    def removeAllSeries(self):
        super().removeAllSeries()
        self.reset_boundaries()

    def addAxis(self, *args, **kwargs):
        super().addAxis(*args, **kwargs)
        self.reset_boundaries()

    def removeAxis(self, axis: charts.QAbstractAxis):
        super().removeAxis(axis)
        self.reset_boundaries()

    def createDefaultAxes(self):
        super().createDefaultAxes()
        self.reset_boundaries()

    def update_boundaries(self):
        """Set new min/max values based on the value axes."""
        if axis_x := self._get_value_axes("horizontal"):
            self.max_x = axis_x[0].max()
            self.min_x = axis_x[0].min()
        else:
            self.min_x = self.max_x = None
        if axis_y := self._get_value_axes("vertical"):
            self.max_y = axis_y[0].max()
            self.min_y = axis_y[0].min()
        else:
            self.min_y = self.max_y = None

    def hide_legend(self):
        self.legend().hide()

    def show_legend(self):
        self.legend().show()

    def get_legend(self) -> charts.Legend:
        return charts.Legend(self.legend())

    def set_legend_alignment(
        self, alignment: constants.SideStr | constants.AlignmentFlag
    ):
        """Set alignment of the chart legend."""
        self.legend().setAlignment(constants.SIDES.get_enum_value(alignment))

    def set_theme(self, theme_name: ThemeStr | charts.QChart.ChartTheme):
        self.setTheme(THEMES.get_enum_value(theme_name))

    def set_margins(self, margins: datatypes.MarginsType):
        margins = datatypes.to_margins(margins)
        self.setMargins(margins)

    def set_animation_options(
        self, option: AnimationOptionStr | charts.QChart.AnimationOption
    ):
        self.setAnimationOptions(ANIMATION_OPTIONS.get_enum_value(option))

    def apply_nice_numbers(self):
        """Adjust both axis to display nice round numbers."""
        for axis in self._get_value_axes():
            axis.applyNiceNumbers()

    def zoom_by_factor(self, factor: float):
        """Zoom in/out by factor (1.0 = no change).

        Make sure that we dont zoom out too far
        """
        if self.min_x is None and self.min_y is None:
            self.update_boundaries()
        self.zoom(factor)
        if (
            (axis_x := self._get_value_axes("horizontal"))
            and self.min_x is not None
            and self.max_x is not None
            and self.min_x < self.max_x
        ):
            if axis_x[0].min() < self.min_x:
                axis_x[0].setMin(self.min_x)
            if axis_x[0].max() > self.max_x:
                axis_x[0].setMax(self.max_x)
        if (
            (axis_y := self._get_value_axes("vertical"))
            and self.min_y is not None
            and self.max_y is not None
            and self.min_y < self.max_y
        ):
            if axis_y[0].max() > self.max_y:
                axis_y[0].setMax(self.max_y)

            # always bottom-align when zooming for now. should perhaps become optional.
            axis_y[0].setMin(self.min_y)

    def get_chart_type(self) -> ChartTypeStr:
        return CHART_TYPES.inverse[self.chartType()]

    def get_margins(self) -> core.Margins:
        return core.Margins(self.margins())

    def get_plot_area(self) -> core.RectF:
        return core.RectF(self.plotArea())

    def get_locale(self) -> core.Locale:
        return core.Locale(self.locale())

    def get_theme(self) -> ThemeStr:
        return THEMES.inverse[self.theme()]

    def get_animation_options(self) -> list[AnimationOptionStr]:
        return ANIMATION_OPTIONS.get_list(self.animationOptions())

    def get_animation_easing_curve(self) -> core.EasingCurve:
        return core.EasingCurve(self.animationEasingCurve())


class Chart(ChartMixin, charts.QChart):
    pass


if __name__ == "__main__":
    app = widgets.app()
    chart = Chart()
    legend = chart.get_legend()
    legend.set_alignment("bottom")
