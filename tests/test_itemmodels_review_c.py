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
