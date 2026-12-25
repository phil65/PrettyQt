"""Tests for `prettyqt` package."""

from prettyqt import pdfwidgets


def test_pdfview(qapp):
    widget = pdfwidgets.PdfView()
    assert widget.get_page_mode() == "single"
    assert widget.get_zoom_mode() == "custom"


def test_pdfview_and_searchmodel_release_old_documents(qapp, tmp_path):
    """PdfView.set_file() and PdfSearchModel.set_document() must release old docs."""
    from prettyqt import core, gui, pdf

    pdf_file = tmp_path / "sample.pdf"
    writer = gui.QPdfWriter(str(pdf_file))
    painter = gui.QPainter(writer)
    painter.drawText(99, 99, "hello")
    painter.end()

    view = pdfwidgets.PdfView()
    for _ in range(5):
        view.set_file(pdf_file)
    qapp.sendPostedEvents(None, core.QEvent.Type.DeferredDelete.value)
    qapp.processEvents()
    assert len(view.findChildren(pdf.QPdfDocument)) == 1

    model = pdf.PdfSearchModel()
    for _ in range(5):
        model.set_document(pdf_file)
    qapp.sendPostedEvents(None, core.QEvent.Type.DeferredDelete.value)
    qapp.processEvents()
    assert len(model.findChildren(pdf.QPdfDocument)) == 1
    assert len(model) == 0
    assert "PdfSearchModel" in repr(model)
