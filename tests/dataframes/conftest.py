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
def df():
    return pd.DataFrame(dict(a=["a", "b", "c"], b=["d", "e", "f"]))
