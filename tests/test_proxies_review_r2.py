"""Review of the reshaping / recomputing proxies (batch R2).

ColumnJoinerProxyModel, ColumnOrderProxyModel, TableToListProxyModel, BinsProxyModel
and RankProxyModel.

Exceptions in data() are tested by calling `proxy.data()` from Python: through
`QModelIndex.data()` an exception escaping a Python override aborts the process on
PyQt6.
"""

from fractions import Fraction
import math
from unittest import mock

import pytest

from prettyqt import constants, core, gui, itemmodels
from prettyqt.itemmodels.proxies.binsproxymodel import BinsProxyModel
from prettyqt.itemmodels.proxies.rankproxymodel import RankProxyModel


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


# ColumnOrderProxyModel


def make_order(source, order):
    proxy = itemmodels.ColumnOrderProxyModel(order)
    proxy.setSourceModel(source)
    return proxy


def test_order_data_changed_is_mapped(qtmodeltester):
    source = make_table(3, 4)
    proxy = make_order(source, [2, 0])
    qtmodeltester.check(proxy, force_py=True)
    calls = record_data_changed(proxy)
    source.dataChanged.emit(source.index(0, 0), source.index(1, 3), [])
    assert calls == [(None, 0, 0, 1, 1)]
    calls.clear()
    # only a hidden column changed
    source.setData(source.index(0, 1), "x")
    assert calls == []
    source.setData(source.index(2, 2), "y")
    assert calls == [(None, 2, 0, 2, 0)]


def test_order_follows_source_column_inserts_and_removes(qtmodeltester):
    source = make_table(3, 4)
    proxy = make_order(source, [2, 0])
    qtmodeltester.check(proxy, force_py=True)
    source.insertColumn(1)
    assert headers(proxy) == ["h2", "h0"]
    assert proxy.get_column_order() == [3, 0]
    source.insertColumn(0)
    assert headers(proxy) == ["h2", "h0"]
    source.removeColumns(0, 2)  # the first inserted column and h0
    assert headers(proxy) == ["h2"]
    assert proxy.get_column_order() == [2]
    assert column(proxy, 0) == ["02", "12", "22"]


def test_order_follows_source_column_moves(qtmodeltester):
    source = make_table(2, 4)
    proxy = make_order(source, [3, 1])
    qtmodeltester.check(proxy, force_py=True)
    source.moveColumn(core.ModelIndex(), 3, core.ModelIndex(), 0)
    assert headers(proxy) == ["h3", "h1"]
    assert column(proxy, 1) == ["01", "11"]


def test_order_columns_appear_when_source_gets_them(qtmodeltester):
    source = gui.StandardItemModel()
    proxy = make_order(source, [1, 0])
    qtmodeltester.check(proxy, force_py=True)
    assert proxy.columnCount() == 0
    source.appendRow([gui.StandardItem("a"), gui.StandardItem("b")])
    assert [proxy.data(proxy.index(0, i)) for i in range(proxy.columnCount())] == [
        "b",
        "a",
    ]


def test_order_ignores_missing_columns(qtmodeltester):
    source = make_table(2, 2)
    proxy = make_order(source, [5, 1, 0])
    assert headers(proxy) == ["h1", "h0"]
    qtmodeltester.check(proxy, force_py=True)


def test_order_tree_row_signals_use_proxy_parent(qtmodeltester):
    source = make_tree()
    proxy = make_order(source, [1, 0])
    qtmodeltester.check(proxy, force_py=True)
    parent = source.item(0)
    parent.appendRow([gui.StandardItem("e00"), gui.StandardItem("e01")])
    proxy_parent = proxy.index(0, 0)
    assert column(proxy, 0, proxy_parent) == ["c01", "d01", "e01"]
    parent.removeRow(0)
    assert column(proxy, 1, proxy_parent) == ["d00", "e00"]
    calls = record_data_changed(proxy)
    source.setData(source.index(0, 0, source.index(0, 0)), "z")
    assert calls == [("q0", 0, 1, 0, 1)]


def test_order_persistent_indexes_follow_source_sort(qtmodeltester):
    source = make_table(3, 3)
    source.setData(source.index(0, 2), "zz")
    proxy = make_order(source, [2, 1])
    qtmodeltester.check(proxy, force_py=True)
    persistent = core.PersistentModelIndex(proxy.index(0, 1))
    source.sort(2, constants.DESCENDING)
    assert column(proxy, 0) == ["zz", "22", "12"]
    assert persistent.isValid()
    assert (persistent.row(), persistent.column()) == (0, 1)
    assert persistent.data() == "01"


def test_order_header_data_changed_is_mapped():
    source = make_table(2, 3)
    proxy = make_order(source, [2, 0])
    calls = []
    proxy.headerDataChanged.connect(lambda *args: calls.append(args[1:]))
    source.setHorizontalHeaderItem(2, gui.StandardItem("new"))
    assert calls == [(0, 0)]
    assert headers(proxy) == ["new", "h0"]


def test_order_set_source_model_none_and_reset(qtmodeltester):
    source = make_table(2, 3)
    proxy = make_order(source, ["h2", "h0"])
    assert proxy.get_column_order() == [2, 0]
    qtmodeltester.check(proxy, force_py=True)
    source.clear()
    assert proxy.columnCount() == 0
    proxy.setSourceModel(None)
    assert proxy.columnCount() == 0
    proxy.set_column_order(["h1"])
    proxy.setSourceModel(make_table(2, 3))
    assert headers(proxy) == ["h1"]


def selection_ranges(selection) -> list[tuple]:
    return sorted(
        (r.parent().data(), r.top(), r.left(), r.bottom(), r.right()) for r in selection
    )


def test_order_maps_selections():
    source = make_table(3, 4)
    proxy = make_order(source, [3, 1, 2])
    source_selection = core.QItemSelection(source.index(0, 0), source.index(1, 2))
    selection = proxy.mapSelectionFromSource(source_selection)
    assert selection_ranges(selection) == [(None, 0, 1, 1, 2)]
    proxy_selection = core.QItemSelection(proxy.index(1, 0), proxy.index(2, 1))
    selection = proxy.mapSelectionToSource(proxy_selection)
    assert selection_ranges(selection) == [(None, 1, 1, 2, 1), (None, 1, 3, 2, 3)]
    tree = make_tree()
    proxy = make_order(tree, [1, 0])
    parent = tree.index(1, 0)
    source_selection = core.QItemSelection(
        tree.index(0, 0, parent), tree.index(1, 1, parent)
    )
    selection = proxy.mapSelectionFromSource(source_selection)
    # the proxy parent is proxy column 0, which shows source column 1
    assert selection_ranges(selection) == [("q1", 0, 0, 1, 1)]


# TableToListProxyModel


def make_to_list(source):
    proxy = itemmodels.TableToListProxyModel()
    proxy.setSourceModel(source)
    return proxy


def test_to_list_maps_every_cell(qtmodeltester):
    source = make_table(3, 2)
    proxy = make_to_list(source)
    qtmodeltester.check(proxy, force_py=True)
    assert column(proxy, 0) == ["00", "01", "10", "11", "20", "21"]
    for row in range(3):
        for col in range(2):
            source_index = source.index(row, col)
            proxy_index = proxy.mapFromSource(source_index)
            assert proxy_index.row() == row * 2 + col
            assert proxy.mapToSource(proxy_index) == source_index
    labels = [
        proxy.headerData(i, constants.VERTICAL, constants.DISPLAY_ROLE)
        for i in range(proxy.rowCount())
    ]
    assert labels[:3] == ["h0 | 1", "h1 | 1", "h0 | 2"]


def test_to_list_source_data_change_is_mapped_without_reset(qtmodeltester):
    source = make_table(3, 2)
    proxy = make_to_list(source)
    qtmodeltester.check(proxy, force_py=True)
    resets = []
    proxy.modelReset.connect(lambda: resets.append(True))
    persistent = core.PersistentModelIndex(proxy.index(3, 0))
    calls = record_data_changed(proxy)
    assert proxy.setData(proxy.index(3, 0), "x")
    assert source.data(source.index(1, 1)) == "x"
    assert calls == [(None, 3, 0, 3, 0)]
    source.dataChanged.emit(source.index(0, 1), source.index(2, 0), [])
    assert calls[-1] == (None, 1, 0, 4, 0)
    assert resets == []
    assert persistent.isValid()
    assert persistent.data() == "x"


def test_to_list_source_header_change_without_reset():
    source = make_table(3, 2)
    proxy = make_to_list(source)
    resets = []
    proxy.modelReset.connect(lambda: resets.append(True))
    calls = []
    proxy.headerDataChanged.connect(lambda *args: calls.append(args[1:]))
    source.setHorizontalHeaderItem(1, gui.StandardItem("new"))
    assert calls == [(0, 5)]
    assert proxy.headerData(1, constants.VERTICAL, constants.DISPLAY_ROLE) == "new | 1"
    source.setVerticalHeaderItem(1, gui.StandardItem("r1"))
    assert calls[-1] == (2, 3)
    assert resets == []


def test_to_list_source_structure_changes(qtmodeltester):
    source = make_tree()
    proxy = make_to_list(source)
    qtmodeltester.check(proxy, force_py=True)
    calls = record_data_changed(proxy)
    # children are not part of the list
    source.setData(source.index(0, 0, source.index(0, 0)), "z")
    assert calls == []
    source.insertColumn(1)
    source.appendRow([gui.StandardItem("a")])
    source.removeRow(0)
    assert column(proxy, 0) == ["p1", None, "q1", "a", None, None]
    proxy.setSourceModel(None)
    assert proxy.rowCount() == 0
    assert proxy.data(proxy.index(0, 0)) is None


# BinsProxyModel / RankProxyModel


def make_numbers(values) -> gui.StandardItemModel:
    """Column 0: names, column 1: given values (as edit role)."""
    model = gui.StandardItemModel()
    for i, value in enumerate(values):
        item = gui.StandardItem()
        item.setData(value, constants.EDIT_ROLE)
        model.appendRow([gui.StandardItem(f"n{i}"), item])
    return model


def set_value(model, row: int, value):
    model.setData(model.index(row, 1), value, constants.EDIT_ROLE)


def test_bins_unconvertible_values_do_not_raise():
    source = make_numbers([Fraction(10**400), 5, None, "abc", math.nan])
    proxy = BinsProxyModel(1, [0, 10], labels=["low"])
    proxy.setSourceModel(source)
    # values which are no floats are shown as they are
    assert column(proxy, 1) == [Fraction(10**400), "low", None, "abc", ""]


def test_bins_column_is_read_only(qtmodeltester):
    source = make_numbers([1, 15])
    proxy = BinsProxyModel(1, [0, 10, 20], labels=["low", "high"])
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    index = proxy.index(0, 1)
    assert not proxy.flags(index) & constants.IS_EDITABLE
    # the editor would get the bin number and write it back as value
    assert not proxy.setData(index, proxy.data(index, constants.EDIT_ROLE))
    assert source.data(source.index(0, 1), constants.EDIT_ROLE) == 1
    assert proxy.flags(proxy.index(0, 0)) & constants.IS_EDITABLE
    assert proxy.setData(proxy.index(0, 0), "x")
    set_value(source, 0, 12)
    assert column(proxy, 1) == ["high", "high"]


def make_rank(values, **kwargs) -> tuple[gui.StandardItemModel, RankProxyModel]:
    source = make_numbers(values)
    proxy = RankProxyModel(1, **kwargs)
    proxy.setSourceModel(source)
    return source, proxy


def test_rank_nan_and_unconvertible_values_are_na():
    _, proxy = make_rank([3, math.nan, 1, Fraction(10**400), 2])
    assert column(proxy, 1) == ["3", "", "1", "", "2"]
    _, proxy = make_rank([3, math.nan, 1], na_option="bottom")
    assert column(proxy, 1) == ["2", "3", "1"]


def test_rank_ties():
    values = [2, 1, 2, 3]
    expected = {
        "average": ["2.5", "1", "2.5", "4"],
        "min": ["2", "1", "2", "4"],
        "max": ["3", "1", "3", "4"],
        "dense": ["2", "1", "2", "3"],
        "ordinal": ["2", "1", "3", "4"],
    }
    for method, ranks in expected.items():
        _, proxy = make_rank(values, method=method)
        assert column(proxy, 1) == ranks, method


def test_rank_invalid_method_raises_early():
    with pytest.raises(ValueError, match="nope"):
        RankProxyModel(1, method="nope")  # ty: ignore[invalid-argument-type]
    _, proxy = make_rank([1])
    with pytest.raises(ValueError, match="nope"):
        proxy.set_method("nope")  # ty: ignore[invalid-argument-type]
    assert proxy.get_method() == "average"


def test_rank_value_change_updates_other_rows(qtmodeltester):
    source, proxy = make_rank([3, 1, 2])
    qtmodeltester.check(proxy, force_py=True)
    seen = []
    calls = record_data_changed(proxy)

    def on_changed(top_left, bottom_right, roles=()):
        if top_left.column() <= 1 <= bottom_right.column():
            seen.append(proxy.data(proxy.index(0, 1)))

    proxy.dataChanged.connect(on_changed)
    set_value(source, 1, 5)
    assert column(proxy, 1) == ["2", "3", "1"]
    # the other rows changed rank too
    assert (None, 0, 1, 2, 1) in calls
    # listeners of the proxy see the new ranks right away
    assert seen
    assert set(seen) == {"2"}


def test_rank_row_inserts_and_removes_update_other_rows(qtmodeltester):
    source, proxy = make_rank([3, 1, 2])
    qtmodeltester.check(proxy, force_py=True)
    calls = record_data_changed(proxy)
    item = gui.StandardItem()
    item.setData(0, constants.EDIT_ROLE)
    source.insertRow(0, [gui.StandardItem("new"), item])
    assert column(proxy, 1) == ["1", "4", "2", "3"]
    assert (None, 0, 1, 3, 1) in calls
    calls.clear()
    source.removeRow(0)
    assert column(proxy, 1) == ["3", "1", "2"]
    assert (None, 0, 1, 2, 1) in calls


def test_rank_cache_follows_source_columns(qtmodeltester):
    source, proxy = make_rank([3, 1, 2])
    qtmodeltester.check(proxy, force_py=True)
    assert column(proxy, 1) == ["3", "1", "2"]
    source.insertColumn(0)
    # the ranked column follows its source column, column 1 now holds the names
    assert proxy.get_column() == 2  # noqa: PLR2004
    assert column(proxy, 1) == ["n0", "n1", "n2"]
    assert column(proxy, 2) == ["3", "1", "2"]


def test_rank_other_column_changes_keep_the_cache():
    source, proxy = make_rank([3, 1, 2])
    assert column(proxy, 1) == ["3", "1", "2"]
    with mock.patch.object(
        proxy, "_calculate_ranks", wraps=proxy._calculate_ranks
    ) as calculate:
        source.setData(source.index(0, 0), "renamed")
        assert column(proxy, 1) == ["3", "1", "2"]
        assert calculate.call_count == 0
        set_value(source, 0, 0)
        assert column(proxy, 1) == ["1", "2", "3"]
        assert calculate.call_count == 1


def test_rank_column_is_read_only():
    source, proxy = make_rank([3, 1])
    index = proxy.index(0, 1)
    assert not proxy.flags(index) & constants.IS_EDITABLE
    assert not proxy.setData(index, proxy.data(index, constants.EDIT_ROLE))
    assert source.data(source.index(0, 1), constants.EDIT_ROLE) == 3  # noqa: PLR2004


def test_rank_tree_ranks_per_parent(qtmodeltester):
    source = make_tree()
    for row in range(2):
        parent = source.item(row)
        for child in range(2):
            parent.child(child, 1).setData(str(10 - child - row), constants.EDIT_ROLE)
    proxy = RankProxyModel(1, ascending=False)
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    assert column(proxy, 1, proxy.index(0, 0)) == ["1", "2"]
    calls = record_data_changed(proxy)
    source.item(0).child(1, 1).setData("11", constants.EDIT_ROLE)
    assert column(proxy, 1, proxy.index(0, 0)) == ["2", "1"]
    assert ("p0", 0, 1, 1, 1) in calls
