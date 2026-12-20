"""`DTypeDelegate`: pick a dtype from a combo box.

Meant for the Type column of a `PandasColumnListModel`.
"""

from typing import TYPE_CHECKING

from prettyqt import constants, widgets
from prettyqt.dataframes.utils import icons


if TYPE_CHECKING:
    from collections.abc import Sequence

    from prettyqt.dataframes.utils.qttypes import IndexLike


# Default choices: common pandas dtypes, incl. pyarrow-backed ones.
PANDAS_DTYPES: tuple[str, ...] = (
    "int64",
    "Int64",
    "float64",
    "Float64",
    "bool",
    "boolean",
    "str",
    "category",
    "datetime64[ns]",
    "timedelta64[ns]",
    "object",
    "int64[pyarrow]",
    "double[pyarrow]",
    "bool[pyarrow]",
    "string[pyarrow]",
    "timestamp[us][pyarrow]",
)


class DTypeDelegate(widgets.StyledItemDelegate):
    """Edits a dtype with an editable combo box (each entry with its dtype icon).

    The chosen text is written back with `setData(index, text, role)`; the model
    converts the column (`PandasColumnListModel` does `astype`). A failed conversion
    leaves the column unchanged.
    """

    ID = "dtype"

    def __init__(
        self,
        dtypes: Sequence[str] = PANDAS_DTYPES,
        role: int = constants.EDIT_ROLE,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.dtypes = list(dtypes)
        self.role = role

    def createEditor(self, parent, option, index: IndexLike):
        combo = widgets.ComboBox(parent)
        combo.set_editable(True)
        for dtype in self.dtypes:
            try:
                icon = icons.icon_for_dtype(dtype)
            except TypeError, ValueError:
                icon = None
            combo.add(dtype, icon=icon)
        combo.activated.connect(lambda _: self.commitData.emit(combo))
        return combo

    def setEditorData(self, editor, index: IndexLike):
        editor.setCurrentText(str(index.data(constants.DISPLAY_ROLE)))

    def setModelData(self, editor, model, index: IndexLike):
        text = editor.currentText().strip()
        if text and text != index.data(constants.DISPLAY_ROLE):
            model.setData(index, text, self.role)
