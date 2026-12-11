"""Review of the reshaping proxies (batch T2).

BinsProxyModel, RankProxyModel, ColumnJoinerProxyModel, UnmeltProxyModel and
FlatProxyMixin (the reset of the reshaping proxies on source changes).
"""

import math

import pytest

from prettyqt import constants, core, gui, itemmodels
from prettyqt.itemmodels.proxies.binsproxymodel import BinsProxyModel
from prettyqt.itemmodels.proxies.rankproxymodel import RankProxyModel
from prettyqt.itemmodels.proxies.unmeltproxymodel import UnmeltProxyModel


def make_numbers(values) -> gui.StandardItemModel:
    """Column 0: names, column 1: given values (as edit role)."""
    model = gui.StandardItemModel()
    for i, value in enumerate(values):
        item = gui.StandardItem()
        item.setData(value, constants.EDIT_ROLE)
        model.appendRow([gui.StandardItem(f"n{i}"), item])
    return model


def column(model, col: int = 0) -> list:
    return [model.index(row, col).data() for row in range(model.rowCount())]


# 1. BinsProxyModel: bin edges get validated

BAD_BINS = [
    pytest.param([], id="empty"),
    pytest.param([5], id="one-edge"),
    pytest.param([0, 20, 10], id="unsorted"),
    pytest.param([0, 10, 10, 20], id="duplicate"),
    pytest.param([0, math.nan], id="nan"),
    pytest.param([0, "abc"], id="no-number"),
]


@pytest.mark.parametrize("bins", BAD_BINS)
def test_bins_constructor_rejects_bad_edges(bins):
    with pytest.raises(ValueError, match="edges"):
        BinsProxyModel(1, bins)


@pytest.mark.parametrize("bins", BAD_BINS)
def test_bins_setter_rejects_bad_edges(bins):
    source = make_numbers([5, 15])
    proxy = BinsProxyModel(1, [0, 10, 20], source_model=source)
    with pytest.raises(ValueError, match="edges"):
        proxy.set_bins(bins)
    # the old edges stay, data() keeps working
    assert proxy.get_bins() == [0, 10, 20]
    assert column(proxy, 1) == ["(0, 10]", "(10, 20]"]


def test_bins_labels_checked_after_edges():
    proxy = BinsProxyModel(1, [0, 10, 20], labels=["low", "high"])
    with pytest.raises(ValueError, match="labels"):
        proxy.set_bins([0, 10])
    proxy.set_labels(None)
    proxy.set_bins([0, 10])
    assert proxy.get_bins() == [0, 10]


# 2. BinsProxyModel / RankProxyModel: the computed column follows the source column


class ColumnTable(core.QAbstractTableModel):
    """Table (lists of columns, edit role = display role) which can move columns."""

    def __init__(self, columns: list[list]):
        super().__init__()
        self.columns = columns

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.columns[0])

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.columns)

    def data(self, index, role=constants.DISPLAY_ROLE):
        if role not in (constants.DISPLAY_ROLE, constants.EDIT_ROLE):
            return None
        return self.columns[index.column()][index.row()]

    def moveColumns(self, source_parent, start, count, dest_parent, dest):
        if not self.beginMoveColumns(
            source_parent, start, start + count - 1, dest_parent, dest
        ):
            return False
        block = self.columns[start : start + count]
        rest = self.columns[:start] + self.columns[start + count :]
        position = dest if dest < start else dest - count
        self.columns = rest[:position] + block + rest[position:]
        self.endMoveColumns()
        return True


def make_column_proxy(kind: str):
    """Source: names, values (as edit role), letters. Bins / ranks of column 1."""
    source = make_numbers([5, 15, 25])
    source.insertColumn(2, [gui.StandardItem(c) for c in "xyz"])
    if kind == "bins":
        proxy = BinsProxyModel(1, [0, 10, 20, 30], labels=["a", "b", "c"])
        expected = ["a", "b", "c"]
    else:
        proxy = RankProxyModel(1, ascending=False)
        expected = ["3", "2", "1"]
    proxy.setSourceModel(source)
    assert column(proxy, 1) == expected
    return source, proxy, expected


@pytest.mark.parametrize("kind", ["bins", "rank"])
def test_column_follows_inserted_columns(kind, qtmodeltester):
    source, proxy, expected = make_column_proxy(kind)
    seen = []
    # a view reading the proxy when the insert arrives sees the new column already
    proxy.columnsInserted.connect(lambda *_: seen.append(column(proxy, 2)))
    source.insertColumn(0, [gui.StandardItem(f"new{i}") for i in range(3)])
    assert proxy.get_column() == 2  # noqa: PLR2004
    assert seen == [expected]
    assert column(proxy, 2) == expected
    assert column(proxy, 1) == ["n0", "n1", "n2"]
    # inserts right of the column do not move it
    source.insertColumn(3, [gui.StandardItem("r") for _ in range(3)])
    assert proxy.get_column() == 2  # noqa: PLR2004
    qtmodeltester.check(proxy, force_py=True)


@pytest.mark.parametrize("kind", ["bins", "rank"])
def test_column_follows_removed_columns(kind):
    source, proxy, expected = make_column_proxy(kind)
    source.removeColumn(2)  # right of the column
    assert proxy.get_column() == 1
    source.removeColumn(0)  # left of the column
    assert proxy.get_column() == 0
    assert column(proxy, 0) == expected


@pytest.mark.parametrize("kind", ["bins", "rank"])
def test_removed_column_clears_the_proxy(kind):
    source, proxy, _ = make_column_proxy(kind)
    source.removeColumn(1)
    assert proxy.get_column() == -1
    # no column is computed anymore, the source data shows through
    assert column(proxy, 0) == ["n0", "n1", "n2"]
    assert column(proxy, 1) == ["x", "y", "z"]
    # a new column at the old position is not taken over
    source.insertColumn(1, [gui.StandardItem(str(i)) for i in range(3)])
    assert proxy.get_column() == -1
    assert column(proxy, 1) == ["0", "1", "2"]


@pytest.mark.parametrize("kind", ["bins", "rank"])
@pytest.mark.parametrize(
    ("start", "count", "dest", "new_column"),
    [
        (1, 1, 0, 0),  # the column itself to the left
        (1, 1, 3, 2),  # the column itself to the right (end)
        (0, 1, 2, 0),  # a column left of it to the right of it
        (2, 1, 0, 2),  # a column right of it to the left of it
        (0, 2, 3, 2),  # a block containing it
        (3, 1, 2, 1),  # no effect (columns right of it swapped)
    ],
)
def test_column_follows_moved_columns(kind, start, count, dest, new_column):
    source = ColumnTable([["n0", "n1", "n2"], [5, 15, 25], list("xyz"), list("uvw")])
    if kind == "bins":
        proxy = BinsProxyModel(1, [0, 10, 20, 30], labels=["a", "b", "c"])
        expected = ["a", "b", "c"]
    else:
        proxy = RankProxyModel(1, ascending=False)
        expected = ["3", "2", "1"]
    proxy.setSourceModel(source)
    assert column(proxy, 1) == expected
    root = core.ModelIndex()
    assert source.moveColumns(root, start, count, root, dest)
    assert proxy.get_column() == new_column
    assert column(proxy, new_column) == expected


# 3. ColumnJoinerProxyModel: joined cells keep their selection when the source sorts


def make_joiner():
    source = gui.StandardItemModel()
    for name, value in [("b", "2"), ("c", "3"), ("a", "1")]:
        source.appendRow([gui.StandardItem(name), gui.StandardItem(value)])
    proxy = itemmodels.ColumnJoinerProxyModel()
    proxy.setSourceModel(source)
    proxy.add_mapping(header="Joined", formatter="{0}-{1}")
    return source, proxy


def test_joined_cells_keep_selection_on_sort(qtmodeltester):
    source, proxy = make_joiner()
    qtmodeltester.check(proxy, force_py=True)
    selection = core.QItemSelectionModel(proxy)
    flags = core.QItemSelectionModel.SelectionFlag.Select
    selection.select(proxy.index(0, 2), flags)  # "b-2", joined
    selection.select(proxy.index(1, 0), flags)  # "c", real
    current = core.QPersistentModelIndex(proxy.index(1, 2))  # "c-3"
    source.sort(0)  # a, b, c
    assert column(proxy, 2) == ["a-1", "b-2", "c-3"]
    selected = sorted((i.row(), i.column()) for i in selection.selectedIndexes())
    assert selected == [(1, 2), (2, 0)]
    assert (current.row(), current.column()) == (2, 2)
    assert current.data() == "c-3"
    qtmodeltester.check(proxy, force_py=True)


def test_joined_cells_swap_rows_on_sort():
    source, proxy = make_joiner()
    # rows 0 and 2 swap places: the persistent indexes must not get mixed up
    first = core.QPersistentModelIndex(proxy.index(0, 2))
    last = core.QPersistentModelIndex(proxy.index(2, 2))
    source.sort(0, constants.DESCENDING)  # c, b, a
    assert (first.data(), last.data()) == ("b-2", "a-1")
    assert (first.row(), last.row()) == (1, 2)
    source.sort(1)  # a, b, c
    assert (first.data(), last.data()) == ("b-2", "a-1")
    assert (first.row(), last.row()) == (1, 0)


def test_joined_cells_layout_signals_get_forwarded():
    source, proxy = make_joiner()
    events = []
    proxy.layoutAboutToBeChanged.connect(lambda *_: events.append("about"))
    proxy.layoutChanged.connect(lambda *_: events.append(column(proxy, 2)))
    source.sort(0)
    assert events == ["about", ["a-1", "b-2", "c-3"]]


# 4. UnmeltProxyModel: cells of missing id / variable combinations are selectable


def test_unmelt_missing_cell_is_selectable(qtmodeltester):
    source = gui.StandardItemModel()
    for row in [("A", "height", "5"), ("A", "weight", "130"), ("B", "height", "6")]:
        source.appendRow([gui.StandardItem(i) for i in row])
    proxy = UnmeltProxyModel(id_columns=[0], variable_column=1, value_column=2)
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    missing = proxy.index(1, 2)  # B / weight
    assert missing.isValid()
    assert missing.data() is None
    assert proxy.flags(missing) == constants.IS_SELECTABLE | constants.IS_ENABLED
    selection = core.QItemSelectionModel(proxy)
    selection.select(missing, core.QItemSelectionModel.SelectionFlag.Select)
    assert selection.isSelected(missing)
    assert proxy.flags(proxy.index(-1, -1)) == source.flags(source.index(-1, -1))
