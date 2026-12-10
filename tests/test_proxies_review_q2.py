"""Review of the slice proxies (batch Q2).

SliceIdentityProxyModel (the base of all slice proxies), SliceDisplayTextProxyModel,
SliceHighlightCurrentProxyModel, SliceMapRoleProxyModel, SliceToMarkdownProxyModel
and SliceValueTransformationProxyModel.
"""

from prettyqt import constants, core, gui, itemmodels


def make_table(rows: int = 4, columns: int = 3) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(rows):
        model.appendRow([gui.StandardItem(f"{row}{col}") for col in range(columns)])
    model.setHorizontalHeaderLabels([f"h{col}" for col in range(columns)])
    return model


def make_tree() -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(2):
        parent = gui.StandardItem(f"p{row}")
        parent.appendRow([gui.StandardItem(f"c{row}0"), gui.StandardItem(f"c{row}1")])
        parent.appendRow([gui.StandardItem(f"d{row}0"), gui.StandardItem(f"d{row}1")])
        model.appendRow([parent, gui.StandardItem(f"q{row}")])
    return model


def record_data_changed(model) -> list[tuple]:
    """Record dataChanged as (parent data, top, left, bottom, right, roles)."""
    calls = []

    def on_changed(top_left, bottom_right, roles=()):
        calls.append((
            top_left.parent().data(),
            top_left.row(),
            top_left.column(),
            bottom_right.row(),
            bottom_right.column(),
            sorted(int(getattr(r, "value", r)) for r in roles),
        ))

    model.dataChanged.connect(on_changed)
    return calls


def role_ints(*roles) -> list[int]:
    return sorted(int(getattr(r, "value", r)) for r in roles)


# SliceIdentityProxyModel


def test_slice_setters_emit_data_changed_for_old_and_new_slice():
    proxy = itemmodels.SliceIdentityProxyModel(indexer=(slice(None), 0))
    source = make_table()
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    proxy.set_column_slice(2)
    # union of old column 0 and new column 2
    assert calls == [(None, 0, 0, 3, 2, [])]
    calls.clear()
    proxy.set_row_slice(slice(1, 2))
    assert calls == [(None, 0, 2, 3, 2, [])]
    calls.clear()
    proxy.setProperty("row_slice", [2, 3, None])
    assert proxy.get_row_slice() == slice(2, 3)
    assert calls == [(None, 1, 2, 2, 2, [])]


def test_set_indexer_emits_once_and_not_when_unchanged():
    proxy = itemmodels.SliceIdentityProxyModel()
    source = make_table()
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    proxy.set_indexer((slice(0, 1), slice(1, 2)))
    assert len(calls) == 1
    proxy.set_indexer((slice(0, 1), slice(1, 2)))
    assert len(calls) == 1


def test_set_indexer_semantics_int_is_column_slice_is_row():
    proxy = itemmodels.SliceIdentityProxyModel()
    source = make_table()
    proxy.setSourceModel(source)
    proxy.set_indexer(1)
    assert proxy.get_column_slice() == slice(1, 2)
    assert proxy.get_row_slice() == slice(None)
    proxy.set_indexer(None)
    proxy.set_indexer(slice(1, 3))
    assert proxy.get_row_slice() == slice(1, 3)
    assert proxy.get_column_slice() == slice(None)


def test_slice_change_refreshes_child_levels_of_a_tree():
    proxy = itemmodels.SliceIdentityProxyModel(indexer=(slice(None), 0))
    source = make_tree()
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    proxy.set_column_slice(1)
    assert sorted(calls, key=str) == sorted(
        [(None, 0, 0, 1, 1, []), ("p0", 0, 0, 1, 1, []), ("p1", 0, 0, 1, 1, [])],
        key=str,
    )


def test_slice_change_without_source_does_nothing():
    proxy = itemmodels.SliceIdentityProxyModel()
    calls = record_data_changed(proxy)
    proxy.set_indexer((0, 0))
    assert calls == []


def test_slice_kwargs_are_kept_without_indexer():
    proxy = itemmodels.SliceIdentityProxyModel(column_slice=[1, 2, None])
    assert proxy.get_column_slice() == slice(1, 2)


def test_negative_and_stepped_slices():
    proxy = itemmodels.SliceIdentityProxyModel(indexer=(slice(None, None, -2), -1))
    source = make_table()
    proxy.setSourceModel(source)
    inside = [
        (row, col)
        for row in range(4)
        for col in range(3)
        if proxy.indexer_contains(proxy.index(row, col))
    ]
    assert inside == [(1, 2), (3, 2)]


def test_slice_filter_still_resets_instead_of_data_changed():
    proxy = itemmodels.SliceFilterProxyModel(indexer=(slice(None), slice(None)))
    source = make_table()
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    resets = []
    proxy.modelReset.connect(lambda: resets.append(True))
    proxy.set_indexer((slice(0, 2), 1))
    assert resets == [True]
    assert calls == []


# SliceDisplayTextProxyModel


def test_display_text_bad_format_returns_raw_value():
    source = gui.StandardItemModel.from_dict(dict(a=[1.5, 2.5], b=[1, 2]))
    proxy = itemmodels.SliceDisplayTextProxyModel(float_format="{:d}")
    proxy.setSourceModel(source)
    assert proxy.index(0, 0).data() == 1.5  # noqa: PLR2004
    assert proxy.index(0, 1).data() == "1.0000"


def test_display_text_format_setters_emit_data_changed():
    source = gui.StandardItemModel.from_dict(dict(a=[1.5, 2.5], b=[1, 2]))
    proxy = itemmodels.SliceDisplayTextProxyModel(indexer=(slice(None), 0))
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    proxy.set_float_format("{:.1f}")
    assert proxy.index(0, 0).data() == "1.5"
    assert calls == [(None, 0, 0, 1, 0, role_ints(constants.DISPLAY_ROLE))]
    calls.clear()
    proxy.setProperty("int_format", "{:d}")
    assert len(calls) == 1
    calls.clear()
    proxy.set_column_slice(1)
    assert calls == [(None, 0, 0, 1, 1, role_ints(constants.DISPLAY_ROLE))]
    assert proxy.index(0, 1).data() == "1"
    assert proxy.index(0, 0).data() == 1.5  # noqa: PLR2004


def test_display_text_formats_dates_and_passes_other_roles():
    source = gui.StandardItemModel()
    item = gui.StandardItem()
    item.setData(core.QDateTime(2020, 1, 2, 3, 4, 5), constants.DISPLAY_ROLE)
    item.setData("tip", constants.TOOLTIP_ROLE)
    source.appendRow([item])
    proxy = itemmodels.SliceDisplayTextProxyModel(datetime_format="%Y-%m-%d")
    proxy.setSourceModel(source)
    assert proxy.index(0, 0).data() == "2020-01-02"
    assert proxy.index(0, 0).data(constants.TOOLTIP_ROLE) == "tip"


# SliceValueTransformationProxyModel


def test_value_transformation_fn_gets_the_selector_role_value():
    # LogRecordTableView relies on this: color_log gets the displayed level name.
    source = make_table()
    source.item(0, 0).setData("tip", constants.TOOLTIP_ROLE)
    proxy = itemmodels.SliceValueTransformationProxyModel()
    proxy.setSourceModel(source)
    proxy.add_transformer(
        lambda x: f"{x}!", role=constants.TOOLTIP_ROLE, selector=lambda x: x == "00"
    )
    assert proxy.index(0, 0).data(constants.TOOLTIP_ROLE) == "00!"
    assert proxy.index(1, 0).data(constants.TOOLTIP_ROLE) is None
    assert proxy.index(0, 0).data() == "00"


def test_value_transformation_raising_transformer_is_skipped():
    source = make_table()
    proxy = itemmodels.SliceValueTransformationProxyModel()
    proxy.setSourceModel(source)
    proxy.add_transformer(lambda x: f"{x}B")
    proxy.add_transformer(lambda x: 1 / 0)
    proxy.add_transformer(lambda x: f"{x}C", selector=lambda x: x.missing)
    assert proxy.index(0, 0).data() == "00B"


def test_value_transformation_add_and_clear_emit_data_changed():
    source = make_table()
    proxy = itemmodels.SliceValueTransformationProxyModel(indexer=(slice(1, 3), 1))
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    proxy.add_transformer(str.upper, role=constants.TOOLTIP_ROLE)
    assert calls == [(None, 1, 1, 2, 1, role_ints(constants.TOOLTIP_ROLE))]
    calls.clear()
    proxy.clear()
    assert calls == [(None, 1, 1, 2, 1, role_ints(constants.TOOLTIP_ROLE))]
    assert proxy.index(1, 1).data() == "11"


# SliceMapRoleProxyModel


def make_map_proxy(**kwargs):
    source = make_table()
    for row in range(4):
        source.item(row, 0).setData(f"user{row}", constants.USER_ROLE)
    proxy = itemmodels.SliceMapRoleProxyModel(
        {constants.USER_ROLE: constants.DISPLAY_ROLE}, indexer=0, **kwargs
    )
    proxy.setSourceModel(source)
    return source, proxy


def test_map_role_set_data_writes_the_mapped_source_role():
    source, proxy = make_map_proxy()
    assert proxy.setData(proxy.index(1, 0), "new", constants.DISPLAY_ROLE)
    assert source.item(1, 0).data(constants.USER_ROLE) == "new"
    assert source.item(1, 0).data(constants.DISPLAY_ROLE) == "10"
    assert proxy.index(1, 0).data() == "new"
    # outside the slice nothing is mapped
    assert proxy.setData(proxy.index(1, 1), "x", constants.DISPLAY_ROLE)
    assert source.item(1, 1).data(constants.DISPLAY_ROLE) == "x"


def test_map_role_set_data_is_refused_with_a_converter():
    source, proxy = make_map_proxy(converter=str.upper)
    assert proxy.index(0, 0).data() == "USER0"
    assert not proxy.setData(proxy.index(0, 0), "new", constants.DISPLAY_ROLE)
    assert source.item(0, 0).data(constants.USER_ROLE) == "user0"


def test_map_role_raising_converter_returns_raw_value():
    _source, proxy = make_map_proxy(converter=lambda x: 1 / 0)
    assert proxy.index(0, 0).data() == "user0"


def test_map_role_set_mapping_emits_data_changed_instead_of_reset():
    _source, proxy = make_map_proxy()
    calls = record_data_changed(proxy)
    resets = []
    proxy.modelReset.connect(lambda: resets.append(True))
    proxy.set_mapping({constants.USER_ROLE: constants.TOOLTIP_ROLE})
    assert resets == []
    assert calls == [
        (None, 0, 0, 3, 0, role_ints(constants.DISPLAY_ROLE, constants.TOOLTIP_ROLE))
    ]
    assert proxy.index(0, 0).data() == "00"
    assert proxy.index(0, 0).data(constants.TOOLTIP_ROLE) == "user0"


def test_map_role_source_changes_announce_the_target_role():
    source, proxy = make_map_proxy()
    calls = record_data_changed(proxy)
    source.item(2, 0).setData("changed", constants.USER_ROLE)
    assert (None, 2, 0, 2, 0, role_ints(constants.DISPLAY_ROLE)) in calls
    # a sort filter proxy on top which sorts by DisplayRole sees the change
    sort_proxy = core.SortFilterProxyModel()
    sort_proxy.setSourceModel(proxy)
    sort_proxy.setDynamicSortFilter(True)
    sort_proxy.sort(0)
    assert [sort_proxy.index(r, 0).data() for r in range(4)] == [
        "changed",
        "user0",
        "user1",
        "user3",
    ]
    source.item(2, 0).setData("zzz", constants.USER_ROLE)
    assert [sort_proxy.index(r, 0).data() for r in range(4)] == [
        "user0",
        "user1",
        "user3",
        "zzz",
    ]


def test_map_role_via_proxifier_follows_source_changes(qtbot):
    from prettyqt import widgets

    view = widgets.TableView()
    qtbot.addWidget(view)
    source = make_table()
    view.set_model(source)
    proxy = view.proxifier[:, 0].map_role(constants.USER_ROLE, constants.DISPLAY_ROLE)
    calls = record_data_changed(proxy)
    source.item(0, 0).setData("u", constants.USER_ROLE)
    assert (None, 0, 0, 0, 0, role_ints(constants.DISPLAY_ROLE)) in calls


# SliceHighlightCurrentProxyModel


def make_highlight_source() -> gui.StandardItemModel:
    return gui.StandardItemModel.from_dict(
        dict(a=["x", "y", "x"], b=["x", None, "y"], c=["y", "x", None])
    )


def highlighted(proxy) -> list[tuple[int, int]]:
    return [
        (row, col)
        for row in range(proxy.rowCount())
        for col in range(proxy.columnCount())
        if proxy.index(row, col).data(constants.BACKGROUND_ROLE) is not None
    ]


def test_highlight_invalid_index_clears_highlighting():
    source = make_highlight_source()
    proxy = itemmodels.SliceHighlightCurrentProxyModel(mode="all")
    proxy.setSourceModel(source)
    proxy.highlight_index(proxy.index(0, 0))
    assert highlighted(proxy) == [(0, 0), (0, 1), (1, 2), (2, 0)]
    proxy.highlight_index(core.ModelIndex())
    # used to highlight all cells without data (value None)
    assert highlighted(proxy) == []


def test_highlight_maps_indexes_of_proxies_on_top_and_of_the_source():
    source = make_highlight_source()
    proxy = itemmodels.SliceHighlightCurrentProxyModel(mode="column")
    proxy.setSourceModel(source)
    top = core.SortFilterProxyModel()
    top.setSourceModel(proxy)
    top.sort(0, constants.DESCENDING)  # rows: y, x, x
    proxy.highlight_index(top.index(0, 1))  # source row 1, column b: None
    assert proxy.get_highlight_row() == 1
    assert proxy.get_highlight_column() == 1
    assert highlighted(proxy) == [(1, 1)]
    proxy.highlight_index(source.index(2, 0))
    assert highlighted(proxy) == [(0, 0), (2, 0)]


def test_highlight_changes_emit_background_data_changed_not_layout_changes():
    source = make_highlight_source()
    proxy = itemmodels.SliceHighlightCurrentProxyModel(indexer=(slice(None), 1))
    proxy.setSourceModel(source)
    calls = record_data_changed(proxy)
    layouts = []
    proxy.layoutChanged.connect(lambda *args: layouts.append(True))
    expected = (None, 0, 1, 2, 1, role_ints(constants.BACKGROUND_ROLE))
    proxy.highlight_index(proxy.index(0, 1))
    assert highlighted(proxy) == [(0, 1)]
    proxy.set_highlight_color("blue")
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE).name() == "#0000ff"
    proxy.set_highlight_mode("all")
    proxy.set_highlight_role(constants.EDIT_ROLE)
    proxy.set_highlight_column(0)
    proxy.set_highlight_row(0)
    proxy.set_current_value("y")
    assert highlighted(proxy) == [(2, 1)]
    assert calls == [expected] * 7
    assert layouts == []
    calls.clear()
    proxy.set_column_slice(2)
    assert calls == [(None, 0, 1, 2, 2, role_ints(constants.BACKGROUND_ROLE))]
    assert highlighted(proxy) == [(0, 2)]


def test_highlight_current_via_proxifier_follows_the_view(qtbot):
    from prettyqt import widgets

    view = widgets.TableView()
    qtbot.addWidget(view)
    source = make_highlight_source()
    view.set_model(source)
    proxy = view.proxifier[:, ::2].highlight_current(mode="column")
    view.setCurrentIndex(view.model().index(0, 0))
    assert highlighted(proxy) == [(0, 0), (2, 0)]
    view.setCurrentIndex(view.model().index(1, 1))  # column b is not in the slice
    assert highlighted(proxy) == []


# SliceToMarkdownProxyModel


def test_markdown_escapes_backslash_and_html():
    source = gui.StandardItemModel()
    source.appendRow([gui.StandardItem("a\\_b <i>&amp;"), gui.StandardItem("1.5")])
    source.setHorizontalHeaderLabels(["h<0>", "h1"])
    proxy = itemmodels.SliceToMarkdownProxyModel(indexer=0)
    proxy.setSourceModel(source)
    assert proxy.index(0, 0).data() == "a\\\\\\_b \\<i\\>\\&amp;"
    # outside the slice and headers pass through
    assert proxy.index(0, 1).data() == "1.5"
    assert proxy.headerData(0, constants.HORIZONTAL) == "h<0>"


def test_markdown_uses_foreground_brushes_and_ignores_non_font_values():
    source = gui.StandardItemModel()
    styled = gui.StandardItem("x")
    styled.setForeground(gui.QColor("red"))  # stored as a QBrush
    font = gui.QFont()
    font.setItalic(True)
    styled.setFont(font)
    odd = gui.StandardItem("y")
    odd.setData("not a font", constants.FONT_ROLE)
    odd.setData("not a color", constants.FOREGROUND_ROLE)
    source.appendRow([styled, odd])
    proxy = itemmodels.SliceToMarkdownProxyModel()
    proxy.setSourceModel(source)
    assert proxy.index(0, 0).data() == '*<span style="color:#ff0000">x</span>*'
    assert proxy.index(0, 1).data() == "y"


def test_highlight_row_and_column_properties_without_highlight():
    proxy = itemmodels.SliceHighlightCurrentProxyModel()
    # used to raise TypeError on PyQt6 (None for an int property)
    assert proxy.property("highlight_column") == -1
    assert proxy.property("highlight_row") == -1
    assert proxy.get_highlight_column() is None
    proxy.setProperty("highlight_column", 2)
    assert proxy.property("highlight_column") == 2  # noqa: PLR2004
