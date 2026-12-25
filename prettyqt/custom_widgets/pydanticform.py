"""Forms generated from pydantic v2 models.

`PydanticForm` builds one editor widget per field of a pydantic `BaseModel`,
validates the edited values with the model and shows validation errors inline.
`PydanticDialog` wraps a form in a dialog with OK / Cancel buttons.

Widget selection and UI hints come from the field's `json_schema_extra`:

- `widget`: editor override: `"line_edit"`, `"text_edit"`, `"spin_box"`,
  `"check_box"`, `"combo_box"`, `"file"`, `"directory"`, `"list"`, `"json"`, or the
  name of a factory passed via `widget_factories` (e.g. a column chooser)
- `placeholder`: placeholder text for text / list / json editors
- `multiline`: multi-line editor for `str`, one item per line for `list[str]`
- `step`: single step of spin boxes
- `decimals`: decimals of float spin boxes (default 4, more if the loaded value has more)
- `prefix` / `suffix`: prefix / suffix text of spin boxes (e.g. a unit)
- `mapping`: `{value: label}` or `[[value, label], ...]`: combo box with these values
  and labels
- `choices`: list of allowed values, or `[[value, label], ...]` pairs (JSON-serializable):
  combo box
- `editable`: combo box (from `mapping` / `choices`) also accepts free text; cleared
  text is `None` if `None` is one of the choices (else `""`, see `empty_as_none`)
- `optional_checkbox`: set to `False` to omit the `OptionalEditor` check box for
  `X | None` fields (combo boxes whose choices include `None`, spin boxes with
  `none_text`, string lists and editable combo boxes with `empty_as_none`, and
  custom editors with `handles_none = True` omit it automatically)
- `none_text`: `specialValueText` for `int | None` spin boxes (minimum represents `None`)
- `empty_as_none`: treat empty input in `list[str] | None` (`StringListEditor`) and
  cleared text in an editable combo box of an `X | None` field as `None`
- `section`: group the field into a collapsible section with this title (shows a
  modified-count badge and auto-expands on non-default values or validation errors)
- `section_expanded`: start the field's section expanded (default `False`)
- `file_mode` / `mode` / `extensions`: passed to `FileChooserButton` (`Path` fields)
- `readonly`: editor is disabled
- `hidden`: no editor; the value is kept from `set_value()` or the default
- `when`: `{field: [values]}`: the field's row is shown only while each of these
  fields holds one of the values (a single value instead of the list works too);
  hiding a non-required field whose value is invalid resets it to its default
- `placeholder_format` (fields of a row of a `list[Model]` editor): placeholder of an
  empty text cell, formatted with the row's other cells (`"{column}_{func}"`)

Hint values end up in the model's JSON schema, so keep them JSON-serializable.

`list[Model]` fields whose model has only simple fields (`str`, `int`, `float`,
`bool`, `Literal`, `Enum`, `str | None`) get a `ModelListEditor`: one row of cell
editors per item, a header with the field titles, "Add row" and a remove button per
row. A cell whose field has a `widget` hint naming one of the `widget_factories` gets
that factory's editor.

Translation: pass `translate` (e.g. a gettext function) to translate field titles,
descriptions, placeholders, prefixes / suffixes, `none_text`, `mapping` / paired
`choices` labels, section titles, the optional check-box tooltip, the row editor's
texts and the error messages; they can then be marked as msgids (`N_()`;
`MESSAGES` lists the form's own ones). `retranslate()` re-applies it after a language
change.

Errors: each field shows one plain message below it (`error_text()`: "Enter a whole
number.", "Enter 1 or more.", "Row 2: Enter a value."; override it for own wordings).
A union-typed field (`int | str`) gets the most relevant of its members' errors (not
one line per member). Model-level errors, and errors of fields without a visible
editor ("Name: Enter a value."), show at the bottom of the form. With
`defer_errors=True` a field shows its error only once the user edited it (or after
`reveal_errors()`); `get_errors()` always has all of them, `visible_errors()` the shown
ones.

Values the user does not edit stay as they were loaded, also when their editor can't
show them exactly (rounded floats, list items with commas, ...).

All widget code runs on the GUI thread; `value_changed` is emitted on the GUI thread.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
import contextlib
import copy
import dataclasses
import decimal
import enum
import functools
import json
import logging
import pathlib
import string
import types
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    Protocol,
    TypeAliasType,
    Union,
    cast,
    get_args,
    get_origin,
)

import annotated_types
import pydantic
from pydantic.fields import FieldInfo
import pydantic_core

from prettyqt import core, custom_widgets, gui, widgets


if TYPE_CHECKING:
    from pydantic_core import ErrorDetails

    class _Editor(Protocol):
        value_changed: Any

        def get_value(self) -> Any: ...
        def set_value(self, value: Any) -> None: ...


logger = logging.getLogger(__name__)

ROOT_KEY = "__root__"
DEFAULT_DECIMALS = 4
DEFAULT_OPTIONAL_TOOLTIP = "Set a value"
ERROR_COLOR = "#d32f2f"
STRING_LIST_ORIGINS = (list, tuple, set, frozenset, Sequence)
LIST_MIN_ROWS = 3
LIST_MAX_ROWS = 8
"""Rows a list editor shows without scrolling: it grows with its rows up to the max."""
LIST_MIN_WIDTH = 200
"""Minimum width of list editors: in a narrow form their label goes above them."""

# Texts of the form (msgids, passed through `translate`). Placeholders in braces.
EMPTY_VALUE_MESSAGE = "Enter a value."
"""Error shown at an empty field which needs a value."""
EMPTY_CHOICE_MESSAGE = "Choose a value."
"""Error shown at an empty combo box which needs a value."""
ROW_MESSAGE = "Row {row}: {message}"
"""Error of one row of a `ModelListEditor` (`row` counts from 1)."""
FIELD_MESSAGE = "{field}: {message}"
"""Error of a field shown away from it (bottom of the form): field title, message."""
ADD_ROW_TEXT = "Add row"
ADD_ROW_TOOLTIP = "Add a row"
REMOVE_ROW_TOOLTIP = "Remove this row"
ERROR_MESSAGES: dict[str, str] = {
    "int_type": "Enter a whole number.",
    "int_parsing": "Enter a whole number.",
    "int_from_float": "Enter a whole number.",
    "float_type": "Enter a number.",
    "float_parsing": "Enter a number.",
    "bool_type": "Choose yes or no.",
    "bool_parsing": "Choose yes or no.",
    "string_type": "Enter text.",
    "literal_error": "Choose one of the offered values.",
    "enum": "Choose one of the offered values.",
    "json_invalid": "Enter valid JSON.",
    "date_parsing": "Enter a date.",
    "date_from_datetime_parsing": "Enter a date.",
    "datetime_parsing": "Enter a date and time.",
    "datetime_from_date_parsing": "Enter a date and time.",
    "time_parsing": "Enter a time.",
    "greater_than": "Enter a value greater than {limit}.",
    "greater_than_equal": "Enter {limit} or more.",
    "less_than": "Enter a value less than {limit}.",
    "less_than_equal": "Enter {limit} or less.",
    "multiple_of": "Enter a multiple of {limit}.",
    "string_too_short": "Enter at least {count} characters.",
    "string_too_long": "Enter at most {count} characters.",
    "too_short": "Enter at least {count} values.",
    "too_long": "Enter at most {count} values.",
}
"""Error texts by pydantic error type; `limit`: the bound, `count`: the length."""
LIST_MESSAGES: dict[str, dict[str, str]] = {
    "rows": {
        "empty": "Add at least one row.",
        "too_short": "Add at least {count} rows.",
        "too_long": "Add at most {count} rows.",
    },
    "choices": {
        "empty": "Choose at least one value.",
        "too_short": "Choose at least {count} values.",
        "too_long": "Choose at most {count} values.",
    },
    "values": {
        "empty": "Enter at least one value.",
        "too_short": "Enter at least {count} values.",
        "too_long": "Enter at most {count} values.",
    },
}
"""Length errors of list editors: rows (`ModelListEditor`), choices (checkable list),
values (anything else)."""
MESSAGES: tuple[str, ...] = tuple(
    dict.fromkeys([
        DEFAULT_OPTIONAL_TOOLTIP,
        EMPTY_VALUE_MESSAGE,
        EMPTY_CHOICE_MESSAGE,
        ROW_MESSAGE,
        FIELD_MESSAGE,
        ADD_ROW_TEXT,
        ADD_ROW_TOOLTIP,
        REMOVE_ROW_TOOLTIP,
        *ERROR_MESSAGES.values(),
        *(text for texts in LIST_MESSAGES.values() for text in texts.values()),
    ])
)
"""Every fixed text of the form passed through `translate` (for a message catalog)."""
_BOUND_KEYS = {
    "greater_than": "gt",
    "greater_than_equal": "ge",
    "less_than": "lt",
    "less_than_equal": "le",
    "multiple_of": "multiple_of",
}
_LENGTH_KEYS = {
    "too_short": "min_length",
    "string_too_short": "min_length",
    "too_long": "max_length",
    "string_too_long": "max_length",
}
_VALIDATOR_PREFIXES = ("Value error, ", "Assertion failed, ")

# Factory for custom editors: `(field_name, field_info, hints) -> widget`.
#
# The widget must provide `get_value()`, `set_value(value)` and a `value_changed` signal.
WidgetFactory = Callable[[str, FieldInfo, Mapping[str, Any]], widgets.QWidget]

# Translation function for user-visible texts (msgid -> translated text).
Translator = Callable[[str], str]


@dataclasses.dataclass(frozen=True)
class FieldSpec:
    """Resolved type information of a model field."""

    name: str
    info: FieldInfo
    annotation: Any
    optional: bool
    metadata: tuple[Any, ...]
    hints: Mapping[str, Any]


def _get_hints(info: FieldInfo) -> dict[str, Any]:
    extra = info.json_schema_extra
    return dict(extra) if isinstance(extra, Mapping) else {}


def _value_equals(a: Any, b: Any) -> bool:
    """Compare values without conflating `bool` with `int` (`0 == False`, `1 == True`)."""
    if a is b:
        return True
    if isinstance(a, bool) is not isinstance(b, bool):
        return False
    return bool(a == b)


def _is_default_value(current: Any, default: Any) -> bool:
    """Compare an editor's raw value against a field's default value."""
    if isinstance(default, pydantic.BaseModel) and isinstance(current, Mapping):
        return dict(current) in (default.model_dump(), dict(default))
    return _value_equals(current, default)


def _is_unchanged(current: Any, shown: Any) -> bool:
    """Whether an editor still returns what it returned right after loading."""
    try:
        return _value_equals(current, shown)
    except TypeError, ValueError:  # e.g. arrays: no single truth value
        return False


def _snapshot(value: Any) -> Any:
    """A copy of a loaded container: the form must not share it with the caller."""
    if not (
        isinstance(value, pydantic.BaseModel | list | tuple | dict | set)
        or dataclasses.is_dataclass(value)
    ):
        return value
    try:
        return copy.deepcopy(value)
    except Exception:  # noqa: BLE001
        return value


@functools.lru_cache(maxsize=1024)
def _field_model(model: type[pydantic.BaseModel], name: str) -> type[pydantic.BaseModel]:
    """A model with nothing but the field `name` of `model` (as `value`)."""
    info = model.model_fields[name]
    definition: Any = (info.annotation, copy.copy(info))
    config = pydantic.ConfigDict(**model.model_config)
    return pydantic.create_model("Field", __config__=config, value=definition)


def _is_same_value(model: type[pydantic.BaseModel], name: str, a: Any, b: Any) -> bool:
    """Whether two raw values of a field stand for the same (`"/a"` and `Path("/a")`)."""
    if _is_unchanged(a, b):
        return True
    try:
        field_model = _field_model(model, name)
        a, b = (field_model.model_validate({"value": v}, by_name=True) for v in (a, b))
    except Exception:  # noqa: BLE001  # invalid, or an error of the field's own validator
        return False
    return _is_unchanged(a, b)


def _is_large_int(value: Any) -> bool:
    """Whether an int does not fit into a `QSpinBox` (32 bit)."""
    return isinstance(value, int) and abs(value) > widgets.spinbox.MAX_VAL


def _unwrap_annotated(annotation: Any) -> tuple[Any, tuple[Any, ...]]:
    metadata: list[Any] = []
    seen: set[int] = set()
    while True:
        if isinstance(annotation, TypeAliasType):
            if id(annotation) in seen:
                break
            seen.add(id(annotation))
            annotation = annotation.__value__
        elif get_origin(annotation) is Annotated:
            annotation, *meta = get_args(annotation)
            for m in meta:
                if isinstance(m, FieldInfo):
                    metadata.extend(m.metadata)
                else:
                    metadata.append(m)
        else:
            break
    return annotation, tuple(metadata)


def _error_relevance(error: ErrorDetails) -> tuple[bool, int]:
    """Sort key of the errors of one field: the most relevant one comes first.

    A wrong type (`int_type`, `list_type`) is the least telling; a value of the right
    shape which fails deeper down (a list item, a constraint, parsing) is more so.
    """
    return error["type"].endswith("_type"), -len(error["loc"])


def _is_union(annotation: Any) -> bool:
    return get_origin(annotation) in (Union, types.UnionType)


def resolve_field(name: str, info: FieldInfo) -> FieldSpec:
    """Resolve the editable type of a field (strips `Optional`, `Annotated`, aliases)."""
    annotation, metadata = _unwrap_annotated(info.annotation)
    optional = False
    while _is_union(annotation):
        raw_args = get_args(annotation)
        args = []
        had_none = False
        for a in raw_args:
            unwrapped_a, _ = _unwrap_annotated(a)
            if unwrapped_a is types.NoneType:
                had_none = True
            else:
                args.append(a)
        optional = optional or had_none
        if len(args) == 1:
            annotation, inner_meta = _unwrap_annotated(args[0])
            metadata += inner_meta
        else:
            if args:
                annotation = Union[tuple(args)]  # noqa: UP007
            break
    return FieldSpec(
        name=name,
        info=info,
        annotation=annotation,
        optional=optional,
        metadata=(*info.metadata, *metadata),
        hints=_get_hints(info),
    )


def _is_model(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, pydantic.BaseModel)


def _choices_for(annotation: Any) -> list[tuple[str, Any]] | None:
    annotation, _ = _unwrap_annotated(annotation)
    if get_origin(annotation) is Literal:
        return [(str(v), v) for v in get_args(annotation)]
    if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
        return [(m.name, m) for m in annotation]
    return None


def _parse_choice_hints(
    hints: Mapping[str, Any],
) -> tuple[list[tuple[str, Any]], bool] | None:
    """Parse `mapping` / `choices` hints into `([(label, value), ...], translatable)`."""
    if "mapping" in hints:
        raw = hints["mapping"]
        if isinstance(raw, Mapping):
            return [(str(label), value) for value, label in raw.items()], True
        if isinstance(raw, Sequence) and not isinstance(raw, str | bytes):
            return [(str(label), value) for value, label in raw], True
    if "choices" in hints:
        raw = hints["choices"]
        if isinstance(raw, Sequence) and not isinstance(raw, str | bytes):
            if raw and all(
                isinstance(item, list | tuple)
                and len(item) == 2  # noqa: PLR2004
                and isinstance(item[1], str)
                for item in raw
            ):
                return [(label, value) for value, label in raw], True
            return [(str(v), v) for v in raw], False
    return None


def _bounds(metadata: Sequence[Any], is_int: bool, decimals: int):
    """Return (minimum, maximum, multiple_of) from annotated_types constraints."""
    tiny = 1 if is_int else 10**-decimals
    minimum = maximum = multiple = None
    for m in metadata:
        match m:
            case annotated_types.Ge(ge=v):
                minimum = v
            case annotated_types.Gt(gt=v):
                minimum = v + tiny  # type: ignore[operator]
            case annotated_types.Le(le=v):
                maximum = v
            case annotated_types.Lt(lt=v):
                maximum = v - tiny  # type: ignore[operator]
            case annotated_types.MultipleOf(multiple_of=v):
                multiple = v
            case annotated_types.Interval():
                sub = [
                    annotated_types.Ge(m.ge) if m.ge is not None else None,
                    annotated_types.Gt(m.gt) if m.gt is not None else None,
                    annotated_types.Le(m.le) if m.le is not None else None,
                    annotated_types.Lt(m.lt) if m.lt is not None else None,
                ]
                lo, hi, _ = _bounds([s for s in sub if s], is_int, decimals)
                minimum = lo if lo is not None else minimum
                maximum = hi if hi is not None else maximum
    return minimum, maximum, multiple


def _max_length(metadata: Sequence[Any]) -> int | None:
    for m in metadata:
        if isinstance(m, annotated_types.MaxLen):
            return m.max_length
    return None


def _min_length(metadata: Sequence[Any]) -> int:
    for m in metadata:
        if isinstance(m, annotated_types.MinLen):
            return int(m.min_length)
    return 0


def is_empty_error(error: Mapping[str, Any]) -> bool:
    """Whether a pydantic error is about a value that was not given (None, left out).

    `missing`, or a None input failing a type / choice check. Not `none_required`
    (a value where None is wanted).
    """
    kind = str(error.get("type", ""))
    if kind == "missing":
        return True
    return error.get("input") is None and (
        kind.endswith("_type") or kind in ("literal_error", "enum")
    )


def fit_rows(
    view: widgets.QAbstractItemView,
    rows: int,
    *,
    min_rows: int = LIST_MIN_ROWS,
    max_rows: int = LIST_MAX_ROWS,
    extra: int = 0,
):
    """Fix the height of `view` to show `rows` rows, between `min_rows` and `max_rows`.

    A short list then needs no scroll bar of its own inside a scrolling form, a long
    one scrolls from `max_rows` on. `extra`: height of a header or the like.
    """
    shown = min(max(rows, min_rows), max_rows)
    row = view.sizeHintForRow(0) if rows else -1
    if row <= 0:
        row = view.fontMetrics().height() + 6
    view.setFixedHeight(row * shown + 2 * view.frameWidth() + extra)


def _strip_annotation(annotation: Any) -> Any:
    """`annotation` without `Annotated`, aliases and `| None`."""
    while True:
        annotation, _ = _unwrap_annotated(annotation)
        if not _is_union(annotation):
            return annotation
        args = [
            a
            for a in get_args(annotation)
            if _unwrap_annotated(a)[0] is not types.NoneType
        ]
        if len(args) != 1:
            return annotation
        annotation = args[0]


def _is_simple_cell(spec: FieldSpec) -> bool:
    """A field a row cell can edit; only plain text cells can be empty (`str | None`)."""
    annotation = spec.annotation
    if spec.optional:
        return (
            annotation is str
            and not spec.info.examples
            and _parse_choice_hints(spec.hints) is None
        )
    return (
        annotation in (str, int, float, bool)
        or get_origin(annotation) is Literal
        or (isinstance(annotation, type) and issubclass(annotation, enum.Enum))
    )


def simple_item_model(annotation: Any) -> type[pydantic.BaseModel] | None:
    """The item model of a `list[Model]` annotation whose fields are all simple.

    Simple: `str`, `int`, `float`, `bool`, `Literal`, `Enum` and `str | None` (an
    empty text cell). Such a list gets a `ModelListEditor`. None for anything else.
    """
    annotation = _strip_annotation(annotation)
    if get_origin(annotation) is not list or not (args := get_args(annotation)):
        return None
    item, _ = _unwrap_annotated(args[0])  # `Model | None` items: no rows (no None row)
    if not _is_model(item):
        return None
    specs = [resolve_field(name, info) for name, info in item.model_fields.items()]
    return item if specs and all(_is_simple_cell(spec) for spec in specs) else None


# ---------------------------------------------------------------------------
# Editors. Each provides get_value(), set_value() and a value_changed signal.
# ---------------------------------------------------------------------------


class ChoiceEditor(widgets.ComboBox):
    """Combo box over a fixed list of Python values (Literal / Enum / mapping).

    Editable, it returns free text as typed; cleared text is `None` when `None` is
    one of the choices or with `empty_as_none` (else `""`).
    """

    value_changed = core.Signal(object)

    def __init__(
        self,
        choices: Sequence[tuple[str, Any]],
        editable: bool = False,
        *,
        empty_as_none: bool = False,
    ):
        super().__init__()
        self._values: list[Any] = []
        for label, value in choices:
            self._values.append(value)
            self.addItem(label)
        self._empty_as_none = empty_as_none
        self.handles_none = any(v is None for v in self._values) or (
            editable and empty_as_none
        )
        if editable:
            self.set_editable(True)
            self.set_insert_policy("no_insert")
            self.editTextChanged.connect(
                lambda _: self.value_changed.emit(self.get_value())
            )

    def _index_changed(self, index: int):
        self.value_changed.emit(self.get_value())

    def set_labels(self, labels: Sequence[str]):
        """Replace the item labels (same order as the choices); keeps the value."""
        idx = self.currentIndex()
        editable = self.isEditable()
        prev_text = self.currentText() if editable else ""
        matched_item = (
            editable and 0 <= idx < self.count() and prev_text == self.itemText(idx)
        )
        with self.signals_blocked():
            for i, label in enumerate(labels):
                self.setItemText(i, label)
            if editable:
                if matched_item:
                    self.setEditText(self.itemText(idx))
                elif prev_text != self.currentText():
                    self.setEditText(prev_text)

    def get_value(self) -> Any:
        idx = self.currentIndex()
        if self.isEditable() and (idx < 0 or self.currentText() != self.itemText(idx)):
            if not (text := self.currentText()) and (
                self._empty_as_none or any(v is None for v in self._values)
            ):
                return None
            return text
        return self._values[idx] if 0 <= idx < len(self._values) else None

    def set_value(self, value: Any):
        for i, v in enumerate(self._values):
            if _value_equals(v, value):
                self.setCurrentIndex(i)
                if self.isEditable() and self.currentText() != self.itemText(i):
                    self.setEditText(self.itemText(i))
                return
        if self.isEditable() and value is not None:
            with self.signals_blocked():
                self.setCurrentIndex(-1)
            self.setEditText(str(value))
        else:
            self.setCurrentIndex(-1)


class MultiChoiceEditor(widgets.ListWidget):
    """Checkable list for `list[Literal[...]]` / `list[Enum]` fields."""

    value_changed = core.Signal(object)

    def __init__(self, choices: Sequence[tuple[str, Any]]):
        super().__init__()
        self._values = [v for _, v in choices]
        for label, _ in choices:
            item = widgets.ListWidgetItem(label)
            item.setFlags(item.flags() | core.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(core.Qt.CheckState.Unchecked)
            self.addItem(item)
        self.setMinimumWidth(LIST_MIN_WIDTH)
        self.set_size_policy("expanding", "fixed")
        fit_rows(self, len(self._values), min_rows=1)
        self.itemChanged.connect(lambda _: self.value_changed.emit(self.get_value()))

    def get_value(self) -> list[Any]:
        return [
            v
            for i, v in enumerate(self._values)
            if self.item(i).checkState() == core.Qt.CheckState.Checked
        ]

    def set_value(self, value: Sequence[Any] | None):
        value = list(value or [])
        with self.signals_blocked():
            for i, v in enumerate(self._values):
                state = (
                    core.Qt.CheckState.Checked
                    if any(_value_equals(v, item) for item in value)
                    else core.Qt.CheckState.Unchecked
                )
                self.item(i).setCheckState(state)
        self.value_changed.emit(self.get_value())


class NullableSpinBox(widgets.AbstractSpinBoxMixin, widgets.QSpinBox):
    """Integer spin box whose minimum value represents `None` via `specialValueText`."""

    value_changed = core.Signal(object)
    handles_none = True

    def __init__(self, none_text: str = "", **kwargs: Any):
        super().__init__(maximum=widgets.spinbox.MAX_VAL, **kwargs)
        self.setSpecialValueText(none_text)
        self.valueChanged.connect(lambda _: self.value_changed.emit(self.get_value()))

    def set_range(self, start: int | None, end: int | None):
        self.setMinimum(-widgets.spinbox.MAX_VAL if start is None else start)
        self.setMaximum(widgets.spinbox.MAX_VAL if end is None else end)

    def get_value(self) -> int | None:
        val = self.value()
        return None if val == self.minimum() else val

    def set_value(self, value: int | None):
        self.setValue(self.minimum() if value is None else value)


class FloatSpinBox(widgets.DoubleSpinBox):
    """Float spin box with as many decimals as the value set needs.

    The number is fixed once the application calls `setDecimals()`.
    """

    def __init__(self, metadata: Sequence[Any] = ()):
        super().__init__()
        self._metadata = metadata
        self._fit_decimals(DEFAULT_DECIMALS)
        self._fixed_decimals = False

    def setDecimals(self, decimals: int):
        self._fixed_decimals = True
        super().setDecimals(decimals)

    def _fit_decimals(self, decimals: int):
        super().setDecimals(decimals)
        minimum, maximum, _ = _bounds(self._metadata, is_int=False, decimals=decimals)
        self.set_range(minimum, maximum)

    def set_value(self, value: float):
        exponent = decimal.Decimal(repr(float(value))).as_tuple().exponent
        if isinstance(exponent, int) and not self._fixed_decimals:  # int: not NaN / inf
            self._fit_decimals(max(DEFAULT_DECIMALS, -exponent))
        super().set_value(value)


class LargeIntEditor(widgets.LineEdit):
    """Line edit for integers beyond the 32 bit of a spin box; empty is None."""

    value_changed = core.Signal(object)
    handles_none = False

    def __init__(self):
        super().__init__()
        pattern = core.QRegularExpression("-?[0-9]*")
        self.setValidator(gui.QRegularExpressionValidator(pattern, self))

    def get_value(self) -> int | None:
        text = self.text()
        return int(text) if text.strip("-") else None

    def set_value(self, value: int | None):
        self.setText("" if value is None else str(value))


class SecretEditor(widgets.LineEdit):
    """Password line edit for `SecretStr` / `SecretBytes`."""

    value_changed = core.Signal(object)

    def __init__(self, secret_type: type[pydantic.SecretStr | pydantic.SecretBytes]):
        super().__init__()
        self._secret_type = secret_type
        self.setEchoMode(widgets.QLineEdit.EchoMode.Password)

    def get_value(self) -> pydantic.SecretStr | pydantic.SecretBytes:
        text = self.text()
        if issubclass(self._secret_type, pydantic.SecretBytes):
            return self._secret_type(text.encode())
        return self._secret_type(text)

    def set_value(self, value: Any):
        if isinstance(value, pydantic.SecretStr | pydantic.SecretBytes):
            value = value.get_secret_value()
        if isinstance(value, bytes):
            try:
                value = value.decode()
            except UnicodeDecodeError:  # no text: shown empty, input replaces it
                value = ""
        self.setText("" if value is None else str(value))


class StringListEditor(widgets.Widget):
    """Editor for `list[str]`: comma-separated line edit, or one item per line."""

    value_changed = core.Signal(object)

    def __init__(
        self,
        multiline: bool = False,
        placeholder: str = "",
        *,
        empty_as_none: bool = False,
    ):
        super().__init__()
        layout = self.set_layout("horizontal", margin=0)
        self._multiline = multiline
        self._empty_as_none = empty_as_none
        self.handles_none = empty_as_none
        self.editor = widgets.PlainTextEdit() if multiline else widgets.LineEdit()
        self.editor.setPlaceholderText(placeholder)
        self.editor.value_changed.connect(
            lambda _: self.value_changed.emit(self.get_value())
        )
        layout.add(self.editor)
        if isinstance(self.editor, widgets.PlainTextEdit):
            self.editor.setMinimumWidth(LIST_MIN_WIDTH)
            doc_layout = self.editor.document().documentLayout()
            doc_layout.documentSizeChanged.connect(self._fit_lines)
            self._fit_lines()

    def _fit_lines(self, *_):
        """One item per line: grow with the lines (`LIST_MIN_ROWS` to `LIST_MAX_ROWS`)."""
        editor = self.editor
        if not isinstance(editor, widgets.PlainTextEdit):
            return
        doc = editor.document()
        # QPlainTextDocumentLayout measures its height in lines (wrapped ones count)
        lines = max(int(doc.documentLayout().documentSize().height()), doc.blockCount())
        shown = min(max(lines, LIST_MIN_ROWS), LIST_MAX_ROWS)
        height = (
            shown * editor.fontMetrics().lineSpacing()
            + 2 * int(doc.documentMargin())
            + 2 * editor.frameWidth()
            + 2
        )
        editor.setFixedHeight(height)

    def get_value(self) -> list[str] | None:
        text = self.editor.get_value()
        parts = text.splitlines() if self._multiline else text.split(",")
        items = [p.strip() for p in parts if p.strip()]
        if not items and self._empty_as_none:
            return None
        return items

    def set_value(self, value: Sequence[Any] | None):
        sep = "\n" if self._multiline else ", "
        self.editor.set_value(sep.join(str(v) for v in value or []))


class JsonEditor(widgets.Widget):
    """Fallback editor: value as JSON (plain text is passed through as string)."""

    value_changed = core.Signal(object)

    def __init__(self, placeholder: str = ""):
        super().__init__()
        layout = self.set_layout("horizontal", margin=0)
        self.lineedit = widgets.LineEdit()
        self.lineedit.setPlaceholderText(placeholder)
        self.lineedit.textChanged.connect(
            lambda _: self.value_changed.emit(self.get_value())
        )
        layout.add(self.lineedit)

    def get_value(self) -> Any:
        text = self.lineedit.text()
        try:
            return json.loads(text)
        except ValueError:
            return text

    def set_value(self, value: Any):
        if isinstance(value, str):
            with contextlib.suppress(ValueError):
                json.loads(value)
                value = json.dumps(value, ensure_ascii=False)  # "123" is no number
            self.lineedit.set_text(value)
        else:
            self.lineedit.set_text(json.dumps(pydantic_core.to_jsonable_python(value)))


class OptionalEditor(widgets.Widget):
    """Check box which enables / disables an inner editor; `None` when unchecked."""

    value_changed = core.Signal(object)

    def __init__(self, editor: widgets.QWidget, tooltip: str = DEFAULT_OPTIONAL_TOOLTIP):
        super().__init__()
        layout = self.set_layout("horizontal", margin=0)
        self.checkbox = widgets.CheckBox()
        self.checkbox.setToolTip(tooltip)
        self.editor = editor
        layout.add(self.checkbox)
        layout.addWidget(editor, 1)
        editor.setEnabled(False)
        self.checkbox.toggled.connect(self._on_toggled)
        cast("_Editor", editor).value_changed.connect(self._on_inner_change)

    def _set_editor(self, editor: widgets.QWidget):
        """Use another inner editor (already in the layout)."""
        self.editor = editor
        cast("_Editor", editor).value_changed.connect(self._on_inner_change)

    def _on_toggled(self, checked: bool):
        self.editor.setEnabled(checked)
        self.value_changed.emit(self.get_value())

    def _on_inner_change(self, *_):
        if self.checkbox.isChecked():
            self.value_changed.emit(self.get_value())

    def get_value(self) -> Any:
        return (
            cast("_Editor", self.editor).get_value()
            if self.checkbox.isChecked()
            else None
        )

    def set_value(self, value: Any):
        if value is not None:
            cast("_Editor", self.editor).set_value(value)
        self.checkbox.setChecked(value is not None)


class CollapsibleSection(widgets.Widget):
    """Collapsible section for grouped form fields with a modified-count badge."""

    toggled = core.Signal(bool)

    def __init__(
        self,
        title: str,
        expanded: bool = False,
        parent: widgets.QWidget | None = None,
    ):
        super().__init__(parent=parent)
        self._title = title
        self._modified_count = 0
        layout = self.set_layout("vertical", margin=0, spacing=4)
        self._button = widgets.ToolButton(
            self,
            checkable=True,
            checked=expanded,
            auto_raise=True,
            arrow_type="down" if expanded else "right",
        )
        self._button.set_style("text_beside_icon")
        self._button.toggled.connect(self._on_toggled)
        layout.addWidget(self._button)

        self._content = widgets.Widget(self)
        self.form_layout = widgets.FormLayout()
        self.form_layout.set_field_growth_policy("all_non_fixed_fields_grow")
        self.form_layout.set_row_wrap_policy("wrap_long")
        self.form_layout.setContentsMargins(12, 4, 0, 4)
        self._content.setLayout(self.form_layout)
        self._content.setVisible(expanded)
        layout.addWidget(self._content)
        self._refresh_button_text()

    def _on_toggled(self, expanded: bool):
        self._button.set_arrow_type("down" if expanded else "right")
        self._content.setVisible(expanded)
        self.toggled.emit(expanded)

    def _refresh_button_text(self):
        text = (
            f"{self._title} ({self._modified_count})"
            if self._modified_count
            else self._title
        )
        self._button.setText(text)

    def is_expanded(self) -> bool:
        return self._button.isChecked()

    def set_expanded(self, expanded: bool):
        self._button.setChecked(expanded)

    def get_modified_count(self) -> int:
        return self._modified_count

    def set_modified_count(self, count: int):
        self._modified_count = count
        self._refresh_button_text()

    def set_title(self, title: str):
        self._title = title
        self._refresh_button_text()


class _LoadedValues:
    """The values loaded into editors, for as long as the user does not edit them.

    An editor can't show every value exactly: a value which was only shown must not
    change.
    """

    def __init__(self, model: type[pydantic.BaseModel]):
        self._model = model
        self._values: dict[str, tuple[Any, Any]] = {}  # name: (loaded, shown)

    def keep(self, name: str, value: Any, editor: widgets.QWidget):
        """Keep the value just set in the editor (if it shows a value for a value)."""
        shown = cast("_Editor", editor).get_value()
        self._values.pop(name, None)
        if (shown is None) == (value is None):
            self._values[name] = (_snapshot(value), shown)

    def on_edit(self, name: str):
        """Forget the value of an edited field: its editor has the value now.

        It only stays if the editor shows it exactly: undoing the edit gives it back.
        """
        entry = self._values.get(name)
        if entry is not None and not _is_same_value(self._model, name, *entry):
            del self._values[name]

    def pop(self, name: str) -> tuple[Any, Any] | None:
        """Forget the value of a field."""
        return self._values.pop(name, None)

    def restore(self, name: str, entry: tuple[Any, Any]):
        self._values[name] = entry

    def differs(self, name: str) -> bool:
        """Whether the editor shows something else than the kept value."""
        entry = self._values.get(name)
        return entry is not None and not _is_unchanged(*entry)

    def current(self, name: str, editor: widgets.QWidget) -> Any:
        """A copy of the kept value of a field, else (edited) the one of its editor."""
        value = cast("_Editor", editor).get_value()
        entry = self._values.get(name)
        if entry is not None and _is_unchanged(value, entry[1]):
            return _snapshot(entry[0])
        return value


class ModelEditor(widgets.GroupBox):
    """Group box holding a sub-form for a nested model field."""

    value_changed = core.Signal(object)

    def __init__(
        self,
        model: type[pydantic.BaseModel],
        title: str = "",
        optional: bool = False,
        widget_factories: Mapping[str, WidgetFactory] | None = None,
        translate: Translator | None = None,
    ):
        super().__init__(title=title)
        self.setCheckable(optional)
        if optional:
            self.setChecked(False)
        layout = self.set_layout("vertical")
        self.form: PydanticForm[Any] = PydanticForm(
            model,
            debounce_ms=0,
            widget_factories=widget_factories,
            translate=translate,
        )
        self.form._auto_validate = False
        self.form.set_margin(0)
        self.form.edited.connect(self._on_change)
        self.toggled.connect(self._on_change)
        layout.add(self.form)

    def _on_change(self, *_):
        self.value_changed.emit(self.get_value())

    def get_value(self) -> dict[str, Any] | None:
        if self.isCheckable() and not self.isChecked():
            return None
        return self.form.get_raw_value()

    def set_value(self, value: pydantic.BaseModel | Mapping[str, Any] | None):
        if self.isCheckable():
            self.setChecked(value is not None)
        if value is not None:
            self.form.set_raw_value(value)


class TextCell(widgets.LineEdit):
    """Line edit of a `ModelListEditor` row; empty is None with `empty_as_none`.

    The row editor sets it for `str | None` fields and required ones (empty is then
    "missing", not a valid `""`).
    """

    value_changed = core.Signal(object)

    def __init__(self, empty_as_none: bool = False):
        super().__init__()
        self._empty_as_none = empty_as_none

    def get_value(self) -> str | None:
        text = self.text()
        return None if self._empty_as_none and not text.strip() else text

    def set_value(self, value: Any):
        self.setText("" if value is None else str(value))


class ModelListEditor(widgets.Widget):
    """Rows of cell editors for a `list[Model]` field whose model has simple fields.

    One row per list item with an editor per field of the item model, a header with
    the field titles, a remove button per row and "Add row" below. `get_value()` is
    the list of the rows' raw values (dicts); the form validates them.

    Cell editors: a `widget` hint naming one of `widget_factories` gets that editor
    (e.g. an application's column chooser); `mapping` / `choices` hints, `Literal` and
    `Enum` a combo box, `str` with `examples` an editable one; `bool` a check box,
    `int` / `float` a spin box; other `str` a `TextCell` (empty: None for `str | None`
    and required fields; `placeholder` / `placeholder_format` hints).

    Rows added empty (the `min_rows` a new list starts with, "Add row") are *fresh*
    until one of their cells is edited (`fresh_rows()`): the form keeps their errors
    quiet until `PydanticForm.reveal_errors()`. At least `min_rows` rows stay.
    """

    value_changed = core.Signal(object)

    def __init__(
        self,
        model: type[pydantic.BaseModel],
        *,
        min_rows: int = 0,
        widget_factories: Mapping[str, WidgetFactory] | None = None,
        translate: Translator | None = None,
        parent: widgets.QWidget | None = None,
    ):
        """Create the editor.

        Args:
            model: the item model
            min_rows: rows a new list starts with, and the rows that cannot be removed
            widget_factories: named editor factories for cells with a `widget` hint
            translate: translation function for titles, tooltips, choice labels,
                       placeholders and the editor's own texts
            parent: parent widget
        """
        super().__init__(parent=parent)
        self.model = model
        self.specs: list[FieldSpec] = [
            resolve_field(name, info) for name, info in model.model_fields.items()
        ]
        self._factories: dict[str, WidgetFactory] = dict(widget_factories or {})
        self._translate = translate
        self._min_rows = min_rows
        self._rows: list[dict[str, widgets.QWidget]] = []
        self._loaded: list[_LoadedValues] = []  # per row
        self._extra: list[dict[str, Any]] = []  # per row: values without a cell
        self._fresh: list[bool] = []
        self._removers: list[widgets.ToolButton] = []
        self._loading = False
        layout = self.set_layout("vertical", margin=0, spacing=4)
        self._grid = widgets.GridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(4)
        self._grid.setVerticalSpacing(4)
        self._headers: list[widgets.Label] = []
        for col, spec in enumerate(self.specs):
            label = widgets.Label(object_name=f"{spec.name}-header")
            label.setEnabled(False)  # muted, like a table header
            self._grid.addWidget(label, 0, col)
            self._grid.setColumnStretch(col, 1)
            self._headers.append(label)
        layout.addLayout(self._grid)
        self.add_button = widgets.ToolButton(object_name="add_row", auto_raise=True)
        self.add_button.set_style("text")
        self.add_button.clicked.connect(self.add_row)
        layout.addWidget(self.add_button, 0, core.Qt.AlignmentFlag.AlignLeft)
        self.set_size_policy("expanding", "fixed")
        self.retranslate()
        self._loading = True
        try:
            for _ in range(min_rows):
                self._append({}, fresh=True)
        finally:
            self._loading = False
        self._update_removers()

    def _tr(self, text: str) -> str:
        # gettext("") returns the catalog's header: never translate an empty text
        return self._translate(text) if self._translate is not None and text else text

    # --- value ------------------------------------------------------------

    def get_value(self) -> list[dict[str, Any]]:
        return [
            {k: _snapshot(v) for k, v in extra.items()} | self._row_value(row, loaded)
            for row, loaded, extra in zip(
                self._rows, self._loaded, self._extra, strict=True
            )
        ]

    def set_value(self, value: Iterable[pydantic.BaseModel | Mapping[str, Any]] | None):
        items = [dict(v) for v in value or []]
        self._loading = True
        try:
            while self._rows:
                self._take_row(len(self._rows) - 1)
            for item in items:
                self._append(item)
        finally:
            self._loading = False
        self._update_removers()
        self.value_changed.emit(self.get_value())

    def row_count(self) -> int:
        return len(self._rows)

    def fresh_rows(self) -> set[int]:
        """Rows (from 0) that were added empty and not edited since."""
        return {i for i, fresh in enumerate(self._fresh) if fresh}

    def cell(self, row: int, field: str) -> widgets.QWidget:
        """Return the editor of `field` in `row` (from 0)."""
        return self._rows[row][field]

    def get_cells(self, field: str) -> list[widgets.QWidget]:
        """Return the editors of `field`, one per row."""
        return [row[field] for row in self._rows]

    # --- rows -------------------------------------------------------------

    def add_row(self):
        """Append an empty row (defaults) and focus its first cell."""
        row = self._append({}, fresh=True)
        self._update_removers()
        self.value_changed.emit(self.get_value())
        if (first := next(iter(row.values()), None)) is not None:
            first.setFocus(core.Qt.FocusReason.OtherFocusReason)

    def remove_row(self, index: int):
        """Remove the row `index` (from 0)."""
        self._take_row(index)
        self._update_removers()
        self.value_changed.emit(self.get_value())

    def _take_row(self, index: int):
        index = range(len(self._rows))[index]  # negative: from the end
        row = self._rows.pop(index)
        del self._loaded[index], self._extra[index], self._fresh[index]
        remover = self._removers.pop(index)
        for widget in [*row.values(), remover]:
            self._grid.removeWidget(widget)
            widget.hide()  # deleted later: must not show at its old place meanwhile
            widget.deleteLater()
        for i in range(index, len(self._rows)):  # move the rows below up
            for col, (name, widget) in enumerate(self._rows[i].items()):
                self._grid.removeWidget(widget)
                self._grid.addWidget(widget, i + 1, col)
                widget.setObjectName(f"{name}-{i}")
            self._grid.removeWidget(self._removers[i])
            self._grid.addWidget(self._removers[i], i + 1, len(self.specs))

    def _append(
        self, item: Mapping[str, Any], *, fresh: bool = False
    ) -> dict[str, widgets.QWidget]:
        index = len(self._rows)
        row: dict[str, widgets.QWidget] = {}
        loaded = _LoadedValues(self.model)
        loading, self._loading = self._loading, True
        try:
            for col, spec in enumerate(self.specs):
                default = (
                    None
                    if spec.info.is_required()
                    else spec.info.get_default(call_default_factory=True)
                )
                value = item.get(spec.name, default)
                editor = self.create_cell(spec)
                if isinstance(editor, widgets.SpinBox) and _is_large_int(value):
                    editor.deleteLater()
                    editor = LargeIntEditor()
                editor.setObjectName(f"{spec.name}-{index}")
                if value is not None or spec.optional:  # cells of `str | None` take None
                    cast("_Editor", editor).set_value(value)
                    if spec.hints.get("widget") not in self._factories:
                        loaded.keep(spec.name, value, editor)
                cast("_Editor", editor).value_changed.connect(
                    functools.partial(self._on_cell_changed, row, spec.name)
                )
                self._grid.addWidget(editor, index + 1, col)
                row[spec.name] = editor
            remover = widgets.ToolButton(object_name="remove_row", auto_raise=True)
            remover.setText("✕")
            remover.setToolTip(self._tr(REMOVE_ROW_TOOLTIP))
            remover.clicked.connect(functools.partial(self._remove, row))
            self._grid.addWidget(remover, index + 1, len(self.specs))
        finally:
            self._loading = loading
        self._rows.append(row)
        self._loaded.append(loaded)
        extra = self.model.model_config.get("extra") == "allow"
        self._extra.append({
            k: _snapshot(v) for k, v in item.items() if extra and k not in row
        })
        self._fresh.append(fresh)
        self._removers.append(remover)
        self._apply_cell_texts(row)
        self._update_placeholders(row)
        return row

    def _remove(self, row: dict[str, widgets.QWidget], *_):
        if row in self._rows:
            self.remove_row(self._rows.index(row))

    def _update_removers(self):
        """At least `min_rows` rows stay: their remove buttons are disabled."""
        can_remove = len(self._rows) > self._min_rows
        for button in self._removers:
            button.setEnabled(can_remove)

    def create_cell(self, spec: FieldSpec) -> widgets.QWidget:  # noqa: PLR0911
        """Create the cell editor of an item field (override to customize)."""
        annotation = spec.annotation
        widget_name = spec.hints.get("widget")
        if widget_name in self._factories:
            return self._factories[widget_name](spec.name, spec.info, spec.hints)
        if (parsed := _parse_choice_hints(spec.hints)) is not None:
            return ChoiceEditor(
                parsed[0],
                editable=spec.hints.get("editable", False),
                empty_as_none=spec.optional and bool(spec.hints.get("empty_as_none")),
            )
        if (choices := _choices_for(annotation)) is not None:
            return ChoiceEditor(choices)
        if annotation is str and spec.info.examples:
            return ChoiceEditor([(str(e), e) for e in spec.info.examples], editable=True)
        if annotation is bool:
            return widgets.CheckBox()
        if annotation is int or annotation is float:
            return PydanticForm._number_editor(spec, is_int=annotation is int)
        return TextCell(empty_as_none=spec.optional or spec.info.is_required())

    @staticmethod
    def _row_value(
        row: Mapping[str, widgets.QWidget], loaded: _LoadedValues | None = None
    ) -> dict[str, Any]:
        if loaded is None:
            return {name: cast("_Editor", e).get_value() for name, e in row.items()}
        return {name: loaded.current(name, e) for name, e in row.items()}

    def _loaded_at(self, loc: tuple[Any, ...]) -> tuple[_LoadedValues, str] | None:
        """Where the loaded value of the cell `(row, field, ...)` is kept."""
        match loc:
            case (int(row), str(name), *_) if row < len(self._rows):
                return self._loaded[row], name
        return None

    def _update_placeholders(self, row: Mapping[str, widgets.QWidget]):
        values = self._row_value(row)
        for spec in self.specs:
            editor = row[spec.name]
            if not isinstance(editor, TextCell):
                continue
            placeholder = self._tr(str(spec.hints.get("placeholder", "")))
            fmt = spec.hints.get("placeholder_format")
            if fmt and all(values.get(k) not in (None, "") for k in _format_keys(fmt)):
                with contextlib.suppress(KeyError, IndexError, ValueError):
                    placeholder = str(fmt).format(**values)
            editor.setPlaceholderText(placeholder)

    def _on_cell_changed(self, changed: dict[str, widgets.QWidget], name: str, *_):
        if self._loading:
            return
        if changed in self._rows:
            index = self._rows.index(changed)
            self._loaded[index].on_edit(name)
            self._fresh[index] = False
        for row in self._rows:
            self._update_placeholders(row)
        self.value_changed.emit(self.get_value())

    # --- texts ------------------------------------------------------------

    def _apply_cell_texts(self, row: Mapping[str, widgets.QWidget]):
        for spec in self.specs:
            editor = row[spec.name]
            description = self._tr(spec.info.description) if spec.info.description else ""
            editor.setToolTip(description)
            parsed = _parse_choice_hints(spec.hints)
            if isinstance(editor, ChoiceEditor) and parsed is not None:
                choices, translatable = parsed
                if translatable and len(choices) == editor.count():
                    editor.set_labels([self._tr(label) for label, _ in choices])
        self._update_placeholders(row)

    def retranslate(self):
        """Re-apply `translate` to the header, the cells and the buttons."""
        for label, spec in zip(self._headers, self.specs, strict=True):
            title = (
                self._tr(spec.info.title)
                if spec.info.title
                else spec.name.replace("_", " ").capitalize()
            )
            label.setText(title)
            label.setToolTip(
                self._tr(spec.info.description) if spec.info.description else ""
            )
        self.add_button.setText(f"+ {self._tr(ADD_ROW_TEXT)}")
        self.add_button.setToolTip(self._tr(ADD_ROW_TOOLTIP))
        for button in self._removers:
            button.setToolTip(self._tr(REMOVE_ROW_TOOLTIP))
        for row in self._rows:
            self._apply_cell_texts(row)
            for editor in row.values():  # factory editors with texts of their own
                if not isinstance(editor, TextCell | ChoiceEditor) and callable(
                    retranslate := getattr(editor, "retranslate", None)
                ):
                    retranslate()


def _format_keys(fmt: Any) -> list[str]:
    return [name for _, name, _, _ in string.Formatter().parse(str(fmt)) if name]


# ---------------------------------------------------------------------------


class PydanticForm[M: pydantic.BaseModel](widgets.Widget):
    """Form with an editor per field of a pydantic v2 model.

    Supported field types: `str`, `int`, `float` (spin boxes respecting `ge` / `gt` /
    `le` / `lt` / `multiple_of`), `bool`, `Literal` / `Enum` (combo box),
    `list[str]` (and other scalar lists), `list[Literal]` / `list[Enum]` (checkable
    list), `pathlib.Path` (file chooser), `X | None` (check box enabling the editor),
    PEP 695 `type` aliases, nested models (group box with a sub-form), `list[Model]`
    of simple models (`ModelListEditor`, rows). Anything else gets a JSON line edit.
    See the module docstring for the `json_schema_extra` UI hints.

    Labels come from the field's `title` (fallback: the field name), tooltips from
    `description`. With `translate`, titles, descriptions, placeholders, prefixes,
    suffixes, `none_text`, `mapping` / paired `choices` labels, section titles, the
    optional check-box tooltip, the row editor's texts and the error messages are
    passed through it (the name fallback and `Literal` / `Enum` values are not); call
    `retranslate()` after a language change.

    Signals (all emitted on the GUI thread; the widget must only be used from it):

    - `value_changed(model)`: validated model instance, debounced by `debounce_ms`;
      only emitted when the input is valid.
    - `errors_changed(dict)`: `{field_path: message}` after each validation
      (empty dict: valid).
    - `edited()`: emitted immediately on every user edit (not debounced).
    - `field_edited(name)`: like `edited`, with the name of the edited field.
    """

    value_changed = core.Signal(object)
    errors_changed = core.Signal(object)
    edited = core.Signal()
    field_edited = core.Signal(str)

    def __init__(
        self,
        model: type[M] | M,
        *,
        debounce_ms: int = 200,
        widget_factories: Mapping[str, WidgetFactory] | None = None,
        translate: Translator | None = None,
        defer_errors: bool = False,
        parent: widgets.QWidget | None = None,
        **kwargs: Any,
    ):
        """Create the form.

        Args:
            model: model class, or an instance whose values are loaded
            debounce_ms: delay between the last edit and validation / `value_changed`.
                         0 validates synchronously on every edit.
            widget_factories: named editor factories, selected with the
                              `widget` hint (e.g. a column chooser); also used for
                              the cells of `list[Model]` rows
            translate: translation function applied to titles, descriptions,
                       placeholders, prefixes / suffixes, `none_text`, `mapping` /
                       paired `choices` labels, section titles and the form's own
                       texts (`MESSAGES`, e.g. `gettext`)
            defer_errors: show a field's error only once the user edited the field,
                          or after `reveal_errors()` (a form for a new object)
            parent: parent widget
            kwargs: passed to `widgets.Widget`
        """
        super().__init__(parent=parent, **kwargs)
        if isinstance(model, pydantic.BaseModel):
            instance: M | None = model
            self._model_cls: type[M] = type(model)
        else:
            instance = None
            self._model_cls = model
        self._factories: dict[str, WidgetFactory] = dict(widget_factories or {})
        self._translate = translate
        self._specs: dict[str, FieldSpec] = {}
        self._editors: dict[str, widgets.QWidget] = {}
        self._labels: dict[str, widgets.Label] = {}
        self._error_labels: dict[str, widgets.Label] = {}
        self._sections: dict[str, CollapsibleSection] = {}
        self._section_fields: dict[str, list[str]] = {}
        self._field_section: dict[str, str] = {}
        self._defaults: dict[str, Any] = {}
        self._kept_values: dict[str, Any] = {}
        self._loaded = _LoadedValues(self._model_cls)
        self._errors: dict[str, str] = {}
        self._defer_errors = defer_errors
        self._revealed = False
        self._touched: set[str] = set()
        self._quiet: set[str] = set()  # error paths kept quiet: fresh rows
        self._row_widgets: dict[
            str, tuple[widgets.QFormLayout, list[widgets.QWidget]]
        ] = {}
        self._conditions: dict[str, dict[str, list[Any]]] = {}
        self._controls: set[str] = set()  # fields named in `when` hints
        self._shown: dict[str, bool] = {}
        self._loading = False
        self._auto_validate = True  # False for nested forms: the parent validates
        self._debounce_ms = debounce_ms
        self._timer = core.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self.validate)

        self._layout = widgets.FormLayout()
        self._layout.set_field_growth_policy("all_non_fixed_fields_grow")
        self._layout.set_row_wrap_policy("wrap_long")
        self.setLayout(self._layout)
        self._root_error = self._make_error_label()
        for name, info in self._model_cls.model_fields.items():
            self._add_field(resolve_field(name, info))
        self._layout.addRow(self._root_error)
        self._conditions = self._read_conditions()
        self._controls = {f for when in self._conditions.values() for f in when}
        self._load_defaults()
        if instance is not None:
            self.set_raw_value(instance)
        self._update_error_labels()

    def __repr__(self):
        return f"{type(self).__name__}({self._model_cls.__name__})"

    # --- building ---------------------------------------------------------

    @staticmethod
    def _make_error_label() -> widgets.Label:
        label = widgets.Label()
        label.set_color(ERROR_COLOR)
        label.setWordWrap(True)
        label.hide()
        return label

    def _tr(self, text: str) -> str:
        # gettext("") returns the catalog's header: never translate an empty text
        return self._translate(text) if self._translate is not None and text else text

    def _tr_format(self, text: str, **kwargs: Any) -> str:
        """Translate `text`, then fill in its placeholders (a broken translation: not)."""
        try:
            return self._tr(text).format(**kwargs)
        except KeyError, IndexError, ValueError:
            return text.format(**kwargs)

    def _title(self, spec: FieldSpec) -> str:
        if spec.info.title:
            return self._tr(spec.info.title)
        return spec.name.replace("_", " ").capitalize()

    def _target_layout(self, spec: FieldSpec) -> widgets.FormLayout:
        section_name = spec.hints.get("section")
        if not section_name:
            return self._layout
        section_key = str(section_name)
        section = self._sections.get(section_key)
        if section is None:
            section = CollapsibleSection(
                self._tr(section_key),
                expanded=bool(spec.hints.get("section_expanded", False)),
            )
            self._sections[section_key] = section
            self._section_fields[section_key] = []
            self._layout.addRow(section)
        elif spec.hints.get("section_expanded"):
            section.set_expanded(True)
        self._section_fields[section_key].append(spec.name)
        self._field_section[spec.name] = section_key
        return section.form_layout

    def _add_field(self, spec: FieldSpec):
        hints = spec.hints
        if hints.get("hidden"):
            return
        editor = self.create_editor(spec)
        if hints.get("readonly") or spec.info.frozen:
            editor.setEnabled(False)
        editor.setObjectName(spec.name)
        cast("_Editor", editor).value_changed.connect(
            functools.partial(self._on_edit, spec.name)
        )
        self._specs[spec.name] = spec
        self._editors[spec.name] = editor
        error_label = self._make_error_label()
        self._error_labels[spec.name] = error_label
        target = self._target_layout(spec)
        if isinstance(editor, ModelEditor):
            target.addRow(editor)
            target.addRow(error_label)
            self._row_widgets[spec.name] = (target, [editor, error_label])
        else:
            container = widgets.Widget()
            box = container.set_layout("vertical", margin=0, spacing=2)
            box.add(editor)
            box.add(error_label)
            label = widgets.Label()
            label.setBuddy(editor)
            self._labels[spec.name] = label
            target.addRow(label, container)
            self._row_widgets[spec.name] = (target, [label])
        self._apply_texts(spec)

    def _apply_texts(self, spec: FieldSpec):
        """Set the (translated) label, tooltips, placeholders, affixes and choices."""
        editor = self._editors[spec.name]
        title = self._title(spec)
        description = self._tr(spec.info.description) if spec.info.description else ""
        editor.setToolTip(description)
        if (label := self._labels.get(spec.name)) is not None:
            label.setText(title)
            label.setToolTip(description)
        if isinstance(editor, ModelEditor):
            editor.setTitle(title)
            editor.form.retranslate()
            return
        if isinstance(editor, OptionalEditor):
            editor.checkbox.setToolTip(self._tr(DEFAULT_OPTIONAL_TOOLTIP))
        inner = editor.editor if isinstance(editor, OptionalEditor) else editor
        if isinstance(inner, ModelListEditor):
            inner.retranslate()
            return
        parsed = _parse_choice_hints(spec.hints)
        if isinstance(inner, ChoiceEditor) and parsed is not None:
            choices, translatable = parsed
            if translatable and len(choices) == inner.count():
                inner.set_labels([self._tr(lbl) for lbl, _ in choices])
        if (placeholder := spec.hints.get("placeholder")) is not None:
            translated = self._tr(str(placeholder))
            match inner:
                case widgets.LineEdit() | widgets.PlainTextEdit():
                    inner.setPlaceholderText(translated)
                case StringListEditor():
                    inner.editor.setPlaceholderText(translated)
                case JsonEditor():
                    inner.lineedit.setPlaceholderText(translated)
        if isinstance(inner, widgets.QSpinBox | widgets.QDoubleSpinBox):
            if prefix := spec.hints.get("prefix"):
                inner.setPrefix(self._tr(str(prefix)))
            if suffix := spec.hints.get("suffix"):
                inner.setSuffix(self._tr(str(suffix)))
            if isinstance(inner, NullableSpinBox) and (
                none_text := spec.hints.get("none_text")
            ):
                inner.setSpecialValueText(self._tr(str(none_text)))

    def retranslate(self):
        """Re-apply `translate` to all labels / tooltips (e.g. on language change).

        Values and validation state are kept. Nested forms and sections are
        retranslated too.
        """
        for spec in self._specs.values():
            self._apply_texts(spec)
        for section_name, section in self._sections.items():
            section.set_title(self._tr(section_name))
        if self._errors and self._auto_validate:  # error texts in the new language
            self._validate()

    def _should_wrap_optional(self, spec: FieldSpec, editor: widgets.QWidget) -> bool:
        if not spec.optional:
            return False
        if spec.hints.get("optional_checkbox") is False:
            return False
        return not getattr(editor, "handles_none", False)

    def create_editor(self, spec: FieldSpec) -> widgets.QWidget:
        """Create the editor widget for a field (override to customize)."""
        hints = spec.hints
        widget_name = hints.get("widget")
        if widget_name in self._factories:
            editor = self._factories[widget_name](spec.name, spec.info, hints)
            return (
                OptionalEditor(editor, tooltip=self._tr(DEFAULT_OPTIONAL_TOOLTIP))
                if self._should_wrap_optional(spec, editor)
                else editor
            )
        if _is_model(spec.annotation) and widget_name is None:
            return ModelEditor(
                spec.annotation,
                title=self._title(spec),
                optional=spec.optional,
                widget_factories=self._factories,
                translate=self._translate,
            )
        editor = self._create_plain_editor(spec, widget_name)
        return (
            OptionalEditor(editor, tooltip=self._tr(DEFAULT_OPTIONAL_TOOLTIP))
            if self._should_wrap_optional(spec, editor)
            else editor
        )

    def _create_plain_editor(  # noqa: PLR0911
        self, spec: FieldSpec, widget_name: str | None
    ) -> widgets.QWidget:
        ann = spec.annotation
        hints = spec.hints
        origin = get_origin(ann)
        if (parsed := _parse_choice_hints(hints)) is not None:
            choices, _ = parsed
            return ChoiceEditor(
                choices,
                editable=hints.get("editable", False),
                empty_as_none=spec.optional and bool(hints.get("empty_as_none")),
            )
        match widget_name:
            case "line_edit" if ann not in (pydantic.SecretStr, pydantic.SecretBytes):
                return self._text_editor(spec, multiline=False)
            case "text_edit":
                return self._text_editor(spec, multiline=True)
            case "json":
                return JsonEditor(hints.get("placeholder", ""))
            case "file" | "directory":
                return self._path_editor(spec, directory=widget_name == "directory")
            case "list":
                return self._string_list_editor(spec)
            case "check_box":
                return widgets.CheckBox()
            case "line_edit" | "spin_box" | "combo_box" | None:
                pass
            case _:
                logger.warning(
                    "No widget %r for field %r, using the default editor",
                    widget_name,
                    spec.name,
                )
        if (choices := _choices_for(ann)) is not None:
            return ChoiceEditor(choices)
        if isinstance(ann, type) and issubclass(
            ann, pydantic.SecretStr | pydantic.SecretBytes
        ):
            return self._secret_editor(spec, ann)
        if ann is bool:
            return widgets.CheckBox()
        if ann is int or ann is float:
            return self._number_editor(spec, is_int=ann is int)
        if isinstance(ann, type) and issubclass(ann, pathlib.PurePath):
            return self._path_editor(spec, directory=False)
        if ann is str:
            return self._text_editor(spec, multiline=hints.get("multiline", False))
        if origin in STRING_LIST_ORIGINS:
            (item_type, *_) = get_args(ann) or (str,)
            item_type, _ = _unwrap_annotated(item_type)
            if (choices := _choices_for(item_type)) is not None:
                return MultiChoiceEditor(choices)
            if item_type in (str, int, float):
                return self._string_list_editor(spec)
        if (item_model := simple_item_model(ann)) is not None:
            return ModelListEditor(
                item_model,
                min_rows=_min_length(spec.metadata),
                widget_factories=self._factories,
                translate=self._translate,
            )
        return JsonEditor(hints.get("placeholder", ""))

    @staticmethod
    def _string_list_editor(spec: FieldSpec) -> StringListEditor:
        hints = spec.hints
        empty_as_none = spec.optional and bool(
            hints.get("empty_as_none") or hints.get("optional_checkbox") is False
        )
        return StringListEditor(
            hints.get("multiline", False),
            hints.get("placeholder", ""),
            empty_as_none=empty_as_none,
        )

    @staticmethod
    def _text_editor(spec: FieldSpec, multiline: bool) -> widgets.QWidget:
        placeholder = spec.hints.get("placeholder", "")
        if multiline:
            text_edit = widgets.PlainTextEdit()
            text_edit.setPlaceholderText(placeholder)
            return text_edit
        editor = widgets.LineEdit()
        editor.setPlaceholderText(placeholder)
        if (max_len := _max_length(spec.metadata)) is not None:
            editor.setMaxLength(max_len)
        return editor

    @staticmethod
    def _secret_editor(
        spec: FieldSpec, secret_type: type[pydantic.SecretStr | pydantic.SecretBytes]
    ) -> SecretEditor:
        editor = SecretEditor(secret_type)
        editor.setPlaceholderText(spec.hints.get("placeholder", ""))
        if (max_len := _max_length(spec.metadata)) is not None:
            editor.setMaxLength(max_len)
        return editor

    @staticmethod
    def _number_editor(spec: FieldSpec, is_int: bool) -> widgets.QWidget:
        hints = spec.hints
        decimals = hints.get("decimals", DEFAULT_DECIMALS)
        minimum, maximum, multiple = _bounds(spec.metadata, is_int, decimals)
        if is_int and any(
            _is_large_int(int(v)) for v in (minimum, maximum) if v is not None
        ):
            return LargeIntEditor()
        if is_int:
            none_text = hints.get("none_text") if spec.optional else None
            if none_text is not None:
                editor: NullableSpinBox | widgets.SpinBox | widgets.DoubleSpinBox = (
                    NullableSpinBox(str(none_text))
                )
                min_val = None if minimum is None else int(minimum) - 1
                editor.set_range(min_val, None if maximum is None else int(maximum))
                editor.set_value(None)
            else:
                editor = widgets.SpinBox()
                editor.set_range(
                    None if minimum is None else int(minimum),
                    None if maximum is None else int(maximum),
                )
        elif "decimals" in hints:
            editor = widgets.DoubleSpinBox()
            editor.setDecimals(decimals)
            editor.set_range(minimum, maximum)
        else:
            editor = FloatSpinBox(spec.metadata)
        step = hints.get("step", multiple)
        if step is not None:
            editor.setSingleStep(step)
        if prefix := hints.get("prefix"):
            editor.setPrefix(prefix)
        if suffix := hints.get("suffix"):
            editor.setSuffix(suffix)
        return editor

    @staticmethod
    def _path_editor(spec: FieldSpec, directory: bool) -> widgets.QWidget:
        hints = spec.hints
        file_mode: Any = (
            "directory" if directory else hints.get("file_mode", "existing_file")
        )
        return custom_widgets.FileChooserButton(
            extensions=hints.get("extensions"),
            mode=hints.get("mode", "open"),
            file_mode=file_mode,
        )

    def _load_defaults(self):
        values: dict[str, Any] = {}
        for name, info in self._model_cls.model_fields.items():
            if not info.is_required():
                values[name] = info.get_default(call_default_factory=True)
        self._defaults = dict(values)
        self._set_raw_value(values, auto_expand=False)

    def _is_default(self, name: str, value: Any) -> bool:
        """Whether the raw value of a field stands for its default."""
        default = self._defaults[name]
        return _is_default_value(value, default) or _is_same_value(
            self._model_cls, name, value, default
        )

    def _update_sections(self, *, auto_expand: bool = False):
        for section_name, field_names in self._section_fields.items():
            modified = 0
            for name in field_names:
                if name not in self._defaults:
                    continue
                current = self._loaded.current(name, self._editors[name])
                if not self._is_default(name, current):
                    modified += 1
            section = self._sections[section_name]
            section.set_modified_count(modified)
            if auto_expand and modified > 0:
                section.set_expanded(True)

    # --- values -----------------------------------------------------------

    def get_model(self) -> type[M]:
        """Return the model class of this form."""
        return self._model_cls

    def get_editor(self, name: str) -> widgets.QWidget:
        """Return the editor widget of a field."""
        return self._editors[name]

    def get_section(self, name: str) -> CollapsibleSection:
        """Return the collapsible section widget by its raw section name."""
        return self._sections[name]

    def get_raw_value(self) -> dict[str, Any]:
        """Return the unvalidated values: edited ones from the editors, else as loaded.

        Hidden fields and extra values of the loaded model are included.
        """
        values = {name: _snapshot(value) for name, value in self._kept_values.items()}
        for name, editor in self._editors.items():
            values[name] = self._loaded.current(name, editor)
        return values

    def _load_field(self, name: str, value: Any):
        editor = self._editors[name]
        inner = editor.editor if isinstance(editor, OptionalEditor) else editor
        if _is_large_int(value) and isinstance(inner, widgets.QSpinBox):
            inner = self._use_large_int_editor(name)
            editor = self._editors[name]
        cast("_Editor", editor).set_value(value)
        # nested forms and rows keep the values of their own fields, an application's
        # editor decides itself
        if isinstance(inner, ModelEditor | ModelListEditor) or (
            self._specs[name].hints.get("widget") in self._factories
        ):
            return
        self._loaded.keep(name, value, editor)

    def _use_large_int_editor(self, name: str) -> LargeIntEditor:
        """Replace the spin box of an int field by an editor for larger values."""
        outer = self._editors[name]
        old = outer.editor if isinstance(outer, OptionalEditor) else outer
        new = LargeIntEditor()
        new.setEnabled(old.isEnabled())
        if isinstance(parent := old.parentWidget(), widgets.QWidget) and (
            layout := parent.layout()
        ):
            layout.replaceWidget(old, new)
        if isinstance(outer, OptionalEditor):
            outer._set_editor(new)
        else:
            new.handles_none = getattr(old, "handles_none", False)
            new.setObjectName(name)
            new.value_changed.connect(functools.partial(self._on_edit, name))
            self._editors[name] = new
            if (label := self._labels.get(name)) is not None:
                label.setBuddy(new)
        old.hide()
        old.deleteLater()
        self._apply_texts(self._specs[name])
        return new

    def _loaded_at(self, loc: tuple[Any, ...]) -> tuple[_LoadedValues, str] | None:
        """Where the loaded value at the path of an error is kept (None: nowhere)."""
        if not loc or (editor := self._editors.get(loc[0])) is None:
            return None
        match editor.editor if isinstance(editor, OptionalEditor) else editor:
            case ModelEditor(form=form):
                return form._loaded_at(loc[1:])
            case ModelListEditor() as rows:
                return rows._loaded_at(loc[1:])
        return self._loaded, loc[0]

    def _set_raw_value(self, value: M | Mapping[str, Any], *, auto_expand: bool):
        if isinstance(value, pydantic.BaseModel):
            data = {name: getattr(value, name) for name in type(value).model_fields}
            data |= value.model_extra or {}
            fields = self._model_cls.model_fields
            self._kept_values = {
                k: v for k, v in self._kept_values.items() if k in fields
            }
        else:
            data = dict(value)
        self._loading = True
        try:
            for name, val in data.items():
                if name in self._editors:
                    self._load_field(name, val)
                else:
                    self._kept_values[name] = _snapshot(val)
        finally:
            self._loading = False
        self._update_sections(auto_expand=auto_expand)
        self._apply_conditions(reset=False)

    def set_raw_value(self, value: M | Mapping[str, Any]):
        """Load values into the editors without validating / emitting."""
        self._set_raw_value(value, auto_expand=True)

    def set_value(self, value: M | Mapping[str, Any]):
        """Load a model instance (or a dict of field values), then validate.

        Emits `value_changed` (debounced) if the values are valid.
        """
        self.set_raw_value(value)
        self._schedule()

    def get_value(self) -> M | None:
        """Validate now and return the model instance, or None if invalid."""
        self._timer.stop()
        return self._validate()

    def is_valid(self) -> bool:
        return self.get_value() is not None

    def get_errors(self) -> dict[str, str]:
        """Return the errors of the last validation: `{"field.sub": message}`."""
        return dict(self._errors)

    # --- validation -------------------------------------------------------

    def _on_edit(self, name: str, *_):
        if self._loading:
            return
        self._loaded.on_edit(name)
        self._touched.add(name)  # its error shows from the next validation on
        if name in self._controls:  # before validating: hidden invalid fields reset
            self._apply_conditions(reset=True)
        self._update_sections(auto_expand=False)
        self.edited.emit()
        self.field_edited.emit(name)
        self._schedule()

    def _schedule(self):
        if not self._auto_validate:
            return
        if self._debounce_ms <= 0:
            self.validate()
        else:
            self._timer.start()

    @core.Slot()
    def validate(self) -> M | None:
        """Validate the current input, update inline errors, emit signals."""
        instance = self._validate()
        if instance is not None:
            self.value_changed.emit(instance)
        return instance

    def _to_model(self) -> M:
        """Validate the values (raises `ValidationError`).

        A loaded value which is invalid gives way to the one its editor shows, if that
        one is valid (e.g. a default out of its own bounds).
        """
        try:
            return self._model_cls.model_validate(self.get_raw_value(), by_name=True)
        except pydantic.ValidationError as e:
            places = [self._loaded_at(err["loc"]) for err in e.errors()]
            removed = [
                (*place, entry)
                for place in places
                if place is not None
                and place[0].differs(place[1])
                and (entry := place[0].pop(place[1])) is not None
            ]
            if not removed:
                raise
        try:
            return self._model_cls.model_validate(self.get_raw_value(), by_name=True)
        except pydantic.ValidationError as e:
            failing = [self._loaded_at(err["loc"]) for err in e.errors()]
        for loaded, name, entry in removed:
            if (loaded, name) in failing:
                loaded.restore(name, entry)
        return self._model_cls.model_validate(self.get_raw_value(), by_name=True)

    def _validate(self) -> M | None:
        try:
            instance = self._to_model()
        except pydantic.ValidationError as e:
            self._set_errors(e.errors(include_url=False))
            return None
        self._set_errors([])
        return instance

    def _set_errors(self, errors: Sequence[ErrorDetails]):
        self._quiet = set()
        new: dict[str, str] = {}
        for err in self._collapse_field_errors(errors):
            path = ".".join(str(p) for p in err["loc"]) or ROOT_KEY
            new[path] = f"{new[path]}\n{err['msg']}" if path in new else err["msg"]
        changed = new != self._errors
        self._errors = new
        self._update_error_labels()  # also with equal errors: what shows may change
        if changed:
            self.errors_changed.emit(dict(new))

    # --- error texts ------------------------------------------------------

    def get_field_title(self, name: str) -> str | None:
        """Return the (translated) title of field `name` (None: not a model field)."""
        if (spec := self._specs.get(name)) is not None:
            return self._title(spec)
        if (info := self._model_cls.model_fields.get(name)) is not None:
            return self._title(resolve_field(name, info))
        return None

    def error_text(  # noqa: PLR0911
        self,
        error: ErrorDetails,
        spec: FieldSpec | None = None,
        editor: widgets.QWidget | None = None,
    ) -> str:
        """Return the plain, translated text of one pydantic error.

        Override it for own wordings (e.g. "Choose a column." for an application's
        column editor), falling back to `super().error_text(...)`.

        Args:
            error: the error (`ValidationError.errors()` item, `loc` as given by
                   pydantic)
            spec: the field the error belongs to: a field of the form, or of a row
                  of a `ModelListEditor` (None: a model-level error)
            editor: the editor of that field or row cell (None: no editor)
        """
        kind = error["type"]
        ctx = error.get("ctx") or {}
        inner = editor.editor if isinstance(editor, OptionalEditor) else editor
        lists = (
            LIST_MESSAGES["rows"]
            if isinstance(inner, ModelListEditor)
            else LIST_MESSAGES["choices"]
            if isinstance(inner, MultiChoiceEditor)
            else LIST_MESSAGES["values"]
        )
        empty = (
            lists["empty"]
            if isinstance(inner, ModelListEditor | MultiChoiceEditor)
            else EMPTY_CHOICE_MESSAGE
            if isinstance(inner, ChoiceEditor)
            else EMPTY_VALUE_MESSAGE
        )
        if is_empty_error(error):
            return self._tr(empty)
        if kind in _LENGTH_KEYS:
            count = ctx.get(_LENGTH_KEYS[kind])
            if kind == "string_too_short" and count == 1:
                return self._tr(empty)
            if kind == "too_short" and count == 1:
                return self._tr(lists["empty"])
            if kind in ("too_short", "too_long"):
                return self._tr_format(lists[kind], count=count)
            return self._tr_format(ERROR_MESSAGES[kind], count=count)
        if kind in _BOUND_KEYS:
            limit = ctx.get(_BOUND_KEYS[kind])
            return self._tr_format(ERROR_MESSAGES[kind], limit=limit)
        if kind in ERROR_MESSAGES:
            return self._tr(ERROR_MESSAGES[kind])
        message = str(error.get("msg", ""))
        if kind in ("value_error", "assertion_error"):
            for prefix in _VALIDATOR_PREFIXES:
                message = message.removeprefix(prefix)
        return message

    # --- collapsing errors ------------------------------------------------

    def _collapse_field_errors(
        self, errors: Sequence[ErrorDetails]
    ) -> list[ErrorDetails]:
        """Give each field one error at the field itself, with a plain text.

        A union-typed field (`int | float | str`) gets one error per member
        (`value.int`, `value.float`, ...), a list field one per item (`items.0`):
        they are merged into the most relevant one, at the field (`value`). An empty
        field (None) failing only type checks says "Enter a value."
        (`EMPTY_VALUE_MESSAGE`). Other errors at the field itself are kept (joined);
        nested models collapse the errors of their own fields the same way, a
        `ModelListEditor` gives the first row's error ("Row 2: ..."). Errors of
        fields without an editor (`hidden`) start with the field's title. Texts come
        from `error_text()`.
        """
        groups: dict[str, list[ErrorDetails]] = {}
        order: list[str | ErrorDetails] = []  # field names (grouped) or kept errors
        for err in errors:
            loc = err["loc"]
            name = loc[0] if loc else None
            if isinstance(name, str) and name in self._editors:
                if name not in groups:
                    groups[name] = []
                    order.append(name)
                groups[name].append(err)
            else:
                order.append(err)
        result: list[ErrorDetails] = []
        for entry in order:
            if isinstance(entry, str):
                result.extend(self._collapse_errors_of(entry, groups[entry]))
                continue
            loc = entry["loc"]
            info = self._model_cls.model_fields.get(loc[0]) if loc else None
            if isinstance(loc[0] if loc else None, str) and info is not None:
                spec = resolve_field(str(loc[0]), info)
                text = self._tr_format(
                    FIELD_MESSAGE,
                    field=self._title(spec),
                    message=self.error_text(entry, spec),
                )
            else:
                text = self.error_text(entry)
            result.append(entry | {"msg": text})
        return result

    def _collapse_errors_of(
        self, name: str, errors: list[ErrorDetails]
    ) -> list[ErrorDetails]:
        """Return the error(s) to show for field `name` (see `_collapse_field_errors`)."""
        editor = self._editors[name]
        spec = self._specs[name]
        if isinstance(editor, ModelEditor):
            own = [e for e in errors if len(e["loc"]) == 1]
            own = [e | {"msg": self.error_text(e, spec, editor)} for e in own]
            sub = [e | {"loc": e["loc"][1:]} for e in errors if len(e["loc"]) > 1]
            editor.form._quiet = set()
            collapsed = editor.form._collapse_field_errors(sub)
            # the parent decides what shows: quiet rows of the sub-form count here
            self._quiet |= {f"{name}.{path}" for path in editor.form._quiet}
            editor.form._quiet = set()
            return own + [e | {"loc": (name, *e["loc"])} for e in collapsed]
        inner = editor.editor if isinstance(editor, OptionalEditor) else editor
        if isinstance(inner, ModelListEditor) and not all(
            len(e["loc"]) == 1 for e in errors
        ):
            return self._row_errors(name, inner, errors)
        if self.get_raw_value().get(name) is None and all(
            e["type"].endswith("_type") for e in errors
        ):
            empty = errors[0] | {"type": "missing"}
            return [empty | {"loc": (name,), "msg": self.error_text(empty, spec, editor)}]
        if own := [e for e in errors if len(e["loc"]) == 1]:
            # errors of the field itself (e.g. a field validator)
            return [e | {"msg": self.error_text(e, spec, editor)} for e in own]
        best = min(errors, key=_error_relevance)
        return [best | {"loc": (name,), "msg": self.error_text(best, spec, editor)}]

    def _row_errors(
        self, name: str, editor: ModelListEditor, errors: list[ErrorDetails]
    ) -> list[ErrorDetails]:
        """Errors of the field itself, else the first row's: "Row 2: Enter a value.".

        Rows the user has not edited since adding them come last; when only they
        have errors, the field's error is quiet until `reveal_errors()`.
        """
        if own := [e for e in errors if len(e["loc"]) == 1]:
            spec = self._specs[name]
            return [e | {"msg": self.error_text(e, spec, editor)} for e in own]
        fresh = editor.fresh_rows()
        first = min(
            errors,
            key=lambda e: (e["loc"][1] in fresh, e["loc"][1:2], e["loc"][2:3] != ()),
        )
        row = first["loc"][1]
        if row in fresh:
            self._quiet.add(name)
        sub = first["loc"][2] if len(first["loc"]) > 2 else None  # noqa: PLR2004
        cell_spec = next((s for s in editor.specs if s.name == sub), None)
        cell = (
            editor.cell(row, str(sub))
            if cell_spec is not None and isinstance(row, int) and row < editor.row_count()
            else None
        )
        text = self.error_text(first, cell_spec, cell)
        if isinstance(row, int):
            text = self._tr_format(ROW_MESSAGE, row=row + 1, message=text)
        return [first | {"loc": (name,), "msg": text}]

    # --- showing errors ---------------------------------------------------

    def visible_errors(self) -> dict[str, str]:
        """Return the errors the form shows (`get_errors()` without held-back ones).

        Held back: errors of fields the user has not edited yet (`defer_errors`) and
        of rows just added, until `reveal_errors()`.
        """
        return {k: v for k, v in self._errors.items() if self._is_error_visible(k)}

    def reveal_errors(self):
        """Show every error from now on (e.g. the user pressed OK / Apply).

        Validates the current input first (a pending debounced validation runs now).
        """
        self._revealed = True
        if not self._auto_validate:
            self._update_error_labels()
        elif self._timer.isActive():
            self._timer.stop()
            self.validate()
        else:
            self._validate()

    def _is_error_visible(self, path: str) -> bool:
        if self._revealed:
            return True
        if path in self._quiet:
            return False
        if not self._defer_errors:
            return True
        name = path.split(".", 1)[0]
        return name in self._touched if name in self._editors else bool(self._touched)

    def _show_errors(self, errors: Mapping[str, str]):
        """Distribute errors to nested forms (they only display them)."""
        for name, editor in self._editors.items():
            if isinstance(editor, ModelEditor):
                prefix = f"{name}."
                sub = {
                    k.removeprefix(prefix): v
                    for k, v in errors.items()
                    if k.startswith(prefix)
                }
                editor.form._errors = sub
                editor.form._update_error_labels()

    def _update_error_labels(self):
        errors = self.visible_errors()
        self._show_errors(errors)
        handled: set[str] = set()
        rest: list[str] = []
        for name, label in self._error_labels.items():
            msg = errors.get(name)
            nested: set[str] = set()
            if isinstance(self._editors[name], ModelEditor):
                nested = {k for k in errors if k.startswith(f"{name}.")}
            handled |= nested | {name}
            if not self.is_field_shown(name):  # hidden by `when`: show at the bottom
                title = self._title(self._specs[name])
                rest.extend(
                    self._tr_format(FIELD_MESSAGE, field=title, message=errors[path])
                    for path in ([name] if msg else []) + sorted(nested)
                )
                msg = None
            elif (msg or nested) and (section_name := self._field_section.get(name)):
                self._sections[section_name].set_expanded(True)
            label.setText(msg or "")
            label.setVisible(bool(msg))
        rest += [msg for path, msg in errors.items() if path not in handled]
        self._root_error.setText("\n".join(rest))
        self._root_error.setVisible(bool(rest))

    # --- conditional fields -----------------------------------------------

    def _read_conditions(self) -> dict[str, dict[str, list[Any]]]:
        """`{field: {control field: [values]}}` of the `when` hints (controls shown)."""
        conditions: dict[str, dict[str, list[Any]]] = {}
        for name, spec in self._specs.items():
            when = spec.hints.get("when")
            if not isinstance(when, Mapping):
                continue
            known = {
                field: list(values) if isinstance(values, list | tuple) else [values]
                for field, values in when.items()
                if field in self._editors and field != name
            }
            if known:
                conditions[name] = known
        return conditions

    def is_field_shown(self, name: str) -> bool:
        """Whether the `when` conditions of field `name` hold (no conditions: True)."""
        return name not in self._conditions or self._shown.get(name, False)

    @staticmethod
    def _matches(value: Any, wanted: Sequence[Any]) -> bool:
        return any(
            _value_equals(w, value)
            or (isinstance(value, enum.Enum) and _value_equals(w, value.value))
            for w in wanted
        )

    def _apply_conditions(self, *, reset: bool):
        """Show / hide the rows of conditional fields.

        With `reset` (a user edit, validation follows): a non-required field which
        the user's choice hides while its value is invalid goes back to its default:
        an error nobody can see must not keep the form invalid. Without it (values
        loaded) the error labels follow at once.
        """
        if not self._conditions:
            return
        # what the editors show: a loaded value can be written differently (1 for True)
        raw = {
            name: cast("_Editor", self._editors[name]).get_value()
            for name in self._controls
        }
        hidden_now: list[str] = []
        for name, when in self._conditions.items():
            shown = all(self._matches(raw[f], values) for f, values in when.items())
            if self._shown.get(name, False) and not shown:
                hidden_now.append(name)
            self._shown[name] = shown
            layout, row_widgets = self._row_widgets[name]
            for widget in row_widgets:
                layout.setRowVisible(widget, shown)
        for section_name, field_names in self._section_fields.items():
            self._sections[section_name].setVisible(
                any(self.is_field_shown(n) for n in field_names)
            )
        if not reset:
            self._update_error_labels()
            return
        invalid = self._invalid_fields() if hidden_now else set()
        for name in hidden_now:
            info = self._model_cls.model_fields[name]
            if info.is_required() or name not in invalid:
                continue
            self._loading = True
            try:
                self._load_field(name, info.get_default(call_default_factory=True))
            finally:
                self._loading = False

    def _invalid_fields(self) -> set[str]:
        """Names of the fields whose current value has an error (nothing shown)."""
        try:
            self._to_model()
        except pydantic.ValidationError as e:
            return {str(err["loc"][0]) for err in e.errors() if err["loc"]}
        return set()


class PydanticDialog[M: pydantic.BaseModel](widgets.Dialog):
    """Dialog with a `PydanticForm` and OK / Cancel; OK is enabled only if valid."""

    def __init__(
        self,
        model: type[M] | M,
        *,
        title: str | None = None,
        widget_factories: Mapping[str, WidgetFactory] | None = None,
        translate: Translator | None = None,
        parent: widgets.QWidget | None = None,
        **kwargs: Any,
    ):
        """Create the dialog.

        Args:
            model: model class, or an instance whose values are loaded
            title: window title (default: the model's `title` config, else its name)
            widget_factories: named editor factories (see `PydanticForm`)
            translate: translation function for the title and the form texts
            parent: parent widget
            kwargs: passed to `widgets.Dialog`
        """
        super().__init__(parent=parent, **kwargs)
        model_cls = type(model) if isinstance(model, pydantic.BaseModel) else model
        self._title = title or model_cls.model_config.get("title")
        self._model_name = model_cls.__name__
        self._translate = translate
        layout = self.set_layout("vertical")
        self.form: PydanticForm[M] = PydanticForm(
            model,
            debounce_ms=0,
            widget_factories=widget_factories,
            translate=translate,
        )
        layout.add(self.form)
        self.button_box = widgets.DialogButtonBox.create(
            ok=self.accept, cancel=self.reject
        )
        layout.add(self.button_box)
        self.form.errors_changed.connect(self._on_errors_changed)
        self.form.get_value()
        self._on_errors_changed(self.form.get_errors())
        self._apply_title()

    def _apply_title(self):
        if not self._title:
            self.setWindowTitle(self._model_name)
        elif self._translate is not None:
            self.setWindowTitle(self._translate(self._title))
        else:
            self.setWindowTitle(self._title)

    def retranslate(self):
        """Re-apply `translate` to the window title and the form texts."""
        self._apply_title()
        self.form.retranslate()

    def _on_errors_changed(self, errors: Mapping[str, str]):
        self.button_box["ok"].setEnabled(not errors)

    def accept(self):
        if self.form.is_valid():
            super().accept()

    def get_value(self) -> M | None:
        return self.form.get_value()

    def set_value(self, value: M | Mapping[str, Any]):
        self.form.set_value(value)

    @classmethod
    def get_model_instance(
        cls,
        model: type[M] | M,
        parent: widgets.QWidget | None = None,
        **kwargs: Any,
    ) -> M | None:
        """Show the dialog modally; return the model instance, or None if cancelled."""
        dialog = cls(model, parent=parent, **kwargs)
        return dialog.get_value() if dialog.exec() else None


if __name__ == "__main__":
    from typing import Annotated as A  # noqa: N817

    class Inner(pydantic.BaseModel):
        x: int = 1
        label: str = "inner"

    class Color(enum.Enum):
        RED = "red"
        GREEN = "green"

    class Params(pydantic.BaseModel):
        name: str = pydantic.Field("abc", title="Name", description="A name")
        count: A[int, pydantic.Field(ge=0, le=10)] = 3
        factor: float = pydantic.Field(0.5, gt=0, lt=1, json_schema_extra={"step": 0.1})
        flag: bool = True
        how: Literal["left", "right"] = "left"
        color: Color = Color.RED
        columns: list[str] = []
        path: pathlib.Path | None = None
        limit: int | None = None
        inner: Inner = Inner()
        notes: str = pydantic.Field("", json_schema_extra={"multiline": True})

    app = widgets.app()
    form = PydanticForm(Params)
    form.value_changed.connect(print)
    form.show()
    app.exec()
