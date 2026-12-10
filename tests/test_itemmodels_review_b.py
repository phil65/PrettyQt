"""Model/view contract checks for the dataclass / attrs / pydantic table models."""

import dataclasses
import enum

import pytest

from prettyqt import constants, itemmodels


attrs = pytest.importorskip("attrs")
pydantic = pytest.importorskip("pydantic")

from prettyqt.itemmodels.attrsfieldsmodel import AttrsFieldsModel  # noqa: E402
from prettyqt.itemmodels.attrsmodel import AttrsModel  # noqa: E402
from prettyqt.itemmodels.pydanticfieldsmodel import PydanticFieldsModel  # noqa: E402
from prettyqt.itemmodels.pydanticmodel import PydanticModel  # noqa: E402


class Color(enum.Enum):
    RED = 1
    BLUE = 2


FIELDS = ["i", "f", "s", "b", "c", "lst", "d"]


@dataclasses.dataclass
class DcItem:
    i: int = 1
    f: float = 1.5
    s: str = "x"
    b: bool = False
    c: Color = Color.RED
    lst: list = dataclasses.field(default_factory=lambda: [1, 2])
    d: dict = dataclasses.field(default_factory=lambda: {"k": 1})


@attrs.define
class AttrsItem:
    i: int = 1
    f: float = 1.5
    s: str = "x"
    b: bool = False
    c: Color = Color.RED
    lst: list = attrs.field(factory=lambda: [1, 2])
    d: dict = attrs.field(factory=lambda: {"k": 1})


class PydItem(pydantic.BaseModel):
    i: int = 1
    f: float = 1.5
    s: str = "x"
    b: bool = False
    c: Color = Color.RED
    lst: list = pydantic.Field(default_factory=lambda: [1, 2])
    d: dict = pydantic.Field(default_factory=lambda: {"k": 1})


ITEM_CLASSES = {"dataclass": DcItem, "attrs": AttrsItem, "pydantic": PydItem}
ROW_MODELS = {
    "dataclass": itemmodels.DataClassModel,
    "attrs": AttrsModel,
    "pydantic": PydanticModel,
}
FIELDS_MODELS = {
    "dataclass": itemmodels.DataClassFieldsModel,
    "attrs": AttrsFieldsModel,
    "pydantic": PydanticFieldsModel,
}


def make(kind: str, flavour: str):
    """Return (model, instance, index_for_field_name)."""
    instance = ITEM_CLASSES[flavour]()
    if kind == "rows":
        model = ROW_MODELS[flavour]([instance])
        return model, instance, lambda name: model.index(0, FIELDS.index(name))
    model = FIELDS_MODELS[flavour](instance)
    return model, instance, lambda name: model.index(FIELDS.index(name), 0)


KINDS = [(kind, flavour) for kind in ("rows", "fields") for flavour in ITEM_CLASSES]
IDS = [f"{kind}-{flavour}" for kind, flavour in KINDS]


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_checkstate_only_sets_bool_fields(qapp, kind, flavour):
    model, instance, idx = make(kind, flavour)
    checked = constants.CheckState.Checked
    assert not model.setData(idx("i"), checked, constants.CHECKSTATE_ROLE)
    assert instance.i == 1
    assert model.setData(idx("b"), checked, constants.CHECKSTATE_ROLE)
    assert instance.b is True
