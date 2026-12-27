"""A lightweight module handling iconic fonts.

It is designed to provide a simple way for creating gui.QIcons from glyphs.

From a user's viewpoint, the main entry point is the ``IconicFont`` class which
contains methods for loading new iconic fonts with their character map and
methods returning instances of ``QIcon``.

"""

# Standard library imports
from typing import TYPE_CHECKING, Any

from prettyqt import constants, core, gui
from prettyqt.iconprovider import chariconengine
from prettyqt.qt import QtWidgets


if TYPE_CHECKING:
    from collections.abc import Iterable

    from prettyqt.qt import QtCore


_default_options: dict[str, Any] = {
    "color": None,
    "color_disabled": None,
    "opacity": 1.0,
    "scale_factor": 1.0,
}
"""Default options; a colour of None follows the application palette (`palette_color`)."""

# Mode -> (foreground role, background role, how much of the background to mix in).
# Normal / Active: the palette's window text, slightly softened (dark grey in a light
# palette, light grey in a dark one); Disabled: closer to the background; Selected:
# the highlighted text (drawn on the highlight colour).
_Role = gui.QPalette.ColorRole
_PALETTE_COLORS = {
    gui.QIcon.Mode.Normal: (_Role.WindowText, _Role.Window, 0.2),
    gui.QIcon.Mode.Active: (_Role.WindowText, _Role.Window, 0.2),
    gui.QIcon.Mode.Disabled: (_Role.WindowText, _Role.Window, 0.6),
    gui.QIcon.Mode.Selected: (_Role.HighlightedText, _Role.Highlight, 0.0),
}

ICON_KW = [
    "char",
    "on",
    "off",
    "active",
    "selected",
    "disabled",
    "on_active",
    "on_selected",
    "on_disabled",
    "off_active",
    "off_selected",
    "off_disabled",
]

VALID_OPTIONS = [
    "active",
    "selected",
    "disabled",
    "on",
    "off",
    "on_active",
    "on_selected",
    "on_disabled",
    "off_active",
    "off_selected",
    "off_disabled",
    "color",
    "color_on",
    "color_off",
    "color_active",
    "color_selected",
    "color_disabled",
    "color_on_selected",
    "color_on_active",
    "color_on_disabled",
    "color_off_selected",
    "color_off_active",
    "color_off_disabled",
    "animation",
    "offset",
    "scale_factor",
    "rotated",
    "hflip",
    "vflip",
]

COLOR_OPTIONS = {
    gui.QIcon.State.On: {
        gui.QIcon.Mode.Normal: ("color_on", "on"),
        gui.QIcon.Mode.Disabled: ("color_on_disabled", "on_disabled"),
        gui.QIcon.Mode.Active: ("color_on_active", "on_active"),
        gui.QIcon.Mode.Selected: ("color_on_selected", "on_selected"),
    },
    gui.QIcon.State.Off: {
        gui.QIcon.Mode.Normal: ("color_off", "off"),
        gui.QIcon.Mode.Disabled: ("color_off_disabled", "off_disabled"),
        gui.QIcon.Mode.Active: ("color_off_active", "off_active"),
        gui.QIcon.Mode.Selected: ("color_off_selected", "off_selected"),
    },
}


def set_global_defaults(**kwargs: Any):
    """Set global defaults for the options passed to the icon painter."""
    for k, v in kwargs.items():
        if k not in VALID_OPTIONS:
            msg = f"Invalid option {k!r}"
            raise KeyError(msg)
        _default_options[k] = v


def palette_color(
    mode: gui.QIcon.Mode = gui.QIcon.Mode.Normal, palette: gui.QPalette | None = None
) -> gui.QColor:
    """Return the icon colour for `mode` derived from `palette` (default: the app's).

    Used for icons without an explicit colour, at paint time: such icons follow a
    palette change (light / dark theme) on their next repaint.
    """
    fg_role, bg_role, amount = _PALETTE_COLORS[mode]
    if palette is None:
        palette = gui.QGuiApplication.palette()
    fg = palette.color(fg_role)
    if not amount:
        return gui.QColor(fg)
    bg = palette.color(bg_role)
    return gui.QColor.fromRgbF(
        fg.redF() + (bg.redF() - fg.redF()) * amount,
        fg.greenF() + (bg.greenF() - fg.greenF()) * amount,
        fg.blueF() + (bg.blueF() - fg.blueF()) * amount,
        fg.alphaF(),
    )


class FontError(Exception):
    """Exception for font errors."""


class IconicFont:
    """Main class for managing iconic fonts."""

    def __init__(self, *args):
        super().__init__()
        self.icon_cache = {}
        self.fonts = {font.prefix: font for font in args}

    def paint(
        self,
        painter: gui.Painter,
        rect: QtCore.QRect,
        mode: gui.QIcon.Mode,
        state: gui.QIcon.State,
        options: Iterable[dict[str, Any]],
    ):
        color_str, char_key = COLOR_OPTIONS[state][mode]
        # Painting straight onto a widget (e.g. an item view's viewport): its palette.
        device = painter.device()
        palette = device.palette() if isinstance(device, QtWidgets.QWidget) else None
        for opt in options:
            draw_rect = core.QRect(rect)
            painter.save()
            value = opt[color_str]
            color = palette_color(mode, palette) if value is None else gui.Color(value)
            painter.setPen(color)

            # A 16 pixel-high icon yields a font size of 14, which is pixel perfect
            # for font-awesome. 16 * 0.875 = 14
            # The reason why the glyph size is smaller than the icon size is to
            # account for font bearing.

            draw_size = round(0.875 * draw_rect.height() * opt["scale_factor"])
            # Animation setup hook
            if (animation := opt.get("animation")) is not None:
                animation.setup(painter, draw_rect)
            prefix, char = opt[char_key]
            font = self.fonts[prefix].get_font(draw_size)
            painter.setFont(font)
            if "offset" in opt:
                draw_rect.translate(
                    round(opt["offset"][0] * draw_rect.width()),
                    round(opt["offset"][1] * draw_rect.height()),
                )
            x_center = draw_rect.width() * 0.5
            y_center = draw_rect.height() * 0.5
            painter.translate(x_center, y_center)
            transform = gui.Transform()
            if opt.get("vflip") is True:
                transform.scale(1, -1)
            if opt.get("hflip") is True:
                transform.scale(-1, 1)
            if "rotated" in opt:
                transform.rotate(opt["rotated"])
            painter.setTransform(transform, True)
            painter.translate(-x_center, -y_center)
            if (opacity := opt.get("opacity")) is not None:
                painter.setOpacity(opacity)

            painter.drawText(draw_rect, int(constants.ALIGN_CENTER), char)
            painter.restore()

    def has_valid_font_ids(self) -> bool:
        """Validates instance's font ids are loaded to QFontDatabase.

        It is possible that QFontDatabase was reset or QApplication was recreated
        in both cases it is possible that font is not available.
        """
        # Check stored font ids are still available
        return all(font.is_valid() for font in self.fonts.values())

    def icon(self, *names, **kwargs) -> gui.QIcon:
        """Returns a gui.QIcon object corresponding to the provided icon name."""
        cache_key = f"{names}{kwargs}"
        opts = kwargs.pop("options", [{}] * len(names))
        if len(opts) != len(names):
            msg = f'"options" must be a list of size {len(names)}'
            raise TypeError(msg)
        has_animation = (
            kwargs.get("animation") is not None
            or _default_options.get("animation") is not None
            or any(o.get("animation") is not None for o in opts)
        )
        if not has_animation and cache_key in self.icon_cache:
            return self.icon_cache[cache_key]
        parsed_options = [self._parse_options(o, kwargs, n) for o, n in zip(opts, names)]
        engine = chariconengine.CharIconEngine(self, parsed_options)
        icon = gui.QIcon(engine)
        if not has_animation:
            self.icon_cache[cache_key] = icon
        return icon

    def _parse_options(
        self, specific_options: dict, general_options: dict, name: str
    ) -> dict[str, Any]:
        options: dict[str, Any] = (
            dict(_default_options, **general_options) | specific_options
        )
        # Handle icons for modes (Active, Disabled, Selected, Normal)
        # and states (On, Off)
        char = options.get("char", name)
        on = options.get("on", char)
        off = options.get("off", char)
        active = options.get("active", on)
        selected = options.get("selected", active)
        disabled = options.get("disabled", char)
        on_active = options.get("on_active", active)
        on_selected = options.get("on_selected", selected)
        on_disabled = options.get("on_disabled", disabled)
        off_active = options.get("off_active", active)
        off_selected = options.get("off_selected", selected)
        off_disabled = options.get("off_disabled", disabled)

        icon_dict = {
            "char": char,
            "on": on,
            "off": off,
            "active": active,
            "selected": selected,
            "disabled": disabled,
            "on_active": on_active,
            "on_selected": on_selected,
            "on_disabled": on_disabled,
            "off_active": off_active,
            "off_selected": off_selected,
            "off_disabled": off_disabled,
        }
        names = [icon_dict.get(kw, name) for kw in ICON_KW]
        glyphs: list[tuple[str, str]] = []
        for icon_name in names:
            if "." not in icon_name:
                msg = "Invalid icon name"
                raise Exception(msg)  # noqa: TRY002
            prefix, n = icon_name.split(".")
            if prefix not in self.fonts:
                msg = f"Invalid font prefix {prefix!r}"
                raise Exception(msg)  # noqa: TRY002
            if n not in self.fonts[prefix].charmap:
                msg = f"Invalid icon name {n!r} in font {prefix!r}"
                raise Exception(msg)  # noqa: TRY002
            glyphs.append((prefix, self.fonts[prefix].charmap[n]))
        options |= dict(zip(ICON_KW, glyphs, strict=True))

        # Handle colors for modes (Active, Disabled, Selected, Normal)
        # and states (On, Off)
        color = options.get("color")
        options.setdefault("color_on", color)
        options.setdefault("color_active", options["color_on"])
        options.setdefault("color_selected", options["color_active"])
        options.setdefault("color_on_active", options["color_active"])
        options.setdefault("color_on_selected", options["color_selected"])
        options.setdefault("color_on_disabled", options["color_disabled"])
        options.setdefault("color_off", color)
        options.setdefault("color_off_active", options["color_active"])
        options.setdefault("color_off_selected", options["color_selected"])
        options.setdefault("color_off_disabled", options["color_disabled"])
        return options
