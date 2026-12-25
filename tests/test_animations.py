"""Tests for `prettyqt` package."""

from prettyqt import animations, widgets


def test_slideanimation(qtbot):
    widget = widgets.Widget()
    qtbot.addWidget(widget)
    anim = animations.SlideAnimation(parent=widget)
    anim.set_start_value((20, 20))
    anim.set_end_value((20, 20))
    anim.apply_to(widget)


def test_fx(qtbot):
    widget = widgets.Label("test")
    qtbot.add_widget(widget)
    widget.show()
    widget.fx["windowOpacity"].animate(start=0, end=1, duration=10)
    widget.fx["size"].transition_to((500, 500), duration=10)
    widget.fx.fade_in(duration=10)
    widget.fx.zoom(start=1, end=1.5, duration=10)
    widget.fx.slide(start=(0, 0), end=(100, 0), duration=10)


def test_textanimation_color(qtbot):
    from prettyqt import core, gui, widgets

    label = widgets.Label()
    qtbot.addWidget(label)
    anim = animations.TextAnimation(parent=label)
    assert anim.endValue() == ""
    anim.apply_to(label.text)
    anim.start()
    anim.updateCurrentValue(gui.QColor("red"))
    anim.updateCurrentValue(1.5)
    anim.updateCurrentValue(core.QPoint(3, 4))
    assert label.text() == "3, 4"
    anim.updateCurrentValue(core.QSize(10, 20))
    assert label.text() == "10, 20"
    anim.stop()


def test_zoomanimation_math_and_no_parent(qtbot):
    from prettyqt import core

    widget = widgets.Widget()
    qtbot.addWidget(widget)
    widget.resize(100, 80)
    widget.move(50, 40)

    anim = animations.ZoomAnimation(start=1.0, end=2.0, anchor="center")
    anim.apply_to(widget)
    anim.set_start_value(1.0)
    anim.set_end_value(2.0)
    assert anim.anim1.endValue() == core.QSize(200, 160)
    assert anim.anim2.endValue() == core.QPoint(0, 0)


def test_flasheffect_no_parent_and_args(qtbot):
    from prettyqt import gui
    from prettyqt.animations import flasheffect

    effect = flasheffect.FlashEffect(duration=250, color="blue")
    assert effect._flash_animation.duration() == 250  # noqa: PLR2004
    assert effect._flash_animation.keyValueAt(0.1) == gui.QColor("blue")


def test_fx_highlight_widget(qtbot):
    container = widgets.Widget()
    qtbot.addWidget(container)
    child = widgets.PushButton("hi", parent=container)
    overlay = container.fx.highlight_widget(child)
    assert overlay is not None
    assert overlay.parent() is container


def test_flasheffect_can_flash_again(qtbot):
    from prettyqt import core

    button = widgets.PushButton("flash me")
    qtbot.addWidget(button)
    button.show()
    effect = animations.FlashEffect(duration=30, color="red", parent=button)
    button.setGraphicsEffect(effect)
    for _ in range(2):
        effect.flash()
        assert button.graphicsEffect() is effect
        assert effect.isEnabled()
        animation = effect._flash_animation
        assert animation.state() == core.QAbstractAnimation.State.Running
        qtbot.waitSignal(animation.finished, timeout=2000).wait()
        qtbot.waitUntil(lambda: not effect.isEnabled())  # widget looks normal again


def test_notification_fade_in_and_fade_out_ranges(qtbot):
    """Notification fade_in must go 0->1 and fade_out must go 1->0."""
    from prettyqt.custom_widgets.notification import NotificationArea

    window = widgets.Widget()
    qtbot.addWidget(window)
    window.resize(400, 300)
    window.show()
    area = NotificationArea(window)
    area.set_entry_effect("fade_in", 50)
    area._cursor_in_area = lambda: False  # ty: ignore[invalid-assignment]
    area.display("hello", "info")
    notif = area.box.itemAt(0).widget()
    assert notif.fade_in_anim.startValue() == 0.0
    assert notif.fade_in_anim.endValue() == 1.0
    assert notif.fade_out_anim.startValue() == 1.0
    assert notif.fade_out_anim.endValue() == 0.0
    qtbot.waitUntil(lambda: notif.opacity_effect.opacity() == 1.0, timeout=2000)


def test_notification_timeout_after_the_area_is_gone(qtbot):
    """The timeout of a notification must not touch an area that was deleted before."""
    from prettyqt.custom_widgets.notification import NotificationArea

    window = widgets.Widget()
    area = NotificationArea(window)
    area._cursor_in_area = lambda: False  # ty: ignore[invalid-assignment]
    area.display("hello", "info", timeout=50)
    window.deleteLater()
    with qtbot.captureExceptions() as exceptions:
        qtbot.wait(200)
    assert not exceptions


def test_fx_fade_in_after_fade_out_double_call_and_child(qtbot):
    """fx.fade_in() must recover from fade_out(), repeated calls, and work on children."""
    win = widgets.Widget()
    qtbot.addWidget(win)
    win.resize(60, 60)
    win.show()

    win.fx.fade_out(40)
    qtbot.waitUntil(lambda: win.windowOpacity() == 0.0, timeout=2000)
    win.fx.fade_in(40)
    qtbot.waitUntil(lambda: win.windowOpacity() == 1.0, timeout=2000)

    # Second fade_in during a running fade_in must still reach 1.0
    win2 = widgets.Widget()
    qtbot.addWidget(win2)
    win2.resize(60, 60)
    win2.show()
    win2.fx.fade_in(150)
    qtbot.wait(40)
    win2.fx.fade_in(60)
    qtbot.waitUntil(lambda: win2.windowOpacity() == 1.0, timeout=2000)

    # Child widget fade_out / fade_in must animate a GraphicsOpacityEffect
    parent = widgets.Widget()
    qtbot.addWidget(parent)
    layout = parent.set_layout("vertical")
    btn = widgets.PushButton("button")
    layout.add(btn)
    parent.show()

    btn.fx.fade_out(40)
    qtbot.waitUntil(
        lambda: (
            isinstance(btn.graphicsEffect(), widgets.QGraphicsOpacityEffect)
            and btn.graphicsEffect().opacity() == 0.0
        ),
        timeout=2000,
    )
    btn.fx.fade_in(40)
    qtbot.waitUntil(lambda: btn.graphicsEffect() is None, timeout=2000)


def test_sequential_animation_group_reverse_and_container_slicing(qtbot):
    """SequentialAnimationGroup.reverse() and negative container slices must work."""
    from prettyqt import core

    def make_group():
        grp = core.SequentialAnimationGroup()
        for start, end in ((0, 1), (1, 2), (2, 3)):
            anim = core.VariantAnimation()
            anim.set_range(start, end)
            grp.addAnimation(anim)
        return grp

    def ranges(anims):
        return [(a.startValue(), a.endValue()) for a in anims]

    g = make_group()
    g.reverse()
    assert ranges(g) == [(3, 2), (2, 1), (1, 0)]
    assert ranges(make_group().reversed()) == [(3, 2), (2, 1), (1, 0)]

    g = make_group()
    as_list = list(g)
    assert ranges(g[-2:]) == ranges(as_list[-2:])
    assert ranges(g[:-1]) == ranges(as_list[:-1])
    assert ranges(g[:0]) == ranges(as_list[:0])
    assert ranges(g[:5]) == ranges(as_list[:5])
    assert ranges(g[::-1]) == ranges(as_list[::-1])

    bar = widgets.ToolBar()
    qtbot.addWidget(bar)
    for text in "abc":
        bar.addAction(text)
    assert len(bar[:-1]) == 2  # noqa: PLR2004
    assert len(bar[-2:]) == 2  # noqa: PLR2004
    assert len(bar[:0]) == 0

    model = core.StringListModel(["a", "b", "c"])
    assert [idx.data() for idx in model[:-1, 0]] == ["a", "b"]
    assert [idx.data() for idx in model[-2:, 0]] == ["b", "c"]
    assert model[:0, 0] == []
    data, _, _ = model.get_table_data(y_range=slice(None, -1))
    assert data == [["a"], ["b"]]
    data_empty, _, _ = model.get_table_data(y_range=slice(None, 0))
    assert data_empty == []
