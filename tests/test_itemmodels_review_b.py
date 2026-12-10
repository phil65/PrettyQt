"""Model/view contract checks for the dataclass / attrs / pydantic table models."""

import dataclasses
import enum

import pytest

from prettyqt import constants, itemmodels, widgets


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


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_default_delegate_does_not_corrupt_values(qapp, kind, flavour):
    """Qt's default delegate edits unknown types with a line edit (empty text)."""
    model, instance, idx = make(kind, flavour)
    view = widgets.TableView()
    view.setModel(model)
    delegate = view.itemDelegate()
    expected = {name: getattr(instance, name) for name in FIELDS}
    for name in ["i", "f", "s", "c", "lst", "d"]:
        index = idx(name)
        editor = delegate.createEditor(
            view.viewport(), widgets.QStyleOptionViewItem(), index
        )
        delegate.setEditorData(editor, index)
        delegate.setModelData(editor, model, index)
    assert {name: getattr(instance, name) for name in FIELDS} == expected


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_edited_str_is_converted_or_rejected(qapp, kind, flavour):
    model, instance, idx = make(kind, flavour)
    assert model.setData(idx("i"), "5")
    assert instance.i == 5  # noqa: PLR2004
    assert type(instance.i) is int
    assert not model.setData(idx("i"), "abc")
    assert instance.i == 5  # noqa: PLR2004
    assert model.setData(idx("f"), "2.5")
    assert instance.f == 2.5  # noqa: PLR2004
    assert not model.setData(idx("f"), "")
    assert model.setData(idx("c"), "BLUE")
    assert instance.c is Color.BLUE
    assert model.setData(idx("c"), "Color.RED")
    assert instance.c is Color.RED
    assert not model.setData(idx("c"), "GREEN")
    assert instance.c is Color.RED
    assert not model.setData(idx("lst"), "[3]")
    assert instance.lst == [1, 2]
    assert not model.setData(idx("b"), "yes")
    assert instance.b is False
    # values of the right type still go through unchanged
    assert model.setData(idx("lst"), [3])
    assert instance.lst == [3]
    assert model.setData(idx("c"), Color.BLUE)
    assert instance.c is Color.BLUE
    assert model.setData(idx("s"), "new")
    assert instance.s == "new"


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_data_changed_only_on_success(qapp, qtbot, kind, flavour):
    model, _instance, idx = make(kind, flavour)
    with qtbot.wait_signal(model.dataChanged, timeout=100):
        assert model.setData(idx("i"), 3)
    with qtbot.assert_not_emitted(model.dataChanged):
        assert not model.setData(idx("i"), "abc")


@pytest.mark.parametrize("kind", ["rows", "fields"])
def test_attrs_frozen_field_is_read_only(qapp, kind):
    @attrs.define
    class Item:
        a: int = attrs.field(default=1, on_setattr=attrs.setters.frozen)
        b: int = 2

    item = Item()
    if kind == "rows":
        model = AttrsModel([item])
        a, b = model.index(0, 0), model.index(0, 1)
    else:
        model = AttrsFieldsModel(item)
        a, b = model.index(0, 0), model.index(1, 0)
    assert not model.flags(a) & constants.IS_EDITABLE
    assert not model.setData(a, 5)
    assert model.flags(b) & constants.IS_EDITABLE


def test_header_tooltips_from_field_docs(qapp):
    @dataclasses.dataclass
    class Dc:
        a: int = dataclasses.field(default=1, doc="the a")
        b: int = 2

    class Pyd(pydantic.BaseModel):
        a: int = pydantic.Field(1, description="the a")
        b: int = 2

    tooltip = constants.TOOLTIP_ROLE
    for model in (itemmodels.DataClassModel([Dc()]), PydanticModel([Pyd()])):
        assert model.headerData(0, constants.HORIZONTAL, tooltip) == "the a"
        assert model.headerData(1, constants.HORIZONTAL, tooltip) is None
    for model in (itemmodels.DataClassFieldsModel(Dc()), PydanticFieldsModel(Pyd())):
        assert model.headerData(0, constants.VERTICAL, tooltip) == "the a"
        assert model.headerData(1, constants.VERTICAL, tooltip) is None
