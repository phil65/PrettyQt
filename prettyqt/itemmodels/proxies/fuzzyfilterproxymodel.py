import enum
import html
import logging
from typing import TYPE_CHECKING

import sublime_search

from prettyqt import constants, core, gui
from prettyqt.utils import colors, fuzzy


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)


class FuzzyFilterProxyModel(core.SortFilterProxyModel):
    """A FilterProxyModel which sorts the results based on a matching score.

    The matching score evaluates metrics like upper/lower casing, distance of
    filter character to match character and some more.
    Best matches are shown at the top.

    The matching score is exposed as a custom UserRole
    (FuzzyFilterProxyModel.Roles.SortRole)
    The proxymodel replaces the text from the display role in the given filter column
    with HTML code in order to color the letter matches. A backup from the original text
    is made available in the BackupRole. Based on the original text, the proxy calculates
    a score for the match and makes it available via the SortRole.
    To display the html code properly, a HtmlItemDelegate is needed.
    The display text of the filter column is always HTML (escaped, also without a
    search term or a match), unless the match color is unset (`set_match_color(None)`):
    then it stays plain text.

    Without a search term, the rows keep the order of the source model (for both
    sort orders); with one, they are sorted by their matching score.

    ### Example

    ```py
    proxy = itemmodels.FuzzyFilterProxyModel()
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "fuzzy"

    class Roles(enum.IntEnum):
        """Addional roles."""

        BackupRole = constants.USER_ROLE + 65
        SortRole = constants.SORT_ROLE

    def __init__(self, *args, **kwargs):
        self._search_term = ""
        self._match_color: gui.QColor = gui.Color("blue")
        kwargs.setdefault("filter_mode", "fuzzy")
        super().__init__(*args, **kwargs)
        self.sort(0, constants.DESCENDING)

    def set_match_color(self, color: datatypes.ColorType | None):
        self._match_color = colors.get_color(color) if color else gui.QColor()

    def get_match_color(self) -> gui.QColor:
        return self._match_color

    def lessThan(self, left: core.ModelIndex, right: core.ModelIndex):
        if not self._search_term:
            # keep the source order: Qt sorts descending with swapped arguments
            if self.sortOrder() == constants.ASCENDING:
                return left.row() < right.row()
            return left.row() > right.row()
        # the score comes from the filtered column(s), not from the sort column
        left_data = self._match(left.row(), left.parent())
        right_data = self._match(right.row(), right.parent())
        if left_data is None or right_data is None:
            return left_data is None and right_data is not None
        return left_data < right_data

    def _match(self, source_row: int, source_parent: core.ModelIndex):
        """Return the best (matched, score) of the filtered cells of a source row.

        The filtered cells are the one of the filter key column or, for column -1,
        all cells of the row. None if none of them has data.
        """
        matches = [
            # since fuzzy scores are cached, it should be fine to do this here.
            sublime_search.fuzzy_match(self._search_term, str(value))
            for index in self.get_filter_indexes(source_row, source_parent)
            if (value := index.data()) is not None
        ]
        return max(matches, default=None)

    def set_search_term(self, search_term: str):
        self._search_term = search_term
        # The fuzzy filter reads the pattern as plain text. setFilterFixedString
        # (used by the base class) escapes it, so "a.b" or "o f" never matched.
        self.setFilterRegularExpression(search_term)
        self.invalidate()

    def get_search_term(self):
        return self._search_term

    def _highlight(self, label, *, check_match: bool):
        """Return label as rich text with the matched characters highlighted.

        Without a match color the label stays plain text. Else it is always escaped
        HTML; with check_match, a label which does not match is not highlighted
        (filter column -1: only the matching cells of a row get highlighted).
        """
        if label is None or label == "" or not self._match_color.isValid():
            return label
        case_sensitive = self.is_filter_case_sensitive()
        text = str(label)
        if not self._search_term or (
            check_match
            and not sublime_search.fuzzy_match_simple(
                self._search_term, text, case_sensitive=case_sensitive
            )
        ):
            return html.escape(text, quote=False)
        return fuzzy.color_text(
            self._search_term, text, self._match_color.name(), case_sensitive
        )

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        filter_column = self.filterKeyColumn()
        match role, index.column():
            case constants.DISPLAY_ROLE, _ if filter_column in (-1, index.column()):
                label = super().data(index, constants.DISPLAY_ROLE)
                return self._highlight(label, check_match=filter_column == -1)
            case self.Roles.BackupRole, _:
                return super().data(index, constants.DISPLAY_ROLE)
            case self.Roles.SortRole, _:
                source_index = self.mapToSource(index)
                best = self._match(source_index.row(), source_index.parent())
                return 0 if best is None else best[1]
            case _, _:
                return super().data(index, role)

    search_term = core.Property(
        str,
        get_search_term,
        set_search_term,
        doc="Current search term",
    )
    match_color = core.Property(
        gui.QColor,
        get_match_color,
        set_match_color,
        doc="Color to use for match coloring",
    )


if __name__ == "__main__":
    import random
    import string

    from prettyqt import custom_widgets, widgets

    app = widgets.app()
    window = widgets.MainWindow()
    pal = custom_widgets.CommandPalette()
    actions = [
        gui.Action(
            text="super duper action",
            shortcut="Ctrl+A",
            tool_tip="some Tooltip text",
            icon="mdi.folder",
            triggered=lambda: print("test"),
        ),
        gui.Action(
            text="this is an action",
            shortcut="Ctrl+B",
            tool_tip="Tooltip",
            icon="mdi.folder-outline",
            checked=True,
            checkable=True,
        ),
        gui.Action(
            text="another one P",
            shortcut="Ctrl+Alt+A",
            tool_tip="Some longer tooltiPpp",
            icon="mdi.folder",
        ),
        gui.Action(
            text="another onpe P",
            shortcut="Ctrl+Alt+A",
            tool_tip="Some longer tooltiPpp",
            icon="mdi.folder",
        ),
        gui.Action(text="a", shortcut="Ctrl+A", tool_tip="Tooltip", icon="mdi.folder"),
    ]
    pal.populate_from_widget(window)
    pal.add_actions(actions)
    for _ in range(500):
        label = "".join(random.choices(string.ascii_uppercase, k=10))
        pal.add_actions([gui.Action(text=label)])
    pal.show()
    with app.debug_mode():
        app.exec()
