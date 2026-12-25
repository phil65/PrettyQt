import contextlib
import logging
from typing import TYPE_CHECKING, Any, cast
import weakref

from prettyqt import core, widgets
from prettyqt.utils import colors, datatypes, helpers


if TYPE_CHECKING:
    from prettyqt import animations


logger = logging.getLogger(__name__)


class AnimationTimer(core.Timer):
    """Timer with animation attached.

    Is returned for animations in order to stop them afterwards.
    """

    def __init__(
        self,
        animation: core.QAbstractAnimation,
        interval: int,
        single_shot: bool = True,
        parent: core.QObject | None = None,
    ):
        # we could also take targetObject as parent?
        # that would limit the usage to PropertyAnimations though.
        self.animation = animation
        super().__init__(
            timeout=animation.start,
            interval=interval,
            single_shot=single_shot,
            parent=parent,
        )


class AnimationWrapper:
    """Wrapper for property animations."""

    def __init__(self, prop_name: str, fx: Fx):
        self.fx = fx
        self._property_name = prop_name

    @property
    def _widget(self) -> widgets.QWidget:
        return self.fx._widget

    def animate(
        self,
        start: datatypes.VariantType,
        end: datatypes.VariantType,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        duration: int = 1000,
        delay: int | str = 0,
        reverse: bool = False,
        single_shot: bool = True,
    ) -> AnimationTimer:
        """General animation with global coordinates."""
        self._animation = core.PropertyAnimation()
        prop = getattr(self._widget, self._property_name)
        self._animation.apply_to(prop)
        self._animation.set_start_value(start)
        self._animation.set_end_value(end)
        self._animation.set_easing(easing)
        self._animation.set_duration(duration)
        msg = "Setting up animation (start: %s, end: %s, easing: %s, duration: %s"
        logger.debug(msg, start, end, easing, duration)
        if reverse:
            self._animation.append_reversed()
        return self.fx.run(self._animation, delay=delay, single_shot=single_shot)

    def transition_to(
        self,
        end: datatypes.VariantType | tuple,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        duration: int = 1000,
        delay: int | str = 0,
        relative: bool = False,
        reverse: bool = False,
        single_shot: bool = True,
    ) -> AnimationTimer:
        """Makes property transition from current value to given end value."""
        self._animation = core.PropertyAnimation()
        prop = getattr(self._widget, self._property_name)
        self._animation.apply_to(prop)
        prop_name = self._animation.get_property_name()
        obj = cast("widgets.Widget", self._animation.targetObject())  # the Fx widget
        start: datatypes.VariantType = obj.property(prop_name)
        end = datatypes.align_types(start, end)
        if isinstance(end, core.QPoint | core.QRect | core.QPointF | core.QRectF):
            end = obj.map_to("parent", end)
        if relative and hasattr(end, "__add__"):
            end = cast("Any", end) + start  # checked via hasattr above
        return self.animate(
            start,
            end,
            easing=easing,
            duration=duration,
            delay=delay,
            reverse=reverse,
            single_shot=single_shot,
        )

    def transition_from(
        self,
        start: datatypes.VariantType,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        duration: int = 1000,
        delay: int | str = 0,
        relative: bool = False,
        reverse: bool = False,
        single_shot: bool = True,
    ) -> AnimationTimer:
        """Makes property transition from given start value to its current value."""
        self._animation = core.PropertyAnimation()
        prop = getattr(self._widget, self._property_name)
        self._animation.apply_to(prop)
        prop_name = self._animation.get_property_name()
        obj = cast("widgets.Widget", self._animation.targetObject())  # the Fx widget
        end: datatypes.VariantType = obj.property(prop_name)
        start = datatypes.align_types(end, start)
        if isinstance(start, core.QPoint | core.QRect | core.QPointF | core.QRectF):
            start = obj.map_to("parent", start)
        if relative and hasattr(start, "__add__"):
            start = cast("Any", end) + start  # checked via hasattr above
        return self.animate(
            start,
            end,
            easing=easing,
            duration=duration,
            delay=delay,
            reverse=reverse,
            single_shot=single_shot,
        )

    def animate_on_event(
        self,
        event: core.event.TypeStr,
        start: datatypes.VariantType | None,
        end: datatypes.VariantType,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        duration: int = 1000,
        delay: int = 0,
        reverse: bool = False,
    ) -> core.PropertyAnimation:
        """Starts property transition from start to end when given event occurs."""
        self._animation = core.PropertyAnimation()
        prop = getattr(self._widget, self._property_name)
        self._animation.apply_to(prop)
        if start is None:
            prop_name = self._animation.get_property_name()
            obj = cast("widgets.Widget", self._animation.targetObject())
            start = obj.property(prop_name)
            self._animation.setStartValue(start)
            end = datatypes.align_types(start, end)
            if isinstance(end, core.QPoint | core.QRect | core.QPointF | core.QRectF):
                end = obj.map_to("parent", end)
        else:
            self._animation.setStartValue(start)
        self._animation.setEndValue(end)
        self._animation.setDuration(duration)
        self._animation.set_easing(easing)
        if reverse:
            self._animation.append_reversed()

        def on_event(event):
            self.fx.run(self._animation, delay=delay)
            return False

        obj = cast("widgets.Widget", self._animation.targetObject())  # the Fx widget
        obj.add_callback_for_event(on_event, include=event)
        return self._animation


class Fx:
    """Fx delegator which allows a quick and easy way to animate widgets."""

    def __init__(self, widget: widgets.QWidget):
        # Weak: the widget holds its Fx, a strong reference back would put every
        # widget in a reference cycle (freed by a later GC run, not on `del`).
        self._widget_ref = weakref.ref(widget)
        self._wrapper = None
        self._fade_timer: AnimationTimer | None = None
        self._fade_target_opacity: float | None = None
        self._owns_fade_effect: bool = False

    @property
    def _widget(self) -> widgets.QWidget:
        if (widget := self._widget_ref()) is None:
            msg = "The widget of this Fx was deleted."
            raise RuntimeError(msg)
        return widget

    def __getitem__(self, value: str) -> AnimationWrapper:
        value = helpers.to_lower_camel(value)
        logger.debug("Building %r PropertyAnimation for %r", value, self._widget)
        wrapper = AnimationWrapper(value, self)
        self._wrapper = wrapper
        return wrapper

    # def __getattr__(self, attr):
    #     return self.__getitem__(attr)

    def set_colorize_effect(
        self,
        color: datatypes.ColorType,
        strength: float = 0.7,
    ) -> widgets.GraphicsColorizeEffect:
        effect = widgets.GraphicsColorizeEffect(self._widget)
        effect.setColor(colors.get_color(color))
        effect.setStrength(strength)
        self._widget.setGraphicsEffect(effect)
        return effect

    def set_opacity_effect(self, opacity: float) -> widgets.GraphicsOpacityEffect:
        effect = widgets.GraphicsOpacityEffect(self._widget)
        effect.setOpacity(opacity)
        self._widget.setGraphicsEffect(effect)
        return effect

    def set_blur_effect(self, radius: int) -> widgets.GraphicsBlurEffect:
        effect = widgets.GraphicsBlurEffect(self._widget)
        effect.setBlurRadius(radius)
        self._widget.setGraphicsEffect(effect)
        return effect

    def set_drop_shadow_effect(
        self,
        radius: int = 10,
        color: datatypes.ColorType = "blue",
    ) -> widgets.GraphicsDropShadowEffect:
        effect = widgets.GraphicsDropShadowEffect(self._widget)
        effect.setBlurRadius(radius)
        effect.setColor(colors.get_color(color))
        self._widget.setGraphicsEffect(effect)
        return effect

    def _stop_running_fade(self) -> None:
        if self._fade_timer is None:
            return
        with contextlib.suppress(RuntimeError):
            self._fade_timer.stop()
            self._fade_timer.animation.stop()
        self._fade_timer = None

    def _get_or_create_fade_effect(self) -> widgets.QGraphicsOpacityEffect:
        effect = self._widget.graphicsEffect()
        if isinstance(effect, widgets.QGraphicsOpacityEffect):
            return effect
        effect = widgets.GraphicsOpacityEffect(self._widget)
        effect.setOpacity(1.0)
        self._widget.setGraphicsEffect(effect)
        self._owns_fade_effect = True
        return effect

    def fade_in(
        self,
        duration: int = 1000,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        delay: int = 0,
    ) -> AnimationTimer:
        """Trigger a fade-in animation."""
        self._stop_running_fade()
        target = self._fade_target_opacity or 1.0
        self._fade_target_opacity = None
        if self._widget.isWindow():
            timer = self["windowOpacity"].animate(
                0.0,
                target,
                easing=easing,
                duration=duration,
                delay=delay,
            )
            self._fade_timer = timer
            return timer
        effect = self._get_or_create_fade_effect()
        if not delay:
            effect.setOpacity(0.0)
        anim = core.PropertyAnimation(parent=self._widget)
        anim.apply_to(effect.opacity)
        anim.set_start_value(0.0)
        anim.set_end_value(target)
        anim.set_easing(easing)
        anim.set_duration(duration)
        timer = self.run(anim, delay=delay)
        self._fade_timer = timer

        def _cleanup_effect() -> None:
            if self._fade_timer is timer:
                self._fade_timer = None
                if self._owns_fade_effect and target == 1.0:
                    self._owns_fade_effect = False
                    if (w := self._widget_ref()) is not None:
                        with contextlib.suppress(RuntimeError):
                            w.setGraphicsEffect(None)  # ty: ignore[invalid-argument-type]

        anim.finished.connect(_cleanup_effect)
        return timer

    def fade_out(
        self,
        duration: int = 1000,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        delay: int = 0,
    ) -> AnimationTimer:
        """Trigger a fade-out animation."""
        was_fading = self._fade_timer is not None
        self._stop_running_fade()
        if self._widget.isWindow():
            current = self._widget.windowOpacity()
            if not was_fading and current > 0.0:
                self._fade_target_opacity = current
            timer = self["windowOpacity"].animate(
                current,
                0.0,
                easing=easing,
                duration=duration,
                delay=delay,
            )
            self._fade_timer = timer
            return timer
        effect = self._get_or_create_fade_effect()
        current = effect.opacity()
        if not was_fading and current > 0.0:
            self._fade_target_opacity = current
        anim = core.PropertyAnimation(parent=self._widget)
        anim.apply_to(effect.opacity)
        anim.set_start_value(current)
        anim.set_end_value(0.0)
        anim.set_easing(easing)
        anim.set_duration(duration)
        timer = self.run(anim, delay=delay)
        self._fade_timer = timer
        return timer

    def zoom(
        self,
        duration: int = 1000,
        start: float = 1.0,
        end: float = 1.0,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        anchor: animations.zoomanimation.AnchorStr = "center",
        delay: int = 0,
    ) -> animations.ZoomAnimation:
        """Trigger a zoom animation with given anchor."""
        from prettyqt import animations

        anim = animations.ZoomAnimation(parent=self._widget, anchor=anchor)
        anim.set_easing(easing)
        anim.set_start_value(start)
        anim.set_end_value(end)
        anim.set_duration(duration)
        self.run(anim, delay)
        return anim

    def slide(
        self,
        duration: int = 1000,
        start=None,
        end=None,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        delay: int = 0,
        reverse: bool = False,
        single_shot: bool = True,
    ) -> AnimationTimer:
        anim = core.PropertyAnimation(parent=self._widget)
        anim.set_easing(easing)
        pos = self._widget.geometry().topLeft()
        start_offset = core.Point(0, 0) if start is None else datatypes.to_point(start)
        end_offset = core.Point(0, 0) if end is None else datatypes.to_point(end)
        anim.set_start_value(pos + start_offset)
        anim.set_end_value(pos + end_offset)
        anim.setDuration(duration)
        anim.apply_to(self._widget.pos)
        if reverse:
            anim.append_reversed()
        return self.run(anim, delay, single_shot=single_shot)

    def bounce(
        self,
        end: datatypes.PointType,
        easing: core.easingcurve.TypeStr = "in_out_sine",
        duration: int = 1000,
        delay: int = 0,
    ) -> AnimationTimer:
        """Trigger a move animation to given offset and return to original position."""
        return self["pos"].transition_to(
            end,
            easing=easing,
            duration=duration,
            delay=delay,
            reverse=True,
        )

    def run(
        self,
        animation: core.QPropertyAnimation | core.AnimationGroupMixin,
        delay: int | str = 0,
        single_shot: bool = True,
    ) -> AnimationTimer:
        """Run an animation with given delay.

        Arguments:
            animation: Animation to run
            delay: delay after which animation should start
            single_shot: whethere the animation should trigger once or repeat

        Returns:
            AnimationTimer, a core.Timer subclass with the PropertyAnimation attached.
        """
        target = animation.targetObject()
        if isinstance(target, widgets.QWidget) and not target.isVisible():
            logger.info("Attention. Starting animation for invisible widget.")
        msg = "starting %s with delay %s, single_shot %s"
        logger.debug(msg, animation, delay, single_shot)
        timer = AnimationTimer(
            parent=self._widget,
            single_shot=single_shot,
            interval=helpers.parse_time(delay) if isinstance(delay, str) else delay,
            animation=animation,
        )
        timer.start()
        return timer

    def highlight_widget(self, widget: widgets.QWidget):
        from prettyqt.custom_widgets.overlayborder import FocusWidget

        overlay = FocusWidget(self._widget, widget)
        overlay.show()
        return overlay


if __name__ == "__main__":
    app = widgets.app()
    with app.debug_mode():
        w1 = widgets.RadioButton("test")
        w2 = widgets.RadioButton("test")
        w3 = widgets.Splitter("horizontal")
        w4 = widgets.RadioButton("test")
        w5 = widgets.PlainTextEdit("test")
        widget = widgets.Widget()
        container = widget.set_layout("horizontal")
        container.add(w1)
        container.add(w2)
        w3.add(w4)
        w3.add(w5)
        container.add(w3)
        widget.show()
        # container[:].fx["size"].transition_from(
        #     (100, 100), duration=3000, reverse=True, single_shot=False
        # )
        # timer = container[::2].fx.slide(
        #     start=(-100, 0), duration=3000, reverse=True, single_shot=False
        # )
        container[:].fx["pos"].animate_on_event(
            "hover_enter", end=(0, -100), duration=1000, start=None
        )
        w5.fx.bounce((0, -100), duration=2000, delay=5000)
        # print(timer)
        # app.sleep(1)  #
        # timer[0].animation.toggle_direction()
        app.exec()
