"""Tests for PydanticForm / PydanticDialog."""

import enum
import json
import pathlib
from typing import Annotated, Literal, assert_type

import pytest


pydantic = pytest.importorskip("pydantic")

from prettyqt import custom_widgets, widgets  # noqa: E402
from prettyqt.custom_widgets import pydanticform as pf  # noqa: E402


class Color(enum.Enum):
    RED = "red"
    GREEN = "green"


class Inner(pydantic.BaseModel):
    x: int = 1
    label: str = "inner"


class Params(pydantic.BaseModel):
    name: str = pydantic.Field("abc", title="Name", description="The name")
    count: Annotated[int, pydantic.Field(ge=0, le=10)] = 3
    exclusive: int = pydantic.Field(5, gt=0, lt=100)
    factor: float = pydantic.Field(0.5, gt=0, lt=1, json_schema_extra={"step": 0.1})
    flag: bool = True
    how: Literal["left", "right"] = "left"
    color: Color = Color.RED
    colors: list[Color] = pydantic.Field(default_factory=list)
    columns: list[str] = pydantic.Field(default_factory=list)
    path: pathlib.Path | None = None
    limit: int | None = None
    inner: Inner = Inner()
    opt_inner: Inner | None = None
    notes: str = pydantic.Field("", json_schema_extra={"multiline": True})
    extra: dict[str, int] = pydantic.Field(default_factory=dict)


@pytest.fixture
def form(qtbot):
    widget = pf.PydanticForm(Params, debounce_ms=0)
    qtbot.addWidget(widget)
    return widget


def test_lazy_export():
    assert custom_widgets.PydanticForm is pf.PydanticForm
    assert custom_widgets.PydanticDialog is pf.PydanticDialog


def test_editor_types(form):
    expected = {
        "name": widgets.LineEdit,
        "count": widgets.SpinBox,
        "factor": widgets.DoubleSpinBox,
        "flag": widgets.CheckBox,
        "how": pf.ChoiceEditor,
        "color": pf.ChoiceEditor,
        "colors": pf.MultiChoiceEditor,
        "columns": pf.StringListEditor,
        "path": pf.OptionalEditor,
        "limit": pf.OptionalEditor,
        "inner": pf.ModelEditor,
        "opt_inner": pf.ModelEditor,
        "notes": widgets.PlainTextEdit,
        "extra": pf.JsonEditor,
    }
    for name, cls in expected.items():
        assert isinstance(form.get_editor(name), cls), name
    assert isinstance(form.get_editor("path").editor, custom_widgets.FileChooserButton)
    assert form.get_editor("name").toolTip() == "The name"


def test_defaults_roundtrip(form):
    assert form.get_value() == Params()
    assert form.is_valid()
    assert form.get_errors() == {}


def test_constraints(form):
    count = form.get_editor("count")
    assert (count.minimum(), count.maximum()) == (0, 10)
    exclusive = form.get_editor("exclusive")
    assert (exclusive.minimum(), exclusive.maximum()) == (1, 99)
    factor = form.get_editor("factor")
    assert factor.minimum() > 0
    assert factor.maximum() < 1
    assert factor.singleStep() == pytest.approx(0.1)


def test_set_value(form):
    value = Params(
        name="xyz",
        count=7,
        how="right",
        color=Color.GREEN,
        colors=[Color.GREEN],
        columns=["a", "b"],
        path=pathlib.Path("data.csv"),
        limit=4,
        inner=Inner(x=9, label="i"),
        opt_inner=Inner(x=2),
        notes="line1\nline2",
        extra={"a": 1},
    )
    form.set_value(value)
    assert form.get_value() == value
    form.set_value(Params())
    assert form.get_value() == Params()


def test_value_changed_emits_validated_model(qtbot, form):
    with qtbot.waitSignal(form.value_changed) as blocker:
        form.get_editor("name").set_value("new")
    assert isinstance(blocker.args[0], Params)
    assert blocker.args[0].name == "new"


def test_debounce(qtbot):
    form = pf.PydanticForm(Params, debounce_ms=50)
    qtbot.addWidget(form)
    received = []
    form.value_changed.connect(received.append)
    for i in range(5):
        form.get_editor("count").set_value(i)
    assert received == []
    qtbot.waitUntil(lambda: len(received) == 1)
    qtbot.wait(100)
    assert len(received) == 1
    assert received[0].count == 4  # noqa: PLR2004


def test_optional_editor(form):
    limit = form.get_editor("limit")
    assert not limit.checkbox.isChecked()
    assert not limit.editor.isEnabled()
    limit.set_value(5)
    assert limit.checkbox.isChecked()
    assert form.get_value().limit == 5  # noqa: PLR2004
    limit.checkbox.setChecked(False)
    assert form.get_value().limit is None


def test_list_editors(form):
    form.get_editor("columns").editor.set_text(" a, b ,,c")
    form.get_editor("colors").set_value([Color.RED, Color.GREEN])
    value = form.get_value()
    assert value.columns == ["a", "b", "c"]
    assert value.colors == [Color.RED, Color.GREEN]


def test_optional_nested_model(form):
    editor = form.get_editor("opt_inner")
    assert editor.isCheckable()
    assert form.get_value().opt_inner is None
    editor.setChecked(True)
    editor.form.get_editor("x").set_value(4)
    assert form.get_value().opt_inner == Inner(x=4)


class Validated(pydantic.BaseModel):
    text: str = pydantic.Field("ok", min_length=2)
    inner: Inner = Inner()
    low: int = 0
    high: int = 1

    @pydantic.field_validator("text")
    @classmethod
    def no_spaces(cls, v: str) -> str:
        if " " in v:
            msg = "no spaces allowed"
            raise ValueError(msg)
        return v

    @pydantic.model_validator(mode="after")
    def check_order(self):
        if self.low > self.high:
            msg = "low must not exceed high"
            raise ValueError(msg)
        return self


def test_inline_errors(qtbot):
    form = pf.PydanticForm(Validated, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    errors = []
    form.errors_changed.connect(errors.append)
    form.get_editor("text").set_value("a b")
    assert "text" in form.get_errors()
    assert "no spaces allowed" in form.get_errors()["text"]
    assert form._error_labels["text"].isVisible()
    assert form.get_value() is None
    form.get_editor("text").set_value("ab")
    assert form.get_errors() == {}
    assert not form._error_labels["text"].isVisible()
    assert errors[-1] == {}
    # model-level error goes to the form-level label
    form.get_editor("low").set_value(5)
    assert pf.ROOT_KEY in form.get_errors()
    assert form._root_error.isVisible()
    assert "low must not exceed high" in form._root_error.text()


def test_nested_errors(qtbot):
    class Strict(pydantic.BaseModel):
        name: str = pydantic.Field("ok", pattern=r"^\w+$")

    class Outer(pydantic.BaseModel):
        strict: Strict = Strict()

    form = pf.PydanticForm(Outer, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    sub = form.get_editor("strict").form
    sub.get_editor("name").set_value("not ok!")
    assert "strict.name" in form.get_errors()
    assert sub.get_errors().keys() == {"name"}
    assert sub._error_labels["name"].isVisible()


def test_hints(qtbot):
    def column_factory(name, info, hints):
        combo = pf.ChoiceEditor([(c, c) for c in ["a", "b", "c"]])
        combo.setObjectName("column_chooser")
        return combo

    class Hinted(pydantic.BaseModel):
        column: str = pydantic.Field("b", json_schema_extra={"widget": "column"})
        missing: str = pydantic.Field("x", json_schema_extra={"widget": "unknown"})
        how: str = pydantic.Field(
            "l", json_schema_extra={"mapping": {"l": "Left", "r": "Right"}}
        )
        unit: float = pydantic.Field(
            1.0, json_schema_extra={"suffix": " mm", "decimals": 2}
        )
        text: str = pydantic.Field("", json_schema_extra={"placeholder": "Type..."})
        secret: str = pydantic.Field("kept", json_schema_extra={"hidden": True})
        fixed: int = pydantic.Field(1, json_schema_extra={"readonly": True})
        folder: str = pydantic.Field("", json_schema_extra={"widget": "line_edit"})
        lines: list[str] = pydantic.Field([], json_schema_extra={"multiline": True})

    form = pf.PydanticForm(
        Hinted, debounce_ms=0, widget_factories={"column": column_factory}
    )
    qtbot.addWidget(form)
    assert form.get_editor("column").objectName() == "column"
    assert form.get_editor("column").get_value() == "b"
    assert isinstance(form.get_editor("missing"), widgets.LineEdit)
    how = form.get_editor("how")
    assert [how.itemText(i) for i in range(how.count())] == ["Left", "Right"]
    how.setCurrentIndex(1)
    assert form.get_value().how == "r"
    unit = form.get_editor("unit")
    assert unit.suffix() == " mm"
    assert unit.decimals() == 2  # noqa: PLR2004
    assert form.get_editor("text").placeholderText() == "Type..."
    with pytest.raises(KeyError):
        form.get_editor("secret")
    assert form.get_value().secret == "kept"
    form.set_value(Hinted(secret="other"))
    assert form.get_value().secret == "other"
    assert not form.get_editor("fixed").isEnabled()
    lines = form.get_editor("lines")
    lines.set_value(["a", "b"])
    assert lines.editor.text() == "a\nb"
    assert form.get_value().lines == ["a", "b"]


def test_required_fields(qtbot):
    class Required(pydantic.BaseModel):
        name: str
        size: int = pydantic.Field(ge=1)
        mode: Literal["a", "b"]

    form = pf.PydanticForm(Required, debounce_ms=0)
    qtbot.addWidget(form)
    assert form.get_value() == Required(name="", size=1, mode="a")


def test_instance_constructor(qtbot):
    form = pf.PydanticForm(Params(name="given", limit=2))
    qtbot.addWidget(form)
    assert form.get_model() is Params
    assert form.get_value() == Params(name="given", limit=2)


def test_dialog(qtbot):
    dialog = pf.PydanticDialog(Validated, title="Edit")
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Edit"
    ok = dialog.button_box["ok"]
    assert ok.isEnabled()
    dialog.form.get_editor("text").set_value("a b")
    assert not ok.isEnabled()
    dialog.accept()
    assert not dialog.is_accepted()
    dialog.form.get_editor("text").set_value("fine")
    assert ok.isEnabled()
    dialog.accept()
    assert dialog.is_accepted()
    assert dialog.get_value() == Validated(text="fine")


class Translated(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(title="Settings")

    name: str = pydantic.Field("x", title="Name", description="The name")
    how: str | None = pydantic.Field(
        "l", title="Join", json_schema_extra={"mapping": {"l": "Left", "r": "Right"}}
    )
    plain_value: int = 1
    inner: Inner = pydantic.Field(Inner(), title="Inner part")


class Catalog:
    """Stand-in for a gettext catalog with a switchable language."""

    def __init__(self):
        self.lang = "en"
        self.de = {
            "Name": "Name (de)",
            "The name": "Der Name",
            "Join": "Verbinden",
            "Left": "Links",
            "Right": "Rechts",
            "Inner part": "Innerer Teil",
            "Settings": "Einstellungen",
        }

    def __call__(self, text: str) -> str:
        return self.de.get(text, text) if self.lang == "de" else text


def _label_texts(form: pf.PydanticForm) -> dict[str, str]:
    return {name: label.text() for name, label in form._labels.items()}


def test_translate_and_retranslate(qtbot):
    catalog = Catalog()
    catalog.lang = "de"
    form = pf.PydanticForm(Translated, debounce_ms=0, translate=catalog)
    qtbot.addWidget(form)
    assert _label_texts(form) == {
        "name": "Name (de)",
        "how": "Verbinden",
        "plain_value": "Plain value",
    }
    assert form._labels["name"].toolTip() == "Der Name"
    assert form.get_editor("name").toolTip() == "Der Name"
    combo = form.get_editor("how").editor
    assert [combo.itemText(i) for i in range(combo.count())] == ["Links", "Rechts"]
    assert form.get_editor("inner").title() == "Innerer Teil"

    form.get_editor("name").set_value("kept")
    form.get_editor("how").set_value("r")
    edits = []
    form.edited.connect(lambda: edits.append(1))
    catalog.lang = "en"
    form.retranslate()
    assert _label_texts(form)["how"] == "Join"
    assert form.get_editor("name").toolTip() == "The name"
    assert [combo.itemText(i) for i in range(combo.count())] == ["Left", "Right"]
    assert form.get_editor("inner").title() == "Inner part"
    assert not edits
    assert form.get_value() == Translated(name="kept", how="r")


def test_no_translate_uses_texts_as_given(qtbot):
    form = pf.PydanticForm(Translated, debounce_ms=0)
    qtbot.addWidget(form)
    form.retranslate()
    assert _label_texts(form)["how"] == "Join"
    assert form.get_editor("inner").title() == "Inner part"


def test_dialog_translate(qtbot):
    catalog = Catalog()
    dialog = pf.PydanticDialog(Translated, translate=catalog)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Settings"
    catalog.lang = "de"
    dialog.retranslate()
    assert dialog.windowTitle() == "Einstellungen"
    assert dialog.form._labels["name"].text() == "Name (de)"


type _Mode = Literal["fast", "accurate"]
type _OptMode = _Mode | None
type _Bounded = Annotated[int, pydantic.Field(ge=2, le=8)]


def test_type_alias_unwrapping(qtbot):
    class Aliased(pydantic.BaseModel):
        mode: _Mode = "fast"
        opt_mode: _Mode | None = None
        opt_alias: _OptMode = None
        modes: list[_Mode] = pydantic.Field(default_factory=list)
        bounded: _Bounded = 4

    form = pf.PydanticForm(Aliased, debounce_ms=0)
    qtbot.addWidget(form)
    assert isinstance(form.get_editor("mode"), pf.ChoiceEditor)
    opt_mode = form.get_editor("opt_mode")
    assert isinstance(opt_mode, pf.OptionalEditor)
    assert isinstance(opt_mode.editor, pf.ChoiceEditor)
    opt_alias = form.get_editor("opt_alias")
    assert isinstance(opt_alias, pf.OptionalEditor)
    assert isinstance(opt_alias.editor, pf.ChoiceEditor)
    assert isinstance(form.get_editor("modes"), pf.MultiChoiceEditor)
    bounded = form.get_editor("bounded")
    assert isinstance(bounded, widgets.SpinBox)
    assert (bounded.minimum(), bounded.maximum()) == (2, 8)

    expected = Aliased(
        mode="accurate",
        opt_mode="fast",
        opt_alias="accurate",
        modes=["fast", "accurate"],
        bounded=6,
    )
    form.set_value(expected)
    assert form.get_value() == expected


def test_choice_editor_editable_retranslate_and_types(qtbot):
    combo = pf.ChoiceEditor(
        [("Left", "l"), ("Right", "r")],
        editable=True,
    )
    qtbot.addWidget(combo)
    assert combo.get_insert_policy() == "no_insert"

    # Retranslate while an item is selected keeps the underlying value and updates text.
    combo.set_value("r")
    assert combo.currentText() == "Right"
    combo.set_labels(["Links", "Rechts"])
    assert combo.currentText() == "Rechts"
    assert combo.get_value() == "r"

    # Retranslate while custom free text is entered preserves the custom text.
    combo.set_value("custom")
    assert combo.get_value() == "custom"
    combo.set_labels(["L", "R"])
    assert combo.currentText() == "custom"
    assert combo.get_value() == "custom"

    # Mixed bool / int / None choices do not conflate 0 == False or 1 == True.
    mixed = pf.ChoiceEditor([
        ("False", False),
        ("Zero", 0),
        ("True", True),
        ("One", 1),
        ("Auto", None),
    ])
    qtbot.addWidget(mixed)
    for val in (0, False, 1, True, None):
        mixed.set_value(val)
        got = mixed.get_value()
        assert got == val
        assert type(got) is type(val)

    multi = pf.MultiChoiceEditor([
        ("False", False),
        ("Zero", 0),
        ("True", True),
        ("One", 1),
    ])
    qtbot.addWidget(multi)
    multi.set_value([0, True])
    got_multi = multi.get_value()
    assert len(got_multi) == 2  # noqa: PLR2004
    assert got_multi[0] == 0
    assert type(got_multi[0]) is int
    assert got_multi[1] is True


def test_json_serializable_choice_pairs(qtbot):
    class CsvOptions(pydantic.BaseModel):
        sep: str | None = pydantic.Field(
            None,
            json_schema_extra={
                "choices": [[None, "Auto"], [",", "Comma"], [";", "Semicolon"]],
                "editable": True,
            },
        )
        header: int | None = pydantic.Field(
            None,
            json_schema_extra={"mapping": [[None, "No header"], [0, "First row"]]},
        )

    # Strict JSON Schema must be serializable with standard json.dumps.
    schema_json = json.dumps(CsvOptions.model_json_schema())
    assert "Semicolon" in schema_json

    de = {
        "Auto": "Automatisch",
        "Comma": "Komma",
        "Semicolon": "Semikolon",
        "No header": "Keine Kopfzeile",
        "First row": "Erste Zeile",
    }
    lang = "de"

    def tr(s: str) -> str:
        return de.get(s, s) if lang == "de" else s

    form = pf.PydanticForm(CsvOptions, debounce_ms=0, translate=tr)
    qtbot.addWidget(form)
    # Choices contain None -> no OptionalEditor wrapper.
    sep = form.get_editor("sep")
    header = form.get_editor("header")
    assert isinstance(sep, pf.ChoiceEditor)
    assert isinstance(header, pf.ChoiceEditor)
    assert [sep.itemText(i) for i in range(sep.count())] == [
        "Automatisch",
        "Komma",
        "Semikolon",
    ]
    assert form.get_value() == CsvOptions(sep=None, header=None)

    form.set_value(CsvOptions(sep=";", header=0))
    assert form.get_value() == CsvOptions(sep=";", header=0)

    lang = "en"
    form.retranslate()
    assert sep.currentText() == "Semicolon"
    assert form.get_value() == CsvOptions(sep=";", header=0)


def test_optional_editor_opt_out(qtbot):
    class NullableCustom(pf.ChoiceEditor):
        handles_none = True

    def factory(name, info, hints):
        return NullableCustom([("None", None), ("A", "a")])

    class OptOut(pydantic.BaseModel):
        col: str | None = pydantic.Field(None, json_schema_extra={"widget": "col"})
        manual: str | None = pydantic.Field(
            None, json_schema_extra={"optional_checkbox": False}
        )
        limit: int | None = pydantic.Field(
            None, ge=1, json_schema_extra={"none_text": "No limit"}
        )
        offset: int | None = pydantic.Field(
            None, ge=0, json_schema_extra={"none_text": "None"}
        )
        cols: list[str] | None = pydantic.Field(
            None, json_schema_extra={"empty_as_none": True}
        )

    form = pf.PydanticForm(OptOut, debounce_ms=0, widget_factories={"col": factory})
    qtbot.addWidget(form)
    assert isinstance(form.get_editor("col"), NullableCustom)
    assert isinstance(form.get_editor("manual"), widgets.LineEdit)
    limit = form.get_editor("limit")
    offset = form.get_editor("offset")
    cols = form.get_editor("cols")
    assert isinstance(limit, pf.NullableSpinBox)
    assert isinstance(offset, pf.NullableSpinBox)
    assert isinstance(cols, pf.StringListEditor)

    assert limit.minimum() == 0
    assert limit.specialValueText() == "No limit"
    assert offset.minimum() == -1
    assert offset.specialValueText() == "None"
    assert form.get_value() == OptOut(
        col=None, manual="", limit=None, offset=None, cols=None
    )

    limit.set_value(10)
    offset.set_value(0)
    cols.set_value(["x", "y"])
    assert form.get_value() == OptOut(
        col=None, manual="", limit=10, offset=0, cols=["x", "y"]
    )

    limit.set_value(None)
    offset.set_value(None)
    cols.editor.set_value("")
    assert form.get_value() == OptOut(
        col=None, manual="", limit=None, offset=None, cols=None
    )


def test_collapsible_sections(qtbot):
    class Sectioned(pydantic.BaseModel):
        path: str = "data.csv"
        sep: str = pydantic.Field(",", json_schema_extra={"section": "More options"})
        encoding: str = pydantic.Field(
            "utf-8",
            min_length=2,
            json_schema_extra={"section": "More options"},
        )
        open_by_default: int = pydantic.Field(
            1,
            json_schema_extra={"section": "Always open", "section_expanded": True},
        )

    de = {"More options": "Weitere Optionen", "Always open": "Immer offen"}
    lang = "en"

    def tr(s: str) -> str:
        return de.get(s, s) if lang == "de" else s

    form = pf.PydanticForm(Sectioned, debounce_ms=0, translate=tr)
    qtbot.addWidget(form)

    sec = form.get_section("More options")
    assert not sec.is_expanded()
    assert sec.get_modified_count() == 0
    assert sec._button.text() == "More options"
    assert form.get_section("Always open").is_expanded()

    # Editing updates modified-count badge without forcing expansion.
    form.get_editor("sep").set_value(";")
    assert sec.get_modified_count() == 1
    assert sec._button.text() == "More options (1)"
    assert not sec.is_expanded()

    # Retranslate updates section title and preserves badge.
    lang = "de"
    form.retranslate()
    assert sec._button.text() == "Weitere Optionen (1)"

    # Resetting to default clears the badge.
    form.get_editor("sep").set_value(",")
    assert sec.get_modified_count() == 0
    assert sec._button.text() == "Weitere Optionen"

    # Validation error in a collapsed section auto-expands it.
    form.get_editor("encoding").set_value("x")
    assert "encoding" in form.get_errors()
    assert sec.is_expanded()

    # Constructing with non-default values auto-expands the section.
    loaded = pf.PydanticForm(Sectioned(sep=";"), debounce_ms=0)
    qtbot.addWidget(loaded)
    loaded_sec = loaded.get_section("More options")
    assert loaded_sec.is_expanded()
    assert loaded_sec.get_modified_count() == 1


def test_layout_alignment_and_full_i18n(qtbot):
    class FullI18n(pydantic.BaseModel):
        text: str = pydantic.Field("", json_schema_extra={"placeholder": "Enter text"})
        notes: str = pydantic.Field(
            "", json_schema_extra={"multiline": True, "placeholder": "Enter notes"}
        )
        tags: list[str] = pydantic.Field(
            default_factory=list, json_schema_extra={"placeholder": "Comma list"}
        )
        raw: dict[str, int] = pydantic.Field(
            default_factory=dict, json_schema_extra={"placeholder": "JSON object"}
        )
        price: float = pydantic.Field(
            1.0, json_schema_extra={"prefix": "USD ", "suffix": " total"}
        )
        limit: int | None = pydantic.Field(
            None, ge=1, json_schema_extra={"none_text": "No limit"}
        )
        opt: str | None = None

    de = {
        "Enter text": "Text eingeben",
        "Enter notes": "Notizen eingeben",
        "Comma list": "Kommaliste",
        "JSON object": "JSON-Objekt",
        "USD ": "EUR ",
        " total": " gesamt",
        "No limit": "Kein Limit",
        "Set a value": "Wert setzen",
    }
    lang = "de"

    def tr(s: str) -> str:
        return de.get(s, s) if lang == "de" else s

    form = pf.PydanticForm(FullI18n, debounce_ms=0, translate=tr)
    qtbot.addWidget(form)
    assert form._layout.get_field_growth_policy() == "all_non_fixed_fields_grow"
    assert form.get_editor("text").placeholderText() == "Text eingeben"
    assert form.get_editor("notes").placeholderText() == "Notizen eingeben"
    assert form.get_editor("tags").editor.placeholderText() == "Kommaliste"
    assert form.get_editor("raw").lineedit.placeholderText() == "JSON-Objekt"
    assert form.get_editor("price").prefix() == "EUR "
    assert form.get_editor("price").suffix() == " gesamt"
    assert form.get_editor("limit").specialValueText() == "Kein Limit"
    assert form.get_editor("opt").checkbox.toolTip() == "Wert setzen"

    lang = "en"
    form.retranslate()
    assert form.get_editor("text").placeholderText() == "Enter text"
    assert form.get_editor("notes").placeholderText() == "Enter notes"
    assert form.get_editor("tags").editor.placeholderText() == "Comma list"
    assert form.get_editor("raw").lineedit.placeholderText() == "JSON object"
    assert form.get_editor("price").prefix() == "USD "
    assert form.get_editor("price").suffix() == " total"
    assert form.get_editor("limit").specialValueText() == "No limit"
    assert form.get_editor("opt").checkbox.toolTip() == "Set a value"


def test_generic_typing(qtbot):
    form = pf.PydanticForm(Params, debounce_ms=0)
    qtbot.addWidget(form)
    val = form.get_value()
    assert_type(val, Params | None)
    assert isinstance(val, Params)

    dialog = pf.PydanticDialog(Params)
    qtbot.addWidget(dialog)
    dval = dialog.get_value()
    assert_type(dval, Params | None)
    assert isinstance(dval, Params)

    explicit: pf.PydanticForm[Params] = pf.PydanticForm[Params](Params())
    qtbot.addWidget(explicit)
    assert_type(explicit.get_value(), Params | None)
    assert_type(explicit.get_model(), type[Params])
    if False:  # type-only check for modal classmethod
        assert_type(pf.PydanticDialog.get_model_instance(Params), Params | None)


class Unions(pydantic.BaseModel):
    value: int | float | str = 0
    bins: int | list[float] = 10


def test_union_errors_collapse_to_the_field(qtbot):
    """One message at a union field, not one line per member at the form's bottom."""
    form = pf.PydanticForm(Unions, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    form.get_editor("bins").set_value("abc")
    errors = form.get_errors()
    assert set(errors) == {"bins"}
    assert errors["bins"] == (
        "Input should be a valid integer, unable to parse string as an integer"
    )
    assert form._error_labels["bins"].isVisible()
    assert not form._root_error.isVisible()
    # a list with a bad item: the item's error is the relevant one
    form.get_editor("bins").set_value([1, "x"])
    assert form.get_errors() == {
        "bins": "Input should be a valid number, unable to parse string as a number"
    }
    form.get_editor("bins").set_value(5)
    assert form.get_errors() == {}


def test_empty_union_field_says_enter_a_value(qtbot):
    form = pf.PydanticForm(Unions, debounce_ms=0, translate=str.upper)
    qtbot.addWidget(form)
    form.show()
    form.get_editor("value").set_value(None)
    assert form.get_errors() == {"value": "ENTER A VALUE"}
    assert form._error_labels["value"].text() == "ENTER A VALUE"
    assert not form._root_error.isVisible()
    form.get_editor("value").set_value(1.5)
    assert form.get_errors() == {}


def test_nested_union_errors_collapse(qtbot):
    class Outer(pydantic.BaseModel):
        inner: Unions = Unions()

    form = pf.PydanticForm(Outer, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    sub = form.get_editor("inner").form
    sub.get_editor("bins").set_value("abc")
    assert set(form.get_errors()) == {"inner.bins"}
    assert sub.get_errors().keys() == {"bins"}
    assert sub._error_labels["bins"].isVisible()
    assert not sub._root_error.isVisible()
