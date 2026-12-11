# AGENTS.md

## Overview

PrettyQt is a "pythonic" layer over the whole Qt 6 API, running on either PyQt6 or
PySide6. Each Qt class gets a subclass (Q-prefix dropped) that keeps the original Qt API
and adds snake_case helpers, string-instead-of-enum setters/getters, `__dunder__` methods
and extra kwargs. On top of that it ships its own widgets, item models, proxy models,
delegates, validators and tooling. Copier-managed (`copier-phil65`, see `.copier-answers.yml`):
project-specific deviations in `pyproject.toml` / CI are marked "Project-specific"; keep them
on `copier update` (flat layout, both Qt bindings in CI, ty overrides, gh-pages docs).

## Architecture

- `prettyqt/qt/` — binding shim (QtPy-style). `prettyqt/qt/__init__.py` picks the binding:
  an already-imported binding wins, then `QT_API` (`pyqt6` default, or `pyside6`), then the
  other one. Each `prettyqt/qt/Qt<Module>/__init__.py` does `from PyQt6.Qt<Module> import *`
  or the PySide6 equivalent and papers over binding differences. All other code imports Qt
  only via `prettyqt.qt` (never `PyQt6` / `PySide6` directly).
- One package per Qt module, lowercase without `Qt` prefix: `core`, `gui`, `widgets`,
  `network`, `charts`, `multimedia`, `quick`, `qml`, `pdf`, `webenginewidgets`, ...
  (`QtHelp` → `qthelp`). Each `__init__.py` star-imports the raw Qt module (so
  `widgets.QWidget` still exists), then imports the wrappers in **dependency order**
  (base classes/mixins first), sets `QT_MODULE = Qt<Module>` and lists `__all__`.
  Packages with `QT_MODULE` are "Qt-based"; the rest are add-ons.
- One wrapper class per file, file name = lowercased class name
  (`prettyqt/widgets/checkbox.py` → `widgets.CheckBox`). Pattern:
  `class CheckBox(widgets.AbstractButtonMixin, widgets.QCheckBox)`. Abstract/base Qt
  classes get a `FooMixin` plus a concrete `Foo(FooMixin, QFoo)` so subclasses can reuse the
  mixin (`WidgetMixin`, `ObjectMixin`, `AbstractItemModelMixin`, ...). Files often end with
  an `if __name__ == "__main__":` demo.
- Core mechanics live in `prettyqt/core/object.py` (`ObjectMixin`): kwargs in the
  constructor are camel-cased and string values mapped to enums via `_get_map()`, which every
  mixin extends via `super()._get_map() | {...}`.
- Enum ↔ string mapping: `prettyqt/constants/__init__.py` (re-exports `Qt.*` enums plus
  `bidict`s like `CHECK_STATE` with matching `...Str` `Literal` types). Module-specific
  bidicts sit next to the class. `prettyqt.utils.bidict.get_enum_value()` accepts str or enum;
  invalid values raise `prettyqt.utils.InvalidParamError`.
- Layering: `core` must not import `gui`, `gui` must not import `widgets`, etc. (mirrors Qt).
  `prettyqt/widgets/__init__.py` imports `validators`, `itemdelegates` and `custom_widgets`
  at the end (registration side effects).
- Add-on packages: `custom_widgets/` (80+ own widgets, `editors/`, `layouts/`,
  `itemviews/`, `regexeditor/`, ...), `itemmodels/` (tree/table models for python objects,
  dataclasses, json, fsspec, ...; `proxies/` holds proxy models), `itemdelegates/`,
  `validators/`, `eventfilters/`, `animations/`, `iconprovider/` (qtawesome-style font icons,
  fonts in `iconprovider/fonts/`), `syntaxhighlighters/`, `debugging/`, `ipython/`, `custom_network/`,
  `utils/` (helpers, `datatypes.py` type conversions, `classhelpers.py`, `proxifier.py`).
- `dataframes/` (ex cutepandas, merged 2026-12; `dataframes` extra: numpy, pandas,
  pyarrow; `polars` extra): models, delegates and viewers for pandas / pyarrow / polars
  frames. Not in `prettyqt.__all__` (optional deps), documented in
  `docs/features/dataframes.md`. Layout:
  - `frames/` (Qt-free): `FrameSource` protocol (`fetch` -> `ColumnChunk`, stats,
    optional `SortableSource` / `PermutableSource` / `EditableSource`), adapters
    `PandasSource` / `ArrowSource` / `PolarsSource` (`as_source` picks one; polars is
    imported only in `polarssource.py`), `Kind` (dtype family), `formatters.py`,
    `chunkcache.py` (thread-safe LRU with generations).
  - `pandasmodels/`: `DataFrameModel` (windowed, any backend), header models,
    `SchemaModel`, `CategoryModel`, the pandas editing models, `DataFrameHolder` and
    the NumPy-mask filter proxies (`pandasindexfilterproxymodel.py`, pandas only).
  - `pandaswidgets/`: `DataFrameViewer` / `GridDataFrameViewer` /
    `SimpleDataFrameViewer` (shared `SortController`; `_viewer_style.py` paints through
    palettes and delegates, no style sheets: QStyleSheetStyle slows painting),
    `ColumnProfileWidget`, `DataFrameWidget` and friends. `delegates/`, `utils/`
    (`icons.py`, `i18n.py` with `N_` / `TranslateMixin`, `qttypes.py`).
  - A model **replaces** its frame (`self.df = ...`, built completely first): the
    `DataFrameHolder` shared by several models notifies the others only on assignment.
    Sorting: `sort_mode="copy"` replaces the frame, `"permutation"` keeps a row order
    (`holder.row_order`, computed in a worker, stale results dropped). Row marks are
    display-only (`holder.row_marks`). GUI thread for Qt methods, holder and widgets;
    `prefetch`, `compute_sort_permutation`, `ChunkCache` and `FrameSource` reads on any
    thread. New fixed English labels: `N_` and `self._tr(...)`.
  - Showing a frame must not scan whole columns on the GUI thread: above
    `SYNC_SCAN_ROWS` (`pandasmodels/backgroundscans.py`, `BackgroundScans`: one worker,
    results as `ready(key, value)`, `reset()` drops stale ones) value ranges, schema
    null counts and column profiles run in the worker (tests set `sync_scan_rows = 0`
    to exercise it). Scans that hold the GIL (object columns) run in steps
    (`pandassource._GIL_STEP`), or the GUI waits for the worker.
  - Tests: `tests/dataframes/` (skipped without pandas / pyarrow); `test_frames.py`
    and `test_dataframemodel.py` run every test per backend (`BACKENDS`).
- `prettyqt/__init__.py`: `import_all()` imports every subpackage in `__all__`, logging
  (not raising) when a binding lacks a module.
- `prettyqtmarkdown/` + `prettyqt/docs/` (entry point: `prettyqt/docs/gen_pages.py`): mknodes-based docs
  generation (needs the `docs` group / `mknodes`, not a runtime dependency).

## Where to look

| Task | Location |
| --- | --- |
| Wrap a new Qt class | new file in `prettyqt/<module>/`, import it in that package's `__init__.py` after its bases, add to `__all__` |
| Add a custom widget | `prettyqt/custom_widgets/<name>.py` (or a subpackage), export in `prettyqt/custom_widgets/__init__.py` |
| Add an item model / proxy | `prettyqt/itemmodels/`, `prettyqt/itemmodels/proxies/` |
| Binding differences, import fallbacks | `prettyqt/qt/Qt<Module>/__init__.py` |
| Enum ↔ string maps | `prettyqt/constants/__init__.py`, or the class's module |
| Argument type conversion | `prettyqt/utils/datatypes.py` |
| Docs site structure | `prettyqt/docs/gen_pages.py`, `prettyqt/docs/build_root.py`, `prettyqt/docs/build_index.py`, `prettyqt/docs/SUMMARY.md` |
| Hand-written guide pages | `prettyqt/docs/api_guidelines/`, `prettyqt/docs/features/` |
| Dataframe models / viewers | `prettyqt/dataframes/` (`frames/` backends, `pandasmodels/`, `pandaswidgets/`) |
| PyInstaller hook | `prettyqt/__pyinstaller/` |
| Tests | `tests/test_<module>.py` (one file per package), fixtures in `tests/conftest.py` |

## Commands

```bash
uv sync --extra pyside6 --extra addons     # or --extra pyqt6; extras swap the binding
QT_QPA_PLATFORM=offscreen uv run pytest   # headless; CI uses xvfb instead
uv run pytest --doctest-modules           # CI's PySide6 run
QT_API=pyside6 uv run pytest              # force a binding when both are installed
uv run ruff check . && uv run ruff format --check .
uv run ty check                           # needs both bindings: uv sync --all-extras
uv run mknodes build               # docs (slow: generates a page per class)
uv build
```

`duties.py` wraps these (`duty test`, `duty lint`, `duty lint_check`, `duty version`).
CI: `.github/workflows/build.yml` (`test` job: ruff, pytest under PyQt6 and PySide6, then
`ty check` with both bindings installed, on Linux/macOS/Windows, Python 3.14 + 3.15 required, 3.16 allowed to fail, Codecov); the
`docs` job builds the docs on every push and deploys them to gh-pages on `v*` tags; the
`release` job (tags only) publishes to PyPI (trusted publishing) and creates the GitHub
release (git-cliff notes).

## Conventions

- Python >= 3.14, no `from __future__ import annotations` (PEP 649; banned via ruff TID251), ruff (line length 90, preview
  format). Typing uses `Literal` string aliases (`...Str`) for enum-accepting APIs.
- Naming: setters `set_foo()`, getters `get_foo()` (to avoid clashing with Qt's `foo()`),
  string values for enums. Never break the inherited Qt signature; only add.
- Keep wrappers thin and binding-agnostic; anything binding-specific goes in `prettyqt/qt/`
  or behind `prettyqt.qt.API` / `PYSIDE6` / `PYQT6` checks.
- Tests are flat functions using pytest-qt's `qtbot` / `qapp` (app class is
  `widgets.Application`, see `tests/conftest.py`). Modules missing from a binding are skipped
  with `pytest.importorskip`.

## Type checking (ty)

`ty check` runs in the pre-commit hook and CI and must pass (warnings fail too).

- Type checkers see PySide6 only: each `prettyqt/qt/Qt<Module>/__init__.py` has an
  `if TYPE_CHECKING:` branch importing PySide6 in front of the runtime binding switch
  (checking against both stub sets at once takes minutes and >10 GB). Both bindings share
  the Qt API; PyQt6-only modules (`scintilla`, the designer plugins) have a ty override.
- Mixins get a type-checking-only Qt base, so `self` is "mixin & Qt class":

  ```python
  if TYPE_CHECKING:
      _FrameBase = QtWidgets.QFrame
  else:
      _FrameBase = object


  class FrameMixin(widgets.WidgetMixin, _FrameBase): ...
  ```

  The base is the most derived Qt class all users of the mixin share. At runtime the base
  is `object`, so MRO, metaclass and signal registration are unchanged. New mixins follow
  this pattern; add-on mixins for item models use `core.AbstractItemModel` as base.
- `incompatible-method-override` / `lost-keyword-for-regular-parameter` are off rule-wide:
  the mixins override Qt methods with friendlier signatures on purpose.
- Qt getters are typed with the Qt base class, but prettyqt installs its own subclasses
  (scrollbars, headers, layouts, documents): accessors `cast()` to the prettyqt class.
- Stub gaps (e.g. `getRgb()` typed `object`, `staticMetaObject`, `sip.voidptr`, None
  arguments that unset) get a targeted `# ty: ignore[<rule>]` with a short reason.

## Checking your work: screenshots, widget trees, models

Look at a widget instead of guessing: everything runs headless (`QT_QPA_PLATFORM=offscreen`).

- `prettyqt.debugging` (`prettyqt/debugging/inspector.py`): `capture(widget, path)` saves a
  PNG; `inspect_tree(root)` returns the widget tree (`Class#objectName [x,y WxH] text=...`)
  plus layout warnings (`clipped-label`, `cramped-button`, `zero-size`, `out-of-bounds`);
  `UIInspector(root, out_dir=...)` drives multi-state scenarios (`resize`, `pump`,
  `wait_until`, `capture_targets`, `write_manifest`); `ensure_offscreen()`, `pump()`,
  `wait_until()`, `find_widget()` for scripts. In a test: assert `inspect_tree(w)[1] == []`.
- Agent skill `qt-screenshots` (if installed): `qt_shot.py pkg.module:factory --size 800x600
  --tree --target window,<objectName> --out DIR` captures PNGs, the tree and the warnings in
  one call. Read the PNG and the tree together: the tree says why, the image shows what.
- Give widgets an `object_name=` so they can be targeted and found in the tree.
- Item models: every model and proxy has an entry in `tests/test_itemmodels_contract.py`
  (`MODELS`, `INFINITE_MODELS`, `PROXIES`), which runs Qt's `QAbstractItemModelTester` via
  pytest-qt's `qtmodeltester`; add new ones there. It checks structure with static,
  read-only data only: test editing (`setData`/`flags`), inserts/removes and their signals
  separately (`qtbot.waitSignal`, `prettyqt.test.SignalSpy`).
  `prettyqt.test.AbstractItemModelTester(model)` runs the same checks live in a demo.
- Model contents as text: `prettyqt.debugging.dump_model(model_or_view)` prints the rows
  indented by level, with headers; options `roles=["display", "edit", "checkstate"]`,
  `flags=True`, `fetch_more=True` (lazy models), `max_depth`, `max_rows`. Given a view it
  uses the view's root index and visible columns. Use it in tests and when debugging models
  instead of guessing from a screenshot.

## Pitfalls

- Downstream projects depend on `prettyqt[pyside6]`: be conservative with public API changes.
- Binding gaps: `scintilla` (QScintilla) is PyQt6-only; `scxml` is PySide6-only;
  `designer` exports different plugin classes per binding; PyQt6's QtPdf ships in the separate `PyQt6-Pdf` wheel.
- Many add-on modules import optional libs (`pydantic`, `attrs`, `git`, `pandas`,
  `IPython`/`qtconsole`, `fsspec`, `PIL`, `mknodes`) lazily or only when that module is
  imported; they are not runtime dependencies. Eager imports must be declared in
  `[project] dependencies`.
  `custom_widgets.PydanticForm` / `PydanticDialog` (extra `pydantic`, also in `addons`)
  are exported lazily via `custom_widgets.__getattr__`; `prettyqt/docs/build_root.py`
  loads them so they get class pages.
- Import order in package `__init__.py` files matters (bases before subclasses).
- Tests need a display: set `QT_QPA_PLATFORM=offscreen` (or run under xvfb).
- Apps with worker threads: CPython's automatic gc can run on a worker and free Qt
  objects held in reference cycles there (PySide6 segfaults). Apps call
  `prettyqt.utils.guithreadgc.enable()` after creating the application; it collects
  from a GUI-thread timer instead (`prettyqt/docs/features/threads.md`).
- `prettyqt/qt/` and `docs/` are excluded from ruff.
