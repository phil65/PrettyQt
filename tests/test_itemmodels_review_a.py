"""Model/view contract tests for the item model base classes.

TreeModel, ColumnItemModel / ColumnTableModel, ListMixin, ModelMixin, NestedModel and
SelectionMixin: editing, structure changes and persistent indexes.
"""

from typing import ClassVar

import pytest

from prettyqt import constants, core, itemmodels


class Item(itemmodels.NestedItem):
    def __init__(self, name: str, **kwargs):
        super().__init__(**kwargs)
        self.name = name


def rename(item: Item, value: str):
    item.name = value


class Nested(itemmodels.NestedModel):
    LABELS: ClassVar = {0: lambda x: x.name}
    SET_DATA: ClassVar = {0: rename}


class Flat(itemmodels.ListMixin, itemmodels.ModelMixin, core.AbstractTableModel):
    HEADER: ClassVar = ["Name"]
    LABELS: ClassVar = {0: lambda x: x.name}
    SET_DATA: ClassVar = {0: rename}


def nested_items() -> list[Item]:
    return [
        Item("b", children=[Item("b1"), Item("b2")]),
        Item("a", children=[Item("a1")]),
    ]


def test_nestedmodel_constructor_items(qapp):
    items = nested_items()
    model = Nested(items=items)
    assert model.rowCount() == len(items)
    assert model.index(1, 0).data() == "a"


def test_nestedmodel_parent_of_appended_items(qapp):
    """Top-level items added via the list API have no parent set."""
    model = Nested()
    for item in nested_items():
        model.append(item)
    a = model.index(1, 0)
    a1 = model.index(0, 0, a)
    assert a1.data() == "a1"
    assert model.parent(a1) == a


def test_nestedmodel_sort_and_set_list(qapp, qtmodeltester):
    model = Nested(items=nested_items())
    qtmodeltester.check(model, force_py=False)
    a1 = core.PersistentModelIndex(model.index(0, 0, model.index(1, 0)))
    b = core.PersistentModelIndex(model.index(0, 0))
    model.sort(0)
    assert [model.index(i, 0).data() for i in range(2)] == ["a", "b"]
    assert b.row() == 1
    assert b.data() == "b"
    # child indexes keep pointing to the same item
    assert a1.data() == "a1"
    assert a1.parent() == model.index(0, 0)
    model.set_list([Item("c")])
    assert model.rowCount() == 1
    assert model.index(0, 0).data() == "c"
    model.append(Item("d", children=[Item("d1")]))
    assert model.index(0, 0, model.index(1, 0)).data() == "d1"
    qtmodeltester.check(model, force_py=True)


def test_listmixin_user_role_set_data_ignores_child_indexes(qapp):
    model = Nested(items=nested_items())
    b1 = model.index(0, 0, model.index(0, 0))
    model.setData(b1, Item("x"), constants.USER_ROLE)
    assert model.items[0].name == "b"


def test_modelmixin_set_data_invalid_index(qapp):
    model = Flat([Item("a"), Item("b")])
    assert model.setData(core.ModelIndex(), "x") is False
    assert [i.name for i in model.items] == ["a", "b"]


def test_modelmixin_header_data_out_of_range(qapp):
    model = Flat([Item("a")])
    assert model.headerData(0, constants.HORIZONTAL) == "Name"
    assert model.headerData(-1, constants.HORIZONTAL) is None
    assert model.headerData(1, constants.HORIZONTAL) is None


def test_modelmixin_set_data_nested_emits_for_edited_index(qapp):
    model = Nested(items=nested_items())
    parent = model.index(0, 0)
    b2 = model.index(1, 0, parent)
    emitted = []
    model.dataChanged.connect(lambda tl, br, *_: emitted.append((tl, br)))
    assert model.setData(b2, "renamed")
    assert b2.data() == "renamed"
    assert len(emitted) == 1
    top_left, bottom_right = emitted[0]
    assert top_left.row() == bottom_right.row() == 1
    assert top_left.parent() == parent
    assert bottom_right.parent() == parent


def test_listmixin_add_items_position_out_of_range(qapp, qtmodeltester):
    model = Flat([Item("a"), Item("b")])
    qtmodeltester.check(model, force_py=False)
    inserted = []
    model.rowsAboutToBeInserted.connect(lambda _p, first, last: inserted.append(first))
    model.add_items([Item("c")], position=10)
    assert inserted == [2]
    assert [i.name for i in model.items] == ["a", "b", "c"]
    model.add_items([Item("d")], position=-10)
    assert inserted == [2, 0]
    assert [i.name for i in model.items] == ["d", "a", "b", "c"]


def test_listmixin_setitem_out_of_range(qapp):
    model = Flat([Item("a")])
    with pytest.raises(IndexError):
        model[5] = Item("x")
    with pytest.raises(IndexError):
        model[-5] = Item("x")
    model[-1] = Item("z")
    assert model.items[0].name == "z"


class _TableModel(core.AbstractTableModel):
    def __init__(self):
        super().__init__()
        self._items = ["a", "b"]

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self._items)

    def columnCount(self, parent=None):
        return 2

    def data(self, index, role=constants.DISPLAY_ROLE):
        if index.isValid() and role in (constants.DISPLAY_ROLE, constants.USER_ROLE):
            return self._items[index.row()]
        return None

    def setData(self, index, value, role=constants.EDIT_ROLE):
        return False


class _SelectionModel(itemmodels.SelectionMixin, _TableModel):
    """Checkable via SelectionMixin in column 1 only."""

    CHECKSTATE: ClassVar = {1: lambda x: x}


def test_selection_mixin_checkstate_column(qapp):
    model = _SelectionModel()
    col0, col1 = model.index(0, 0), model.index(0, 1)
    assert model.flags(col1) & constants.IS_CHECKABLE
    assert not model.flags(col0) & constants.IS_CHECKABLE
    # only checkable columns report a check state
    assert model.data(col0, constants.CHECKSTATE_ROLE) is None
    assert model.data(col1, constants.CHECKSTATE_ROLE) == constants.CheckState.Unchecked
    assert model.setData(col1, constants.CheckState.Checked, constants.CHECKSTATE_ROLE)
    assert model.data(col1, constants.CHECKSTATE_ROLE) == constants.CheckState.Checked
    assert model.selected == {"a": True}
    # other rows are not affected
    assert model.data(model.index(1, 1), constants.CHECKSTATE_ROLE) == (
        constants.CheckState.Unchecked
    )
    # non-checkable column: not handled by the mixin
    checked = constants.CheckState.Checked
    assert not model.setData(col0, checked, constants.CHECKSTATE_ROLE)
    assert None not in model.selected


class NameColumn(itemmodels.ColumnItem):
    name = "Name"

    def get_data(self, item, role):
        match role:
            case constants.DISPLAY_ROLE:
                return item.name
        return None


def test_columntablemodel_drag_and_drop_flags(qapp):
    model = itemmodels.ColumnTableModel(
        [Item("a"), Item("b"), Item("c")], columns=[NameColumn], mime_type="x-test"
    )
    assert model.flags(model.index(0, 0)) & constants.DRAG_ENABLED
    assert model.flags(core.ModelIndex()) & constants.DROP_ENABLED
    # internal move: drag row 0 to the end
    mime = model.mimeData([model.index(0, 0)])
    model.dropMimeData(mime, constants.MOVE_ACTION, -1, -1, core.ModelIndex())
    assert [i.name for i in model.items] == ["b", "c", "a"]
    # without mime type no drag and drop
    plain = itemmodels.ColumnTableModel([Item("a")], columns=[NameColumn])
    assert not plain.flags(plain.index(0, 0)) & constants.DRAG_ENABLED
    assert not plain.flags(core.ModelIndex()) & constants.DROP_ENABLED


def test_columntablemodel_keeps_subclass_mime_type(qapp):
    class Model(itemmodels.ColumnTableModel):
        MIME_TYPE = "x-sub"

    model = Model([Item("a")], columns=[NameColumn])
    assert model.MIME_TYPE == "x-sub"
    assert model.mimeTypes() == ["x-sub"]
    assert model.flags(model.index(0, 0)) & constants.DRAG_ENABLED
    assert Model([], columns=[NameColumn], mime_type="x-other").MIME_TYPE == "x-other"


# ModelMixin.setData: only None is refused


@pytest.mark.parametrize("value", ["", 0, False])
def test_modelmixin_set_data_accepts_falsy_values(qapp, value):
    model = Flat([Item("a")])
    assert model.setData(model.index(0, 0), value)
    assert model.items[0].name == value


def test_modelmixin_set_data_refuses_none(qapp):
    model = Flat([Item("a")])
    assert not model.setData(model.index(0, 0), None)
    assert model.items[0].name == "a"


# ListMixin drag & drop: internal moves only


class DragFlat(Flat):
    MIME_TYPE = "x-test-list"


def _flat_names(model) -> list[str]:
    return [i.name for i in model.items]


def test_listmixin_refuses_drop_from_other_model(qapp):
    source = DragFlat([Item("a"), Item("b")])
    target = DragFlat([Item("x"), Item("y")])
    mime = source.mimeData([source.index(0, 0)])
    parent = core.ModelIndex()
    assert not target.canDropMimeData(mime, constants.MOVE_ACTION, 0, 0, parent)
    with_layout = []
    target.layoutChanged.connect(lambda *_: with_layout.append(True))
    assert not target.dropMimeData(mime, constants.MOVE_ACTION, 0, 0, parent)
    assert with_layout == []
    assert _flat_names(target) == ["x", "y"]
    assert _flat_names(source) == ["a", "b"]


def test_listmixin_internal_move_still_works(qapp):
    model = DragFlat([Item("a"), Item("b"), Item("c")])
    c = core.PersistentModelIndex(model.index(2, 0))
    mime = model.mimeData([model.index(2, 0)])
    parent = core.ModelIndex()
    assert model.canDropMimeData(mime, constants.MOVE_ACTION, 0, 0, parent)
    # returns False: the model moved the rows itself, the view must not remove them.
    assert not model.dropMimeData(mime, constants.MOVE_ACTION, 0, 0, parent)
    assert _flat_names(model) == ["c", "a", "b"]
    assert c.row() == 0


def test_listmixin_refuses_foreign_or_broken_mime_data(qapp):
    model = DragFlat([Item("a"), Item("b")])
    parent = core.ModelIndex()
    plain = core.MimeData()
    plain.setData(model.MIME_TYPE, core.QByteArray(b"[0]"))  # rows without a source
    broken = core.MimeData()
    broken.setData(model.MIME_TYPE, core.QByteArray(b"not json"))
    for mime in (plain, broken, core.MimeData()):
        assert not model.canDropMimeData(mime, constants.MOVE_ACTION, 0, 0, parent)
        assert not model.dropMimeData(mime, constants.MOVE_ACTION, 0, 0, parent)
    assert _flat_names(model) == ["a", "b"]


def test_columntablemodel_refuses_drop_from_other_model(qapp):
    def make(*names):
        items = [Item(n) for n in names]
        return itemmodels.ColumnTableModel(items, columns=[NameColumn], mime_type="x")

    source, target = make("a", "b"), make("x", "y")
    mime = source.mimeData([source.index(1, 0)])
    assert not target.dropMimeData(mime, constants.MOVE_ACTION, 0, 0, core.ModelIndex())
    assert _flat_names(target) == ["x", "y"]


# NestedModel: only top-level items can be dragged


class DragNested(Nested):
    MIME_TYPE = "x-test-nested"


def test_nestedmodel_only_top_level_items_are_draggable(qapp):
    model = DragNested(items=nested_items())
    b = model.index(0, 0)
    b1 = model.index(0, 0, b)
    assert model.flags(b) & constants.DRAG_ENABLED
    assert not model.flags(b1) & constants.DRAG_ENABLED
    assert model.flags(b1) & constants.IS_SELECTABLE
    assert model.flags(b1) & constants.IS_EDITABLE


def test_nestedmodel_mime_data_ignores_children(qapp):
    model = DragNested(items=nested_items())
    b, a = model.index(0, 0), model.index(1, 0)
    a1 = model.index(0, 0, a)
    parent = core.ModelIndex()
    # a1 is row 0 below "a": it must not move the top-level item "b" (row 0).
    mime = model.mimeData([a1])
    assert not model.canDropMimeData(mime, constants.MOVE_ACTION, -1, 0, parent)
    model.dropMimeData(mime, constants.MOVE_ACTION, -1, 0, parent)
    assert [i.name for i in model.items] == ["b", "a"]
    # mixed: only the top-level item moves
    mime = model.mimeData([a1, b])
    model.dropMimeData(mime, constants.MOVE_ACTION, -1, 0, parent)
    assert [i.name for i in model.items] == ["a", "b"]
    assert [i.name for i in model.items[0].children] == ["a1"]


# ModelMixin / get_model typing: Qt passes QModelIndex or QPersistentModelIndex


def test_modelmixin_index_annotations_take_persistent_indexes():
    """Subclasses mixing ModelMixin with a Qt model type-check without ignores."""
    import annotationlib

    for method in (itemmodels.ModelMixin.flags, itemmodels.ModelMixin.data):
        hints = annotationlib.get_annotations(method, format=annotationlib.Format.STRING)
        assert hints["index"] == "core.QModelIndex | core.QPersistentModelIndex"


def test_modelmixin_flags_and_data_with_persistent_index(qapp):
    model = Flat(items=[Item("a")])
    persistent = core.QPersistentModelIndex(model.index(0, 0))
    assert model.flags(persistent) == model.flags(model.index(0, 0))
    assert model.flags(persistent) & constants.IS_EDITABLE
    assert model.data(persistent) == "a"


def test_get_model_with_model_type(qtbot):
    from typing import assert_type

    from prettyqt import widgets

    view = widgets.TableView()
    qtbot.addWidget(view)
    with pytest.raises(TypeError, match="got NoneType"):
        view.get_model(model_type=Flat)
    model = Flat(items=[Item("a")])
    view.set_model(model)
    view.proxifier.transpose()
    found = view.get_model(skip_proxies=True, model_type=Flat)
    assert_type(found, Flat)
    assert found is model
    assert_type(view.get_model(), core.QAbstractItemModel)
    with pytest.raises(TypeError, match="Expected a Flat model, got TransposeProxyModel"):
        view.get_model(model_type=Flat)
