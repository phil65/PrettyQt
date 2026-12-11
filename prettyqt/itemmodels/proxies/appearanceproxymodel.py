from collections.abc import Callable
from typing import Any

from prettyqt import constants, core
from prettyqt.itemmodels.proxies.slicecheckableproxymodel import _CheckStates
from prettyqt.qt import QtGui


_STYLE_ROLES = (
    constants.FOREGROUND_ROLE,
    constants.BACKGROUND_ROLE,
    constants.FONT_ROLE,
    constants.ALIGNMENT_ROLE,
)


def _role_key(role: constants.ItemDataRole) -> int:
    return int(getattr(role, "value", role))


class AppearanceProxyModel(core.IdentityProxyModel):
    """Proxy model for changing the "style roles" of the source model.

    In contrast to
    [SliceAppearanceProxyModel](../proxymodels/sliceappearanceproxymodel.md),
    this one works in a more "static" way, meaning that you can change the
    color / font / alignment of indexes via model.setData even when the source model
    is not item-based (like a StandardItemModel).

    ### Example:
    ```py
    model = MyModel()
    proxy = itemmodels.AppearanceProxyModel()
    proxy.set_source_model(model)
    proxy.setData(proxy.index(0, 0), gui.QColor("red"), role=constants.FOREGROUND_ROLE)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "appearance"
    ICON = "mdi.palette-outline"

    def __init__(
        self,
        foreground_default=None,
        background_default=None,
        font_default=None,
        alignment_default=None,
        **kwargs,
    ):
        self._foreground_default = foreground_default
        self._background_default = background_default
        self._font_default = font_default
        self._alignment_default = alignment_default
        super().__init__(**kwargs)
        # per-index overrides ({role: value}), kept with their rows
        self._overrides: _CheckStates[dict[int, Any]] = _CheckStates(self)

    def setData(
        self,
        index: core.ModelIndex,
        value: Any,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if role not in _STYLE_ROLES:
            return super().setData(index, value, role)
        if not index.isValid():
            return False
        overrides = dict(self._overrides.get(index, {}))
        if value is None:
            overrides.pop(_role_key(role), None)
        else:
            overrides[_role_key(role)] = value
        if overrides:
            self._overrides.set(index, overrides)
        else:
            self._overrides.discard(index)
        self.dataChanged.emit(index, index, [role])
        return True

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role not in _STYLE_ROLES:
            return super().data(index, role)
        if (val := self._overrides.get(index, {}).get(_role_key(role))) is not None:
            return val
        match role:
            case constants.FOREGROUND_ROLE:
                default = self._foreground_default
            case constants.BACKGROUND_ROLE:
                default = self._background_default
            case constants.FONT_ROLE:
                default = self._font_default
            case _:
                default = self._alignment_default
        match default:
            case type() | Callable():
                return default()
            case None:
                return super().data(index, role)
            case _:
                return default

    def _drop_overrides(self, role: constants.ItemDataRole):
        """Drop the per-index overrides of given role and signal the role changed."""
        key = _role_key(role)
        for persistent, overrides in list(self._overrides._states.values()):
            if key not in overrides:
                continue
            rest = {k: v for k, v in overrides.items() if k != key}
            index = self.index(persistent.row(), persistent.column(), persistent.parent())
            if rest:
                self._overrides.set(index, rest)
            else:
                self._overrides.discard(index)
        if self.rowCount() and self.columnCount():
            top_left = self.index(0, 0)
            bottom_right = self.index(self.rowCount() - 1, self.columnCount() - 1)
            self.dataChanged.emit(top_left, bottom_right, [role])

    def set_font_default(self, font: QtGui.QFont | str):
        self._font_default = QtGui.QFont(font)
        self._drop_overrides(constants.FONT_ROLE)

    def get_font_default(self) -> QtGui.QFont | None:
        return self._font_default

    def set_foreground_default(self, foreground: QtGui.QColor | QtGui.QBrush | str):
        if isinstance(foreground, str):
            foreground = QtGui.QColor(foreground)
        self._foreground_default = foreground
        self._drop_overrides(constants.FOREGROUND_ROLE)

    def get_foreground_default(self) -> QtGui.QColor | QtGui.QBrush | None:
        return self._foreground_default

    def set_background_default(self, background: QtGui.QColor | QtGui.QBrush | str):
        if isinstance(background, str):
            background = QtGui.QColor(background)
        self._background_default = background
        self._drop_overrides(constants.BACKGROUND_ROLE)

    def get_background_default(self) -> QtGui.QColor | QtGui.QBrush | None:
        return self._background_default

    def set_alignment_default(
        self, alignment: constants.AlignmentFlag | constants.AlignmentStr
    ):
        self._alignment_default = constants.ALIGNMENTS.get_enum_value(alignment)
        self._drop_overrides(constants.ALIGNMENT_ROLE)

    def get_alignment_default(self) -> constants.AlignmentFlag | None:
        return self._alignment_default

    font_default = core.Property(
        QtGui.QFont,
        get_font_default,
        set_font_default,
        doc="Default font for whole table",
    )
    foreground_default = core.Property(
        object,
        get_foreground_default,
        set_foreground_default,
        doc="Default foreground for whole table",
    )
    background_default = core.Property(
        object,
        get_background_default,
        set_background_default,
        doc="Default background for whole table",
    )
    alignment_default = core.Property(
        constants.AlignmentFlag,
        get_alignment_default,
        set_alignment_default,
        doc="Default alignment for whole table",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app()
    table = widgets.TableView()
    table.setSortingEnabled(True)
    _source_model = core.StringListModel(["a", "b", "b", "b"])
    model = AppearanceProxyModel(parent=table)
    model.setSourceModel(_source_model)
    model.set_font_default(gui.Font.mono().family())
    model.set_background_default("green")
    index = model.index(0, 0)
    model.setData(index, QtGui.QColor("red"), constants.BACKGROUND_ROLE)
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
