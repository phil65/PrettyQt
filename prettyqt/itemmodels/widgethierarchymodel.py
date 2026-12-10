import contextlib
import enum
import logging
from typing import TYPE_CHECKING, Any, ClassVar, cast
import weakref

from prettyqt import constants, core, itemmodels, qt
from prettyqt.utils import classhelpers


if TYPE_CHECKING:
    from collections.abc import Iterable


logger = logging.getLogger(__name__)


if qt.API == "pyside6":
    import shiboken6

    def _address(obj: core.QObject) -> int:
        """Return the address of the C++ object (also valid while it is destroyed)."""
        return shiboken6.getCppPointer(obj)[0]

else:
    from PyQt6 import sip

    def _address(obj: core.QObject) -> int:
        """Return the address of the C++ object (also valid while it is destroyed)."""
        return int(sip.unwrapinstance(obj))  # ty: ignore[invalid-argument-type]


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


class HierarchyItem(itemmodels.TreeModel.TreeItem):
    """TreeItem of a hierarchy model.

    Keeps the address of its QObject (the key of the tracking, also valid while the
    object is destroyed) and the addresses watched for changes of its children.
    """

    def __init__(self, obj, parent=None):
        super().__init__(obj=obj, parent=parent)
        self.address: int | None = None
        if obj is not None:
            with contextlib.suppress(RuntimeError):  # a deleted object
                self.address = _address(obj)
        # addresses of the objects whose events can change the children (when fetched)
        self.watched: list[int] = []
        self.tracking = False


class _Watch:
    """Bookkeeping for one tracked QObject."""

    __slots__ = ("filtered", "obj", "owners", "rows", "stack")

    def __init__(self, obj: core.QObject):
        self.obj = obj
        self.rows: list[HierarchyItem] = []  # items showing the object
        self.owners: list[HierarchyItem] = []  # fetched items depending on its events
        self.filtered = False  # the tracker is installed as event filter
        self.stack = False  # widgetRemoved of a QStackedWidget is connected


class _Tracker(core.QObject):
    """Event filter and signal receiver of a hierarchy model.

    A child of the model: when the model is deleted, Qt drops the event filters and
    the connections to this object, and its timer stops.
    """

    def __init__(self, model: BaseHierarchyModel):
        super().__init__(model)
        self._model = weakref.ref(model)
        self._events = model.TRACKED_EVENTS
        self.timer = core.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(0)
        self.timer.timeout.connect(self._on_timeout)

    def eventFilter(self, obj: core.QObject, event: core.QEvent) -> bool:
        if event.type() in self._events and (model := self._model()) is not None:
            try:
                model._on_tracked_event(_address(obj))
            except Exception:
                logger.exception("Error while tracking %s", event.type())
        return False

    @core.Slot(core.QObject)
    def _on_destroyed(self, obj: core.QObject):
        if (model := self._model()) is not None:
            try:
                model._on_object_destroyed(_address(obj))
            except Exception:
                logger.exception("Error while removing a destroyed object")

    @core.Slot(int)
    def _on_widget_removed(self, _index: int):
        model = self._model()
        if model is not None and (sender := self.sender()) is not None:
            try:
                model._on_tracked_event(_address(sender))
            except Exception:
                logger.exception("Error while tracking a removed page")

    @core.Slot()
    def _on_timeout(self):
        if (model := self._model()) is not None:
            try:
                model._process_pending()
            except Exception:
                logger.exception("Error while updating the hierarchy")


class BaseHierarchyModel(itemmodels.TreeModel):
    """Base for the hierarchy models: a tree of QObjects which follows changes.

    For every fetched (expanded) row the model watches the events in
    `TRACKED_EVENTS` (an event filter) and updates the child rows on the next run
    of the event loop: a child is only finished after its ChildAdded event. A
    destroyed object loses its row right away. Filters and connections are removed
    with the rows, on a reset and when the model is deleted.
    """

    TreeItem = HierarchyItem
    TRACKED_EVENTS: ClassVar[frozenset[core.QEvent.Type]] = frozenset({
        core.QEvent.Type.ChildAdded,
        core.QEvent.Type.ChildRemoved,
    })

    class Roles(enum.IntEnum):
        """Custom roles."""

        WidgetRole = constants.USER_ROLE + 23324

    def __init__(
        self,
        obj: core.QObject | None,
        show_root: bool = True,
        parent: core.QObject | None = None,
    ):
        self._watches: dict[int, _Watch] = {}
        self._pending: dict[HierarchyItem, None] = {}  # items to update, ordered
        self._tracker: _Tracker | None = None
        # base class needs to be set before the root item gets fetched.
        self._set_base_class("QWidget")
        super().__init__(obj=obj, show_root=show_root, parent=parent)

    # children: subclasses implement these two

    def _child_objects(self, obj: core.QObject) -> list[core.QObject]:
        """Return the objects to show as children of obj."""
        raise NotImplementedError

    def _watched_objects(self, obj: core.QObject) -> list[core.QObject]:
        """Return the objects whose events can change the children of obj."""
        return [obj]

    def _sync_targets(self, item: HierarchyItem) -> Iterable[HierarchyItem]:
        """Return the items to update after an event concerning item."""
        return [item]

    # building the tree

    def _init_root_item(self, obj):
        self._unwatch_all()
        if obj is None:  # nothing to show (also after the object was destroyed)
            self._root_item = self.TreeItem(obj=None)
            self._root_item.children_fetched = True
            self.inspected_item = self._root_item
            return
        super()._init_root_item(obj)
        if self._show_root:
            self._watch_row(cast("HierarchyItem", self.inspected_item))

    def _fetch_object_children(self, item: HierarchyItem) -> list[HierarchyItem]:
        if item.obj is None:
            return []
        try:
            objs = self._child_objects(item.obj)
        except RuntimeError:  # the inspected object was deleted
            return []
        self._watch_owner(item)
        return [self.TreeItem(obj=i) for i in objs]

    def _add_fetched_children(self, parent_item: HierarchyItem, items):
        super()._add_fetched_children(parent_item, items)
        for item in items:
            self._watch_row(item)

    # tracking

    def _get_tracker(self) -> _Tracker:
        if self._tracker is None:
            self._tracker = _Tracker(self)
        return self._tracker

    def _acquire(self, obj: core.QObject, address: int) -> _Watch:
        if (watch := self._watches.get(address)) is None:
            watch = self._watches[address] = _Watch(obj)
            obj.destroyed.connect(self._get_tracker()._on_destroyed)
        return watch

    def _release(self, address: int, watch: _Watch):
        """Stop watching an object which is not needed (any more)."""
        tracker = self._get_tracker()
        with contextlib.suppress(RuntimeError, TypeError):
            if not watch.owners and watch.filtered:
                watch.filtered = False
                watch.obj.removeEventFilter(tracker)
            if not watch.owners and watch.stack:
                watch.stack = False
                watch.obj.widgetRemoved.disconnect(tracker._on_widget_removed)  # ty: ignore[missing-attribute]
        if watch.rows or watch.owners or self._watches.get(address) is not watch:
            return
        del self._watches[address]
        with contextlib.suppress(RuntimeError, TypeError):
            watch.obj.destroyed.disconnect(tracker._on_destroyed)

    def _watch_row(self, item: HierarchyItem):
        if item.obj is not None and item.address is not None:
            self._acquire(item.obj, item.address).rows.append(item)

    def _watch_owner(self, item: HierarchyItem):
        """Watch the objects whose events can change the children of a fetched item."""
        from prettyqt import widgets

        try:
            objs = {_address(o): o for o in self._watched_objects(item.obj)}
        except RuntimeError:  # the inspected object was deleted
            return
        tracker = self._get_tracker()
        for address in item.watched:
            if address not in objs and (watch := self._watches.get(address)) is not None:
                watch.owners.remove(item)
                self._release(address, watch)
        for address, obj in objs.items():
            watch = self._acquire(obj, address)
            if item not in watch.owners:
                watch.owners.append(item)
            if not watch.filtered:
                watch.filtered = True
                obj.installEventFilter(tracker)
            if isinstance(obj, widgets.QStackedWidget) and not watch.stack:
                watch.stack = True
                obj.widgetRemoved.connect(tracker._on_widget_removed)
        item.watched = list(objs)
        item.tracking = True

    def _unwatch_tree(self, item: HierarchyItem):
        """Stop watching for an item and all its descendants (their rows are gone)."""
        for node in [item, *item.descendants]:
            node.tracking = False
            for address in node.watched:
                if (watch := self._watches.get(address)) is not None:
                    watch.owners.remove(node)
                    self._release(address, watch)
            node.watched = []
            address = node.address
            if address is not None and (watch := self._watches.get(address)) is not None:
                if node in watch.rows:
                    watch.rows.remove(node)
                self._release(address, watch)
            self._pending.pop(node, None)

    def _unwatch_all(self):
        tracker = self._tracker
        watches = list(self._watches.values())
        self._watches.clear()
        self._pending.clear()
        if tracker is None:
            return
        for watch in watches:
            watch.owners.clear()
            watch.rows.clear()
            with contextlib.suppress(RuntimeError, TypeError):
                watch.obj.destroyed.disconnect(tracker._on_destroyed)
            with contextlib.suppress(RuntimeError, TypeError):
                if watch.filtered:
                    watch.obj.removeEventFilter(tracker)
                if watch.stack:
                    watch.obj.widgetRemoved.disconnect(tracker._on_widget_removed)  # ty: ignore[missing-attribute]

    def _on_tracked_event(self, address: int):
        if (watch := self._watches.get(address)) is None:
            return
        for owner in watch.owners:
            self._pending[owner] = None
        if watch.owners:
            self._get_tracker().timer.start()

    def _on_object_destroyed(self, address: int):
        # the object is (partly) destroyed: never call it again
        if (watch := self._watches.pop(address, None)) is None:
            return
        watch.filtered = watch.stack = False
        for owner in list(watch.owners):
            if owner.address == address and owner is self._root_item:
                # the invisible root (show_root=False) is the inspected object
                self._remove_rows(owner, 0, len(owner.children))
                self._unwatch_tree(owner)
            elif owner.address != address:
                # an object the owner watches besides its own (a layout, a stack)
                self._pending[owner] = None
                self._get_tracker().timer.start()
        for item in list(watch.rows):
            if (parent := item.parent_item) is not None and item in parent.children:
                self._remove_rows(parent, item.row(), 1)
        inspected = cast("HierarchyItem", self.inspected_item)
        if address == inspected.address:
            inspected.obj = None

    def _process_pending(self):
        pending = list(self._pending)
        self._pending.clear()
        for owner in pending:
            if owner.tracking:
                for item in list(self._sync_targets(owner)):
                    if item.tracking:
                        self._sync_children(item)

    def _remove_rows(self, item: HierarchyItem, row: int, count: int):
        if count <= 0:
            return
        with self.remove_rows(row, row + count - 1, self.index_for_item(item)):
            removed = item.remove_children(row, count)
        for child in removed:
            self._unwatch_tree(child)

    def _sync_children(self, item: HierarchyItem):
        """Bring the child rows of a fetched item in line with its object."""
        try:
            objs = self._child_objects(item.obj)
            addresses = [_address(o) for o in objs]
        except RuntimeError:  # deleted (removed via destroyed)
            return
        self._watch_owner(item)  # the watched objects can change (a new layout)
        # re-read item.children after every change: slots of the row signals may
        # change the tree as well (a deleted object loses its row right away)
        wanted = set(addresses)
        for child in list(item.children):
            if child.address not in wanted and child in item.children:
                self._remove_rows(item, child.row(), 1)
        for pos, (obj, address) in enumerate(zip(objs, addresses, strict=True)):
            existing = {child.address: child for child in item.children}
            if address in existing or not item.tracking:
                continue
            # keep the order: insert behind the row of the previous existing object
            row = next(
                (
                    existing[a].row() + 1
                    for a in reversed(addresses[:pos])
                    if a in existing
                ),
                0,
            )
            new = self.TreeItem(obj=obj)
            with self.insert_rows(row, row, self.index_for_item(item)):
                item.insert_children(row, [new])
            self._watch_row(new)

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
        """Set the class used for the columns (and the children filter); rebuilds."""
        with self.reset_model():
            self._set_base_class(klass)
            self._init_root_item(self.inspected_item.obj)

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

    Children (of the base class, QWidget by default) are read when a row gets
    expanded (fetched); afterwards the model follows ChildAdded / ChildRemoved
    events of the fetched objects, so added, removed and reparented children
    show up on the next run of the event loop. A destroyed object loses its row
    right away. Property values are read whenever a cell is painted.
    """

    SUPPORTS = core.QObject

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, core.QObject)

    def _child_objects(self, obj: Any) -> list[core.QObject]:
        # name None, not "": in PyQt6 "" only matches objects without a name
        return obj.findChildren(
            self.BaseClass, None, constants.FindChildOption.FindDirectChildrenOnly
        )

    def _find_children(self, item: WidgetHierarchyModel.TreeItem) -> list:
        if item.obj is None:
            return []
        try:
            return self._child_objects(item.obj)
        except RuntimeError:  # the inspected object was deleted
            return []

    def _has_children(self, item: WidgetHierarchyModel.TreeItem) -> bool:
        return bool(self._find_children(item))


class LayoutHierarchyModel(BaseHierarchyModel):
    """Tree model showing the layout hierarchy of widgets.

    Children are the items of a widget's layout (widgets and nested layouts) and
    the pages of splitters, tool boxes, stacked and tab widgets. Like
    WidgetHierarchyModel it follows changes after a row was fetched: ChildAdded /
    ChildRemoved of the widgets and layouts, LayoutRequest (posted when the layout
    of a visible widget changes) and removed pages of stacked / tab widgets. A
    widget taken out of the layout of a hidden widget without being reparented
    keeps its row until the next of these events.
    """

    SUPPORTS = "widgets.QWidget"
    TRACKED_EVENTS: ClassVar[frozenset[core.QEvent.Type]] = frozenset({
        core.QEvent.Type.ChildAdded,
        core.QEvent.Type.ChildRemoved,
        core.QEvent.Type.LayoutRequest,
    })

    @classmethod
    def supports(cls, instance) -> bool:
        from prettyqt import widgets

        return isinstance(instance, widgets.QWidget)

    def _child_objects(self, obj: core.QObject) -> list[core.QObject]:
        return self._get_child_objects(obj)

    def _watched_objects(self, obj: core.QObject) -> list[core.QObject]:
        from prettyqt import widgets

        match obj:
            case widgets.QTabWidget():
                # pages live in an internal stacked widget
                stack = obj.findChild(
                    widgets.QStackedWidget, "qt_tabwidget_stackedwidget"
                )
                return [obj] if stack is None else [obj, stack]
            case widgets.QSplitter() | widgets.QToolBox() | widgets.QStackedWidget():
                return [obj]
            case widgets.QWidget() if (layout := obj.layout()) is not None:
                # sub-layouts added to the top layout send their events to it
                return [obj, layout]
        return [obj]

    def _sync_targets(self, item: HierarchyItem) -> list[HierarchyItem]:
        """The item and the fetched layouts below it (a LayoutRequest is for all)."""
        from prettyqt import widgets

        targets = [item]
        stack = list(item.children)
        while stack:
            child = stack.pop()
            if isinstance(child.obj, widgets.QLayout) and child.children_fetched:
                targets.append(child)
                stack.extend(child.children)
        return targets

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
