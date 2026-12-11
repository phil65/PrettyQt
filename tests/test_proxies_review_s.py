"""Review of the last proxy batch (S).

AppearanceProxyModel, ChangeHeadersProxyModel, HighlightMouseProxyModel,
LinkedSelectionModel and ProxyMapper.
"""

from typing import Any

from prettyqt import constants, core, gui, itemmodels


def make_table(rows: int = 3, columns: int = 2) -> gui.StandardItemModel:
    model = gui.StandardItemModel()
    for row in range(rows):
        model.appendRow([gui.StandardItem(f"{row}{col}") for col in range(columns)])
    model.setHorizontalHeaderLabels([f"h{col}" for col in range(columns)])
    return model


def role_value(role) -> int:
    return int(getattr(role, "value", role))


class Recorder:
    """Record dataChanged / resets / layout changes as plain values."""

    def __init__(self, model: core.QAbstractItemModel):
        self.changed: list[tuple[tuple[int, int], tuple[int, int], list[int]]] = []
        self.resets = 0
        self.layouts = 0
        model.dataChanged.connect(self._on_changed)
        model.modelReset.connect(self._on_reset)
        model.layoutChanged.connect(self._on_layout)

    def _on_changed(self, tl: core.ModelIndex, br: core.ModelIndex, roles: Any = ()):
        assert tl.isValid()
        assert br.isValid()
        self.changed.append((
            (tl.row(), tl.column()),
            (br.row(), br.column()),
            [role_value(r) for r in roles or ()],
        ))

    def _on_reset(self):
        self.resets += 1

    def _on_layout(self, *_):
        self.layouts += 1


# AppearanceProxyModel


def backgrounds(proxy) -> list:
    return [
        proxy.data(proxy.index(row, 0), constants.BACKGROUND_ROLE)
        for row in range(proxy.rowCount())
    ]


def test_appearance_overrides_follow_their_rows():
    model = make_table()
    proxy = itemmodels.AppearanceProxyModel()
    proxy.setSourceModel(model)
    red = gui.QColor("red")
    assert proxy.setData(proxy.index(1, 0), red, constants.BACKGROUND_ROLE)
    model.insertRow(0, [gui.StandardItem("new"), gui.StandardItem("new")])
    assert backgrounds(proxy) == [None, None, red, None]
    model.removeRows(1, 2)  # removes rows "0" and "1" (the red one)
    assert backgrounds(proxy) == [None, None]
    assert proxy.setData(proxy.index(1, 0), red, constants.BACKGROUND_ROLE)
    model.sort(0, constants.ASCENDING)  # rows "new", "20" -> "20", "new"
    assert backgrounds(proxy) == [red, None]


def test_appearance_set_data_signals_the_role():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table()  # PySide6 deletes an unreferenced source model
    proxy.setSourceModel(model)
    rec = Recorder(proxy)
    proxy.setData(proxy.index(1, 1), gui.QFont("Arial"), constants.FONT_ROLE)
    assert rec.changed == [((1, 1), (1, 1), [role_value(constants.FONT_ROLE)])]


def test_appearance_none_removes_the_override():
    model = make_table()
    model.setData(model.index(0, 0), gui.QColor("blue"), constants.FOREGROUND_ROLE)
    proxy = itemmodels.AppearanceProxyModel()
    proxy.setSourceModel(model)
    index = proxy.index(0, 0)
    proxy.setData(index, gui.QColor("red"), constants.FOREGROUND_ROLE)
    assert proxy.data(index, constants.FOREGROUND_ROLE) == gui.QColor("red")
    assert proxy.setData(index, None, constants.FOREGROUND_ROLE)
    assert proxy.data(index, constants.FOREGROUND_ROLE) == gui.QColor("blue")


def test_appearance_reading_does_not_grow_the_store():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table(rows=20)
    proxy.setSourceModel(model)
    for row in range(20):
        for role in (constants.FONT_ROLE, constants.BACKGROUND_ROLE):
            proxy.data(proxy.index(row, 0), role)
    assert len(proxy._overrides._states) == 0


def test_appearance_invalid_index_is_rejected():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table()
    proxy.setSourceModel(model)
    assert not proxy.setData(core.ModelIndex(), gui.QColor("red"), constants.FONT_ROLE)


def test_appearance_defaults_signal_the_role_and_skip_empty_models():
    proxy = itemmodels.AppearanceProxyModel()
    model = make_table()
    proxy.setSourceModel(model)
    rec = Recorder(proxy)
    proxy.set_background_default("green")
    assert rec.changed == [((0, 0), (2, 1), [role_value(constants.BACKGROUND_ROLE)])]
    empty = itemmodels.AppearanceProxyModel()
    empty_model = gui.StandardItemModel()
    empty.setSourceModel(empty_model)
    rec = Recorder(empty)  # asserts valid indexes
    empty.set_font_default("Arial")
    assert rec.changed == []


def test_appearance_override_wins_over_default():
    proxy = itemmodels.AppearanceProxyModel(alignment_default=constants.ALIGN_RIGHT)
    model = make_table()
    proxy.setSourceModel(model)
    index = proxy.index(0, 0)
    proxy.setData(index, constants.ALIGN_LEFT, constants.ALIGNMENT_ROLE)
    assert proxy.data(index, constants.ALIGNMENT_ROLE) == constants.ALIGN_LEFT
    assert proxy.data(proxy.index(1, 0), constants.ALIGNMENT_ROLE) == (
        constants.ALIGN_RIGHT
    )
