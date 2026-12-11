"""Review of the reshaping proxies (batch U2).

StackProxyModel levels, UnmeltProxyModel ids, vertical headers of Melt / Stack,
FlattenTreeProxyModel on lazy sources and the resets of the FlatProxyMixin setters.
"""

from prettyqt import gui, itemmodels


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
