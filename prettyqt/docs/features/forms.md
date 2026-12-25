## Forms from pydantic models

`custom_widgets.PydanticForm` builds an editor widget per field of a pydantic v2 model
and validates the input with the model. Install the `pydantic` extra
(`pip install prettyqt[pydantic]`, also part of `addons`).

```py
import enum
import pathlib
from typing import Literal

import pydantic

from prettyqt import custom_widgets, widgets


class Method(enum.Enum):
    LINEAR = "linear"
    NEAREST = "nearest"


class FillParams(pydantic.BaseModel):
    column: str = pydantic.Field(title="Column", description="Column to fill")
    method: Method = Method.LINEAR
    limit: int | None = pydantic.Field(None, ge=1)
    factor: float = pydantic.Field(1.0, gt=0, json_schema_extra={"step": 0.1, "suffix": " x"})
    direction: Literal["forward", "backward"] = "forward"
    output: pathlib.Path | None = None


app = widgets.app()
form = custom_widgets.PydanticForm(FillParams, debounce_ms=200)
form.value_changed.connect(print)  # validated FillParams instance (GUI thread)
form.errors_changed.connect(print)  # {"field": "message"}, empty when valid
form.show()
app.exec()
```

Field types and their editors:

| Type | Editor |
| --- | --- |
| `str` | line edit (`multiline` hint: plain text edit) |
| `int`, `float` | spin box; range from `ge` / `gt` / `le` / `lt`, step from `multiple_of` |
| `bool` | check box |
| `SecretStr`, `SecretBytes` | password line edit |
| `Literal[...]`, `Enum` | combo box |
| `list[str]` (also `int` / `float` items) | comma-separated line edit (`multiline`: one item per line) |
| `list[Literal]`, `list[Enum]` | checkable list |
| `list[Model]` (simple fields) | rows: one editor per field, "+ Add row", remove per row |
| `pathlib.Path` | file chooser button |
| `Optional[X]` | check box enabling the editor (`None` when unchecked) |
| nested `BaseModel` | group box with a sub-form (checkable when optional) |
| anything else | JSON line edit |

Fields the user does not edit keep the value loaded with `set_value()`, also when the
editor can't show it exactly (e.g. more decimals than the `decimals` hint).

UI hints go into `json_schema_extra`: `widget`, `placeholder`, `multiline`, `step`,
`decimals`, `prefix`, `suffix`, `mapping` (`{value: label}` or `[[value, label], ...]`
combo box), `choices` (flat list or JSON-serializable `[[value, label], ...]` pairs),
`editable`, `optional_checkbox` (`False` to omit the `OptionalEditor` check box),
`none_text` (`specialValueText` for `int | None` spin boxes), `empty_as_none` (empty
`list[str] | None` and cleared text of an editable combo box of an `X | None` field
become `None`; an editable combo box whose choices include `None` does that anyway), `section` / `section_expanded` (collapsible group
with a modified-count badge that auto-expands on non-default values or validation
errors), `file_mode`, `mode`, `extensions`, `readonly`, `hidden`, `when` (see below),
`placeholder_format` (row cells, see below). App-specific editors
(e.g. a column chooser) are passed as `widget_factories={"column": factory}` and
selected with `json_schema_extra={"widget": "column"}`; a factory gets
`(field_name, field_info, hints)` and returns a widget with `get_value()`,
`set_value()` and a `value_changed` signal (set `handles_none = True` on the widget to
skip the `OptionalEditor` wrapper automatically).

Labels come from `title` (fallback: the field name), tooltips from `description`.
To translate them, pass a translation function: titles, descriptions, placeholders,
prefixes / suffixes, `none_text`, `mapping` / paired `choices` labels, section titles
and the optional check-box tooltip go through it, so they can be gettext msgids (marked
with `N_()`). After a language change, `retranslate()` updates the texts in place
(values and errors are kept, nested forms and sections included):

```py
form = custom_widgets.PydanticForm(FillParams, translate=i18n.gettext)
...
i18n.set_language("de")
form.retranslate()
```

List editors grow with their content: checkable lists and one-item-per-line text
lists show 3 to 8 rows without a scroll bar of their own (a long list scrolls from 8
rows on; `fit_rows(view, rows)` does the same for your own item views). In a narrow
form, a field too wide for the space next to its label goes below the label.

### Rows for lists of models

A `list[Model]` field whose model has only simple fields (`str`, `int`, `float`,
`bool`, `Literal`, `Enum`, `str | None`) is edited as rows (`ModelListEditor`): a
header with the field titles, one editor per field, a remove button per row and
"+ Add row". A new list starts with `min_length` empty rows; those rows can't be
removed. Cells use the same `widget_factories` as the form, so a factory for
`"widget": "column"` also gives the column cells of each row; `get_cells("column")`
returns them. The `placeholder_format` hint shows what an empty text cell stands for:

```py
class Aggregation(pydantic.BaseModel):
    column: str = pydantic.Field(title="Column", json_schema_extra={"widget": "column"})
    func: Literal["sum", "mean", "max"] = pydantic.Field("sum", title="Function")
    name: str | None = pydantic.Field(
        None, title="Result name", json_schema_extra={"placeholder_format": "{column}_{func}"}
    )


class GroupBy(pydantic.BaseModel):
    by: list[str] = pydantic.Field(min_length=1)
    aggregations: list[Aggregation] = pydantic.Field(min_length=1)


form = custom_widgets.PydanticForm(GroupBy, widget_factories={"column": make_column_combo})
```

### Conditional fields

`json_schema_extra={"when": {"algorithm": ["dbscan", "optics"]}}` shows the field only
while `algorithm` holds one of these values (a single value works too; `Enum` members
match their value). A section whose fields are all hidden is hidden too. When a choice
hides a non-required field whose value is invalid, the field goes back to its default,
so no invisible error keeps the form invalid; the error of a hidden required field
shows at the bottom of the form, with the field's title.

```py
class Cluster(pydantic.BaseModel):
    algorithm: Literal["kmeans", "dbscan"] = "kmeans"
    n_clusters: int = pydantic.Field(3, ge=2, json_schema_extra={"when": {"algorithm": "kmeans"}})
    eps: float = pydantic.Field(0.5, gt=0, json_schema_extra={"when": {"algorithm": "dbscan"}})
```

### Errors

Validation errors are shown below the field, model-level errors below the form.
`get_value()` validates and returns the model (or `None`), `set_value()` takes a
model instance or a dict.

Errors are plain sentences instead of pydantic's messages: "Enter a whole number.",
"Enter 1 or more.", "Choose a value.", "Add at least one row.", "Enter at most 3
characters."; a row editor names the row ("Row 2: Enter a value."). Errors raised by
your validators keep their text (without pydantic's "Value error, " prefix); error types
without a text of their own keep pydantic's message. The texts are msgids passed
through `translate` (`pydanticform.MESSAGES` lists them all for a message catalog).
For own wordings, override `error_text()`; it gets the error, the field (also the
field of a row cell) and its editor:

```py
from prettyqt.custom_widgets import pydanticform


class ParamsForm(custom_widgets.PydanticForm):
    def error_text(self, error, spec=None, editor=None):
        if pydanticform.is_empty_error(error) and spec and spec.hints.get("widget") == "column":
            return _("Choose a column.")  # your gettext
        return super().error_text(error, spec, editor)
```

A form for a new object should not greet the user with red text: with
`defer_errors=True`, a field shows its error only once the user edited it.
`get_errors()` still returns every error (so an OK / Apply button can stay disabled),
`visible_errors()` the shown ones; `reveal_errors()` shows all of them (call it when the
user presses OK on an invalid form). Rows just added by "+ Add row" keep their errors
quiet until a cell of the row is edited or `reveal_errors()` is called, also without
`defer_errors`. `field_edited(name)` is emitted on every user edit, with the field's
name.

`custom_widgets.PydanticDialog(model)` wraps the form with OK / Cancel; OK is
enabled only while the input is valid.
`PydanticDialog.get_model_instance(FillParams)` runs it modally.
It takes `translate` as well (also applied to the window title) and has
`retranslate()`.

## Code editor

`custom_widgets.CodeEditor` is a plain text editor with line numbers and Pygments
syntax highlighting (`language="python"` by default):

```py
editor = custom_widgets.CodeEditor()
editor.set_text(code)  # keeps cursor / scroll position, undoable
editor.add_line_marker(3, "SyntaxError: invalid syntax")  # kind: error / warning / info
editor.set_line_markers({1: "unused import"}, kind="warning")  # replace all markers
editor.clear_line_markers()
editor.set_read_only()
```

Marked lines are tinted; hovering them (or their line number) shows the messages.

## Command palette

`custom_widgets.CommandPalette` is a frameless popup with a fuzzy-filtered list of
`QAction`s (Enter triggers the selected one, Escape closes it):

```py
palette = custom_widgets.CommandPalette()
palette.install_to(window)
window.add_shortcut("Ctrl+Shift+P", palette.show)
palette.add_actions(actions)  # append
palette.set_actions(other_actions)  # replace all (e.g. after the registry changed)
palette.clear()
palette.get_actions()
```

Action texts are read when the list is shown; after re-texting actions (language
change), call `set_actions(palette.get_actions())` to refresh the list.
