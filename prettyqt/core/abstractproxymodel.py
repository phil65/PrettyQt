import logging
from typing import TYPE_CHECKING, Any

from prettyqt import core, qt


if TYPE_CHECKING:
    from collections.abc import Callable, Generator


logger = logging.getLogger(__name__)


if TYPE_CHECKING:
    from prettyqt.qt import QtCore

    _AbstractProxyModelBase = QtCore.QAbstractProxyModel
else:
    _AbstractProxyModelBase = object


class AbstractProxyModelMixin(core.AbstractItemModelMixin, _AbstractProxyModelBase):
    ID = ""
    ICON = "mdi.table-edit"

    def __pretty__(self, fmt: Callable[[Any], Any], **kwargs: Any) -> Generator[Any]:
        yield f"{type(self).__name__}("
        yield 1
        # yield 1
        yield f"objectName={self.objectName()}"
        yield 0
        for k, v in self.get_properties(include_super=False).items():
            yield f"{k}={v!r}"
            yield 0
        model = self.sourceModel()
        if (pretty := getattr(model, "__pretty__", None)) is not None:
            yield from pretty(fmt, **kwargs)
            yield 0
        yield -1
        # yield -1
        yield ")"

    def parent(self, *args):
        # workaround: PyQt6 QIdentityproxymodel.parent() missing
        if not args and qt.API == "pyqt6":
            return core.QAbstractProxyModel.parent(self)
        return super().parent(*args)

    def first_item_index(self) -> core.ModelIndex:
        """Return the first child of the root item."""
        # We cannot just call the same function of the source model because the first node
        # there may be hidden.
        proxy_root_index = self.mapFromSource(core.ModelIndex())
        return self.index(0, 0, proxy_root_index)

    def get_source_model(self, skip_proxies: bool = True):
        model = self.sourceModel()
        if skip_proxies:
            while isinstance(model, core.QAbstractProxyModel):
                model = model.sourceModel()
        return model

    def remove(self):
        parent = self.parent()
        models = parent.get_models()
        idx = models.index(self)
        if idx == len(models) - 1:
            parent.set_model(models[idx - 1])
            self.setSourceModel(None)  # ty: ignore[invalid-argument-type]  # stub lacks None
        elif idx == 0 and len(models) > 0:
            parent.set_model(models[1])
        elif idx > 0 and len(models) > 2:  # noqa: PLR2004
            models[idx - 1].setSourceModel(models[idx + 1])
            self.setSourceModel(None)  # ty: ignore[invalid-argument-type]  # stub lacks None


class AbstractProxyModel(AbstractProxyModelMixin, core.QAbstractProxyModel):
    """Base class for proxy item models that can do sorting, filtering and processing."""


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    table = widgets.TableView()
    model = widgets.FileSystemModel(parent=table)
    table.set_model(model)
