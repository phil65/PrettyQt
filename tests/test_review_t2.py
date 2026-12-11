"""Review of the reshaping proxies (batch T2).

BinsProxyModel, RankProxyModel, ColumnJoinerProxyModel, UnmeltProxyModel and
FlatProxyMixin (the reset of the reshaping proxies on source changes).
"""

import math

import pytest

from prettyqt import constants, gui
from prettyqt.itemmodels.proxies.binsproxymodel import BinsProxyModel


def make_numbers(values) -> gui.StandardItemModel:
    """Column 0: names, column 1: given values (as edit role)."""
    model = gui.StandardItemModel()
    for i, value in enumerate(values):
        item = gui.StandardItem()
        item.setData(value, constants.EDIT_ROLE)
        model.appendRow([gui.StandardItem(f"n{i}"), item])
    return model


def column(model, col: int = 0) -> list:
    return [model.index(row, col).data() for row in range(model.rowCount())]


# 1. BinsProxyModel: bin edges get validated

BAD_BINS = [
    pytest.param([], id="empty"),
    pytest.param([5], id="one-edge"),
    pytest.param([0, 20, 10], id="unsorted"),
    pytest.param([0, 10, 10, 20], id="duplicate"),
    pytest.param([0, math.nan], id="nan"),
    pytest.param([0, "abc"], id="no-number"),
]


@pytest.mark.parametrize("bins", BAD_BINS)
def test_bins_constructor_rejects_bad_edges(bins):
    with pytest.raises(ValueError, match="edges"):
        BinsProxyModel(1, bins)


@pytest.mark.parametrize("bins", BAD_BINS)
def test_bins_setter_rejects_bad_edges(bins):
    source = make_numbers([5, 15])
    proxy = BinsProxyModel(1, [0, 10, 20], source_model=source)
    with pytest.raises(ValueError, match="edges"):
        proxy.set_bins(bins)
    # the old edges stay, data() keeps working
    assert proxy.get_bins() == [0, 10, 20]
    assert column(proxy, 1) == ["(0, 10]", "(10, 20]"]


def test_bins_labels_checked_after_edges():
    proxy = BinsProxyModel(1, [0, 10, 20], labels=["low", "high"])
    with pytest.raises(ValueError, match="labels"):
        proxy.set_bins([0, 10])
    proxy.set_labels(None)
    proxy.set_bins([0, 10])
    assert proxy.get_bins() == [0, 10]
