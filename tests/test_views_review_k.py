"""Review of the base view wrappers.

AbstractItemViewMixin, HeaderView, TreeView, TableView, ListView and ColumnView.
"""

import pytest

from prettyqt import constants, core, gui, widgets


def make_table_model(rows: int = 3, columns: int = 3, labels=None):
    model = gui.StandardItemModel(rows, columns)
    for row in range(rows):
        for column in range(columns):
            model.setItem(row, column, gui.StandardItem(f"{row}{column}"))
    if labels is not None:
        model.setHorizontalHeaderLabels(labels)
    return model


def make_tree_model():
    """Return a model with p (children a, b, c), q and r on top level."""
    model = gui.StandardItemModel()
    parent = gui.StandardItem("p")
    for name in "abc":
        parent.appendRow(gui.StandardItem(name))
    model.appendRow(parent)
    model.appendRow(gui.StandardItem("q"))
    model.appendRow(gui.StandardItem("r"))
    return model


def flush_deletes(objects):
    """Run the deferred deletes of the given objects only."""
    app = widgets.QApplication.instance()
    for obj in objects:
        app.sendPostedEvents(obj, core.QEvent.Type.DeferredDelete.value)


def selection_model_children(view):
    return [c for c in view.children() if isinstance(c, core.QItemSelectionModel)]


# set_model


def test_set_model_keeps_parent_of_foreign_model(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    owner = core.QObject()
    model = make_table_model()
    model.setParent(owner)
    view.set_model(model)
    assert model.parent() is owner
    assert view.model() is model


def test_set_model_parents_orphan_model(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    model = make_table_model()
    view.set_model(model)
    assert model.parent() is view


def test_set_model_keeps_selection_model_shared_with_other_view(qtbot):
    view_1 = widgets.TableView()
    view_2 = widgets.TableView()
    qtbot.addWidget(view_1)
    qtbot.addWidget(view_2)
    model = make_table_model()
    view_1.set_model(model)
    view_2.setModel(model)
    shared = core.ItemSelectionModel(model)
    view_1.setSelectionModel(shared)
    view_2.setSelectionModel(shared)
    view_1.set_model(make_table_model())
    flush_deletes([shared])
    assert view_2.selectionModel() is shared
    view_2.select_index((1, 1))
    assert shared.isSelected(model.index(1, 1))


def test_set_model_swaps_do_not_accumulate_selection_models(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    model_1 = make_table_model()
    model_2 = make_table_model()
    for i in range(6):
        view.set_model(model_1 if i % 2 == 0 else model_2)
        flush_deletes(selection_model_children(view))
    remaining = selection_model_children(view)
    assert remaining == [view.selectionModel()]
    assert view.selectionModel().model() is model_2
    view.select_index((2, 1))
    assert view.selectionModel().isSelected(model_2.index(2, 1))


def test_set_model_tree_and_column_view_selection_works(qtbot):
    for kls in (widgets.TreeView, widgets.ColumnView, widgets.ListView):
        view = kls()
        qtbot.addWidget(view)
        model = make_tree_model()
        view.set_model(make_tree_model())
        view.set_model(model)
        flush_deletes(selection_model_children(view))
        assert isinstance(view.selectionModel(), core.ItemSelectionModel)
        view.set_current_index(model.index(1, 0), current=True)
        assert view.current_index() == model.index(1, 0)


def test_set_model_none(qtbot):
    view = widgets.TreeView()
    qtbot.addWidget(view)
    view.set_model(make_table_model())
    with qtbot.waitSignal(view.model_changed):
        view.set_model(None)
    assert view.model() is None
    assert view.selectionModel() is not None
    assert len(view) == 0
    assert list(view.selected_rows()) == []


# set_model releases what prettyqt made or adopted


def is_deleted(obj) -> bool:
    from prettyqt import debugging

    return debugging.is_deleted(obj)


def swap(view, model):
    """set_model, then run the deferred deletes of everything the view had."""
    old = [*view.get_models(), *selection_model_children(view)]
    view.set_model(model)
    flush_deletes([obj for obj in old if not is_deleted(obj)])
    return old


def test_set_model_releases_adopted_orphan(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    orphan = make_table_model()
    view.set_model(orphan)
    with qtbot.waitSignal(orphan.destroyed):
        view.set_model(make_table_model())


def test_set_model_releases_proxifier_proxies(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model())
    transposed = view.proxifier.transpose()
    styled = view.proxifier[0].style(foreground="red")
    sliced = view.proxifier[:, 1:].filter()
    model = view.get_model(skip_proxies=True)
    swap(view, make_table_model())
    assert all(is_deleted(obj) for obj in (sliced, styled, transposed, model))


def test_set_model_keeps_orphan_the_view_showed_before_adopting(qtbot):
    # adopted while the view already used it: prettyqt can't tell its other users
    view = widgets.TableView()
    qtbot.addWidget(view)
    orphan = make_table_model()
    view.setModel(orphan)  # plain Qt: no parent yet
    proxy = view.proxifier[0].style(foreground="red")
    assert orphan.parent() is view
    swap(view, make_table_model())
    assert is_deleted(proxy)
    assert not is_deleted(orphan)


def test_set_model_releases_model_from_set_model_for(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    import ast

    view.set_model_for(ast.parse("x = 1"))
    model = view.model()
    swap(view, make_table_model())
    assert is_deleted(model)


def test_set_model_keeps_caller_owned_models(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    owner = core.QObject()
    owned = make_table_model()
    owned.setParent(owner)
    view.set_model(owned)
    swap(view, make_table_model())
    assert not is_deleted(owned)
    # a model made with the view as parent is the caller's too
    child = gui.StandardItemModel(2, 2, parent=view)
    view.set_model(child)
    swap(view, make_table_model())
    assert not is_deleted(child)
    assert child.parent() is view


def test_set_model_keeps_orphan_that_got_a_parent(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    model = make_table_model()
    view.set_model(model)
    owner = core.QObject()
    model.setParent(owner)  # how a caller keeps an orphan for later
    swap(view, make_table_model())
    assert not is_deleted(model)
    view.set_model(model)
    assert view.model().index(1, 1).data() == "11"


def test_set_model_keeps_model_shared_with_another_view(qtbot):
    view_1 = widgets.TableView()
    view_2 = widgets.TableView()
    qtbot.addWidget(view_1)
    qtbot.addWidget(view_2)
    model = make_table_model()
    view_1.set_model(model)  # adopted by view_1
    view_2.set_model(model)
    swap(view_1, make_table_model())
    assert not is_deleted(model)
    assert view_2.model() is model
    assert model.parent() is view_1


def test_set_model_keeps_proxy_shown_by_another_view(qtbot):
    view_1 = widgets.TableView()
    view_2 = widgets.TableView()
    qtbot.addWidget(view_1)
    qtbot.addWidget(view_2)
    model = make_table_model()
    view_1.set_model(model)
    proxy = view_1.proxifier.transpose()
    view_2.set_model(proxy)
    swap(view_1, make_table_model())
    assert not is_deleted(proxy)
    assert not is_deleted(model)
    assert view_2.model().index(1, 0).data() == "01"


def test_set_model_keeps_model_that_is_still_a_proxy_source(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    model = make_table_model()
    view.set_model(model)
    owner = core.QObject()
    proxy = core.SortFilterProxyModel(source_model=model, parent=owner)
    swap(view, make_table_model())
    assert not is_deleted(model)
    assert proxy.rowCount() == 3  # noqa: PLR2004


def test_set_model_keeps_the_new_models_sources(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    model = make_table_model()
    view.set_model(model)
    transposed = view.proxifier.transpose()
    # a proxy on top of the current chain: everything below stays
    swap(view, core.SortFilterProxyModel(source_model=transposed))
    assert not is_deleted(transposed)
    assert not is_deleted(model)
    swap(view, model)  # the same model again
    assert not is_deleted(model)
    assert view.model() is model


def test_set_model_swaps_with_proxify_chain_do_not_accumulate(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model())
    counts = []
    for _ in range(4):
        old = [*view.get_models(), *selection_model_children(view)]
        view.set_model(make_table_model())
        view.proxifier.transpose()
        view.proxifier[0].style(foreground="red")
        flush_deletes([obj for obj in old if not is_deleted(obj)])
        flush_deletes(selection_model_children(view))
        counts.append(len(view.children()))
    assert len(set(counts)) == 1, counts


def make_filter_view(qtbot, model=None):
    from prettyqt import custom_widgets

    view = widgets.TableView()
    qtbot.addWidget(view)
    if model is not None:
        view.set_model(model)
    header = custom_widgets.FilterHeader(parent=view)
    view.setHorizontalHeader(header)
    return view, header


def test_set_model_with_filterheader_does_not_accumulate(qtbot):
    view, header = make_filter_view(qtbot, make_table_model())
    counts = []
    for _ in range(4):
        raw = view.get_model(skip_proxies=True)
        swap(view, make_table_model())
        flush_deletes(selection_model_children(view))
        assert not is_deleted(header._proxy)
        assert is_deleted(raw)  # the adopted model under the filter proxy
        counts.append(len(view.children()))
    assert len(set(counts)) == 1, counts
    assert view.get_models(proxies_only=True) == [header._proxy]


def test_set_model_filterheader_on_a_proxify_chain(qtbot):
    view, header = make_filter_view(qtbot)
    for _ in range(3):
        model = make_table_model()
        swap(view, model)
        styled = view.proxifier[0].style(foreground="red")
        assert view.get_models() == [styled, header._proxy, model]
    swap(view, make_table_model())
    assert is_deleted(styled)
    assert is_deleted(model)
    assert not is_deleted(header._proxy)


# model_changed fires once, with the model the view shows


def test_model_changed_fires_once_with_final_model(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    seen = []
    view.model_changed.connect(seen.append)
    model = make_table_model()
    view.set_model(model)
    assert seen == [model]


def test_model_changed_fires_once_with_filterheader_proxy(qtbot):
    view, header = make_filter_view(qtbot, make_table_model())
    seen = []
    view.model_changed.connect(seen.append)
    model = make_table_model()
    view.set_model(model)
    assert seen == [header._proxy]
    assert view.model() is header._proxy
    assert header._proxy.sourceModel() is model
    assert len(header._editors) == 3  # noqa: PLR2004


def test_set_model_none_releases_and_filterheader_recovers(qtbot):
    model = make_table_model()
    view, header = make_filter_view(qtbot, model)
    seen = []
    view.model_changed.connect(seen.append)
    swap(view, None)
    assert seen == [None]
    assert view.model() is None
    assert is_deleted(model)
    assert not is_deleted(header._proxy)
    assert header._editors == []
    new = make_table_model(labels=["a", "b", "c"])
    view.set_model(new)
    assert seen == [None, header._proxy]
    assert header._proxy.sourceModel() is new
    header._editors[0].set_value("10")
    assert [view.model().index(r, 0).data() for r in range(view.model().rowCount())] == [
        "10"
    ]


def test_set_model_none_releases_proxies(qtbot):
    view = widgets.TreeView()
    qtbot.addWidget(view)
    model = make_table_model()
    view.set_model(model)
    proxy = view.proxifier.transpose()
    swap(view, None)
    assert is_deleted(proxy)
    assert is_deleted(model)


def test_replaced_filterheader_stops_wrapping(qtbot):
    view, header = make_filter_view(qtbot, make_table_model())
    view.setHorizontalHeader(widgets.HeaderView(constants.HORIZONTAL, view))
    assert is_deleted(header)
    seen = []
    view.model_changed.connect(seen.append)
    model = make_table_model()
    view.set_model(model)
    assert seen == [model]
    assert view.model() is model


# selection helpers


def test_selected_rows_with_hidden_first_column(qtbot):
    for kls in (widgets.TableView, widgets.TreeView):
        view = kls()
        qtbot.addWidget(view)
        view.set_model(make_table_model())
        view.set_selection_behavior("rows")
        view.select_index((1, 0), expand="rows")
        view.setColumnHidden(0, True)
        assert list(view.selected_rows()) == [1]
        assert list(view.selected_data(constants.DISPLAY_ROLE)) == ["10"]


def test_move_row_selection_keeps_all_rows(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model(5, 2))
    view.set_selection_behavior("rows")
    view.select_index((1, 0), expand="rows")
    view.select_index((2, 0), expand="rows", clear=False)
    view.move_row_selection(1)
    assert list(view.selected_rows()) == [2, 3]


def test_move_row_selection_stays_under_parent(qtbot):
    view = widgets.TreeView()
    qtbot.addWidget(view)
    model = make_tree_model()
    view.set_model(model)
    view.expandAll()
    parent = model.index(0, 0)
    view.set_current_index(model.index(0, 0, parent), current=True, expand="rows")
    view.move_row_selection(1)
    assert [i.data() for i in view.selected_indexes()] == ["b"]
    assert view.current_index() == model.index(1, 0, parent)


def test_select_last_row_in_tree(qtbot):
    view = widgets.TreeView()
    qtbot.addWidget(view)
    model = make_tree_model()
    view.set_model(model)
    view.select_last_row()
    assert view.currentIndex() == model.index(2, 0)
    assert view.currentIndex().data() == "r"


def test_row_helpers_without_model(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.select_first_row()
    view.select_last_row()
    assert view.get_size_hint_for_column(0) == 0
    assert view.get_visible_section_span("horizontal") == (-1, -1)
    assert widgets.AbstractItemViewMixin.get_visible_section_span(view, "vertical") == (
        -1,
        -1,
    )


def test_get_size_hint_for_column_empty_model(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model(0, 2))
    assert view.get_size_hint_for_column(0) == 0


# delegates


class ReviewKDelegate(widgets.StyledItemDelegate):
    ID = "review_k_test"

    def __init__(self, *args, flavour: str = "plain", **kwargs):
        super().__init__(*args, **kwargs)
        self.flavour = flavour


def test_set_delegate_for_columns_passes_kwargs(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model())
    dlg = view.set_delegate("review_k_test", column=[0, 2], flavour="spicy")
    for column in (0, 2):
        set_dlg = view.itemDelegateForColumn(column)
        assert isinstance(set_dlg, ReviewKDelegate)
        assert set_dlg.flavour == "spicy"
    assert dlg is view.itemDelegateForColumn(0)
    assert view.itemDelegateForColumn(1) is not view.itemDelegateForColumn(0)


def test_set_delegate_none_has_parent(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    dlg = view.set_delegate(None)
    assert dlg.parent() is view
    assert view.itemDelegate() is dlg


# HeaderView


def test_header_id_with_non_str_labels(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)

    class Model(core.QAbstractTableModel):
        def rowCount(self, parent=None):
            return 2

        def columnCount(self, parent=None):
            return 2

        def data(self, index, role=constants.DISPLAY_ROLE):
            return None

    view.set_model(Model(view))
    header_id = view.h_header.generate_header_id()
    assert header_id.endswith(".state")
    settings: dict = {}
    view.h_header.save_state(settings)
    assert view.h_header.load_state(settings)


def test_header_id_unchanged_for_str_labels(qtbot):
    import hashlib

    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model(labels=["a", "b", "c"]))
    digest = hashlib.md5(b"a,b,c").hexdigest()
    assert view.h_header.generate_header_id() == f"HeaderView_{digest}.state"


def test_header_slice(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model(labels=["a", "b", "c"]))
    view.h_header[1:].set_hidden(True)
    assert [view.h_header.isSectionHidden(i) for i in range(3)] == [False, True, True]
    view.h_header[:].resize(120)
    assert view.columnWidth(0) == 120  # noqa: PLR2004


def test_header_load_state_reports_failure(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model())
    assert not view.h_header.load_state({"k": b"garbage"}, "k")
    assert not view.h_header.load_state({}, "k")
    settings: dict = {}
    view.h_header.resizeSection(1, 77)
    view.h_header.save_state(settings, "k")
    other = widgets.TableView()
    qtbot.addWidget(other)
    other.set_model(make_table_model())
    assert other.h_header.load_state(settings, "k")
    assert other.columnWidth(1) == 77  # noqa: PLR2004


def test_header_wrapper_visual_range_includes_last_section(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model(labels=["a", "b", "c"]))
    view.resize(500, 300)
    view.show()
    qtbot.waitExposed(view)
    assert view.h_header.is_in_visual_range(2)
    assert view.h_header[-1].is_in_visual_range()
    assert view.h_header[0:3].is_in_visual_range()


def test_header_visual_range_without_model(qtbot):
    header = widgets.HeaderView("horizontal")
    qtbot.addWidget(header)
    assert not header.is_in_visual_range(0)
    view = widgets.TableView()
    qtbot.addWidget(view)
    assert not view.is_cell_visible(0, 0)


def test_header_context_menu_is_released(qtbot):
    view = widgets.TableView()
    qtbot.addWidget(view)
    view.set_model(make_table_model(labels=["a", "b", "c"]))
    header = view.h_header

    def close_menu():
        if (popup := widgets.QApplication.activePopupWidget()) is not None:
            popup.close()

    for _ in range(2):
        core.QTimer.singleShot(0, close_menu)
        event = gui.QContextMenuEvent(
            gui.QContextMenuEvent.Reason.Mouse, core.QPoint(5, 5), core.QPoint(5, 5)
        )
        widgets.QApplication.sendEvent(header, event)
    menus = header.findChildren(widgets.QMenu)
    flush_deletes(menus)
    assert header.findChildren(widgets.QMenu) == []


# TreeView


def test_treeview_keeps_passed_style_sheet(qtbot):
    view = widgets.TreeView(style_sheet="QTreeView { color: red }")
    qtbot.addWidget(view)
    assert view.styleSheet() == "QTreeView { color: red }"
    default = widgets.TreeView()
    qtbot.addWidget(default)
    assert "padding" in default.styleSheet()


@pytest.mark.parametrize("kls", [widgets.TableView, widgets.TreeView])
def test_set_sorting_enabled_does_not_sort(qtbot, kls):
    view = kls()
    qtbot.addWidget(view)
    model = core.QStringListModel(["c", "a", "b"])
    view.set_model(model)
    view.h_header.setSortIndicator(0, constants.ASCENDING)
    view.set_sorting_enabled(True)
    assert view.isSortingEnabled()
    assert [model.index(i, 0).data() for i in range(3)] == ["c", "a", "b"]
    view.set_sorting_enabled(False)
    view.set_sorting_enabled(True, do_sort=True)
    assert [model.index(i, 0).data() for i in range(3)] == ["a", "b", "c"]


# TableView


@pytest.mark.parametrize("direction", ["left_to_right", "right_to_left"])
def test_tableview_visible_section_span_end_is_exclusive(qtbot, direction):
    view = widgets.TableView(layout_direction=direction)
    qtbot.addWidget(view)
    view.set_model(make_table_model(20, 10))
    view.h_header.setDefaultSectionSize(100)
    view.v_header.setDefaultSectionSize(30)
    view.resize(400, 200)
    view.show()
    qtbot.waitExposed(view)
    assert view.isRightToLeft() == (direction == "right_to_left")
    rect = view.viewport().rect()
    last_column = max(view.columnAt(rect.left()), view.columnAt(rect.right()))
    last_row = view.rowAt(rect.bottom())
    assert 0 < last_column < 9  # noqa: PLR2004
    assert view.get_visible_section_span("horizontal") == (0, last_column + 1)
    assert view.get_visible_section_span("vertical") == (0, last_row + 1)
    assert view.get_visible_section_span("horizontal", margin=1) == (0, last_column + 2)
    base_span = widgets.AbstractItemViewMixin.get_visible_section_span
    assert base_span(view, "horizontal") == view.get_visible_section_span("horizontal")


@pytest.mark.parametrize("direction", ["left_to_right", "right_to_left"])
def test_tableview_resize_visible_columns(qtbot, direction):
    view = widgets.TableView(layout_direction=direction)
    qtbot.addWidget(view)
    view.resize_visible_columns_to_contents()  # no model
    model = make_table_model(3, 10)
    model.setItem(0, 0, gui.StandardItem("a much longer text than the others " * 2))
    view.set_model(model)
    view.h_header.setDefaultSectionSize(100)
    view.resize(400, 200)
    view.show()
    qtbot.waitExposed(view)
    view.resize_visible_columns_to_contents()
    assert view.columnWidth(0) > 100  # noqa: PLR2004
    assert view.columnWidth(9) == 100  # noqa: PLR2004


def test_expand_all_with_depth_on_a_plain_qt_model(qtbot):
    model = gui.QStandardItemModel()
    top = gui.QStandardItem("top")
    child = gui.QStandardItem("child")
    child.appendRow(gui.QStandardItem("grandchild"))
    top.appendRow(child)
    model.appendRow(top)
    view = widgets.TreeView()
    qtbot.addWidget(view)
    view.set_model(model)
    view.expand_all(depth=1)
    assert view.isExpanded(model.index(0, 0))
    assert not view.isExpanded(model.index(0, 0, model.index(0, 0)))


def test_slice_color_values_signals_only_visible_cells(qtbot):
    # the visible span ends exclusive: its dataChanged must name existing cells
    from prettyqt import itemmodels

    source = gui.StandardItemModel(3, 3)
    for r in range(3):
        for c in range(3):
            source.setData(source.index(r, c), r * 3 + c, constants.EDIT_ROLE)
    host = widgets.Widget()
    qtbot.addWidget(host)
    view = widgets.TableView(parent=host)
    view.setGeometry(0, 0, 600, 400)  # all cells fit: the content ends inside
    proxy = itemmodels.SliceColorValuesProxyModel(parent=view)
    proxy.setSourceModel(source)
    view.set_model(proxy)
    host.show()
    changed = []
    proxy.dataChanged.connect(lambda tl, br, *_: changed.append((tl, br)))
    color = proxy.index(1, 1).data(constants.BACKGROUND_ROLE)
    assert isinstance(color, gui.QColor)
    assert changed
    assert all(tl.isValid() and br.isValid() for tl, br in changed)
