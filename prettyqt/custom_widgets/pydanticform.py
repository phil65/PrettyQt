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
- `decimals`: decimals of float spin boxes (default 4)
- `prefix` / `suffix`: prefix / suffix text of spin boxes (e.g. a unit)
- `mapping`: `{value: label}` or `[[value, label], ...]`: combo box with these values
  and labels
- `choices`: list of allowed values, or `[[value, label], ...]` pairs (JSON-serializable):
  combo box
- `editable`: combo box (from `mapping` / `choices`) also accepts free text
- `optional_checkbox`: set to `False` to omit the `OptionalEditor` check box for
  `X | None` fields (combo boxes whose choices include `None`, spin boxes with
  `none_text`, string lists with `empty_as_none`, and custom editors with
  `handles_none = True` omit it automatically)
- `none_text`: `specialValueText` for `int | None` spin boxes (minimum represents `None`)
- `empty_as_none`: treat empty input in `list[str] | None` (`StringListEditor`) as `None`
- `section`: group the field into a collapsible section with this title (shows a
  modified-count badge and auto-expands on non-default values or validation errors)
- `section_expanded`: start the field's section expanded (default `False`)
- `file_mode` / `mode` / `extensions`: passed to `FileChooserButton` (`Path` fields)
- `readonly`: editor is disabled
- `hidden`: no editor; the value is kept from `set_value()` or the default

Hint values end up in the model's JSON schema, so keep them JSON-serializable.

Translation: pass `translate` (e.g. a gettext function) to translate field titles,
descriptions, placeholders, prefixes / suffixes, `none_text`, `mapping` / paired
`choices` labels, section titles, the optional check-box tooltip and the "Enter a
value" error of empty fields; they can then be marked as msgids (`N_()`).
`retranslate()` re-applies it after a language change.

Errors: each field shows one message below it. A union-typed field (`int | str`) gets
the most relevant of its members' errors (not one line per member), an empty one
"Enter a value"; model-level errors show at the bottom of the form.

All widget code runs on the GUI thread; `value_changed` is emitted on the GUI thread.
"""

from collections.abc import Callable, Mapping, Sequence
import dataclasses
import enum
import json
import logging
import pathlib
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

from prettyqt import core, custom_widgets, widgets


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
EMPTY_VALUE_MESSAGE = "Enter a value"
"""Error shown at an empty field which needs a value (translated with `translate`)."""
ERROR_COLOR = "#d32f2f"
STRING_LIST_ORIGINS = (list, tuple, set, frozenset, Sequence)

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
        return default.model_dump() == dict(current)
    return _value_equals(current, default)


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


# ---------------------------------------------------------------------------
# Editors. Each provides get_value(), set_value() and a value_changed signal.
# ---------------------------------------------------------------------------


class ChoiceEditor(widgets.ComboBox):
    """Combo box over a fixed list of Python values (Literal / Enum / mapping)."""

    value_changed = core.Signal(object)

    def __init__(self, choices: Sequence[tuple[str, Any]], editable: bool = False):
        super().__init__()
        self._values: list[Any] = []
        for label, value in choices:
            self._values.append(value)
            self.addItem(label)
        self.handles_none = any(v is None for v in self._values)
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
            return self.currentText()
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
        rows = min(len(self._values), 6)
        self.setMaximumHeight(self.sizeHintForRow(0) * rows + 2 * self.frameWidth() + 4)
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


# ---------------------------------------------------------------------------


class PydanticForm[M: pydantic.BaseModel](widgets.Widget):
    """Form with an editor per field of a pydantic v2 model.

    Supported field types: `str`, `int`, `float` (spin boxes respecting `ge` / `gt` /
    `le` / `lt` / `multiple_of`), `bool`, `Literal` / `Enum` (combo box),
    `list[str]` (and other scalar lists), `list[Literal]` / `list[Enum]` (checkable
    list), `pathlib.Path` (file chooser), `X | None` (check box enabling the editor),
    PEP 695 `type` aliases, nested models (group box with a sub-form). Anything else
    gets a JSON line edit. See the module docstring for the `json_schema_extra` UI
    hints.

    Labels come from the field's `title` (fallback: the field name), tooltips from
    `description`. With `translate`, titles, descriptions, placeholders, prefixes,
    suffixes, `none_text`, `mapping` / paired `choices` labels, section titles, the
    optional check-box tooltip and "Enter a value" are passed through it (the name
    fallback and `Literal` / `Enum` values are not); call `retranslate()` after a
    language change.

    Signals (all emitted on the GUI thread; the widget must only be used from it):

    - `value_changed(model)`: validated model instance, debounced by `debounce_ms`;
      only emitted when the input is valid.
    - `errors_changed(dict)`: `{field_path: message}` after each validation
      (empty dict: valid).
    - `edited()`: emitted immediately on every user edit (not debounced).
    """

    value_changed = core.Signal(object)
    errors_changed = core.Signal(object)
    edited = core.Signal()

    def __init__(
        self,
        model: type[M] | M,
        *,
        debounce_ms: int = 200,
        widget_factories: Mapping[str, WidgetFactory] | None = None,
        translate: Translator | None = None,
        parent: widgets.QWidget | None = None,
        **kwargs: Any,
    ):
        """Create the form.

        Args:
            model: model class, or an instance whose values are loaded
            debounce_ms: delay between the last edit and validation / `value_changed`.
                         0 validates synchronously on every edit.
            widget_factories: named editor factories, selected with the
                              `widget` hint (e.g. a column chooser)
            translate: translation function applied to titles, descriptions,
                       placeholders, prefixes / suffixes, `none_text`, `mapping` /
                       paired `choices` labels and section titles (e.g. `gettext`)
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
        self._errors: dict[str, str] = {}
        self._loading = False
        self._auto_validate = True  # False for nested forms: the parent validates
        self._debounce_ms = debounce_ms
        self._timer = core.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self.validate)

        self._layout = widgets.FormLayout()
        self._layout.set_field_growth_policy("all_non_fixed_fields_grow")
        self.setLayout(self._layout)
        self._root_error = self._make_error_label()
        for name, info in self._model_cls.model_fields.items():
            self._add_field(resolve_field(name, info))
        self._layout.addRow(self._root_error)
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
        return self._translate(text) if self._translate is not None else text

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
        cast("_Editor", editor).value_changed.connect(self._on_edit)
        self._specs[spec.name] = spec
        self._editors[spec.name] = editor
        error_label = self._make_error_label()
        self._error_labels[spec.name] = error_label
        target = self._target_layout(spec)
        if isinstance(editor, ModelEditor):
            target.addRow(editor)
            target.addRow(error_label)
        else:
            container = widgets.Widget()
            box = container.set_layout("vertical", margin=0, spacing=2)
            box.add(editor)
            box.add(error_label)
            label = widgets.Label()
            label.setBuddy(editor)
            self._labels[spec.name] = label
            target.addRow(label, container)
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
            return ChoiceEditor(choices, editable=hints.get("editable", False))
        match widget_name:
            case "line_edit":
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
            case "spin_box" | "combo_box" | None:
                pass
            case _:
                logger.warning(
                    "No widget %r for field %r, using the default editor",
                    widget_name,
                    spec.name,
                )
        if (choices := _choices_for(ann)) is not None:
            return ChoiceEditor(choices)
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
    def _number_editor(spec: FieldSpec, is_int: bool) -> widgets.QWidget:
        hints = spec.hints
        decimals = hints.get("decimals", DEFAULT_DECIMALS)
        minimum, maximum, multiple = _bounds(spec.metadata, is_int, decimals)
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
        else:
            editor = widgets.DoubleSpinBox()
            editor.setDecimals(decimals)
            editor.set_range(minimum, maximum)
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

    def _update_sections(self, *, auto_expand: bool = False):
        for section_name, field_names in self._section_fields.items():
            modified = 0
            for name in field_names:
                if name not in self._defaults:
                    continue
                current = cast("_Editor", self._editors[name]).get_value()
                if not _is_default_value(current, self._defaults[name]):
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
        """Return the unvalidated editor values (plus hidden / kept values)."""
        values = dict(self._kept_values)
        for name, editor in self._editors.items():
            values[name] = cast("_Editor", editor).get_value()
        return values

    def _set_raw_value(self, value: M | Mapping[str, Any], *, auto_expand: bool):
        if isinstance(value, pydantic.BaseModel):
            data = {name: getattr(value, name) for name in type(value).model_fields}
        else:
            data = dict(value)
        self._loading = True
        try:
            for name, val in data.items():
                if (editor := self._editors.get(name)) is None:
                    self._kept_values[name] = val
                else:
                    cast("_Editor", editor).set_value(val)
        finally:
            self._loading = False
        self._update_sections(auto_expand=auto_expand)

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

    def _on_edit(self, *_):
        if self._loading:
            return
        self._update_sections(auto_expand=False)
        self.edited.emit()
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

    def _validate(self) -> M | None:
        try:
            instance = self._model_cls.model_validate(self.get_raw_value(), by_name=True)
        except pydantic.ValidationError as e:
            self._set_errors(e.errors(include_url=False))
            return None
        self._set_errors([])
        return instance

    def _set_errors(self, errors: Sequence[ErrorDetails]):
        new: dict[str, str] = {}
        for err in self._collapse_field_errors(errors):
            path = ".".join(str(p) for p in err["loc"]) or ROOT_KEY
            new[path] = f"{new[path]}\n{err['msg']}" if path in new else err["msg"]
        self._show_errors(new)
        if new != self._errors:
            self._errors = new
            self._update_error_labels()
            self.errors_changed.emit(dict(new))

    def _collapse_field_errors(
        self, errors: Sequence[ErrorDetails]
    ) -> list[ErrorDetails]:
        """Give each field one error at the field itself.

        A union-typed field (`int | float | str`) gets one error per member
        (`value.int`, `value.float`, ...), a list field one per item (`items.0`):
        they are merged into the most relevant one, at the field (`value`). An empty
        field (None) failing only type checks says "Enter a value"
        (`EMPTY_VALUE_MESSAGE`). Other errors at the field itself are kept (joined);
        nested models collapse the errors of their own fields the same way.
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
            else:
                result.append(entry)
        return result

    def _collapse_errors_of(
        self, name: str, errors: list[ErrorDetails]
    ) -> list[ErrorDetails]:
        """Return the error(s) to show for field `name` (see `_collapse_field_errors`)."""
        editor = self._editors[name]
        if isinstance(editor, ModelEditor):
            own = [e for e in errors if len(e["loc"]) == 1]
            sub = [e | {"loc": e["loc"][1:]} for e in errors if len(e["loc"]) > 1]
            collapsed = editor.form._collapse_field_errors(sub)
            return own + [e | {"loc": (name, *e["loc"])} for e in collapsed]
        if self.get_raw_value().get(name) is None and all(
            e["type"].endswith("_type") for e in errors
        ):
            return [errors[0] | {"loc": (name,), "msg": self._tr(EMPTY_VALUE_MESSAGE)}]
        if own := [e for e in errors if len(e["loc"]) == 1]:
            return own  # errors of the field itself (e.g. a field validator)
        best = min(errors, key=_error_relevance)
        return [best | {"loc": (name,)}]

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
                editor.form._show_errors(sub)
                editor.form._errors = sub
                editor.form._update_error_labels()

    def _update_error_labels(self):
        handled: set[str] = set()
        for name, label in self._error_labels.items():
            msg = self._errors.get(name)
            has_nested_error = False
            if isinstance(self._editors[name], ModelEditor):
                nested = {k for k in self._errors if k.startswith(f"{name}.")}
                handled |= nested
                has_nested_error = bool(nested)
            label.setText(msg or "")
            label.setVisible(bool(msg))
            if (msg or has_nested_error) and (
                section_name := self._field_section.get(name)
            ):
                self._sections[section_name].set_expanded(True)
            handled.add(name)
        rest = [msg for path, msg in self._errors.items() if path not in handled]
        self._root_error.setText("\n".join(rest))
        self._root_error.setVisible(bool(rest))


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
