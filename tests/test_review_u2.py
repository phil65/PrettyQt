"""Review of the reshaping proxies (batch U2).

StackProxyModel levels, UnmeltProxyModel ids, vertical headers of Melt / Stack,
FlattenTreeProxyModel on lazy sources and the resets of the FlatProxyMixin setters.
"""

import pytest

from prettyqt import constants, core, gui, itemmodels, widgets
from prettyqt.itemmodels.proxies.stackproxymodel import StackProxyModel


def make_table(rows: int = 3, cols: int = 3) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for r in range(rows):
        model.appendRow([gui.StandardItem(f"{r}{c}") for c in range(cols)])
    model.setHorizontalHeaderLabels([f"h{c}" for c in range(cols)])
    return model


def make_tree() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for i in range(2):
        parent = gui.StandardItem(f"p{i}")
        for j in range(2):
            parent.appendRow(gui.StandardItem(f"c{i}{j}"))
        model.appendRow(parent)
    return model


def column(model, col: int = 0) -> list:
    return [model.index(row, col).data() for row in range(model.rowCount())]


class ResetSpy(list):
    """Record "begin" / "end" for the resets of a model."""

    def __init__(self, model):
        super().__init__()
        model.modelAboutToBeReset.connect(lambda: self.append("begin"))
        model.modelReset.connect(lambda: self.append("end"))


# 6. setters called during a source change do not nest resets


def test_melt_set_id_columns_during_a_source_change_joins_its_reset(qtmodeltester):
    source = make_table(3, 3)
    proxy = itemmodels.MeltProxyModel([0])
    proxy.setSourceModel(source)
    spy = ResetSpy(proxy)
    # connected after the proxy: runs inside the reset begun for the removal
    source.rowsAboutToBeRemoved.connect(lambda *_: proxy.set_id_columns([0, 1]))
    source.removeRows(0, 1)
    assert spy == ["begin", "end"]
    assert proxy.rowCount() == 2  # noqa: PLR2004
    assert proxy.columnCount() == 4  # noqa: PLR2004
    qtmodeltester.check(proxy, force_py=True)


def test_flatten_tree_set_root_index_during_a_source_change_joins_its_reset(
    qtmodeltester,
):
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel()
    proxy.setSourceModel(source)
    spy = ResetSpy(proxy)

    def show_second_parent(*_):
        proxy.set_root_index(source.index(1, 0))

    source.rowsAboutToBeInserted.connect(show_second_parent)
    source.item(1).appendRow(gui.StandardItem("new"))
    assert spy == ["begin", "end"]
    assert column(proxy) == ["c10", "c11", "new"]
    qtmodeltester.check(proxy, force_py=True)


def test_flat_proxy_setters_still_reset_on_their_own():
    proxy = itemmodels.MeltProxyModel([0])
    proxy.setSourceModel(make_table(2, 3))
    spy = ResetSpy(proxy)
    proxy.set_id_columns([0, 1])
    assert spy == ["begin", "end"]
    assert proxy.rowCount() == 2  # noqa: PLR2004
    tree = itemmodels.FlattenTreeProxyModel()
    tree.setSourceModel(make_tree())
    spy = ResetSpy(tree)
    tree.set_leaves_only(True)
    tree.set_source_column(0)
    assert spy == ["begin", "end", "begin", "end"]
    assert column(tree) == ["c00", "c01", "c10", "c11"]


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


def headers(model) -> list:
    return [model.headerData(i, constants.HORIZONTAL) for i in range(model.columnCount())]


def rows(model) -> list[list]:
    return [
        [model.index(r, c).data() for c in range(model.columnCount())]
        for r in range(model.rowCount())
    ]


# 1. StackProxyModel stacks a header level

SALES = {
    ("Sales", "2020"): [100, 200],
    ("Sales", "2021"): [150, 250],
    ("Costs", "2020"): [80, 160],
    ("Costs", "2021"): [90, 180],
}


def test_from_dict_tuple_keys_give_multi_level_headers():
    model = gui.StandardItemModel.from_dict(SALES)
    assert headers(model) == [
        "Sales / 2020",
        "Sales / 2021",
        "Costs / 2020",
        "Costs / 2021",
    ]
    levels = constants.HEADER_LEVELS_ROLE
    assert model.headerData(2, constants.HORIZONTAL, levels) == ("Costs", "2020")
    plain = gui.StandardItemModel.from_dict({"a": [1]})
    assert plain.headerData(0, constants.HORIZONTAL, levels) is None


def test_stack_without_level_stacks_every_column(qtmodeltester):
    proxy = StackProxyModel(source_model=gui.StandardItemModel.from_dict(SALES))
    qtmodeltester.check(proxy, force_py=True)
    assert headers(proxy) == ["Variable", "Value"]
    assert (
        column(proxy)
        == [
            "Sales / 2020",
            "Sales / 2021",
            "Costs / 2020",
            "Costs / 2021",
        ]
        * 2
    )
    assert column(proxy, 1) == [100, 150, 80, 90, 200, 250, 160, 180]


@pytest.mark.parametrize("level", [0, -2])
def test_stack_outer_level(level, qtmodeltester):
    proxy = StackProxyModel(
        level=level, source_model=gui.StandardItemModel.from_dict(SALES)
    )
    qtmodeltester.check(proxy, force_py=True)
    assert headers(proxy) == ["Variable", "2020", "2021"]
    assert rows(proxy) == [
        ["Sales", 100, 150],
        ["Costs", 80, 90],
        ["Sales", 200, 250],
        ["Costs", 160, 180],
    ]


@pytest.mark.parametrize("level", [1, -1])
def test_stack_inner_level(level, qtmodeltester):
    proxy = StackProxyModel(
        level=level, source_model=gui.StandardItemModel.from_dict(SALES)
    )
    qtmodeltester.check(proxy, force_py=True)
    assert headers(proxy) == ["Variable", "Sales", "Costs"]
    assert rows(proxy) == [
        ["2020", 100, 80],
        ["2021", 150, 90],
        ["2020", 200, 160],
        ["2021", 250, 180],
    ]
    for r in range(proxy.rowCount()):
        for c in (1, 2):
            index = proxy.index(r, c)
            assert proxy.mapFromSource(proxy.mapToSource(index)) == index


def test_stack_level_keeps_the_other_levels_as_header_levels():
    data = {
        ("a", "x", "1"): [1],
        ("a", "y", "1"): [2],
        ("b", "x", "1"): [3],
    }
    proxy = StackProxyModel(level=0, source_model=gui.StandardItemModel.from_dict(data))
    assert headers(proxy) == ["Variable", "x / 1", "y / 1"]
    levels = constants.HEADER_LEVELS_ROLE
    assert proxy.headerData(1, constants.HORIZONTAL, levels) == ("x", "1")
    # missing combination (b, y, 1): an empty, selectable cell
    assert rows(proxy) == [["a", 1, 2], ["b", 3, None]]
    assert not proxy.mapToSource(proxy.index(1, 2)).isValid()
    flags = proxy.flags(proxy.index(1, 2))
    assert flags & constants.IS_SELECTABLE


def test_stack_single_level_headers_stack_like_without_level():
    source = make_table(2, 2)
    proxy = StackProxyModel(level=0, source_model=source)
    assert headers(proxy) == ["Variable", "Value"]
    assert rows(proxy) == [["h0", "00"], ["h1", "01"], ["h0", "10"], ["h1", "11"]]


@pytest.mark.parametrize("level", [2, -3])
def test_stack_rejects_missing_levels(level):
    source = gui.StandardItemModel.from_dict(SALES)
    with pytest.raises(ValueError, match="level"):
        StackProxyModel(level=level, source_model=source)
    proxy = StackProxyModel(level=0, source_model=source)
    with pytest.raises(ValueError, match="level"):
        proxy.set_level(level)
    assert proxy.get_level() == 0
    assert headers(proxy) == ["Variable", "2020", "2021"]


def test_stack_level_missing_after_a_source_change_shows_nothing():
    source = gui.StandardItemModel.from_dict(SALES)
    proxy = StackProxyModel(level=1, source_model=source)
    # the headers become single-level: level 1 is gone, no exception in model code
    source.setHorizontalHeaderLabels(["a", "b", "c", "d"])
    for col in range(4):
        source.setHeaderData(
            col, constants.HORIZONTAL, None, constants.HEADER_LEVELS_ROLE
        )
    assert proxy.rowCount() == 0
    proxy.setSourceModel(make_table(2, 2))
    assert proxy.rowCount() == 0
    proxy.set_level(None)
    assert proxy.rowCount() == 4  # noqa: PLR2004


def test_stack_level_forwards_data_changes_per_cell(qtmodeltester):
    source = gui.StandardItemModel.from_dict(SALES)
    proxy = StackProxyModel(level=1, source_model=source)
    resets = ResetSpy(proxy)
    spy = Recorder(proxy.dataChanged)
    # source (1, "Costs / 2021") is proxy row 3 ("2021" of row 1), column "Costs"
    source.setData(source.index(1, 3), "x")
    assert changed_cells(spy) == {(3, 2)}
    assert proxy.index(3, 2).data() == "x"
    assert proxy.setData(proxy.index(0, 1), "y")
    assert source.index(0, 0).data() == "y"
    assert resets == []
    qtmodeltester.check(proxy, force_py=True)


def test_stack_set_level_resets(qtmodeltester):
    proxy = StackProxyModel(source_model=gui.StandardItemModel.from_dict(SALES))
    spy = ResetSpy(proxy)
    proxy.set_level(-1)
    assert spy == ["begin", "end"]
    assert headers(proxy) == ["Variable", "Sales", "Costs"]
    qtmodeltester.check(proxy, force_py=True)


def test_proxifier_stack_level(qtbot):
    table = widgets.TableView()
    qtbot.add_widget(table)
    table.set_model(gui.StandardItemModel.from_dict(SALES))
    proxy = table.proxifier.stack(level=0)
    assert proxy.get_level() == 0
    assert headers(proxy) == ["Variable", "2020", "2021"]


# 3. Melt and Stack number their rows from 1, like Qt


@pytest.mark.parametrize(
    "proxy",
    [
        pytest.param(lambda: itemmodels.MeltProxyModel([0]), id="melt"),
        pytest.param(StackProxyModel, id="stack"),
    ],
)
def test_reshaped_rows_are_numbered_from_one(proxy):
    model = proxy()
    model.setSourceModel(make_table(2, 3))
    count = model.rowCount()
    assert count > 0
    numbers = [model.headerData(i, constants.VERTICAL) for i in range(count)]
    assert numbers == list(range(1, count + 1))
    assert model.headerData(count, constants.VERTICAL) is None
    assert model.headerData(-1, constants.VERTICAL) is None
    assert model.headerData(0, constants.VERTICAL, constants.TOOLTIP_ROLE) is None


# 2. UnmeltProxyModel: unhashable ids, duplicate (id, variable) pairs


def make_long_rows(rows) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for values in rows:
        items = []
        for value in values:
            item = gui.StandardItem()
            item.setData(value, constants.DISPLAY_ROLE)
            items.append(item)
        model.appendRow(items)
    model.setHorizontalHeaderLabels(["ID", "Variable", "Value"])
    return model


def test_unmelt_unhashable_ids():
    # (lists as display data: not a model for qtmodeltester)
    from prettyqt.itemmodels.proxies.unmeltproxymodel import UnmeltProxyModel

    source = make_long_rows([
        (["a", 1], "h", "5"),
        (["a", 1], "w", "130"),
        (["b"], "h", "6"),
    ])
    proxy = UnmeltProxyModel([0], 1, 2, source_model=source)
    assert headers(proxy) == ["ID", "h", "w"]
    assert rows(proxy) == [[["a", 1], "5", "130"], [["b"], "6", None]]
    assert proxy.mapFromSource(source.index(1, 2)) == proxy.index(0, 2)
    assert proxy.mapFromSource(source.index(2, 0)) == proxy.index(1, 0)


def test_unmelt_duplicate_pair_shows_the_last_value(qtmodeltester):
    from prettyqt.itemmodels.proxies.unmeltproxymodel import UnmeltProxyModel

    source = make_long_rows([("A", "h", "5"), ("A", "w", "130"), ("A", "h", "7")])
    proxy = UnmeltProxyModel([0], 1, 2, source_model=source)
    qtmodeltester.check(proxy, force_py=True)
    assert rows(proxy) == [["A", "7", "130"]]
    assert proxy.mapToSource(proxy.index(0, 1)) == source.index(2, 2)
    # the shadowed row maps nowhere, its edits are not signalled
    assert not proxy.mapFromSource(source.index(0, 2)).isValid()
    spy = Recorder(proxy.dataChanged)
    source.setData(source.index(0, 2), "x")
    assert spy == []
    source.setData(source.index(2, 2), "y")
    assert changed_cells(spy) == {(0, 1)}
    assert rows(proxy) == [["A", "y", "130"]]


# 4. FlattenTreeProxyModel: lazy sources, removed root

FETCHED = constants.USER_ROLE + 1


class LazyTree(gui.StandardItemModel):
    """Infinite tree: every node gets two children once they are fetched."""

    def __init__(self):
        super().__init__()
        self.fetched: list[str] = []
        self.appendRow(gui.StandardItem("a"))
        self.appendRow(gui.StandardItem("b"))

    def canFetchMore(self, parent):
        return parent.isValid() and not parent.data(FETCHED)

    def hasChildren(self, parent=None):
        parent = parent or core.ModelIndex()
        return self.canFetchMore(parent) or super().hasChildren(parent)

    def fetchMore(self, parent):
        if not self.canFetchMore(parent):
            return
        item = self.itemFromIndex(parent)
        item.setData(True, FETCHED)
        self.fetched.append(item.text())
        item.appendRows([gui.StandardItem(f"{item.text()}{i}") for i in range(2)])


def test_flatten_tree_fetches_lazy_source_nodes_one_at_a_time(qtmodeltester):
    source = LazyTree()
    proxy = itemmodels.FlattenTreeProxyModel(source_model=source)
    assert column(proxy) == ["a", "b"]
    assert proxy.canFetchMore(core.ModelIndex())
    proxy.fetchMore(core.ModelIndex())
    # the first node waiting for its children (in proxy order) gets them
    assert source.fetched == ["a"]
    assert column(proxy) == ["a", "a0", "a1", "b"]
    proxy.fetchMore(core.ModelIndex())
    assert source.fetched == ["a", "a0"]
    assert column(proxy) == ["a", "a0", "a00", "a01", "a1", "b"]
    # only the proxy root can fetch
    assert not proxy.canFetchMore(proxy.index(0, 0))
    proxy.fetchMore(proxy.index(0, 0))
    assert source.fetched == ["a", "a0"]
    qtmodeltester.check(proxy, force_py=True)


class FileLikeLazyTree(LazyTree):
    """Like QFileSystemModel: "file" nodes can fetch more but have no children."""

    def hasChildren(self, parent=None):
        parent = parent or core.ModelIndex()
        if parent.isValid() and parent.data().startswith("file"):
            return False
        return super().hasChildren(parent)


def test_flatten_tree_leaves_only_skips_nodes_waiting_for_children():
    source = FileLikeLazyTree()
    source.appendRow(gui.StandardItem("c"))
    source.item(2).setData(True, FETCHED)  # c: fetched, without children: a leaf
    source.appendRow(gui.StandardItem("file"))  # can fetch, has no children: a leaf
    proxy = itemmodels.FlattenTreeProxyModel(source_model=source, leaves_only=True)
    assert column(proxy) == ["c", "file"]
    assert proxy.canFetchMore(core.ModelIndex())
    proxy.fetchMore(core.ModelIndex())
    assert source.fetched == ["a"]  # not "file"


def test_flatten_tree_without_lazy_nodes_can_not_fetch():
    proxy = itemmodels.FlattenTreeProxyModel(source_model=make_tree())
    assert not proxy.canFetchMore(core.ModelIndex())
    proxy.fetchMore(core.ModelIndex())
    assert proxy.rowCount() == 6  # noqa: PLR2004


def test_flatten_tree_view_fetches_until_the_viewport_is_full(qtbot):
    source = LazyTree()
    proxy = itemmodels.FlattenTreeProxyModel(source_model=source)
    view = widgets.ListView()
    qtbot.add_widget(view)
    view.resize(200, 200)
    view.setModel(proxy)
    view.show()
    qtbot.waitUntil(lambda: proxy.rowCount() > 2)  # noqa: PLR2004
    qtbot.wait(50)
    # an infinite tree: only what fits (and a bit) gets loaded
    assert proxy.rowCount() < 100  # noqa: PLR2004


def test_flatten_tree_removed_root_shows_nothing(qtmodeltester):
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel(source_model=source)
    proxy.set_root_index(source.index(1, 0))
    assert column(proxy) == ["c10", "c11"]
    source.removeRow(1)
    assert proxy.rowCount() == 0
    assert not proxy.mapFromSource(source.index(0, 0)).isValid()
    qtmodeltester.check(proxy, force_py=True)
    # source changes elsewhere keep it empty
    source.appendRow(gui.StandardItem("new"))
    assert proxy.rowCount() == 0
    # an invalid root index shows the whole tree again
    proxy.set_root_index(core.ModelIndex())
    assert column(proxy) == ["p0", "c00", "c01", "new"]


def test_flatten_tree_removed_root_parent_shows_nothing():
    source = make_tree()
    proxy = itemmodels.FlattenTreeProxyModel(source_model=source)
    proxy.set_root_index(source.index(0, 0, source.index(1, 0)))
    source.removeRow(1)
    assert proxy.rowCount() == 0
    # a new source shows its whole tree
    proxy.setSourceModel(make_tree())
    assert proxy.rowCount() == 6  # noqa: PLR2004
