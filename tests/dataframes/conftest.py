"""Fixtures for `prettyqt.dataframes` (the `dataframes` extra).

The binding, `qapp_cls` and the widget-keeping `qtbot` come from `tests/conftest.py`.
"""

import importlib.util

import pytest


if (
    importlib.util.find_spec("pandas") is None
    or importlib.util.find_spec("pyarrow") is None
):
    collect_ignore_glob = ["test_*.py"]  # extra not installed


@pytest.fixture(autouse=True)
def _qapp(qapp):
    """Create the QApplication for every test, also those without `qtbot`.

    Models load icon fonts (QFontDatabase), which crashes without an application:
    `test_pandasmodels.py` run on its own segfaulted in the first model test.
    """


@pytest.fixture
def df():
    import pandas as pd

    return pd.DataFrame(dict(a=["a", "b", "c"], b=["d", "e", "f"]))
