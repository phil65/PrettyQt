"""Tests for `prettyqt` package."""

import pytest

from prettyqt import constants
from prettyqt.qt import QtCore
from prettyqt.utils import InvalidParamError


charts = pytest.importorskip("prettyqt.charts")


def test_barseries(qtbot):
    series = charts.BarSeries()
    barset = charts.BarSet("Test")
    series.append(barset)
    assert series[0] == barset
    del series[0]
    series.set_labels_position("inside_base")
    with pytest.raises(InvalidParamError):
        series.set_labels_position("test")
    assert series.get_labels_position() == "inside_base"


def test_barcategoryaxis(qtbot):
    obj = QtCore.QObject()
    axis = charts.BarCategoryAxis(obj)
    axis += "a"
    axis += "b"
    assert axis[0] == "a"
    axis["a"] = "c"
    assert list(axis) == ["c", "b"]
    del axis["b"]


def test_boxset(qtbot):
    boxset = charts.BoxSet()
    repr(boxset)
    boxset.get_pen()
    boxset.get_brush()
    boxset["median"] = 1.0
    assert boxset["median"] == 1.0


def test_candlestickset(qtbot):
    candlestickset = charts.CandlestickSet()
    repr(candlestickset)
    candlestickset.get_pen()
    candlestickset.get_brush()


def test_categoryaxis(qtbot):
    axis = charts.CategoryAxis()
    axis += ("a", 2)
    axis += ("b", 4)
    assert len(axis) == 2  # noqa: PLR2004
    assert axis[0] == "a"
    axis["a"] = "c"
    assert list(axis) == ["c", "b"]
    del axis["c"]
    axis.set_labels_position("on_value")
    with pytest.raises(InvalidParamError):
        axis.set_labels_position("test")
    assert axis.get_labels_position() == "on_value"


def test_chart(qtbot):
    chart = charts.Chart()
    chart.hide_legend()
    chart.show_legend()
    chart.set_legend_alignment("right")
    chart.set_theme("Dark")
    chart.set_animation_options("series")


def test_chartview(qtbot, qttester):
    widget = charts.ChartView()
    assert widget.last_mouse_pos is None
    widget.set_rubber_band("click_through")
    assert widget.get_rubber_band() == "click_through"
    assert widget.get_rubber_bands() == ["click_through"]
    combined = (
        charts.QChartView.RubberBand.VerticalRubberBand
        | charts.QChartView.RubberBand.ClickThroughRubberBand
    )
    widget.setRubberBand(combined)
    assert widget.get_rubber_band() == "vertical"
    assert widget.get_rubber_bands() == ["vertical", "click_through"]
    widget.set_rubber_band("rectangle")
    assert widget.get_rubber_band() == "rectangle"
    widget.show()
    widget.get_image()
    qtbot.add_widget(widget)
    qttester.send_keypress(widget, constants.Key.Key_F11)
    # qttester.send_keypress(widget, constants.Key.Key_Minus)
    # qttester.send_keypress(widget, constants.Key.Key_Plus)
    qttester.send_keypress(widget, constants.Key.Key_Left)
    qttester.send_keypress(widget, constants.Key.Key_Right)
    qttester.send_keypress(widget, constants.Key.Key_Up)
    qttester.send_keypress(widget, constants.Key.Key_Down)
    qttester.send_mousepress(widget, constants.MouseButton.RightButton)
    qttester.send_mousemove(widget, delay=100)


def test_legend(qtbot):
    chart = charts.Chart()
    legend = chart.get_legend()
    legend.set_alignment("bottom")
    with pytest.raises(InvalidParamError):
        legend.set_alignment("test")
    assert legend.get_alignment() == "bottom"
    for shape in ("circle", "rotated_rectangle", "triangle", "star", "pentagon"):
        legend.set_marker_shape(shape)
        assert legend.get_marker_shape() == shape
    with pytest.raises(InvalidParamError):
        legend.set_marker_shape("test")
    legend.get_border_color()
    legend.get_color()
    legend.get_label_color()
    legend.get_font()


def test_lineseries(qtbot):
    line = charts.LineSeries()
    line += QtCore.QPointF(1, 1)
    line += QtCore.QPointF(2, 2)
    line[1] = QtCore.QPointF(0, 0)
    line.get_brush()
    line.get_pen()
    del line[1]


def test_datetimeaxis(qtbot):
    axis = charts.DateTimeAxis()
    axis.get_min()
    axis.get_max()


def test_scatterseries(qtbot):
    charts.ScatterSeries()


def test_pieslice(qtbot):
    pieslice = charts.PieSlice()
    repr(pieslice)
    pieslice.set_label_position("inside_tangential")
    with pytest.raises(InvalidParamError):
        pieslice.set_label_position("test")
    assert pieslice.get_label_position() == "inside_tangential"
    pieslice.get_label_font()
    pieslice.get_label_brush()
    pieslice.get_label_color()
    pieslice.get_pen()
    pieslice.get_brush()
    pieslice.get_color()
    pieslice.get_border_color()


def test_polarchart(qtbot):
    chart = charts.PolarChart()
    chart.add_axis(charts.ValueAxis(), "radial")


def test_valueaxis(qtbot):
    axis = charts.ValueAxis()
    axis.set_tick_type("fixed")
    with pytest.raises(InvalidParamError):
        axis.set_tick_type("test")
    assert axis.get_tick_type() == "fixed"
    assert axis.get_alignment() is None
    assert axis.get_orientation() is None
    # assert axis.get_orientation() == "horizontal"
    axis.get_grid_line_color()
    axis.get_grid_line_pen()
    axis.get_line_pen()
    axis.get_line_pen_color()
    axis.get_labels_color()
    axis.get_labels_brush()
    axis.get_labels_font()
    axis.get_title_font()
    axis.get_title_brush()
    axis.get_shades_color()
    axis.get_shades_brush()
    axis.get_shades_pen()
    axis.get_shades_border_color()
    axis.get_minor_grid_line_pen()
    axis.get_minor_grid_line_color()


def test_chart_nice_numbers_with_category_axis(qapp):
    chart = charts.Chart()
    chart.addAxis(charts.QBarCategoryAxis(), constants.AlignmentFlag.AlignBottom)
    chart.addAxis(charts.QValueAxis(), constants.AlignmentFlag.AlignLeft)
    chart.apply_nice_numbers()
    chart.update_boundaries()
    chart.zoom_by_factor(1.1)


def test_chart_zoom_without_update_boundaries(qapp):
    chart = charts.Chart()
    axis_x = charts.ValueAxis()
    axis_x.setRange(0.0, 10.0)
    axis_y = charts.ValueAxis()
    axis_y.setRange(0.0, 20.0)
    chart.addAxis(axis_x, constants.AlignmentFlag.AlignBottom)
    chart.addAxis(axis_y, constants.AlignmentFlag.AlignLeft)
    chart.zoom_by_factor(1.1)
    assert axis_x.max() > 0.0
    assert axis_y.max() > 0.0


def test_chart_zoom_negative_values_and_replaced_data(qapp, qtbot):
    """Zooming must preserve negative y ranges and update limits when data changes."""
    view = charts.ChartView()
    qtbot.addWidget(view)
    chart = view.get_chart()

    def set_points(points):
        chart.removeAllSeries()
        for axis in list(chart.axes()):
            chart.removeAxis(axis)
        series = charts.LineSeries()
        for x, y in points:
            series.append(x, y)
        chart.addSeries(series)
        chart.createDefaultAxes()

    set_points([(0, -10), (10, 10)])
    view.resize(400, 300)
    view.show()
    qapp.processEvents()
    chart.zoom_by_factor(1.1)
    axis_y = chart._get_value_axes("vertical")[0]
    assert axis_y.min() == -10.0  # noqa: PLR2004

    set_points([(0, -10), (10, -5)])
    qapp.processEvents()
    chart.zoom_by_factor(1.1)
    axis_y = chart._get_value_axes("vertical")[0]
    assert axis_y.min() == -10.0  # noqa: PLR2004
    assert axis_y.max() < 0.0

    set_points([(100, 200), (200, 300)])
    qapp.processEvents()
    chart.zoom_by_factor(1.1)
    axis_x = chart._get_value_axes("horizontal")[0]
    axis_y = chart._get_value_axes("vertical")[0]
    assert axis_x.min() >= 100.0  # noqa: PLR2004
    assert axis_x.max() <= 200.0  # noqa: PLR2004
    assert axis_y.min() >= 200.0  # noqa: PLR2004
    assert axis_y.max() <= 300.0  # noqa: PLR2004


def test_chartview_save_as_image_new_file_and_legend_state(qapp, qtbot, tmp_path):
    """save_as_image() must allow new file names and restore legend visibility."""
    from prettyqt import widgets

    qapp.setAttribute(QtCore.Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    out_file = tmp_path / "new_chart.png"
    view = charts.ChartView()
    qtbot.addWidget(view)
    view.resize(300, 200)
    view.show()
    legend = view.get_chart().legend()
    assert legend.isVisible()

    def accept_dialog():
        dlg = qapp.activeModalWidget()
        assert isinstance(dlg, widgets.QFileDialog)
        if dlg.fileMode() != widgets.QFileDialog.FileMode.AnyFile:
            dlg.reject()
            return
        line_edit = dlg.findChild(widgets.QLineEdit)
        assert line_edit is not None
        line_edit.setText(str(out_file))
        dlg.accept()

    QtCore.QTimer.singleShot(50, accept_dialog)
    view.save_as_image()
    assert out_file.exists()
    assert out_file.stat().st_size > 0
    assert legend.isVisible()


def test_chart_zooms_out_after_a_series_was_added(qapp, qtbot):
    view = charts.ChartView()
    qtbot.addWidget(view)
    chart = view.get_chart()

    def add_series(points):
        series = charts.LineSeries()
        for x, y in points:
            series.append(x, y)
        chart.addSeries(series)
        return series

    add_series([(0, -10), (10, 10)])
    chart.createDefaultAxes()
    view.resize(400, 300)
    view.show()
    qapp.processEvents()
    chart.zoom_by_factor(1.5)
    second = add_series([(1, 1), (2, 2)])
    for axis in chart.axes():
        second.attachAxis(axis)
    for _ in range(6):
        chart.zoom_by_factor(0.7)
    axes = [chart._get_value_axes(i)[0] for i in ("horizontal", "vertical")]
    assert [(axis.min(), axis.max()) for axis in axes] == [(0, 10), (-10, 10)]
