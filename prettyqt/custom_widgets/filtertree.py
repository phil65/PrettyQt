"""A search field over a tree of grouped rows (icon, title, one-line description).

`FilterTree` is a browser for a list of commands, tools or templates: rows grouped
under collapsible headers, an optional "recently used" group on top and a search
field which filters synchronously while typing.

- Every word typed must match (default `WordMatcher`: in the title, the description
  or the keywords, case-insensitive); the matches are highlighted and the best match
  is selected, so Enter in the search field activates it. `FuzzyMatcher` matches the
  characters in order instead (like `CommandPalette`); own matchers implement
  `Matcher`.
- Disabled rows stay visible, look disabled and show why in the tooltip
  (`disabled_reason`); activating one emits `blocked_item_activated`.
- Keys: Down / Page Down move from the search field into the tree, Up on the first
  row goes back, typing in the tree goes to the search field, Enter activates the
  current row (on a group header: opens / closes it), Esc clears the search.
- Clicking a row activates it (rows are commands, not objects to select first);
  clicking a group header opens / closes it.

It is a plain `QWidget` with plain Qt classes inside (`QLineEdit`, `QTreeWidget`), so
it fits into applications built with the plain `prettyqt.qt` classes, too. (It is not
a `widgets.Widget`: without that base it has no reference cycle, so it is freed as soon
as it is unreferenced, never by a garbage-collector run in the middle of its Python
item painting.)
"""

from collections.abc import Mapping, Sequence
import dataclasses
import logging
from typing import TYPE_CHECKING, Any, Protocol

import sublime_search

from prettyqt import core, iconprovider, widgets
from prettyqt.qt import QtCore, QtGui, QtWidgets
from prettyqt.utils import colors


if TYPE_CHECKING:
    from collections.abc import Iterable

    from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)

RECENT_ID = "__recent__"
"""Group id of the "recently used" group."""

ROLE_ID = QtCore.Qt.ItemDataRole.UserRole
"""Item id of an item row (None on group rows)."""
ROLE_GROUP = QtCore.Qt.ItemDataRole.UserRole + 1
"""Group id of a group row."""
ROLE_DESCRIPTION = QtCore.Qt.ItemDataRole.UserRole + 2
ROLE_DISABLED = QtCore.Qt.ItemDataRole.UserRole + 3
"""Item rows: why the item is disabled ("" if it is not, None if enabled)."""
ROLE_COUNT = QtCore.Qt.ItemDataRole.UserRole + 4
"""Group rows: number of matching items while searching (None otherwise)."""

DEFAULT_MATCH_COLOR = QtGui.QColor(229, 153, 0, 110)
"""Background of matched text: a translucent amber, readable on light and dark."""

Key = QtCore.Qt.Key
Span = tuple[int, int]


@dataclasses.dataclass(frozen=True)
class FilterTreeItem:
    """A row of a `FilterTree`."""

    id: str
    """Unique id, emitted by the signals."""
    title: str
    description: str = ""
    """One line below the title (elided), also shown in the tooltip."""
    icon: datatypes.IconType = None
    """Icon or icon name (`mdi.*` names follow the palette)."""
    keywords: str | Sequence[str] = ""
    """Free text the search looks in, too (synonyms, an English name, an id)."""
    enabled: bool = True
    disabled_reason: str = ""
    """Why the item is disabled (shown in the tooltip)."""

    @property
    def keyword_text(self) -> str:
        """The keywords as one string."""
        if isinstance(self.keywords, str):
            return self.keywords
        return " ".join(self.keywords)


@dataclasses.dataclass(frozen=True)
class FilterTreeGroup:
    """A collapsible group of a `FilterTree`."""

    title: str
    items: Sequence[FilterTreeItem]
    icon: datatypes.IconType = None
    id: str | None = None
    """Group id (default: the title); keeps the open / closed state over updates."""
    expanded: bool = True
    """Open when not searching (until the user opens / closes it)."""

    @property
    def group_id(self) -> str:
        return self.id if self.id is not None else self.title


type ItemSpec = FilterTreeItem | Mapping[str, Any]
"""A `FilterTreeItem` or a mapping of its fields."""
type GroupSpec = FilterTreeGroup | tuple[str, datatypes.IconType, Sequence[ItemSpec]]
"""A `FilterTreeGroup` or a `(title, icon, items)` tuple."""


def to_item(spec: ItemSpec) -> FilterTreeItem:
    return spec if isinstance(spec, FilterTreeItem) else FilterTreeItem(**spec)


def to_group(spec: GroupSpec) -> FilterTreeGroup:
    if isinstance(spec, FilterTreeGroup):
        items = [to_item(i) for i in spec.items]
        return dataclasses.replace(spec, items=items)
    title, icon, items = spec
    return FilterTreeGroup(title=title, icon=icon, items=[to_item(i) for i in items])


# --- matching ----------------------------------------------------------------------


class Matcher(Protocol):
    """Decides which items match a query, ranks them and marks the matched text."""

    def score(self, query: str, item: FilterTreeItem) -> float | None:
        """Rank of item for a non-empty query (lower is better), None: no match."""
        ...

    def spans(self, query: str, text: str) -> list[Span]:
        """`(start, end)` ranges of text to highlight for query."""
        ...


def merge_spans(spans: Iterable[Span]) -> list[Span]:
    """Sort spans and merge overlapping / touching ones."""
    merged: list[Span] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


class WordMatcher:
    """Every word of the query must appear in the title, description or keywords.

    Case-insensitive substring matching. Ranking: the title starts with the first
    word, then: the title contains all words, then the rest (ties keep the tree
    order).
    """

    @staticmethod
    def terms(query: str) -> list[str]:
        return query.lower().split()

    def score(self, query: str, item: FilterTreeItem) -> float | None:
        terms = self.terms(query)
        if not terms:
            return 0
        haystack = f"{item.title}\n{item.description}\n{item.keyword_text}".lower()
        if not all(t in haystack for t in terms):
            return None
        title = item.title.lower()
        if title.startswith(terms[0]):
            return 0
        if all(t in title for t in terms):
            return 1
        return 2

    def spans(self, query: str, text: str) -> list[Span]:
        lower = text.lower()
        spans: list[Span] = []
        for term in self.terms(query):
            start = lower.find(term)
            while start >= 0:
                spans.append((start, start + len(term)))
                start = lower.find(term, start + 1)
        return merge_spans(spans)


class FuzzyMatcher:
    """The characters of the query appear in this order (like `CommandPalette`).

    Scored by `sublime_search.fuzzy_match` (the scorer of `FuzzyFilterProxyModel`) on
    the title, falling back to the title plus description and keywords. Spaces in
    the query are ignored.
    """

    @staticmethod
    def _pattern(query: str) -> str:
        return "".join(query.split())

    def score(self, query: str, item: FilterTreeItem) -> float | None:
        pattern = self._pattern(query)
        if not pattern:
            return 0
        matched, score = sublime_search.fuzzy_match(pattern, item.title)
        if matched:
            return -score
        text = f"{item.title} {item.description} {item.keyword_text}"
        matched, score = sublime_search.fuzzy_match(pattern, text)
        # below every title match
        return 1_000_000 - score if matched else None

    def spans(self, query: str, text: str) -> list[Span]:
        """The first occurrences of the characters, in order (all or nothing)."""
        pattern = self._pattern(query).lower()
        lower = text.lower()
        spans: list[Span] = []
        pos = 0
        for char in pattern:
            pos = lower.find(char, pos)
            if pos < 0:
                return []
            spans.append((pos, pos + 1))
            pos += 1
        return merge_spans(spans)


# --- painting ----------------------------------------------------------------------


def _get_icon(icon: datatypes.IconType) -> QtGui.QIcon:
    if icon is None:
        return QtGui.QIcon()
    try:
        return iconprovider.get_icon(icon, as_qicon=True)
    except Exception:  # noqa: BLE001 - an unknown icon name must not break the tree
        logger.debug("no icon %r", icon)
        return QtGui.QIcon()


def _mix(color: QtGui.QColor, other: QtGui.QColor, amount: float) -> QtGui.QColor:
    """Mix other into color (amount 0: color, 1: other)."""
    return QtGui.QColor.fromRgbF(
        color.redF() + (other.redF() - color.redF()) * amount,
        color.greenF() + (other.greenF() - color.greenF()) * amount,
        color.blueF() + (other.blueF() - color.blueF()) * amount,
    )


def _draw_text(
    painter: QtGui.QPainter,
    rect: QtCore.QRect,
    text: str,
    font: QtGui.QFont,
    color: QtGui.QColor,
    spans: Sequence[Span],
    match_color: QtGui.QColor,
):
    """One elided line; spans (of text) get the match background where visible."""
    metrics = QtGui.QFontMetrics(font)
    shown = metrics.elidedText(
        text, QtCore.Qt.TextElideMode.ElideRight, max(rect.width(), 0)
    )
    visible = len(shown) if shown == text else max(len(shown) - 1, 0)  # minus "…"
    height = metrics.height()
    top = rect.y() + (rect.height() - height) // 2
    for start, end in spans:
        end = min(end, visible)
        if start >= end:
            continue
        x0 = metrics.horizontalAdvance(shown[:start])
        x1 = metrics.horizontalAdvance(shown[:end])
        painter.fillRect(QtCore.QRect(rect.x() + x0, top, x1 - x0, height), match_color)
    painter.setFont(font)
    painter.setPen(color)
    align = QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft
    painter.drawText(rect, align, shown)


class FilterTreeDelegate(QtWidgets.QStyledItemDelegate):
    """Group rows: chevron, icon, bold title, match count; items: icon, two lines."""

    ICON = 18
    PAD = 6

    def __init__(self, parent: QtCore.QObject | None = None):
        super().__init__(parent)
        self.query = ""
        self.matcher: Matcher = WordMatcher()
        self.match_color = QtGui.QColor(DEFAULT_MATCH_COLOR)

    @staticmethod
    def small_font(font: QtGui.QFont) -> QtGui.QFont:
        small = QtGui.QFont(font)
        small.setPointSizeF(max(font.pointSizeF() * 0.88, 6.0))
        return small

    def _spans(self, text: str) -> list[Span]:
        return self.matcher.spans(self.query, text) if self.query.strip() and text else []

    def sizeHint(
        self,
        option: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
    ) -> QtCore.QSize:
        size = super().sizeHint(option, index)
        metrics = QtGui.QFontMetrics(option.font)
        line = max(metrics.height(), self.ICON)
        if index.data(ROLE_ID) is None or not index.data(ROLE_DESCRIPTION):
            return QtCore.QSize(size.width(), line + 2 * self.PAD)
        small = QtGui.QFontMetrics(self.small_font(option.font))
        height = metrics.height() + small.height() + self.PAD + 2
        return QtCore.QSize(size.width(), max(height, self.ICON + 2 * self.PAD))

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
    ):
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        title, icon = opt.text, QtGui.QIcon(opt.icon)
        opt.text = ""
        opt.icon = QtGui.QIcon()
        widget = opt.widget
        style = widget.style() if widget is not None else QtWidgets.QApplication.style()
        if style is None:
            return
        style.drawControl(
            QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget
        )
        selected = bool(opt.state & QtWidgets.QStyle.StateFlag.State_Selected)
        disabled = index.data(ROLE_DISABLED) is not None
        palette = opt.palette
        Group = QtGui.QPalette.ColorGroup  # noqa: N806
        Role = QtGui.QPalette.ColorRole  # noqa: N806
        group = Group.Disabled if disabled else Group.Normal
        color = palette.color(group, Role.HighlightedText if selected else Role.Text)
        if selected or disabled:
            muted = color
        else:
            # text mixed with the background: readable on light and dark palettes
            # (PlaceholderText is often left dark in hand-made dark palettes)
            muted = _mix(color, palette.color(Group.Normal, Role.Base), 0.4)
        if disabled:
            mode = QtGui.QIcon.Mode.Disabled
        elif selected:
            mode = QtGui.QIcon.Mode.Selected
        else:
            mode = QtGui.QIcon.Mode.Normal
        rect = opt.rect.adjusted(self.PAD, 0, -self.PAD, 0)
        painter.save()
        try:
            if index.data(ROLE_ID) is None:
                self._paint_group(painter, opt, index, rect, title, icon, color, muted)
            else:
                self._paint_item(
                    painter, opt, index, rect, title, icon, color, muted, mode
                )
        finally:
            painter.restore()

    def _paint_group(
        self,
        painter: QtGui.QPainter,
        opt: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
        rect: QtCore.QRect,
        title: str,
        icon: QtGui.QIcon,
        color: QtGui.QColor,
        muted: QtGui.QColor,
    ):
        # QTreeView sets State_Open on the rows it shows expanded
        expanded = bool(opt.state & QtWidgets.QStyle.StateFlag.State_Open)
        metrics = QtGui.QFontMetrics(opt.font)
        painter.setPen(muted)
        painter.setFont(opt.font)
        chevron_width = metrics.horizontalAdvance("▸ ")
        chevron = QtCore.QRect(rect.x(), rect.y(), chevron_width, rect.height())
        painter.drawText(
            chevron, QtCore.Qt.AlignmentFlag.AlignVCenter, "▾" if expanded else "▸"
        )
        x = chevron.right() + 2
        if not icon.isNull():
            top = rect.y() + (rect.height() - self.ICON) // 2
            icon.paint(painter, QtCore.QRect(x, top, self.ICON, self.ICON))
            x += self.ICON + self.PAD
        count = index.data(ROLE_COUNT)
        count_text = str(count) if count is not None else ""
        count_width = (
            metrics.horizontalAdvance(count_text) + self.PAD if count_text else 0
        )
        font = QtGui.QFont(opt.font)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        text_rect = QtCore.QRect(
            x, rect.y(), rect.right() - x - count_width, rect.height()
        )
        _draw_text(painter, text_rect, title, font, color, [], self.match_color)
        if count_text:
            painter.setFont(opt.font)
            painter.setPen(muted)
            right = QtCore.QRect(
                rect.right() - count_width, rect.y(), count_width, rect.height()
            )
            align = (
                QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight
            )
            painter.drawText(right, align, count_text)

    def _paint_item(
        self,
        painter: QtGui.QPainter,
        opt: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
        rect: QtCore.QRect,
        title: str,
        icon: QtGui.QIcon,
        color: QtGui.QColor,
        muted: QtGui.QColor,
        mode: QtGui.QIcon.Mode,
    ):
        top = rect.y() + (rect.height() - self.ICON) // 2
        icon.paint(painter, QtCore.QRect(rect.x(), top, self.ICON, self.ICON), mode=mode)
        x = rect.x() + self.ICON + self.PAD + 2
        width = rect.right() - x
        metrics = QtGui.QFontMetrics(opt.font)
        description = str(index.data(ROLE_DESCRIPTION) or "")
        if not description:
            title_rect = QtCore.QRect(x, rect.y(), width, rect.height())
            spans = self._spans(title)
            _draw_text(
                painter, title_rect, title, opt.font, color, spans, self.match_color
            )
            return
        small = self.small_font(opt.font)
        small_metrics = QtGui.QFontMetrics(small)
        y = rect.y() + (rect.height() - metrics.height() - small_metrics.height()) // 2
        title_rect = QtCore.QRect(x, y, width, metrics.height())
        spans = self._spans(title)
        _draw_text(painter, title_rect, title, opt.font, color, spans, self.match_color)
        desc_rect = QtCore.QRect(x, y + metrics.height(), width, small_metrics.height())
        spans = self._spans(description)
        _draw_text(painter, desc_rect, description, small, muted, spans, self.match_color)


# --- the tree ----------------------------------------------------------------------


class _Tree(QtWidgets.QTreeWidget):
    """The tree; Enter / click activate rows, other keys go to the FilterTree."""

    row_activated = QtCore.Signal(object)
    """(QTreeWidgetItem) clicked, or Enter pressed on it."""
    escape_pressed = QtCore.Signal()
    left_top = QtCore.Signal()
    """Up on the first visible row."""
    typed = QtCore.Signal(str)
    """Printable text typed while the tree has the focus (for the search field)."""

    def __init__(self, parent: QtWidgets.QWidget | None = None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)  # the delegate draws a chevron on group rows
        self.setIndentation(14)
        self.setUniformRowHeights(False)
        self.setExpandsOnDoubleClick(False)
        self.setMouseTracking(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self, index: QtCore.QModelIndex):
        if (item := self.itemFromIndex(index)) is not None:
            self.row_activated.emit(item)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        key = event.key()
        plain = event.modifiers() in (
            QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.KeyboardModifier.KeypadModifier,
        )
        if plain and key in (Key.Key_Return, Key.Key_Enter):
            if (item := self.currentItem()) is not None:
                self.row_activated.emit(item)
            event.accept()
            return
        if plain and key == Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        if plain and key == Key.Key_Up and self._is_first(self.currentItem()):
            self.left_top.emit()
            event.accept()
            return
        text = event.text()
        if (
            text
            and text.isprintable()
            and not text.isspace()
            and not (event.modifiers() & ~QtCore.Qt.KeyboardModifier.ShiftModifier)
        ):
            self.typed.emit(text)
            event.accept()
            return
        super().keyPressEvent(event)

    def _is_first(self, item: QtWidgets.QTreeWidgetItem | None) -> bool:
        return item is None or self.itemAbove(item) is None


class FilterTree(QtWidgets.QWidget):
    """A search field over a tree of grouped two-line rows (icon, title, description).

    ```py
    tree = FilterTree(
        [
            ("Files", "mdi.file", [
                FilterTreeItem("open", "Open…", "Open a file", "mdi.folder-open"),
                FilterTreeItem("save", "Save", "Save the file", "mdi.content-save",
                               keywords="store write"),
            ]),
            FilterTreeGroup("Edit", [...], icon="mdi.pencil", expanded=False),
        ],
        recent=["save"],
    )
    tree.item_activated.connect(run_command)
    tree.set_disabled_reasons({"save": "Nothing to save"})
    ```

    <figure markdown>
      ![Image title](../../images/filtertree_light.png)
      ![Image title](../../images/filtertree_dark.png)
      <figcaption>FilterTree while searching, in a light and a dark palette</figcaption>
    </figure>
    """

    item_activated = core.Signal(str)
    """(item id) an enabled item was clicked, or Enter was pressed on it."""
    blocked_item_activated = core.Signal(str, str)
    """(item id, reason) the same for a disabled item (e.g. to show the reason)."""
    current_changed = core.Signal(object)
    """(item id or None) the current row changed (None: a group row or no row)."""

    def __init__(
        self,
        groups: Iterable[GroupSpec] = (),
        *,
        recent: Sequence[str] = (),
        matcher: Matcher | None = None,
        placeholder_text: str = "Search…",
        empty_text: str = "No matches",
        recent_title: str = "Recently used",
        recent_icon: datatypes.IconType = "mdi.history",
        parent: QtWidgets.QWidget | None = None,
        **kwargs: Any,
    ):
        """Create a filter tree.

        Args:
            groups: the groups, in display order (`FilterTreeGroup`s or
                `(title, icon, items)` tuples; items are `FilterTreeItem`s or
                mappings of their fields)
            recent: ids for the "recently used" group (newest first)
            matcher: decides what matches (default: `WordMatcher`)
            placeholder_text: placeholder of the search field
            empty_text: shown when nothing matches the search
            recent_title: title of the "recently used" group
            recent_icon: icon of the "recently used" group
            parent: the parent widget
            kwargs: passed on to QWidget (Qt properties, e.g. objectName)
        """
        super().__init__(parent=parent, **kwargs)
        self.search = QtWidgets.QLineEdit()
        self.search.setObjectName("filtertree-search")
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(placeholder_text)
        self.search.setToolTip(
            "Type to filter; Down moves into the list, Enter activates, Esc clears"
        )
        self._search_action = self.search.addAction(
            _get_icon("mdi.magnify"), QtWidgets.QLineEdit.ActionPosition.LeadingPosition
        )
        self.tree = _Tree()
        self.tree.setObjectName("filtertree-tree")
        self.delegate = FilterTreeDelegate(self.tree)
        self.delegate.matcher = matcher or WordMatcher()
        self.tree.setItemDelegate(self.delegate)
        self.empty_label = QtWidgets.QLabel(empty_text)
        self.empty_label.setObjectName("filtertree-empty")
        self.empty_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.hide()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.search)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.tree, 1)
        self.setFocusProxy(self.search)

        self._items: dict[str, FilterTreeItem] = {}
        self._groups: list[FilterTreeGroup] = []
        self._group_rows: dict[str, QtWidgets.QTreeWidgetItem] = {}
        self._rows: dict[str, list[QtWidgets.QTreeWidgetItem]] = {}
        """Item id -> its rows (in its group and in the recent group)."""
        self._recent: tuple[str, ...] = ()
        self._recent_title = recent_title
        self._recent_icon = recent_icon
        self._query = ""
        self._expanded: set[str] = {RECENT_ID}
        """Groups which are open when not searching."""
        self._known_groups: set[str] = {RECENT_ID}
        self._filtering = False
        self._current_id: str | None = None

        self.search.textChanged.connect(self.set_filter)
        self.search.installEventFilter(self)
        self.tree.row_activated.connect(self._activate_row)
        self.tree.escape_pressed.connect(self._on_tree_escape)
        self.tree.left_top.connect(self.focus_search)
        self.tree.typed.connect(self._on_typed)
        self.tree.itemExpanded.connect(self._on_expanded)
        self.tree.itemCollapsed.connect(self._on_collapsed)
        self.tree.currentItemChanged.connect(self._on_current_changed)
        self.set_groups(groups)
        self.set_recent(recent)

    def __repr__(self):
        return (
            f"{type(self).__name__}({len(self._groups)} groups, {len(self._items)} items)"
        )

    # --- content -------------------------------------------------------------------

    def set_groups(self, groups: Iterable[GroupSpec]):
        """Set the groups (rebuilds the rows; filter, open groups, current row stay)."""
        self._groups = [to_group(g) for g in groups]
        self._items = {}
        for group in self._groups:
            if (gid := group.group_id) not in self._known_groups:
                self._known_groups.add(gid)
                if group.expanded:
                    self._expanded.add(gid)
            for item in group.items:
                self._items.setdefault(item.id, item)
        self._recent = tuple(i for i in self._recent if i in self._items)
        self._rebuild()

    def get_groups(self) -> list[FilterTreeGroup]:
        return list(self._groups)

    def get_item(self, item_id: str) -> FilterTreeItem | None:
        return self._items.get(item_id)

    def set_recent(self, item_ids: Sequence[str]):
        """Set the "recently used" group (newest first; unknown ids are skipped)."""
        ids = tuple(i for i in item_ids if i in self._items)
        if ids == self._recent:
            return
        self._recent = ids
        self._rebuild()

    def get_recent(self) -> list[str]:
        return list(self._recent)

    def set_recent_title(self, title: str, icon: datatypes.IconType | None = None):
        self._recent_title = title
        if icon is not None:
            self._recent_icon = icon
        if (row := self._group_rows.get(RECENT_ID)) is not None:
            row.setText(0, title)
            row.setIcon(0, _get_icon(self._recent_icon))

    def update_item(self, item_id: str, **changes: Any):
        """Change fields of an item (e.g. `title=`, `enabled=`), updating its rows."""
        item = dataclasses.replace(self._items[item_id], **changes)
        self._items[item_id] = item
        self._groups = [
            dataclasses.replace(
                g, items=[item if i.id == item_id else i for i in g.items]
            )
            for g in self._groups
        ]
        for row in self._rows.get(item_id, []):
            self._update_row(row, item)
        self._apply_filter(select_best=False)

    def set_disabled_reasons(self, reasons: Mapping[str, str]):
        """Disable exactly these items (id -> reason shown in the tooltip).

        All other items become enabled.
        """
        changed = False
        for item_id, item in list(self._items.items()):
            reason = reasons.get(item_id)
            enabled = reason is None
            if item.enabled == enabled and item.disabled_reason == (reason or ""):
                continue
            changed = True
            new = dataclasses.replace(item, enabled=enabled, disabled_reason=reason or "")
            self._items[item_id] = new
            for row in self._rows.get(item_id, []):
                self._update_row(row, new)
        if changed:
            self._groups = [
                dataclasses.replace(g, items=[self._items[i.id] for i in g.items])
                for g in self._groups
            ]
            self.tree.viewport().update()

    # --- appearance ----------------------------------------------------------------

    def set_placeholder_text(self, text: str):
        self.search.setPlaceholderText(text)

    def set_empty_text(self, text: str):
        """Set the text shown when nothing matches the search."""
        self.empty_label.setText(text)

    def set_match_color(self, color: datatypes.ColorType):
        """Set the background of matched text (default: translucent amber)."""
        # a plain QColor (PySide6 cannot copy-construct one from gui.Color)
        self.delegate.match_color = QtGui.QColor.fromRgba(colors.get_color(color).rgba())
        self.tree.viewport().update()

    def get_match_color(self) -> QtGui.QColor:
        return QtGui.QColor(self.delegate.match_color)

    def set_matcher(self, matcher: Matcher):
        self.delegate.matcher = matcher
        self._apply_filter()

    def get_matcher(self) -> Matcher:
        return self.delegate.matcher

    # --- filter and selection ------------------------------------------------------

    def set_filter(self, text: str):
        """Show the items matching text (synchronous) and select the best one."""
        if self.search.text() != text:
            self.search.setText(text)  # comes back here through textChanged
            return
        self._query = text
        self._apply_filter()

    def get_filter(self) -> str:
        return self._query

    def clear_filter(self):
        self.set_filter("")

    def focus_search(self):
        """Focus the search field and select its text."""
        self.search.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        self.search.selectAll()

    def get_current_id(self) -> str | None:
        """Return the id of the current item row (None: a group row or none)."""
        row = self.tree.currentItem()
        if row is None or row.isHidden():
            return None
        return row.data(0, ROLE_ID)

    def set_current_id(self, item_id: str, group: str | None = None) -> bool:
        """Make the row of item_id current (in its group, or in group)."""
        if (row := self.item_row(item_id, group)) is None:
            return False
        self.tree.setCurrentItem(row)
        self.tree.scrollToItem(row)
        return True

    def visible_ids(self, group: str | None = None) -> list[str]:
        """Return the ids of the shown item rows in tree order (group: only there)."""
        result: list[str] = []
        for group_id, row in self._group_rows.items():
            if row.isHidden() or (group is not None and group_id != group):
                continue
            for i in range(row.childCount()):
                child = row.child(i)
                if child is not None and not child.isHidden():
                    result.append(child.data(0, ROLE_ID))
        return result

    def visible_groups(self) -> list[str]:
        """Return the ids of the shown groups."""
        return [gid for gid, row in self._group_rows.items() if not row.isHidden()]

    def group_row(self, group_id: str) -> QtWidgets.QTreeWidgetItem | None:
        return self._group_rows.get(group_id)

    def item_row(
        self, item_id: str, group: str | None = None
    ) -> QtWidgets.QTreeWidgetItem | None:
        """Return the row of item_id (in its own group, or in group, e.g. RECENT_ID)."""
        for row in self._rows.get(item_id, []):
            parent = row.parent()
            parent_id = parent.data(0, ROLE_GROUP) if parent is not None else None
            if (group is None and parent_id != RECENT_ID) or parent_id == group:
                return row
        return None

    def activate(self, item_id: str):
        """Activate an item as if it was clicked."""
        if (item := self._items.get(item_id)) is None:
            return
        if item.enabled:
            self.item_activated.emit(item_id)
        else:
            self.blocked_item_activated.emit(item_id, item.disabled_reason)

    # --- building ------------------------------------------------------------------

    def _rebuild(self):
        current = self.tree.currentItem()
        current_id = current.data(0, ROLE_ID) if current is not None else None
        current_group = None
        if current is not None and (parent := current.parent()) is not None:
            current_group = parent.data(0, ROLE_GROUP)
        elif current is not None:
            current_group = current.data(0, ROLE_GROUP)
        self._filtering = True
        try:
            self.tree.clear()
            self._group_rows = {}
            self._rows = {}
            if self._recent:
                recent = self._add_group(RECENT_ID, self._recent_title, self._recent_icon)
                for item_id in self._recent:
                    self._add_row(recent, self._items[item_id])
            for group in self._groups:
                row = self._add_group(group.group_id, group.title, group.icon)
                for item in group.items:
                    self._add_row(row, item)
            restored = None
            if current_id is not None:
                restored = self.item_row(current_id, current_group)
            elif current_group is not None:
                restored = self._group_rows.get(current_group)
            if restored is not None:
                self.tree.setCurrentItem(restored)
        finally:
            self._filtering = False
        self._apply_filter(select_best=restored is None)

    def _add_group(
        self, group_id: str, title: str, icon: datatypes.IconType
    ) -> QtWidgets.QTreeWidgetItem:
        row = QtWidgets.QTreeWidgetItem(self.tree)
        row.setText(0, title)
        row.setData(0, ROLE_GROUP, group_id)
        row.setIcon(0, _get_icon(icon))
        row.setFlags(
            QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable
        )
        self._group_rows[group_id] = row
        return row

    def _add_row(
        self, group: QtWidgets.QTreeWidgetItem, item: FilterTreeItem
    ) -> QtWidgets.QTreeWidgetItem:
        row = QtWidgets.QTreeWidgetItem(group)
        row.setData(0, ROLE_ID, item.id)
        row.setFlags(
            QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable
        )
        self._rows.setdefault(item.id, []).append(row)
        self._update_row(row, item)
        return row

    @staticmethod
    def _update_row(row: QtWidgets.QTreeWidgetItem, item: FilterTreeItem):
        row.setText(0, item.title)
        row.setIcon(0, _get_icon(item.icon))
        row.setData(0, ROLE_DESCRIPTION, item.description)
        row.setData(0, ROLE_DISABLED, None if item.enabled else item.disabled_reason)
        reason = "" if item.enabled else item.disabled_reason
        tip = "\n\n".join(t for t in (item.description, reason) if t)
        row.setToolTip(0, tip or item.title)

    # --- filtering -----------------------------------------------------------------

    def _apply_filter(self, select_best: bool = True):
        query = self._query
        searching = bool(query.strip())
        matcher = self.delegate.matcher
        self.delegate.query = query
        self._filtering = True
        best: tuple[float, int, QtWidgets.QTreeWidgetItem] | None = None
        order = 0
        try:
            for group_id, group in self._group_rows.items():
                shown = 0
                for i in range(group.childCount()):
                    child = group.child(i)
                    if child is None:
                        continue
                    item = self._items[child.data(0, ROLE_ID)]
                    score = matcher.score(query, item) if searching else 0
                    hit = score is not None
                    child.setHidden(not hit)
                    shown += hit
                    if score is not None and searching and group_id != RECENT_ID:
                        rank = (score, order, child)
                        best = rank if best is None or rank[:2] < best[:2] else best
                    order += 1
                hide = shown == 0 or (group_id == RECENT_ID and searching)
                group.setHidden(hide)
                group.setData(0, ROLE_COUNT, shown if searching else None)
                group.setExpanded(searching or group_id in self._expanded)
        finally:
            self._filtering = False
        self.empty_label.setVisible(searching and best is None)
        if best is not None and select_best:
            self.tree.setCurrentItem(best[2])
            self.tree.scrollToItem(best[2])
        elif not searching and select_best:
            self.tree.scrollToTop()
        self.tree.viewport().update()

    def _on_expanded(self, row: QtWidgets.QTreeWidgetItem):
        if not self._filtering and not self._query.strip():
            self._expanded.add(row.data(0, ROLE_GROUP))

    def _on_collapsed(self, row: QtWidgets.QTreeWidgetItem):
        if not self._filtering and not self._query.strip():
            self._expanded.discard(row.data(0, ROLE_GROUP))

    def _on_current_changed(self, *_: object):
        current_id = self.get_current_id()
        if current_id != self._current_id:
            self._current_id = current_id
            self.current_changed.emit(current_id)

    # --- keys ----------------------------------------------------------------------

    def _activate_row(self, row: QtWidgets.QTreeWidgetItem):
        """Activate an item row; open / close a group row."""
        item_id = row.data(0, ROLE_ID)
        if item_id is None:
            row.setExpanded(not row.isExpanded())
        else:
            self.activate(item_id)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if (
            watched is self.search
            and event.type() == QtCore.QEvent.Type.KeyPress
            and isinstance(event, QtGui.QKeyEvent)
            and self._search_key(event)
        ):
            event.accept()
            return True
        return super().eventFilter(watched, event)

    def _search_key(self, event: QtGui.QKeyEvent) -> bool:
        if event.modifiers() not in (
            QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.KeyboardModifier.KeypadModifier,
        ):
            return False
        match event.key():
            case Key.Key_Down | Key.Key_PageDown:
                self._enter_tree()
                return True
            case Key.Key_Return | Key.Key_Enter:
                if (item_id := self.get_current_id()) is not None and self._query.strip():
                    self.activate(item_id)
                else:
                    self._enter_tree()
                return True
            case Key.Key_Escape if self.search.text():
                self.clear_filter()
                return True
        return False

    def _enter_tree(self):
        row = self.tree.currentItem()
        parent = row.parent() if row is not None else None
        if row is None or row.isHidden() or (parent is not None and parent.isHidden()):
            row = self._first_visible()
        if row is not None:
            self.tree.setCurrentItem(row)
        self.tree.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)

    def _first_visible(self) -> QtWidgets.QTreeWidgetItem | None:
        """Return the first shown item while searching, else the first shown row."""
        for group in self._group_rows.values():
            if group.isHidden():
                continue
            if not self._query.strip():
                return group
            for i in range(group.childCount()):
                child = group.child(i)
                if child is not None and not child.isHidden():
                    return child
        return None

    def _on_tree_escape(self):
        self.clear_filter()
        self.focus_search()

    def _on_typed(self, text: str):
        self.search.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        self.search.insert(text)


def _demo_groups() -> list[GroupSpec]:
    item = FilterTreeItem
    return [
        (
            "Files",
            "mdi.file-outline",
            [
                item("open", "Open…", "Open a file from disk", "mdi.folder-open-outline"),
                item(
                    "save", "Save", "Write the document to its file", "mdi.content-save"
                ),
                item(
                    "export",
                    "Export as PDF",
                    "Render all pages into a PDF file",
                    "mdi.file-pdf-box",
                    keywords="print",
                ),
            ],
        ),
        (
            "Edit",
            "mdi.pencil-outline",
            [
                item("undo", "Undo", "Revert the last change", "mdi.undo"),
                item("find", "Find and replace", "Search the document", "mdi.magnify"),
                item(
                    "sort",
                    "Sort lines",
                    "Sort the selected lines alphabetically",
                    "mdi.sort-alphabetical-ascending",
                    enabled=False,
                    disabled_reason="Select some lines first",
                ),
            ],
        ),
        (
            "View",
            "mdi.eye-outline",
            [
                item(
                    "zoom", "Zoom in", "Make the text larger", "mdi.magnify-plus-outline"
                ),
                item(
                    "theme",
                    "Dark theme",
                    "Switch the colour theme",
                    "mdi.theme-light-dark",
                ),
            ],
        ),
    ]


if __name__ == "__main__":
    app = widgets.app()
    widget = FilterTree(_demo_groups(), recent=["save", "find"])
    widget.item_activated.connect(print)
    widget.resize(360, 520)
    widget.show()
    app.exec()
