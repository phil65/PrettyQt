from typing import TYPE_CHECKING

from prettyqt import gui, iconprovider, widgets


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


class UndoView(widgets.ListViewMixin, widgets.QUndoView):
    """Displays the contents of a QUndoStack."""

    def __getitem__(self, index: int) -> gui.QUndoCommand:
        """Return the command at index of the shown stack (negative: from the end)."""
        # no stack, or a group without active one: nothing to index
        count = 0 if (stack := self.stack()) is None else stack.count()
        if not -count <= index < count:
            raise IndexError(index)
        cmd = stack.command(index + count if index < 0 else index)
        if cmd is None:
            raise IndexError(index)
        return cmd

    def set_clean_icon(self, icon: datatypes.IconType):
        """Set the icon for the clean button.

        Args:
            icon: icon to use
        """
        icon = iconprovider.get_icon(icon)
        self.setCleanIcon(icon)

    def set_value(self, value: gui.QUndoGroup | gui.QUndoStack):
        if isinstance(value, gui.QUndoGroup):
            self.setGroup(value)
        else:
            self.setStack(value)


if __name__ == "__main__":
    app = widgets.app()
    view = UndoView()
    stack = gui.UndoStack()
    stack.add_command("test", redo=lambda: print("redo"), undo=lambda: print("undo"))
    view.setStack(stack)
    view.show()
    app.exec()
