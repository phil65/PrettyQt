"""Review T1: fuzzy highlight escaping, highlight proxy, slice proxies, filters, undo."""

import gc
import logging
import weakref

import pytest

from prettyqt import constants, core, gui, itemmodels, qt, widgets
from prettyqt.utils import fuzzy


# fuzzy.color_text


def test_color_text_escapes_the_cell_text():
    result = fuzzy.color_text("a", "<b>&a", "red")
    assert result == "&lt;b&gt;&amp;<b><font color='red'>a</font></b>"


def test_color_text_without_match_still_escapes():
    assert fuzzy.color_text("z", "x<y", "red") == "x&lt;y"


def test_fuzzy_proxy_display_is_escaped_html():
    source = gui.StandardItemModel()
    source.appendRow([gui.StandardItem("a<b")])
    proxy = itemmodels.FuzzyFilterProxyModel()
    proxy.setSourceModel(source)
    proxy.set_search_term("b")
    assert proxy.index(0, 0).data() == "a&lt;<b><font color='#0000ff'>b</font></b>"


# filters with filterKeyColumn() == -1 (all columns)


def make_numbers() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for left, right in [(1, 10), (5, 2), (7, 8)]:
        items = [gui.StandardItem(str(left)), gui.StandardItem(str(right))]
        items[0].setData(left, constants.USER_ROLE)
        items[1].setData(right, constants.USER_ROLE)
        model.appendRow(items)
    return model


def shown(proxy) -> list[tuple]:
    return [
        tuple(
            proxy.index(row, col).data(constants.USER_ROLE)
            for col in range(proxy.columnCount())
        )
        for row in range(proxy.rowCount())
    ]


def test_predicate_filter_all_columns(qtmodeltester):
    proxy = itemmodels.PredicateFilterProxyModel()
    proxy.setFilterRole(constants.USER_ROLE)
    source = make_numbers()
    proxy.setSourceModel(source)
    proxy.setFilterKeyColumn(-1)
    proxy.add_filter(lambda value: value == 2)  # noqa: PLR2004
    assert shown(proxy) == [(5, 2)]
    qtmodeltester.check(proxy, force_py=True)
    # all predicates have to hold for the same cell
    proxy.add_filter(lambda value: value > 6)  # noqa: PLR2004
    assert shown(proxy) == []
    proxy.clear_filters()
    proxy.add_filter(lambda value: value > 6)  # noqa: PLR2004
    proxy.add_filter(lambda value: value < 9)  # noqa: PLR2004
    assert shown(proxy) == [(7, 8)]


def test_range_filter_all_columns(qtmodeltester):
    proxy = itemmodels.RangeFilterProxyModel(min_value=8, max_value=20)
    proxy.setFilterRole(constants.USER_ROLE)
    source = make_numbers()
    proxy.setSourceModel(source)
    proxy.setFilterKeyColumn(-1)
    assert shown(proxy) == [(1, 10), (7, 8)]
    qtmodeltester.check(proxy, force_py=True)
    proxy.setFilterKeyColumn(0)
    assert shown(proxy) == []


def test_value_filter_all_columns(qtmodeltester):
    proxy = itemmodels.ValueFilterProxyModel(filter_value=2)
    proxy.setFilterRole(constants.USER_ROLE)
    source = make_numbers()
    proxy.setSourceModel(source)
    proxy.setFilterKeyColumn(-1)
    assert shown(proxy) == [(5, 2)]
    qtmodeltester.check(proxy, force_py=True)
    proxy.setFilterKeyColumn(0)
    assert shown(proxy) == []


def make_names() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in [("xyz", "abc"), ("abc", "qqq"), ("www", "eee")]:
        model.appendRow([gui.StandardItem(text) for text in row])
    return model


def test_fuzzy_filter_all_columns_highlights_and_scores_every_column():
    proxy = itemmodels.FuzzyFilterProxyModel()
    source = make_names()
    proxy.setSourceModel(source)
    proxy.setFilterKeyColumn(-1)
    proxy.set_search_term("abc")
    assert proxy.rowCount() == 2  # noqa: PLR2004
    backup = itemmodels.FuzzyFilterProxyModel.Roles.BackupRole
    rows = {proxy.index(row, 0).data(backup): row for row in range(2)}
    # the matching cell is highlighted in whatever column it is
    assert "<font" in proxy.index(rows["xyz"], 1).data()
    assert "<font" in proxy.index(rows["abc"], 0).data()
    # a cell which does not match stays plain text
    assert proxy.index(rows["xyz"], 0).data() == "xyz"
    assert proxy.index(rows["abc"], 1).data() == "qqq"
    # the score is the one of the best matching column
    sort_role = itemmodels.FuzzyFilterProxyModel.Roles.SortRole
    assert proxy.index(rows["xyz"], 0).data(sort_role) != 0
    assert proxy.index(rows["xyz"], 0).data(sort_role) == proxy.index(
        rows["abc"], 1
    ).data(sort_role)


# UndoStack


def noop():
    pass


def fail():
    msg = "boom"
    raise ValueError(msg)


def texts(stack) -> list[str]:
    return [cmd.text() for cmd in stack]


def test_undo_stack_iterates_and_indexes():
    stack = gui.UndoStack()
    assert list(stack) == []
    for text in "abc":
        stack.add_command(text, noop, noop)
    assert len(stack) == 3  # noqa: PLR2004
    assert texts(stack) == ["a", "b", "c"]
    assert stack[0].text() == "a"
    assert stack[-1].text() == "c"
    assert stack[-3].text() == "a"
    for index in (3, -4):
        with pytest.raises(IndexError):
            stack[index]


@pytest.mark.skipif(
    qt.PYSIDE6,
    reason="PySide6 keeps the Python ownership of an UndoCommand with a parent: "
    "the parent deletes its children a second time (segfault)",
)
def test_undo_command_indexes_children():
    parent = gui.UndoCommand()
    children = [gui.UndoCommand("a", parent), gui.UndoCommand("b", parent)]
    assert len(parent) == len(children)
    assert [cmd.text() for cmd in parent] == ["a", "b"]
    assert parent[-1].text() == "b"
    for index in (2, -3):
        with pytest.raises(IndexError):
            parent[index]


def test_undo_stack_failing_redo_on_push_is_logged_and_dropped(caplog):
    stack = gui.UndoStack()
    stack.add_command("ok", noop, noop)
    with caplog.at_level(logging.ERROR):
        stack.add_command("bad", fail, noop)
    assert "boom" in caplog.text
    assert texts(stack) == ["ok"]
    assert stack.index() == 1
    assert stack.undoText() == "ok"


def test_undo_stack_failing_undo_and_redo_drop_the_command(caplog):
    stack = gui.UndoStack()
    stack.add_command("ok", noop, noop)
    stack.add_command("bad undo", noop, fail)
    with caplog.at_level(logging.ERROR):
        stack.undo()
    assert "boom" in caplog.text
    assert texts(stack) == ["ok"]
    assert stack.index() == 1
    # a redo which fails later (not on push)
    calls = []

    def redo():
        calls.append(True)
        if len(calls) > 1:
            fail()

    stack.add_command("bad redo", redo, noop)
    stack.undo()
    caplog.clear()
    with caplog.at_level(logging.ERROR):
        stack.redo()
    assert "boom" in caplog.text
    assert texts(stack) == ["ok"]
    assert stack.index() == 1


def test_undo_stack_failing_command_in_macro(caplog):
    stack = gui.UndoStack()
    with caplog.at_level(logging.ERROR), stack.create_macro("macro"):
        stack.add_command("ok", noop, noop)
        stack.add_command("bad", fail, noop)
    assert "boom" in caplog.text
    assert len(stack) == 1
    assert stack[0].childCount() == 1
    assert stack[0].child(0).text() == "ok"


# slice proxies: option changes refresh the slice


def make_grid() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(5):
        model.appendRow([gui.StandardItem(f"{row}{col}") for col in range(4)])
    return model


def record_changes(proxy) -> list[tuple]:
    calls = []

    def on_changed(top_left, bottom_right, roles=()):
        roles = sorted(int(getattr(r, "value", r)) for r in roles)
        calls.append((
            top_left.row(),
            top_left.column(),
            bottom_right.row(),
            bottom_right.column(),
            roles,
        ))

    proxy.dataChanged.connect(on_changed)
    return calls


def role_values(roles) -> list[int]:
    return sorted(int(getattr(r, "value", r)) for r in roles)


@pytest.mark.parametrize(
    ("cls", "setter", "value", "roles"),
    [
        (
            itemmodels.SliceAppearanceProxyModel,
            "set_foreground",
            "red",
            [constants.FOREGROUND_ROLE],
        ),
        (
            itemmodels.SliceAppearanceProxyModel,
            "set_alignment",
            "right",
            [constants.ALIGNMENT_ROLE],
        ),
        (
            itemmodels.SliceChangeFlagsProxyModel,
            "set_flags_to_remove",
            constants.IS_EDITABLE,
            [],
        ),
        (
            itemmodels.SliceColorCategoriesProxyModel,
            "set_none_colored",
            True,
            [constants.BACKGROUND_ROLE],
        ),
        (
            itemmodels.SliceColorValuesProxyModel,
            "set_low_color",
            "blue",
            [constants.BACKGROUND_ROLE],
        ),
    ],
)
def test_slice_proxy_setters_refresh_the_slice(cls, setter, value, roles):
    proxy = cls(indexer=(slice(1, 4, 2), slice(1, 3)))
    source = make_grid()  # PySide6 deletes a source model nobody references
    proxy.setSourceModel(source)
    calls = record_changes(proxy)
    getattr(proxy, setter)(value)
    assert calls == [(1, 1, 3, 2, role_values(roles))]


def test_slice_icon_size_proxy_refreshes_the_slice():
    proxy = itemmodels.SliceChangeIconSizeProxyModel(
        size=(10, 10), indexer=(slice(1, 4, 2), slice(1, 3))
    )
    source = make_grid()  # PySide6 deletes a source model nobody references
    proxy.setSourceModel(source)
    calls = record_changes(proxy)
    proxy.set_icon_size((20, 20))
    assert calls == [(1, 1, 3, 2, role_values([constants.DECORATION_ROLE]))]


def test_slice_proxy_refresh_with_empty_slice_emits_nothing():
    proxy = itemmodels.SliceAppearanceProxyModel(indexer=(slice(10, 20), slice(1, 3)))
    source = make_grid()  # PySide6 deletes a source model nobody references
    proxy.setSourceModel(source)
    calls = record_changes(proxy)
    proxy.set_background("red")
    assert calls == []


# SliceHighlightCurrentProxyModel follows the view


def highlight_state(proxy) -> tuple:
    return (proxy.get_highlight_row(), proxy.get_highlight_column())


def test_highlight_current_follows_the_view_after_stacking(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    source = make_grid()
    view.set_model(source)
    # a selection model somebody else owns survives the next set_model
    owner = core.Object()
    view.setSelectionModel(core.ItemSelectionModel(view.model(), owner))
    proxy = view.proxifier[:, :].highlight_current(mode="all")
    old_selection = view.selectionModel()
    view.setCurrentIndex(view.model().index(0, 0))
    assert highlight_state(proxy) == (0, 0)
    # a proxy on top: set_model gives the view a new selection model
    view.proxifier[:, :].style(foreground="red")
    assert view.selectionModel() is not old_selection
    view.setCurrentIndex(view.model().index(2, 1))
    assert highlight_state(proxy) == (2, 1)
    # the old selection model is not connected anymore
    old_selection.setCurrentIndex(
        proxy.index(3, 3), core.ItemSelectionModel.SelectionFlag.NoUpdate
    )
    assert highlight_state(proxy) == (2, 1)


def test_highlight_current_stops_following_when_removed_from_the_view(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    source = make_grid()
    view.set_model(source)
    proxy = view.proxifier[:, :].highlight_current(mode="all")
    proxy.setParent(None)  # keep it alive after the swap
    other = make_grid()
    other.setParent(view)
    view.set_model(other)
    view.setCurrentIndex(view.model().index(1, 1))
    assert highlight_state(proxy) == (None, None)
    del proxy


def test_highlight_current_does_not_keep_the_view_alive(qapp):
    proxy = itemmodels.SliceHighlightCurrentProxyModel(mode="all")
    source = make_grid()
    proxy.setSourceModel(source)
    view = widgets.TableView()
    view.set_model(proxy)
    proxy.setParent(None)
    proxy.follow_view(view)
    ref = weakref.ref(view)
    del view
    gc.collect()
    assert ref() is None
    proxy.highlight_index(proxy.index(1, 1))  # still usable
    assert highlight_state(proxy) == (1, 1)


# SliceFilterProxyModel: moves and drops


def make_letters() -> core.StringListModel:
    return core.StringListModel(list("abcdef"))


def letters(model) -> str:
    return "".join(model.index(row, 0).data() for row in range(model.rowCount()))


def test_slice_filter_follows_source_row_moves(qtmodeltester):
    source = make_letters()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(1, None), slice(None)))
    proxy.setSourceModel(source)
    qtmodeltester.check(proxy, force_py=True)
    resets = []
    proxy.modelReset.connect(lambda: resets.append(True))
    assert source.moveRows(core.ModelIndex(), 0, 1, core.ModelIndex(), 4)
    assert letters(source) == "bcdaef"
    assert letters(proxy) == "cdaef"
    assert resets  # moves reset the proxy, like inserts and removals


def test_slice_filter_move_rows_moves_the_shown_source_rows():
    source = make_letters()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(1, None), slice(None)))
    proxy.setSourceModel(source)
    root = core.ModelIndex()
    # proxy rows 0-1 (b, c) in front of proxy row 3 (e)
    assert proxy.moveRows(root, 0, 2, root, 3)
    assert letters(source) == "adbcef"
    assert letters(proxy) == "dbcef"
    # behind the last shown row
    assert proxy.moveRows(root, 0, 1, root, proxy.rowCount())
    assert letters(source) == "abcefd"
    # out of range / onto itself / into children
    assert not proxy.moveRows(root, 4, 2, root, 0)
    assert not proxy.moveRows(root, 0, 1, root, 6)
    assert not proxy.moveRows(root, 0, 1, proxy.index(1, 0), 0)


def test_slice_filter_move_rows_with_step():
    source = make_letters()
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(None, None, 2), slice(None)))
    proxy.setSourceModel(source)
    root = core.ModelIndex()
    assert letters(proxy) == "ace"
    # proxy rows 0 and 1 are source rows 0 and 2: not one block of source rows
    assert not proxy.moveRows(root, 0, 2, root, 3)
    assert letters(source) == "abcdef"
    # a single row goes in front of the source row shown at the destination
    assert proxy.moveRows(root, 2, 1, root, 0)
    assert letters(source) == "eabcdf"
    reverse = itemmodels.SliceFilterProxyModel(
        indexer=(slice(None, None, -1), slice(None))
    )
    reverse.setSourceModel(source)
    assert not reverse.moveRows(root, 0, 1, root, 3)


def test_slice_filter_drop_goes_to_the_shown_source_row():
    source = gui.StandardItemModel()
    for text in "abcdef":
        source.appendRow(gui.StandardItem(text))
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(1, None), slice(None)))
    proxy.setSourceModel(source)
    copy = constants.DropAction.CopyAction
    root = core.ModelIndex()
    mime = proxy.mimeData([proxy.index(0, 0)])  # "b"
    # proxy row 2 shows source row 3 ("d"): the drop goes in front of it
    assert proxy.canDropMimeData(mime, copy, 2, 0, root)
    assert proxy.dropMimeData(mime, copy, 2, 0, root)
    assert letters(source) == "abcbdef"
    assert letters(proxy) == "bcbdef"
    # row -1 on the root: behind the last shown row
    stop = itemmodels.SliceFilterProxyModel(indexer=(slice(0, 2), slice(None)))
    stop.setSourceModel(source)
    assert stop.dropMimeData(stop.mimeData([stop.index(0, 0)]), copy, -1, -1, root)
    assert letters(source) == "abacbdef"
