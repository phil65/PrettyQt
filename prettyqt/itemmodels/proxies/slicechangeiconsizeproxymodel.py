import logging

from prettyqt import constants, core, gui, itemmodels
from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)


class SliceChangeIconSizeProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model which changes the icon size of the Decoration role.

    Supports QColors, QPixmaps and QIcons in DecorationRole.

    ### Example

    ```py
    model = MyModel()
    table = widgets.TreeView()
    table.set_model(model)
    table.proxifier[:, 0].change_icon_size(size=20)
    table.show()
    # or
    proxy = itemmodels.SliceChangeIconSizeProxyModel(indexer=0, size=20)
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```

    === "Without proxy"

        ```py
        table = widgets.TreeView()
        source_model = widgets.FileSystemModel()
        ...
        table.set_model(source_model)
        # table.proxifier.change_icon_size(size=(30, 30))
        ```
        <figure markdown>
          ![Image title](../../images/slicechangeiconsizeproxymodel_before.png)
        </figure>

    === "With proxy"

        ```py
        table = widgets.TreeView()
        source_model = widgets.FileSystemModel()
        ...
        table.set_model(source_model)
        table.proxifier.change_icon_size(size=(30, 30))
        ```
        <figure markdown>
          ![Image title](../../images/slicechangeiconsizeproxymodel_after.png)
        </figure>

    """

    ID = "change_icon_size"
    ICON = "mdi.resize"

    icon_size_changed = core.Signal(core.QSize)

    def __init__(self, size: datatypes.SizeType, **kwargs):
        super().__init__(**kwargs)
        self._size = datatypes.to_size(size)
        # (kind, key) -> pixmap: icon and pixmap cache keys come from separate counters
        self._cache: dict[tuple[str, int], gui.QPixmap] = {}

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role == constants.DECORATION_ROLE and self.indexer_contains(index):
            original = super().data(index, role)
            match original:
                case gui.QIcon():
                    key = ("icon", original.cacheKey())
                case gui.QColor():
                    key = ("color", original.rgba())
                case gui.QPixmap():
                    key = ("pixmap", original.cacheKey())
                case _:
                    return original
            if (pixmap := self._cache.get(key)) is None:
                pixmap = self._scale(original)
                self._cache[key] = pixmap
            return pixmap
        return super().data(index, role)

    def _scale(self, original: gui.QIcon | gui.QColor | gui.QPixmap) -> gui.QPixmap:
        match original:
            case gui.QIcon():
                return original.pixmap(self._size)
            case gui.QColor():
                pixmap = gui.QPixmap(self._size)
                pixmap.fill(original)
                return pixmap
            case _:
                return original.scaled(self._size)

    def set_icon_size(self, size: datatypes.SizeType):
        size = datatypes.to_size(size)
        if size == self._size:
            return
        self._cache = {}
        self._size = size
        rows, columns = self.get_row_range(), self.get_column_range()
        if rows and columns:
            top_left = self.index(min(rows), min(columns))
            bottom_right = self.index(max(rows), max(columns))
            self.dataChanged.emit(top_left, bottom_right, [constants.DECORATION_ROLE])
        self.icon_size_changed.emit(size)

    def get_icon_size(self) -> core.QSize:
        return self._size

    icon_size = core.Property(
        core.QSize,
        get_icon_size,
        set_icon_size,
        notify=icon_size_changed,
        doc="New icon size",
    )


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    tree = widgets.TreeView()
    # tree.setUniformRowHeights(False)
    model = widgets.FileSystemModel()
    tree.set_model(model)
    tree.show()
    tree.set_sorting_enabled(True)
    tree.resize(650, 400)
    tree.set_icon("mdi.file-cabinet")
    tree.setWindowTitle("Example")
    index = model.setRootPath("E:/")
    # tree.setRootIndex(index)
    tree.h_header.resize_sections("stretch")
    # tree.proxifier.get_proxy("change_icon_size", size=(30, 30), indexer=None)

    with app.debug_mode():
        app.exec()
