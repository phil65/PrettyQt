"""Tests for `prettyqt` package."""

import pytest

from prettyqt import qt
from prettyqt.custom_widgets import regexeditor


@pytest.mark.skipif(qt.API == "pyside6", reason="Leads to Segfault later on in tests")
def test_regexeditor(qtbot):
    teststring = "aa356aa356aa356aa356aa356aa356aa356aa3a356aa356"
    widget = regexeditor.RegexEditorWidget(regex="aa[0-9]", teststring=teststring)
    widget.show()
    widget.close()


@pytest.mark.skipif(qt.API == "pyside6", reason="Leads to Segfault later on in tests")
def test_regexeditor_invalid_pattern(qtbot):
    widget = regexeditor.RegexEditorWidget(regex="aa[", teststring="aa1")
    assert widget.prog is None
    assert widget.label_num_matches.text() == "0 matches"
    widget.close()


def test_regexeditor_invalid_substitution(qtbot):
    """Typing a trailing backslash or unknown group in substitution must not raise."""
    widget = regexeditor.RegexEditorWidget(regex="(a)", teststring="abc")
    qtbot.addWidget(widget)
    for bad in ("\\", "\\2", r"\g<missing>"):
        widget.lineedit_sub.setText(bad)
        assert widget.textedit_sub.text() != ""
    widget.lineedit_sub.setText(r"\1")
    assert widget.textedit_sub.text() == "abc"


def test_iconbrowser_collection_filter(qtbot):
    """Selecting a collection in IconBrowser must filter the icon list."""
    from prettyqt.custom_widgets.iconbrowser import IconBrowser

    browser = IconBrowser()
    qtbot.addWidget(browser)
    all_count = browser._listview.model().rowCount()
    assert all_count > 0
    browser._combobox.setCurrentText("ei")
    ei_count = browser._listview.model().rowCount()
    assert 0 < ei_count < all_count
    for row in range(min(ei_count, 20)):
        assert browser._listview.model().index(row, 0).data().startswith("ei.")
    browser._combobox.setCurrentText("All")
    assert browser._listview.model().rowCount() == all_count
