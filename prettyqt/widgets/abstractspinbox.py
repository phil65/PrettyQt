from typing import TYPE_CHECKING, Literal, cast

from prettyqt import constants, widgets
from prettyqt.qt import QtWidgets
from prettyqt.utils import bidict


if TYPE_CHECKING:
    from prettyqt.qt import QtGui


CorrectionModeStr = Literal["to_previous", "to_nearest"]

CORRECTION_MODES: bidict[CorrectionModeStr, QtWidgets.QSpinBox.CorrectionMode] = bidict(
    to_previous=QtWidgets.QSpinBox.CorrectionMode.CorrectToPreviousValue,
    to_nearest=QtWidgets.QSpinBox.CorrectionMode.CorrectToNearestValue,
)

SymbolStr = Literal["up_down", "plus_minus", "none"]

SYMBOLS: bidict[SymbolStr, QtWidgets.QSpinBox.ButtonSymbols] = bidict(
    up_down=QtWidgets.QSpinBox.ButtonSymbols.UpDownArrows,
    plus_minus=QtWidgets.QSpinBox.ButtonSymbols.PlusMinus,
    none=QtWidgets.QSpinBox.ButtonSymbols.NoButtons,
)

StepTypeStr = Literal["default", "adaptive"]

STEP_TYPES: bidict[StepTypeStr, QtWidgets.QSpinBox.StepType] = bidict(
    default=QtWidgets.QSpinBox.StepType.DefaultStepType,
    adaptive=QtWidgets.QSpinBox.StepType.AdaptiveDecimalStepType,
)

StepEnabledFlagStr = Literal["none", "up_enabled", "down_enabled"]

STEP_ENABLED_FLAG: bidict[StepEnabledFlagStr, QtWidgets.QSpinBox.StepEnabledFlag] = (
    bidict(
        none=QtWidgets.QSpinBox.StepEnabledFlag.StepNone,
        up_enabled=QtWidgets.QSpinBox.StepEnabledFlag.StepUpEnabled,
        down_enabled=QtWidgets.QSpinBox.StepEnabledFlag.StepDownEnabled,
    )
)


if TYPE_CHECKING:
    _AbstractSpinBoxBase = QtWidgets.QAbstractSpinBox
    # value / step type helpers are only meaningful for these subclasses
    _NumericSpinBox = QtWidgets.QSpinBox | QtWidgets.QDoubleSpinBox
else:
    _AbstractSpinBoxBase = object


class AbstractSpinBoxMixin(widgets.WidgetMixin, _AbstractSpinBoxBase):
    def __init__(self, *args, show_group_separator: bool = True, **kwargs):
        super().__init__(*args, show_group_separator=show_group_separator, **kwargs)
        old_edit = self.lineEdit()
        new_edit = widgets.LineEdit(parent=self)
        if old_edit is not None:
            new_edit.setReadOnly(old_edit.isReadOnly())
            new_edit.setAlignment(old_edit.alignment())
        self.setLineEdit(new_edit)

    def _get_map(self):
        maps = super()._get_map()
        maps |= {
            "alignment": constants.ALIGNMENTS,
            "buttonSymbols": SYMBOLS,
            "correctionMode": CORRECTION_MODES,
            "stepType": STEP_TYPES,
        }
        return maps

    def is_valid(self) -> bool:
        return self.hasAcceptableInput()

    def set_validator(
        self, validator: QtGui.QValidator | widgets.lineedit.ValidatorStr | None, **kwargs
    ) -> QtGui.QValidator | None:
        # prettyqt installs its own LineEdit
        line_edit = cast("widgets.LineEdit", self.lineEdit())
        return line_edit.set_validator(validator, **kwargs)

    def get_button_symbols(self) -> SymbolStr:
        """Return button symbol type.

        Returns:
            button symbol type
        """
        return SYMBOLS.inverse[self.buttonSymbols()]

    def set_button_symbols(self, mode: SymbolStr | QtWidgets.QSpinBox.ButtonSymbols):
        """Set button symbol type.

        Args:
            mode: button symbol type to use
        """
        self.setButtonSymbols(SYMBOLS.get_enum_value(mode))

    def set_correction_mode(
        self, mode: CorrectionModeStr | QtWidgets.QSpinBox.CorrectionMode
    ):
        """Set correction mode.

        Args:
            mode: correction mode to use
        """
        self.setCorrectionMode(CORRECTION_MODES.get_enum_value(mode))

    def get_correction_mode(self) -> CorrectionModeStr:
        """Return correction mode.

        Returns:
            correction mode
        """
        return CORRECTION_MODES.inverse[self.correctionMode()]

    def set_step_type(
        self: _NumericSpinBox, mode: StepTypeStr | QtWidgets.QSpinBox.StepType
    ):
        """Set step type.

        Args:
            mode: step type to use
        """
        self.setStepType(STEP_TYPES.get_enum_value(mode))

    def get_step_type(self: _NumericSpinBox) -> StepTypeStr:
        """Return step type.

        Returns:
            step type
        """
        return STEP_TYPES.inverse[self.stepType()]

    def set_special_value(self, value: str):
        self.setSpecialValueText(value)

    def get_value(self: _NumericSpinBox) -> float:
        return self.value()

    def set_value(self: _NumericSpinBox, value: float):
        self.setValue(value)  # ty: ignore[invalid-argument-type]  # int for QSpinBox


class AbstractSpinBox(AbstractSpinBoxMixin, QtWidgets.QAbstractSpinBox):
    """Spinbox and a line edit to display values."""


if __name__ == "__main__":
    app = widgets.app()
    widget = AbstractSpinBox()
    widget.show()
    app.exec()
