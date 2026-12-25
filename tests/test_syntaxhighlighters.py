"""Tests for `prettyqt` package."""

import re

import pytest

from prettyqt import gui, syntaxhighlighters, widgets


def test_jsonhighlighter():
    doc = gui.QTextDocument()
    highlighter = syntaxhighlighters.JsonHighlighter(doc)
    highlighter.highlightBlock('{"a": "b\\"c"}')


def test_pythonhighlighter():
    doc = gui.QTextDocument()
    highlighter = syntaxhighlighters.PythonHighlighter(doc)
    highlighter.highlightBlock("def test(): pass")


def test_yamlhighlighter():
    doc = gui.QTextDocument()
    highlighter = syntaxhighlighters.YamlHighlighter(doc)
    highlighter.highlightBlock("---\ntest:\n  - hallo")


def test_markdownhighlighter():
    doc = gui.QTextDocument()
    highlighter = syntaxhighlighters.MarkdownHighlighter(doc)
    highlighter.highlightBlock("### Headline")


def test_regexmatchhighlighter():
    doc = gui.QTextDocument()
    highlighter = syntaxhighlighters.RegexMatchHighlighter(doc)
    text = "a123"
    prog = re.compile("[0-9]")
    spans = [m.span() for m in prog.finditer(text)]
    highlighter.set_spans(spans)
    highlighter.highlightBlock(text)


def test_regexmatchhighlighter_multiline():
    doc = gui.QTextDocument("abc\ndef\nghi")
    highlighter = syntaxhighlighters.RegexMatchHighlighter(doc)
    # Span covering "bc\ndef\ngh" -> positions 1..10
    highlighter.set_spans([(1, 10)])
    block1 = doc.findBlockByNumber(1)
    block2 = doc.findBlockByNumber(2)
    assert block1.layout().formats()
    end_formats = block2.layout().formats()
    assert end_formats
    assert end_formats[0].start == 0
    assert end_formats[0].length == 2  # noqa: PLR2004


def test_pygmentshighlighter_stylesheet_preserves_document(qapp):
    pytest.importorskip("pygments")
    doc = gui.QTextDocument("def foo():\n    return 42\n")
    highlighter = syntaxhighlighters.PygmentsHighlighter(doc, lexer="python")
    highlighter.set_style_sheet(".k { color: #ff0000; }")
    highlighter.rehighlight()
    assert doc.toPlainText() == "def foo():\n    return 42\n"


def test_pygmentshighlighter_no_monkeypatch_and_multiline_string(qapp):
    pygments_lexer = pytest.importorskip("pygments.lexer")
    token = pytest.importorskip("pygments.token")
    doc = gui.QTextDocument('x = """\ninside string\nstill string"""\ny = 1\n')
    highlighter = syntaxhighlighters.PygmentsHighlighter(
        doc, lexer="python", style="default"
    )
    assert pygments_lexer.RegexLexer.get_tokens_unprocessed.__module__ == "pygments.lexer"
    highlighter.rehighlight()

    string_fmt = highlighter._get_format(token.String.Double)
    block1 = doc.findBlockByNumber(1)
    block2 = doc.findBlockByNumber(2)
    block3 = doc.findBlockByNumber(3)
    formats1 = block1.layout().formats()
    formats2 = block2.layout().formats()
    formats3 = block3.layout().formats()
    assert formats1
    assert formats1[0].format.foreground() == string_fmt.foreground()
    assert formats2
    assert formats2[0].format.foreground() == string_fmt.foreground()
    assert formats3
    assert formats3[0].format.foreground() != string_fmt.foreground()


def test_pygmentshighlighter_updates_lines_below_an_edit(qtbot, qapp):
    """Typing or deleting a docstring quote changes the colours of the lines below."""
    pytest.importorskip("pygments")

    def colors():
        qapp.processEvents()
        result = []
        for i in range(doc.blockCount()):
            block = doc.findBlockByNumber(i)
            if block.text():
                formats = block.layout().formats()
                color = formats[0].format.foreground().color().name()
                result.append((block.text(), color))
        return result

    editor = widgets.PlainTextEdit("a = 1\nb = 2\nc = 3\n")
    qtbot.addWidget(editor)
    doc = editor.document()
    highlighter = syntaxhighlighters.PygmentsHighlighter(
        doc, lexer="python", style="default"
    )
    highlighter.rehighlight()
    code = colors()

    cursor = gui.QTextCursor(doc)
    cursor.insertText('"""\n')
    after_typing = colors()
    assert len({color for _, color in after_typing}) == 1
    highlighter.rehighlight()
    assert colors() == after_typing

    cursor.movePosition(cursor.MoveOperation.Start)
    cursor.movePosition(cursor.MoveOperation.NextBlock, cursor.MoveMode.KeepAnchor)
    cursor.removeSelectedText()
    assert colors() == code


def test_selectedwordhighlighter_standalone_and_escape(qapp):
    doc = gui.QTextDocument("foo.bar(1) and fooXbar(1)")
    highlighter = syntaxhighlighters.SelectedWordHighlighter(doc)
    highlighter.set_selection_mode("all")
    highlighter.set_selection_term("foo.bar(1)")
    formats = doc.findBlockByNumber(0).layout().formats()
    assert len(formats) == 1
    assert formats[0].start == 0
    assert formats[0].length == len("foo.bar(1)")
