import pathlib
from typing import Literal

from prettyqt import widgets
from prettyqt.qt import QtQuickWidgets
from prettyqt.utils import bidict, datatypes


RESIZE_MODES = bidict(
    view_to_root_object=QtQuickWidgets.QQuickWidget.ResizeMode.SizeViewToRootObject,
    root_object_to_view=QtQuickWidgets.QQuickWidget.ResizeMode.SizeRootObjectToView,
)

ResizeModeStr = Literal["view_to_root_object", "root_object_to_view"]

STATUS = bidict(
    null=QtQuickWidgets.QQuickWidget.Status.Null,
    ready=QtQuickWidgets.QQuickWidget.Status.Ready,
    loading=QtQuickWidgets.QQuickWidget.Status.Loading,
    error=QtQuickWidgets.QQuickWidget.Status.Error,
)

StatusStr = Literal["null", "ready", "loading", "error"]


class QuickWidget(widgets.WidgetMixin, QtQuickWidgets.QQuickWidget):
    """Class providing a widget for displaying a Qt Quick user interface."""

    def set_source(self, source: datatypes.UrlType | datatypes.PathType | None):
        self.setSource(datatypes.to_local_url(source))

    def get_source(self) -> pathlib.Path:
        return pathlib.Path(self.source().toLocalFile())

    def get_status(self) -> StatusStr:
        return STATUS.inverse[self.status()]


if __name__ == "__main__":
    app = widgets.app()
    widget = QuickWidget()
