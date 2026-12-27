"""Markdown to rich text for the chat widgets.

Two renderers fill a `QTextDocument`; both handle GitHub-flavoured Markdown (tables,
task lists, strikethrough, autolinks, fenced code) and highlight fenced code with
Pygments:

- `ComrakRenderer`: comrak (Rust, extra `markdown`) renders HTML, Pygments
  highlights the code blocks, Qt's HTML import builds the document, styled by a
  palette-derived style sheet. The default when comrak is installed.
- `QtMarkdownRenderer`: Qt's own parser (md4c, `QTextDocument.setMarkdown`), styled
  afterwards by walking the document. No extra dependency; the fallback.

Both add a header line with the language and a "Copy" link (`chat-copy:<index>`)
above each code block and return the code blocks' text, so a view can copy one.
The link's text is the renderer's `copy_text`, else the theme's (`RenderTheme.copy_text`,
which a chat view translates).
An unclosed code fence (while a message is still streaming) runs to the end of the
text, as CommonMark says: the partial code is shown as code, not as Markdown.
"""

from collections import OrderedDict
import dataclasses
import functools
import html
import logging
import re
from typing import TYPE_CHECKING, Protocol

from pygments import format as pygments_format, lex
from pygments.formatters.html import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound

from prettyqt.custom_widgets.chat import mermaid
from prettyqt.qt import QtGui


if TYPE_CHECKING:
    from pygments.lexer import Lexer


logger = logging.getLogger(__name__)

PENDING_PROPERTY = "chat_pending_images"
"""Document property: URLs of images still rendering (the view renders again later)."""
COPY_SCHEME = "chat-copy"
"""URL scheme of the "Copy" links above code blocks (`chat-copy:<index>`)."""
COPY_TEXT = "Copy"
"""Default text of the "Copy" links (a msgid: the chat widgets translate it)."""

LIGHT_CODE_STYLE = "default"
DARK_CODE_STYLE = "github-dark"

_CODE_RE = re.compile(
    r'<pre><code(?: class="language-([^"]*)")?>(.*?)</code></pre>', re.DOTALL
)
_IMG_RE = re.compile(r'<img src="([^"]*)" alt="([^"]*)"[^>]*/?>')
_CHECKBOX_RE = re.compile(r'<input type="checkbox"[^>]*/>')
LOCAL_IMAGE_SCHEMES = ("chat-image:", "mermaid:")
"""Image URLs the view provides itself (all other images are shown as links)."""


def blend(base: QtGui.QColor, color: QtGui.QColor, amount: float) -> QtGui.QColor:
    """Mix color into base (amount 0: base, 1: color)."""
    return QtGui.QColor.fromRgbF(
        base.redF() + (color.redF() - base.redF()) * amount,
        base.greenF() + (color.greenF() - base.greenF()) * amount,
        base.blueF() + (color.blueF() - base.blueF()) * amount,
    )


@dataclasses.dataclass(frozen=True)
class RenderTheme:
    """Colours and fonts a renderer styles the document with."""

    text: str
    muted: str
    link: str
    border: str
    code_background: str
    code_header: str
    table_header: str
    mono_family: str
    code_point_size: float
    code_style: str
    """Pygments style name."""
    dark: bool
    mermaid_theme: str = mermaid.LIGHT_THEME
    copy_text: str = COPY_TEXT
    """Text of the "Copy" links above code blocks (unless the renderer has its own)."""

    @classmethod
    def from_palette(
        cls,
        palette: QtGui.QPalette,
        font: QtGui.QFont,
        *,
        background: QtGui.QColor | None = None,
        light_code_style: str = LIGHT_CODE_STYLE,
        dark_code_style: str = DARK_CODE_STYLE,
        copy_text: str = COPY_TEXT,
    ) -> RenderTheme:
        """Derive the theme from a palette (background: the colour behind the text)."""
        role = QtGui.QPalette.ColorRole
        base = background or palette.color(role.Base)
        text = palette.color(role.Text)
        dark = base.lightness() < 128  # noqa: PLR2004
        mono = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        size = font.pointSizeF()
        if size <= 0:
            size = font.pixelSize() * 0.75
        return cls(
            text=text.name(),
            muted=blend(base, text, 0.62).name(),
            link=palette.color(role.Link).name()
            if not dark
            else palette.color(role.Link).lighter(130).name(),
            border=blend(base, text, 0.22).name(),
            code_background=blend(base, text, 0.06 if dark else 0.045).name(),
            code_header=blend(base, text, 0.12 if dark else 0.09).name(),
            table_header=blend(base, text, 0.07).name(),
            mono_family=mono.family(),
            code_point_size=round(size * 0.92, 1),
            code_style=dark_code_style if dark else light_code_style,
            dark=dark,
            mermaid_theme=mermaid.DARK_THEME if dark else mermaid.LIGHT_THEME,
            copy_text=copy_text,
        )

    @functools.cached_property
    def css(self) -> str:
        """Default style sheet for the HTML renderer."""
        return f"""
a {{ color: {self.link}; }}
p {{ margin-top: 0px; margin-bottom: 8px; }}
ul, ol {{ margin-top: 0px; margin-bottom: 8px; }}
ul.contains-task-list {{ list-style-type: none; }}
li {{ margin-bottom: 2px; }}
h1 {{ font-size: x-large; margin-top: 8px; margin-bottom: 6px; }}
h2 {{ font-size: large; margin-top: 8px; margin-bottom: 6px; }}
h3, h4, h5, h6 {{ font-size: medium; margin-top: 6px; margin-bottom: 4px; }}
blockquote {{ color: {self.muted}; margin-left: 10px; margin-right: 0px;
              margin-top: 0px; margin-bottom: 8px; font-style: italic; }}
code {{ font-family: '{self.mono_family}'; font-size: {self.code_point_size}pt;
        background-color: {self.code_background}; }}
pre {{ font-family: '{self.mono_family}'; font-size: {self.code_point_size}pt;
       margin: 0px; white-space: pre-wrap; }}
table.md {{ border-collapse: collapse; margin-bottom: 8px; }}
table.md th {{ background-color: {self.table_header}; border: 1px solid {self.border};
               padding: 3px 8px; }}
table.md td {{ border: 1px solid {self.border}; padding: 3px 8px; }}
table.code {{ margin-bottom: 8px; }}
td.code-head {{ background-color: {self.code_header}; color: {self.muted};
                padding: 2px 8px; font-size: small; }}
td.code-body {{ background-color: {self.code_background}; padding: 6px 8px; }}
hr {{ color: {self.border}; }}
p.error {{ color: #da4453; font-size: small; }}
"""


class MarkdownRenderer(Protocol):
    """Fills a document with Markdown rendered as rich text."""

    def render(
        self, document: QtGui.QTextDocument, text: str, theme: RenderTheme
    ) -> list[str]:
        """Replace the document's content, return the text of its code blocks."""
        ...


@functools.cache
def _lexer(language: str) -> Lexer | None:
    if not language:
        return None
    try:
        return get_lexer_by_name(language, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return None


def _code_header(language: str, index: int, copy_text: str) -> str:
    lang = html.escape(language) if language else "&nbsp;"
    link = f'<a href="{COPY_SCHEME}:{index}">{html.escape(copy_text)}</a>'
    return (
        f'<td class="code-head">{lang}</td>'
        f'<td class="code-head" align="right">{link}</td>'
    )


class ComrakRenderer:
    """comrak (Rust) Markdown to HTML, Pygments for code, Qt's HTML import.

    Highlighted code blocks are cached, so while a message streams only the code
    block still growing is highlighted again.
    """

    def __init__(
        self,
        *,
        copy_text: str | None = None,
        cache_size: int = 256,
        mermaid: bool = True,
    ):
        import comrak

        self._comrak = comrak
        ext = comrak.ExtensionOptions()
        ext.table = True
        ext.strikethrough = True
        ext.autolink = True
        ext.tasklist = True
        self._extension_options = ext
        options = comrak.RenderOptions()
        options.escape = True  # raw HTML is shown as text, never interpreted
        options.tasklist_classes = True
        self._render_options = options
        self.copy_text = copy_text
        """Text of the "Copy" links (None: the theme's, translated by the view)."""
        self.mermaid = mermaid
        """Render ```mermaid fences as diagrams (if the extra `mermaid` is installed)."""
        self.pending_images: list[str] = []
        """Diagram URLs of the last render still being rendered."""
        self._cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._cache_size = cache_size

    def to_html(self, text: str, theme: RenderTheme) -> tuple[str, list[str]]:
        """Return the HTML for text and the text of its code blocks."""
        out = self._comrak.render_markdown(
            text,
            extension_options=self._extension_options,
            render_options=self._render_options,
        )
        blocks: list[str] = []
        self.pending_images = []
        total = out.count("<pre><code")
        last_open = mermaid.ends_in_open_fence(text)
        use_mermaid = self.mermaid and mermaid.is_available()

        def code_block(match: re.Match[str]) -> str:
            language = html.unescape(match.group(1) or "")
            code = html.unescape(match.group(2)).removesuffix("\n")
            index = len(blocks)
            blocks.append(code)
            still_open = last_open and index == total - 1
            is_diagram = language == "mermaid" and use_mermaid and not still_open
            if is_diagram and (diagram := self._mermaid(code, index, theme)):
                return diagram
            body = self._highlight(code, language, theme.code_style)
            copy_text = theme.copy_text if self.copy_text is None else self.copy_text
            return (
                '<table class="code" width="100%" cellspacing="0" cellpadding="0">'
                f"<tr>{_code_header(language, index, copy_text)}</tr>"
                f'<tr><td class="code-body" colspan="2"><pre>{body}</pre></td></tr>'
                "</table>"
            )

        out = _CODE_RE.sub(code_block, out)
        out = out.replace("<table>", '<table class="md" cellspacing="0">')
        out = _CHECKBOX_RE.sub(lambda m: "☑" if "checked" in m.group(0) else "☐", out)
        # remote images are not loaded: show a link instead
        out = _IMG_RE.sub(_image, out)
        return out, blocks

    def _mermaid(self, code: str, index: int, theme: RenderTheme) -> str | None:
        """HTML of a rendered diagram; None while it renders (shown as code)."""
        cache = mermaid.get_cache()
        url = cache.request(code, theme.mermaid_theme)
        copy_text = theme.copy_text if self.copy_text is None else self.copy_text
        header = (
            '<table class="code" width="100%" cellspacing="0" cellpadding="0">'
            f"<tr>{_code_header('mermaid', index, copy_text)}</tr></table>"
        )
        if (image := cache.get_image(url)) is not None:
            width = round(image.width() / mermaid.SCALE)
            return (
                f'{header}<p align="center"><img src="{url}" width="{width}" '
                'style="max-width: 100%"></p>'
            )
        if (error := cache.get_error(url)) is not None:
            body = html.escape(code)
            return (
                '<table class="code" width="100%" cellspacing="0" cellpadding="0">'
                f"<tr>{_code_header('mermaid', index, copy_text)}</tr>"
                f'<tr><td class="code-body" colspan="2"><pre>{body}</pre></td></tr>'
                f'</table><p class="error">Mermaid: {html.escape(error)}</p>'
            )
        self.pending_images.append(url)
        return None

    def _highlight(self, code: str, language: str, style: str) -> str:
        key = (code, language, style)
        if (cached := self._cache.get(key)) is not None:
            self._cache.move_to_end(key)
            return cached
        lexer = _lexer(language)
        if lexer is None:
            result = html.escape(code)
        else:
            formatter = _html_formatter(style)
            result = pygments_format(lex(code, lexer), formatter).removesuffix("\n")
        self._cache[key] = result
        if len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return result

    def render(
        self, document: QtGui.QTextDocument, text: str, theme: RenderTheme
    ) -> list[str]:
        out, blocks = self.to_html(text, theme)
        if document.defaultStyleSheet() != theme.css:
            document.setDefaultStyleSheet(theme.css)
        document.setHtml(out)
        document.setProperty(PENDING_PROPERTY, list(self.pending_images))
        return blocks


def _image(match: re.Match[str]) -> str:
    src, alt = match.group(1), match.group(2)
    if src.startswith(LOCAL_IMAGE_SCHEMES):
        return match.group(0)
    return f'<a href="{src}">{alt or src}</a>'


@functools.cache
def _html_formatter(style: str) -> HtmlFormatter:
    return HtmlFormatter(nowrap=True, noclasses=True, style=style)


@functools.cache
def _token_formats(style: str) -> dict[object, QtGui.QTextCharFormat]:
    """Character formats per Pygments token type for a style."""
    formats: dict[object, QtGui.QTextCharFormat] = {}
    for token, spec in get_style_by_name(style):
        fmt = QtGui.QTextCharFormat()
        if spec["color"]:
            fmt.setForeground(QtGui.QColor(f"#{spec['color']}"))
        if spec["bold"]:
            fmt.setFontWeight(QtGui.QFont.Weight.Bold)
        if spec["italic"]:
            fmt.setFontItalic(True)
        formats[token] = fmt
    return formats


def _token_format(style: str, token: object) -> QtGui.QTextCharFormat | None:
    formats = _token_formats(style)
    while token is not None:
        fmt = formats.get(token)
        if fmt is not None and not fmt.isEmpty():
            return fmt
        token = getattr(token, "parent", None)
    return None


class QtMarkdownRenderer:
    """Qt's built-in Markdown parser (md4c), styled by walking the document."""

    def __init__(self, *, copy_text: str | None = None):
        self.copy_text = copy_text
        """Text of the "Copy" links (None: the theme's, translated by the view)."""

    def render(
        self, document: QtGui.QTextDocument, text: str, theme: RenderTheme
    ) -> list[str]:
        # raw HTML is shown as text, never interpreted
        features = (
            QtGui.QTextDocument.MarkdownFeature.MarkdownDialectGitHub
            | QtGui.QTextDocument.MarkdownFeature.MarkdownNoHTML
        )
        document.setMarkdown(text, features)
        self._replace_images(document, theme)
        self._style_inline_code(document, theme)
        self._style_tables(document, theme)
        return self._style_code_blocks(document, theme)

    @staticmethod
    def _replace_images(document: QtGui.QTextDocument, theme: RenderTheme):
        """Show links instead of images the view does not provide itself."""
        images: list[tuple[int, int, QtGui.QTextImageFormat]] = []
        block = document.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                char_format = fragment.charFormat()
                if fragment.isValid() and char_format.isImageFormat():
                    image = char_format.toImageFormat()
                    if not image.name().startswith(LOCAL_IMAGE_SCHEMES):
                        images.append((fragment.position(), fragment.length(), image))
                it += 1
            block = block.next()
        cursor = QtGui.QTextCursor(document)
        for position, length, image in reversed(images):
            cursor.setPosition(position)
            cursor.setPosition(position + length, QtGui.QTextCursor.MoveMode.KeepAnchor)
            link = QtGui.QTextCharFormat()
            link.setAnchor(True)
            link.setAnchorHref(image.name())
            link.setForeground(QtGui.QColor(theme.link))
            alt = image.stringProperty(QtGui.QTextFormat.Property.ImageAltText)
            cursor.insertText(alt or image.name(), link)

    @staticmethod
    def _is_code(block: QtGui.QTextBlock) -> bool:
        return block.blockFormat().nonBreakableLines()

    def _style_code_blocks(
        self, document: QtGui.QTextDocument, theme: RenderTheme
    ) -> list[str]:
        prop = QtGui.QTextFormat.Property
        runs: list[list[QtGui.QTextBlock]] = []
        block = document.begin()
        while block.isValid():
            if self._is_code(block):
                block_format = block.blockFormat()
                fence = block_format.stringProperty(prop.BlockCodeFence)
                language = block_format.stringProperty(prop.BlockCodeLanguage)
                previous = block.previous()
                prev_format = previous.blockFormat() if previous.isValid() else None
                same_run = (
                    runs
                    and prev_format is not None
                    and runs[-1][-1] == previous
                    and fence == prev_format.stringProperty(prop.BlockCodeFence)
                    and language == prev_format.stringProperty(prop.BlockCodeLanguage)
                )
                if same_run:
                    runs[-1].append(block)
                else:
                    runs.append([block])
            block = block.next()
        codes = ["\n".join(b.text() for b in run) for run in runs]
        background = QtGui.QColor(theme.code_background)
        mono = QtGui.QFont(theme.mono_family)
        mono.setPointSizeF(theme.code_point_size)
        cursor = QtGui.QTextCursor(document)
        # back to front: inserting header blocks keeps earlier positions valid
        for index in reversed(range(len(runs))):
            run = runs[index]
            language = run[0].blockFormat().stringProperty(prop.BlockCodeLanguage)
            start = run[0].position()
            end = run[-1].position() + run[-1].length() - 1
            cursor.setPosition(start)
            cursor.setPosition(end, QtGui.QTextCursor.MoveMode.KeepAnchor)
            fmt = QtGui.QTextCharFormat()
            fmt.setFont(mono)
            cursor.mergeCharFormat(fmt)
            for b in run:
                block_cursor = QtGui.QTextCursor(b)
                block_format = b.blockFormat()
                block_format.setBackground(background)
                block_format.setLeftMargin(0)
                block_format.setTopMargin(0)
                block_format.setBottomMargin(0)
                block_cursor.setBlockFormat(block_format)
            self._highlight(document, start, codes[index], language, theme.code_style)
            self._insert_header(cursor, start, language, index, theme)
        return codes

    def _insert_header(
        self,
        cursor: QtGui.QTextCursor,
        position: int,
        language: str,
        index: int,
        theme: RenderTheme,
    ):
        cursor.setPosition(position)
        cursor.insertBlock()
        cursor.movePosition(QtGui.QTextCursor.MoveOperation.PreviousBlock)
        header = QtGui.QTextBlockFormat()
        header.setBackground(QtGui.QColor(theme.code_header))
        header.setTopMargin(4)
        cursor.setBlockFormat(header)
        plain = QtGui.QTextCharFormat()
        plain.setForeground(QtGui.QColor(theme.muted))
        cursor.insertText(f"{language or 'code'}   ", plain)
        link = QtGui.QTextCharFormat()
        link.setAnchor(True)
        link.setAnchorHref(f"{COPY_SCHEME}:{index}")
        link.setForeground(QtGui.QColor(theme.link))
        copy_text = theme.copy_text if self.copy_text is None else self.copy_text
        cursor.insertText(copy_text, link)

    @staticmethod
    def _highlight(
        document: QtGui.QTextDocument, start: int, code: str, language: str, style: str
    ):
        lexer = _lexer(language)
        if lexer is None:
            return
        cursor = QtGui.QTextCursor(document)
        position = start
        for token, value in lex(code, lexer):
            length = len(value.encode("utf-16-le", "surrogatepass")) // 2
            if (fmt := _token_format(style, token)) is not None and value.strip():
                cursor.setPosition(position)
                cursor.setPosition(
                    position + length, QtGui.QTextCursor.MoveMode.KeepAnchor
                )
                cursor.mergeCharFormat(fmt)
            position += length

    @staticmethod
    def _style_inline_code(document: QtGui.QTextDocument, theme: RenderTheme):
        background = QtGui.QColor(theme.code_background)
        ranges: list[tuple[int, int]] = []
        block = document.begin()
        while block.isValid():
            if not block.blockFormat().nonBreakableLines():
                it = block.begin()
                while not it.atEnd():
                    fragment = it.fragment()
                    if fragment.isValid() and fragment.charFormat().fontFixedPitch():
                        ranges.append((fragment.position(), fragment.length()))
                    it += 1
            block = block.next()
        cursor = QtGui.QTextCursor(document)
        fmt = QtGui.QTextCharFormat()
        fmt.setBackground(background)
        fmt.setFontFamilies([theme.mono_family])
        for position, length in ranges:
            cursor.setPosition(position)
            cursor.setPosition(position + length, QtGui.QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(fmt)

    @staticmethod
    def _style_tables(document: QtGui.QTextDocument, theme: RenderTheme):
        border = QtGui.QColor(theme.border)
        header = QtGui.QColor(theme.table_header)
        frames = list(document.rootFrame().childFrames())
        while frames:
            frame = frames.pop()
            frames.extend(frame.childFrames())
            if not isinstance(frame, QtGui.QTextTable):
                continue
            fmt = frame.format().toTableFormat()
            fmt.setBorderCollapse(True)
            fmt.setBorder(1)
            fmt.setBorderBrush(border)
            fmt.setCellPadding(4)
            fmt.setCellSpacing(0)
            frame.setFormat(fmt)
            for column in range(frame.columns()):
                cell = frame.cellAt(0, column)
                cell_format = cell.format()
                cell_format.setBackground(header)
                cell.setFormat(cell_format)


_DEFAULT: list[MarkdownRenderer] = []


def get_default_renderer() -> MarkdownRenderer:
    """The shared default renderer: comrak if installed, else Qt's parser."""
    if not _DEFAULT:
        try:
            renderer: MarkdownRenderer = ComrakRenderer()
        except ImportError:
            logger.debug("comrak not installed, using Qt's Markdown parser")
            renderer = QtMarkdownRenderer()
        _DEFAULT.append(renderer)
    return _DEFAULT[0]
