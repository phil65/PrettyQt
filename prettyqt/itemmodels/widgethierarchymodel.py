import enum
import logging
from typing import Any, cast

from prettyqt import constants, core, itemmodels
from prettyqt.utils import classhelpers


logger = logging.getLogger(__name__)


def _is_deleted(qobject: core.QObject) -> bool:
    """Return True if the C++ object behind the wrapper is gone."""
    try:
        qobject.objectName()
    except RuntimeError:  # "wrapped C/C++ object ... deleted" (both bindings)
        return True
    return False


class FakeClassNameProp:
    def isWritable(self):
        return False

    def get_name(self):
        return "Class"

    def read(self, qobject):
        return qobject.__class__.__name__

    def write(self, qobject, value):
        pass


class FakeUserPropertyNameProp:
    def isWritable(self):
        return False

    def get_name(self):
        return "User property name"

    def read(self, qobject):
        userprop = qobject.metaObject().userProperty()
        return userprop.name() if userprop.isValid() else ""

    def write(self, qobject, value):
        pass


class FakeUserPropertyValueProp:
    def isWritable(self):
        return True

    def get_name(self):
        return "User property value"

    def read(self, qobject):
        userprop = qobject.metaObject().userProperty()
        return userprop.read(qobject)

    def write(self, qobject, value):
        userprop = qobject.metaObject().userProperty()
        return userprop.write(qobject, value)


class FakeLayoutProp:
    def isWritable(self):
        return False

    def get_name(self):
        return "Layout"

    def read(self, qobject):
        from prettyqt import widgets

        # check for layout attr to support QObjects. QLayout.layout() returns the
        # layout itself, a layout row has no layout of its own.
        if isinstance(qobject, widgets.QLayout) or not hasattr(qobject, "layout"):
            return ""
        layout = qobject.layout()
        return "" if layout is None else layout.__class__.__name__

    def write(self, qobject, value):
        pass


class BaseHierarchyModel(itemmodels.TreeModel):
    class Roles(enum.IntEnum):
        """Custom roles."""

        WidgetRole = constants.USER_ROLE + 23324

    def __init__(
        self,
        obj: core.QObject,
        show_root: bool = True,
        parent: core.QObject | None = None,
    ):
        # base class needs to be set before the root item gets fetched.
        self._set_base_class("QWidget")
        super().__init__(obj=obj, show_root=show_root, parent=parent)

    def _set_base_class(self, klass: str | type[core.QObject]):
        from prettyqt import widgets

        base: type[core.QObject] = core.QObject
        if isinstance(klass, str):
            for kls in classhelpers.get_subclasses(core.QObject):
                if kls.__name__ == klass:
                    base = cast("type[core.QObject]", kls)
                    break
        else:
            base = klass
        self.BaseClass = base
        metaobj = base.staticMetaObject  # ty: ignore[missing-attribute]  # not in stubs
        # real MetaProperties plus duck-typed fake ones (get_name / read / write)
        self.props: list[Any] = list(
            core.MetaObject(metaobj).get_properties(only_stored=True)
        )
        self.props.insert(0, FakeClassNameProp())
        if issubclass(base, widgets.QWidget):
            self.props.insert(1, FakeLayoutProp())
        self.props.insert(1, FakeUserPropertyNameProp())
        self.props.insert(1, FakeUserPropertyValueProp())

    def set_base_class(self, klass: str | type[core.QObject]):
        with self.reset_model():
            self._set_base_class(klass)

    def get_base_class_name(self) -> str:
        return self.BaseClass.__name__

    def get_base_class(self) -> type[core.QObject]:
        return self.BaseClass

    def columnCount(self, parent: core.ModelIndex | None = None) -> int:
        return len(self.props)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> str | None:
        match orientation, role:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE if (
                0 <= section < len(self.props)
            ):
                return self.props[section].get_name()
        return None

    def _read(self, index: core.ModelIndex):
        widget = self.data_by_index(index).obj
        prop = self.props[index.column()]
        # props of the base class cant be read from other objects (like layouts)
        if not isinstance(widget, self.BaseClass) and isinstance(prop, core.MetaProperty):
            return widget, prop, None
        try:
            return widget, prop, prop.read(widget)
        except RuntimeError:  # the inspected object was deleted
            return widget, prop, None

    def data(  # noqa: PLR0911
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        widget, _prop, val = self._read(index)
        is_bool = isinstance(val, bool)
        match role:
            case constants.DISPLAY_ROLE if not is_bool:
                return self.to_display_text(val)
            case constants.EDIT_ROLE if not is_bool:
                return val
            case constants.CHECKSTATE_ROLE if is_bool:
                return self.to_checkstate(val)
            case constants.USER_ROLE:
                return val
            case self.Roles.WidgetRole:
                return None if _is_deleted(widget) else widget
            case constants.SIZE_HINT_ROLE:
                return core.QSize(250, 35)
        return None

    def setData(
        self,
        index: core.ModelIndex,
        value,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if not index.isValid():
            return False
        widget, prop, _ = self._read(index)
        match role:
            case constants.EDIT_ROLE | constants.USER_ROLE:
                pass
            case constants.CHECKSTATE_ROLE:
                value = self.from_checkstate(value)
            case _:
                return False
        if not prop.isWritable():
            return False
        try:
            if prop.write(widget, value) is False:
                return False
        except RuntimeError:  # the inspected object was deleted
            return False
        self.dataChanged.emit(index, index)
        return True

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        default = super().flags(index)
        if not index.isValid():
            return default
        _widget, prop, val = self._read(index)
        if val is None or not prop.isWritable():
            return default
        flag = constants.IS_CHECKABLE if isinstance(val, bool) else constants.IS_EDITABLE
        return default | flag

    base_class_name = core.Property(
        str,
        get_base_class_name,
        set_base_class,
        doc="Class to use for the columns.",
    )
    # base_class = core.Property(type, get_base_class, set_base_class, stored=False)


class WidgetHierarchyModel(BaseHierarchyModel):
    """Tree model showing the child tree of a QObject.

    The model does not track changes: children are read once when a row gets
    expanded (fetched), property values whenever a cell is painted. A deleted
    object keeps its row, with empty values. Call `set_root_item()` to refresh.
    """

    SUPPORTS = core.QObject

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, core.QObject)

    def _find_children(self, item: WidgetHierarchyModel.TreeItem) -> list:
        try:
            return item.obj.findChildren(
                self.BaseClass, None, constants.FindChildOption.FindDirectChildrenOnly
            )
        except RuntimeError:  # the inspected object was deleted
            return []

    def _fetch_object_children(
        self, item: WidgetHierarchyModel.TreeItem
    ) -> list[WidgetHierarchyModel.TreeItem]:
        return [self.TreeItem(obj=i) for i in self._find_children(item)]

    def _has_children(self, item: WidgetHierarchyModel.TreeItem) -> bool:
        return bool(self._find_children(item))


class LayoutHierarchyModel(BaseHierarchyModel):
    """Tree model showing the layout hierarchy of widgets.

    Like WidgetHierarchyModel, the model does not track changes.
    """

    SUPPORTS = "widgets.QWidget"

    @classmethod
    def supports(cls, instance) -> bool:
        from prettyqt import widgets

        return isinstance(instance, widgets.QWidget)

    def _fetch_object_children(
        self, item: LayoutHierarchyModel.TreeItem
    ) -> list[LayoutHierarchyModel.TreeItem]:
        try:
            items = self._get_child_objects(item.obj)
        except RuntimeError:  # the inspected object was deleted
            return []
        return [self.TreeItem(obj=i) for i in items]

    @staticmethod
    def _get_child_objects(obj) -> list[core.QObject]:
        from prettyqt import widgets

        match obj:
            case (
                widgets.QSplitter()
                | widgets.QToolBox()
                | widgets.QStackedWidget()
                | widgets.QTabWidget()
            ):
                items = [obj.widget(i) for i in range(obj.count())]
            case widgets.QWidget() | widgets.QLayout():
                layout = obj if isinstance(obj, widgets.QLayout) else obj.layout()
                if layout is None:
                    return []
                layout_items = [layout.itemAt(i) for i in range(layout.count())]
                # spacer items have neither a widget nor a layout, skip them.
                # no `or`: widgets can be falsy (an unchecked button, an empty list).
                items = [
                    i.layout() if (w := i.widget()) is None else w for i in layout_items
                ]
            case _:
                logger.debug("No layout children for %r", obj)
                return []
        return [i for i in items if i is not None]

    def _has_children(self, item: LayoutHierarchyModel.TreeItem) -> bool:
        try:
            return self._has_child_objects(item.obj)
        except RuntimeError:  # the inspected object was deleted
            return False

    @staticmethod
    def _has_child_objects(obj) -> bool:
        from prettyqt import widgets

        match obj:
            case (
                widgets.QSplitter()
                | widgets.QToolBox()
                | widgets.QStackedWidget()
                | widgets.QTabWidget()
                | widgets.QLayout()
            ):
                return obj.count() > 0
            case widgets.QWidget():
                layout = obj.layout()
                return False if layout is None else layout.count() > 0
        return False


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app()
    view = widgets.TreeView()
    view.setRootIsDecorated(True)
    widget = debugging.example_widget()

    model = WidgetHierarchyModel(widget, parent=view)
    view = debugging.ProxyComparerWidget(model, itemview="tree")
    # view.set_model(model)
    # view.setEditTriggers(view.EditTrigger.AllEditTriggers)
    # view.set_delegate("editor")
    # view.resize(1000, 1000)
    view.show()
    # widget.show()
    with app.debug_mode():
        app.exec()
