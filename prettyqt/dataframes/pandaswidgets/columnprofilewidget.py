"""`ColumnProfileWidget`: basic statistics and top values of one column."""

import functools
from typing import TYPE_CHECKING, Any, ClassVar

from prettyqt import constants, core, widgets
from prettyqt.dataframes.delegates import ValueColorDelegate
from prettyqt.dataframes.frames import (
    ColumnInfo,
    ColumnStats,
    FrameSource,
    as_source,
    format_name,
)
from prettyqt.dataframes.pandasmodels.backgroundscans import (
    SYNC_SCAN_ROWS,
    BackgroundScans,
)
from prettyqt.dataframes.pandasmodels.dataframeholder import DataFrameHolder
from prettyqt.dataframes.pandasmodels.dataframemodel import DataFrameModel
from prettyqt.dataframes.utils import icons
from prettyqt.dataframes.utils.i18n import N_, TranslatableHeaderMixin, TranslateMixin


if TYPE_CHECKING:
    from collections.abc import Sequence

    from prettyqt.dataframes.utils.i18n import Translate
    from prettyqt.dataframes.utils.qttypes import IndexLike


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return format(value, ".6g")
    return str(value)


class TopValuesModel(TranslatableHeaderMixin, core.AbstractTableModel):
    """Most frequent values of a column: value, count and share of all rows."""

    HEADER: ClassVar[list[str]] = [N_("Value"), N_("Count"), N_("Share")]

    def __init__(
        self,
        top: Sequence[tuple[Any, int]] = (),
        total: int = 0,
        *,
        translate: Translate | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._translate = translate
        self._top = list(top)
        self._total = total
        self._max = max((count for _, count in self._top), default=0)

    def rowCount(self, parent: IndexLike | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._top)

    def columnCount(self, parent: IndexLike | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.HEADER)

    def data(  # noqa: PLR0911
        self,
        index: IndexLike,
        role: int = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        value, count = self._top[index.row()]
        match role, index.column():
            case constants.DISPLAY_ROLE, 0:
                return format_name(value)
            case constants.DISPLAY_ROLE, 1:
                return str(count)
            case constants.DISPLAY_ROLE, 2:
                return f"{count / self._total:.1%}" if self._total else ""
            case constants.ALIGNMENT_ROLE, 1 | 2:
                return constants.ALIGN_RIGHT | constants.ALIGN_V_CENTER
            case DataFrameModel.Roles.NormalizedRole, 2:
                return count / self._max if self._max else None
            case constants.USER_ROLE, _:
                return value
        return None


class ColumnProfileWidget(TranslateMixin, widgets.Widget):
    """Basic statistics and the most frequent values of one column of any frame.

    Shows dtype, row / null / unique counts, min / max / mean / std and the top values
    with a share bar. All are exact by default. With `sample_top_values=True`, the unique
    count of a large column of mostly distinct values is an estimate ("≈") and its top
    values come from a sample (`sample_note` says so): much faster and with less memory.

    `set_column()` computes the statistics (`FrameSource.describe`, a full column
    scan): right away for frames up to `sync_scan_rows` rows, else in a worker thread
    (the values show "…" until `stats_ready` is emitted; selecting another column
    drops the pending result). An application with its own workers can compute them
    there and pass the result to `set_stats()`, which must run on the GUI thread.

    The field labels (`FIELDS`) and the top values header go through `translate`
    (`str -> str`, e.g. gettext); `set_translate()` / `retranslate()` switch the
    language at runtime (see `prettyqt.dataframes.utils.i18n`).
    """

    stats_ready = core.Signal(object, object)
    """(ColumnInfo, ColumnStats) shown after a background `set_column()`."""

    FIELDS: ClassVar = (
        N_("Rows"),
        N_("Nulls"),
        N_("Unique"),
        N_("Min"),
        N_("Max"),
        N_("Mean"),
        N_("Std"),
    )

    def __init__(
        self,
        df: Any = None,
        column: Any = None,
        *,
        top: int = 10,
        sample_top_values: bool = False,
        translate: Translate | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._translate = translate
        self.top = top
        self.sample_top_values = sample_top_values
        """Allow sampled statistics (`describe(sample=True)`), from the next column on."""
        self.sync_scan_rows = SYNC_SCAN_ROWS
        """Frames with more rows are profiled in a worker thread."""
        self._scans = BackgroundScans(parent=self)
        self._scans.ready.connect(self._on_stats_ready)
        self._pending_info: ColumnInfo | None = None
        layout = self.set_layout("vertical", margin=4)
        self.title = widgets.Label()
        self.title.setTextFormat(constants.TextFormat.RichText)
        layout.add(self.title)
        form = widgets.FormLayout()
        self.value_labels: dict[str, widgets.Label] = {}
        self.field_labels: dict[str, widgets.Label] = {}
        for name in self.FIELDS:
            label = widgets.Label()
            label.set_text_interaction("by_mouse")
            self.value_labels[name] = label
            self.field_labels[name] = widgets.Label()
            form.addRow(self.field_labels[name], label)
        layout.add(form)
        self.top_table = widgets.TableView(selection_behavior="rows")
        self.top_table.v_header.hide()
        self.top_table.set_delegate(ValueColorDelegate(mode="bar"), column=2)
        layout.add(self.top_table)
        self.sample_note = widgets.Label()
        self.sample_note.setWordWrap(True)
        self.sample_note.hide()
        layout.add(self.sample_note)
        self._sample_size: int | None = None
        self.retranslate()
        self.clear()
        if df is not None and column is not None:
            self.set_column(df, column)

    def retranslate(self):
        """Re-show the labels with the current `translate` callable."""
        for name, label in self.field_labels.items():
            label.set_text(f"{self._tr(name)}:")
        self._show_sample_note()
        if isinstance(model := self.top_table.model(), TopValuesModel):
            model.set_translate(self._translate)

    def clear(self):
        self._scans.reset()
        self.title.set_text("")
        for label in self.value_labels.values():
            label.set_text("")
        self._set_top_model(TopValuesModel(translate=self._translate, parent=self))
        self._sample_size = None
        self._show_sample_note()

    def _show_sample_note(self):
        if self._sample_size is None:
            self.sample_note.hide()
            return
        text = self._tr(
            N_(
                "Most values are distinct: top values counted in a random sample of"
                " {rows} rows, unique count estimated."
            )
        )
        self.sample_note.set_text(text.format(rows=f"{self._sample_size:,}"))
        self.sample_note.show()

    def set_column(self, df: Any, column: Any):
        """Profile a column (position or label) of a frame, source or holder."""
        source = df.source if isinstance(df, DataFrameHolder) else as_source(df)
        if source is None:
            self.clear()
            return
        pos = self._position(source, column)
        info = source.columns[pos]
        self._scans.reset()  # drop the result for a previous column
        describe = functools.partial(source.describe, pos, top=self.top)
        if self.sample_top_values:  # only then: other sources may not know `sample`
            describe = functools.partial(describe, sample=True)
        if source.row_count <= self.sync_scan_rows:
            self.set_stats(info, describe())
            return
        self._show_pending(info)
        self._pending_info = info
        self._scans.get(pos, describe)

    def is_scanning(self) -> bool:
        """True while `set_column()` computes the statistics in a worker."""
        return self._scans.is_pending()

    def _show_pending(self, info: ColumnInfo):
        self._show_title(info)
        for label in self.value_labels.values():
            label.set_text("…")
        self._set_top_model(TopValuesModel(translate=self._translate, parent=self))
        self._sample_size = None
        self._show_sample_note()

    def _on_stats_ready(self, _pos: int, stats: ColumnStats | None):
        info = self._pending_info
        if stats is None or info is None:  # describe failed (logged by the worker)
            self.clear()
            return
        self.set_stats(info, stats)
        self.stats_ready.emit(info, stats)

    def _set_top_model(self, model: TopValuesModel):
        old = self.top_table.model()
        self.top_table.set_model(model)
        if old is not None:
            old.deleteLater()

    def _show_title(self, info: ColumnInfo):
        self.title.set_text(f"<b>{info.label}</b> &nbsp; {info.dtype}")
        self.setWindowIcon(icons.icon_for_kind(info.kind))

    @staticmethod
    def _position(source: FrameSource, column: Any) -> int:
        names = [info.name for info in source.columns]
        if column in names:
            return names.index(column)
        if isinstance(column, int) and 0 <= column < len(names):
            return column
        msg = f"No column {column!r}"
        raise KeyError(msg)

    def set_stats(self, info: ColumnInfo, stats: ColumnStats):
        """Show precomputed statistics (GUI thread); drops a pending `set_column()`."""
        self._scans.reset()
        self._pending_info = None
        self._show_title(info)
        share = f" ({stats.null_count / stats.count:.1%})" if stats.count else ""
        values = {
            "Rows": str(stats.count),
            "Nulls": f"{stats.null_count}{share}",
            "Unique": _fmt(stats.unique)
            if stats.sample_size is None or stats.unique is None
            else f"≈{_fmt(stats.unique)}",
            "Min": _fmt(stats.min),
            "Max": _fmt(stats.max),
            "Mean": _fmt(stats.mean),
            "Std": _fmt(stats.std),
        }
        for name, text in values.items():
            self.value_labels[name].set_text(text)
        total = stats.count if stats.sample_size is None else stats.sample_size
        self._set_top_model(
            TopValuesModel(stats.top, total, translate=self._translate, parent=self)
        )
        self._sample_size = stats.sample_size
        self._show_sample_note()
