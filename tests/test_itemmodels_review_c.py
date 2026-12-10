"""Model/view contract checks for the tree models for Python data (review batch C)."""

import io

import pytest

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


# XmlModel / LxmlModel / LazyLxmlModel

XML_DECL = (
    '<?xml version="1.0" encoding="utf-8"?><root><a k="v">\u00fc</a><b><c/></b></root>'
)
XML_COMMENT = "<root><!-- note --><?target data?><a/></root>"


def _lxml():
    return pytest.importorskip("prettyqt.itemmodels.lxmlmodel", exc_type=ImportError)


def _children(model, index):
    if model.canFetchMore(index):
        model.fetchMore(index)
    return [model.index(i, 0, index).data() for i in range(model.rowCount(index))]


@pytest.mark.parametrize("kind", ["xml", "lxml", "lazylxml"])
@pytest.mark.parametrize("data", [XML_DECL, XML_DECL.encode()], ids=["str", "bytes"])
def test_xml_models_parse_str_and_bytes_with_declaration(qapp, kind, data):
    match kind:
        case "xml":
            model = itemmodels.XmlModel(data)
        case "lxml":
            model = _lxml().LxmlModel(data)
        case _:
            model = _lxml().LazyLxmlModel(data)
    root = model.index(0, 0)
    assert root.data() == "root"
    assert _children(model, root) == ["a", "b"]
    assert model.index(0, 1, root).data() == "\u00fc"


@pytest.mark.parametrize("kind", ["lxml", "lazylxml"])
def test_lxml_comments_and_pis_have_a_text_name(qapp, kind):
    module = _lxml()
    cls = module.LxmlModel if kind == "lxml" else module.LazyLxmlModel
    model = cls(XML_COMMENT)
    assert _children(model, model.index(0, 0)) == ["#comment", "target", "a"]


def test_xml_comments_have_a_text_name(qapp):
    import xml.etree.ElementTree as ET

    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    model = itemmodels.XmlModel(ET.fromstring(XML_COMMENT, parser=parser))
    names = _children(model, model.index(0, 0))
    assert names == ["#comment", "#processing-instruction", "a"]


def test_lazylxml_reads_the_whole_document(qapp):
    module = _lxml()
    count = 5000
    xml = "<root>" + "".join(f"<a i='{i}'>{'x' * 50}</a>" for i in range(count))
    xml += "</root>"
    for data in (xml, xml.encode(), io.BytesIO(xml.encode())):
        model = module.LazyLxmlModel(data)
        root = model.index(0, 0)
        model.fetchMore(root)
        assert model.rowCount(root) == count


def test_lxml_xpath_finds_unfetched_nodes_with_visible_root(qapp):
    module = _lxml()
    model = module.LxmlModel("<a><b x='1'/><c><d/><e/></c></a>")
    indexes = model.get_indexes_from_xpath("c/e | //@*")
    assert [i.data() for i in indexes] == ["e"]
    assert indexes[0].parent().data() == "c"
    assert indexes[0].parent().parent() == model.index(0, 0)


# TupleTreeModel


def test_tupletree_header_data_out_of_range(qapp):
    model = itemmodels.TupleTreeModel({("a", "b"): "x"})
    assert model.headerData(0, constants.HORIZONTAL) == "Name"
    assert model.headerData(1, constants.HORIZONTAL) is None
    assert model.headerData(-1, constants.HORIZONTAL) is None


def test_treemodel_fetchmore_from_a_slot_does_not_fetch_twice(qapp):
    model = itemmodels.JsonModel({"a": [1, 2, 3]})
    root = model.index(0, 0)
    calls = []

    def fetch_again(parent, first, last):
        calls.append((first, last))
        model.fetchMore(parent)

    model.rowsAboutToBeInserted.connect(fetch_again)
    model.fetchMore(root)
    model.rowsAboutToBeInserted.disconnect(fetch_again)
    assert calls == [(0, 0)]
    assert model.rowCount(root) == 1


# TreeItem row cache


def _walk(model, parent=None):
    """Yield (index, parent) for every fetched row below parent, in all columns."""
    parent = parent if parent is not None else model.index(-1, -1)
    for row in range(model.rowCount(parent)):
        for col in range(model.columnCount(parent)):
            index = model.index(row, col, parent)
            yield index, parent
        yield from _walk(model, model.index(row, 0, parent))


def _check_tree(model):
    """parent() and index() agree for every fetched row; rows match the item lists."""
    count = 0
    for index, parent in _walk(model):
        assert index.isValid()
        assert model.parent(index) == parent
        item = model.data_by_index(index)
        assert model.index_for_item(item, index.column()) == index
        parent_item = model.data_by_index(parent)
        assert parent_item.children[index.row()] is item
        assert item.row() == index.row()
        count += 1
    return count


def _items(*names):
    return [itemmodels.TreeModel.TreeItem(obj=name) for name in names]


def _rows(node):
    return [(child.obj, child.row()) for child in node.children]


def test_node_row_follows_child_api_edits():
    root = itemmodels.TreeModel.TreeItem(obj="root")
    for item in _items("a", "b", "c"):
        root.append_child(item)
    assert _rows(root) == [("a", 0), ("b", 1), ("c", 2)]
    root.insert_children(1, _items("x", "y"))
    assert _rows(root) == [("a", 0), ("x", 1), ("y", 2), ("b", 3), ("c", 4)]
    root.insert_children(-1, _items("z"))  # like list slicing: before the last
    assert _rows(root) == [
        ("a", 0),
        ("x", 1),
        ("y", 2),
        ("b", 3),
        ("z", 4),
        ("c", 5),
    ]
    removed = root.remove_children(1, 2)
    assert [i.obj for i in removed] == ["x", "y"]
    assert _rows(root) == [("a", 0), ("b", 1), ("z", 2), ("c", 3)]
    root.set_children(list(reversed(root.children)))
    assert _rows(root) == [("c", 0), ("z", 1), ("b", 2), ("a", 3)]
    assert all(child.parent_item is root for child in root.children)
    assert root.row() == 0


def test_node_row_survives_direct_children_edits():
    root = itemmodels.TreeModel.TreeItem(obj="root")
    for item in _items("a", "b", "c", "d"):
        root.append_child(item)
    [new] = _items("new")
    new.parent_item = root
    root.children.insert(0, new)
    assert _rows(root) == [("new", 0), ("a", 1), ("b", 2), ("c", 3), ("d", 4)]
    del root.children[1]
    root.children.reverse()
    assert _rows(root) == [("d", 0), ("c", 1), ("b", 2), ("new", 3)]
    root.children = root.children[2:]
    assert _rows(root) == [("b", 0), ("new", 1)]
    [orphan] = _items("orphan")
    orphan.parent_item = root  # claims a parent which does not list it
    with pytest.raises(ValueError):  # noqa: PT011
        orphan.row()


class _NoSearchList(list):
    def index(self, *args):
        raise AssertionError("row() searched the sibling list")


def test_treemodel_parent_uses_the_cached_row(qapp):
    model = itemmodels.JsonModel([[i] for i in range(1000)])
    root = model.index(0, 0)
    model.fetchMore(root)
    last = model.index(999, 0, root)
    model.fetchMore(last)
    child = model.index(0, 0, last)
    root_item = model.data_by_index(root)
    root_item.children = _NoSearchList(root_item.children)
    assert model.parent(child) == last
    assert model.index_for_item(model.data_by_index(last)) == last


def test_treemodel_row_cache_direct_edits_and_reset(qapp, qtmodeltester):
    model = itemmodels.JsonModel({"a": [1, 2, 3], "b": {"c": 4}, "d": 5})
    _children(model, model.index(0, 0))
    for row in range(2):
        _children(model, model.index(row, 0, model.index(0, 0)))
    qtmodeltester.check(model, force_py=True)
    root_item = model.data_by_index(model.index(0, 0))
    with model.reset_model():  # a subclass editing the lists without the node API
        root_item.children.reverse()
        a_item = root_item.children[-1]
        del a_item.children[0]
        [extra] = [model.TreeItem(obj=c.obj) for c in a_item.children[:1]]
        extra.parent_item = a_item
        a_item.children.append(extra)
    assert _check_tree(model) == 8 * model.columnCount()
    root = model.index(0, 0)
    assert [model.index(i, 0, root).data() for i in range(3)] == ["d", "b", "a"]
    qtmodeltester.check(model, force_py=True)


def test_pyobj_refresh_tree_keeps_rows_current(qapp):
    data = {"a": 1, "b": [1, 2, 3], "c": 3}
    model = itemmodels.PythonObjectTreeModel([data])
    # the list's row 0 is the dict: fetch its children and those of "b"
    model.fetchMore(model.index(0, 0))
    d = model.index(0, 0)
    b = next(
        model.index(i, 0, d)
        for i in range(model.rowCount(d))
        if model.index(i, 0, d).data() == "b"
    )
    model.fetchMore(b)
    # (no qtmodeltester: it would fetch the endless attribute tree)
    before = _check_tree(model)
    del data["a"]
    data["aa"] = 0
    data["b"].insert(0, 0)
    model.refresh_tree()
    assert _check_tree(model) == before + model.columnCount()
    names = [model.index(i, 0, d).data() for i in range(model.rowCount(d))]
    assert names[:3] == ["b", "c", "aa"]


def test_fsspec_sort_and_remove_keep_rows_current(qapp, qtmodeltester):
    from prettyqt.itemmodels import fsspecmodel

    model = fsspecmodel.FSSpecTreeModel("memory")
    fs = model.fs
    for path in fs.find("/", withdirs=True)[::-1]:
        fs.rm(path, recursive=True)
    for name in "abcdef":
        fs.pipe(f"/d/{name}.txt", b"x")
    model.refresh()
    _children(model, model.index("/d"))
    qtmodeltester.check(model, force_py=True)
    model.sort(0, constants.DESCENDING)
    _check_tree(model)
    assert model.remove("/d/c.txt")
    assert model.mkdir("/d", "new").isValid()
    _check_tree(model)
    d = model.index("/d")
    names = [model.index(i, 0, d).data() for i in range(model.rowCount(d))]
    assert names == ["new", "f.txt", "e.txt", "d.txt", "b.txt", "a.txt"]


# TupleTreeModel child index and set_root_item


def _tree_names(model, parent=None, fetch=True):
    """Nested (name, children) list of all rows, fetching on the way."""
    parent = parent if parent is not None else model.index(-1, -1)
    if fetch and model.canFetchMore(parent):
        model.fetchMore(parent)
    return [
        (model.index(i, 0, parent).data(), _tree_names(model, model.index(i, 0, parent)))
        for i in range(model.rowCount(parent))
    ]


class _NoIterDict(dict):
    def __iter__(self):
        raise AssertionError("the mapping was scanned")

    def keys(self):
        raise AssertionError("the mapping was scanned")

    def items(self):
        raise AssertionError("the mapping was scanned")


TUPLE_MAPPING = {
    ("a", "b", "c"): "abc",
    ("a",): "A",
    ("x", "y"): "xy",
    ("a", "d"): "ad",
}


def test_tupletree_children_come_from_an_index(qapp, qtmodeltester):
    import pathlib

    mapping = dict(TUPLE_MAPPING) | {pathlib.PurePosixPath("x/z"): "xz"}
    model = itemmodels.TupleTreeModel(mapping)
    plain = model.mapping
    model.mapping = _NoIterDict(plain)  # hasChildren / fetch use the index
    assert _tree_names(model) == [
        (
            "root",
            [
                ("A", [("b", [("abc", [])]), ("ad", [])]),
                ("x", [("xy", []), ("xz", [])]),  # "x" is no key: its last part
            ],
        )
    ]
    leaf = model.index(1, 0, model.index(0, 0, model.index(0, 0)))
    assert leaf.data() == "ad"
    assert not model.hasChildren(leaf)
    assert leaf.data(constants.USER_ROLE) == ("a", "d")
    model.mapping = plain
    qtmodeltester.check(model, force_py=True)
    hidden = itemmodels.TupleTreeModel(TUPLE_MAPPING, show_root=False)
    assert [name for name, _ in _tree_names(hidden)] == ["A", "x"]


def test_tupletree_set_root_item_takes_a_mapping(qapp, qtbot):
    model = itemmodels.TupleTreeModel(TUPLE_MAPPING)
    _tree_names(model)
    with qtbot.waitSignals([model.modelAboutToBeReset, model.modelReset]):
        model.set_root_item({("p", "q"): "pq", "r": "R"})
    assert _tree_names(model) == [("root", [("p", [("pq", [])]), ("R", [])])]
    # after editing model.mapping directly, set_root_item() rebuilds the index
    model.mapping["r", "s"] = "rs"
    model.set_root_item(model.mapping)
    assert _tree_names(model)[0][1][1] == ("R", [("rs", [])])
    # a key shows that subtree
    model.set_root_item(("p",))
    assert _tree_names(model) == [("p", [("pq", [])])]


# set_root_item of the xml models parses like the constructor

NEW_XML = "<new><x/><y><z/></y></new>"


def _xml_inputs(kind):
    import xml.etree.ElementTree as ET

    match kind:
        case "xml":
            return [
                NEW_XML,
                NEW_XML.encode(),
                io.StringIO(NEW_XML),
                ET.ElementTree(ET.fromstring(NEW_XML)),
                ET.fromstring(NEW_XML),
            ]
        case "lxml":
            etree = _lxml().etree
            return [
                NEW_XML,
                NEW_XML.encode(),
                etree.ElementTree(etree.XML(NEW_XML)),
                etree.XML(NEW_XML),
            ]
        case _:
            etree = _lxml().etree
            return [
                NEW_XML,
                NEW_XML.encode(),
                io.BytesIO(NEW_XML.encode()),
                etree.XML(NEW_XML),
            ]


def _xml_model(kind, data):
    match kind:
        case "xml":
            return itemmodels.XmlModel(data)
        case "lxml":
            return _lxml().LxmlModel(data)
        case _:
            return _lxml().LazyLxmlModel(data)


@pytest.mark.parametrize("kind", ["xml", "lxml", "lazylxml"])
def test_xml_set_root_item_parses_like_the_constructor(qapp, qtbot, kind):
    for data in _xml_inputs(kind):
        model = _xml_model(kind, XML_DECL)
        _children(model, model.index(0, 0))
        with qtbot.waitSignals([model.modelAboutToBeReset, model.modelReset]):
            model.set_root_item(data)
        root = model.index(0, 0)
        assert root.data() == "new", type(data)
        assert _children(model, root) == ["x", "y"]
        assert _children(model, model.index(1, 0, root)) == ["z"]
    with pytest.raises(TypeError):
        model.set_root_item(42)


def test_lxml_set_root_item_replaces_the_tree(qapp):
    model = _lxml().LxmlModel(XML_DECL)
    model.set_root_item(NEW_XML)
    [z] = model.get_indexes_from_xpath("y/z")
    assert z.data() == "z"
    assert z.parent().parent() == model.index(0, 0)


# PythonObjectTreeModel: bounded Str / Repr / Pretty print


class _CountingRepr:
    calls = 0

    def __repr__(self):
        type(self).calls += 1
        return "C"


def _pyobj_text(value, column):
    model = itemmodels.PythonObjectTreeModel({"v": value})
    if column == "Pretty print":
        col = itemmodels.pythonobjecttreemodel.PrettyPrintColumn(model)
        return col.get_data(
            model.data_by_index(model.index(0, 0)), constants.DISPLAY_ROLE
        )
    return model.index(0, _column(model, column)).data()


@pytest.mark.parametrize("column", ["Str", "Repr", "Pretty print"])
def test_pyobj_text_columns_are_bounded(qapp, column):
    from prettyqt.itemmodels.pythonobjecttreemodel import MAX_TEXT_LENGTH

    big_list = list(range(1_000_000))
    text = _pyobj_text(big_list, column)
    assert len(text) <= MAX_TEXT_LENGTH
    assert "".join(text.split()).startswith("[0,1,2,")
    assert "..." in text
    nested = [[list(range(1000)) for _ in range(100)] for _ in range(100)]
    assert len(_pyobj_text(nested, column)) <= MAX_TEXT_LENGTH
    big_str = "x" * 1_000_000
    text = _pyobj_text(big_str, column)
    assert len(text) <= MAX_TEXT_LENGTH
    assert text.lstrip("'").startswith("xxx")
    # the elements' reprs are not all built
    _CountingRepr.calls = 0
    _pyobj_text([_CountingRepr() for _ in range(100_000)], column)
    assert _CountingRepr.calls < 1000  # noqa: PLR2004


@pytest.mark.parametrize("column", ["Str", "Repr", "Pretty print"])
def test_pyobj_text_columns_keep_small_values(qapp, column):
    import pprint

    values = [
        {"b": 1, "a": [1, 2, (3,)], "c": {4}},  # insertion order, not sorted
        "text",
        12345,
        frozenset({1}),
        _func,
    ]
    for value in values:
        match column:
            case "Str":
                expected = str(value)
            case "Repr":
                expected = repr(value)
            case _:
                expected = pprint.pformat(value, indent=4)
        assert _pyobj_text(value, column) == expected


@pytest.mark.parametrize("column", ["Str", "Repr", "Pretty print"])
def test_pyobj_raising_repr_inside_a_container(qapp, column):
    text = _pyobj_text([1, _RaisingRepr(), 2], column)
    assert "ValueError" in text
    assert text.startswith("[1, ")
