"""Review of the models over live Qt objects.

WidgetHierarchyModel, LayoutHierarchyModel, QObjectPropertiesModel,
WidgetsDetailsModel and ModelIndexModel.
"""

from typing import Any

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
    delete_now(button)  # the row goes away right away, no event loop needed
    read_all(model)
    assert "PushButton" not in child_names(model, root)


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
    assert model.rowCount() == 0
    model.set_base_class("QObject")  # rebuilding without the object: still empty
    assert model.rowCount() == 0


def test_hierarchy_header_out_of_range(qapp):
    widget, _button = make_widget()
    model = itemmodels.WidgetHierarchyModel(widget)
    assert model.headerData(-1, constants.HORIZONTAL) is None
    assert model.headerData(model.columnCount(), constants.HORIZONTAL) is None


# live tracking of WidgetHierarchyModel / LayoutHierarchyModel

HIERARCHY_MODELS = [itemmodels.WidgetHierarchyModel, itemmodels.LayoutHierarchyModel]


@pytest.fixture
def no_tracking_errors(caplog):
    """The tracking logs (instead of raising, fatal on PyQt6): fail on any error."""
    yield
    logger = itemmodels.widgethierarchymodel.logger.name
    errors = [r for r in caplog.records if r.name == logger and r.levelname == "ERROR"]
    assert not errors


@pytest.fixture
def testers(qtmodeltester, capfd, no_tracking_errors):
    """Connect the Python and the C++ model tester; the C++ one only warns."""

    def connect(model):
        qtmodeltester.check(model, force_py=True)
        qtmodeltester.check(model, force_py=False)
        return model

    yield connect
    assert "FAIL!" not in capfd.readouterr().err


def destroyed_receivers(obj) -> int:
    """Count the connections to obj.destroyed.

    Compare with a baseline: on xcb the platform connects to it as well.
    """
    if qt.API == "pyside6":
        return obj.receivers(QtCore.SIGNAL("destroyed(QObject*)"))
    return obj.receivers(obj.destroyed)


def fetch_all(model, parent=None):
    parent = parent or core.ModelIndex()
    if model.canFetchMore(parent):
        model.fetchMore(parent)
    for row in range(model.rowCount(parent)):
        fetch_all(model, model.index(row, 0, parent))


def wait_names(qtbot, model, parent, expected):
    qtbot.waitUntil(lambda: child_names(model, parent) == expected, timeout=1000)


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_tracks_added_child(qtbot, testers, cls):
    widget, _button = make_widget()
    qtbot.addWidget(widget)
    model = testers(cls(widget))
    root = model.index(0, 0)
    before = child_names(model, root)
    if cls is itemmodels.WidgetHierarchyModel:
        # ChildAdded arrives while the LineEdit is still a QWidget: the row must get
        # the finished class.
        widgets.LineEdit(parent=widget)
        core.Object(widget)  # not a QWidget: filtered by the base class
    else:
        widget.layout().addWidget(widgets.LineEdit())
    wait_names(qtbot, model, root, [*before, "LineEdit"])
    read_all(model)


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_tracks_child_added_to_childless_object(qtbot, testers, cls):
    widget = widgets.Widget()
    qtbot.addWidget(widget)
    model = testers(cls(widget))
    root = model.index(0, 0)
    assert child_names(model, root) == []
    assert not model.hasChildren(root)
    if cls is itemmodels.WidgetHierarchyModel:
        widgets.PushButton(parent=widget)
    else:
        layout = widgets.VBoxLayout(widget)
        layout.addWidget(widgets.PushButton())
    wait_names(qtbot, model, root, ["PushButton"])
    assert model.hasChildren(root)


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_tracks_reparented_away_child(qtbot, testers, cls):
    widget, button = make_widget()
    qtbot.addWidget(widget)
    model = testers(cls(widget))
    root = model.index(0, 0)
    before = child_names(model, root)
    button.setParent(None)
    qtbot.addWidget(button)
    wait_names(qtbot, model, root, [n for n in before if n != "PushButton"])


def test_layouthierarchy_tracks_layout_changes_of_visible_widget(qtbot, testers):
    widget, button = make_widget()
    qtbot.addWidget(widget)
    widget.show()
    model = testers(itemmodels.LayoutHierarchyModel(widget))
    root = model.index(0, 0)
    fetch_all(model)
    inner = model.index(1, 0, root)
    assert child_names(model, inner) == ["Label"]
    layout = widget.layout()
    layout.removeWidget(button)  # no ChildRemoved: the button stays a child
    wait_names(qtbot, model, root, ["HBoxLayout"])
    inner = model.index(0, 0, root)
    inner_layout = inner.data(WIDGET_ROLE)
    inner_layout.addWidget(button)  # a nested layout
    wait_names(qtbot, model, inner, ["Label", "PushButton"])
    layout.addLayout(widgets.GridLayout())
    wait_names(qtbot, model, root, ["HBoxLayout", "GridLayout"])


@pytest.mark.parametrize("container", ["tab", "stacked", "splitter", "toolbox"])
def test_layouthierarchy_tracks_container_pages(qtbot, testers, container):
    widget: Any = {
        "tab": widgets.TabWidget,
        "stacked": widgets.StackedWidget,
        "splitter": widgets.Splitter,
        "toolbox": widgets.ToolBox,
    }[container]()
    qtbot.addWidget(widget)
    model = testers(itemmodels.LayoutHierarchyModel(widget))
    root = model.index(0, 0)
    assert child_names(model, root) == []
    page = widgets.Label("page")
    match container:
        case "tab":
            widget.addTab(page, "a")
        case "toolbox":
            widget.addItem(page, "a")
        case _:
            widget.addWidget(page)
    wait_names(qtbot, model, root, ["Label"])
    match container:
        case "tab":
            widget.removeTab(0)
        case "toolbox":
            widget.removeItem(0)
        case "stacked":
            widget.removeWidget(page)
        case "splitter":
            page.setParent(None)
            qtbot.addWidget(page)
    wait_names(qtbot, model, root, [])


def test_widgethierarchy_tracks_moved_child(qtbot, testers):
    widget = widgets.Widget()
    qtbot.addWidget(widget)
    first = widgets.Frame(widget)
    second = widgets.GroupBox(widget)
    label = widgets.Label("x", parent=first)
    model = testers(itemmodels.WidgetHierarchyModel(widget))
    fetch_all(model)
    root = model.index(0, 0)
    first_index, second_index = model.index(0, 0, root), model.index(1, 0, root)
    assert child_names(model, first_index) == ["Label"]
    assert child_names(model, second_index) == []
    label.setParent(second)
    wait_names(qtbot, model, second_index, ["Label"])
    assert child_names(model, first_index) == []
    assert model.index(0, 0, second_index).data(WIDGET_ROLE) is label


def find_row(model, parent, name: str):
    for row in range(model.rowCount(parent)):
        if model.index(row, 0, parent).data() == name:
            return model.index(row, 0, parent)
    raise KeyError(name)


@pytest.mark.parametrize("show_root", [True, False])
@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_deleting_expanded_objects(qtbot, testers, cls, show_root):
    widget, button = make_widget()
    model = testers(cls(widget, show_root=show_root))
    fetch_all(model)
    top = model.index(0, 0) if show_root else core.ModelIndex()
    delete_now(button)  # rows go away right away
    assert "PushButton" not in child_names(model, top)
    if cls is itemmodels.LayoutHierarchyModel:
        # an expanded layout row with a label below it
        inner = find_row(model, top, "HBoxLayout").data(WIDGET_ROLE)
        delete_now(inner)
        assert child_names(model, top) == []
    read_all(model)
    delete_now(widget)
    assert model.rowCount() == 0
    read_all(model)
    qtbot.wait(5)  # pending updates for the deleted objects do nothing


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_deleting_parent_with_cpp_created_children(qtbot, testers, cls):
    # a tab widget creates its stacked widget and tab bar in C++
    widget = widgets.Widget()
    layout = widgets.VBoxLayout(widget)
    tabs = widgets.TabWidget()
    layout.addWidget(tabs)
    tabs.addTab(widgets.Label("a"), "a")
    model = cls(widget)
    model.set_base_class("QObject")
    # connected after the reset: pytest-qt's testers fetch from their modelReset slots
    testers(model)
    fetch_all(model)
    read_all(model)
    delete_now(tabs)
    read_all(model)
    delete_now(widget)
    assert model.rowCount() == 0
    qtbot.wait(5)


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_model_deleted_first(qtbot, cls, no_tracking_errors):
    widget, button = make_widget()
    base = {obj: destroyed_receivers(obj) for obj in (widget, button)}
    model = cls(widget)
    fetch_all(model)
    assert destroyed_receivers(button) > base[button]
    delete_now(model)
    assert destroyed_receivers(widget) == base[widget]
    assert destroyed_receivers(button) == base[button]
    widgets.PushButton(parent=widget)
    widget.layout().addWidget(widgets.LineEdit())
    qtbot.wait(5)
    delete_now(button)
    delete_now(widget)
    qtbot.wait(5)


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_reset_releases_objects(qtbot, cls, no_tracking_errors):
    widget, button = make_widget()
    qtbot.addWidget(widget)
    other = widgets.Widget()
    qtbot.addWidget(other)
    base = {obj: destroyed_receivers(obj) for obj in (widget, button, other)}
    model = cls(widget)
    fetch_all(model)
    assert destroyed_receivers(widget) > base[widget]
    assert destroyed_receivers(button) > base[button]
    signals = []
    model.set_root_item(other)
    assert destroyed_receivers(widget) == base[widget]
    assert destroyed_receivers(button) == base[button]
    assert destroyed_receivers(other) > base[other]
    model.rowsInserted.connect(lambda *args: signals.append(args))
    model.rowsRemoved.connect(lambda *args: signals.append(args))
    widgets.PushButton(parent=widget)
    qtbot.wait(5)
    delete_now(button)
    assert signals == []
    # set_base_class rebuilds the tree with the new filter
    tracked = destroyed_receivers(other)
    model.set_base_class("QObject")
    assert destroyed_receivers(other) == tracked


@pytest.mark.parametrize("cls", HIERARCHY_MODELS)
def test_hierarchy_removed_rows_release_objects(qtbot, cls, no_tracking_errors):
    widget, button = make_widget()
    qtbot.addWidget(widget)
    base = destroyed_receivers(button)
    model = cls(widget)
    fetch_all(model)
    assert destroyed_receivers(button) > base
    button.setParent(None)
    qtbot.addWidget(button)
    root = model.index(0, 0)
    qtbot.waitUntil(lambda: "PushButton" not in child_names(model, root), timeout=1000)
    assert destroyed_receivers(button) == base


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


def test_hierarchy_view_drops_its_previous_model(qtbot):
    from prettyqt import custom_widgets

    view = custom_widgets.QObjectHierarchyTreeView()
    qtbot.addWidget(view)
    view.set_qobject(widgets.Widget())
    first = view.get_model(skip_proxies=True)
    with qtbot.waitSignal(first.destroyed, timeout=1000):
        view.set_qobject(widgets.Widget())
    assert view.get_model(skip_proxies=True) is not first


def test_properties_model_survives_metaobject_invalidation(qapp):
    # PySide6 shares a class's QMetaObject wrapper between its objects and
    # invalidates it when one of them is deleted through its parent.
    inspected = widgets.PushButton("a")
    model = itemmodels.QObjectPropertiesModel(inspected)
    rows = model.rowCount()
    parent = widgets.Widget()
    other = widgets.PushButton("b", parent=parent)
    other.metaObject()  # a wrapper for the shared meta object exists
    delete_now(parent)
    assert model.rowCount() == rows
    read_all(model)
    assert model.index(0, 0).data() == "objectName"
    fresh = itemmodels.QObjectPropertiesModel(widgets.PushButton("c"))
    assert fresh.rowCount() == rows
    read_all(fresh)
