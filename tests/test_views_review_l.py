"""Review of prettyqt's own item views (batch L).

FilterHeader, FileTree, OrientedTableView, LogRecordTableView,
QObjectHierarchyTreeView, QObjectPropertiesTableView, ScrollAreaTocWidget and the
table of the CommandPalette.
"""

import gc
import pathlib
import sys
from typing import Any
import weakref

import pytest

from prettyqt import constants, core, custom_widgets, gui, qt, widgets


# PyQt6 on the macOS 3.15 runner segfaults in HtmlItemDelegate.paint while pytest-qt
# processes events after a palette test (only when other test files ran first).
skip_palette_on_macos = pytest.mark.skipif(
    sys.platform == "darwin", reason="palette paint segfaults on macOS CI"
)


def delete_now(obj: Any):
    """Delete the C++ object right away (the binding's own delete)."""
    if qt.API == "pyside6":
        import shiboken6

        shiboken6.delete(obj)
    else:
        from PyQt6 import sip

        sip.delete(obj)


def rows(model, column: int = 0) -> list:
    return [model.index(row, column).data() for row in range(model.rowCount())]


# --- FilterHeader ---


def make_filter_table(qtbot, data: dict, width: int = 400):
    host = widgets.Widget()
    qtbot.addWidget(host)
    host.setGeometry(0, 0, width, 300)
    view = widgets.TableView(parent=host)
    view.setGeometry(0, 0, width, 300)
    view.set_model(gui.StandardItemModel.from_dict(data))
    header = custom_widgets.FilterHeader(parent=view)
    view.setHorizontalHeader(header)
    header.set_editors_visible(True)
    host.show()
    return host, view, header


def editors_aligned(header) -> bool:
    try:
        assert_editors_aligned(header)
    except AssertionError:
        return False
    return True


def assert_editors_aligned(header):
    for section, editor in enumerate(header._editors):
        if header.isSectionHidden(section):
            assert not editor.isVisible(), section
            continue
        assert editor.isVisible(), section
        assert abs(editor.x() - header.sectionViewportPosition(section)) <= 1, section
        assert editor.width() == header.sectionSize(section), section
        assert editor.y() >= header.viewport().geometry().bottom(), section
        assert editor.geometry().bottom() <= header.height(), section


def test_filterheader_reserves_no_space_while_editors_hidden(qtbot):
    _host, _view, header = make_filter_table(qtbot, dict(a=["x", "y"], b=["z", "w"]))
    qtbot.wait(1)
    with_editors = header.height()
    header.set_editors_visible(False)
    qtbot.waitUntil(lambda: header.height() < with_editors)
    assert header.height() == header.viewport().height()
    header.set_editors_visible(True)
    qtbot.waitUntil(lambda: header.height() == with_editors)


def test_filterheader_editors_follow_moved_hidden_and_scrolled_sections(qtbot):
    data = {f"c{i}": [f"v{i}{j}" for j in range(3)] for i in range(8)}
    _host, view, header = make_filter_table(qtbot, data)
    qtbot.waitUntil(lambda: editors_aligned(header), timeout=1000)
    view.h_scrollbar.setValue(150)
    assert_editors_aligned(header)  # right away
    header.moveSection(0, 3)
    qtbot.waitUntil(lambda: editors_aligned(header), timeout=1000)
    header.hideSection(2)
    qtbot.waitUntil(lambda: editors_aligned(header), timeout=1000)
    header.showSection(2)
    qtbot.waitUntil(lambda: editors_aligned(header), timeout=1000)
    header.resizeSection(1, 40)
    qtbot.waitUntil(lambda: editors_aligned(header), timeout=1000)
    assert_editors_aligned(header)


def test_filterheader_follows_column_count_changes(qtbot):
    _host, view, header = make_filter_table(qtbot, dict(a=["x", "y"], b=["z", "w"]))
    model = view.get_model(skip_proxies=True)
    model.insertColumn(2)
    assert len(header._editors) == 3  # noqa: PLR2004
    qtbot.waitUntil(lambda: editors_aligned(header), timeout=1000)
    model.removeColumns(0, 2)
    assert len(header._editors) == 1
    assert all(not ed.isVisible() for ed in header.findChildren(widgets.QLineEdit)[1:])


def test_filterheader_keeps_filtering_after_set_model(qtbot):
    _host, view, header = make_filter_table(qtbot, dict(a=["x", "y"], b=["z", "w"]))
    new = gui.StandardItemModel.from_dict(dict(name=["apple", "banana"]))
    view.set_model(new)
    assert view.get_model(skip_proxies=True) is new
    assert len(header._editors) == 1
    header._editors[0].set_value("ban")
    assert rows(view.model()) == ["banana"]
    # no second filter proxy stacked on top
    proxies = view.get_models(proxies_only=True)
    assert len(proxies) == 1


def test_filterheader_accepts_a_model_set_after_it(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    header = custom_widgets.FilterHeader(parent=view)
    view.h_header = header
    view.set_model(gui.StandardItemModel.from_dict(dict(name=["apple", "banana"])))
    header._editors[0].set_value("app")
    assert rows(view.model()) == ["apple"]


def test_filterheader_bool_filters(qtbot):
    # a checkable column (ints in the check state role) and bools as display data
    model = gui.StandardItemModel()
    for text, flag in [("a", True), ("b", False), ("c", True)]:
        check = gui.StandardItem()
        check.setCheckable(True)
        check.setCheckState(
            constants.CheckState.Checked if flag else constants.CheckState.Unchecked
        )
        display = gui.StandardItem()
        display.setData(flag, constants.DISPLAY_ROLE)
        model.appendRow([gui.StandardItem(text), check, display])
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(model)
    header = custom_widgets.FilterHeader(parent=view)
    view.h_header = header
    _, checked_combo, display_combo = header._editors
    assert isinstance(checked_combo, widgets.QComboBox)
    assert isinstance(display_combo, widgets.QComboBox)
    checked_combo.setCurrentIndex(1)  # "Show True"
    assert rows(view.model()) == ["a", "c"]
    checked_combo.setCurrentIndex(2)  # "Show False"
    assert rows(view.model()) == ["b"]
    checked_combo.setCurrentIndex(0)
    display_combo.setCurrentIndex(1)
    assert rows(view.model()) == ["a", "c"]
    display_combo.setCurrentIndex(2)
    assert rows(view.model()) == ["b"]


def test_filterheader_clear_filters(qtbot):
    data = dict(name=["a", "b"], num=[1, 2], flag=[True, False], obj=[[1], [2]])
    _host, view, header = make_filter_table(qtbot, data)
    line, num, combo, _placeholder = header._editors
    line.set_value("a")
    combo.setCurrentIndex(1)
    num.lineedit.set_value("1")
    assert view.model().rowCount() == 1
    header.clear_filters()
    assert combo.count() == 3  # noqa: PLR2004
    assert combo.currentIndex() == 0
    assert line.text() == ""
    assert num.lineedit.text() == ""
    assert view.model().rowCount() == 2  # noqa: PLR2004


# --- QObjectHierarchyTreeView / LogRecordTableView: one filter chain ---


def test_hierarchy_view_set_qobject_does_not_stack_proxies(qtbot):
    view = custom_widgets.QObjectHierarchyTreeView()
    qtbot.addWidget(view)
    first = widgets.Widget(object_name="first")
    second = widgets.Widget(object_name="second")
    widgets.Label("child", parent=second)
    view.set_qobject(first)
    header = view.header()
    view.set_qobject(second)
    view.set_qobject(second)
    assert view.header() is header
    assert len(view.get_models(proxies_only=True)) == 1
    model = view.model()
    assert model.index(0, 0).data() == "Widget"
    assert model.rowCount(model.index(0, 0)) == 1


def test_logrecordtableview_set_logger_twice(qtbot):
    import logging

    view = custom_widgets.LogRecordTableView()
    qtbot.addWidget(view)
    log = logging.getLogger("prettyqt.test_views_review_l")
    log.setLevel(logging.DEBUG)
    try:
        view.set_logger(log)
        log.info("first")
        view.set_logger(log)
        log.info("second")
        models = view.get_models()
        assert len(models) == 3  # noqa: PLR2004  # filter, color proxy, log model
        assert view.model().rowCount() == 1
        assert view.model().index(0, 4).data() == "second"
        assert log.handlers.count(view.handler) == 1
        # the background color proxy is still in place
        color = view.model().index(0, 0).data(constants.BACKGROUND_ROLE)
        assert color is not None
    finally:
        log.removeHandler(view.handler)


def test_logrecordtableview_detaches_from_its_loggers_when_deleted(qtbot):
    import logging

    host = widgets.Widget()
    qtbot.addWidget(host)
    view = custom_widgets.LogRecordTableView(parent=host)
    log = logging.getLogger("prettyqt.test_views_review_l.deleted")
    handler = view.handler
    view.set_logger(log)
    assert handler in log.handlers
    delete_now(view)
    assert handler not in log.handlers


# --- QObjectPropertiesTableView ---


def test_properties_view_leaves_no_children_on_inspected_objects(qtbot):
    view = custom_widgets.QObjectPropertiesTableView()
    qtbot.addWidget(view)
    first = widgets.Widget()
    second = widgets.Widget()
    view.set_qobject(first)
    view.set_qobject(second)
    view.set_qobject(first)
    # inspecting must not change the inspected object tree
    assert first.children() == []
    assert second.children() == []
    view.unhook()
    assert first.children() == []


def test_properties_view_drops_its_previous_model(qtbot):
    view = custom_widgets.QObjectPropertiesTableView()
    qtbot.addWidget(view)
    view.set_qobject(widgets.Widget())
    first = view.get_model(skip_proxies=True)
    with qtbot.waitSignal(first.destroyed, timeout=1000):
        view.set_qobject(widgets.Widget())


def test_properties_view_still_follows_the_inspected_object(qtbot):
    view = custom_widgets.QObjectPropertiesTableView()
    qtbot.addWidget(view)
    first = widgets.Widget()
    second = widgets.Widget()
    view.set_qobject(first)
    view.set_qobject(second)
    model = view.get_model(skip_proxies=True)
    with qtbot.waitSignal(model.layoutChanged, timeout=1000):
        second.setObjectName("renamed")
    second.show()
    with qtbot.waitSignal(model.layoutChanged, timeout=1000):
        second.resize(321, 123)
    # the first object is not watched any more
    with qtbot.assertNotEmitted(model.layoutChanged, wait=10):
        first.setObjectName("other")


def test_properties_view_switches_from_a_deleted_object(qtbot):
    view = custom_widgets.QObjectPropertiesTableView()
    qtbot.addWidget(view)
    gone = widgets.Widget()
    view.set_qobject(gone)
    delete_now(gone)
    view.set_qobject(widgets.Widget())
    view.unhook()
    assert view.event_catcher is None


def test_hierarchy_view_select_object_selects_a_view_index(qtbot):
    view = custom_widgets.QObjectHierarchyTreeView()
    qtbot.addWidget(view)
    root = widgets.Widget(object_name="root")
    inner = widgets.Widget(parent=root, object_name="inner")
    target = widgets.Label("x", parent=inner, object_name="target")
    view.set_qobject(root)
    view.select_object(target)
    current = view.currentIndex()
    assert current.model() is view.model()
    assert current.siblingAtColumn(4).data() == "target"
    assert view.selectionModel().isSelected(current)
    # an object that is not in the tree changes nothing
    view.select_object(widgets.Widget())
    assert view.currentIndex() == current


# --- FileTree ---


def make_tree_dirs(base):
    for rel in ["a/a1/a11", "a/a2", "b/b1", "c"]:
        (base / rel).mkdir(parents=True)
    (base / "a" / "file.txt").write_text("x")


def wait_for_rows(qtbot, tree, index, count: int):
    qtbot.waitUntil(lambda: tree.model().rowCount(index) == count, timeout=3000)


def test_filetree_expanded_state_round_trip(qtbot, tmp_path):

    make_tree_dirs(tmp_path)
    tree = custom_widgets.FileTree()
    qtbot.addWidget(tree)
    tree.set_root_path(tmp_path)
    tree.show()
    wait_for_rows(qtbot, tree, tree.rootIndex(), 3)
    model = tree.model()
    for rel in ["a", "a/a1", "b"]:
        tree.setExpanded(model.index(str(tmp_path / rel)), True)
    wait_for_rows(qtbot, tree, model.index(str(tmp_path / "a")), 3)
    state = tree.get_expanded_state()
    rel_paths = sorted(pathlib.Path(p).relative_to(tmp_path).as_posix() for p in state)
    assert rel_paths == ["a", "a/a1", "b"]

    # a fresh tree, before the folders were listed
    other = custom_widgets.FileTree()
    qtbot.addWidget(other)
    other.set_root_path(tmp_path)
    gone = str(tmp_path / "gone")
    # a2 is listed but its parent is not: it stays collapsed like before
    orphan = str(tmp_path / "c" / "nothing")
    other.set_expanded_state([*state, gone, orphan])
    model = other.model()
    for rel in ["a", "a/a1", "b"]:
        assert other.isExpanded(model.index(str(tmp_path / rel))), rel
    assert not other.isExpanded(model.index(str(tmp_path / "c")))


def test_filetree_restore_needs_expanded_parents(qtbot, tmp_path):
    make_tree_dirs(tmp_path)
    tree = custom_widgets.FileTree()
    qtbot.addWidget(tree)
    tree.set_root_path(tmp_path)
    tree.set_expanded_state([str(tmp_path / "a" / "a1")])  # "a" is missing
    assert not tree.isExpanded(tree.model().index(str(tmp_path / "a" / "a1")))
    assert not tree.isExpanded(tree.model().index(str(tmp_path / "a")))


def test_filetree_restore_survives_unreadable_folders(qtbot, tmp_path):
    import os

    import pytest

    if os.name != "posix" or os.geteuid() == 0:
        pytest.skip("needs a folder the user cannot read")
    make_tree_dirs(tmp_path)
    locked = tmp_path / "b" / "locked"
    (locked / "inner").mkdir(parents=True)
    locked.chmod(0)
    try:
        tree = custom_widgets.FileTree()
        qtbot.addWidget(tree)
        tree.set_root_path(tmp_path)
        tree.set_expanded_state([str(tmp_path / "b"), str(locked), str(tmp_path / "c")])
        model = tree.model()
        assert tree.isExpanded(model.index(str(tmp_path / "b")))
        assert tree.isExpanded(model.index(str(tmp_path / "c")))
    finally:
        locked.chmod(0o755)


def test_filetree_restore_relative_to_a_new_root(qtbot, tmp_path):
    make_tree_dirs(tmp_path)
    tree = custom_widgets.FileTree()
    qtbot.addWidget(tree)
    tree.set_root_path(tmp_path / "a")
    # folders outside the root and the root itself are ignored
    tree.set_expanded_state([
        str(tmp_path),
        str(tmp_path / "b"),
        str(tmp_path / "a" / "a1"),
    ])
    model = tree.model()
    assert tree.rootIndex() == model.index(str(tmp_path / "a"))
    assert tree.isExpanded(model.index(str(tmp_path / "a" / "a1")))
    assert not tree.isExpanded(model.index(str(tmp_path / "b")))


# --- ScrollAreaTocWidget ---


def make_toc(qtbot, early: int = 0, late: int = 0, mode: str = "single"):
    from prettyqt.custom_widgets import scrollareatocwidget

    host = widgets.Widget()
    qtbot.addWidget(host)
    host.setGeometry(0, 0, 600, 300)
    layout = host.set_layout("horizontal")
    area = widgets.ScrollArea(parent=host, widget_resizable=True)
    inner = widgets.Widget()
    area.setWidget(inner)
    box = inner.set_layout("vertical")
    sections = []

    def add(title: str):
        section = scrollareatocwidget.SectionWidget(window_title=title)
        box.add(section)
        sections.append(section)

    for i in range(early):
        add(f"early{i}")
    toc = scrollareatocwidget.ScrollAreaTocWidget(
        area, widget_class=scrollareatocwidget.SectionWidget
    )
    toc.set_scroll_mode(mode)
    layout.add(toc)
    layout.add(area)
    for i in range(late):
        add(f"late{i}")
    host.show()
    return host, area, toc, sections, add


def toc_titles(toc) -> list:
    model = toc.model()
    root = toc.rootIndex()
    # display text: the title, "> title" when highlighted, None when deleted
    texts = [model.index(row, 0, root).data() for row in range(model.rowCount(root))]
    return [text.removeprefix("> ") if text else text for text in texts]


def test_toc_shows_sections_added_later(qtbot):
    _host, _area, toc, _sections, add = make_toc(qtbot, early=2, late=2)
    qtbot.waitUntil(
        lambda: toc_titles(toc) == ["early0", "early1", "late0", "late1"], timeout=1000
    )
    add("later")
    qtbot.waitUntil(lambda: toc_titles(toc)[-1:] == ["later"], timeout=1000)


def test_toc_survives_deleted_sections(qtbot):
    _host, _area, toc, sections, _add = make_toc(qtbot, early=3)
    qtbot.waitUntil(lambda: len(toc_titles(toc)) == 3, timeout=1000)  # noqa: PLR2004
    delete_now(sections[1])
    # painting / reading before the TOC is rebuilt must not raise
    toc.viewport().repaint()
    model = toc.model()
    for row in range(model.rowCount(toc.rootIndex())):
        model.index(row, 0, toc.rootIndex()).data()
    qtbot.waitUntil(lambda: toc_titles(toc) == ["early0", "early2"], timeout=1000)


def test_toc_follows_scrolling_and_scrolls_on_click(qtbot):
    _host, area, toc, sections, _add = make_toc(qtbot, early=6)
    qtbot.waitUntil(lambda: area.v_scrollbar.maximum() > 0, timeout=1000)
    bar = area.v_scrollbar
    bar.setValue(bar.maximum())
    qtbot.waitUntil(
        lambda: toc.currentIndex().data(constants.USER_ROLE) is not sections[0],
        timeout=1000,
    )
    current = toc.currentIndex().data(constants.USER_ROLE)
    assert current in sections[3:]
    # clicking an entry brings its section to the top
    index = toc.model().index(1, 0, toc.rootIndex())
    toc.setCurrentIndex(index)
    target = sections[1]
    top = target.mapTo(area.viewport(), core.QPoint(0, 0)).y()
    assert 0 <= top <= 20  # noqa: PLR2004
    # a current index without a section (cleared) is ignored
    toc.selectionModel().clearCurrentIndex()


def test_toc_clearing_the_current_entry_keeps_the_scroll_position(qtbot):
    _host, area, toc, _sections, _add = make_toc(qtbot, early=6)
    qtbot.waitUntil(lambda: area.v_scrollbar.maximum() > 0, timeout=1000)
    area.v_scrollbar.setValue(50)
    toc.selectionModel().clearCurrentIndex()
    assert area.v_scrollbar.value() == 50  # noqa: PLR2004


# --- CommandPalette table ---


def make_palette(qtbot):
    host = widgets.Widget()
    qtbot.addWidget(host)
    host.setGeometry(0, 0, 800, 600)
    palette = custom_widgets.CommandPalette()
    palette.install_to(host)
    hits: list[str] = []
    actions = [
        gui.Action(text=text, triggered=lambda *_, text=text: hits.append(text))
        for text in ["alpha", "beta", "gamma"]
    ]
    palette.set_actions(actions)
    host.show()
    return host, palette, hits


def press(qtbot, palette, key):
    qtbot.keyClick(palette._line, key)


def palette_rows(palette) -> list[str]:
    proxy = palette._table.model()
    role = palette._table._model.ExtraRoles.TreeItemRole
    return [proxy.index(row, 0).data(role).text() for row in range(proxy.rowCount())]


@skip_palette_on_macos
def test_commandpalette_return_runs_the_first_entry(qtbot):
    _host, palette, hits = make_palette(qtbot)
    palette.show()
    press(qtbot, palette, constants.Key.Key_Return)
    assert hits == palette_rows(palette)[:1]
    assert not palette.isVisible()


@skip_palette_on_macos
def test_commandpalette_return_runs_the_filtered_entry(qtbot):
    _host, palette, hits = make_palette(qtbot)
    palette.show()
    qtbot.keyClicks(palette._line, "gam")
    press(qtbot, palette, constants.Key.Key_Return)
    assert hits == ["gamma"]


@skip_palette_on_macos
def test_commandpalette_arrow_keys_pick_the_entry(qtbot):
    _host, palette, hits = make_palette(qtbot)
    palette.show()
    second = palette_rows(palette)[1]
    press(qtbot, palette, constants.Key.Key_Down)
    press(qtbot, palette, constants.Key.Key_Return)
    assert hits == [second]


def test_filterheader_number_filter_skips_values_it_cannot_compare(qtbot):
    model = gui.StandardItemModel()
    # the column type is guessed from the first 10 rows
    for value in [*range(11), "n/a", None]:
        item = gui.StandardItem()
        item.setData(value, constants.DISPLAY_ROLE)
        model.appendRow([item])
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(model)
    header = custom_widgets.FilterHeader(parent=view)
    view.h_header = header
    num = header._editors[0]
    assert isinstance(num, custom_widgets.NumFilterWidget)
    num.op_button.setText(">")
    num.lineedit.set_value("7")  # must not raise in filterAcceptsRow
    assert rows(view.model()) == [8, 9, 10]


def test_filterheader_maps_columns_through_proxies_above_it(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    model = gui.StandardItemModel.from_dict(
        dict(a=["a1", "a2"], b=["b1", "b2"], c=["c1", "c2"])
    )
    view.set_model(model)
    header = custom_widgets.FilterHeader(parent=view)
    view.h_header = header
    view.proxifier[:, 1:3].filter()  # shows b and c only, above the filter proxy
    assert len(header._editors) == 2  # noqa: PLR2004
    header._editors[0].set_value("b2")
    assert rows(view.model()) == ["b2"]
    header._editors[0].set_value("")
    header._editors[1].set_value("c1")
    assert rows(view.model(), 1) == ["c1"]


def test_filterheader_creates_typed_editors_once_rows_arrive(qtbot):
    model = gui.StandardItemModel(0, 2)
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(model)
    header = custom_widgets.FilterHeader(parent=view)
    view.h_header = header
    assert not any(isinstance(e, widgets.QLineEdit) for e in header._editors)
    for text in ["apple", "banana"]:
        model.appendRow([gui.StandardItem(text), gui.StandardItem(text.upper())])
    qtbot.waitUntil(
        lambda: all(isinstance(e, widgets.QLineEdit) for e in header._editors),
        timeout=1000,
    )
    header._editors[1].set_value("BAN")
    assert rows(view.model()) == ["banana"]


def test_logrecordtableview_gets_filter_editors(qtbot):
    import logging

    view = custom_widgets.LogRecordTableView()
    qtbot.addWidget(view)
    log = logging.getLogger("prettyqt.test_views_review_l.editors")
    log.setLevel(logging.DEBUG)
    try:
        view.set_logger(log)
        log.info("first")
        log.warning("second")
        header = view.h_header
        qtbot.waitUntil(
            lambda: isinstance(header._editors[4], widgets.QLineEdit), timeout=1000
        )
        header._editors[4].set_value("sec")  # the message column
        assert rows(view.model(), 4) == ["second"]
    finally:
        log.removeHandler(view.handler)


# --- decisions after the review: palette order, TOC, FileTree, throttling, limits ---


def make_palette_with(qtbot, texts: list[str]):
    host = widgets.Widget()
    qtbot.addWidget(host)
    host.setGeometry(0, 0, 800, 600)
    palette = custom_widgets.CommandPalette()
    palette.install_to(host)
    palette.set_actions([gui.Action(text=text) for text in texts])
    host.show()
    return host, palette


def test_fuzzy_proxy_keeps_the_source_order_without_a_search_term(qapp):
    from prettyqt import itemmodels

    model = core.StringListModel(["zeta", "alpha", "mid"])
    proxy = itemmodels.FuzzyFilterProxyModel()
    proxy.setSourceModel(model)
    assert rows(proxy) == ["zeta", "alpha", "mid"]
    proxy.set_match_color(None)
    proxy.set_search_term("a")
    assert rows(proxy) == ["alpha", "zeta"]  # best match first
    proxy.set_search_term("")
    assert rows(proxy) == ["zeta", "alpha", "mid"]
    # also for an ascending sort (e.g. a click on a sortable header)
    proxy.sort(0, constants.ASCENDING)
    assert rows(proxy) == ["zeta", "alpha", "mid"]


@skip_palette_on_macos
@pytest.mark.parametrize("button", ["RightButton", "MiddleButton"])
def test_commandpalette_only_a_left_click_runs_the_action(qtbot, button):
    ran: list[str] = []
    actions = [gui.Action(text=text) for text in "ab"]
    actions[0].triggered.connect(lambda: ran.append("a"))
    actions[1].triggered.connect(lambda: ran.append("b"))
    palette = custom_widgets.CommandPalette()
    qtbot.addWidget(palette)
    palette.add_actions(actions)
    palette.show()
    table = palette._table
    viewport = table.viewport()
    first, second = (table.visualRect(table.model().index(i, 0)).center() for i in (0, 1))
    qtbot.mouseClick(viewport, constants.MouseButton[button], pos=first)
    # moving away before releasing cancels the click
    qtbot.mousePress(viewport, constants.MouseButton.LeftButton, pos=second)
    qtbot.mouseRelease(viewport, constants.MouseButton.LeftButton, pos=first)
    assert ran == []
    assert palette.isVisible()
    qtbot.mouseClick(viewport, constants.MouseButton.LeftButton, pos=first)
    assert ran == ["a"]
    assert palette.isHidden()


def test_commandpalette_drops_deleted_actions(qtbot):
    palette = custom_widgets.CommandPalette()
    qtbot.addWidget(palette)
    document = widgets.Widget()
    kept = gui.Action(text="Quit")
    owned = [gui.Action(text=t, parent=document) for t in ("Close", "Save")]
    palette.set_actions([owned[0], kept, owned[1]])
    palette.set_actions(palette.get_actions())  # as applications refresh the texts
    palette.show()
    delete_now(document)
    assert palette.get_actions() == [kept]
    assert palette._table.model().rowCount() == 1
    palette.grab()
    palette._line.setText("quit")
    assert palette._table.model().index(0, 0).data() is not None


def test_commandpalette_is_not_kept_alive_by_its_actions(qtbot):
    action = gui.Action(text="Quit")
    palette = custom_widgets.CommandPalette()
    palette.add_actions([action])
    ref = weakref.ref(palette._table)
    delete_now(palette)
    del palette
    gc.collect()
    assert ref() is None
    delete_now(action)


def test_commandpalette_lists_actions_in_source_order(qtbot):
    _host, palette = make_palette_with(qtbot, ["alphabet", "xbeta", "beta"])
    palette.show()
    assert palette_rows(palette) == ["alphabet", "xbeta", "beta"]
    qtbot.keyClicks(palette._line, "bet")
    # best match first once something is typed
    assert palette_rows(palette) == ["beta", "xbeta", "alphabet"]
    palette._line.clear()
    assert palette_rows(palette) == ["alphabet", "xbeta", "beta"]


@skip_palette_on_macos
def test_commandpalette_action_clicked_emits_the_source_row(qtbot):
    _host, palette = make_palette_with(qtbot, ["alpha", "beta", "gamma"])
    palette.show()
    qtbot.keyClicks(palette._line, "gam")
    table = palette._table
    assert palette_rows(palette) == ["gamma"]
    rect = table.visualRect(table.model().index(0, 0))
    with qtbot.waitSignal(table.action_clicked, timeout=1000) as blocker:
        qtbot.mouseClick(
            table.viewport(), constants.MouseButton.LeftButton, pos=rect.center()
        )
    assert blocker.args == [2]
    assert palette.get_actions()[blocker.args[0]].text() == "gamma"


def make_second_area(host, titles: list[str]):
    from prettyqt.custom_widgets import scrollareatocwidget

    area = widgets.ScrollArea(parent=host, widget_resizable=True)
    area.setGeometry(300, 0, 300, 300)
    inner = widgets.Widget()
    area.setWidget(inner)
    box = inner.set_layout("vertical")
    sections = []
    for title in titles:
        section = scrollareatocwidget.SectionWidget(window_title=title)
        box.add(section)
        sections.append(section)
    area.show()
    return area, sections


def test_toc_set_widget_follows_the_new_area(qtbot):
    host, old_area, toc, _sections, _add = make_toc(qtbot, early=6)
    qtbot.waitUntil(lambda: len(toc_titles(toc)) == 6, timeout=1000)  # noqa: PLR2004
    old_model = toc.get_model(skip_proxies=True)
    old_proxy = toc.proxy
    new_area, new_sections = make_second_area(host, [f"new{i}" for i in range(6)])
    qtbot.waitUntil(lambda: new_area.v_scrollbar.maximum() > 0, timeout=1000)
    with (
        qtbot.waitSignal(old_model.destroyed, timeout=1000),
        qtbot.waitSignal(old_proxy.destroyed, timeout=1000),
    ):
        toc.set_widget(new_area)
    assert toc_titles(toc) == [f"new{i}" for i in range(6)]
    # one sort/filter proxy on top of the new model
    assert len(toc.get_models(proxies_only=True)) == 1
    current = toc.currentIndex()
    # the old area is not followed any more
    old_area.v_scrollbar.setValue(old_area.v_scrollbar.maximum())
    qtbot.wait(10)
    assert toc.currentIndex() == current
    # the new one is
    new_area.v_scrollbar.setValue(new_area.v_scrollbar.maximum())
    qtbot.waitUntil(
        lambda: toc.currentIndex().data(constants.USER_ROLE) is new_sections[-1],
        timeout=1000,
    )


def test_toc_last_section_becomes_current_at_the_end(qtbot):
    _host, area, toc, sections, _add = make_toc(qtbot, early=6)
    bar = area.v_scrollbar
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=1000)
    bar.setValue(bar.maximum())
    qtbot.waitUntil(
        lambda: toc.currentIndex().data(constants.USER_ROLE) is sections[-1],
        timeout=1000,
    )
    # one step back: the section nearest the top again
    bar.setValue(bar.maximum() - 1)
    current = toc.currentIndex().data(constants.USER_ROLE)
    assert current is not sections[-1]
    assert current in sections


def section_nearest_top(area, sections):
    viewport = area.viewport()
    visible = area.get_visible_widgets(typ=type(sections[0]))
    return min(
        (s for s in sections if s in visible),
        key=lambda s: abs(s.mapTo(viewport, core.QPoint(0, 0)).y()),
    )


def test_toc_updates_when_the_visible_sections_stay_the_same(qtbot):
    _host, area, toc, sections, _add = make_toc(qtbot, early=6)
    bar = area.v_scrollbar
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=1000)
    # two scroll positions with the same visible sections but another one on top
    seen: dict[tuple, tuple[int, Any]] = {}
    pair = None
    for value in range(bar.maximum()):
        bar.setValue(value)
        visible = tuple(id(w) for w in area.get_visible_widgets(typ=type(sections[0])))
        nearest = section_nearest_top(area, sections)
        if visible in seen and seen[visible][1] is not nearest:
            pair = (seen[visible][0], value, seen[visible][1], nearest)
            break
        seen.setdefault(visible, (value, nearest))
    assert pair is not None
    first_value, second_value, first, second = pair
    bar.setValue(first_value)
    assert toc.currentIndex().data(constants.USER_ROLE) is first
    bar.setValue(second_value)
    assert toc.currentIndex().data(constants.USER_ROLE) is second


def test_toc_follows_scrolling_after_a_click(qtbot):
    _host, area, toc, sections, _add = make_toc(qtbot, early=6)
    bar = area.v_scrollbar
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=1000)
    bar.setValue(0)
    qtbot.waitUntil(
        lambda: toc.currentIndex().data(constants.USER_ROLE) is sections[0],
        timeout=1000,
    )
    toc.setCurrentIndex(toc.model().index(3, 0, toc.rootIndex()))  # scrolls the area
    assert bar.value() > 0
    bar.setValue(0)
    assert toc.currentIndex().data(constants.USER_ROLE) is sections[0]


def test_filetree_refuses_a_missing_root(qtbot, tmp_path):
    make_tree_dirs(tmp_path)
    tree = custom_widgets.FileTree()
    qtbot.addWidget(tree)
    tree.set_root_path(tmp_path)
    root = tree.rootIndex()
    with pytest.raises(FileNotFoundError):
        tree.set_root_path(tmp_path / "missing")
    assert tree.rootIndex() == root
    assert root.isValid()


def test_filetree_root_maps_through_proxies(qtbot, tmp_path):
    make_tree_dirs(tmp_path)
    tree = custom_widgets.FileTree()
    qtbot.addWidget(tree)
    tree.proxifier.set_sort_filter_proxy()
    tree.set_root_path(tmp_path / "a")
    assert tree.rootIndex().model() is tree.model()
    role = widgets.FileSystemModel.Roles.FilePathRole
    # FilePathRole uses "/" on Windows too
    assert pathlib.Path(tree.rootIndex().data(role)) == tmp_path / "a"
    # The rows are listed asynchronously. Always use the view's (persistent) root:
    # a plain proxy index taken earlier dangles once the proxy re-maps while the
    # file system model loads (segfault / wrong counts on the CI runners).
    tree.show()
    if tree.model().canFetchMore(tree.rootIndex()):
        tree.model().fetchMore(tree.rootIndex())
    listed = 3  # a1, a2 and the file in make_tree_dirs
    qtbot.waitUntil(
        lambda: tree.model().rowCount(tree.rootIndex()) == listed, timeout=10_000
    )


def fresh_widget(parent=None) -> widgets.QWidget:
    """A widget of a new class.

    On PySide6 all instances of a class share one QMetaObject wrapper, which is
    invalidated when an instance it was read from is deleted by its parent;
    QObjectPropertiesModel keeps that wrapper, so every test inspects a class of
    its own.
    """
    return type("Inspected", (widgets.QWidget,), {})(parent)


@pytest.fixture
def properties_view(qtbot):
    host = widgets.Widget()
    qtbot.addWidget(host)
    host.setGeometry(0, 0, 400, 300)
    view = custom_widgets.QObjectPropertiesTableView(parent=host)
    view.setGeometry(0, 0, 400, 300)
    target = fresh_widget(host)
    target.setGeometry(0, 0, 50, 50)
    view.set_qobject(target)
    host.show()
    model = view.get_model(skip_proxies=True)
    changes: list[int] = []
    model.layoutChanged.connect(lambda *_: changes.append(1))
    yield view, target, model, changes
    # the view goes before the object it shows
    delete_now(view)


def test_properties_view_coalesces_refreshes(qtbot, properties_view):
    view, target, _model, changes = properties_view
    qtbot.wait(10)
    changes.clear()
    for i in range(20):
        target.resize(60 + i, 60)
        target.move(i, 0)
        target.setObjectName(f"name{i}")
    assert changes == []  # nothing synchronously
    qtbot.waitUntil(lambda: changes == [1], timeout=1000)
    qtbot.wait(10)
    assert changes == [1]
    view.unhook()


def test_properties_view_unhook_stops_a_pending_refresh(qtbot, properties_view):
    view, target, _model, changes = properties_view
    qtbot.wait(10)
    changes.clear()
    target.setObjectName("renamed")
    view.unhook()
    qtbot.wait(20)
    assert changes == []


def test_properties_view_switch_stops_a_pending_refresh(qtbot, properties_view):
    view, target, model, changes = properties_view
    qtbot.wait(10)
    changes.clear()
    target.setObjectName("renamed")
    view.set_qobject(fresh_widget(view.parentWidget()))
    new_model = view.get_model(skip_proxies=True)
    assert new_model is not model
    new_changes: list[int] = []
    new_model.layoutChanged.connect(lambda *_: new_changes.append(1))
    qtbot.wait(20)
    assert new_changes == []


def test_properties_view_inspected_object_deleted_with_pending_refresh(
    qtbot, properties_view
):
    view, target, _model, changes = properties_view
    qtbot.wait(10)
    changes.clear()
    target.setObjectName("renamed")
    # no repaint: QObjectPropertiesModel can not read a deleted object on PySide6
    view.hide()
    delete_now(target)
    qtbot.wait(20)  # must not raise
    assert changes == []
    view.unhook()


def log_records(count: int, start: int = 0) -> list:
    import logging

    return [
        logging.makeLogRecord({"msg": "message %s", "args": (i,), "levelname": "INFO"})
        for i in range(start, start + count)
    ]


def messages(model) -> list:
    return rows(model, 4)


def test_logrecordmodel_drops_the_oldest_rows(qtmodeltester):
    from prettyqt import itemmodels

    model = itemmodels.LogRecordModel(max_rows=3)
    assert model.get_max_rows() == 3  # noqa: PLR2004
    qtmodeltester.check(model)  # keeps watching the following changes
    removed: list[tuple[int, int]] = []
    model.rowsAboutToBeRemoved.connect(
        lambda _p, first, last: removed.append((first, last))
    )
    for record in log_records(5):
        model.add(record)
    assert messages(model) == ["message 2", "message 3", "message 4"]
    assert removed == [(0, 0), (0, 0)]
    removed.clear()
    model.add_items(log_records(2, start=5))
    assert messages(model) == ["message 4", "message 5", "message 6"]
    assert removed == [(0, 1)]
    removed.clear()
    # more new records than the limit: only the newest ones stay
    model.add_items(log_records(5, start=10))
    assert messages(model) == ["message 12", "message 13", "message 14"]
    model.set_max_rows(2)
    assert messages(model) == ["message 13", "message 14"]
    model.set_list(log_records(4))
    assert messages(model) == ["message 2", "message 3"]
    model.set_max_rows(None)
    model.add_items(log_records(3, start=20))
    assert len(model) == 5  # noqa: PLR2004


def test_logrecordmodel_limit_defaults(qapp):
    from prettyqt import itemmodels

    assert itemmodels.LogRecordModel().get_max_rows() == 10_000  # noqa: PLR2004
    model = itemmodels.LogRecordModel(log_records(5), max_rows=2)
    assert messages(model) == ["message 3", "message 4"]
    with pytest.raises(ValueError):  # noqa: PT011
        model.set_max_rows(0)


def test_logrecordtableview_max_rows(qtbot):
    import logging

    view = custom_widgets.LogRecordTableView(max_rows=2)
    qtbot.addWidget(view)
    assert view.get_max_rows() == 2  # noqa: PLR2004
    log = logging.getLogger("prettyqt.test_views_review_l.max_rows")
    log.setLevel(logging.DEBUG)
    try:
        view.set_logger(log)
        for i in range(4):
            log.info("entry %s", i)
        assert rows(view.model(), 4) == ["entry 2", "entry 3"]
        view.set_max_rows(1)
        assert rows(view.model(), 4) == ["entry 3"]
    finally:
        log.removeHandler(view.handler)
    other = custom_widgets.LogRecordTableView()
    qtbot.addWidget(other)
    assert other.get_max_rows() == 10_000  # noqa: PLR2004
    with pytest.raises(ValueError):  # noqa: PT011
        custom_widgets.LogRecordTableView(max_rows=0)


@skip_palette_on_macos
def test_commandpalette_event_filter_survives_its_destruction(qtbot):
    # Windows sends focus / hide events of the line edit through the palette's
    # filter while the palette is being destroyed (its wrapper is already gone).
    palette = custom_widgets.CommandPalette()
    other = core.QObject()
    event = core.QEvent(core.QEvent.Type.FocusOut)
    if qt.API == "pyside6":
        import shiboken6

        shiboken6.delete(palette)
    else:
        from PyQt6 import sip

        sip.delete(palette)
    assert palette.eventFilter(other, event) is False


@skip_palette_on_macos
@pytest.mark.skipif(
    sys.platform == "win32", reason="window shortcuts don't fire on Windows CI"
)
@pytest.mark.parametrize(
    "key",
    [
        constants.Key.Key_Escape,
        constants.Key.Key_Return,
        constants.Key.Key_Up,
        constants.Key.Key_Down,
    ],
)
def test_commandpalette_keys_win_over_window_shortcuts(qtbot, key):
    host, palette, hits = make_palette(qtbot)
    window_hits: list[str] = []
    action = gui.Action(
        text="window action",
        shortcut=gui.QKeySequence(key),
        triggered=lambda: window_hits.append("window"),
    )
    host.addAction(action)
    host.activateWindow()
    qtbot.waitUntil(host.isActiveWindow)
    # without the palette the window shortcut fires
    qtbot.keyClick(host, key)
    assert window_hits == ["window"]
    palette.show()
    press(qtbot, palette, key)
    assert window_hits == ["window"]
    if key == constants.Key.Key_Escape:
        assert not palette.isVisible()
    elif key == constants.Key.Key_Return:
        assert hits == palette_rows(palette)[:1]
