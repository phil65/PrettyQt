"""Review of the filter proxies while their filters and their sources change.

SliceFilterProxyModel, SubsetFilterProxyModel, MultiColumnFilterProxyModel,
FuzzyFilterProxyModel, PredicateFilterProxyModel, ValueFilterProxyModel and
RangeFilterProxyModel.
"""

import datetime as dt
from typing import Any

from prettyqt import constants, core, gui, itemmodels, widgets


def make_table(rows: int = 6) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for i in range(rows):
        model.appendRow([gui.StandardItem(f"name{i}"), gui.StandardItem(str(i))])
    model.setHorizontalHeaderLabels(["Name", "Value"])
    return model


def column(model, col: int = 0) -> list:
    return [model.index(row, col).data() for row in range(model.rowCount())]


def cells(selection: core.QItemSelection) -> list[tuple[int, int]]:
    return sorted((index.row(), index.column()) for index in selection.indexes())


# SliceFilterProxyModel


def test_slice_filter_row_and_column_slice_setters_refilter(qtmodeltester):
    source = make_table()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(None), slice(None)))
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    resets = []
    proxy.modelReset.connect(lambda: resets.append(True))
    proxy.set_row_slice(slice(0, 2))
    assert column(proxy) == ["name0", "name1"]
    proxy.set_column_slice(1)
    assert proxy.columnCount() == 1
    assert column(proxy) == ["0", "1"]
    proxy.setProperty("row_slice", [None, None, 2])
    assert column(proxy) == ["0", "2", "4"]
    proxy.setProperty("column_slice", [None, None, None])
    assert proxy.columnCount() == 2  # noqa: PLR2004
    assert len(resets) == 4  # noqa: PLR2004
    # set_indexer resets once, not once per slice
    proxy.set_indexer((slice(1, 3), slice(0, 1)))
    assert len(resets) == 5  # noqa: PLR2004
    assert column(proxy) == ["name1", "name2"]


def test_slice_filter_remove_rows_removes_the_shown_source_rows():
    source = make_table()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(1, None, 2), slice(None)))
    proxy.setSourceModel(source)
    assert column(proxy) == ["name1", "name3", "name5"]
    assert proxy.removeRows(1, 2)
    assert column(source) == ["name0", "name1", "name2", "name4"]
    assert column(proxy) == ["name1", "name4"]
    assert not proxy.removeRows(5, 1)
    assert not proxy.removeRows(0, 1, proxy.index(0, 0))


def test_slice_filter_remove_columns_removes_the_shown_source_columns():
    source = make_table()
    source.appendColumn([gui.StandardItem(f"x{i}") for i in range(6)])
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(None), slice(1, None)))
    proxy.setSourceModel(source)
    assert proxy.removeColumns(1, 1)
    assert source.columnCount() == 2  # noqa: PLR2004
    assert column(source, 1) == [str(i) for i in range(6)]


def test_slice_filter_insert_rows_inserts_before_the_shown_source_row():
    source = make_table()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(2, None), slice(None)))
    proxy.setSourceModel(source)
    assert proxy.insertRows(1, 1)
    # proxy row 1 shows source row 3, so the new row goes in front of it
    assert column(source)[:5] == ["name0", "name1", "name2", None, "name3"]
    assert column(proxy)[1] is None
    # appending goes behind the last shown source row
    assert proxy.insertRows(proxy.rowCount(), 1)
    assert source.rowCount() == 8  # noqa: PLR2004
    assert column(source)[-1] is None


def test_slice_filter_maps_selections_with_steps():
    source = make_table()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(0, None, 2), slice(None)))
    proxy.setSourceModel(source)
    to_source = proxy.mapSelectionToSource(
        core.QItemSelection(proxy.index(0, 0), proxy.index(1, 0))
    )
    assert cells(to_source) == [(0, 0), (2, 0)]
    from_source = proxy.mapSelectionFromSource(
        core.QItemSelection(source.index(0, 0), source.index(3, 1))
    )
    assert cells(from_source) == [(0, 0), (0, 1), (1, 0), (1, 1)]


def test_slice_filter_forwards_data_changes_without_reset(qtbot, qtmodeltester):
    source = make_table()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(1, None, 2), slice(1, 2)))
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(proxy)
    view.setCurrentIndex(proxy.index(1, 0))
    resets = []
    changes = []
    proxy.modelReset.connect(lambda: resets.append(True))
    proxy.dataChanged.connect(lambda tl, br, roles: changes.append((tl, br)))
    source.setData(source.index(3, 1), "changed")
    assert not resets
    assert [(tl.row(), tl.column(), br.row(), br.column()) for tl, br in changes] == [
        (1, 0, 1, 0)
    ]
    assert view.currentIndex() == proxy.index(1, 0)
    assert proxy.index(1, 0).data() == "changed"
    # changes outside of the slice are not forwarded
    changes.clear()
    source.setData(source.index(2, 1), "outside")
    source.setData(source.index(3, 0), "outside")
    assert not changes
    # a change over the whole table maps to the whole proxy
    source.dataChanged.emit(source.index(0, 0), source.index(5, 1), [])
    assert [(tl.row(), tl.column(), br.row(), br.column()) for tl, br in changes] == [
        (0, 0, 2, 0)
    ]
    # header changes are forwarded for the shown sections only
    headers = []
    proxy.headerDataChanged.connect(lambda *args: headers.append(args))
    source.setHeaderData(1, constants.HORIZONTAL, "Val")
    source.setHeaderData(0, constants.HORIZONTAL, "Hidden")
    assert headers == [(constants.HORIZONTAL, 0, 0)]
    assert not resets
    # structural changes still reset
    source.removeRow(0)
    assert resets


def test_slice_filter_stops_forwarding_from_old_source():
    first = make_table()
    second = make_table()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(None), slice(None)))
    proxy.setSourceModel(first)
    proxy.setSourceModel(second)
    changes = []
    proxy.dataChanged.connect(lambda *args: changes.append(args))
    first.setData(first.index(0, 0), "x")
    assert not changes
    second.setData(second.index(0, 0), "x")
    assert len(changes) == 1


# SubsetFilterProxyModel


def test_subset_filter_defaults_to_no_filter():
    proxy = itemmodels.SubsetFilterProxyModel()
    proxy.setSourceModel(make_table())
    assert proxy.rowCount() == 6  # noqa: PLR2004
    assert proxy.columnCount() == 2  # noqa: PLR2004


def test_subset_filter_resolves_negative_positions():
    source = make_table()
    proxy = itemmodels.SubsetFilterProxyModel(slice(-2, None), -1)
    proxy.setSourceModel(source)
    assert column(proxy) == ["4", "5"]
    assert proxy.columnCount() == 1
    proxy.set_row_filter(slice(None, None, -2))
    assert column(proxy) == ["0", "1", "2", "3", "4", "5"][1::2]


def test_subset_filter_setters_refilter(qtmodeltester):
    source = make_table()
    proxy = itemmodels.SubsetFilterProxyModel(slice(0, 2), None)
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    proxy.row_filter = 3
    assert column(proxy) == ["name3"]
    proxy.set_row_filter([1, 4])
    assert column(proxy) == ["name1", "name4"]
    proxy.set_row_filter(lambda row: row > 3)  # noqa: PLR2004
    assert column(proxy) == ["name4", "name5"]
    proxy.column_filter = 1
    assert proxy.columnCount() == 1
    assert column(proxy) == ["4", "5"]
    proxy.set_column_filter(None)
    proxy.set_row_filter(range(0, 6, 3))
    assert proxy.columnCount() == 2  # noqa: PLR2004
    assert column(proxy) == ["name0", "name3"]
    assert proxy.row_filter == range(0, 6, 3)
    assert proxy.get_column_filter() is None


def test_subset_filter_rejects_invalid_filters_when_set():
    proxy = itemmodels.SubsetFilterProxyModel()
    proxy.setSourceModel(make_table())
    invalids: list[Any] = ["1", 1.5, object()]
    for invalid in invalids:
        try:
            proxy.set_row_filter(invalid)
        except TypeError:
            pass
        else:
            raise AssertionError(invalid)
    assert proxy.row_filter is None
    assert proxy.rowCount() == 6  # noqa: PLR2004


def test_subset_filter_follows_source_positions(qtmodeltester):
    source = make_table()
    proxy = itemmodels.SubsetFilterProxyModel(slice(0, 2), slice(-1, None))
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    source.insertRow(0, [gui.StandardItem("new"), gui.StandardItem("n")])
    assert column(proxy) == ["n", "0"]
    source.removeRows(0, 2)
    assert column(proxy) == ["1", "2"]
    source.appendColumn([gui.StandardItem(f"x{i}") for i in range(source.rowCount())])
    assert proxy.columnCount() == 1
    assert column(proxy) == ["x0", "x1"]
    source.sort(1, constants.DESCENDING)
    assert column(proxy, 0) == [source.index(0, 2).data(), source.index(1, 2).data()]
    # a new source gets followed as well, the old one not anymore
    old = source
    source = make_table(3)
    proxy.setSourceModel(source)
    assert column(proxy) == ["0", "1"]
    old.insertRow(0, [gui.StandardItem("x")])
    source.insertRow(0, [gui.StandardItem("y"), gui.StandardItem("y")])
    assert column(proxy) == ["y", "0"]


def test_subset_filter_follows_moved_source_rows(qtmodeltester):
    source = core.QStringListModel([str(i) for i in range(5)])
    proxy = itemmodels.SubsetFilterProxyModel(slice(0, 2), None)
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    assert source.moveRow(core.ModelIndex(), 3, core.ModelIndex(), 0)
    assert column(proxy) == ["3", "0"]


# MultiColumnFilterProxyModel


def make_sparse_table() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    model.appendRow([gui.StandardItem("a"), gui.StandardItem()])
    model.appendRow([gui.StandardItem("b"), gui.StandardItem("nope")])
    model.appendRow([gui.StandardItem("c"), gui.StandardItem("Nothing")])
    return model


def test_multi_column_filter_does_not_match_empty_cells_as_none():
    source = make_sparse_table()
    proxy = itemmodels.MultiColumnFilterProxyModel()
    proxy.setSourceModel(source)
    proxy.set_filter_case_sensitive(False)
    proxy.set_filter_value(1, "no")
    assert column(proxy) == ["b", "c"]
    proxy.set_filter_mode("fuzzy")
    proxy.set_filter_value(1, "ne")
    assert column(proxy) == ["b"]


def test_multi_column_filter_refilters_on_mode_change(qtmodeltester):
    source = make_sparse_table()
    proxy = itemmodels.MultiColumnFilterProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    proxy.set_filter_value(1, "ng")
    assert column(proxy) == []
    proxy.set_filter_mode("fuzzy")
    assert column(proxy) == ["c"]
    proxy.setProperty("filterMode", "wildcard")
    assert column(proxy) == []


def test_multi_column_filter_follows_source_changes(qtmodeltester):
    source = make_sparse_table()
    proxy = itemmodels.MultiColumnFilterProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    proxy.set_filter_value(1, "no")
    assert column(proxy) == ["b"]
    source.setData(source.index(0, 1), "now")
    assert column(proxy) == ["a", "b"]
    source.appendRow([gui.StandardItem("d"), gui.StandardItem("not")])
    assert column(proxy) == ["a", "b", "d"]
    proxy.clear_filters()
    assert proxy.rowCount() == 4  # noqa: PLR2004


# FuzzyFilterProxyModel


def test_fuzzy_filter_sorts_by_the_filter_key_column():
    source = gui.StandardItemModel()
    for name, text in [("zzz", "xaxbxc"), ("yyy", "abc"), ("www", "aXbc")]:
        source.appendRow([gui.StandardItem(name), gui.StandardItem(text)])
    proxy = itemmodels.FuzzyFilterProxyModel()
    proxy.setSourceModel(source)
    proxy.setFilterKeyColumn(1)
    proxy.set_search_term("abc")
    assert column(proxy) == ["yyy", "www", "zzz"]
    proxy.set_search_term("")
    assert column(proxy) == ["zzz", "yyy", "www"]


# PredicateFilterProxyModel, ValueFilterProxyModel, RangeFilterProxyModel


def make_mixed_column(values: list[Any]) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for value in values:
        item = gui.StandardItem(str(value))
        item.setData(value, constants.USER_ROLE)
        model.appendRow(item)
    return model


def test_predicate_filter_rejects_rows_whose_predicate_raises(qtmodeltester):
    source = make_sparse_table()
    proxy = itemmodels.PredicateFilterProxyModel()
    proxy.setSourceModel(source)
    proxy.setFilterKeyColumn(1)
    qtmodeltester.check(proxy, force_py=True)
    proxy.add_filter(lambda value: value.startswith("no"))
    assert column(proxy) == ["b"]
    proxy.add_filter(lambda value: {"nope": 1}[value] == 1)
    assert column(proxy) == ["b"]
    source.setData(source.index(0, 1), "nothing")
    assert column(proxy) == ["b"]
    proxy.clear_filters()
    assert proxy.rowCount() == 3  # noqa: PLR2004


class Uncomparable:
    def __eq__(self, other):
        raise ValueError(other)

    __hash__ = object.__hash__


def test_value_filter_matches_enums_and_survives_odd_values():
    source = gui.StandardItemModel()
    for checked in (True, False, True):
        item = gui.StandardItem("x")
        item.setCheckable(True)
        item.set_checkstate("checked" if checked else "unchecked")
        source.appendRow(item)
    proxy = itemmodels.ValueFilterProxyModel(
        constants.CheckState.Checked, filter_role=constants.CHECKSTATE_ROLE
    )
    proxy.setSourceModel(source)
    assert proxy.rowCount() == 2  # noqa: PLR2004
    proxy.set_filter_value(constants.CheckState.Unchecked)
    assert proxy.rowCount() == 1
    proxy.set_filter_value(Uncomparable())
    assert proxy.rowCount() == 0
    proxy.set_filter_value(None)
    assert proxy.rowCount() == 3  # noqa: PLR2004


def test_range_filter_handles_mixed_values(qtmodeltester):
    day = dt.date(2024, 1, 10)
    source = make_mixed_column([1, "2", None, "abc", 5.5, day, 3])
    proxy = itemmodels.RangeFilterProxyModel(1, 4, filter_role=constants.USER_ROLE)
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    assert column(proxy) == ["1", "2", "3"]
    proxy.setProperty("max_value", 6)
    assert column(proxy) == ["1", "2", "5.5", "3"]
    dates: Any = (dt.date(2024, 1, 1), dt.date(2024, 2, 1))
    proxy.set_range(dates)
    assert column(proxy) == [str(day)]
    texts: Any = ("a", "b")
    proxy.set_range(texts)
    assert column(proxy) == ["abc"]
    proxy.set_range((None, None))
    assert proxy.rowCount() == 7  # noqa: PLR2004


def test_fuzzy_filter_matches_terms_with_spaces_and_punctuation():
    source = gui.StandardItemModel()
    for text in ["open file", "a.b", "c++", "other"]:
        source.appendRow(gui.StandardItem(text))
    proxy = itemmodels.FuzzyFilterProxyModel()
    proxy.setSourceModel(source)
    role = proxy.Roles.BackupRole

    def texts() -> list[str]:
        return [proxy.index(row, 0).data(role) for row in range(proxy.rowCount())]

    proxy.set_search_term("o f")
    assert texts() == ["open file"]
    proxy.set_search_term("a.b")
    assert texts() == ["a.b"]
    proxy.set_search_term("c+")
    assert texts() == ["c++"]
    assert proxy.get_search_term() == "c+"


def test_slice_filter_sorts_by_the_shown_source_column():
    source = gui.StandardItemModel()
    for a, b in [("1", "z"), ("2", "y"), ("3", "x")]:
        source.appendRow([gui.StandardItem(a), gui.StandardItem(b)])
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(None), slice(1, 2)))
    proxy.setSourceModel(source)
    proxy.sort(0)
    assert column(proxy) == ["x", "y", "z"]
    proxy.sort(0, constants.DESCENDING)
    assert column(proxy) == ["z", "y", "x"]
    proxy.sort(5)  # outside of the slice: nothing happens
    assert column(proxy) == ["z", "y", "x"]


def test_core_fuzzy_mode_keeps_punctuation_and_mode_changes_refilter(qapp):
    source = gui.StandardItemModel()
    for text in ["open file", "a.b", "other"]:
        source.appendRow(gui.StandardItem(text))
    proxy = core.SortFilterProxyModel(filter_mode="fuzzy")
    proxy.setSourceModel(source)
    proxy.set_search_term("o f")  # a space: escaped, it matched nothing
    assert [proxy.index(r, 0).data() for r in range(proxy.rowCount())] == ["open file"]
    proxy.set_search_term("a.b")
    assert proxy.rowCount() == 1
    # switching the mode filters again with the same term
    proxy.set_search_term("oth")
    assert proxy.rowCount() == 1
    proxy.set_filter_mode("regex")
    proxy.set_search_term("^o")
    assert [proxy.index(r, 0).data() for r in range(proxy.rowCount())] == [
        "open file",
        "other",
    ]
    proxy.set_filter_mode("fixed_string")
    assert proxy.rowCount() == 0  # "^o" taken literally
