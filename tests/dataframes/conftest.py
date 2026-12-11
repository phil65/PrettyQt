"""Tests for `datacook` package."""

import os


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from prettyqt import widgets
import pytest


@pytest.fixture(scope="session")
def qapp_cls():
    return widgets.Application


@pytest.fixture(autouse=True)
def _qapp(qapp):
    """Create the QApplication for every test, also those without `qtbot`.

    Models load icon fonts (QFontDatabase), which crashes without an application:
    `tests/test_pandasmodels.py` run on its own segfaulted in the first model test.
    """


@pytest.fixture
def qtbot(qtbot):
    """pytest-qt's qtbot, keeping the widgets given to addWidget until it closed them.

    pytest-qt holds them weakly. A widget only the test function referenced was
    garbage when the function returned, before pytest-qt painted it (processEvents)
    and closed it. prettyqt widgets were reference cycles (prettyqt PR #215), so
    the cyclic GC deleted them at a random point, also in the middle of their own
    paint (a model's data() allocating): PyQt6 segfaulted in
    `QAbstractItemModel::multiData`.
    """
    kept = []
    add_widget = qtbot.addWidget

    def keep_widget(widget, **kwargs):
        kept.append(widget)
        add_widget(widget, **kwargs)

    qtbot.addWidget = qtbot.add_widget = keep_widget
    yield qtbot
    kept.clear()


@pytest.fixture
def df():
    return pd.DataFrame(dict(a=["a", "b", "c"], b=["d", "e", "f"]))
