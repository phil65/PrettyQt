"""Tests for `datacook` package."""

import gc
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


@pytest.fixture(scope="session", autouse=True)
def _freeze_startup_objects():
    """Keep the objects of the imports out of the per-test collections (fast)."""
    gc.collect()
    gc.freeze()


@pytest.fixture(autouse=True)
def _collect_garbage(_freeze_startup_objects):
    """Free the previous tests' garbage before a test, not at random inside it.

    With PyQt6, a cyclic-GC run in the middle of a later test (freeing widgets and
    models of earlier tests) crashed the suite in a view's paint
    (`QAbstractItemModel::multiData` on a freed model) depending on allocation
    patterns. Collecting up front makes the runs deterministic.
    """
    gc.collect()


@pytest.fixture
def df():
    return pd.DataFrame(dict(a=["a", "b", "c"], b=["d", "e", "f"]))
