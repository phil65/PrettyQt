import math
from typing import TYPE_CHECKING

from prettyqt import constants, core, widgets


if TYPE_CHECKING:
    from prettyqt import gui


class ProgressBarDelegate(widgets.StyledItemDelegate):
    """Delegate to show a value in form of a progress bar."""

    ID = "progress_bar"

    def __init__(
        self,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
        total: int = 100,
        **kwargs,
    ):
        self._role = role
        self._total = total
        super().__init__(**kwargs)

    def paint(
        self,
        painter: gui.QPainter,
        option: widgets.QStyleOptionViewItem,
        index: core.ModelIndex,
    ):
        progress = index.data(self._role)
        if progress is None:
            return
        try:
            value = float(progress)
        except TypeError, ValueError:
            super().paint(painter, option, index)
            return
        if not math.isfinite(value):
            super().paint(painter, option, index)
            return
        opt = widgets.StyleOptionProgressBar()
        opt.rect = option.rect
        opt.minimum = 0
        opt.maximum = self._total
        opt.progress = int(max(0, min(self._total, value)))
        pct = round(value * 100 / self._total) if self._total else 0
        opt.text = f"{pct}%"
        opt.textVisible = True
        opt.state |= widgets.Style.StateFlag.State_Horizontal
        widgets.Application.style().drawControl(
            widgets.Style.ControlElement.CE_ProgressBar, opt, painter
        )

    def set_total(self, total: int):
        self._total = total

    def get_total(self) -> int:
        return self._total

    def set_role(self, role: constants.ItemDataRole):
        self._role = role

    def get_role(self) -> constants.ItemDataRole:
        return self._role

    total = core.Property(
        int,
        get_total,
        set_total,
        doc="Total value for the progress bar",
    )
    role = core.Property(
        constants.ItemDataRole,
        get_role,
        set_role,
        doc="Role to use for the progress bar value",
    )


if __name__ == "__main__":
    """Run the application."""
    from prettyqt import widgets

    app = widgets.app()

    # Create and populate the tableWidget
    table_widget = widgets.TableWidget(1, 2)
    table_widget.set_delegate(ProgressBarDelegate(), column=1)
    table_widget.set_edit_triggers("all")
    table_widget.set_selection_behavior("rows")
    table_widget.setHorizontalHeaderLabels(["Title", "Progress"])
    item_1 = widgets.TableWidgetItem("Test1")
    item_2 = widgets.TableWidgetItem()
    item_2.setData(0, 50)
    table_widget[0, 0] = item_1
    table_widget[0, 1] = item_2
    table_widget.resizeColumnsToContents()
    table_widget.resize(500, 300)
    table_widget.show()

    app.exec()
