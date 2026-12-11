"""Review of the reshaping proxies while their sources change.

MeltProxyModel, UnmeltProxyModel, StackProxyModel (all FlatProxyModel based)
and FlattenTreeProxyModel.
"""

import pytest

from prettyqt import constants, core, gui, itemmodels, widgets
from prettyqt.itemmodels.proxies.stackproxymodel import StackProxyModel
from prettyqt.itemmodels.proxies.unmeltproxymodel import UnmeltProxyModel


def make_table(rows: int = 3, cols: int = 3) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for r in range(rows):
        model.appendRow([gui.StandardItem(f"{r}{c}") for c in range(cols)])
    model.setHorizontalHeaderLabels([f"h{c}" for c in range(cols)])
    return model


def make_long() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for ids, var, value in [
        ("A", "height", "5"),
        ("A", "weight", "130"),
        ("B", "height", "6"),
        ("B", "weight", "150"),
    ]:
        model.appendRow([gui.StandardItem(i) for i in (ids, var, value)])
    model.setHorizontalHeaderLabels(["ID", "Variable", "Value"])
    return model


def make_tree() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for i in range(2):
        parent = gui.StandardItem(f"p{i}")
        for j in range(3):
            child = gui.StandardItem(f"c{i}{j}")
            child.appendRow([gui.StandardItem(f"g{i}{j}"), gui.StandardItem(f"gv{i}{j}")])
            parent.appendRow([child, gui.StandardItem(f"cv{i}{j}")])
        model.appendRow([parent, gui.StandardItem(f"pv{i}")])
    model.setHorizontalHeaderLabels(["Name", "Val"])
    return model


def column(model, col: int = 0) -> list:
    return [model.index(row, col).data() for row in range(model.rowCount())]


class Recorder(list):
    """Record the emissions of a signal (indexes as (row, column) tuples)."""

    def __init__(self, signal):
        super().__init__()
        signal.connect(self._record)

    def _record(self, *args):
        self.append([
            (a.row(), a.column()) if isinstance(a, core.QModelIndex) else a for a in args
        ])


def changed_cells(spy: Recorder) -> set[tuple[int, int]]:
    cells = set()
    for (top, left), (bottom, right), *_ in spy:
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                cells.add((row, col))
    return cells


# FlattenTreeProxyModel


@pytest.mark.parametrize("leaves_only", [False, True])
def test_flatten_tree_maps_every_row_back_from_source(leaves_only):
    proxy = itemmodels.FlattenTreeProxyModel(leaves_only=leaves_only)
    proxy.setSourceModel(make_tree())
    assert proxy.rowCount() == (6 if leaves_only else 14)
    for row in range(proxy.rowCount()):
        source_index = proxy.mapToSource(proxy.index(row, 0))
        assert source_index.isValid()
        assert proxy.mapFromSource(source_index).row() == row


def test_flatten_tree_forwards_data_changes_to_the_mapped_row(qtmodeltester):
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    spy = Recorder(proxy.dataChanged)
    parent = source.index(0, 0)
    source.setData(source.index(2, 0, parent), "changed")  # c02, proxy row 5
    assert len(spy) == 1
    assert spy[0][0] == (5, 0)
    assert proxy.index(5, 0).data() == "changed"


def test_flatten_tree_follows_source_reset_layout_and_column_changes(qtmodeltester):
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    source.sort(0, constants.DESCENDING)  # layoutChanged
    assert column(proxy)[:3] == ["p1", "c12", "g12"]
    source.clear()  # modelReset
    assert proxy.rowCount() == 0
    source.appendRow([gui.StandardItem("a"), gui.StandardItem("b")])
    assert column(proxy) == ["a"]
    proxy.set_source_column(1)
    assert column(proxy) == ["b"]
    source.removeColumn(1)
    assert column(proxy) == [None]


def test_flatten_tree_source_column_picks_the_shown_column(qtmodeltester):
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    proxy.set_source_column(1)
    assert column(proxy)[:3] == ["pv0", "cv00", "gv00"]
    assert proxy.headerData(0, constants.HORIZONTAL) == "Val"
    spy = Recorder(proxy.dataChanged)
    source.setData(source.index(0, 0), "ignored")
    source.setData(source.index(1, 1, source.index(0, 0)), "changed")
    assert len(spy) == 1
    assert changed_cells(spy) == {(3, 0)}
    source_index = source.index(1, 1, source.index(0, 0))
    assert proxy.mapFromSource(source_index).row() == 3  # noqa: PLR2004
    assert not proxy.mapFromSource(source_index.siblingAtColumn(0)).isValid()


def test_flatten_tree_root_index_limits_to_a_subtree(qtmodeltester):
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    proxy.set_root_index(source.index(1, 0))
    assert column(proxy) == ["c10", "g10", "c11", "g11", "c12", "g12"]
    assert not proxy.mapFromSource(source.index(0, 0)).isValid()
    # (0,) under p0 has the same relative key as c10 under p1
    assert not proxy.mapFromSource(source.index(0, 0, source.index(0, 0))).isValid()
    assert proxy.mapFromSource(source.index(1, 0, source.index(1, 0))).row() == 2  # noqa: PLR2004
    # the root follows source changes
    source.insertRow(0, gui.StandardItem("new"))
    assert column(proxy)[0] == "c10"
    proxy.set_root_index(core.ModelIndex())
    assert proxy.rowCount() == 15  # noqa: PLR2004


def test_flatten_tree_show_path_works_with_plain_qt_models():
    source = gui.QStandardItemModel()
    parent = gui.QStandardItem("a")
    parent.appendRow(gui.QStandardItem("b"))
    source.appendRow(parent)
    proxy = itemmodels.FlattenTreeProxyModel(show_path=True)
    proxy.setSourceModel(source)
    assert column(proxy) == ["a", "a / b"]
    assert proxy.data(core.ModelIndex()) is None


def test_flatten_tree_show_path_signals_descendants_of_a_renamed_parent():
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel(show_path=True)
    proxy.setSourceModel(source)
    spy = Recorder(proxy.dataChanged)
    source.setData(source.index(0, 0), "renamed")
    assert {(row, 0) for row in range(7)} <= changed_cells(spy)
    assert proxy.index(2, 0).data() == "renamed / c00 / g00"


def test_flatten_tree_vertical_header_numbers_proxy_rows():
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.setSourceModel(make_tree())
    headers = [proxy.headerData(i, constants.VERTICAL) for i in range(4)]
    assert headers == [1, 2, 3, 4]


def test_flatten_tree_without_source_has_no_columns():
    proxy = itemmodels.FlattenTreeProxyModel()
    assert proxy.columnCount() == 0
    proxy.setSourceModel(make_tree())
    proxy.setSourceModel(None)
    assert proxy.rowCount() == 0
    assert proxy.columnCount() == 0


# reshaping flat proxies (FlatProxyModel based)

FLAT_PROXIES = {
    "melt": lambda: itemmodels.MeltProxyModel([0]),
    "unmelt": lambda: UnmeltProxyModel([0], 1, 2),
    "stack": StackProxyModel,
}


@pytest.mark.parametrize("name", list(FLAT_PROXIES))
def test_flat_proxy_header_data_never_raises(name):
    proxy = FLAT_PROXIES[name]()
    for orientation in (constants.HORIZONTAL, constants.VERTICAL):
        for section in (-1, 0, 99):
            proxy.headerData(section, orientation)
    proxy.setSourceModel(make_table())
    for orientation in (constants.HORIZONTAL, constants.VERTICAL):
        assert proxy.headerData(99, orientation) is None
        assert proxy.headerData(-1, orientation) is None
    proxy.setSourceModel(None)
    assert proxy.headerData(0, constants.HORIZONTAL) in (None, "Variable")


@pytest.mark.parametrize("name", list(FLAT_PROXIES))
def test_flat_proxy_resets_when_the_source_gets_deleted(name, qapp):
    proxy = FLAT_PROXIES[name]()
    source = make_long()
    proxy.setSourceModel(source)
    assert proxy.rowCount() > 0
    spy = Recorder(proxy.modelReset)
    source.deleteLater()
    qapp.sendPostedEvents(None, core.QEvent.Type.DeferredDelete)
    assert len(spy) == 1
    assert proxy.rowCount() == 0
    proxy.setSourceModel(make_long())  # no stale disconnects


def test_flatten_tree_resets_when_the_source_gets_deleted(qapp):
    proxy = itemmodels.FlattenTreeProxyModel()
    source = make_tree()
    proxy.setSourceModel(source)
    source.deleteLater()
    qapp.sendPostedEvents(None, core.QEvent.Type.DeferredDelete)
    assert proxy.rowCount() == 0


def test_melt_edit_keeps_the_view_state_and_signals_every_block(qtmodeltester, qtbot):
    source = make_table()
    proxy = itemmodels.MeltProxyModel([0])
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    view = widgets.TableView()
    qtbot.add_widget(view)
    view.setModel(proxy)
    view.setCurrentIndex(proxy.index(4, 2))
    resets = Recorder(proxy.modelReset)
    spy = Recorder(proxy.dataChanged)
    # id column 0 of source row 1 shows up in proxy rows 1 and 4
    assert proxy.setData(proxy.index(4, 0), "x")
    assert column(proxy) == ["00", "x", "20", "00", "x", "20"]
    assert {(1, 0), (4, 0)} <= changed_cells(spy)
    # value column 2 of source row 2 is proxy row 5
    spy.clear()
    assert proxy.setData(proxy.index(5, 2), "y")
    assert {(5, 2)} <= changed_cells(spy)
    assert (2, 2) not in changed_cells(spy)
    assert len(resets) == 0
    assert view.currentIndex().row() == 4  # noqa: PLR2004
    # header changes still update the variable column
    source.setHorizontalHeaderLabels(["a", "b", "c"])
    assert column(proxy, 1) == ["b", "b", "b", "c", "c", "c"]


def test_melt_maps_every_cell_back_from_source():
    source = make_table(3, 4)
    proxy = itemmodels.MeltProxyModel([0, 2])
    proxy.setSourceModel(source)
    assert proxy.rowCount() == 6  # noqa: PLR2004
    for row in range(proxy.rowCount()):
        for col in (0, 1, 3):
            index = proxy.index(row, col)
            back = proxy.mapFromSource(proxy.mapToSource(index))
            assert back.column() == col
            # id columns map back to the first block
            assert back.row() == (row if col == 3 else row % 3)  # noqa: PLR2004
    assert not proxy.mapToSource(proxy.index(0, 2)).isValid()
    proxy.set_id_columns([1])
    assert proxy.rowCount() == 9  # noqa: PLR2004
    assert column(proxy, 1) == ["h0"] * 3 + ["h2"] * 3 + ["h3"] * 3


def test_stack_edit_signals_the_cell_without_reset(qtmodeltester):
    source = make_table(2, 3)
    proxy = StackProxyModel()
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    resets = Recorder(proxy.modelReset)
    spy = Recorder(proxy.dataChanged)
    assert proxy.setData(proxy.index(4, 1), "x")  # source (1, 1)
    assert source.index(1, 1).data() == "x"
    assert {(4, 1)} <= changed_cells(spy)
    assert len(resets) == 0
    source.setHorizontalHeaderLabels(["a", "b", "c"])
    assert column(proxy) == ["a", "b", "c", "a", "b", "c"]


def test_unmelt_value_edit_signals_the_cell_without_reset(qtmodeltester):
    source = make_long()
    proxy = UnmeltProxyModel([0], 1, 2)
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    assert column(proxy, 2) == ["130", "150"]
    resets = Recorder(proxy.modelReset)
    spy = Recorder(proxy.dataChanged)
    assert proxy.setData(proxy.index(1, 2), "151")
    assert source.index(3, 2).data() == "151"
    assert changed_cells(spy) == {(1, 2)}
    assert len(resets) == 0
    # a new variable name reshapes the proxy
    source.setData(source.index(3, 1), "age")
    assert len(resets) == 1
    assert proxy.columnCount() == 4  # noqa: PLR2004
    assert [proxy.headerData(i, constants.HORIZONTAL) for i in range(4)] == [
        "ID",
        "age",
        "height",
        "weight",
    ]


def test_sort_sorts_the_source_by_the_mapped_column():
    source = make_table(3, 3)
    for row, value in enumerate(["b", "c", "a"]):
        source.setData(source.index(row, 2), value)
    melt = itemmodels.MeltProxyModel([2])
    melt.setSourceModel(source)
    melt.sort(0)  # id column 0 shows source column 2
    assert column(melt)[:3] == ["a", "b", "c"]
    melt.sort(1, constants.DESCENDING)  # variable column: nothing to sort
    assert column(melt)[:3] == ["a", "b", "c"]
    melt.setSourceModel(None)
    unmelt = UnmeltProxyModel([2], 0, 1)
    unmelt.setSourceModel(source)
    unmelt.sort(0, constants.DESCENDING)
    assert column(unmelt) == ["c", "b", "a"]
    unmelt.sort(1)
    assert column(unmelt) == ["c", "b", "a"]
    unmelt.setSourceModel(None)
    stack = StackProxyModel()
    stack.setSourceModel(source)
    before = column(stack, 1)
    stack.sort(1)
    assert column(stack, 1) == before
    stack.setSourceModel(None)
    tree = make_tree()
    flat = itemmodels.FlattenTreeProxyModel()
    flat.setSourceModel(tree)
    flat.set_source_column(1)
    flat.sort(0, constants.DESCENDING)
    assert column(flat)[0] == "pv1"
