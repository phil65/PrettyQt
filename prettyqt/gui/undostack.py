import contextlib
import logging
from typing import TYPE_CHECKING

from prettyqt import core, gui


if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


if TYPE_CHECKING:
    from prettyqt.qt import QtGui

    _UndoStackBase = QtGui.QUndoStack
else:
    _UndoStackBase = object


logger = logging.getLogger(__name__)


class _CallbackCommand(gui.UndoCommand):
    """Undo command calling the given callables.

    An exception escaping redo() / undo() would abort the app on PyQt6 (they are
    called from C++). A failing callback gets logged and makes the command
    obsolete, so the stack drops it: a failing redo while pushing does not
    add it, a failing undo / redo later removes it from the stack.
    """

    def __init__(self, title: str, redo: Callable, undo: Callable):
        super().__init__(title)
        self._redo = redo
        self._undo = undo

    def _call(self, fn: Callable, action: str):
        try:
            fn()
        except Exception:
            logger.exception("%s of undo command %r failed", action, self.text())
            self.setObsolete(True)

    def redo(self):
        self._call(self._redo, "Redo")

    def undo(self):
        self._call(self._undo, "Undo")


class UndoStackMixin(core.ObjectMixin, _UndoStackBase):
    def __len__(self) -> int:
        return self.count()

    def __getitem__(self, index: int) -> gui.QUndoCommand:
        """Return the command at given index (negative: counted from the end)."""
        count = self.count()
        if not -count <= index < count:
            raise IndexError(index)
        cmd = self.command(index + count if index < 0 else index)
        if cmd is None:
            raise IndexError(index)
        return cmd

    def __iter__(self) -> Iterator[gui.QUndoCommand]:
        return (self[i] for i in range(self.count()))

    @contextlib.contextmanager
    def create_macro(self, text: str):
        self.beginMacro(text)
        try:
            yield None
        finally:
            self.endMacro()

    def add_command(self, title: str, redo: Callable, undo: Callable) -> gui.UndoCommand:
        """Push a command which calls given callables (redo gets called right away).

        An exception raised by a callable gets logged and the command dropped
        from the stack (it is deleted then; don't use the returned command).
        """
        cmd = _CallbackCommand(title, redo, undo)
        self.push(cmd)
        return cmd


class UndoStack(UndoStackMixin, gui.QUndoStack):
    pass
