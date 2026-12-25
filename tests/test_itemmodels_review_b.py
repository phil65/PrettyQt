"""Model/view contract checks for the dataclass / attrs / pydantic table models."""

import dataclasses
import decimal
import enum
import logging
from typing import Any

import pytest

from prettyqt import constants, core, itemmodels, widgets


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


# --- set_items / sort on the row models ---


def make_rows(flavour: str, values: list):
    """Row model with one item per value of field "i" (s is the item's position)."""
    cls = ITEM_CLASSES[flavour]
    items = [cls(i=v, s=str(pos)) for pos, v in enumerate(values)]
    return ROW_MODELS[flavour](items), items


FLAVOURS = list(ITEM_CLASSES)


@pytest.mark.parametrize("flavour", FLAVOURS)
def test_model_keeps_its_own_list(qapp, flavour):
    model, items = make_rows(flavour, [3, 1, 2])
    model.sort(0)
    assert [item.i for item in items] == [3, 1, 2]  # caller's list untouched
    items.append(ITEM_CLASSES[flavour]())
    assert model.rowCount() == 3  # noqa: PLR2004


@pytest.mark.parametrize("flavour", FLAVOURS)
def test_set_items_resets_model(qapp, qtbot, qtmodeltester, flavour):
    model, _items = make_rows(flavour, [1, 2])
    new = [ITEM_CLASSES[flavour](i=v) for v in (5, 6, 7)]
    with (
        qtbot.wait_signal(model.modelAboutToBeReset, timeout=100),
        qtbot.wait_signal(model.modelReset, timeout=100),
    ):
        model.set_items(new)
    assert model.rowCount() == 3  # noqa: PLR2004
    assert model.index(2, 0).data(constants.EDIT_ROLE) == 7  # noqa: PLR2004
    new.clear()
    assert model.rowCount() == 3  # noqa: PLR2004
    qtmodeltester.check(model, force_py=True)


@pytest.mark.parametrize("flavour", FLAVOURS)
def test_set_items_from_and_to_empty(qapp, qtmodeltester, flavour):
    model = ROW_MODELS[flavour]([])
    assert model.columnCount() == 0
    assert model.Class is None
    model.set_items([ITEM_CLASSES[flavour]()])
    assert model.Class is ITEM_CLASSES[flavour]
    assert model.columnCount() == len(FIELDS)
    assert model.headerData(0, constants.HORIZONTAL) == "i"
    qtmodeltester.check(model, force_py=True)
    model.set_items([])
    assert model.Class is None
    assert (model.rowCount(), model.columnCount()) == (0, 0)
    qtmodeltester.check(model, force_py=True)


def test_set_items_recomputes_class_and_fields(qapp):
    @dataclasses.dataclass
    class Other:
        x: int = 0

    model = itemmodels.DataClassModel([DcItem()])
    model.set_items([Other(), Other()])
    assert model.Class is Other
    assert model.columnCount() == 1
    assert model.headerData(0, constants.HORIZONTAL) == "x"


@pytest.mark.parametrize("flavour", FLAVOURS)
def test_sort_by_field_value(qapp, qtbot, qtmodeltester, flavour):
    model, _items = make_rows(flavour, [3, 1, 2])
    with (
        qtbot.wait_signal(model.layoutAboutToBeChanged, timeout=100),
        qtbot.wait_signal(model.layoutChanged, timeout=100),
    ):
        model.sort(0)
    assert [model.index(r, 0).data(constants.EDIT_ROLE) for r in range(3)] == [1, 2, 3]
    model.sort(0, constants.DESCENDING)
    assert [model.index(r, 0).data(constants.EDIT_ROLE) for r in range(3)] == [3, 2, 1]
    qtmodeltester.check(model, force_py=True)


def test_sort_remaps_persistent_indexes(qapp):
    model, items = make_rows("dataclass", [3, 1, 2])
    persistent = [core.PersistentModelIndex(model.index(r, 1)) for r in range(3)]
    model.sort(0)
    for item, p_index in zip(items, persistent, strict=True):
        assert p_index.isValid()
        assert p_index.column() == 1
        assert model.items[p_index.row()] is item


def test_sort_none_last_and_mixed_types(qapp):
    @dataclasses.dataclass
    class Item:
        v: Any = None
        pos: int = 0

    values = [None, "b", 2, None, Color.BLUE, 1, "a", [1]]
    items = [Item(v, pos) for pos, v in enumerate(values)]
    model = itemmodels.DataClassModel(items)
    model.sort(0)  # must not raise
    sorted_values = [item.v for item in model.items]
    assert sorted_values[-2:] == [None, None]
    assert [item.pos for item in model.items][-2:] == [0, 3]  # stable
    model.sort(0, constants.DESCENDING)
    assert [item.v for item in model.items][-2:] == [None, None]
    assert [item.pos for item in model.items][-2:] == [0, 3]  # stable


@pytest.mark.parametrize("nan", [float("nan"), decimal.Decimal("nan"), "float32"])
def test_sort_nan_last(qapp, nan):
    if nan == "float32":
        nan = pytest.importorskip("numpy").float32("nan")
    values = [3.0, nan, 1.0, None, 2.0, nan, 0.5]
    model = itemmodels.DataClassModel([DcItem(f=value) for value in values])
    model.sort(FIELDS.index("f"))
    assert [item.f for item in model.items][:4] == [0.5, 1.0, 2.0, 3.0]
    model.sort(FIELDS.index("f"), constants.DESCENDING)
    assert [item.f for item in model.items][:4] == [3.0, 2.0, 1.0, 0.5]


def test_sort_is_stable(qapp):
    model, _items = make_rows("dataclass", [1, 0, 1, 0, 1])
    model.sort(0)
    assert [item.s for item in model.items] == ["1", "3", "0", "2", "4"]
    model.set_items(_items)
    model.sort(0, constants.DESCENDING)
    assert [item.s for item in model.items] == ["0", "2", "4", "1", "3"]


def test_sort_enum_values(qapp):
    items = [DcItem(c=Color.RED), DcItem(c=Color.BLUE), DcItem(c=Color.RED)]
    model = itemmodels.DataClassModel(items)
    model.sort(FIELDS.index("c"))
    assert [item.c for item in model.items] == [Color.BLUE, Color.RED, Color.RED]


def test_view_with_sorting_enabled(qapp):
    model, _items = make_rows("pydantic", [3, 1, 2])
    view = widgets.TableView()
    view.setModel(model)
    view.setSortingEnabled(True)
    view.sortByColumn(0, constants.DESCENDING)
    assert [model.index(r, 0).data(constants.EDIT_ROLE) for r in range(3)] == [3, 2, 1]
    view.sortByColumn(0, constants.ASCENDING)
    assert [model.index(r, 0).data(constants.EDIT_ROLE) for r in range(3)] == [1, 2, 3]


# --- plain display text ---

EXPECTED_DISPLAY = {
    "i": "1",
    "f": "1.5",
    "s": "x",
    "b": None,  # check box
    "c": "RED",
    "lst": "[1, 2]",
    "d": "{'k': 1}",
}


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_display_text_is_plain(qapp, kind, flavour):
    _model, instance, idx = make(kind, flavour)
    display = {name: idx(name).data(constants.DISPLAY_ROLE) for name in FIELDS}
    assert display == EXPECTED_DISPLAY
    # EditRole stays the typed value
    for name in FIELDS:
        assert idx(name).data(constants.EDIT_ROLE) == getattr(instance, name)
    assert idx("c").data(constants.EDIT_ROLE) is Color.RED
    assert idx("b").data(constants.CHECKSTATE_ROLE) == constants.CheckState.Unchecked


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_tooltip_shows_repr_of_non_plain_values(qapp, kind, flavour):
    _model, _instance, idx = make(kind, flavour)
    assert idx("c").data(constants.TOOLTIP_ROLE) == repr(Color.RED)
    assert idx("lst").data(constants.TOOLTIP_ROLE) == "[1, 2]"
    assert idx("i").data(constants.TOOLTIP_ROLE) is None
    assert idx("s").data(constants.TOOLTIP_ROLE) is None


def test_display_text_of_none_and_qt_enums(qapp):
    @dataclasses.dataclass
    class Item:
        opt: int | None = None
        policy: constants.FocusPolicy = constants.FocusPolicy.StrongFocus
        align: constants.AlignmentFlag = (
            constants.AlignmentFlag.AlignLeft | constants.AlignmentFlag.AlignTop
        )

    for model, idx in (
        (m := itemmodels.DataClassModel([Item()]), lambda c, m=m: m.index(0, c)),
        (n := itemmodels.DataClassFieldsModel(Item()), lambda r, n=n: n.index(r, 0)),
    ):
        assert idx(0).data() == ""
        assert idx(0).data(constants.TOOLTIP_ROLE) == "None"
        assert idx(1).data() == "StrongFocus"
        assert idx(2).data() == "AlignLeft|AlignTop"
        assert model.index(0, 0).data(constants.EDIT_ROLE) is None


@pytest.mark.parametrize("flavour", FLAVOURS)
def test_fields_model_default_column_display(qapp, flavour):
    model = FIELDS_MODELS[flavour](ITEM_CLASSES[flavour]())
    default = {name: model.index(row, 2).data() for row, name in enumerate(FIELDS)}
    assert default == {
        "i": "1",
        "f": "1.5",
        "s": "x",
        "b": "False",
        "c": "RED",
        "lst": "",  # default factory
        "d": "",
    }


# --- rejected edits log a warning without traceback ---


def assert_one_warning(caplog, *parts: str):
    records = [r for r in caplog.records if r.name.startswith("prettyqt.itemmodels")]
    assert len(records) == 1, records
    record = records[0]
    assert record.levelno == logging.WARNING
    assert record.exc_info is None
    message = record.getMessage()
    for part in parts:
        assert part in message, message


@pytest.mark.parametrize(("kind", "flavour"), KINDS, ids=IDS)
def test_conversion_error_logs_warning(qapp, caplog, kind, flavour):
    model, _instance, idx = make(kind, flavour)
    caplog.set_level(logging.DEBUG, logger="prettyqt.itemmodels")
    assert not model.setData(idx("i"), "abc")
    assert_one_warning(caplog, "'i'", "'abc'", "ValueError")


@pytest.mark.parametrize("kind", ["rows", "fields"])
@pytest.mark.parametrize("flavour", FLAVOURS)
def test_frozen_edit_logs_warning(qapp, caplog, kind, flavour):
    match flavour:
        case "dataclass":

            @dataclasses.dataclass(frozen=True)
            class Item:
                a: int = 1

        case "attrs":

            @attrs.define(frozen=True)
            class Item:
                a: int = 1

        case _:

            class Item(pydantic.BaseModel):
                model_config = pydantic.ConfigDict(frozen=True)
                a: int = 1

    item = Item()
    rows_model = ROW_MODELS[flavour]
    model = rows_model([item]) if kind == "rows" else FIELDS_MODELS[flavour](item)
    caplog.set_level(logging.DEBUG, logger="prettyqt.itemmodels")
    assert not model.setData(model.index(0, 0), 5)
    assert item.a == 1
    assert_one_warning(caplog, "'a'", "5", "read-only")


@pytest.mark.parametrize("kind", ["rows", "fields"])
def test_validation_error_logs_warning(qapp, caplog, kind):
    class Item(pydantic.BaseModel):
        model_config = pydantic.ConfigDict(validate_assignment=True)
        a: int = pydantic.Field(1, gt=0)

    item = Item()
    model = PydanticModel([item]) if kind == "rows" else PydanticFieldsModel(item)
    caplog.set_level(logging.DEBUG, logger="prettyqt.itemmodels")
    assert not model.setData(model.index(0, 0), -5)
    assert item.a == 1
    assert_one_warning(caplog, "'a'", "-5", "ValidationError")


# --- pydantic computed fields ---


class WithComputed(pydantic.BaseModel):
    a: int = 2

    @pydantic.computed_field(description="twice a")
    @property
    def double(self) -> int:
        return self.a * 2

    @pydantic.computed_field
    @property
    def label(self) -> str:
        return f"a={self.a}"

    @label.setter
    def label(self, value: str) -> None:
        self.a = int(value.removeprefix("a="))


def test_pydantic_model_shows_computed_fields_read_only(qapp, qtmodeltester, caplog):
    item = WithComputed()
    model = PydanticModel([item, WithComputed(a=1)])
    qtmodeltester.check(model, force_py=True)
    headers = [model.headerData(c, constants.HORIZONTAL) for c in range(3)]
    assert headers == ["a", "double", "label"]
    tooltip = constants.TOOLTIP_ROLE
    assert model.headerData(1, constants.HORIZONTAL, tooltip) == "twice a"
    assert model.headerData(2, constants.HORIZONTAL, tooltip) is None
    assert model.index(0, 1).data() == "4"
    assert model.index(0, 2).data() == "a=2"
    assert model.flags(model.index(0, 0)) & constants.IS_EDITABLE
    for column in (1, 2):
        assert not model.flags(model.index(0, column)) & constants.IS_EDITABLE
    caplog.set_level(logging.DEBUG, logger="prettyqt.itemmodels")
    assert not model.setData(model.index(0, 1), 10)
    assert not model.setData(model.index(0, 2), "a=7")  # has a setter, still refused
    assert item.a == 2  # noqa: PLR2004
    assert all("read-only" in r.getMessage() for r in caplog.records)
    model.sort(1)
    assert [i.a for i in model.items] == [1, 2]


def test_pydantic_model_edit_refreshes_computed_columns(qapp, qtbot):
    model = PydanticModel([WithComputed()])
    with qtbot.wait_signal(model.dataChanged, timeout=100) as blocker:
        assert model.setData(model.index(0, 0), 5)
    top_left, bottom_right = blocker.args[:2]
    assert (top_left.column(), bottom_right.column()) == (0, 2)
    assert model.index(0, 1).data() == "10"


def test_pydantic_fields_model_shows_computed_fields(qapp, qtbot, qtmodeltester, caplog):
    item = WithComputed()
    model = PydanticFieldsModel(item)
    qtmodeltester.check(model, force_py=True)
    names = [model.headerData(r, constants.VERTICAL) for r in range(3)]
    assert names == ["a", "double", "label"]
    tooltip = constants.TOOLTIP_ROLE
    assert model.headerData(1, constants.VERTICAL, tooltip) == "twice a"
    assert model.index(1, 0).data() == "4"
    assert model.index(1, 1).data() == "int"  # return type
    assert model.index(1, 2).data() == ""  # no default
    assert model.index(1, 3).data(constants.CHECKSTATE_ROLE) == (
        constants.CheckState.Checked  # frozen: can't be set
    )
    assert model.flags(model.index(0, 0)) & constants.IS_EDITABLE
    for row in (1, 2):
        assert not model.flags(model.index(row, 0)) & constants.IS_EDITABLE
    caplog.set_level(logging.DEBUG, logger="prettyqt.itemmodels")
    assert not model.setData(model.index(2, 0), "a=7")
    assert item.a == 2  # noqa: PLR2004
    # editing a field refreshes the value column of all rows (computed ones too)
    with qtbot.wait_signal(model.dataChanged, timeout=100) as blocker:
        assert model.setData(model.index(0, 0), 3)
    top_left, bottom_right = blocker.args[:2]
    assert (top_left.row(), bottom_right.row()) == (0, 2)
    assert model.index(1, 0).data() == "6"
