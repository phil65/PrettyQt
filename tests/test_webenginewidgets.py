"""Tests for `prettyqt` package."""

from prettyqt import webenginewidgets


def test_webengineview(qapp):
    widget = webenginewidgets.WebEngineView()
    widget.set_zoom(1.5)
    widget.set_url("http://www.google.de")
    widget.load_url("http://www.google.de")
    widget.find_text("test", backward=True, case_sensitive=True, callback=None)
    widget.last_context_menu_request()


def test_webengineview_preserves_page_profile_and_kwargs(qapp):
    """WebEngineView must keep a passed page/profile and constructor kwargs."""
    from prettyqt import core, webenginecore

    page = webenginecore.WebEnginePage()
    view_with_page = webenginewidgets.WebEngineView(page)
    assert view_with_page.page() == page

    profile = webenginecore.WebEngineProfile()
    profile.setHttpUserAgent("CustomAgent/1.0")
    view_with_profile = webenginewidgets.WebEngineView(profile)
    assert view_with_profile.page().profile() == profile
    assert isinstance(view_with_profile.page(), webenginecore.WebEnginePage)
    del view_with_profile

    view_with_kwargs = webenginewidgets.WebEngineView(
        url=core.QUrl("about:blank"), zoom_factor=2.0
    )
    assert view_with_kwargs.zoomFactor() == 2.0  # noqa: PLR2004
    assert view_with_kwargs.url().toString() == "about:blank"
