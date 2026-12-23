from collections.abc import Sequence
import logging
from typing import Any, cast

from attr import _make
import attrs

from prettyqt import itemmodels
from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)


class AttrsModel(itemmodels.BaseDataclassModel):
    """Table model to display a list of [attrs](https://www.attrs.org/) dataclasses."""

    SUPPORTS = Sequence[datatypes.IsAttrs]

    def __init__(self, items: Sequence[datatypes.IsAttrs], **kwargs):
        super().__init__(items, **kwargs)

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case (datatypes.IsAttrs(), *_):
                return True
            case _:
                return False

    def get_fields(self):
        fields = attrs.fields(cast("Any", self.Class))
        return {field.name: field for field in fields}

    def _is_frozen(self) -> bool:
        return _make._has_frozen_base_class(self.Class)

    def _is_writable(self, instance, field_name: str, value) -> bool:
        # fields with on_setattr=attrs.setters.frozen can't be set either.
        frozen_field = self._fields[field_name].on_setattr is attrs.setters.frozen
        return not (self._is_frozen() or frozen_field)


if __name__ == "__main__":
    from prettyqt import widgets

    @attrs.define(frozen=True)
    class BaseSetting:
        name: str
        label: str
        description: str
        requires_restart: bool = False

    @attrs.define(frozen=True)
    class SelectionSetting(BaseSetting):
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
    items = [BaseSetting(name="test", label="some label", description="jhaj"), app_style]
    klasses = [type(i) for i in items]
    view = widgets.TableView()
    view.set_icon("mdi.folder")
    # attrs classes don't declare __attrs_attrs__ statically
    model = AttrsModel(items, parent=view)  # ty: ignore[invalid-argument-type]
    view.set_model(model)
    view.setEditTriggers(view.EditTrigger.AllEditTriggers)
    view.set_delegate("editor")
    view.resize(1000, 1000)
    with app.debug_mode():
        view.show()
        app.exec()
