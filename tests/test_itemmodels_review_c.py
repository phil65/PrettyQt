"""Model/view contract checks for the tree models for Python data (review batch C)."""

from prettyqt import constants, itemmodels


def _column(model, name: str) -> int:
    headers = [
        model.headerData(i, constants.HORIZONTAL) for i in range(model.columnCount())
    ]
    return headers.index(name)


def _func():
    """Docstring of _func."""


class _RaisingProperty:
    ok = 1

    @property
    def boom(self):
        raise RuntimeError("boom")


class _RaisingRepr:
    def __repr__(self):
        raise ValueError("bad repr")

    def __str__(self):
        raise ValueError("bad str")


# PythonObjectTreeModel


def test_pyobj_columns_describe_the_object_not_the_tree_item(qapp):
    model = itemmodels.PythonObjectTreeModel({"f": _func, "l": [1, 2, 3]})
    f, lst = model.index(0, 0), model.index(1, 0)
    assert f.data() == "f"

    def check(index, name):
        return model.index(index.row(), _column(model, name)).data(
            constants.CHECKSTATE_ROLE
        )

    assert check(f, "Is callable") == constants.CheckState.Checked
    assert check(f, "Is routine") == constants.CheckState.Checked
    assert check(lst, "Is callable") == constants.CheckState.Unchecked
    assert model.index(lst.row(), _column(model, "Length")).data() == "3"
    assert model.index(f.row(), _column(model, "Module")).data() == __name__
    assert model.index(lst.row(), _column(model, "Module")).data() is None
    doc = itemmodels.pythonobjecttreemodel.DocStringColumn(model)
    assert doc.get_data(model.data_by_index(f), constants.DISPLAY_ROLE) == (
        "Docstring of _func."
    )
    builtin = itemmodels.PythonObjectTreeModel({"len": len})
    col = _column(builtin, "Builtin")
    assert builtin.index(0, col).data(constants.CHECKSTATE_ROLE) == (
        constants.CheckState.Checked
    )


def test_pyobj_raising_repr_does_not_break_data(qapp):
    model = itemmodels.PythonObjectTreeModel({"bad": _RaisingRepr()})
    for name in ("Str", "Repr"):
        text = model.data(model.index(0, _column(model, name)))
        assert isinstance(text, str)
        assert "ValueError" in text
    pprint_col = itemmodels.pythonobjecttreemodel.PrettyPrintColumn(model)
    item = model.data_by_index(model.index(0, 0))
    assert "ValueError" in pprint_col.get_data(item, constants.DISPLAY_ROLE)


def test_pyobj_raising_property_keeps_other_members(qapp):
    model = itemmodels.PythonObjectTreeModel({"obj": _RaisingProperty()})
    obj = model.index(0, 0)
    assert model.hasChildren(obj)
    model.fetchMore(obj)
    names = [model.index(i, 0, obj).data() for i in range(model.rowCount(obj))]
    assert "ok" in names
    assert "boom" in names
    assert "__class__" in names


# JsonModel


def _json_model(data):
    model = itemmodels.JsonModel(data)
    root = model.index(0, 0)
    model.fetchMore(root)
    return model, root


def test_json_items_of_immutable_containers_are_not_editable(qapp):
    model, root = _json_model({"t": (1, 2), "s": frozenset({3}), "l": [4]})
    for row in range(3):
        container = model.index(row, 0, root)
        model.fetchMore(container)
        child = model.index(0, 1, container)
        editable = bool(model.flags(child) & constants.IS_EDITABLE)
        assert editable == (container.data() == "l"), container.data()
        assert model.setData(child, 9) == editable


def test_json_setdata_refuses_non_editable_values(qapp):
    data = {"a": [1, 2]}
    model, root = _json_model(data)
    a_value = model.index(0, 1, root)
    assert not model.flags(a_value) & constants.IS_EDITABLE
    assert not model.setData(a_value, 5)
    assert not model.setData(model.index(0, 1), 5)  # the root dict
    assert not model.setData(model.index(0, 0, root), "renamed")  # the key column
    assert data == {"a": [1, 2]}


def test_json_setdata_updates_row_and_ancestors(qapp, qtbot):
    data = {"a": [1, 2]}
    model, root = _json_model(data)
    a = model.index(0, 0, root)
    model.fetchMore(a)
    value = model.index(1, 1, a)
    changed = []
    model.dataChanged.connect(lambda tl, br, *_: changed.append((tl, br)))
    assert model.setData(value, "x")
    assert data == {"a": [1, "x"]}
    assert model.index(1, 2, a).data() == repr(str)
    # the row (value and type column) and the parents' value cells (their repr) change
    covered = {
        (tl.parent(), row, col)
        for tl, br in changed
        for row in range(tl.row(), br.row() + 1)
        for col in range(tl.column(), br.column() + 1)
    }
    assert (a, 1, 1) in covered
    assert (a, 1, 2) in covered
    assert (root, 0, 1) in covered
    assert (model.index(0, 0).parent(), 0, 1) in covered
    assert model.index(0, 1, root).data() == repr([1, "x"])


def test_json_value_replaced_by_container_gets_children(qapp):
    data = {"a": 1}
    model, root = _json_model(data)
    a = model.index(0, 0, root)
    model.fetchMore(a)  # a view or dump_model may "fetch" a leaf
    assert not model.hasChildren(a)
    assert model.setData(model.index(0, 1, root), [5, 6])
    assert model.hasChildren(a)
    if model.canFetchMore(a):
        model.fetchMore(a)
    assert model.rowCount(a) == 2  # noqa: PLR2004
    assert model.index(1, 1, a).data() == "6"


def test_json_set_root_item_takes_plain_data(qapp):
    model = itemmodels.JsonModel({"a": 1})
    model.set_root_item({"b": [1, 2]})
    root = model.index(0, 0)
    model.fetchMore(root)
    assert model.index(0, 0, root).data() == "b"
    assert model.index(0, 1, root).data() == "[1, 2]"
