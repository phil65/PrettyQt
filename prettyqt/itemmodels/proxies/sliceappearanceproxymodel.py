from typing import TYPE_CHECKING

from prettyqt import constants, core, gui, itemmodels
from prettyqt.utils import colors


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


class SliceAppearanceProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model to change foreground, background, font and alignment of a slice.

    Only the options which are set get applied, the other roles show the source's
    values. With `override=False`, the options only fill in cells where the source
    has no value for that role.
    """

    ID = "slice_appearance"
    ICON = "mdi.palette-outline"

    font_changed = core.Signal(gui.QFont)
    foreground_changed = core.Signal(gui.QColor)
    background_changed = core.Signal(gui.QColor)
    alignment_changed = core.Signal(constants.AlignmentFlag)

    def __init__(
        self,
        foreground: gui.QColor | gui.QBrush | str | None = None,
        background: gui.QColor | gui.QBrush | str | None = None,
        font: str | gui.QFont | None = None,
        alignment: constants.AlignmentFlag | constants.AlignmentStr | None = None,
        override: bool = True,
        **kwargs,
    ):
        # invalid colors / None mean "not set": the source's value shows
        self._foreground = gui.QColor()
        self._background = gui.QColor()
        self._font: gui.QFont | None = None
        self._alignment: constants.AlignmentFlag | None = None
        self._override = override
        super().__init__(**kwargs)
        self.set_foreground(foreground)
        self.set_background(background)
        self.set_font(font)
        self.set_alignment(alignment)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        match role:
            case constants.FOREGROUND_ROLE:
                value = self._foreground if self._foreground.isValid() else None
            case constants.BACKGROUND_ROLE:
                value = self._background if self._background.isValid() else None
            case constants.FONT_ROLE:
                value = self._font
            case constants.ALIGNMENT_ROLE:
                value = self._alignment
            case _:
                value = None
        if value is None or not self.indexer_contains(index):
            return super().data(index, role)
        if self._override:
            return value
        data = super().data(index, role)
        return value if data is None else data

    def _emit_slice_changed(self, role: constants.ItemDataRole):
        """Tell views that given role changed for the cells of the slice."""
        rows, columns = self.get_row_range(), self.get_column_range()
        if not rows or not columns:
            return
        top_left = self.index(min(rows), min(columns))
        bottom_right = self.index(max(rows), max(columns))
        self.dataChanged.emit(top_left, bottom_right, [role])

    def set_font(self, font: gui.QFont | str | None):
        font = gui.QFont(font) if font else None
        if font == self._font:
            return
        self._font = font
        self._emit_slice_changed(constants.FONT_ROLE)
        self.font_changed.emit(self.get_font())

    def get_font(self) -> gui.QFont:
        return gui.QFont() if self._font is None else self._font

    def set_foreground(self, foreground: datatypes.ColorAndBrushType | None):
        color = self._to_color(foreground)
        if color == self._foreground:
            return
        self._foreground = color
        self._emit_slice_changed(constants.FOREGROUND_ROLE)
        self.foreground_changed.emit(color)

    def get_foreground(self) -> gui.QColor:
        return self._foreground

    def set_background(self, background: datatypes.ColorAndBrushType | None):
        color = self._to_color(background)
        if color == self._background:
            return
        self._background = color
        self._emit_slice_changed(constants.BACKGROUND_ROLE)
        self.background_changed.emit(color)

    def get_background(self) -> gui.QColor:
        return self._background

    @staticmethod
    def _to_color(value: datatypes.ColorAndBrushType | None) -> gui.QColor:
        match value:
            case None:
                return gui.QColor()
            case gui.QBrush():
                return value.color()
            case _:
                return colors.get_color(value).as_qt()

    def set_alignment(
        self, alignment: constants.AlignmentFlag | constants.AlignmentStr | None
    ):
        if alignment is not None:
            alignment = constants.ALIGNMENTS.get_enum_value(alignment)
        if alignment == self._alignment:
            return
        self._alignment = alignment
        self._emit_slice_changed(constants.ALIGNMENT_ROLE)
        self.alignment_changed.emit(self.get_alignment())

    def get_alignment(self) -> constants.AlignmentFlag:
        """Return the alignment (Qt's default left / v-center if none is set)."""
        return constants.ALIGN_CENTER_LEFT if self._alignment is None else self._alignment

    font_value = core.Property(
        gui.QFont,
        get_font,
        set_font,
        notify=font_changed,
        doc="Font to use for overriding",
    )
    foreground_value = core.Property(
        gui.QColor,
        get_foreground,
        set_foreground,
        notify=foreground_changed,
        doc="Foreground to use for overriding",
    )
    background_value = core.Property(
        gui.QColor,
        get_background,
        set_background,
        notify=background_changed,
        doc="Background to use for overriding",
    )
    alignment_value = core.Property(
        constants.AlignmentFlag,
        get_alignment,
        set_alignment,
        notify=alignment_changed,
        doc="Alignment to use for overriding",
    )


if __name__ == "__main__":
    from prettyqt import debugging, gui, widgets

    app = widgets.app()
    table = debugging.example_table()
    table.proxifier[:, 1].style()
    table.show()
    with app.debug_mode():
        app.exec()
