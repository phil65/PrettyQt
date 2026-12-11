"""Review of the last proxy batch (S).

AppearanceProxyModel, ChangeHeadersProxyModel, HighlightMouseProxyModel,
LinkedSelectionModel and ProxyMapper.
"""

from typing import Any

from prettyqt import constants, core, gui, itemmodels


def make_table(rows: int = 3, columns: int = 2) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(rows):
        model.appendRow([gui.StandardItem(f"{row}{col}") for col in range(columns)])
    model.setHorizontalHeaderLabels([f"h{col}" for col in range(columns)])
    return model


def role_value(role) -> int:
    return int(getattr(role, "value", role))


class Recorder:
    """Record dataChanged / resets / layout changes as plain values."""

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
            [role_value(r) for r in roles or ()],
        ))

    def _on_reset(self):
        self.resets += 1

    def _on_layout(self, *_):
        self.layouts += 1


# AppearanceProxyModel


def backgrounds(proxy) -> list:
    return [
        proxy.data(proxy.index(row, 0), constants.BACKGROUND_ROLE)
        for row in range(proxy.rowCount())
    ]


def test_appearance_overrides_follow_their_rows():
    model = make_table()
    proxy = itemmodels.AppearanceProxyModel()
    proxy.setSourceModel(model)
    red = gui.QColor("red")
    assert proxy.setData(proxy.index(1, 0), red, constants.BACKGROUND_ROLE)
    model.insertRow(0, [gui.StandardItem("new"), gui.StandardItem("new")])
    assert backgrounds(proxy) == [None, None, red, None]
    model.removeRows(1, 2)  # removes rows "0" and "1" (the red one)
    assert backgrounds(proxy) == [None, None]
    assert proxy.setData(proxy.index(1, 0), red, constants.BACKGROUND_ROLE)
    model.sort(0, constants.ASCENDING)  # rows "new", "20" -> "20", "new"
    assert backgrounds(proxy) == [red, None]


def test_appearance_set_data_signals_the_role():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table()  # PySide6 deletes an unreferenced source model
    proxy.setSourceModel(model)
    rec = Recorder(proxy)
    proxy.setData(proxy.index(1, 1), gui.QFont("Arial"), constants.FONT_ROLE)
    assert rec.changed == [((1, 1), (1, 1), [role_value(constants.FONT_ROLE)])]


def test_appearance_none_removes_the_override():
    model = make_table()
    model.setData(model.index(0, 0), gui.QColor("blue"), constants.FOREGROUND_ROLE)
    proxy = itemmodels.AppearanceProxyModel()
    proxy.setSourceModel(model)
    index = proxy.index(0, 0)
    proxy.setData(index, gui.QColor("red"), constants.FOREGROUND_ROLE)
    assert proxy.data(index, constants.FOREGROUND_ROLE) == gui.QColor("red")
    assert proxy.setData(index, None, constants.FOREGROUND_ROLE)
    assert proxy.data(index, constants.FOREGROUND_ROLE) == gui.QColor("blue")


def test_appearance_reading_does_not_grow_the_store():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table(rows=20)
    proxy.setSourceModel(model)
    for row in range(20):
        for role in (constants.FONT_ROLE, constants.BACKGROUND_ROLE):
            proxy.data(proxy.index(row, 0), role)
    assert len(proxy._overrides._states) == 0


def test_appearance_invalid_index_is_rejected():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table()
    proxy.setSourceModel(model)
    assert not proxy.setData(core.ModelIndex(), gui.QColor("red"), constants.FONT_ROLE)


def test_appearance_defaults_signal_the_role_and_skip_empty_models():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table()
    proxy.setSourceModel(model)
    rec = Recorder(proxy)
    proxy.set_background_default("green")
    assert rec.changed == [((0, 0), (2, 1), [role_value(constants.BACKGROUND_ROLE)])]
    empty = itemmodels.AppearanceProxyModel()
    empty_model = gui.StandardItemModel()
    empty.setSourceModel(empty_model)
    rec = Recorder(empty)  # asserts valid indexes
    empty.set_font_default("Arial")
    assert rec.changed == []


def test_appearance_override_wins_over_default():
    proxy = itemmodels.AppearanceProxyModel(alignment_default=constants.ALIGN_RIGHT)
    model = make_table()
    proxy.setSourceModel(model)
    index = proxy.index(0, 0)
    proxy.setData(index, constants.ALIGN_LEFT, constants.ALIGNMENT_ROLE)
    assert proxy.data(index, constants.ALIGNMENT_ROLE) == constants.ALIGN_LEFT
    assert proxy.data(proxy.index(1, 0), constants.ALIGNMENT_ROLE) == (
        constants.ALIGN_RIGHT
    )


# ChangeHeadersProxyModel


def headers(proxy, orientation=constants.HORIZONTAL) -> list:
    count = (
        proxy.columnCount() if orientation == constants.HORIZONTAL else proxy.rowCount()
    )
    return [proxy.headerData(i, orientation) for i in range(count)]


def record_headers(model) -> list[tuple[int, int, int]]:
    calls = []
    model.headerDataChanged.connect(
        lambda orientation, first, last: calls.append((
            role_value(orientation),
            first,
            last,
        ))
    )
    return calls


H = role_value(constants.HORIZONTAL)
V = role_value(constants.VERTICAL)


def test_change_headers_via_proxifier(qtbot):
    from prettyqt import widgets

    table = widgets.TableView()
    qtbot.addWidget(table)
    table.set_model(make_table())
    proxy = table.proxifier.change_headers(["X", "Y"])
    assert headers(proxy) == ["X", "Y"]


def test_change_headers_wrong_list_length_raises_before_qt(qtbot):
    import pytest

    model = make_table()
    with pytest.raises(ValueError, match="same length"):
        itemmodels.ChangeHeadersProxyModel(["X"], source_model=model)


def test_change_headers_follow_inserted_and_removed_columns():
    model = make_table(columns=3)
    proxy = itemmodels.ChangeHeadersProxyModel({1: "B"})
    proxy.setSourceModel(model)
    model.insertColumn(0, [gui.StandardItem("n") for _ in range(3)])
    model.setHorizontalHeaderItem(0, gui.StandardItem("new"))
    assert headers(proxy) == ["new", "h0", "B", "h2"]
    model.removeColumns(0, 2)
    assert headers(proxy) == ["B", "h2"]
    model.removeColumn(0)
    assert headers(proxy) == ["h2"]


def test_change_headers_list_follows_inserted_columns():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel(["X", "Y"])
    proxy.setSourceModel(model)
    model.insertColumn(1, [gui.StandardItem("n") for _ in range(3)])
    model.setHorizontalHeaderItem(1, gui.StandardItem("new"))
    assert headers(proxy) == ["X", "new", "Y"]


def test_change_headers_follow_moved_rows():
    model = core.StringListModel(["a", "b", "c"])
    proxy = itemmodels.ChangeHeadersProxyModel({0: "A"}, orientation=constants.VERTICAL)
    proxy.setSourceModel(model)
    root = core.ModelIndex()
    assert model.moveRow(root, 0, root, 3)  # first row to the end
    assert headers(proxy, constants.VERTICAL) == [1, 2, "A"]
    assert model.moveRow(root, 2, root, 1)  # and back to the middle
    assert headers(proxy, constants.VERTICAL) == [1, "A", 3]


def test_change_headers_vertical_follow_sorted_rows():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel(
        {0: "first"}, orientation=constants.VERTICAL
    )
    proxy.setSourceModel(model)
    model.sort(0, constants.DESCENDING)  # row "00" goes to the end
    assert proxy.headerData(2, constants.VERTICAL) == "first"
    assert proxy.headerData(0, constants.VERTICAL) != "first"


def test_change_headers_child_rows_do_not_shift_vertical_headers():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel(
        {1: "second"}, orientation=constants.VERTICAL
    )
    proxy.setSourceModel(model)
    model.item(0, 0).insertRow(0, [gui.StandardItem("child")])
    assert proxy.headerData(1, constants.VERTICAL) == "second"


def test_change_headers_set_header_data_updates_the_override():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel({0: "A"})
    proxy.setSourceModel(model)
    calls = record_headers(proxy)
    assert proxy.setHeaderData(0, constants.HORIZONTAL, "Z")
    assert headers(proxy) == ["Z", "h1"]
    assert calls == [(H, 0, 0)]
    assert proxy.setHeaderData(1, constants.HORIZONTAL, "src")  # not overridden
    assert model.headerData(1, constants.HORIZONTAL) == "src"
    assert not proxy.setHeaderData(99, constants.HORIZONTAL, "Q")


def test_change_headers_set_header_signals_instead_of_reset():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel({0: "A"})
    proxy.setSourceModel(model)
    rec = Recorder(proxy)
    calls = record_headers(proxy)
    proxy.set_header({1: "B"})
    assert rec.resets == 0
    assert calls == [(H, 0, 1)]
    assert headers(proxy) == ["h0", "B"]


def test_change_headers_property_keeps_orientation_and_role():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel(
        {0: "first"}, orientation=constants.VERTICAL, role=constants.TOOLTIP_ROLE
    )
    proxy.setSourceModel(model)
    proxy.header = {0: "one"}
    assert proxy.headerData(0, constants.VERTICAL, constants.TOOLTIP_ROLE) == "one"
    assert proxy.headerData(0, constants.HORIZONTAL) == "h0"


def test_change_headers_out_of_range_sections():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel(["X", "Y"])
    proxy.setSourceModel(model)
    for section in (-1, 2, 1000):
        proxy.headerData(section, constants.HORIZONTAL)
        proxy.headerData(section, constants.VERTICAL)


def test_change_headers_layout_change_keeps_unmoved_list_and_unknown_sections():
    model = make_table()
    proxy = itemmodels.ChangeHeadersProxyModel(["X", "Y"])
    proxy.setSourceModel(model)
    model.sort(0, constants.DESCENDING)
    assert proxy.get_header() == ["X", "Y"]
    vertical = itemmodels.ChangeHeadersProxyModel(
        {0: "first", 10: "far"}, orientation=constants.VERTICAL
    )
    vertical.setSourceModel(model)
    model.sort(0, constants.ASCENDING)
    assert vertical.get_header() == {2: "first", 10: "far"}
