"""Tests for PydanticForm / PydanticDialog."""

import enum
import json
import pathlib
from typing import Annotated, Any, Literal, assert_type

import pytest


pydantic = pytest.importorskip("pydantic")

from prettyqt import constants, custom_widgets, widgets  # noqa: E402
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


def test_editable_choice_cleared_text_is_none(qtbot):
    encodings = [[None, "Auto (UTF-8)"], ["utf-8", "UTF-8"], ["cp1252", "cp1252"]]

    class Csv(pydantic.BaseModel):
        encoding: str | None = pydantic.Field(
            None,
            json_schema_extra={
                "choices": encodings,
                "editable": True,
                "section": "More options",
            },
        )
        quote: str | None = pydantic.Field(
            None,
            json_schema_extra={
                "choices": ['"', "'"],
                "editable": True,
                "empty_as_none": True,
                "section": "More options",
            },
        )
        sep: str = pydantic.Field(
            ",", json_schema_extra={"choices": [",", ";"], "editable": True}
        )

    form = pf.PydanticForm(Csv, debounce_ms=0)
    qtbot.addWidget(form)
    encoding = form.get_editor("encoding")
    quote = form.get_editor("quote")
    sep = form.get_editor("sep")
    assert isinstance(encoding, pf.ChoiceEditor)
    assert isinstance(quote, pf.ChoiceEditor)  # empty_as_none: no check box
    section = form.get_section("More options")
    assert section.get_modified_count() == 0
    for editor in (encoding, quote):
        editor.setEditText("latin-1")
        assert editor.get_value() == "latin-1"
        editor.setEditText("")  # the user clears the text
        assert editor.get_value() is None
    assert section.get_modified_count() == 0
    assert form.get_value() == Csv()
    quote.set_value(None)
    assert quote.currentText() == ""
    assert quote.get_value() is None
    encoding.set_value("cp1252")
    assert section.get_modified_count() == 1
    encoding.set_value(None)
    assert encoding.currentText() == "Auto (UTF-8)"
    assert section.get_modified_count() == 0
    # no None among the choices, no empty_as_none: "" as before
    sep.setEditText("")
    assert sep.get_value() == ""
    assert not pf.ChoiceEditor(
        [("a", "a")], editable=True, empty_as_none=False
    ).handles_none
    plain = pf.ChoiceEditor([("a", "a")], empty_as_none=True)  # not editable
    assert not plain.handles_none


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
    assert errors["bins"] == "Enter a whole number."
    assert form._error_labels["bins"].isVisible()
    assert not form._root_error.isVisible()
    # a list with a bad item: the item's error is the relevant one
    form.get_editor("bins").set_value([1, "x"])
    assert form.get_errors() == {"bins": "Enter a number."}
    form.get_editor("bins").set_value(5)
    assert form.get_errors() == {}


def test_empty_union_field_says_enter_a_value(qtbot):
    form = pf.PydanticForm(Unions, debounce_ms=0, translate=str.upper)
    qtbot.addWidget(form)
    form.show()
    form.get_editor("value").set_value(None)
    assert form.get_errors() == {"value": "ENTER A VALUE."}
    assert form._error_labels["value"].text() == "ENTER A VALUE."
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


# --- list[Model] rows ---------------------------------------------------------------


class Agg(pydantic.BaseModel):
    column: str = pydantic.Field(title="Column", json_schema_extra={"widget": "column"})
    func: Literal["sum", "mean"] = pydantic.Field("sum", title="Function")
    name: str | None = pydantic.Field(
        None,
        title="Result name",
        json_schema_extra={"placeholder_format": "{column}_{func}"},
    )


class Grouping(pydantic.BaseModel):
    by: list[str] = pydantic.Field(min_length=1)
    aggs: list[Agg] = pydantic.Field(min_length=1, title="Aggregations")


def test_list_of_models_gets_rows(qtbot):
    form = pf.PydanticForm(Grouping, debounce_ms=0)
    qtbot.addWidget(form)
    rows = form.get_editor("aggs")
    assert isinstance(rows, pf.ModelListEditor)
    assert rows.row_count() == 1  # min_length: a first row, ready to fill in
    assert rows.fresh_rows() == {0}
    assert [label.text() for label in rows._headers] == [
        "Column",
        "Function",
        "Result name",
    ]
    assert isinstance(rows.cell(0, "column"), pf.TextCell)  # no factory: plain text
    assert isinstance(rows.cell(0, "func"), pf.ChoiceEditor)
    assert not rows._removers[0].isEnabled()  # min_length rows stay
    form.get_editor("by").set_value(["g"])
    rows.cell(0, "column").set_value("x")
    assert rows.cell(0, "name").placeholderText() == "x_sum"
    assert rows.fresh_rows() == set()
    rows.add_row()
    assert rows._removers[0].isEnabled()
    rows.cell(1, "column").set_value("n")
    rows.cell(1, "func").set_value("mean")
    rows.cell(1, "name").set_value("avg")
    expected = Grouping(
        by=["g"], aggs=[Agg(column="x"), Agg(column="n", func="mean", name="avg")]
    )
    assert form.get_value() == expected
    rows.remove_row(0)
    assert rows.row_count() == 1
    assert rows.cell(0, "column").objectName() == "column-0"
    assert form.get_value() == expected.model_copy(update={"aggs": expected.aggs[1:]})
    # loading a value replaces the rows
    form.set_raw_value(expected)
    assert rows.get_value() == [
        {"column": "x", "func": "sum", "name": None},
        {"column": "n", "func": "mean", "name": "avg"},
    ]
    assert rows.fresh_rows() == set()


def test_row_cells_use_the_widget_factories(qtbot):
    def column_factory(name, info, hints):
        return pf.ChoiceEditor([(c, c) for c in ["x", "n"]], editable=True)

    form = pf.PydanticForm(
        Grouping, debounce_ms=0, widget_factories={"column": column_factory}
    )
    qtbot.addWidget(form)
    rows = form.get_editor("aggs")
    assert isinstance(rows, pf.ModelListEditor)
    rows.add_row()
    cells = rows.get_cells("column")
    assert len(cells) == 2  # noqa: PLR2004
    assert all(isinstance(cell, pf.ChoiceEditor) for cell in cells)
    cells[1].set_value("n")
    assert rows.get_value()[1]["column"] == "n"


def test_row_errors_name_the_row_and_wait_for_new_rows(qtbot):
    form = pf.PydanticForm(Grouping, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    rows = form.get_editor("aggs")
    assert isinstance(rows, pf.ModelListEditor)
    form.get_editor("by").set_value(["g"])
    rows.cell(0, "column").set_value("x")
    rows.add_row()  # a new empty row: its error is not shown yet
    form.get_value()
    assert form.get_errors() == {"aggs": "Row 2: Enter a value."}
    assert form.visible_errors() == {}
    assert not form._error_labels["aggs"].isVisible()
    rows.cell(1, "func").set_value("mean")  # edited: not fresh any more
    assert form.visible_errors() == {"aggs": "Row 2: Enter a value."}
    assert form._error_labels["aggs"].text() == "Row 2: Enter a value."
    rows.cell(1, "column").set_value("n")
    assert form.get_errors() == {}
    rows.add_row()
    form.reveal_errors()  # e.g. OK pressed
    assert form.visible_errors() == {"aggs": "Row 3: Enter a value."}


def test_optional_list_of_models(qtbot):
    class Model(pydantic.BaseModel):
        aggs: list[Agg] | None = None

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    editor = form.get_editor("aggs")
    assert isinstance(editor, pf.OptionalEditor)
    assert isinstance(editor.editor, pf.ModelListEditor)
    assert form.get_value() == Model()
    editor.checkbox.setChecked(True)
    editor.editor.add_row()
    editor.editor.cell(0, "column").set_value("a")
    assert form.get_value() == Model(aggs=[Agg(column="a")])


def test_simple_item_model():
    class Nullable(pydantic.BaseModel):
        limit: int | None = None

    class Nested(pydantic.BaseModel):
        inner: Inner = Inner()

    assert pf.simple_item_model(list[Agg]) is Agg
    assert pf.simple_item_model(list[Agg] | None) is Agg
    assert pf.simple_item_model(Annotated[list[Agg], pydantic.Field(min_length=1)]) is Agg
    assert pf.simple_item_model(list[Inner]) is Inner
    assert pf.simple_item_model(tuple[Agg, int]) is None
    assert pf.simple_item_model(list[Nullable]) is None  # a spin box cannot be empty
    assert pf.simple_item_model(list[Nested]) is None
    assert pf.simple_item_model(list[str]) is None


def test_row_editor_texts_are_translated(qtbot):
    form = pf.PydanticForm(Grouping, debounce_ms=0, translate=str.upper)
    qtbot.addWidget(form)
    rows = form.get_editor("aggs")
    assert isinstance(rows, pf.ModelListEditor)
    assert rows.add_button.text() == "+ ADD ROW"
    assert rows._headers[0].text() == "COLUMN"
    assert rows._removers[0].toolTip() == "REMOVE THIS ROW"


# --- error texts ----------------------------------------------------------------------


class Texts(pydantic.BaseModel):
    count: int = pydantic.Field(1, ge=1)
    ratio: float = pydantic.Field(0.5, lt=1)
    raw: Any = 0
    tags: list[str] = pydantic.Field(default_factory=lambda: ["a"], min_length=1)
    colors: list[Color] = pydantic.Field(
        default_factory=lambda: [Color.RED], min_length=2
    )
    how: Literal["left", "right"] = "left"
    code: str = pydantic.Field("ab", min_length=2, max_length=3)
    hidden: str = pydantic.Field("x", title="Secret", json_schema_extra={"hidden": True})

    @pydantic.field_validator("raw")
    @classmethod
    def check_raw(cls, value):
        if value == "bad":
            msg = "That is bad."
            raise ValueError(msg)
        return value


def test_error_texts(qtbot):
    form = pf.PydanticForm(Texts, debounce_ms=0)
    qtbot.addWidget(form)
    form.get_editor("raw").set_value("bad")
    form.get_editor("tags").set_value([])
    form.get_editor("code").set_value("a")
    form.get_editor("how").set_value(None)
    form.set_raw_value({"hidden": 5})
    form.get_value()
    assert form.get_errors() == {
        "raw": "That is bad.",  # validator text without "Value error, "
        "tags": "Enter at least one value.",
        "colors": "Choose at least 2 values.",
        "how": "Choose a value.",
        "code": "Enter at least 2 characters.",
        "hidden": "Secret: Enter text.",  # no editor: with the field's title
    }
    text = form.error_text
    bound = {"type": "greater_than_equal", "loc": ("count",), "msg": "", "input": 0}
    assert text(bound | {"ctx": {"ge": 1}}) == "Enter 1 or more."  # ty: ignore[invalid-argument-type]
    lt = {"type": "less_than", "loc": ("ratio",), "msg": "", "input": 2, "ctx": {"lt": 1}}
    assert text(lt) == "Enter a value less than 1."  # ty: ignore[invalid-argument-type]
    parse = {"type": "int_parsing", "loc": ("count",), "msg": "", "input": "a"}
    assert text(parse) == "Enter a whole number."  # ty: ignore[invalid-argument-type]
    other = {"type": "url_parsing", "loc": ("x",), "msg": "Pydantic's text", "input": "a"}
    assert text(other) == "Pydantic's text"  # ty: ignore[invalid-argument-type]
    none_required = {
        "type": "none_required",
        "loc": ("x",),
        "msg": "Input should be None",
    }
    assert not pf.is_empty_error(none_required | {"input": "a"})
    assert set(pf.ERROR_MESSAGES.values()) <= set(pf.MESSAGES)


def test_error_texts_translated_and_overridden(qtbot):
    class Form(pf.PydanticForm):
        def error_text(self, error, spec=None, editor=None):
            if pf.is_empty_error(error) and spec is not None and spec.name == "column":
                return "Choose a column."
            return super().error_text(error, spec, editor)

    german = {
        "Row {row}: {message}": "Zeile {row}: {message}",
        "Enter at least one value.": "Mindestens einen Wert eingeben.",
    }
    form = Form(Grouping, debounce_ms=0, translate=lambda text: german.get(text, text))
    qtbot.addWidget(form)
    form.get_editor("by").set_value([])
    form.reveal_errors()
    form.get_value()
    assert form.get_errors() == {
        "by": "Mindestens einen Wert eingeben.",
        "aggs": "Zeile 1: Choose a column.",  # the row cell's spec reaches error_text
    }
    # a translation which breaks the placeholders: the untranslated text
    broken = Form(Grouping, debounce_ms=0, translate=str.upper)
    qtbot.addWidget(broken)
    broken.reveal_errors()
    broken.get_value()
    assert broken.get_errors()["aggs"] == "Row 1: Choose a column."


# --- deferred errors ------------------------------------------------------------------


class Required(pydantic.BaseModel):
    name: str = pydantic.Field(min_length=1, title="Name")
    count: int = 1
    tags: list[str] = pydantic.Field(min_length=1)


def test_deferred_errors_wait_for_an_edit(qtbot):
    form = pf.PydanticForm(Required, debounce_ms=0, defer_errors=True)
    qtbot.addWidget(form)
    form.show()
    edited = []
    form.field_edited.connect(edited.append)
    assert form.get_value() is None
    assert form.get_errors() == {
        "name": "Enter a value.",
        "tags": "Enter at least one value.",
    }
    assert form.visible_errors() == {}
    assert not form._error_labels["name"].isVisible()
    form.get_editor("name").set_value("a")
    form.get_editor("name").set_value("")  # edited and empty again: the error shows
    assert edited == ["name", "name"]
    assert form.visible_errors() == {"name": "Enter a value."}
    assert form._error_labels["name"].isVisible()
    assert not form._error_labels["tags"].isVisible()
    form.reveal_errors()
    assert form.visible_errors() == form.get_errors()
    assert form._error_labels["tags"].isVisible()


def test_errors_show_at_once_without_defer(qtbot):
    form = pf.PydanticForm(Required, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    form.get_value()
    assert form.visible_errors() == form.get_errors() != {}
    assert form._error_labels["name"].isVisible()


# --- conditional fields ---------------------------------------------------------------


class Clustering(pydantic.BaseModel):
    algorithm: Literal["kmeans", "dbscan"] = "kmeans"
    color: Color = Color.RED
    n_clusters: int = pydantic.Field(
        3, json_schema_extra={"when": {"algorithm": "kmeans"}}
    )
    eps: float = pydantic.Field(
        0.5, json_schema_extra={"when": {"algorithm": ["dbscan"]}}
    )
    label: str = pydantic.Field(
        "cluster",
        min_length=1,
        json_schema_extra={"when": {"algorithm": ["kmeans"], "unknown": [1]}},
    )
    shade: str = pydantic.Field(
        "dark", json_schema_extra={"when": {"color": "green"}, "section": "More"}
    )
    inner: Inner = pydantic.Field(
        default_factory=Inner, json_schema_extra={"when": {"algorithm": "dbscan"}}
    )


def test_conditional_fields_follow_their_control(qtbot):
    form = pf.PydanticForm(Clustering, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    assert form.is_field_shown("n_clusters")
    assert form.is_field_shown("label")  # "unknown" is not a field: ignored
    assert not form.is_field_shown("eps")
    assert not form.get_editor("eps").isVisibleTo(form)
    assert not form.get_editor("inner").isVisibleTo(form)
    assert not form.get_section("More").isVisibleTo(form)  # all its fields are hidden
    form.get_editor("algorithm").set_value("dbscan")
    assert form.get_editor("eps").isVisibleTo(form)
    assert form.get_editor("inner").isVisibleTo(form)
    assert not form.get_editor("n_clusters").isVisibleTo(form)
    assert not form._labels["n_clusters"].isVisibleTo(form)
    form.get_editor("color").set_value(Color.GREEN)  # Enum: compared by its value
    assert form.is_field_shown("shade")
    assert form.get_section("More").isVisibleTo(form)
    # values load: conditions follow
    form.set_raw_value({"algorithm": "kmeans"})
    assert form.is_field_shown("n_clusters")
    assert not form.is_field_shown("eps")


def test_hiding_an_invalid_field_resets_it(qtbot):
    form = pf.PydanticForm(Clustering, debounce_ms=0)
    qtbot.addWidget(form)
    errors = []
    form.errors_changed.connect(errors.append)
    form.set_raw_value({"algorithm": "dbscan", "label": ""})  # loading: no reset
    assert form.get_raw_value()["label"] == ""
    assert errors == []
    form.set_raw_value({"algorithm": "kmeans"})
    form.get_value()
    assert "label" in form.get_errors()
    form.get_editor("algorithm").set_value("dbscan")
    assert not form.is_field_shown("label")
    assert form.get_errors() == {}
    assert form.get_raw_value()["label"] == "cluster"


def test_hidden_required_field_error_shows_at_the_bottom(qtbot):
    class Model(pydantic.BaseModel):
        mode: Literal["a", "b"] = "a"
        name: str = pydantic.Field(
            min_length=1, title="Name", json_schema_extra={"when": {"mode": "a"}}
        )

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    form.get_editor("mode").set_value("b")
    assert form.get_errors() == {"name": "Enter a value."}  # required: not reset
    assert form._root_error.isVisible()
    assert form._root_error.text() == "Name: Enter a value."
    assert not form._error_labels["name"].isVisible()


# --- list heights -----------------------------------------------------------------------


def test_list_editors_grow_with_their_rows(qtbot):
    class Two(enum.Enum):
        A = 1
        B = 2

    many = enum.Enum("Many", {f"M{i}": i for i in range(30)})
    short = pf.MultiChoiceEditor([(m.name, m) for m in Two])
    longer = pf.MultiChoiceEditor([(m.name, m) for m in many][: pf.LIST_MAX_ROWS])
    longest = pf.MultiChoiceEditor([(m.name, m) for m in many])
    for widget in (short, longer, longest):
        qtbot.addWidget(widget)
    assert short.height() < longer.height() == longest.height()
    assert short.height() >= 2 * short.sizeHintForRow(0)  # both rows, no scroll bar
    lines = pf.StringListEditor(multiline=True)
    qtbot.addWidget(lines)
    lines.resize(300, lines.height())
    low = lines.editor.height()
    lines.set_value([str(i) for i in range(pf.LIST_MAX_ROWS)])
    grown = lines.editor.height()
    lines.set_value([str(i) for i in range(30)])
    assert low < grown == lines.editor.height()


def test_label_goes_above_a_list_in_a_narrow_form(qtbot):
    form = pf.PydanticForm(Params, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    form.resize(800, 900)
    qtbot.wait(10)
    label, editor = form._labels["colors"], form.get_editor("colors")
    assert label.y() == editor.parentWidget().y()
    form.resize(220, 900)
    qtbot.wait(10)
    assert label.geometry().bottom() <= editor.parentWidget().y()


# --- review follow-ups ------------------------------------------------------------------


def test_nested_rows_stay_quiet_then_show(qtbot):
    class Outer(pydantic.BaseModel):
        child: Grouping

    form = pf.PydanticForm(Outer, debounce_ms=0)
    qtbot.addWidget(form)
    form.show()
    sub = form.get_editor("child").form
    sub.get_editor("by").set_value(["g"])
    form.get_value()
    assert form.get_errors() == {"child.aggs": "Row 1: Enter a value."}
    assert form.visible_errors() == {}  # the fresh row of the sub-form is quiet
    assert not sub._error_labels["aggs"].isVisible()
    sub.get_editor("aggs").cell(0, "func").set_value("mean")  # edited: not fresh
    assert form.visible_errors() == {"child.aggs": "Row 1: Enter a value."}
    assert sub._error_labels["aggs"].isVisible()


def test_hiding_resets_in_a_nested_form(qtbot):
    class Outer(pydantic.BaseModel):
        cluster: Clustering = pydantic.Field(default_factory=Clustering)

    form = pf.PydanticForm(Outer, debounce_ms=0)
    qtbot.addWidget(form)
    sub = form.get_editor("cluster").form
    sub.get_editor("label").set_value("")
    assert "cluster.label" in form.get_errors()
    sub.get_editor("algorithm").set_value("dbscan")
    assert form.get_errors() == {}
    assert sub.get_raw_value()["label"] == "cluster"


def test_hiding_does_not_announce_the_hidden_error(qtbot):
    form = pf.PydanticForm(Clustering, debounce_ms=200)
    qtbot.addWidget(form)
    errors = []
    form.errors_changed.connect(errors.append)
    form.get_editor("label").set_value("")  # validation pending
    form.get_editor("algorithm").set_value("dbscan")
    assert form.get_value() is not None
    assert errors == []


def test_empty_texts_are_not_translated(qtbot):
    def gettext(text):
        assert text, "gettext('') returns the catalog header"
        return text

    form = pf.PydanticForm(Grouping, debounce_ms=0, translate=gettext)
    qtbot.addWidget(form)
    assert form.get_editor("aggs").cell(0, "column").placeholderText() == ""


def test_row_editor_edge_cases(qtbot):
    class Tagged(pydantic.BaseModel):
        tag: str | None = pydantic.Field(None, json_schema_extra={"choices": ["a", "b"]})

    class Note(pydantic.BaseModel):
        text: str | None = "x"

    assert pf.simple_item_model(list[Agg | None]) is None  # no row for None
    assert pf.simple_item_model(list[Tagged]) is None  # a combo box cannot be empty
    rows = pf.ModelListEditor(Note)
    qtbot.addWidget(rows)
    rows.set_value([Note(text=None), Note()])
    assert rows.get_value() == [{"text": None}, {"text": "x"}]
    rows.remove_row(-1)
    assert rows.get_value() == [{"text": None}]
    with pytest.raises(IndexError):
        rows.remove_row(5)


def test_reveal_errors_validates_pending_input(qtbot):
    form = pf.PydanticForm(Required, debounce_ms=10_000, defer_errors=True)
    qtbot.addWidget(form)
    form.reveal_errors()  # never validated before
    assert set(form.visible_errors()) == {"name", "tags"}
    form.get_editor("name").set_value("a")  # validation pending
    form.reveal_errors()
    assert set(form.visible_errors()) == {"tags"}


def test_retranslate_updates_error_texts(qtbot):
    language = {"current": "en"}
    german = {"Enter a value.": "Wert eingeben."}

    def translate(text):
        return german.get(text, text) if language["current"] == "de" else text

    form = pf.PydanticForm(Required, debounce_ms=0, translate=translate)
    qtbot.addWidget(form)
    form.get_value()
    assert form.get_errors()["name"] == "Enter a value."
    language["current"] = "de"
    form.retranslate()
    assert form.get_errors()["name"] == "Wert eingeben."


# --- values which are not edited stay as loaded ----------------------------------


class Extra(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="allow")
    a: int = 1
    rate: float = pydantic.Field(0.5, json_schema_extra={"decimals": 2})


class Row(pydantic.BaseModel):
    name: str = "x"
    rate: float = pydantic.Field(0.5, json_schema_extra={"decimals": 2})
    big: int = 0


class Settings(pydantic.BaseModel):
    title: str
    learning_rate: float
    rounded: float = pydantic.Field(json_schema_extra={"decimals": 2})
    maybe: float | None = pydantic.Field(None, json_schema_extra={"decimals": 2})
    authors: list[str]
    ref: int | str
    word: int | str | None
    password: pydantic.SecretStr
    token: pydantic.SecretBytes | None
    extra: Extra
    rows: list[Row]


def make_settings() -> Settings:
    return Settings(
        title="old",
        learning_rate=1e-05,
        rounded=0.123456,
        maybe=0.123456,
        authors=["Smith, John", "", " x "],
        ref="123",
        word="null",
        password=pydantic.SecretStr("hunter2"),
        token=pydantic.SecretBytes(b"\xff\x00a"),
        extra=Extra(a=1, rate=0.123456, b=2),  # ty: ignore[unknown-argument]
        rows=[Row(rate=0.123456, big=2**40), Row(rate=1e-9)],
    )


def test_unedited_values_stay_as_loaded(qtbot):
    old = make_settings()
    form = pf.PydanticForm(Settings, debounce_ms=0)
    qtbot.addWidget(form)
    form.set_value(old)
    assert form.get_value() == old
    form.get_editor("title").set_value("new")
    assert form.get_value() == old.model_copy(update={"title": "new"})


def test_editing_a_part_keeps_the_rest(qtbot):
    old = make_settings()
    form = pf.PydanticForm(old, debounce_ms=0)
    qtbot.addWidget(form)
    form.get_editor("extra").form.get_editor("a").set_value(5)
    rows = form.get_editor("rows")
    rows.cell(0, "name").set_value("y")
    rows.cell(1, "rate").set_value(0.25)
    new = form.get_value()
    assert new.extra == old.extra.model_copy(update={"a": 5})
    assert new.rows == [Row(name="y", rate=0.123456, big=2**40), Row(rate=0.25)]
    rows.remove_row(0)
    assert form.get_value().rows == [Row(rate=0.25)]


def test_edited_value_replaces_the_loaded_one(qtbot):
    """Also when the editor then shows the same as before the edit."""
    form = pf.PydanticForm(make_settings(), debounce_ms=0)
    qtbot.addWidget(form)
    editor = form.get_editor("rounded")
    editor.set_value(0.5)
    editor.set_value(0.12)
    assert form.get_value().rounded == 0.12  # noqa: PLR2004


def test_loaded_value_is_not_shared(qtbot):
    old = make_settings()
    form = pf.PydanticForm(old, debounce_ms=0)
    qtbot.addWidget(form)
    old.authors.append("later")
    new = form.get_value()
    assert new.authors == ["Smith, John", "", " x "]
    new.authors.clear()
    assert form.get_value().authors == ["Smith, John", "", " x "]


def test_extra_values_of_a_replaced_model(qtbot):
    form = pf.PydanticForm(Extra(a=1, b=2), debounce_ms=0)  # ty: ignore[unknown-argument]
    qtbot.addWidget(form)
    assert form.get_value().model_extra == {"b": 2}
    form.set_value(Extra(a=3))
    assert form.get_value().model_extra == {}


def test_extra_values_of_rows(qtbot):
    class Loose(pydantic.BaseModel):
        model_config = pydantic.ConfigDict(extra="allow")
        a: int = 1

    rows = pf.ModelListEditor(Loose)
    qtbot.addWidget(rows)
    rows.set_value([Loose(a=1, b=2)])  # ty: ignore[unknown-argument]
    assert rows.get_value() == [{"a": 1, "b": 2}]
    rows = pf.ModelListEditor(Row)
    qtbot.addWidget(rows)
    rows.set_value([{"name": "x", "other": 1}])
    assert "other" not in rows.get_value()[0]


def test_invalid_loaded_value_gives_way_to_the_shown_one(qtbot):
    class Model(pydantic.BaseModel):
        low: int = pydantic.Field(0, gt=0)  # the default is out of bounds

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    assert form.get_value() is not None
    assert form.get_value().low == 1


def test_invalid_loaded_value_stays_if_the_shown_one_is_invalid(qtbot):
    class Model(pydantic.BaseModel):
        limit: float = 1.0
        value: float = pydantic.Field(0.123456, json_schema_extra={"decimals": 2})

        @pydantic.field_validator("value")
        @classmethod
        def check(cls, value: float, info: pydantic.ValidationInfo) -> float:
            if value > info.data["limit"]:
                msg = "too large"
                raise ValueError(msg)
            return value

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    form.get_editor("limit").set_value(0)
    assert form.get_value() is None
    form.get_editor("limit").set_value(1)
    assert form.get_value().value == 0.123456  # noqa: PLR2004


def test_secret_editor(qtbot):
    form = pf.PydanticForm(make_settings(), debounce_ms=0)
    qtbot.addWidget(form)
    editor = form.get_editor("password")
    assert editor.echoMode() == widgets.QLineEdit.EchoMode.Password
    assert editor.text() == "hunter2"
    qtbot.keyClicks(editor, "3")
    assert form.get_value().password.get_secret_value() == "hunter23"
    token = form.get_editor("token").editor
    assert token.text() == ""  # no valid text
    assert form.get_value().token.get_secret_value() == b"\xff\x00a"
    token.insert("é")  # keyClicks() takes ASCII only
    assert form.get_value().token.get_secret_value() == "é".encode()


def test_union_text_like_json_stays_text(qtbot):
    form = pf.PydanticForm(make_settings(), debounce_ms=0)
    qtbot.addWidget(form)
    editor = form.get_editor("ref").lineedit
    assert editor.text() == '"123"'
    editor.set_text('"1234"')
    assert form.get_value().ref == "1234"
    editor.set_text("1234")
    assert form.get_value().ref == 1234  # noqa: PLR2004


def test_float_editor_decimals_follow_the_value(qtbot):
    class Model(pydantic.BaseModel):
        rate: float = pydantic.Field(0.5, gt=0, lt=1)

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    editor = form.get_editor("rate")
    assert editor.decimals() == pf.DEFAULT_DECIMALS
    form.set_value(Model(rate=1.5e-07))
    assert editor.value() == pytest.approx(1.5e-07, abs=0)
    form.set_value(Model(rate=0.5))
    assert editor.decimals() == pf.DEFAULT_DECIMALS


def test_large_int_editor(qtbot):
    class Event(pydantic.BaseModel):
        timestamp_ms: int = 1_700_000_000_000
        bounded: int = pydantic.Field(0, ge=-(2**40))
        plain: int
        maybe: int | None = None

    form = pf.PydanticForm(Event, debounce_ms=0)
    qtbot.addWidget(form)
    assert isinstance(form.get_editor("timestamp_ms"), pf.LargeIntEditor)
    assert isinstance(form.get_editor("bounded"), pf.LargeIntEditor)
    assert isinstance(form.get_editor("plain"), widgets.SpinBox)
    event = Event(plain=2**50, maybe=-(2**50))
    form.set_value(event)
    assert form.get_value() == event
    edited = []
    form.field_edited.connect(edited.append)
    editor = form.get_editor("plain")
    editor.selectAll()
    qtbot.keyClicks(editor, "-12x")
    form.get_editor("maybe").editor.set_value(2**45)
    assert set(edited) == {"plain", "maybe"}
    assert form.get_value() == Event(plain=-12, maybe=2**45)
    editor.clear()
    assert form.get_value() is None
    assert form.get_errors() == {"plain": pf.EMPTY_VALUE_MESSAGE}


def test_result_is_not_shared(qtbot):
    class Item(pydantic.BaseModel):
        tags: dict[str, Any] = pydantic.Field({})

    class Rows(pydantic.BaseModel):
        model_config = pydantic.ConfigDict(extra="allow")
        n: int = 1

    class Model(pydantic.BaseModel):
        items: list[Item] = pydantic.Field([Item(tags={"a": [1]})])
        anything: Any = pydantic.Field({"k": [1]})
        rows: list[Rows] = pydantic.Field([Rows(more=[1])])  # ty: ignore[unknown-argument]
        hidden: Any = pydantic.Field({"k": [1]}, json_schema_extra={"hidden": True})

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    result = form.get_value()
    result.items[0].tags["a"].append(2)
    result.anything["k"].append(2)
    result.rows[0].model_extra["more"].append(2)
    result.hidden["k"].append(2)
    assert form.get_value() == Model()


def test_section_counts_values_written_differently_as_default(qtbot):
    class Item(pydantic.BaseModel):
        name: str = "n"
        data: dict[str, int] = pydantic.Field({})

    class Sub(pydantic.BaseModel):
        a: int = 1

    class Nested(pydantic.BaseModel):
        sub: Sub = Sub()
        items: list[Item] = pydantic.Field([Item()])

    class Model(pydantic.BaseModel):
        out: pathlib.Path = pydantic.Field(
            pathlib.Path("a"), json_schema_extra={"section": "S"}
        )
        flag: bool = pydantic.Field(True, json_schema_extra={"section": "S"})
        nested: Nested = pydantic.Field(Nested(), json_schema_extra={"section": "S"})

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    section = form.get_section("S")
    for value in (Model(), {"out": "a", "flag": 1}, Model().model_dump(mode="json")):
        form.set_value(value)
        assert section.get_modified_count() == 0
        assert not section.is_expanded()
    form.set_value({"out": "b"})
    assert section.get_modified_count() == 1
    assert section.is_expanded()


def test_condition_of_a_value_written_differently(qtbot):
    class Model(pydantic.BaseModel):
        on: bool = False
        extra: int = pydantic.Field(3, json_schema_extra={"when": {"on": [True]}})

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    form.set_value({"on": 1})
    assert form.is_field_shown("extra")
    form.set_value({"on": 0})
    assert not form.is_field_shown("extra")


def test_undone_edit_gives_the_loaded_value_back(qtbot):
    class Model(pydantic.BaseModel):
        cols: tuple[str, ...] = ("a", "b")
        path: pathlib.Path = pathlib.Path("a")

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    form.set_value({"path": "a"})
    before = form.get_raw_value()
    editor = form.get_editor("cols").editor
    qtbot.keyClicks(editor, ", c")
    form.get_editor("path").set_value(pathlib.Path("b"))
    assert form.get_value() == Model(cols=("a", "b", "c"), path=pathlib.Path("b"))
    for _ in range(3):
        qtbot.keyClick(editor, constants.Key.Key_Backspace)
    form.get_editor("path").set_value(pathlib.Path("a"))
    assert form.get_raw_value() == before


def test_float_editor_keeps_the_decimals_of_the_application(qtbot):
    class Model(pydantic.BaseModel):
        rate: float = 0.1

    form = pf.PydanticForm(Model, debounce_ms=0)
    qtbot.addWidget(form)
    editor = form.get_editor("rate")
    editor.setDecimals(2)
    form.set_value(Model(rate=0.123))
    assert editor.decimals() == 2  # noqa: PLR2004
    assert form.get_value() == Model(rate=0.123)
