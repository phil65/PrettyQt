import logging
from typing import TYPE_CHECKING, ClassVar

from attr import _make
import attrs

from prettyqt import constants, gui, itemmodels
from prettyqt.utils import datatypes


if TYPE_CHECKING:
    from prettyqt import core


logger = logging.getLogger(__name__)


class AttrsFieldsModel(itemmodels.BaseFieldsModel):
    """Table model to display the fields and their metadata of an dataclass.

    More information about attrs can be found [here](https://www.attrs.org/).

    Frozen dataclasses are read-only, otherwise the data can be modified.
    """

    SUPPORTS = datatypes.IsAttrs
    HEADER: ClassVar = [
        "Value",
        "Type",
        "Default",
        "Metadata",
        "In __init__",
        "In __repr__",
        "Eq",
        "Hash",
        "Keyword only",
        "Inherited",
        "Validator",
    ]

    def __init__(self, instance: datatypes.IsAttrs, **kwargs):
        super().__init__(instance, **kwargs)

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, datatypes.IsAttrs)

    def get_fields(self, instance: datatypes.IsAttrs):
        fields = attrs.fields(type(instance))
        return {field.name: field for field in fields}

    def data(  # noqa: PLR0911
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        field_name = self._field_names[index.row()]
        field = self._fields[field_name]
        value = getattr(self._instance, field_name)
        match role, index.column():
            case _, 0:
                return self._get_value_data(value, role)
            case constants.DISPLAY_ROLE, 1:
                return self._to_display(field.type)
            case constants.FONT_ROLE, 1:
                font = gui.QFont()
                font.setItalic(True)
                return font
            case constants.DISPLAY_ROLE, 2:
                # default factories show empty, like in the dataclass / pydantic models
                # (the class from _make: attrs.Factory is typed as a function)
                if isinstance(field.default, _make.Factory):
                    return ""
                return self._to_display(field.default)
            case constants.DISPLAY_ROLE, 3:
                return str(dict(field.metadata)) if field.metadata else ""
            case constants.EDIT_ROLE, 3:
                return field.metadata
            case constants.CHECKSTATE_ROLE, 4:
                return self.to_checkstate(field.init)
            case constants.CHECKSTATE_ROLE, 5:
                return self.to_checkstate(bool(field.repr))
            case constants.CHECKSTATE_ROLE, 6:
                return self.to_checkstate(field.eq)
            case constants.CHECKSTATE_ROLE, 7:
                return self.to_checkstate(bool(field.hash))
            case constants.CHECKSTATE_ROLE, 8:
                return self.to_checkstate(field.kw_only)
            case constants.CHECKSTATE_ROLE, 9:
                return self.to_checkstate(field.inherited)
            case constants.CHECKSTATE_ROLE, 10:
                return self.to_checkstate(field.validator is not None)
            case constants.USER_ROLE, _:
                return value
        return None

    def _is_writable(self, field_name: str) -> bool:
        # fields with on_setattr=attrs.setters.frozen can't be set either.
        frozen_field = self._fields[field_name].on_setattr is attrs.setters.frozen
        return not (_make._has_frozen_base_class(type(self._instance)) or frozen_field)

    def flags(self, index: core.ModelIndex) -> constants.ItemFlag:
        # the metadata checkboxes are read-only, show them disabled.
        if index.column() > 3:  # noqa: PLR2004
            return super().flags(index) & ~constants.IS_ENABLED
        return super().flags(index)


if __name__ == "__main__":
    from prettyqt import widgets

    @attrs.define
    class SelectionSetting:
        name: str
        label: str
        description: str
        requires_restart: bool = False
        options: list[str] | None = None
        minimum: float = 0.0
        maximum: float = 0.0
        pattern: str = ""

    app_style = SelectionSetting(
        name="app_style",
        label="App style",
        description="Some longer text",
        options=[],
        requires_restart=True,
    )
    app = widgets.app()
    view = widgets.TableView()
    view.set_icon("mdi.folder")
    with app.debug_mode():
        # attrs classes don't declare __attrs_attrs__ statically
        model = AttrsFieldsModel(app_style)  # ty: ignore[invalid-argument-type]
        print(attrs.fields(type(app_style)))
        model.dataChanged.connect(view.repaint)
        view.set_model(model)
        view.set_selection_behavior("rows")
        view.setEditTriggers(view.EditTrigger.AllEditTriggers)
        view.set_delegate("editor", column=0)
        view.show()
        view.resize(500, 300)
        app.exec()
