"""Tests for `prettyqt` package."""

import enum
import gc

import pytest

from prettyqt import constants, core, gui, itemdelegates, widgets
from prettyqt.qt import QtCore


def test_buttondelegate(qtbot):
    table = widgets.TableView()
    widget = itemdelegates.ButtonDelegate(parent=table)
    widget.setEditorData(widgets.Widget(), None)
    widget.createEditor(None, None, QtCore.QModelIndex())
    # widget.currentIndexChanged()


def test_radiodelegate(qtbot, tablewidget):
    delegate = itemdelegates.RadioDelegate(tablewidget, ["a", "b"])
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.openPersistentEditor(tablewidget[0, 0])
    tablewidget.hide()


def test_icondelegate(qtbot, tablewidget):
    delegate = itemdelegates.IconDelegate()
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.hide()


def test_nofocusdelegate(qtbot, tablewidget):
    delegate = itemdelegates.NoFocusDelegate()
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.hide()


def test_stardelegate(qtbot, tablewidget):
    delegate = itemdelegates.StarDelegate()
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.hide()


def test_progressbardelegate(qtbot, tablewidget):
    delegate = itemdelegates.ProgressBarDelegate()
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.hide()


def test_editordelegate(qtbot, tablewidget):
    delegate = itemdelegates.EditorDelegate(parent=tablewidget)
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.hide()


def test_widgetdelegate(qtbot, tablewidget):
    delegate = itemdelegates.WidgetDelegate(parent=tablewidget)
    tablewidget.show()
    tablewidget.setItemDelegateForColumn(0, delegate)
    tablewidget.hide()
    assert delegate._editor_for_index(core.ModelIndex()) is None
    editor = widgets.Widget()
    opt = widgets.StyleOptionViewItem()
    opt.rect = core.QRect(10, 20, 100, 30)
    delegate.updateEditorGeometry(editor, opt, core.ModelIndex())
    assert editor.geometry() == opt.rect


class WidgetModel(core.AbstractTableModel):
    """Lists line edits, or creates one per data() call."""

    def __init__(self, texts: str, create: bool = False):
        super().__init__()
        self.items = [widgets.LineEdit(text) for text in texts]
        self.create = create

    def rowCount(self, parent=None):
        return len(self.items)

    def columnCount(self, parent=None):
        return 1

    def data(self, index, role=constants.DISPLAY_ROLE):
        item = self.items[index.row()]
        if role == constants.USER_ROLE:
            return widgets.LineEdit(item.text()) if self.create else item
        return item.text() if role == constants.DISPLAY_ROLE else None

    def sort(self, column, order=constants.ASCENDING):
        self.layoutAboutToBeChanged.emit()
        self.items.sort(key=lambda w: w.text())
        self.layoutChanged.emit()


def _painted(delegate, model):
    rows = range(model.rowCount())
    return [delegate._editor_for_index(model.index(i, 0)).text() for i in rows]


@pytest.mark.parametrize("create", [False, True])
def test_widgetdelegate_follows_model_changes(qtbot, create):
    model = WidgetModel("CAB", create)
    delegate = itemdelegates.WidgetDelegate()
    parent = widgets.Widget()
    qtbot.addWidget(parent)
    assert _painted(delegate, model) == ["C", "A", "B"]
    model.sort(0)
    assert _painted(delegate, model) == ["A", "B", "C"]
    model.beginRemoveRows(core.ModelIndex(), 0, 0)
    del model.items[0]
    model.endRemoveRows()
    assert _painted(delegate, model) == ["B", "C"]

    index = model.index(0, 0)
    editor = delegate.createEditor(parent, widgets.StyleOptionViewItem(), index)
    assert editor.text() == "B"
    editor.setText("edited")
    delegate.setModelData(editor, model, index)
    assert _painted(delegate, model) == ["edited", "C"]
    if not create:
        assert [w.text() for w in model.items] == ["edited", "C"]


def test_widgetdelegate_with_two_models(qtbot):
    models = [WidgetModel("AB"), WidgetModel("CD")]
    delegate = itemdelegates.WidgetDelegate()
    for _ in range(2):
        assert [_painted(delegate, m) for m in models] == [["A", "B"], ["C", "D"]]


def test_widgetdelegate_with_a_model_created_by_qt(qtbot):
    """`index.model()` is a new Python object each time, but still the same model."""
    table = widgets.TableWidget(3, 1)
    qtbot.addWidget(table)
    items = [widgets.LineEdit(text) for text in "abc"]
    for row, item in enumerate(items):
        table_item = widgets.TableWidgetItem()
        table_item.setData(constants.USER_ROLE, item)
        table.setItem(row, 0, table_item)

    class Delegate(itemdelegates.WidgetDelegate):
        cleared = 0

        def _clear_cache(self):
            self.cleared += 1
            super()._clear_cache()

    delegate = Delegate()
    for _ in range(5):
        indexes = [table.model().index(row, 0) for row in range(3)]
        assert [delegate._editor_for_index(i).text() for i in indexes] == list("abc")
        del indexes
        gc.collect()
    delegate.cleared = 0
    table.item(0, 0).setText("changed")
    assert delegate.cleared == 1


def test_widgetdelegate_forgets_deleted_models(qtbot):
    delegate = itemdelegates.WidgetDelegate()
    for text in "abc":  # they can get the same memory address
        model = WidgetModel(text)
        assert _painted(delegate, model) == [text]
        model.deleteLater()
        core.QCoreApplication.sendPostedEvents(None, core.QEvent.Type.DeferredDelete)
        assert not delegate._editors


def test_icondelegate_paint_types(qtbot):
    model = gui.StandardItemModel(4, 1)
    pm = gui.QPixmap(16, 16)
    pm.fill(gui.QColor("red"))
    img = gui.QImage(16, 16, gui.QImage.Format.Format_ARGB32)
    img.fill(gui.QColor("blue"))
    model.setData(model.index(0, 0), pm, constants.USER_ROLE)
    model.setData(model.index(1, 0), img, constants.USER_ROLE)
    model.setData(model.index(2, 0), gui.QColor("green"), constants.USER_ROLE)
    model.setData(model.index(3, 0), gui.QIcon(pm), constants.USER_ROLE)

    delegate = itemdelegates.IconDelegate()
    canvas = gui.QPixmap(100, 40)
    with gui.Painter(canvas) as painter:
        for row in range(4):
            opt = widgets.StyleOptionViewItem()
            opt.rect = core.QRect(0, 0, 100, 40)
            opt.decorationSize = core.QSize(16, 16)
            delegate.paint(painter, opt, model.index(row, 0))


def test_progressbardelegate_none_and_total(qtbot):
    model = gui.StandardItemModel(2, 1)
    model.setData(model.index(0, 0), None, constants.DISPLAY_ROLE)
    model.setData(model.index(1, 0), 50, constants.DISPLAY_ROLE)
    delegate = itemdelegates.ProgressBarDelegate(total=200)
    canvas = gui.QPixmap(100, 40)
    with gui.Painter(canvas) as painter:
        opt = widgets.StyleOptionViewItem()
        opt.rect = core.QRect(0, 0, 100, 40)
        delegate.paint(painter, opt, model.index(0, 0))
        delegate.paint(painter, opt, model.index(1, 0))


def test_stardelegate_none_and_star_at_position(qtbot):
    model = gui.StandardItemModel(2, 1)
    model.setData(model.index(0, 0), None, constants.DISPLAY_ROLE)
    model.setData(model.index(1, 0), 3, constants.DISPLAY_ROLE)
    delegate = itemdelegates.StarDelegate()
    canvas = gui.QPixmap(120, 40)
    with gui.Painter(canvas) as painter:
        opt = widgets.StyleOptionViewItem()
        opt.rect = core.QRect(0, 0, 120, 40)
        delegate.paint(painter, opt, model.index(0, 0))
        delegate.paint(painter, opt, model.index(1, 0))
    assert delegate.sizeHint(widgets.StyleOptionViewItem(), model.index(0, 0)).isValid()
    editor = itemdelegates.stardelegate.StarEditor()
    delegate.setEditorData(editor, model.index(0, 0))
    assert editor.star_rating.star_count == 0
    pos_star = editor.star_at_position(25.0)
    assert isinstance(pos_star, int)
    assert pos_star == 2  # noqa: PLR2004


def test_renderlinkdelegate_hover_flag(qtbot):
    model = gui.StandardItemModel(1, 1)
    model.setData(model.index(0, 0), "https://example.com", constants.DISPLAY_ROLE)
    delegate = itemdelegates.RenderLinkDelegate()
    canvas = gui.QPixmap(200, 40)
    with gui.Painter(canvas) as painter:
        opt = widgets.StyleOptionViewItem()
        opt.rect = core.QRect(0, 0, 200, 40)
        opt.state = widgets.Style.StateFlag.State_Enabled
        delegate.paint(painter, opt, model.index(0, 0))
        assert not painter.font().underline()
        opt.state |= widgets.Style.StateFlag.State_MouseOver
        delegate.paint(painter, opt, model.index(0, 0))


def test_buttondelegate_cell_entered_and_none_text(qtbot):
    table = widgets.TableView()
    model = gui.StandardItemModel(2, 1)
    model.setData(model.index(0, 0), None, constants.DISPLAY_ROLE)
    model.setData(model.index(0, 0), lambda: None, constants.USER_ROLE)
    model.setData(model.index(1, 0), "Click", constants.DISPLAY_ROLE)
    model.setData(model.index(1, 0), lambda: None, constants.USER_ROLE)
    table.setModel(model)
    delegate = itemdelegates.ButtonDelegate(parent=table)
    table.setItemDelegateForColumn(0, delegate)
    editor = delegate.createEditor(
        table, widgets.StyleOptionViewItem(), model.index(0, 0)
    )
    assert isinstance(editor, widgets.PushButton)
    assert editor.text() == ""
    delegate.cell_entered(model.index(0, 0))
    assert table.isPersistentEditorOpen(model.index(0, 0))
    delegate.cell_entered(model.index(1, 0))
    assert not table.isPersistentEditorOpen(model.index(0, 0))
    assert table.isPersistentEditorOpen(model.index(1, 0))


def test_editordelegate_enum_and_icon_no_widget(qtbot):
    class _Color(enum.Enum):
        RED = 1

    model = gui.StandardItemModel(2, 1)
    pm = gui.QPixmap(16, 16)
    pm.fill(gui.QColor("red"))
    model.setData(model.index(0, 0), gui.QIcon(pm), constants.EDIT_ROLE)
    model.setData(model.index(1, 0), _Color.RED, constants.EDIT_ROLE)
    delegate = itemdelegates.EditorDelegate(role=constants.EDIT_ROLE)
    canvas = gui.QPixmap(100, 40)
    with gui.Painter(canvas) as painter:
        opt = widgets.StyleOptionViewItem()
        opt.rect = core.QRect(0, 0, 100, 40)
        opt.decorationSize = core.QSize(16, 16)
        delegate.paint(painter, opt, model.index(0, 0))
        delegate.paint(painter, opt, model.index(1, 0))


def test_htmlitemdelegate_no_widget(qtbot):
    model = gui.StandardItemModel(1, 1)
    model.setData(model.index(0, 0), "<b>Hello</b>", constants.DISPLAY_ROLE)
    delegate = itemdelegates.HtmlItemDelegate()
    canvas = gui.QPixmap(120, 40)
    with gui.Painter(canvas) as painter:
        opt = widgets.StyleOptionViewItem()
        opt.rect = core.QRect(0, 0, 120, 40)
        delegate.paint(painter, opt, model.index(0, 0))


def test_radiodelegate_edit_role_and_focus_out_none_mask(qtbot, tablewidget):
    delegate = itemdelegates.RadioDelegate(tablewidget, ["a", "b"])
    model = tablewidget.model()
    idx = model.index(0, 0)
    editor = delegate.createEditor(tablewidget, widgets.StyleOptionViewItem(), idx)
    editor.button_group.button(1).setChecked(True)
    delegate.setModelData(editor, model, idx)
    assert model.data(idx, constants.EDIT_ROLE) == "b"

    # FocusOut when offMask is None must not raise
    dummy = widgets.Widget()
    ev = gui.QFocusEvent(core.Event.Type.FocusOut)
    delegate.eventFilter(dummy, ev)


def test_progressbardelegate_text_empty_and_nan(qtbot):
    """ProgressBarDelegate.paint() must not raise on strings, empty, or NaN/inf."""
    values = [50, "50", "", "n/a", float("nan"), float("inf")]
    model = gui.StandardItemModel(len(values), 1)
    for row, val in enumerate(values):
        model.setData(model.index(row, 0), val, constants.DISPLAY_ROLE)
    delegate = itemdelegates.ProgressBarDelegate()
    canvas = gui.QPixmap(100, 40)
    with gui.Painter(canvas) as painter:
        opt = widgets.StyleOptionViewItem()
        opt.rect = core.QRect(0, 0, 100, 40)
        for row in range(len(values)):
            delegate.paint(painter, opt, model.index(row, 0))
