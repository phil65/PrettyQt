import logging
from typing import TYPE_CHECKING, ClassVar

import pydantic
import pydantic.fields

from prettyqt import constants, gui, itemmodels


if TYPE_CHECKING:
    from prettyqt import core


logger = logging.getLogger(__name__)


class PydanticFieldsModel(itemmodels.BaseFieldsModel):
    """Table model to display the fields and their metadata of a pydantic model.

    More information about pydantic can be found [here][https://www.pydantic.dev/].

    Frozen BaseModels / frozen fields read-only. Computed fields (`@computed_field`)
    are shown as read-only rows after the regular fields (type column: their return
    type, "Frozen" checked as they can't be set, also if they have a setter).

    !!! note
        This ItemModel only supports Pydantic v2 BaseModels.
    """

    SUPPORTS = pydantic.BaseModel
    HEADER: ClassVar = [
        "Value",
        "Type",
        "Default",
        "Frozen",
        "Alias",
        "in repr",
    ]

    def __init__(self, instance: pydantic.BaseModel, **kwargs):
        super().__init__(instance, **kwargs)

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, pydantic.BaseModel)

    def get_fields(self, instance: pydantic.BaseModel):
        cls = type(instance)
        return cls.model_fields | cls.model_computed_fields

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
        computed = isinstance(field, pydantic.fields.ComputedFieldInfo)
        match role, index.column():
            case _, 0:
                return self._get_value_data(value, role)
            case constants.DISPLAY_ROLE, 1:
                return self._to_display(
                    field.return_type if computed else field.annotation
                )
            case constants.FONT_ROLE, 1:
                font = gui.QFont()
                font.setItalic(True)
                return font
            case constants.DISPLAY_ROLE, 2:
                return "" if computed else self._to_display(field.default)
            case constants.CHECKSTATE_ROLE, 3:
                return self.to_checkstate(computed or bool(field.frozen))
            case constants.DISPLAY_ROLE, 4:
                return field.alias or ""
            case constants.CHECKSTATE_ROLE, 5:
                return self.to_checkstate(field.repr)
            case constants.USER_ROLE, _:
                return value
        return None

    def _is_writable(self, field_name: str):
        field = self._fields[field_name]
        if isinstance(field, pydantic.fields.ComputedFieldInfo):
            return False
        return not (self._instance.model_config.get("frozen") or field.frozen)


if __name__ == "__main__":
    from prettyqt import widgets

    class BaseSetting(pydantic.BaseModel):
        name: str = pydantic.Field("test", frozen=True)
        label: str
        description: str
        requires_restart: bool = False
        options: list[str] | None = None
        minimum: float = 0.0
        maximum: float = 0.0
        pattern: str = ""

    class SelectionSetting(BaseSetting):
        options: list[str] | None = None
        minimum: float = 0.0
        maximum: float = 0.0
        pattern: str = ""
        requires_restart: bool = False

    app_style = BaseSetting(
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
        model = PydanticFieldsModel(app_style, parent=view)
        view.set_model(model)
        view.set_selection_behavior("rows")
        view.setEditTriggers(view.EditTrigger.AllEditTriggers)
        view.set_delegate("editor", column=0)
        view.show()
        view.resize(500, 300)
        app.exec()
