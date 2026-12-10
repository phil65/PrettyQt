import enum
from importlib import machinery
import logging
import os
import pathlib
import pkgutil
import types
from typing import Any, ClassVar, cast

from prettyqt import constants, core, itemmodels


logger = logging.getLogger(__name__)

_UNSET: Any = object()


class ModuleTreeItem(itemmodels.TreeModel.TreeItem):
    """TreeItem for a pkgutil.ModuleInfo, caching its path and whether it has children."""

    obj: pkgutil.ModuleInfo

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._path: str | None = _UNSET
        self._has_modules: bool | None = None

    @property
    def path(self) -> str | None:
        """The package directory or the module file, None if unknown."""
        if self._path is _UNSET:
            self._path = _get_module_path(self.obj)
        return self._path

    @property
    def package_path(self) -> str | None:
        """The package directory, None for modules."""
        return self.path if self.obj.ispkg else None


class ModuleInfoModel(itemmodels.TreeModel):
    """Tree Model to display a module hierarchy (using pkgutil).

    The Path column shows each entry's own location: the directory of a package,
    the file of a module.
    """

    HEADER: ClassVar = ["Name", "Path", "Is Package"]
    SUPPORTS = str | os.PathLike[str] | types.ModuleType | pkgutil.ModuleInfo
    TreeItem = ModuleTreeItem

    def __init__(self, obj, **kwargs):
        match obj:
            case types.ModuleType():
                # packages have __path__, plain modules only __file__
                paths = getattr(obj, "__path__", None)
                file = paths[0] if paths else getattr(obj, "__file__", None)
                if file is None:
                    raise TypeError(obj)
                obj = _module_info_for_path(pathlib.Path(file))
            case str() | os.PathLike():
                obj = _module_info_for_path(pathlib.Path(obj))
            case pkgutil.ModuleInfo():
                pass
            case _:
                raise TypeError(obj)
        super().__init__(obj, **kwargs)

    @core.Enum
    class Roles(enum.IntEnum):
        ModuleInfoRole = constants.USER_ROLE + 2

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

    def data(self, index: core.ModelIndex, role=constants.DISPLAY_ROLE):
        if not index.isValid():
            return None
        item = cast("ModuleTreeItem", self.data_by_index(index))
        info = item.obj
        match role, index.column():
            case constants.DISPLAY_ROLE, 0:
                return info.name
            case constants.DISPLAY_ROLE, 1:
                return item.path
            case constants.CHECKSTATE_ROLE, 2:
                return self.to_checkstate(info.ispkg)
            case self.Roles.ModuleInfoRole, _:
                return info
        return None

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, pkgutil.ModuleInfo | types.ModuleType)

    def _fetch_object_children(self, item: ModuleTreeItem) -> list[ModuleTreeItem]:
        if (path := item.package_path) is None:
            return []
        return [self.TreeItem(obj=i) for i in pkgutil.iter_modules([path])]

    def _has_children(self, item: ModuleTreeItem) -> bool:
        if item._has_modules is None:
            path = item.package_path
            item._has_modules = path is not None and any(
                True for _ in pkgutil.iter_modules([path])
            )
        return item._has_modules


def _get_module_path(info: pkgutil.ModuleInfo) -> str | None:
    """Return the package directory or the module file of a ModuleInfo."""
    # only FileFinders have a path (not zipimporters, custom finders)
    finder: Any = info.module_finder
    if (path := getattr(finder, "path", None)) is None:
        return None
    if info.ispkg:
        return os.path.join(path, info.name)  # noqa: PTH118
    try:
        spec = finder.find_spec(info.name)
    except ImportError, ValueError, TypeError, AttributeError:
        return None
    return None if spec is None else spec.origin


def _module_info_for_path(path: pathlib.Path) -> pkgutil.ModuleInfo:
    if path.name == "__init__.py":
        path = path.parent
    is_pkg = path.is_dir()
    name = path.name if is_pkg else path.stem
    finder = machinery.FileFinder(str(path.parent))
    return pkgutil.ModuleInfo(module_finder=finder, name=name, ispkg=is_pkg)


if __name__ == "__main__":
    import prettyqt
    from prettyqt import widgets

    app = widgets.app()
    view = widgets.TreeView()
    view.setRootIsDecorated(True)
    model = ModuleInfoModel(prettyqt.__path__[0], show_root=True, parent=view)
    view.set_model(model)
    view.expand_all(depth=2)
    view.resize(1000, 1000)
    view.show()
    with app.debug_mode():
        app.exec()
