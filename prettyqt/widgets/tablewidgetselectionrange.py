from prettyqt.qt import QtWidgets
from prettyqt.utils import get_repr


class TableWidgetSelectionRange(QtWidgets.QTableWidgetSelectionRange):
    def __repr__(self):
        return get_repr(
            self, self.topRow(), self.leftColumn(), self.bottomRow(), self.rightColumn()
        )

    def __eq__(self, other: object):
        return (
            (
                self.topRow() == other.topRow()
                and self.bottomRow() == other.bottomRow()
                and self.leftColumn() == other.leftColumn()
                and self.rightColumn() == other.rightColumn()
            )
            if isinstance(other, QtWidgets.QTableWidgetSelectionRange)
            else False
        )

    def __or__(
        self, other: QtWidgets.QTableWidgetSelectionRange
    ) -> TableWidgetSelectionRange:
        return TableWidgetSelectionRange(
            min(self.topRow(), other.topRow()),
            min(self.leftColumn(), other.leftColumn()),
            max(self.bottomRow(), other.bottomRow()),
            max(self.rightColumn(), other.rightColumn()),
        )

    def __and__(
        self, other: QtWidgets.QTableWidgetSelectionRange
    ) -> TableWidgetSelectionRange:
        top = max(self.topRow(), other.topRow())
        left = max(self.leftColumn(), other.leftColumn())
        bottom = min(self.bottomRow(), other.bottomRow())
        right = min(self.rightColumn(), other.rightColumn())
        if top > bottom or left > right:  # no overlap: an empty range
            return TableWidgetSelectionRange()
        return TableWidgetSelectionRange(top, left, bottom, right)


if __name__ == "__main__":
    range_1 = TableWidgetSelectionRange(0, 0, 10, 10)
    range_2 = TableWidgetSelectionRange(5, 5, 15, 15)
    result = range_1 == range_2
