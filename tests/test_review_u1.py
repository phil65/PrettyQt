"""Owner decisions of review batch U1 (item models, proxies, ObjectMixin)."""

from prettyqt import constants, gui, itemmodels, widgets


# SliceDisplayTextProxyModel: int default format


def test_display_text_int_default_format_is_plain_int():
    source = gui.StandardItemModel.from_dict(dict(a=[1.5, 2.5], b=[1, 2]))
    proxy = itemmodels.SliceDisplayTextProxyModel()
    proxy.setSourceModel(source)
    assert proxy.get_int_format() == "{:d}"
    assert proxy.index(0, 1).data() == "1"
    assert proxy.index(0, 0).data() == "1.5000"


def test_proxifier_set_format_int_default(qtbot):
    table = widgets.TableView()
    qtbot.add_widget(table)
    table.set_model(gui.StandardItemModel.from_dict(dict(a=[1.5], b=[3])))
    proxy = table.proxifier[:, :].set_format()
    assert proxy.get_int_format() == "{:d}"
    assert proxy.get_float_format() == "{:.4f}"
    assert table.model().index(0, 1).data() == "3"


# SliceToMarkdownProxyModel: pass roles it does not fold into the text


def test_markdown_passes_unfolded_roles_through():
    source = gui.StandardItemModel()
    item = gui.StandardItem("x")
    item.setToolTip("tip")
    item.setData("edit", constants.EDIT_ROLE)  # StandardItem: same as display
    item.setData("user", constants.USER_ROLE + 1)
    item.setData(5, constants.SORT_ROLE)
    item.setCheckState(constants.CheckState.Checked)
    item.setForeground(gui.QColor("red"))
    item.setBackground(gui.QColor("blue"))
    item.setFont(gui.QFont())
    source.appendRow([item])
    proxy = itemmodels.SliceToMarkdownProxyModel()
    proxy.setSourceModel(source)
    index = proxy.index(0, 0)
    assert index.data(constants.TOOLTIP_ROLE) == "tip"
    assert index.data(constants.EDIT_ROLE) == "edit"
    assert index.data(constants.USER_ROLE + 1) == "user"
    assert index.data(constants.SORT_ROLE) == 5  # noqa: PLR2004
    # folded into the markdown text
    for role in (
        constants.FONT_ROLE,
        constants.FOREGROUND_ROLE,
        constants.BACKGROUND_ROLE,
        constants.CHECKSTATE_ROLE,
    ):
        assert index.data(role) is None
    assert index.data() == '☑ <span style="color:#ff0000">edit</span>'
