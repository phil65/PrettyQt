"""Regression tests for constructor kwargs (#260) and enum string maps (#273)."""

import pytest

from prettyqt import (
    charts,
    constants,
    core,
    custom_widgets,
    gui,
    itemmodels,
    multimedia,
    multimediawidgets,
    pdfwidgets,
    quick,
    spatialaudio,
    svg,
    widgets,
)


def test_spinbox_constructor_preserves_read_only_and_alignment(qtbot):
    spin = widgets.SpinBox(read_only=True, alignment="center", value=5)
    qtbot.addWidget(spin)
    spin.show()
    assert spin.isReadOnly()
    assert spin.lineEdit().isReadOnly()
    assert spin.lineEdit().alignment() == spin.alignment()
    spin.selectAll()
    qtbot.keyClicks(spin, "7")
    qtbot.keyClick(spin, core.Qt.Key.Key_Return)
    assert spin.value() == 5  # noqa: PLR2004

    dspin = widgets.DoubleSpinBox(read_only=True, alignment="right", value=2.5)
    qtbot.addWidget(dspin)
    assert dspin.lineEdit().isReadOnly()
    assert dspin.lineEdit().alignment() == dspin.alignment()


def test_constructor_kwargs_not_overwritten_by_inner_objects_or_defaults(qtbot):
    tabs = widgets.TabWidget(
        tabs_closable=True,
        movable=True,
        document_mode=True,
        tab_bar_auto_hide=True,
        elide_mode="left",
        icon_size=core.QSize(32, 32),
        uses_scroll_buttons=False,
    )
    qtbot.addWidget(tabs)
    assert tabs.tabsClosable() is True
    assert tabs.isMovable() is True
    assert tabs.documentMode() is True
    assert tabs.tabBarAutoHide() is True
    assert tabs.elideMode() == core.Qt.TextElideMode.ElideLeft
    assert tabs.iconSize() == core.QSize(32, 32)
    assert tabs.usesScrollButtons() is False

    edit = widgets.PlainTextEdit(
        plain_text="hello",
        undo_redo_enabled=False,
        maximum_block_count=9,
        document_title="doc",
        tab_stop_distance=32.0,
        cursor_width=4,
    )
    qtbot.addWidget(edit)
    assert edit.toPlainText() == "hello"
    assert edit.isUndoRedoEnabled() is False
    assert edit.maximumBlockCount() == 9  # noqa: PLR2004
    assert edit.documentTitle() == "doc"
    assert edit.tabStopDistance() == 32.0  # noqa: PLR2004
    assert edit.cursorWidth() == 4  # noqa: PLR2004

    tree = widgets.TreeView(header_hidden=True)
    qtbot.addWidget(tree)
    assert tree.isHeaderHidden() is True

    date_edit = widgets.DateEdit(calendar_popup=False)
    qtbot.addWidget(date_edit)
    assert date_edit.calendarPopup() is False

    dlg = widgets.FileDialog(accept_mode="save")
    qtbot.addWidget(dlg)
    assert dlg.get_accept_mode() == "save"

    layout = widgets.FormLayout(size_constraint="fixed", vertical_spacing=2)
    assert layout.get_size_constraint() == "fixed"
    assert layout.verticalSpacing() == 2  # noqa: PLR2004

    layout2 = widgets.FormLayout(spacing=3)
    assert layout2.verticalSpacing() == 3  # noqa: PLR2004

    splitter = widgets.Splitter("horizontal", handle_width=3)
    qtbot.addWidget(splitter)
    assert splitter.handleWidth() == 3  # noqa: PLR2004

    toolbar = widgets.ToolBar(icon_size=core.QSize(16, 16))
    qtbot.addWidget(toolbar)
    assert toolbar.iconSize() == core.QSize(16, 16)

    tabbar = widgets.TabBar(
        accept_drops=False,
        elide_mode="left",
        selection_behavior_on_remove="right_tab",
    )
    qtbot.addWidget(tabbar)
    assert tabbar.acceptDrops() is False
    assert tabbar.elideMode() == core.Qt.TextElideMode.ElideLeft
    assert (
        tabbar.selectionBehaviorOnRemove()
        == widgets.QTabBar.SelectionBehavior.SelectRightTab
    )

    browser = widgets.TextBrowser(open_external_links=False)
    qtbot.addWidget(browser)
    assert browser.openExternalLinks() is False

    kse = widgets.KeySequenceEdit(clear_button_enabled=False)
    qtbot.addWidget(kse)
    assert kse.isClearButtonEnabled() is False

    chart = charts.Chart(theme="High Contrast")
    assert chart.get_theme() == "High Contrast"

    chart_view = charts.ChartView(render_hints=gui.QPainter.RenderHint.TextAntialiasing)
    qtbot.addWidget(chart_view)
    assert chart_view.renderHints() == gui.QPainter.RenderHint.TextAntialiasing

    log_table = custom_widgets.LogRecordTableView(word_wrap=False)
    qtbot.addWidget(log_table)
    assert log_table.wordWrap() is False

    file_tree = custom_widgets.FileTree(drag_enabled=False)
    qtbot.addWidget(file_tree)
    assert file_tree.dragEnabled() is False

    proxy = itemmodels.FuzzyFilterProxyModel(search_term="abc")
    assert proxy._search_term == "abc"


@pytest.mark.parametrize(
    ("cls", "kwargs"),
    [
        (
            widgets.ProgressBar,
            {
                "orientation": "vertical",
                "alignment": "center",
                "text_direction": "bottom_to_top",
            },
        ),
        (widgets.Slider, {"tick_position": "both_sides"}),
        (custom_widgets.SpanSlider, {"tick_position": "both_sides"}),
        (widgets.GroupBox, {"alignment": "center"}),
        (widgets.MessageBox, {"text_format": "rich"}),
        (widgets.SpinBox, {"step_type": "adaptive"}),
        (widgets.DoubleSpinBox, {"step_type": "adaptive"}),
        (widgets.TabWidget, {"tab_position": "south", "tab_shape": "triangular"}),
        (widgets.TabBar, {"elide_mode": "left"}),
        (widgets.MdiArea, {"view_mode": "tabbed", "tab_position": "south"}),
        (widgets.Wizard, {"wizard_style": "modern", "title_format": "rich"}),
        (pdfwidgets.PdfView, {"page_mode": "multi", "zoom_mode": "fit_to_width"}),
        (charts.Chart, {"theme": "Dark", "focus_policy": "strong"}),
        (widgets.GraphicsWidget, {"focus_policy": "strong"}),
        (widgets.GraphicsProxyWidget, {"focus_policy": "strong"}),
        (charts.BarSeries, {"labels_position": "inside_base"}),
        (charts.PieSlice, {"label_position": "inside_horizontal"}),
        (charts.CategoryAxis, {"labels_position": "on_value"}),
        (charts.ValueAxis, {"tick_type": "fixed"}),
        (core.SortFilterProxyModel, {"filter_case_sensitivity": "case_insensitive"}),
        (multimedia.MediaRecorder, {"quality": "high", "encoding_mode": "two_pass"}),
        (
            multimedia.Camera,
            {
                "exposure_mode": "night",
                "flash_mode": "auto",
                "torch_mode": "auto",
                "white_balance_mode": "cloudy",
            },
        ),
        (quick.QuickItem, {"transform_origin": "top_left"}),
        (quick.QuickPaintedItem, {"render_target": "image"}),
        (svg.SvgRenderer, {"aspect_ratio_mode": "keep"}),
        (multimediawidgets.GraphicsVideoItem, {"aspect_ratio_mode": "keep"}),
        (widgets.Gesture, {"gesture_cancel_policy": "all_in_context"}),
        (core.ThreadPool, {"thread_priority": "low"}),
        (
            custom_widgets.CollapsibleFrame,
            {"frame_shape": "box", "frame_shadow": "raised"},
        ),
        (custom_widgets.AstViewer, {"orientation": "vertical"}),
    ],
)
def test_enum_string_kwargs_in_constructors(qapp, cls, kwargs):
    obj = cls(**kwargs)
    assert obj is not None


def test_audioengine_enum_map(qapp):
    from prettyqt.qt import PYSIDE6

    engine = spatialaudio.AudioEngine()
    assert "outputMode" in engine._get_map()
    if not PYSIDE6:
        # PySide6 QAudioEngine.__init__ does not support Qt property kwargs
        engine2 = spatialaudio.AudioEngine(output_mode="stereo")
        assert engine2.get_output_mode() == "stereo"


@pytest.mark.parametrize("cls", [widgets.PlainTextEdit, custom_widgets.CodeEditor])
def test_plaintextedit_undo(qtbot, cls):
    widget = cls()
    qtbot.addWidget(widget)
    widget.insertPlainText("abc")
    widget.undo()
    assert widget.toPlainText() == ""
    without = cls(undo_redo_enabled=False)
    qtbot.addWidget(without)
    without.insertPlainText("abc")
    without.undo()
    assert without.toPlainText() == "abc"


def test_tabwidget_elides_like_its_tab_bar(qtbot):
    widget = widgets.TabWidget()
    qtbot.addWidget(widget)
    assert widget.elideMode() == constants.TextElideMode.ElideRight
    left = widgets.TabWidget(elide_mode="left")
    qtbot.addWidget(left)
    assert left.elideMode() == constants.TextElideMode.ElideLeft


@pytest.mark.parametrize(
    ("kwargs", "drag", "drop"),
    [
        ({}, True, True),
        ({"drag_enabled": True}, True, True),
        ({"drag_enabled": False}, False, True),
        ({"acceptDrops": False}, True, False),
        ({"drag_drop_mode": "drag"}, True, False),
    ],
)
def test_filetree_drag_and_drop(qtbot, kwargs, drag, drop):
    widget = custom_widgets.FileTree(**kwargs)
    qtbot.addWidget(widget)
    assert (widget.dragEnabled(), widget.acceptDrops()) == (drag, drop)
    assert widget.defaultDropAction() == constants.DropAction.MoveAction
