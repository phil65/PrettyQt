import weakref

from prettyqt import constants, core, widgets


def find_dock(widget: widgets.QWidget) -> widgets.QDockWidget | None:
    """Return the dock widget containing the widget (or the widget, if it is one)."""
    current: widgets.QWidget | None = widget
    while current is not None:
        if isinstance(current, widgets.QDockWidget):
            return current
        current = current.parentWidget()
    return None


def first_tab_focus_widget(widget: widgets.QWidget) -> widgets.QWidget | None:
    """Return the first widget in the tab order of widget (or itself) that takes Tab.

    Only enabled widgets which are not hidden inside widget count.
    """
    current = widget
    while True:
        if (
            current.focusPolicy() & constants.FocusPolicy.TabFocus
            and current.isEnabled()
            and (current is widget or widget.isAncestorOf(current))
            and (current is widget or current.isVisibleTo(widget))
        ):
            return current
        current = current.nextInFocusChain()
        if current is widget or current is None:
            return None


def activate_dock(
    dock_or_child: widgets.QWidget, *, focus: bool | widgets.QWidget = True
) -> bool:
    """Bring a dock widget to the user's attention and focus a widget in it.

    Works with any QDockWidget (not only prettyqt's DockWidget). Shows the dock if
    it is closed, raises it (which selects its tab if it is tabified) and activates
    its window if it floats. Then, on the next turn of the event loop (after the
    dock is laid out), it focuses a widget.

    Args:
        dock_or_child: the dock widget or any widget inside it
        focus: the widget to focus, True for the first widget of the dock which
               takes Tab focus, False to leave the focus alone

    Returns:
        False if dock_or_child is not inside a dock widget, else True.
    """
    dock = find_dock(dock_or_child)
    if dock is None:
        return False
    if dock.isHidden():
        dock.show()
    dock.raise_()
    if dock.isFloating():
        dock.activateWindow()
    if focus is False:
        return True
    # a child of the dock: never fires after the dock is gone
    timer = core.QTimer(dock)
    timer.setSingleShot(True)
    timer.timeout.connect(timer.deleteLater)
    # Weak references only: the timer's connection holds the closure until the timer
    # is deleted. A strong one could make it the last reference to the dock, which
    # PySide would then delete inside the timer's destructor (deleting the timer
    # twice: segfault).
    dock_ref = weakref.ref(dock)
    focus_ref = weakref.ref(focus) if isinstance(focus, widgets.QWidget) else None

    def focus_widget():
        if (current_dock := dock_ref()) is None:
            return
        try:
            if focus_ref is not None:
                target = focus_ref()
            else:
                target = first_tab_focus_widget(current_dock.widget() or current_dock)
            if target is not None:
                target.setFocus(constants.FocusReason.OtherFocusReason)
        except RuntimeError:  # the target was deleted in the meantime
            pass

    timer.timeout.connect(focus_widget)
    timer.start(0)
    return True


class CustomTitleBar(widgets.Widget):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        layout = self.set_layout("horizontal", margin=0, spacing=0)
        layout.set_alignment("right")
        maximize_button = widgets.PushButton(clicked=parent.maximize)
        maximize_button.set_style_icon("titlebar_max_button", size=12)
        close_button = widgets.PushButton(clicked=parent.close)
        close_button.set_style_icon("titlebar_close_button", size=12)
        layout.add(widgets.Label(parent.windowTitle()))
        layout.add(maximize_button)
        layout.add(close_button)


class DockWidget(widgets.WidgetMixin, widgets.QDockWidget):
    """Widget that can be docked inside a QMainWindow ."""

    def __init__(self, *args, allowed_areas="all", **kwargs):
        super().__init__(*args, allowed_areas=allowed_areas, **kwargs)
        self._area: constants.DockWidgetAreasStr = "none"
        self.dockLocationChanged.connect(self._on_location_change)

    def _get_map(self):
        maps = super()._get_map()
        maps |= {"allowedAreas": constants.DOCK_WIDGET_AREAS}
        return maps

    def set_widget(self, widget: widgets.QWidget):
        self.setWidget(widget)

    def set_allowed_areas(self, area: constants.DockWidgetAreasStr):
        self.setAllowedAreas(constants.DOCK_WIDGET_AREAS[area])

    def _on_location_change(self, area: constants.DockWidgetArea):
        self._area = constants.DOCK_WIDGET_AREAS.inverse[area]

    def get_current_area(self) -> constants.DockWidgetAreasStr:
        return self._area

    def activate(self, *, focus: bool | widgets.QWidget = True) -> bool:
        """Show, raise and focus the dock (see `activate_dock`)."""
        return activate_dock(self, focus=focus)

    def setup_title_bar(self):
        title_bar = CustomTitleBar(parent=self)
        self.setTitleBarWidget(title_bar)

    def maximize(self):
        if not self.isFloating():
            self.setFloating(True)
        if not self.isMaximized():
            self.showMaximized()
        else:
            self.showMinimized()


if __name__ == "__main__":
    app = widgets.app()
    win = widgets.MainWindow()
    dock_widget = DockWidget(window_title="Test")
    dock_widget.setup_title_bar()
    win.add_dockwidget(dock_widget, "left")
    win.show()
    app.exec()
