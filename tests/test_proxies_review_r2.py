"""Review of the reshaping / recomputing proxies (batch R2).

ColumnJoinerProxyModel, ColumnOrderProxyModel, TableToListProxyModel, BinsProxyModel
and RankProxyModel.

Exceptions in data() are tested by calling `proxy.data()` from Python: through
`QModelIndex.data()` an exception escaping a Python override aborts the process on
PyQt6.
"""

from prettyqt import constants, core, gui, itemmodels


def make_table(rows: int = 3, columns: int = 3) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(rows):
        model.appendRow([gui.StandardItem(f"{row}{col}") for col in range(columns)])
    model.setHorizontalHeaderLabels([f"h{col}" for col in range(columns)])
    return model


def make_tree() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(2):
        parent = gui.StandardItem(f"p{row}")
        parent.appendRow([gui.StandardItem(f"c{row}0"), gui.StandardItem(f"c{row}1")])
        parent.appendRow([gui.StandardItem(f"d{row}0"), gui.StandardItem(f"d{row}1")])
        model.appendRow([parent, gui.StandardItem(f"q{row}")])
    model.setHorizontalHeaderLabels(["h0", "h1"])
    return model


def record_data_changed(model) -> list[tuple]:
    """Record dataChanged as (parent data, top, left, bottom, right)."""
    calls = []

    def on_changed(top_left, bottom_right, roles=()):
        assert top_left.isValid()
        assert bottom_right.isValid()
        calls.append((
            top_left.parent().data(),
            top_left.row(),
            top_left.column(),
            bottom_right.row(),
            bottom_right.column(),
        ))

    model.dataChanged.connect(on_changed)
    return calls


def column(model, col: int, parent: core.ModelIndex | None = None) -> list:
    parent = parent or core.ModelIndex()
    return [
        model.data(model.index(row, col, parent)) for row in range(model.rowCount(parent))
    ]


def headers(model) -> list:
    return [
        model.headerData(i, constants.HORIZONTAL, constants.DISPLAY_ROLE)
        for i in range(model.columnCount())
    ]


# ColumnJoinerProxyModel


def make_joiner(source, formatter="{0}-{1}"):
    proxy = itemmodels.ColumnJoinerProxyModel()
    proxy.setSourceModel(source)
    proxy.add_mapping(header="J", formatter=formatter)
    return proxy


def test_joiner_formatter_referencing_joined_or_missing_column_is_empty():
    source = make_table()
    # column 3 is the joined column itself, column 9 does not exist
    proxy = make_joiner(source, "{3}")
    proxy.add_mapping(header="K", formatter="a{9}b")
    assert proxy.data(proxy.index(0, 3)) == ""
    assert proxy.data(proxy.index(0, 4)) == "ab"


def test_joiner_formatter_values_are_not_substituted_again():
    source = make_table()
    source.setData(source.index(0, 0), "{1}")
    source.setData(source.index(0, 1), "{0}")
    proxy = make_joiner(source, "{0}{1}")
    assert proxy.data(proxy.index(0, 3)) == "{1}{0}"


def test_joiner_bad_formatters_do_not_raise():
    source = make_table()
    proxy = make_joiner(source, "{name}")

    def broken(index):
        raise RuntimeError("broken formatter")

    proxy.add_mapping(header="K", formatter=broken)
    assert proxy.data(proxy.index(0, 3)) == ""
    assert proxy.data(proxy.index(0, 4)) is None


def test_joiner_formatter_supports_format_spec():
    source = make_table()
    proxy = make_joiner(source, "[{0:>4}]")
    assert proxy.data(proxy.index(1, 3)) == "[  10]"


def test_joiner_joined_cells_have_no_children(qtmodeltester):
    for source in (make_table(), make_tree()):
        proxy = make_joiner(source)
        joined = proxy.index(0, source.columnCount())
        assert joined.isValid()
        assert proxy.rowCount(joined) == 0
        assert not proxy.hasChildren(joined)
        assert not proxy.index(0, 0, joined).isValid()
        assert proxy.parent(joined) == core.ModelIndex()
        qtmodeltester.check(proxy, force_py=True)


def test_joiner_tree_joined_cells_of_children():
    source = make_tree()
    proxy = make_joiner(source, "{1}/{0}")
    parent = proxy.index(1, 0)
    assert column(proxy, 2, parent) == ["c11/c10", "d11/d10"]
    child = proxy.index(1, 2, parent)
    assert proxy.parent(child) == parent


def test_joiner_source_data_change_updates_joined_column(qtmodeltester):
    source = make_table()
    proxy = make_joiner(source)
    qtmodeltester.check(proxy, force_py=True)
    calls = record_data_changed(proxy)
    source.setData(source.index(1, 0), "X")
    assert (None, 1, 3, 1, 3) in calls
    assert proxy.data(proxy.index(1, 3)) == "X-11"


def test_joiner_tree_source_data_change_updates_joined_column():
    source = make_tree()
    proxy = make_joiner(source)
    calls = record_data_changed(proxy)
    source.setData(source.index(1, 1, source.index(0, 0)), "Y")
    assert ("p0", 1, 2, 1, 2) in calls


def test_joiner_source_structure_changes(qtmodeltester):
    source = make_table()
    proxy = make_joiner(source)
    qtmodeltester.check(proxy, force_py=True)
    source.insertColumn(1)
    assert headers(proxy) == ["h0", 2, "h1", "h2", "J"]
    source.removeColumn(1)
    source.appendRow([gui.StandardItem("a"), gui.StandardItem("b")])
    source.removeRow(0)
    assert column(proxy, 3) == ["10-11", "20-21", "a-b"]
    proxy.setSourceModel(None)
    assert proxy.columnCount() == 0
    assert proxy.data(proxy.index(0, 0)) is None
