"""Tests for `prettyqt.iconprovider`."""

import gc
import weakref

import pytest

from prettyqt import core, gui, iconprovider, widgets
from prettyqt.iconprovider import animation, chariconengine, svgbuffericonengine
from prettyqt.qt import QtGui, QtWidgets


SAMPLE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    '<rect width="24" height="24" fill="currentColor"/>'
    "</svg>"
)


@pytest.mark.parametrize(
    "icon_name",
    [
        "mdi.folder",
        "fa5s.adjust",
        "fa5b.500px",
        "ri.4k-fill",
        "msc.account",
        "ei.address-book",
        "ph.activity",
    ],
)
def test_get_icon_prefixes(qapp, icon_name):
    icon = iconprovider.get_icon(icon_name)
    assert isinstance(icon, gui.Icon)
    assert not icon.isNull()
    pm = icon.pixmap(16, 16)
    assert not pm.isNull()


def test_get_icon_options(qapp):
    raw_icon = iconprovider.get_icon("mdi.folder", color="red", as_qicon=True)
    assert isinstance(raw_icon, QtGui.QIcon)
    assert not raw_icon.isNull()

    wrapped = iconprovider.get_icon(raw_icon)
    assert isinstance(wrapped, gui.Icon)
    assert not wrapped.isNull()


def test_char_icon_engine_clone_and_paint(qapp):
    iconic = iconprovider._instance()
    opts = [iconic._parse_options({}, {}, "mdi.folder")]
    engine = chariconengine.CharIconEngine(iconic, opts)

    cloned = engine.clone()
    assert isinstance(cloned, chariconengine.CharIconEngine)
    assert cloned is not engine
    assert cloned.iconic is engine.iconic
    assert cloned.options == engine.options

    pm = engine.pixmap(core.QSize(24, 24), gui.QIcon.Mode.Normal, gui.QIcon.State.Off)
    assert not pm.isNull()
    assert pm.size() == core.QSize(24, 24)

    target = gui.QPixmap(24, 24)
    target.fill(gui.QColor("transparent"))
    with gui.Painter(target) as painter:
        cloned.paint(
            painter,
            core.QRect(0, 0, 24, 24),
            gui.QIcon.Mode.Normal,
            gui.QIcon.State.Off,
        )
    assert not target.isNull()


def test_svg_buffer_icon_engine(qapp):
    engine = svgbuffericonengine.SVGBufferIconEngine(SAMPLE_SVG, color="blue")
    cloned = engine.clone()
    assert isinstance(cloned, svgbuffericonengine.SVGBufferIconEngine)
    assert cloned is not engine

    engine.change_color("green")
    pm = engine.pixmap(core.QSize(24, 24), gui.QIcon.Mode.Normal, gui.QIcon.State.Off)
    assert not pm.isNull()
    assert pm.size() == core.QSize(24, 24)

    target = gui.QPixmap(24, 24)
    target.fill(gui.QColor("transparent"))
    with gui.Painter(target) as painter:
        engine.paint(
            painter,
            core.QRect(0, 0, 24, 24),
            gui.QIcon.Mode.Disabled,
            gui.QIcon.State.Off,
        )
    assert not target.isNull()


def test_spin_animation_paint_with_raw_qpainter(qtbot):
    widget = widgets.Widget()
    qtbot.addWidget(widget)
    spin = animation.Spin(widget, interval=50, step=15)
    icon = iconprovider._icon("mdi.folder", animation=spin)

    pm = QtGui.QPixmap(32, 32)
    pm.fill(QtGui.QColor("transparent"))
    rect = core.QRect(0, 0, 32, 32)
    painter = QtGui.QPainter(pm)
    try:
        # First paint initializes the timer in spin.info
        icon.paint(painter, rect)
        assert widget in spin.info
        # Advance angle and paint again to exercise translate/rotate on raw QPainter
        spin._update()
        icon.paint(painter, rect)
    finally:
        painter.end()
        if widget in spin.info:
            spin.info[widget][0].stop()

    assert not pm.isNull()


def _glyph_color(icon: QtGui.QIcon, mode=gui.QIcon.Mode.Normal) -> QtGui.QColor:
    """Return the colour of the most opaque pixel of a 32 px rendering."""
    image = icon.pixmap(core.QSize(32, 32), mode).toImage()
    best = QtGui.QColor(0, 0, 0, 0)
    for x in range(image.width()):
        for y in range(image.height()):
            color = image.pixelColor(x, y)
            if color.alpha() > best.alpha():
                best = color
    return best


@pytest.fixture
def app_palette(qapp):
    """Restore the application palette after the test."""
    old = QtGui.QPalette(qapp.palette())
    yield qapp
    qapp.setPalette(old)


def test_icon_without_color_follows_palette(app_palette):
    icon = iconprovider.get_icon("mdi.folder")
    app_palette.setPalette(gui.Palette())
    light = _glyph_color(icon)
    assert light.lightness() < 100  # noqa: PLR2004
    app_palette.setPalette(gui.Palette.create_dark_palette())
    dark = _glyph_color(icon)  # the same (cached) icon, repainted
    assert dark.lightness() > 155  # noqa: PLR2004
    disabled = _glyph_color(icon, gui.QIcon.Mode.Disabled)
    assert 53 < disabled.lightness() < dark.lightness()  # noqa: PLR2004
    selected = _glyph_color(icon, gui.QIcon.Mode.Selected)
    highlighted_text = app_palette.palette().color(gui.QPalette.ColorRole.HighlightedText)
    assert selected.rgb() == highlighted_text.rgb()


def test_icon_explicit_color_is_kept(app_palette):
    icon = iconprovider.get_icon("mdi.folder", color="red")
    for palette in (gui.Palette(), gui.Palette.create_dark_palette()):
        app_palette.setPalette(palette)
        assert _glyph_color(icon).rgb() == QtGui.QColor("red").rgb()


def test_palette_color(app_palette):
    app_palette.setPalette(gui.Palette.create_dark_palette())
    normal = iconprovider.palette_color()
    assert normal.lightness() > 155  # noqa: PLR2004
    app_palette.setPalette(gui.Palette())
    assert iconprovider.palette_color().lightness() < 100  # noqa: PLR2004


def test_set_theme_keeps_icons_on_palette(app_palette):
    icon = iconprovider.get_icon("mdi.folder")
    try:
        app_palette.set_theme("dark")
        assert _glyph_color(icon).lightness() > 155  # noqa: PLR2004
        app_palette.set_theme("default")
        assert _glyph_color(icon).lightness() < 100  # noqa: PLR2004
    finally:
        app_palette.set_stylesheet("")


def test_icon_painted_on_widget_uses_its_palette(app_palette):
    """An icon painted straight onto a widget takes the widget's palette."""
    app_palette.setPalette(gui.Palette())
    icon = iconprovider.get_icon("mdi.folder")

    class Canvas(widgets.QWidget):
        def paintEvent(self, event):
            painter = QtGui.QPainter(self)
            icon.paint(painter, core.QRect(0, 0, 32, 32))
            painter.end()

    canvas = Canvas()
    canvas.resize(32, 32)
    canvas.setPalette(gui.Palette.create_dark_palette())
    image = canvas.grab().toImage()
    colors = [image.pixelColor(x, y).lightness() for x in range(32) for y in range(32)]
    # the glyph is light on the dark widget (the app palette is light)
    assert max(colors) > 155  # noqa: PLR2004


def test_animated_icon_does_not_leak_widget(qapp):
    """Spin/Pulse icons are not cached in IconicFont.icon_cache and don't leak widgets."""
    iconic = iconprovider._instance()
    cache_before = len(iconic.icon_cache)

    btn = widgets.PushButton("load")
    wref = weakref.ref(btn)
    spin = animation.Spin(btn)
    icon = iconprovider._icon("mdi.loading", animation=spin)
    btn.setIcon(icon)
    pm = QtGui.QPixmap(32, 32)
    with gui.Painter(pm) as painter:
        icon.paint(painter, core.QRect(0, 0, 32, 32))
    assert btn in spin.info
    del icon, btn
    gc.collect()
    assert wref() is None
    assert spin.parent_widget is None
    assert len(spin.info) == 0
    assert len(iconic.icon_cache) == cache_before
    # Safe no-ops after widget is collected
    spin._update()
    with gui.Painter(pm) as painter:
        spin.setup(painter, core.QRect(0, 0, 32, 32))

    # Per-layer animation in options= also skips caching and does not leak
    btn2 = widgets.PushButton("pulse")
    wref2 = weakref.ref(btn2)
    icon2 = iconprovider._icon(
        "mdi.loading", options=[{"animation": animation.Pulse(btn2)}]
    )
    btn2.setIcon(icon2)
    del icon2, btn2
    gc.collect()
    assert wref2() is None
    assert len(iconic.icon_cache) == cache_before


@pytest.mark.parametrize("cls", [animation.Spin, animation.Pulse])
def test_animated_icon_on_widget_created_by_qt(qtbot, cls):
    """The icon turns, although nobody else holds the button's Python wrapper."""
    toolbar = QtWidgets.QToolBar()
    qtbot.addWidget(toolbar)
    action = toolbar.addAction("load")
    spin = cls(toolbar.widgetForAction(action))
    icon = iconprovider._icon("mdi.loading", animation=spin)
    gc.collect()
    assert spin.parent_widget is toolbar.widgetForAction(action)

    def paint() -> QtGui.QImage:
        pm = QtGui.QPixmap(32, 32)
        pm.fill(QtGui.QColor("white"))
        with gui.Painter(pm) as painter:
            icon.paint(painter, core.QRect(0, 0, 32, 32))
        return pm.toImage()

    first = paint()
    spin.info[spin.parent_widget][0].stop()
    spin._update()
    assert paint() != first


@pytest.mark.parametrize("painted", [True, False])
def test_animated_icon_outlives_widget_created_by_qt(qtbot, painted):
    """The icon of an action still works when the button it turned on is gone."""
    toolbar = QtWidgets.QToolBar()
    action = QtGui.QAction("load")
    toolbar.addAction(action)
    spin = animation.Spin(toolbar.widgetForAction(action))
    action.setIcon(iconprovider._icon("mdi.loading", animation=spin))
    if painted:
        action.icon().pixmap(16, 16)
    del toolbar
    gc.collect()
    assert not action.icon().pixmap(16, 16).isNull()
    spin._update()
    assert spin.parent_widget is None


def test_animated_icon_of_removed_button_does_not_leak(qapp):
    """A widget which Qt created, but Python owns by now, is not kept."""
    box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    button = box.buttons()[0]
    box.removeButton(button)
    button.setParent(None)
    button.setIcon(iconprovider._icon("mdi.loading", animation=animation.Spin(button)))
    ref = weakref.ref(button)
    del button
    gc.collect()
    assert ref() is None


@pytest.mark.parametrize("cls", [animation.Spin, animation.Pulse])
def test_animated_icon_of_child_does_not_leak(qapp, cls):
    """Neither a child removed from its parent nor one deleted with it is kept."""
    parents = [widgets.Widget(), widgets.Widget()]
    buttons = [widgets.PushButton("load", parent) for parent in parents]
    for button in buttons:
        button.setIcon(iconprovider._icon("mdi.loading", animation=cls(button)))
    wrefs = [weakref.ref(button) for button in buttons]
    buttons[0].setParent(None)
    del parents[1:], buttons, button
    gc.collect()
    assert [ref() for ref in wrefs] == [None, None]


def test_mixed_prefix_state_icon_uses_matching_font(qapp):
    """Each state/mode entry keeps its own font prefix instead of sharing the last one."""
    iconic = iconprovider._instance()
    opts = iconic._parse_options({}, {"on": "fa5s.star"}, "fa5.star")
    assert opts["off"][0] == "fa5"
    assert opts["on"][0] == "fa5s"
    assert opts["disabled"][0] == "fa5"
    assert opts["active"][0] == "fa5s"

    icon = iconprovider._icon("fa5.star", on="fa5s.star")
    off_img = icon.pixmap(
        core.QSize(32, 32), gui.QIcon.Mode.Normal, gui.QIcon.State.Off
    ).toImage()
    on_img = icon.pixmap(
        core.QSize(32, 32), gui.QIcon.Mode.Normal, gui.QIcon.State.On
    ).toImage()
    assert off_img != on_img
