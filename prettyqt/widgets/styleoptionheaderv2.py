from prettyqt import constants, widgets


class StyleOptionHeaderV2(widgets.StyleOptionHeaderMixin, widgets.QStyleOptionHeaderV2):
    """Describes the parameters for drawing a header (v2)."""

    def get_text_elide_mode(self) -> constants.TextElideModeStr:
        """Return text elide mode."""
        # textElideMode is a 2-bit C++ bitfield. MSVC sign-extends enum bitfields, so
        # on Windows the default ElideNone (3) reads back as TextElideMode(-1).
        mode = constants.TextElideMode(self.textElideMode.value & 0b11)
        return constants.TEXT_ELIDE_MODE.inverse[mode]
