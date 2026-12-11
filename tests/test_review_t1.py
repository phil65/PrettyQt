"""Review T1: fuzzy highlight escaping, highlight proxy, slice proxies, filters, undo."""

from prettyqt import gui, itemmodels
from prettyqt.utils import fuzzy


# fuzzy.color_text


def test_color_text_escapes_the_cell_text():
    result = fuzzy.color_text("a", "<b>&a", "red")
    assert result == "&lt;b&gt;&amp;<b><font color='red'>a</font></b>"


def test_color_text_without_match_still_escapes():
    assert fuzzy.color_text("z", "x<y", "red") == "x&lt;y"


def test_fuzzy_proxy_display_is_escaped_html():
    source = gui.StandardItemModel()
    source.appendRow([gui.StandardItem("a<b")])
    proxy = itemmodels.FuzzyFilterProxyModel()
    proxy.setSourceModel(source)
    proxy.set_search_term("b")
    assert proxy.index(0, 0).data() == "a&lt;<b><font color='#0000ff'>b</font></b>"
