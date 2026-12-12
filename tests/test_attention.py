"""Tests for drawing attention to a dock and showing an edit state.

activate_dock, flash_attention, InfoBar and MessageOverlay.
"""

import pytest

from prettyqt import animations, constants, core, custom_widgets, gui, widgets
from prettyqt.animations.attention import AttentionBorder
from prettyqt.custom_widgets import infobar


# --- activate_dock ---


def make_window(qtbot):
    window = widgets.MainWindow()
    qtbot.addWidget(window)
    window.setCentralWidget(widgets.PlainTextEdit())
    params = widgets.QDockWidget("Params")  # a plain Qt dock works, too
    params.setObjectName("params")
    form = widgets.QWidget()
    layout = widgets.QFormLayout(form)
    label = widgets.QLabel("no focus", form)
    disabled = widgets.QLineEdit(form)
    disabled.setEnabled(False)
    name = widgets.QLineEdit(form)
    count = widgets.QSpinBox(form)
    layout.addRow(label)
    layout.addRow("Disabled", disabled)
    layout.addRow("Name", name)
    layout.addRow("Count", count)
    params.setWidget(form)
    other = widgets.DockWidget(window_title="Other", object_name="other")
    other.setWidget(widgets.QLineEdit())
    window.addDockWidget(constants.DockWidgetArea.LeftDockWidgetArea, params)
    window.addDockWidget(constants.DockWidgetArea.LeftDockWidgetArea, other)
    window.tabifyDockWidget(params, other)
    window.resize(800, 600)
    window.show()
    other.raise_()
    qtbot.waitUntil(lambda: not other.visibleRegion().isEmpty())
    return window, params, other, name, count


def test_activate_dock_selects_the_tab_and_focuses_the_first_field(qtbot):
    window, params, _other, name, _count = make_window(qtbot)
    assert params.visibleRegion().isEmpty()  # in the tab which is not selected
    assert widgets.activate_dock(name.parentWidget())  # any widget inside works
    qtbot.waitUntil(lambda: not params.visibleRegion().isEmpty())
    # the label and the disabled line edit don't take Tab focus
    qtbot.waitUntil(lambda: window.focusWidget() is name)


def test_activate_dock_shows_a_closed_dock_and_focuses_the_given_widget(qtbot):
    window, params, _other, _name, count = make_window(qtbot)
    params.close()
    assert not params.isVisible()
    assert widgets.activate_dock(params, focus=count)
    assert params.isVisible()
    qtbot.waitUntil(lambda: window.focusWidget() is count)


def test_activate_dock_without_focus(qtbot):
    window, params, other, name, _count = make_window(qtbot)
    focused = other.widget()
    focused.setFocus()
    assert widgets.activate_dock(params, focus=False)
    qtbot.wait(20)
    assert window.focusWidget() is not name


def test_activate_dock_outside_of_a_dock(qtbot):
    widget = widgets.QLineEdit()
    qtbot.addWidget(widget)
    assert not widgets.activate_dock(widget)


def test_dockwidget_activate_and_raise_dock(qtbot):
    window, _params, other, _name, _count = make_window(qtbot)
    dock = widgets.DockWidget(window_title="Third")
    content = widgets.LineEdit()
    dock.setWidget(content)
    window.addDockWidget(constants.DockWidgetArea.RightDockWidgetArea, dock)
    dock.setFloating(True)
    dock.close()
    assert dock.activate()
    assert dock.isVisible()
    qtbot.waitUntil(lambda: content.hasFocus() or dock.focusWidget() is content)
    other_content = widgets.LineEdit()
    other.setWidget(other_content)
    other.close()
    assert other_content.raise_dock()
    assert other.isVisible()
    assert not widgets.LineEdit().raise_dock()  # no parent


def test_activate_dock_does_not_keep_a_dropped_dock_alive():
    """A dock dropped after activate() is freed at once, and its timer does not crash.

    The focus timer's closure held the dock strongly: it was the last reference, and
    deleting the timer then deleted the dock inside the timer's destructor (PySide6
    segfault). Runs in a subprocess so a crash fails the test, not the suite.
    """
    import os
    import subprocess
    import sys

    from prettyqt import qt

    code = """
import gc, weakref
from prettyqt import widgets

app = widgets.Application([])
gc.disable()
dock = widgets.DockWidget(window_title="Params")
dock.set_widget(widgets.LineEdit())
dock.show()
dock.activate()
app.processEvents()  # the focus timer fires and schedules its deletion
ref = weakref.ref(dock)
del dock
assert ref() is None, "dock kept alive"
app.processEvents()
app.processEvents()
print("ok")
"""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_API=qt.API)
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "ok" in result.stdout


def test_first_tab_focus_widget_skips_hidden_widgets(qtbot):
    from prettyqt.widgets.dockwidget import first_tab_focus_widget

    container = widgets.QWidget()
    qtbot.addWidget(container)
    hidden = widgets.QLineEdit(container)
    hidden.hide()
    shown = widgets.QLineEdit(container)
    assert first_tab_focus_widget(container) is shown
    shown.setFocusPolicy(constants.FocusPolicy.NoFocus)
    assert first_tab_focus_widget(container) is None


# --- flash_attention ---


def attention_borders(widget) -> list[AttentionBorder]:
    direct = constants.FindChildOption.FindDirectChildrenOnly
    return widget.findChildren(AttentionBorder, options=direct)


def test_flash_attention_border(qtbot):
    widget = widgets.QFrame()
    qtbot.addWidget(widget)
    widget.resize(200, 120)
    effect = widgets.QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    widget.show()
    animation = animations.flash_attention(widget, duration=40, pulses=2)
    assert animation.loopCount() == 2  # noqa: PLR2004
    assert animation.state() == core.QAbstractAnimation.State.Running
    [overlay] = attention_borders(widget)
    assert overlay.isVisible()
    assert overlay.geometry() == widget.rect()
    highlight = widget.palette().color(gui.QPalette.ColorRole.Highlight)
    assert overlay.get_border_color() == highlight
    assert widget.graphicsEffect() is effect  # the widget's own effect stays
    qtbot.waitUntil(lambda: not attention_borders(widget), timeout=2000)


def test_flash_attention_border_paints_the_color(qtbot):
    widget = widgets.QWidget()
    qtbot.addWidget(widget)
    widget.resize(100, 60)
    widget.show()
    animations.flash_attention(widget, color="red", duration=5000)
    [overlay] = attention_borders(widget)
    overlay.set_strength(1.0)
    image = widget.grab().toImage()
    assert image.pixelColor(1, 1) == gui.QColor("red")
    assert image.pixelColor(50, 30) != gui.QColor("red")  # only a faint fill


def test_flash_attention_replaces_a_running_flash(qtbot):
    widget = widgets.QWidget()
    qtbot.addWidget(widget)
    widget.show()
    animations.flash_attention(widget, duration=5000)
    animations.flash_attention(widget, duration=5000)
    qtbot.waitUntil(lambda: len(attention_borders(widget)) == 1)


def test_flash_attention_tint(qtbot):
    widget = widgets.QPushButton("tint")
    qtbot.addWidget(widget)
    widget.show()
    for _ in range(2):  # can run again
        animation = animations.flash_attention(widget, mode="tint", duration=30)
        assert isinstance(widget.graphicsEffect(), animations.FlashEffect)
        assert animation.state() == core.QAbstractAnimation.State.Running
        qtbot.waitUntil(
            lambda animation=animation: (
                animation.state() == core.QAbstractAnimation.State.Stopped
            )
        )


def test_flash_attention_invalid_arguments(qtbot):
    widget = widgets.QWidget()
    qtbot.addWidget(widget)
    with pytest.raises(ValueError, match="mode"):
        animations.flash_attention(widget, mode="blink")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="pulses"):
        animations.flash_attention(widget, pulses=0)


# --- InfoBar ---


def luminance(color: gui.QColor) -> float:
    def channel(value: float) -> float:
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4  # noqa: PLR2004

    return (
        0.2126 * channel(color.redF())
        + 0.7152 * channel(color.greenF())
        + 0.0722 * channel(color.blueF())
    )


def contrast(a: gui.QColor, b: gui.QColor) -> float:
    light, dark = sorted([luminance(a), luminance(b)], reverse=True)
    return (light + 0.05) / (dark + 0.05)


def make_palette(window: str, text: str) -> gui.QPalette:
    palette = gui.QPalette()
    palette.setColor(gui.QPalette.ColorRole.Window, gui.QColor(window))
    palette.setColor(gui.QPalette.ColorRole.WindowText, gui.QColor(text))
    palette.setColor(gui.QPalette.ColorRole.Highlight, gui.QColor("#3daee9"))
    return palette


@pytest.mark.parametrize("kind", ["info", "positive", "warning", "error"])
@pytest.mark.parametrize(
    ("window", "text"), [("#eff0f1", "#232629"), ("#202326", "#fcfcfc")]
)
def test_infobar_is_readable_in_light_and_dark(qtbot, kind, window, text):
    bar = custom_widgets.InfoBar("message", kind=kind, icon=True)
    qtbot.addWidget(bar)
    bar.setPalette(make_palette(window, text))
    background = bar._background_color()
    assert background != gui.QColor(window)  # tinted by the kind
    assert contrast(background, gui.QColor(text)) >= 4.5  # noqa: PLR2004
    bar.show()
    bar.grab()  # paints


def test_infobar_kind_text_and_icon(qtbot):
    bar = custom_widgets.InfoBar("Preview, not applied")
    qtbot.addWidget(bar)
    bar.show()
    assert bar.get_text() == "Preview, not applied"
    assert bar.get_kind() == "info"
    assert bar.property("kind") == "info"
    assert bar._icon_label.isHidden()
    bar.set_kind("warning")
    assert bar.get_kind() == "warning"
    assert bar.property("kind") == "warning"
    assert bar.get_color() == gui.QColor(*infobar.KIND_COLORS["warning"])
    bar.set_icon(True)
    assert not bar._icon_label.isHidden()
    bar.set_icon("mdi.eye")
    assert not bar._icon_label.isHidden()
    bar.set_text("Sorted by a")
    assert bar.get_text() == "Sorted by a"
    with pytest.raises(ValueError, match="Invalid kind"):
        bar.set_kind("fatal")  # type: ignore[arg-type]


def test_infobar_actions(qtbot):
    bar = custom_widgets.InfoBar("Preview, not applied")
    qtbot.addWidget(bar)
    calls: list[str] = []
    apply = bar.add_action("Apply", lambda: calls.append("apply"))
    action = gui.QAction("Discard", bar)
    action.triggered.connect(lambda: calls.append("discard"))
    discard = bar.add_action(action)
    assert bar.get_buttons() == [apply, discard]
    bar.show()
    qtbot.mouseClick(apply, constants.MouseButton.LeftButton)
    qtbot.mouseClick(discard, constants.MouseButton.LeftButton)
    assert calls == ["apply", "discard"]
    action.setText("Throw away")
    action.setEnabled(False)
    assert discard.text() == "Throw away"
    assert not discard.isEnabled()
    bar.clear_actions()
    assert bar.get_buttons() == []
    assert not apply.isVisible()


def test_infobar_close_and_animations(qtbot):
    container = widgets.QWidget()
    qtbot.addWidget(container)
    layout = widgets.QVBoxLayout(container)
    bar = custom_widgets.InfoBar("closable", closable=True)
    layout.addWidget(bar)
    layout.addStretch()
    container.resize(400, 200)
    bar.hide()
    container.show()
    assert bar.is_closable()
    animation = bar.animated_show(duration=30)
    assert animation is not None
    assert bar.isVisible()
    qtbot.waitUntil(lambda: bar.maximumHeight() == infobar.QWIDGETSIZE_MAX)
    qtbot.waitUntil(lambda: bar.height() > 0)
    assert bar.animated_show() is None  # already shown
    with qtbot.waitSignal(bar.closed):
        qtbot.mouseClick(bar._close_button, constants.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not bar.isVisible())
    assert bar.maximumHeight() == infobar.QWIDGETSIZE_MAX
    assert bar.animated_hide() is None  # already hidden
    bar.set_closable(False)
    assert not bar.is_closable()


def test_infobar_layout_has_no_warnings(qtbot):
    from prettyqt import debugging

    bar = custom_widgets.InfoBar("Preview, not applied", kind="warning", icon=True)
    bar.add_action("Apply")
    bar.add_action("Discard")
    bar.set_closable(True)
    qtbot.addWidget(bar)
    bar.resize(500, bar.sizeHint().height())
    bar.show()
    assert debugging.inspect_tree(bar)[1] == []


# --- MessageOverlay ---


def test_messageoverlay(qtbot):
    view = widgets.TableWidget(5, 3)
    qtbot.addWidget(view)
    view.resize(500, 300)
    view.show()
    overlay = custom_widgets.MessageOverlay(view)
    assert not overlay.isVisible()
    calls: list[str] = []
    overlay.show_message(
        "Computing…",
        "5 rows",
        buttons=[("Cancel", lambda: calls.append("cancel"))],
        busy=True,
    )
    assert overlay.isVisible()
    assert overlay.geometry() == view.rect()
    assert not overlay.testAttribute(
        constants.WidgetAttribute.WA_TransparentForMouseEvents
    )
    assert overlay.title_label.text() == "Computing…"
    assert overlay.detail_label.isVisible()
    assert overlay.is_busy()
    cancel = overlay.get_button("Cancel")
    assert cancel is not None
    qtbot.mouseClick(cancel, constants.MouseButton.LeftButton)
    assert calls == ["cancel"]
    view.resize(600, 400)
    assert overlay.geometry() == view.rect()
    action = gui.QAction("Retry", overlay)
    action.triggered.connect(lambda: calls.append("retry"))
    overlay.show_message("Failed", buttons=[action], kind="error")
    assert not overlay.is_busy()
    assert not overlay.detail_label.isVisible()
    assert overlay.get_kind() == "error"
    assert overlay.get_button("Cancel") is None
    [retry] = overlay.get_buttons()
    qtbot.mouseClick(retry, constants.MouseButton.LeftButton)
    assert calls == ["cancel", "retry"]
    title_color = overlay.title_label.palette().color(gui.QPalette.ColorRole.WindowText)
    assert title_color != view.palette().color(gui.QPalette.ColorRole.WindowText)
    overlay.grab()  # paints
    overlay.hide_message()
    assert not overlay.isVisible()
    with pytest.raises(ValueError, match="Invalid kind"):
        overlay.show_message("x", kind="fatal")  # type: ignore[arg-type]
