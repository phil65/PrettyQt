from prettyqt import core, widgets
from prettyqt.utils import datatypes


class PointEdit(widgets.Widget):
    """Simple Editor for QPoints."""

    value_changed = core.Signal(core.Point)

    def __init__(self, *args, object_name: str = "point_edit", **kwargs):
        super().__init__(*args, object_name=object_name, **kwargs)
        self.set_margin(0)
        self.spinbox_x = widgets.SpinBox(minimum=-999999, maximum=999999)
        self.spinbox_y = widgets.SpinBox(minimum=-999999, maximum=999999)
        layout = self.set_layout("horizontal", margin=0)
        layout.add(widgets.Label("x", alignment="center_right"))
        layout.add(self.spinbox_x)
        layout.add(widgets.Label("y", alignment="center_right"))
        layout.add(self.spinbox_y)
        self.spinbox_x.value_changed.connect(self._on_value_change)
        self.spinbox_y.value_changed.connect(self._on_value_change)

    def _on_value_change(self):
        self._value = self.get_value()
        self.value_changed.emit(self._value)

    def get_value(self) -> core.Point:
        return core.Point(
            self.spinbox_x.value(),
            self.spinbox_y.value(),
        )

    def set_value(self, value: datatypes.PointType):
        point = datatypes.to_point(value)
        self._value = point
        self.spinbox_x.set_value(point.x())
        self.spinbox_y.set_value(point.y())

    value = core.Property(
        core.Point,
        get_value,
        set_value,
        user=True,
        doc="Current value",
    )


if __name__ == "__main__":
    app = widgets.app()
    widget = PointEdit(window_title="Test")
    widget.value_changed.connect(print)
    widget.show()
    app.exec()
