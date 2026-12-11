"""Owner decisions of review batch U1 (item models, proxies, ObjectMixin)."""

from prettyqt import constants, gui, itemmodels, widgets


# SliceDisplayTextProxyModel: int default format


def test_display_text_int_default_format_is_plain_int():
    source = gui.StandardItemModel.from_dict(dict(a=[1.5, 2.5], b=[1, 2]))
    proxy = itemmodels.SliceDisplayTextProxyModel()
    proxy.setSourceModel(source)
    assert proxy.get_int_format() == "{:d}"
    assert proxy.index(0, 1).data() == "1"
    assert proxy.index(0, 0).data() == "1.5000"


def test_proxifier_set_format_int_default(qtbot):
    table = widgets.TableView()
    qtbot.add_widget(table)
    table.set_model(gui.StandardItemModel.from_dict(dict(a=[1.5], b=[3])))
    proxy = table.proxifier[:, :].set_format()
    assert proxy.get_int_format() == "{:d}"
    assert proxy.get_float_format() == "{:.4f}"
    assert table.model().index(0, 1).data() == "3"


# SliceToMarkdownProxyModel: pass roles it does not fold into the text


def test_markdown_passes_unfolded_roles_through():
    source = gui.StandardItemModel()
    item = gui.StandardItem("x")
    item.setToolTip("tip")
    item.setData("edit", constants.EDIT_ROLE)  # StandardItem: same as display
    item.setData("user", constants.USER_ROLE + 1)
    item.setData(5, constants.SORT_ROLE)
    item.setCheckState(constants.CheckState.Checked)
    item.setForeground(gui.QColor("red"))
    item.setBackground(gui.QColor("blue"))
    item.setFont(gui.QFont())
    source.appendRow([item])
    proxy = itemmodels.SliceToMarkdownProxyModel()
    proxy.setSourceModel(source)
    index = proxy.index(0, 0)
    assert index.data(constants.TOOLTIP_ROLE) == "tip"
    assert index.data(constants.EDIT_ROLE) == "edit"
    assert index.data(constants.USER_ROLE + 1) == "user"
    assert index.data(constants.SORT_ROLE) == 5  # noqa: PLR2004
    # folded into the markdown text
    for role in (
        constants.FONT_ROLE,
        constants.FOREGROUND_ROLE,
        constants.BACKGROUND_ROLE,
        constants.CHECKSTATE_ROLE,
    ):
        assert index.data(role) is None
    assert index.data() == '☑ <span style="color:#ff0000">edit</span>'


# SliceColorValuesProxyModel: scale and range


def numbers(values: list) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for value in values:
        item = gui.StandardItem()
        item.setData(value, constants.EDIT_ROLE)
        model.appendRow([item])
    return model


def colors_of(proxy) -> list:
    return [
        proxy.index(row, 0).data(constants.BACKGROUND_ROLE)
        for row in range(proxy.rowCount())
    ]


def test_color_values_minmax_is_the_default_scale():
    proxy = itemmodels.SliceColorValuesProxyModel(mode="all")
    source = numbers([10, 20, 30])
    proxy.setSourceModel(source)
    assert proxy.get_scale() == proxy.ColorScale.MinMax
    low, high = proxy.get_low_color(), proxy.get_high_color()
    assert colors_of(proxy) == [low, proxy.get_color_for_value(0.5), high]


def test_color_values_minmax_keeps_signs():
    proxy = itemmodels.SliceColorValuesProxyModel(mode="all", scale="minmax")
    source = numbers([-30, 0, 30])
    proxy.setSourceModel(source)
    low, high = proxy.get_low_color(), proxy.get_high_color()
    assert colors_of(proxy) == [low, proxy.get_color_for_value(0.5), high]


def test_color_values_magnitude_scale():
    proxy = itemmodels.SliceColorValuesProxyModel(mode="all", scale="magnitude")
    source = numbers([-30, -15, 0])
    proxy.setSourceModel(source)
    low, high = proxy.get_low_color(), proxy.get_high_color()
    assert colors_of(proxy) == [high, proxy.get_color_for_value(0.5), low]


def test_color_values_minmax_equal_values_get_the_middle_color():
    for mode in ("all", "seen", "visible"):
        proxy = itemmodels.SliceColorValuesProxyModel(mode=mode)
        source = numbers([5, 5])
        proxy.setSourceModel(source)
        assert colors_of(proxy) == [proxy.get_color_for_value(0.5)] * 2, mode


def test_color_values_seen_mode_tracks_min_and_max():
    proxy = itemmodels.SliceColorValuesProxyModel(mode="seen")
    source = numbers([10, 20, 30, 0])
    proxy.setSourceModel(source)
    changed = []
    proxy.dataChanged.connect(lambda *args: changed.append(args))
    mid = proxy.get_color_for_value(0.5)
    assert proxy.index(0, 0).data(constants.BACKGROUND_ROLE) == mid  # only 10 seen
    assert proxy.index(1, 0).data(constants.BACKGROUND_ROLE) == proxy.get_high_color()
    assert proxy.index(0, 0).data(constants.BACKGROUND_ROLE) == proxy.get_low_color()
    changed.clear()
    proxy.index(3, 0).data(constants.BACKGROUND_ROLE)  # new minimum
    assert changed  # the others got relatively higher
    assert proxy.index(0, 0).data(constants.BACKGROUND_ROLE) == (
        proxy.get_color_for_value(0.5)
    )


def test_color_values_all_mode_cache_follows_source_changes():
    source = numbers([10, 20, 30])
    proxy = itemmodels.SliceColorValuesProxyModel(mode="all")
    proxy.setSourceModel(source)
    assert colors_of(proxy)[0] == proxy.get_low_color()
    source.setData(source.index(2, 0), 0, constants.EDIT_ROLE)  # new min 0, max 20
    assert colors_of(proxy) == [
        proxy.get_color_for_value(0.5),
        proxy.get_high_color(),
        proxy.get_low_color(),
    ]


def test_color_values_set_scale_signals(qtbot):
    proxy = itemmodels.SliceColorValuesProxyModel(mode="all")
    source = numbers([-30, 0, 30])
    proxy.setSourceModel(source)
    notified = []
    proxy.scale_changed.connect(notified.append)
    with qtbot.wait_signal(proxy.dataChanged):
        proxy.set_scale("magnitude")
    proxy.set_scale("magnitude")  # unchanged: no signal
    assert notified == [proxy.ColorScale.Magnitude]
    high = proxy.get_high_color()
    assert colors_of(proxy) == [high, proxy.get_low_color(), high]
    assert proxy.property("scale") == proxy.ColorScale.Magnitude
    meta = proxy.metaObject()
    assert meta.property(meta.indexOfProperty("scale")).hasNotifySignal()


def test_color_values_range_mode_clamps_to_the_range():
    proxy = itemmodels.SliceColorValuesProxyModel(mode="range")
    source = numbers([-10, 0, 50, 100, 200])
    proxy.setSourceModel(source)
    assert proxy.get_range() is None
    assert colors_of(proxy) == [None] * 5  # no range set yet
    proxy.set_range(0, 100)
    assert proxy.get_range() == (0.0, 100.0)
    low, high = proxy.get_low_color(), proxy.get_high_color()
    mid = proxy.get_color_for_value(0.5)
    assert colors_of(proxy) == [low, low, mid, high, high]
    proxy.set_scale("magnitude")  # -10 -> 10
    assert colors_of(proxy)[0] == proxy.get_color_for_value(0.1)


def test_color_values_set_range_validates():
    import pytest

    proxy = itemmodels.SliceColorValuesProxyModel()
    with pytest.raises(ValueError, match="low"):
        proxy.set_range(5, 5)
    proxy = itemmodels.SliceColorValuesProxyModel(mode="range", value_range=(1, 3))
    assert proxy.get_range() == (1.0, 3.0)


def test_proxifier_color_values_passes_scale(qtbot):
    table = widgets.TableView()
    qtbot.add_widget(table)
    table.set_model(numbers([1, 2]))
    proxy = table.proxifier[:, :].color_values(scale="magnitude")
    assert proxy.get_scale() == proxy.ColorScale.Magnitude


# ObjectMixin: every QObject wrapper is truthy


def test_empty_qobject_wrappers_are_truthy(qtbot):
    from prettyqt import core

    table = widgets.TableView()
    qtbot.add_widget(table)
    combo = widgets.ComboBox()
    qtbot.add_widget(combo)
    tabs = widgets.TabWidget()
    qtbot.add_widget(tabs)
    layout = widgets.HBoxLayout()
    menu = widgets.Menu()
    splitter = widgets.Splitter()
    qtbot.add_widget(splitter)
    model = gui.StandardItemModel()
    for obj in (table, combo, tabs, layout, menu, splitter, model, core.Object()):
        assert bool(obj) is True, type(obj).__name__


def test_button_truth_value_is_still_its_check_state(qtbot):
    button = widgets.CheckBox()
    qtbot.add_widget(button)
    assert not button
    button.setChecked(True)
    assert button


def test_layout_item_get_item_returns_empty_layouts():
    outer = widgets.VBoxLayout()
    inner = widgets.HBoxLayout()
    outer.addLayout(inner)
    item = outer.itemAt(0)
    assert item.get_item() is inner


def test_main_window_set_widget_accepts_empty_views(qtbot):
    window = widgets.MainWindow()
    qtbot.add_widget(window)
    view = widgets.ListView()
    window.set_widget(view)
    assert window.centralWidget() is view
