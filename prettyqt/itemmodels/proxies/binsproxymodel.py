import itertools
import logging
import math
import numbers
from typing import TYPE_CHECKING, Any

from prettyqt import constants, core
from prettyqt.itemmodels.proxies.sourcecolumnmixin import SourceColumnMixin


if TYPE_CHECKING:
    from collections.abc import Sequence


logger = logging.getLogger(__name__)


def _check_bins(bins: Sequence[float | int]) -> list[float | int]:
    """Return the bin edges as a list, raise ValueError for invalid edges.

    Edges must be at least two real numbers (no NaN), strictly increasing.
    """
    edges = list(bins)
    if len(edges) < 2:  # noqa: PLR2004
        msg = f"At least two bin edges are needed, got {edges!r}"
        raise ValueError(msg)
    for edge in edges:
        if not isinstance(edge, numbers.Real) or math.isnan(edge):
            msg = f"Bin edges must be real numbers (no NaN), got {edge!r}"
            raise ValueError(msg)
    if any(left >= right for left, right in itertools.pairwise(edges)):
        msg = f"Bin edges must be strictly increasing, got {edges!r}"
        raise ValueError(msg)
    return edges


def _check_labels(labels: Sequence[str] | None, bins: Sequence[float | int]):
    if labels is not None and len(labels) != len(bins) - 1:
        msg = "Number of labels must be equal to number of bins - 1"
        raise ValueError(msg)


class BinsProxyModel(SourceColumnMixin, core.IdentityProxyModel):
    """Proxy model to convert continuous data into categorical bins.

    The display role of the binned column shows the bin label, the edit role the bin
    number (None outside of the bins). Values which are no numbers are shown as they
    are. The binned column is read-only. It follows source column inserts, removes and
    moves; if it gets removed, no column gets binned anymore (column -1).

    === "Without proxy"

        ```py
        app = widgets.app()
        data = {
            "Name": ["John", "Alice", "Bob", "Carol", "Dave"],
            "Age": [22, 35, 44, 58, 65],
            "Income": [30000, 45000, 55000, 65000, 70000],
        }
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.show()
        ```

    === "With proxy"

        ```py
        app = widgets.app()
        data = {
            "Name": ["John", "Alice", "Bob", "Carol", "Dave"],
            "Age": [22, 35, 44, 58, 65],
            "Income": [30000, 45000, 55000, 65000, 70000],
        }
        model = gui.StandardItemModel.from_dict(data)
        table = widgets.TableView()
        table.set_model(model)
        table.proxifier.bins(
            column=1,  # Age column
            bins=[0, 30, 50, 70],  # Bin edges
            labels=["Young", "Middle", "Senior"]  # Labels for bins
        )
        table.show()
        ```
    """

    ID = "bins"
    ICON = "mdi6.chart-histogram"

    def __init__(
        self,
        column: int,
        bins: Sequence[float | int],
        labels: Sequence[str] | None = None,
        right: bool = True,
        **kwargs: Any,
    ):
        """Initialize BinsProxyModel.

        Args:
            column: Column index to bin
            bins: Bin edges (including leftmost and rightmost), at least two,
                  strictly increasing
            labels: Labels for bins (length should be len(bins)-1)
            right: Whether bins includes the rightmost edge
            kwargs: Additional keyword arguments
        """
        edges = _check_bins(bins)
        _check_labels(labels, edges)
        self._column = column
        self._bins = edges
        self._labels = list(labels) if labels is not None else None
        self._right = right
        super().__init__(**kwargs)

    def _get_bin(self, value: float | None) -> int | None:
        """Get bin index for value. None if value is outside of the bins."""
        if value is None:
            return None
        for i, (left, right) in enumerate(itertools.pairwise(self._bins)):
            if (left < value <= right) if self._right else (left <= value < right):
                return i
        return None

    def _get_bin_label(self, bin_idx: int | None) -> str:
        """Get label for bin index."""
        if bin_idx is None:
            return ""
        if self._labels:
            return self._labels[bin_idx]
        # Create default label using bin edges (interval notation)
        left = self._bins[bin_idx]
        right = self._bins[bin_idx + 1]
        return f"({left}, {right}]" if self._right else f"[{left}, {right})"

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> Any:
        """Return data for given index and role."""
        if not index.isValid():
            return None
        if index.column() != self._column or role not in (
            constants.DISPLAY_ROLE,
            constants.EDIT_ROLE,
        ):
            return super().data(index, role)
        source_data = super().data(index, constants.EDIT_ROLE)
        try:
            value = float(source_data)
        except ValueError, TypeError, OverflowError:
            return super().data(index, role)
        bin_idx = self._get_bin(value)
        if role == constants.DISPLAY_ROLE:
            return self._get_bin_label(bin_idx)
        return bin_idx

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and index.column() == self._column:
            # the edit role holds the bin number: an editor would write it back
            return flags & ~constants.IS_EDITABLE
        return flags

    def setData(
        self,
        index: core.ModelIndex,
        value: Any,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if (
            index.isValid()
            and index.column() == self._column
            and role in (constants.DISPLAY_ROLE, constants.EDIT_ROLE)
        ):
            return False
        return super().setData(index, value, role)

    def get_column(self) -> int:
        """Get column to bin."""
        return self._column

    def set_column(self, column: int):
        """Set column to bin."""
        with self.reset_model():
            self._column = column

    def get_bins(self) -> list[float]:
        """Get bin edges."""
        return self._bins

    def set_bins(self, bins: Sequence[float]):
        """Set bin edges (at least two, strictly increasing)."""
        edges = _check_bins(bins)
        _check_labels(self._labels, edges)
        with self.reset_model():
            self._bins = edges

    def get_labels(self) -> list[str] | None:
        """Get bin labels."""
        return self._labels

    def set_labels(self, labels: Sequence[str] | None):
        """Set bin labels."""
        _check_labels(labels, self._bins)
        with self.reset_model():
            self._labels = list(labels) if labels is not None else None

    column = core.Property(
        int,
        get_column,
        set_column,
        doc="Column to bin",
    )
    bins = core.Property(
        list,
        get_bins,
        set_bins,
        doc="Bin edges",
    )
    labels = core.Property(
        list,
        get_labels,
        set_labels,
        doc="Bin labels",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    app = widgets.app(style="Windows")
    data = {
        "Name": ["John", "Alice", "Bob", "Carol", "Dave"],
        "Age": [22, 35, 44, 58, 65],
        "Income": [30000, 45000, 55000, 65000, 70000],
    }
    model = gui.StandardItemModel.from_dict(data)
    table = widgets.TableView()
    table.set_model(model)
    table.setWindowTitle("BinsProxyModel example")
    table.set_icon("mdi6.chart-histogram")
    table.show()
    table.resize(600, 200)
    table.h_header.resize_sections("stretch")

    # Convert Age into categories
    table.proxifier.bins(
        column=1,  # Age column
        bins=[0, 30, 50, 70],  # Bin edges
        labels=["Young", "Middle", "Senior"],  # Labels for bins
    )

    with app.debug_mode():
        app.exec()
