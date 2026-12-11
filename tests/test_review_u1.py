"""Owner decisions of review batch U1 (item models, proxies, ObjectMixin)."""

from prettyqt import gui, itemmodels, widgets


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
