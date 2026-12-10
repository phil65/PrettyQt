"""Review of the slice proxies that change appearance or behaviour for a slice.

SliceAppearanceProxyModel, SliceChangeFlagsProxyModel, SliceChangeIconSizeProxyModel,
SliceCheckableProxyModel / SliceCheckableTreeProxyModel,
SliceColorCategoriesProxyModel and SliceColorValuesProxyModel.
"""

from typing import Any

from prettyqt import constants, core, gui, itemmodels


def make_table(rows: int = 4) -> gui.StandardItemModel:
    """Two columns: a name, and a right aligned blue number in the edit role."""
    model = gui.StandardItemModel()
    for i in range(rows):
        value = gui.StandardItem()
        value.setData(i * 10, constants.EDIT_ROLE)
        value.setData(constants.ALIGN_RIGHT, constants.ALIGNMENT_ROLE)
        value.setData(gui.QColor("blue"), constants.FOREGROUND_ROLE)
        model.appendRow([gui.StandardItem(f"name{i}"), value])
    model.setHorizontalHeaderLabels(["Name", "Value"])
    return model


class Recorder:
    """Record a model's change signals as plain values (no indexes kept)."""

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
            [int(getattr(r, "value", r)) for r in roles or ()],
        ))

    def _on_reset(self):
        self.resets += 1

    def _on_layout(self, *_):
        self.layouts += 1


def role_value(role) -> int:
    return int(getattr(role, "value", role))


# SliceAppearanceProxyModel


def test_appearance_only_overrides_the_options_it_was_given():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(background="red", indexer=1)
    proxy.setSourceModel(source)
    index = proxy.index(0, 1)
    assert index.data(constants.BACKGROUND_ROLE) == gui.QColor("red")
    # foreground, alignment and font were not given: the source's values show
    assert index.data(constants.FOREGROUND_ROLE) == gui.QColor("blue")
    assert index.data(constants.ALIGNMENT_ROLE) == constants.ALIGN_RIGHT
    assert index.data(constants.FONT_ROLE) is None
    # outside the slice and in the header nothing changes
    assert proxy.index(0, 0).data(constants.BACKGROUND_ROLE) is None
    assert proxy.headerData(1, constants.HORIZONTAL, constants.BACKGROUND_ROLE) is None
    assert proxy.headerData(1, constants.HORIZONTAL) == "Value"


def test_appearance_override_false_only_fills_missing_values():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(
        foreground="red", background="green", alignment="center", override=False
    )
    proxy.setSourceModel(source)
    assert proxy.index(0, 1).data(constants.FOREGROUND_ROLE) == gui.QColor("blue")
    assert proxy.index(0, 1).data(constants.ALIGNMENT_ROLE) == constants.ALIGN_RIGHT
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE) == gui.QColor("green")
    assert proxy.index(0, 0).data(constants.FOREGROUND_ROLE) == gui.QColor("red")
    assert proxy.index(0, 0).data(constants.ALIGNMENT_ROLE) == constants.ALIGN_CENTER


def test_appearance_setters_signal_the_slice_with_their_role():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(indexer=(slice(1, 3), 1))
    proxy.setSourceModel(source)
    rec = Recorder(proxy)
    notified = []
    proxy.foreground_changed.connect(notified.append)
    proxy.set_foreground("red")
    assert rec.changed == [((1, 1), (2, 1), [role_value(constants.FOREGROUND_ROLE)])]
    assert notified == [gui.QColor("red")]
    proxy.set_foreground("red")  # unchanged: no signals
    assert len(rec.changed) == 1
    assert len(notified) == 1
    proxy.set_background("green")
    proxy.set_font("Courier")
    proxy.set_alignment("right")
    roles = [roles for *_, roles in rec.changed[1:]]
    assert roles == [
        [role_value(constants.BACKGROUND_ROLE)],
        [role_value(constants.FONT_ROLE)],
        [role_value(constants.ALIGNMENT_ROLE)],
    ]
    assert rec.resets == 0
    assert rec.layouts == 0
    assert proxy.index(2, 1).data(constants.FONT_ROLE).family() == "Courier"
    assert proxy.index(3, 1).data(constants.FONT_ROLE) is None
    # unsetting gives the source's value back
    proxy.set_foreground(None)
    assert proxy.index(1, 1).data(constants.FOREGROUND_ROLE) == gui.QColor("blue")


def test_appearance_properties_have_notifiers():
    proxy = itemmodels.SliceAppearanceProxyModel()
    meta = proxy.metaObject()
    for name in (
        "font_value",
        "foreground_value",
        "background_value",
        "alignment_value",
    ):
        prop = meta.property(meta.indexOfProperty(name))
        assert prop.hasNotifySignal(), name


def test_appearance_negative_slice_follows_inserted_columns():
    source = make_table()
    proxy = itemmodels.SliceAppearanceProxyModel(background="red", indexer=-1)
    proxy.setSourceModel(source)
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE) == gui.QColor("red")
    source.appendColumn([gui.StandardItem("x") for _ in range(4)])
    assert proxy.index(0, 1).data(constants.BACKGROUND_ROLE) is None
    assert proxy.index(0, 2).data(constants.BACKGROUND_ROLE) == gui.QColor("red")


# SliceChangeFlagsProxyModel


def test_change_flags_only_inside_the_slice():
    source = make_table()
    proxy = itemmodels.SliceChangeFlagsProxyModel(
        indexer=(slice(None, None, 2), 1),
        flags_to_remove=constants.IS_EDITABLE | constants.IS_ENABLED,
        flags_to_add=constants.IS_CHECKABLE,
    )
    proxy.setSourceModel(source)
    for row in range(4):
        for col in range(2):
            flags = proxy.flags(proxy.index(row, col))
            inside = col == 1 and row % 2 == 0
            assert bool(flags & constants.IS_EDITABLE) is not inside
            assert bool(flags & constants.IS_ENABLED) is not inside
            assert bool(flags & constants.IS_CHECKABLE) is inside
            assert flags & constants.IS_SELECTABLE


def test_change_flags_setters_signal_the_slice_without_a_layout_change():
    source = make_table()
    proxy = itemmodels.SliceChangeFlagsProxyModel(indexer=(slice(1, None), 1))
    proxy.setSourceModel(source)
    rec = Recorder(proxy)
    added, removed = [], []
    proxy.flags_to_add_changed.connect(added.append)
    proxy.flags_to_remove_changed.connect(removed.append)
    proxy.set_flags_to_remove(constants.IS_EDITABLE)
    proxy.set_flags_to_remove(constants.IS_EDITABLE)  # unchanged: no signals
    proxy.set_flags_to_add(constants.IS_CHECKABLE)
    assert rec.changed == [((1, 1), (3, 1), []), ((1, 1), (3, 1), [])]
    assert rec.layouts == 0
    assert rec.resets == 0
    assert removed == [constants.IS_EDITABLE]
    assert added == [constants.IS_CHECKABLE]
    meta = proxy.metaObject()
    for name in ("flags_to_add", "flags_to_remove"):
        assert meta.property(meta.indexOfProperty(name)).hasNotifySignal(), name
