import contextlib
import enum
import functools
import inspect
import logging
import types
from typing import TYPE_CHECKING, ClassVar, get_args
import weakref

from prettyqt import constants, core, gui, itemmodels


if TYPE_CHECKING:
    from collections.abc import Callable


logger = logging.getLogger(__name__)


def _weak_cache[T](func: Callable[[type], T]) -> Callable[[type], T]:
    """Cache the results per class without keeping the class alive.

    Classes which can't be weak-referenced or hashed (an unhashable metaclass,
    union members like `list[int]`) are not cached.
    """
    cache: weakref.WeakKeyDictionary[type, T] = weakref.WeakKeyDictionary()

    @functools.wraps(func)
    def wrapper(klass: type) -> T:
        try:
            return cache[klass]
        except KeyError:
            pass
        except TypeError:  # unhashable or not weak-referenceable
            return func(klass)
        result = func(klass)
        cache[klass] = result
        return result

    return wrapper


@_weak_cache
def get_comments(klass: type) -> str | None:
    return inspect.getcomments(klass)


@_weak_cache
def get_doc(klass: type) -> str | None:
    return inspect.getdoc(klass)


@_weak_cache
def get_file(klass: type) -> str | None:
    with contextlib.suppress(TypeError):
        return inspect.getfile(klass)


@_weak_cache
def get_source(klass: type) -> str:
    return inspect.getsource(klass)


@_weak_cache
def get_module(klass: type) -> str:
    module = inspect.getmodule(klass)
    return module.__name__ if module is not None else ""


def _inspect(func, klass):
    """Call one of the cached helpers above, None if inspect fails.

    Builtins, classes from `__main__` and non-class union members make
    `inspect` raise.
    """
    try:
        return func(klass)
    except OSError, TypeError:
        return None


SOURCE_FONT = gui.Font.mono(as_qt=True)


class BaseClassTreeModel(itemmodels.TreeModel):
    """Base Tree Model to display class tree structures."""

    HEADER: ClassVar = ["Name", "Docstrings", "Module", "Comments", "File", "Is Abstract"]

    @core.Enum
    class Roles(enum.IntEnum):
        """Item roles."""

        SourceRole = constants.USER_ROLE + 1

    def columnCount(self, parent=None):
        return len(self.HEADER)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> str | None:
        match orientation, role, section:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE, _ if (
                0 <= section < len(self.HEADER)
            ):
                return self.HEADER[section]
        return None

    def data(self, index: core.ModelIndex, role=constants.DISPLAY_ROLE):  # noqa: PLR0911
        if not index.isValid():
            return None
        klass = self.data_by_index(index).obj
        match role, index.column():
            case constants.DISPLAY_ROLE, 0:
                if isinstance(klass, types.UnionType):
                    return "Union"
                # union members can be generic aliases, forward refs, literals, ...
                return klass.__name__ if isinstance(klass, type) else repr(klass)
            case constants.DISPLAY_ROLE, 1:
                return _inspect(get_doc, klass)
            case constants.DISPLAY_ROLE, 2:
                return _inspect(get_module, klass)
            case constants.DISPLAY_ROLE, 3:
                return _inspect(get_comments, klass)
            case constants.DISPLAY_ROLE, 4:
                return _inspect(get_file, klass)
            case constants.CHECKSTATE_ROLE, 5:
                return self.to_checkstate(inspect.isabstract(klass))
            case constants.USER_ROLE, _:
                return klass
            case constants.FONT_ROLE, 1 | 3:
                return SOURCE_FONT
            case self.Roles.SourceRole, _:
                return _inspect(get_source, klass)
        return None


class SubClassTreeModel(BaseClassTreeModel):
    """Model to display the subclass tree of a python class.

    ```py
    from prettyqt import itemmodels, widgets

    app = widgets.app()
    widget = widgets.TreeView()
    model = itemmodels.SubClassTreeModel(core.AbstractItemModelMixin)
    widget.set_model(model)
    widget.show()
    ```

    <figure markdown>
      ![Image title](abstractitemmodelmixin_subclasses.png)
    </figure>
    """

    SUPPORTS = type | types.UnionType

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, type | types.UnionType)

    def _fetch_object_children(
        self, item: SubClassTreeModel.TreeItem
    ) -> list[SubClassTreeModel.TreeItem]:
        if isinstance(item.obj, types.UnionType):
            return [self.TreeItem(obj=i) for i in get_args(item.obj)]
        if not isinstance(item.obj, type):  # a non-class union member
            return []
        return [self.TreeItem(obj=i) for i in type.__subclasses__(item.obj)]

    def _has_children(self, item: SubClassTreeModel.TreeItem) -> bool:
        if isinstance(item.obj, types.UnionType):
            return True
        if not isinstance(item.obj, type):
            return False
        return len(type.__subclasses__(item.obj)) > 0


class ParentClassTreeModel(BaseClassTreeModel):
    """Tree model to display the parent class tree of a python class.

    === "Parentclass tree"

        ```py
        from prettyqt import itemmodels, widgets

        app = widgets.app()
        widget = widgets.TreeView()
        model = itemmodels.ParentClassTreeModel(widgets.TreeWidget)
        widget.set_model(model)
        widget.show()
        ```

        <figure markdown>
          ![Image title](treewidget_parentclasses.png)
        </figure>

    === "MRO tree"

        ```py
        from prettyqt import itemmodels, widgets

        app = widgets.app()
        widget = widgets.TreeView()
        model = itemmodels.ParentClassTreeModel(widgets.TreeWidget, show_mro=True)
        widget.set_model(model)
        widget.show()
        ```

        <figure markdown>
          ![Image title](treewidget_mro.png)
        </figure>
    """

    SUPPORTS = type

    def __init__(self, *args, show_mro: bool = False, **kwargs):
        self._show_mro = show_mro
        super().__init__(*args, **kwargs)

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, type)

    def _fetch_object_children(
        self, item: ParentClassTreeModel.TreeItem
    ) -> list[ParentClassTreeModel.TreeItem]:
        if self._show_mro:
            # __mro__, not mro(): mro() is unbound on metaclasses (type.mro())
            return [self.TreeItem(obj=i) for i in item.obj.__mro__[1:]]
        return [self.TreeItem(obj=i) for i in item.obj.__bases__]

    def _has_children(self, item: ParentClassTreeModel.TreeItem) -> bool:
        if item.obj is None:
            return False
        return len(item.obj.__bases__) > 0

    def set_show_mro(self, show: bool):
        """Toggles mro mode on or off.

        Arguments:
            show: toggle mro mode on/off
        """
        if show == self._show_mro:
            return
        self._show_mro = show
        # rebuild the tree with the new mode
        self.set_root_item(self.inspected_item.obj)

    def get_show_mro(self) -> bool:
        """Returns True if mro mode is turned on."""
        return self._show_mro

    show_mro = core.Property(
        bool,
        get_show_mro,
        set_show_mro,
        doc="Whether children items should be the ordered mro.",
    )


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    view = widgets.TreeView()
    view.setRootIsDecorated(True)
    model = SubClassTreeModel(core.ObjectMixin | core.Object, show_root=True, parent=view)
    view.set_model(model)
    # view.proxifier[0].modify(
    #     lambda x: gui.QColor("blue"),
    #     role=constants.BACKGROUND_ROLE,
    #     selector=lambda x: issubclass(x, core.QObject),
    #     selector_role=constants.USER_ROLE,
    # )
    view.setEditTriggers(view.EditTrigger.AllEditTriggers)
    view.set_delegate("editor")
    view.resize(1000, 1000)
    view.show()
    with app.debug_mode():
        app.exec()
