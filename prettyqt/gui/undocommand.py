from prettyqt.qt import QtGui


class UndoCommand(QtGui.QUndoCommand):
    def __len__(self) -> int:
        return self.childCount()

    def __getitem__(self, index: int) -> QtGui.QUndoCommand:
        """Return the child command at given index (negative: counted from the end)."""
        count = self.childCount()
        if not -count <= index < count:
            raise IndexError(index)
        return self.child(index + count if index < 0 else index)

    # def __setstate__(self, state):
    #     for c in state["children"]:
    #         c.setParent(self)

    # def __reduce__(self):
    #     return type(self), (), self.__getstate__()
