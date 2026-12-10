"""Review of the models over live Qt objects.

WidgetHierarchyModel, LayoutHierarchyModel, QObjectPropertiesModel,
WidgetsDetailsModel and ModelIndexModel.
"""

import pytest

from prettyqt import constants, core, gui, itemmodels, qt, widgets
from prettyqt.qt import QtCore


WIDGET_ROLE = itemmodels.widgethierarchymodel.BaseHierarchyModel.Roles.WidgetRole
ROLES = [
    constants.DISPLAY_ROLE,
    constants.EDIT_ROLE,
    constants.CHECKSTATE_ROLE,
    constants.USER_ROLE,
    constants.TOOLTIP_ROLE,
    constants.FONT_ROLE,
    constants.BACKGROUND_ROLE,
    WIDGET_ROLE,
]


def delete_now(obj: core.QObject):
    """Delete the C++ object right away; the Python wrapper stays, marked deleted.

    The binding's own delete: `deleteLater()` plus flushing all posted deletes
    also deleted other tests' objects and could double-free (PySide6 segfault).
    """
    if qt.API == "pyside6":
        import shiboken6

        shiboken6.delete(obj)
    else:
        from PyQt6 import sip

        sip.delete(obj)


def read_all(model, parent=None, depth: int = 5):
    """Call every read method of the model on every index (fetching lazily)."""
    parent = parent or core.ModelIndex()
    for section in range(-1, model.columnCount(parent) + 1):
        for orientation in (constants.HORIZONTAL, constants.VERTICAL):
            model.headerData(section, orientation, constants.DISPLAY_ROLE)
    if not isinstance(model, QtCore.QAbstractTableModel):  # private in PyQt6
        model.hasChildren(parent)
    if model.canFetchMore(parent):
        model.fetchMore(parent)
    for row in range(model.rowCount(parent)):
        for column in range(model.columnCount(parent)):
            index = model.index(row, column, parent)
            model.flags(index)
            for role in ROLES:
                model.data(index, role)
            index.parent()
        if depth > 0:
            read_all(model, model.index(row, 0, parent), depth - 1)


def column_of(model, name: str) -> int:
    for section in range(model.columnCount()):
        if model.headerData(section, constants.HORIZONTAL) == name:
            return section
    raise KeyError(name)


def make_widget():
    """Widget with a button and a nested layout holding a label."""
    widget = widgets.Widget()
    layout = widgets.VBoxLayout(widget)
    button = widgets.PushButton("x")
    layout.add(button)
    inner = widgets.HBoxLayout()
    layout.addLayout(inner)
    inner.add(widgets.Label("q"))
    return widget, button


def child_names(model, parent):
    if model.canFetchMore(parent):
        model.fetchMore(parent)
    return [model.index(i, 0, parent).data() for i in range(model.rowCount(parent))]


# WidgetHierarchyModel / LayoutHierarchyModel


def test_layouthierarchy_keeps_falsy_widgets(qapp):
    # an unchecked button is falsy (AbstractButtonMixin.__bool__): it must still show.
    widget, _button = make_widget()
    model = itemmodels.LayoutHierarchyModel(widget)
    root = model.index(0, 0)
    assert child_names(model, root) == ["PushButton", "HBoxLayout"]


def test_layouthierarchy_layout_column_of_a_layout_row(qapp):
    widget, _button = make_widget()
    model = itemmodels.LayoutHierarchyModel(widget)
    root = model.index(0, 0)
    child_names(model, root)
    layout_col = column_of(model, "Layout")
    assert model.index(0, layout_col).data() == "VBoxLayout"
    # a layout row has no layout of its own (QLayout.layout() returns the layout)
    layout_row = model.index(1, layout_col, root)
    assert model.index(1, 0, root).data() == "HBoxLayout"
    assert layout_row.data() == ""


@pytest.mark.parametrize(
    "cls", [itemmodels.WidgetHierarchyModel, itemmodels.LayoutHierarchyModel]
)
def test_hierarchy_deleted_child(qapp, cls):
    widget, button = make_widget()
    model = cls(widget)
    root = model.index(0, 0)
    child_names(model, root)
    delete_now(button)
    read_all(model)
    index = model.index(0, 0, root)
    assert index.data() == "PushButton"
    assert index.data(WIDGET_ROLE) is None
    enabled = model.index(0, column_of(model, "enabled"), root)
    assert enabled.data(constants.CHECKSTATE_ROLE) is None
    assert not model.flags(enabled) & constants.IS_CHECKABLE
    assert not model.setData(
        enabled, constants.CheckState.Unchecked, constants.CHECKSTATE_ROLE
    )
    name = model.index(0, column_of(model, "objectName"), root)
    assert not model.setData(name, "new")


@pytest.mark.parametrize("fetch_first", [False, True])
@pytest.mark.parametrize(
    "cls", [itemmodels.WidgetHierarchyModel, itemmodels.LayoutHierarchyModel]
)
def test_hierarchy_deleted_root(qapp, cls, fetch_first):
    widget, _button = make_widget()
    model = cls(widget)
    if fetch_first:
        read_all(model)
    delete_now(widget)
    read_all(model)
    assert model.index(0, 0).data() == "Widget"
    assert model.index(0, 0).data(WIDGET_ROLE) is None


def test_hierarchy_header_out_of_range(qapp):
    widget, _button = make_widget()
    model = itemmodels.WidgetHierarchyModel(widget)
    assert model.headerData(-1, constants.HORIZONTAL) is None
    assert model.headerData(model.columnCount(), constants.HORIZONTAL) is None


# QObjectPropertiesModel


def test_qobjectproperties_deleted_object(qapp):
    widget = widgets.LineEdit("abc")
    model = itemmodels.QObjectPropertiesModel(widget)
    row = next(r for r in range(model.rowCount()) if model.index(r, 0).data() == "text")
    assert model.index(row, 1).data() == "abc"
    delete_now(widget)
    read_all(model)
    assert model.index(row, 0).data() == "text"
    assert model.index(row, 1).data() == ""
    assert model.index(row, 1).data(constants.EDIT_ROLE) is None
    assert not model.setData(model.index(row, 1), "new")


def test_qobjectproperties_header_out_of_range(qapp):
    model = itemmodels.QObjectPropertiesModel(widgets.Widget())
    assert model.headerData(-1, constants.HORIZONTAL) is None
    assert model.headerData(model.columnCount(), constants.HORIZONTAL) is None
    assert model.headerData(0, constants.VERTICAL) == "0"
    assert model.headerData(-1, constants.VERTICAL) is None
    assert model.headerData(model.rowCount(), constants.VERTICAL) is None


# WidgetsDetailsModel


def test_widgetsdetails_deleted_item(qapp):
    items = [widgets.PushButton("a"), widgets.PushButton("b")]
    model = itemmodels.WidgetsDetailsModel(items)
    text = column_of(model, "text")
    assert model.index(0, text).data() == "a"
    delete_now(items[0])
    read_all(model)
    assert model.index(0, text).data() == ""
    assert model.index(1, text).data() == "b"
    assert model.headerData(0, constants.VERTICAL) == "<deleted PushButton>"
    assert not model.setData(model.index(0, text), "new")


def test_widgetsdetails_header_out_of_range(qapp):
    model = itemmodels.WidgetsDetailsModel([widgets.PushButton("a")])
    assert model.headerData(-1, constants.HORIZONTAL) is None
    assert model.headerData(model.columnCount(), constants.HORIZONTAL) is None
    assert model.headerData(-1, constants.VERTICAL) is None
    assert model.headerData(1, constants.VERTICAL) is None


def test_widgetsdetails_empty(qapp, qtmodeltester):
    model = itemmodels.WidgetsDetailsModel([])
    assert model.rowCount() == 0
    assert model.columnCount() == 0
    qtmodeltester.check(model, force_py=True)


# ModelIndexModel


def make_source():
    source = gui.StandardItemModel()
    for text in "abc":
        source.appendRow(gui.StandardItem(text))
    return source


def test_modelindex_persistent_setdata(qapp):
    source = make_source()
    model = itemmodels.ModelIndexModel([QtCore.QPersistentModelIndex(source.index(1, 0))])
    edit_col = column_of(model, "Edit role")
    assert model.flags(model.index(0, edit_col)) & constants.IS_EDITABLE
    assert model.setData(model.index(0, edit_col), "X")
    assert source.index(1, 0).data() == "X"
    # the persistent index follows its row
    source.removeRow(0)
    assert model.index(0, edit_col).data(constants.EDIT_ROLE) == "X"
    assert model.index(0, 1).data() == "0"


def test_modelindex_supports_persistent(qapp):
    source = make_source()
    assert itemmodels.ModelIndexModel.supports([
        QtCore.QPersistentModelIndex(source.index(0, 0))
    ])


@pytest.mark.parametrize("how", ["remove_row", "delete_model"])
def test_modelindex_source_gone(qapp, how):
    source = make_source()
    model = itemmodels.ModelIndexModel([QtCore.QPersistentModelIndex(source.index(1, 0))])
    if how == "remove_row":
        source.removeRow(1)
    else:
        delete_now(source)
    read_all(model)
    edit_col = column_of(model, "Edit role")
    assert model.index(0, 1).data() == "-1"
    assert not model.flags(model.index(0, edit_col)) & constants.IS_EDITABLE
    assert not model.setData(model.index(0, edit_col), "X")
    model.set_use_model_roles(True)
    read_all(model)


def test_modelindex_header_out_of_range(qapp):
    source = make_source()
    model = itemmodels.ModelIndexModel([source.index(0, 0)])
    assert model.headerData(-1, constants.HORIZONTAL) is None
    assert model.headerData(model.columnCount(), constants.HORIZONTAL) is None
    assert model.headerData(0, constants.VERTICAL) == "0"
    assert model.headerData(1, constants.VERTICAL) is None
    assert model.headerData(-1, constants.VERTICAL) is None


def test_display_text_names_qt_enums_and_flags():
    from prettyqt.core.abstractitemmodel import AbstractItemModelMixin

    to_text = AbstractItemModelMixin.to_display_text
    # Qt enums / flags are IntEnum / IntFlag: named, not shown as numbers
    assert to_text(constants.FocusPolicy.StrongFocus) == "StrongFocus"
    align = constants.AlignmentFlag.AlignLeft | constants.AlignmentFlag.AlignVCenter
    assert set(to_text(align).split("|")) == {"AlignLeft", "AlignVCenter"}
    assert to_text(5) == "5"
    assert to_text(True) == "True"


def test_properties_view_switches_away_from_falsy_and_deleted_objects(qtbot):
    from prettyqt import custom_widgets

    view = custom_widgets.QObjectPropertiesTableView()
    qtbot.addWidget(view)
    unchecked = widgets.CheckBox()  # falsy: an unchecked button
    view.set_qobject(unchecked)
    old_model = view.get_model(skip_proxies=True)
    changes = []
    old_model.layoutChanged.connect(lambda *_: changes.append(1))
    view.set_qobject(widgets.Widget())
    # the old object's notify signals no longer reach the old model
    unchecked.setChecked(True)
    assert changes == []

    gone = widgets.PushButton()
    view.set_qobject(gone)
    gone.deleteLater()
    qtbot.wait(10)
    view.set_qobject(widgets.Widget())  # must not raise for the deleted object
