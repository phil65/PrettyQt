"""Review of the slice proxies that change appearance or behaviour for a slice.

SliceAppearanceProxyModel, SliceChangeFlagsProxyModel, SliceChangeIconSizeProxyModel,
SliceCheckableProxyModel / SliceCheckableTreeProxyModel,
SliceColorCategoriesProxyModel and SliceColorValuesProxyModel.
"""

from typing import Any

from prettyqt import constants, core, gui, itemmodels


def make_table(rows: int = 4) -> gui.StandardItemModel:
    """Two columns: a name, and a right aligned blue number in the edit role."""
    model = gui.StandardItemModel()
    for i in range(rows):
        value = gui.StandardItem()
        value.setData(i * 10, constants.EDIT_ROLE)
        value.setData(constants.ALIGN_RIGHT, constants.ALIGNMENT_ROLE)
        value.setData(gui.QColor("blue"), constants.FOREGROUND_ROLE)
        model.appendRow([gui.StandardItem(f"name{i}"), value])
    model.setHorizontalHeaderLabels(["Name", "Value"])
    return model


class Recorder:
    """Record a model's change signals as plain values (no indexes kept)."""

    def __init__(self, model: core.QAbstractItemModel):
        self.changed: list[tuple[tuple[int, int], tuple[int, int], list[int]]] = []
        self.resets = 0
        self.layouts = 0
        model.dataChanged.connect(self._on_changed)
        model.modelReset.connect(self._on_reset)
        model.layoutChanged.connect(self._on_layout)

    def _on_changed(self, tl: core.ModelIndex, br: core.ModelIndex, roles: Any = ()):
        assert tl.isValid()
        assert br.isValid()
        self.changed.append((
            (tl.row(), tl.column()),
            (br.row(), br.column()),
            [int(getattr(r, "value", r)) for r in roles or ()],
        ))

    def _on_reset(self):
        self.resets += 1

    def _on_layout(self, *_):
        self.layouts += 1


def role_value(role) -> int:
    return int(getattr(role, "value", role))


# SliceAppearanceProxyModel


def test_appearance_only_overrides_the_options_it_was_given():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(background="red", indexer=1)
    proxy.setSourceModel(source)
    index = proxy.index(0, 1)
    assert index.data(constants.BACKGROUND_ROLE) == gui.QColor("red")
    # foreground, alignment and font were not given: the source's values show
    assert index.data(constants.FOREGROUND_ROLE) == gui.QColor("blue")
    assert index.data(constants.ALIGNMENT_ROLE) == constants.ALIGN_RIGHT
    assert index.data(constants.FONT_ROLE) is None
    # outside the slice and in the header nothing changes
    assert proxy.index(0, 0).data(constants.BACKGROUND_ROLE) is None
    assert proxy.headerData(1, constants.HORIZONTAL, constants.BACKGROUND_ROLE) is None
    assert proxy.headerData(1, constants.HORIZONTAL) == "Value"


def test_appearance_override_false_only_fills_missing_values():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(
        foreground="red", background="green", alignment="center", override=False
    )
    proxy.setSourceModel(source)
    assert proxy.index(0, 1).data(constants.FOREGROUND_ROLE) == gui.QColor("blue")
    assert proxy.index(0, 1).data(constants.ALIGNMENT_ROLE) == constants.ALIGN_RIGHT
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE) == gui.QColor("green")
    assert proxy.index(0, 0).data(constants.FOREGROUND_ROLE) == gui.QColor("red")
    assert proxy.index(0, 0).data(constants.ALIGNMENT_ROLE) == constants.ALIGN_CENTER


def test_appearance_setters_signal_the_slice_with_their_role():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(indexer=(slice(1, 3), 1))
    proxy.setSourceModel(source)
    rec = Recorder(proxy)
    notified = []
    proxy.foreground_changed.connect(notified.append)
    proxy.set_foreground("red")
    assert rec.changed == [((1, 1), (2, 1), [role_value(constants.FOREGROUND_ROLE)])]
    assert notified == [gui.QColor("red")]
    proxy.set_foreground("red")  # unchanged: no signals
    assert len(rec.changed) == 1
    assert len(notified) == 1
    proxy.set_background("green")
    proxy.set_font("Courier")
    proxy.set_alignment("right")
    roles = [roles for *_, roles in rec.changed[1:]]
    assert roles == [
        [role_value(constants.BACKGROUND_ROLE)],
        [role_value(constants.FONT_ROLE)],
        [role_value(constants.ALIGNMENT_ROLE)],
    ]
    assert rec.resets == 0
    assert rec.layouts == 0
    assert proxy.index(2, 1).data(constants.FONT_ROLE).family() == "Courier"
    assert proxy.index(3, 1).data(constants.FONT_ROLE) is None
    # unsetting gives the source's value back
    proxy.set_foreground(None)
    assert proxy.index(1, 1).data(constants.FOREGROUND_ROLE) == gui.QColor("blue")


def test_appearance_properties_have_notifiers():
    proxy = itemmodels.SliceAppearanceProxyModel()
    meta = proxy.metaObject()
    for name in (
        "font_value",
        "foreground_value",
        "background_value",
        "alignment_value",
    ):
        prop = meta.property(meta.indexOfProperty(name))
        assert prop.hasNotifySignal(), name


def test_appearance_negative_slice_follows_inserted_columns():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(background="red", indexer=-1)
    proxy.setSourceModel(source)
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE) == gui.QColor("red")
    source.appendColumn([gui.StandardItem("x") for _ in range(4)])
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE) is None
    assert proxy.index(0, 2).data(constants.BACKGROUND_ROLE) == gui.QColor("red")


# SliceChangeFlagsProxyModel


def test_change_flags_only_inside_the_slice():
    source = make_table()
    proxy = itemmodels.SliceChangeFlagsProxyModel(
        indexer=(slice(None, None, 2), 1),
        flags_to_remove=constants.IS_EDITABLE | constants.IS_ENABLED,
        flags_to_add=constants.IS_CHECKABLE,
    )
    proxy.setSourceModel(source)
    for row in range(4):
        for col in range(2):
            flags = proxy.flags(proxy.index(row, col))
            inside = col == 1 and row % 2 == 0
            assert bool(flags & constants.IS_EDITABLE) is not inside
            assert bool(flags & constants.IS_ENABLED) is not inside
            assert bool(flags & constants.IS_CHECKABLE) is inside
            assert flags & constants.IS_SELECTABLE


def test_change_flags_setters_signal_the_slice_without_a_layout_change():
    source = make_table()
    proxy = itemmodels.SliceChangeFlagsProxyModel(indexer=(slice(1, None), 1))
    proxy.setSourceModel(source)
    rec = Recorder(proxy)
    added, removed = [], []
    proxy.flags_to_add_changed.connect(added.append)
    proxy.flags_to_remove_changed.connect(removed.append)
    proxy.set_flags_to_remove(constants.IS_EDITABLE)
    proxy.set_flags_to_remove(constants.IS_EDITABLE)  # unchanged: no signals
    proxy.set_flags_to_add(constants.IS_CHECKABLE)
    assert rec.changed == [((1, 1), (3, 1), []), ((1, 1), (3, 1), [])]
    assert rec.layouts == 0
    assert rec.resets == 0
    assert removed == [constants.IS_EDITABLE]
    assert added == [constants.IS_CHECKABLE]
    meta = proxy.metaObject()
    for name in ("flags_to_add", "flags_to_remove"):
        assert meta.property(meta.indexOfProperty(name)).hasNotifySignal(), name


# SliceChangeIconSizeProxyModel


def make_decorated() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    pixmap = gui.QPixmap(32, 32)
    pixmap.fill(gui.QColor("blue"))
    for color in (gui.QColor("red"), gui.QColor(255, 0, 0, 100)):
        first, second = gui.StandardItem("a"), gui.StandardItem("b")
        first.setData(color, constants.DECORATION_ROLE)
        second.setData(gui.QIcon(pixmap), constants.DECORATION_ROLE)
        model.appendRow([first, second])
    return model


def logical_size(pixmap: gui.QPixmap) -> core.QSize:
    """Pixmap size in device independent pixels (icons render at the screen's dpr)."""
    return pixmap.deviceIndependentSize().toSize()


def test_icon_size_colors_with_alpha_get_their_own_pixmap(qapp):
    source = make_decorated()
    proxy = itemmodels.SliceChangeIconSizeProxyModel(size=(8, 8), indexer=0)
    proxy.setSourceModel(source)
    opaque = proxy.index(0, 0).data(constants.DECORATION_ROLE)
    translucent = proxy.index(1, 0).data(constants.DECORATION_ROLE)
    assert opaque.size() == core.QSize(8, 8)
    assert opaque.toImage().pixelColor(0, 0).alpha() == 255  # noqa: PLR2004
    assert translucent.toImage().pixelColor(0, 0).alpha() == 100  # noqa: PLR2004
    # outside the slice the source's icon is served
    assert isinstance(proxy.index(0, 1).data(constants.DECORATION_ROLE), gui.QIcon)


def test_icon_size_setter_signals_and_takes_size_types(qapp):
    source = make_decorated()
    proxy = itemmodels.SliceChangeIconSizeProxyModel(size=(8, 8), indexer=1)
    proxy.setSourceModel(source)
    pixmap = proxy.index(0, 1).data(constants.DECORATION_ROLE)
    assert logical_size(pixmap) == core.QSize(8, 8)
    rec = Recorder(proxy)
    sizes = []
    proxy.icon_size_changed.connect(sizes.append)
    proxy.set_icon_size((16, 16))
    proxy.set_icon_size(core.QSize(16, 16))  # unchanged: no signals
    assert proxy.get_icon_size() == core.QSize(16, 16)
    assert rec.changed == [((0, 1), (1, 1), [role_value(constants.DECORATION_ROLE)])]
    assert sizes == [core.QSize(16, 16)]
    pixmap = proxy.index(0, 1).data(constants.DECORATION_ROLE)
    assert logical_size(pixmap) == core.QSize(16, 16)
    meta = proxy.metaObject()
    assert meta.property(meta.indexOfProperty("icon_size")).hasNotifySignal()


# SliceCheckableProxyModel / SliceCheckableTreeProxyModel

CHECKED = constants.CheckState.Checked
UNCHECKED = constants.CheckState.Unchecked
PARTIAL = constants.CheckState.PartiallyChecked


def checked_names(proxy) -> list[str]:
    return [
        proxy.index(row, 0).data()
        for row in range(proxy.rowCount())
        if proxy.index(row, 0).data(constants.CHECKSTATE_ROLE) == CHECKED
    ]


def test_checkable_states_follow_rows_when_rows_are_inserted_and_removed():
    source = make_table()
    proxy = itemmodels.SliceCheckableProxyModel(indexer=0)
    proxy.setSourceModel(source)
    assert proxy.setData(proxy.index(2, 0), CHECKED, constants.CHECKSTATE_ROLE)
    assert checked_names(proxy) == ["name2"]
    source.insertRow(0, [gui.StandardItem("new"), gui.StandardItem("x")])
    assert checked_names(proxy) == ["name2"]
    source.removeRow(0)
    source.removeRow(0)
    assert checked_names(proxy) == ["name2"]
    # the checked row goes away: its state does not move to its successor
    source.removeRow(1)
    assert checked_names(proxy) == []
    source.insertRow(1, [gui.StandardItem("other"), gui.StandardItem("x")])
    assert checked_names(proxy) == []


def test_checkable_states_follow_rows_when_the_source_sorts():
    source = make_table()
    proxy = itemmodels.SliceCheckableProxyModel(indexer=0)
    proxy.setSourceModel(source)
    proxy.setData(proxy.index(0, 0), CHECKED, constants.CHECKSTATE_ROLE)
    source.sort(0, constants.DESCENDING)
    assert proxy.index(3, 0).data() == "name0"
    assert checked_names(proxy) == ["name0"]


def test_checkable_states_are_cleared_on_reset():
    source = make_table()
    proxy = itemmodels.SliceCheckableProxyModel(indexer=0)
    proxy.setSourceModel(source)
    proxy.setData(proxy.index(0, 0), CHECKED, constants.CHECKSTATE_ROLE)
    source.clear()
    for i in range(2):
        source.appendRow([gui.StandardItem(f"fresh{i}")])
    assert checked_names(proxy) == []


def test_checkable_signals_and_flags():
    source = make_table()
    proxy = itemmodels.SliceCheckableProxyModel(indexer=(slice(1, None), 0))
    proxy.setSourceModel(source)
    assert not proxy.flags(proxy.index(0, 0)) & constants.IS_CHECKABLE
    assert proxy.flags(proxy.index(1, 0)) & constants.IS_CHECKABLE
    assert not proxy.flags(proxy.index(1, 1)) & constants.IS_CHECKABLE
    assert proxy.index(1, 0).data(constants.CHECKSTATE_ROLE) == UNCHECKED
    assert proxy.index(0, 0).data(constants.CHECKSTATE_ROLE) is None
    rec = Recorder(proxy)
    states = []
    proxy.checkstate_changed.connect(lambda index, checked: states.append(checked))
    proxy.setData(proxy.index(1, 0), 2, constants.CHECKSTATE_ROLE)  # views pass ints
    proxy.setData(proxy.index(1, 0), CHECKED, constants.CHECKSTATE_ROLE)
    proxy.setData(proxy.index(1, 0), UNCHECKED, constants.CHECKSTATE_ROLE)
    assert states == [True, False]
    role = role_value(constants.CHECKSTATE_ROLE)
    assert rec.changed == [((1, 0), (1, 0), [role])] * 2


def make_tree() -> gui.StandardItemModel:
    """Two parents with two children each; column 1 carries children too."""
    model = gui.StandardItemModel()
    for p in range(2):
        parent = [gui.StandardItem(f"p{p}"), gui.StandardItem(f"p{p}b")]
        for c in range(2):
            parent[0].appendRow([gui.StandardItem(f"c{p}{c}"), gui.StandardItem("x")])
        model.appendRow(parent)
    return model


def test_checkable_tree_parent_state_in_a_column_other_than_zero():
    source = make_tree()
    proxy = itemmodels.SliceCheckableTreeProxyModel(indexer=1)
    proxy.setSourceModel(source)
    role = constants.CHECKSTATE_ROLE
    parent = proxy.index(0, 0)
    proxy.setData(proxy.index(0, 1, parent), CHECKED, role)
    assert proxy.index(0, 1).data(role) == PARTIAL
    proxy.setData(proxy.index(1, 1, parent), CHECKED, role)
    assert proxy.index(0, 1).data(role) == CHECKED
    # checking the parent checks its children in the same column
    proxy.setData(proxy.index(1, 1), CHECKED, role)
    assert proxy.index(0, 1, proxy.index(1, 0)).data(role) == CHECKED


def test_checkable_tree_states_follow_rows():
    source = make_tree()
    proxy = itemmodels.SliceCheckableTreeProxyModel(indexer=0)
    proxy.setSourceModel(source)
    role = constants.CHECKSTATE_ROLE
    proxy.setData(proxy.index(1, 0), CHECKED, role)
    source.insertRow(0, [gui.StandardItem("new")])
    assert proxy.index(2, 0).data() == "p1"
    assert proxy.index(2, 0).data(role) == CHECKED
    assert proxy.index(0, 0, proxy.index(2, 0)).data(role) == CHECKED
    assert proxy.index(1, 0).data(role) == UNCHECKED


# SliceColorCategoriesProxyModel


def make_categories(values: list) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for value in values:
        item = gui.StandardItem()
        item.setData(value, constants.DISPLAY_ROLE)
        model.appendRow([item, gui.StandardItem("other")])
    return model


def backgrounds(proxy, column: int = 0) -> list:
    return [
        proxy.index(row, column).data(constants.BACKGROUND_ROLE)
        for row in range(proxy.rowCount())
    ]


def test_color_categories_same_values_same_color():
    source = make_categories(["a", "b", "a", None])
    proxy = itemmodels.SliceColorCategoriesProxyModel(indexer=0)
    proxy.setSourceModel(source)
    a, b, a2, none = backgrounds(proxy)
    assert isinstance(a, gui.QColor)
    assert a == a2
    assert a != b
    assert none is None
    assert backgrounds(proxy, 1) == [None] * 4


def test_color_categories_unhashable_values_do_not_raise():
    source = make_categories([[1, 2], [1, 2], {"x": 1}])
    proxy = itemmodels.SliceColorCategoriesProxyModel()
    proxy.setSourceModel(source)
    first, second, third = backgrounds(proxy)
    assert isinstance(first, gui.QColor)
    assert first == second
    assert first != third


def test_color_categories_setters_signal_the_slice():
    source = make_categories(["a", 1, "1", None])
    proxy = itemmodels.SliceColorCategoriesProxyModel(indexer=0)
    proxy.setSourceModel(source)
    rec = Recorder(proxy)
    notified = []
    proxy.color_none_changed.connect(notified.append)
    proxy.cast_to_str_changed.connect(notified.append)
    proxy.set_none_colored(True)
    proxy.set_none_colored(True)  # unchanged: no signals
    assert isinstance(backgrounds(proxy)[3], gui.QColor)
    proxy.set_cast_to_str(True)
    _, one, one_str, _ = backgrounds(proxy)
    assert one == one_str
    role = role_value(constants.BACKGROUND_ROLE)
    assert rec.changed == [((0, 0), (3, 0), [role])] * 2
    assert rec.layouts == 0
    assert notified == [True, True]
    meta = proxy.metaObject()
    for name in ("color_none", "cast_to_str"):
        assert meta.property(meta.indexOfProperty(name)).hasNotifySignal(), name


# SliceColorValuesProxyModel

LOW = gui.QColor("green")
HIGH = gui.QColor("red")


def make_numbers(values: list, other: Any = 1000) -> gui.StandardItemModel:
    """Column 0: `other` (outside the usual slice), column 1: the values."""
    model = gui.StandardItemModel()
    for value in values:
        first, second = gui.StandardItem(), gui.StandardItem()
        first.setData(other, constants.EDIT_ROLE)
        second.setData(value, constants.EDIT_ROLE)
        model.appendRow([first, second])
    return model


def test_color_values_all_mode_colors_by_the_slice_max():
    source = make_numbers([30, 0, 15])
    proxy = itemmodels.SliceColorValuesProxyModel(
        indexer=1, mode="all", scale="magnitude"
    )
    proxy.setSourceModel(source)
    assert proxy.get_color_mode() == proxy.ColorMode.All
    # the big numbers in column 0 lie outside the slice: they don't set the max
    assert backgrounds(proxy, 1) == [HIGH, LOW, proxy.get_color_for_value(0.5)]
    assert backgrounds(proxy, 0) == [None] * 3
    # the max follows changes of the source
    source.setData(source.index(1, 1), 60, constants.EDIT_ROLE)
    assert backgrounds(proxy, 1)[1] == HIGH
    assert backgrounds(proxy, 1)[0] == proxy.get_color_for_value(0.5)


def test_color_values_negative_values_count_by_their_magnitude():
    source = make_numbers([-30, -15, 0])
    proxy = itemmodels.SliceColorValuesProxyModel(
        indexer=1, mode="all", scale="magnitude"
    )
    proxy.setSourceModel(source)
    assert backgrounds(proxy, 1) == [HIGH, proxy.get_color_for_value(0.5), LOW]


def test_color_values_never_raise_for_odd_values():
    values = [float("nan"), float("inf"), None, "text", 0, 0.0, [1]]
    for mode in ("all", "seen", "visible", "range"):
        source = make_numbers(values)
        proxy = itemmodels.SliceColorValuesProxyModel(indexer=1, mode=mode)
        proxy.setSourceModel(source)
        colors = backgrounds(proxy, 1)
        assert colors[:4] == [None] * 4, mode
        assert colors[6] is None, mode
    # all zeros: no division by zero
    source = make_numbers([0, 0])
    proxy = itemmodels.SliceColorValuesProxyModel(indexer=1, mode="all")
    proxy.setSourceModel(source)
    assert backgrounds(proxy, 1) == [proxy.get_color_for_value(0.5)] * 2
    proxy.set_scale("magnitude")
    assert backgrounds(proxy, 1) == [LOW, LOW]


def test_color_values_visible_mode_without_a_view_colors_like_all():
    source = make_numbers([30, 0, 15])
    for parent in (None, core.QObject()):
        proxy = itemmodels.SliceColorValuesProxyModel(indexer=1, parent=parent)
        proxy.setSourceModel(source)
        assert proxy.get_color_mode() == proxy.ColorMode.Visible
        assert backgrounds(proxy, 1) == [HIGH, LOW, proxy.get_color_for_value(0.5)]
        proxy.setParent(None)


def test_color_values_visible_mode_uses_the_slice_cells_of_the_view(qtbot):
    from prettyqt import widgets

    source = make_numbers([30, 0, 15])
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.setGeometry(0, 0, 600, 400)
    proxy = itemmodels.SliceColorValuesProxyModel(indexer=1, parent=view)
    proxy.setSourceModel(source)
    view.set_model(proxy)
    view.show()
    rec = Recorder(proxy)
    assert backgrounds(proxy, 1) == [HIGH, LOW, proxy.get_color_for_value(0.5)]
    role = role_value(constants.BACKGROUND_ROLE)
    assert rec.changed
    assert all(roles == [role] for *_, roles in rec.changed)


def test_color_values_setters_signal_the_slice():
    source = make_numbers([30, 0])
    proxy = itemmodels.SliceColorValuesProxyModel(indexer=1, mode="all")
    proxy.setSourceModel(source)
    rec = Recorder(proxy)
    notified = []
    proxy.low_color_changed.connect(notified.append)
    proxy.high_color_changed.connect(notified.append)
    proxy.color_mode_changed.connect(notified.append)
    proxy.set_low_color("blue")
    proxy.set_low_color("blue")  # unchanged: no signals
    proxy.set_high_color("yellow")
    proxy.set_color_mode("seen")
    assert notified == [gui.QColor("blue"), gui.QColor("yellow"), proxy.ColorMode.Seen]
    role = role_value(constants.BACKGROUND_ROLE)
    assert rec.changed == [((0, 1), (1, 1), [role])] * 3
    assert backgrounds(proxy, 1)[1] == gui.QColor("blue")
    meta = proxy.metaObject()
    for name in ("low_color", "high_color", "color_mode"):
        assert meta.property(meta.indexOfProperty(name)).hasNotifySignal(), name
