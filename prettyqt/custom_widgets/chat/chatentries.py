"""The entries of a chat view: messages, thinking blocks, tool calls and cards.

All are plain Qt widgets (many of them live in one view) with a height for their
width, so `ChatView` can stack them.

Translation: the widgets' own texts (role names, tooltips, "Thinking…", the "Copy"
links, ...) are msgids passed through an optional `translate` function (e.g.
`gettext`); `prettyqt.custom_widgets.chat.MESSAGES` lists them all for a message
catalog. Texts the application passes (messages, titles, notes) are shown as given.
`retranslate()` re-applies `translate` after a language change (a Qt
`LanguageChange` event does it, too).
"""

import math
import re
import time
from typing import TYPE_CHECKING, Any, Literal

from prettyqt import core, iconprovider
from prettyqt.custom_widgets.chat import mermaid
from prettyqt.custom_widgets.chat.literaltext import (
    button_text,
    label_text,
    reveal_invisible,
    tooltip_text,
)
from prettyqt.custom_widgets.chat.markdownrenderer import (
    COPY_SCHEME,
    COPY_TEXT,
    PENDING_PROPERTY,
    RenderTheme,
    blend,
    get_default_renderer,
)
from prettyqt.qt import QtCore, QtGui, QtWidgets


if TYPE_CHECKING:
    from collections.abc import Callable

    from prettyqt.custom_widgets.chat.markdownrenderer import MarkdownRenderer


RoleStr = Literal["user", "assistant", "system", "tool"]

ROLES: tuple[RoleStr, ...] = ("user", "assistant", "system", "tool")
DEFAULT_ROLE_NAMES: dict[RoleStr, str] = {
    "user": "You",
    "assistant": "Assistant",
    "system": "System",
    "tool": "Tool",
}
"""Names shown above messages without a name (msgids)."""
# Texts of the entries (msgids, passed through `translate`). Placeholders in braces.
COPY_MESSAGE_TEXT = "Copy message"
COPY_CODE_BLOCK_TEXT = "Copy code block"
THINKING_TEXT = "Thinking…"
"""Header of a thinking block while it streams."""
THOUGHT_TEXT = "Thought"
"""Header of a finished thinking block (no or a short duration)."""
THOUGHT_FOR_TEXT = "Thought for {seconds} s"
"""Header of a finished thinking block; `seconds`: the thinking time."""
ENTRY_MESSAGES: tuple[str, ...] = (
    *DEFAULT_ROLE_NAMES.values(),
    COPY_MESSAGE_TEXT,
    COPY_CODE_BLOCK_TEXT,
    THINKING_TEXT,
    THOUGHT_TEXT,
    THOUGHT_FOR_TEXT,
)
"""The texts of this module passed through `translate`."""

type Translator = Callable[[str], str]
"""Translation function for the widgets' own texts (msgid -> translated text)."""
CR = QtGui.QPalette.ColorRole
TIF = QtCore.Qt.TextInteractionFlag
SP = QtWidgets.QSizePolicy.Policy
_COPY_URL_RE = re.compile(rf"{COPY_SCHEME}:([0-9]{{1,9}})")


def _copy_index(url: str) -> int | None:
    """The code block a "Copy" link stands for (None: another link).

    The text of a message can contain any link, also an invalid one with this scheme.
    """
    match = _COPY_URL_RE.fullmatch(url)
    return int(match.group(1)) if match else None


def translated(translate: Translator | None, text: str, **kwargs: Any) -> str:
    """Translate text, then fill in its placeholders (a broken translation: not)."""
    # gettext("") returns the catalog's header: never translate an empty text
    result = translate(text) if translate is not None and text else text
    if not kwargs:
        return result
    try:
        return result.format(**kwargs)
    except KeyError, IndexError, ValueError:
        return text.format(**kwargs)


def small_font(font: QtGui.QFont, factor: float = 0.9) -> QtGui.QFont:
    font = QtGui.QFont(font)
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * factor)
    else:
        font.setPixelSize(max(1, round(font.pixelSize() * factor)))
    return font


def _hfw_policy(horizontal: QtWidgets.QSizePolicy.Policy = SP.Preferred):
    policy = QtWidgets.QSizePolicy(horizontal, SP.Preferred)
    policy.setHeightForWidth(True)
    return policy


def _copy_to_clipboard(text: str):
    if clipboard := QtGui.QGuiApplication.clipboard():
        clipboard.setText(text)


def _tool_button(
    icon: str, tooltip: str, parent: QtWidgets.QWidget, object_name: str
) -> QtWidgets.QToolButton:
    button = QtWidgets.QToolButton(parent)
    button.setObjectName(object_name)
    button.setIcon(iconprovider.get_icon(icon, as_qicon=True))
    button.setToolTip(tooltip)
    button.setAutoRaise(True)
    button.setIconSize(QtCore.QSize(14, 14))
    button.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
    return button


class ElidingLabel(QtWidgets.QLabel):
    """A one-line label which elides its (plain) text (full text in the tooltip)."""

    def __init__(self, text: str = "", parent: QtWidgets.QWidget | None = None):
        super().__init__(parent)
        self._full_text = ""
        self.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.setSizePolicy(SP.Ignored, SP.Preferred)
        self.set_full_text(text)

    def set_full_text(self, text: str):
        self._full_text = " ".join(text.split())
        is_long = len(self._full_text) > 40  # noqa: PLR2004
        self.setToolTip(tooltip_text(self._full_text) if is_long else "")
        self._elide()

    def get_full_text(self) -> str:
        return self._full_text

    def _elide(self):
        metrics = self.fontMetrics()
        mode = QtCore.Qt.TextElideMode.ElideRight
        text = reveal_invisible(self._full_text)
        self.setText(metrics.elidedText(text, mode, max(self.width(), 10)))

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(10, super().minimumSizeHint().height())

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        self._elide()


class MessageBrowser(QtWidgets.QTextBrowser):
    """Rich text of one message: its height follows its width, links never navigate.

    Shows Markdown (through a `MarkdownRenderer`) or plain text. The scroll wheel
    goes to the enclosing view; text can be selected and copied; "Copy" links above
    code blocks and a context menu entry copy a code block. `translate` translates
    the context menu and the "Copy" links (unless the renderer has its own text).
    """

    link_activated = core.Signal(str)
    """A link other than a code block's "Copy" link was clicked."""
    copied = core.Signal(str)
    """Text was copied to the clipboard by an action of the message."""

    def __init__(
        self,
        parent: QtWidgets.QWidget | None = None,
        *,
        renderer: MarkdownRenderer | None = None,
        markdown: bool = True,
        translate: Translator | None = None,
    ):
        super().__init__(parent)
        self._renderer = renderer
        self._translate = translate
        self._markdown = markdown
        self._text = ""
        self._code_blocks: list[str] = []
        self._hfw_cache: dict[int, int] = {}
        self._theme: RenderTheme | None = None
        self._text_color: QtGui.QColor | None = None
        self._setting_palette = False
        self._images: dict[str, QtGui.QImage] = {}
        self._pending_images: set[str] = set()
        self.render_count = 0
        """Number of renders so far (tests, profiling)."""
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setTextInteractionFlags(
            TIF.TextBrowserInteraction | TIF.TextSelectableByKeyboard
        )
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(_hfw_policy())
        self.setAutoFillBackground(False)
        if viewport := self.viewport():
            viewport.setAutoFillBackground(False)
        option = QtGui.QTextOption()
        option.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDefaultTextOption(option)
        self.document().setDocumentMargin(2)
        self.document().setIndentWidth(20)
        self.anchorClicked.connect(self._on_anchor)

    def __repr__(self):
        return f"{type(self).__name__}({self._text[:40]!r})"

    # --- content ---------------------------------------------------------------

    def set_message_text(self, text: str, *, render: bool = True):
        """Set the (Markdown or plain) text and render it (unless render is False)."""
        self._text = text
        if render:
            self.render()

    def get_message_text(self) -> str:
        return self._text

    def set_markdown_enabled(self, enabled: bool):
        self._markdown = enabled
        self.render()

    def is_markdown_enabled(self) -> bool:
        return self._markdown

    def set_renderer(self, renderer: MarkdownRenderer | None):
        """Set the renderer (None: the default one) and render again."""
        self._renderer = renderer
        self.render()

    def set_text_color(self, color: QtGui.QColor | None):
        """Colour of the text (None: the palette's text colour)."""
        self._text_color = color
        palette = self.palette()
        palette.setColor(
            CR.Text, color or QtWidgets.QApplication.palette(self).color(CR.Text)
        )
        self._setting_palette = True
        self.setPalette(palette)
        self._setting_palette = False
        self._theme = None
        if self._text:
            self.render()

    def add_image(self, image: QtGui.QImage) -> str:
        """Register an image for the text, return its URL (`chat-image:<n>`)."""
        url = f"chat-image:{len(self._images)}"
        self._images[url] = image
        return url

    def _on_image_ready(self, url: str):
        if url in self._pending_images:
            self._pending_images.discard(url)
            self.render()

    def loadResource(self, type: int, name: QtCore.QUrl) -> object:  # noqa: A002
        url = name.toString()
        if url in self._images:
            return self._images[url]
        if url.startswith("mermaid:"):
            return mermaid.get_image(url)
        # Never load anything else (remote or local files). Not None: Qt would then open
        # a file itself.
        return QtGui.QImage()

    def get_code_blocks(self) -> list[str]:
        """The text of the code blocks of the rendered Markdown."""
        return list(self._code_blocks)

    def theme(self) -> RenderTheme:
        if self._theme is None:
            palette = self.palette()
            if self._text_color is not None:
                palette = QtGui.QPalette(palette)
                palette.setColor(CR.Text, self._text_color)
            background = self._background_color()
            self._theme = RenderTheme.from_palette(
                palette,
                self.font(),
                background=background,
                copy_text=translated(self._translate, COPY_TEXT),
            )
        return self._theme

    def set_translate(self, translate: Translator | None):
        """Set the translation function and apply it."""
        self._translate = translate
        self.retranslate()

    def get_translate(self) -> Translator | None:
        return self._translate

    def retranslate(self):
        """Re-apply `translate`: render again if the "Copy" links change."""
        copy_text = translated(self._translate, COPY_TEXT)
        if self._theme is not None and self._theme.copy_text != copy_text:
            self._theme = None
            if self._code_blocks:
                self.render()

    def _background_color(self) -> QtGui.QColor:
        parent = self.parentWidget()
        color = getattr(parent, "background_color", None)
        if callable(color) and (c := color()) is not None:
            return c
        return self.palette().color(CR.Base)

    def render(self):
        """Render the text again (e.g. after the palette changed)."""
        self.render_count += 1
        doc = self.document()
        if self._markdown:
            renderer = self._renderer or get_default_renderer()
            self._code_blocks = renderer.render(doc, self._text, self.theme())
            pending = doc.property(PENDING_PROPERTY) or []
            self._pending_images = set(pending)
            for url in pending:  # weakly: a deleted message is not called back
                mermaid.get_cache().add_listener(url, self._on_image_ready)
        else:
            self._code_blocks = []
            doc.setPlainText(self._text)
        self._hfw_cache.clear()
        self.updateGeometry()

    # --- size --------------------------------------------------------------------

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if (height := self._hfw_cache.get(width)) is not None:
            return height
        margins = self.contentsMargins()
        text_width = max(width - margins.left() - margins.right(), 1)
        doc = self.document()
        if doc.textWidth() != text_width:
            doc.setTextWidth(text_width)
        size = doc.size()
        height = math.ceil(size.height()) + margins.top() + margins.bottom()
        if size.width() > text_width + 1:  # a wide table: room for the scroll bar
            style = self.style()
            height += style.pixelMetric(QtWidgets.QStyle.PixelMetric.PM_ScrollBarExtent)
        self._hfw_cache[width] = height
        return height

    def sizeHint(self) -> QtCore.QSize:
        width = max(self.width(), 200)
        return QtCore.QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(40, 0)

    # --- events ------------------------------------------------------------------

    def wheelEvent(self, event: QtGui.QWheelEvent):
        # the enclosing view scrolls (horizontal wheel scrolls a wide table)
        bar = self.horizontalScrollBar()
        delta = event.angleDelta()
        if bar and bar.maximum() > 0 and abs(delta.x()) > abs(delta.y()):
            super().wheelEvent(event)
            return
        event.ignore()

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        kinds = (QtCore.QEvent.Type.PaletteChange, QtCore.QEvent.Type.FontChange)
        if event.type() in kinds and not self._setting_palette:
            self._theme = None
            if self._text:
                self.render()
        elif event.type() == QtCore.QEvent.Type.LanguageChange:
            self.retranslate()

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent):
        menu = self.createStandardContextMenu(event.pos())
        if menu is None:
            return
        index = self._code_block_at(event.pos())
        if index is not None:
            text = translated(self._translate, COPY_CODE_BLOCK_TEXT)
            action = menu.addAction(text)
            action.triggered.connect(lambda: self.copy_code_block(index))
        menu.addSeparator()
        action = menu.addAction(translated(self._translate, COPY_MESSAGE_TEXT))
        action.triggered.connect(self.copy_message)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def _code_block_at(self, pos: QtCore.QPoint) -> int | None:
        """Index of the code block at pos (the next "Copy" link before it)."""
        if not self._code_blocks:
            return None
        cursor = self.cursorForPosition(pos)
        block = cursor.block()
        # walk back to the code block's header line with the copy link
        for _ in range(500):
            if not block.isValid():
                return None
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                href = fragment.charFormat().anchorHref() if fragment.isValid() else ""
                if (index := _copy_index(href)) is not None:
                    return self._index_if_inside(index, cursor.block(), block)
                it += 1
            if not self._looks_like_code(block):
                return None
            block = block.previous()
        return None

    def _index_if_inside(
        self, index: int, block: QtGui.QTextBlock, header: QtGui.QTextBlock
    ) -> int | None:
        if block == header or self._looks_like_code(block):
            return index
        return None

    @staticmethod
    def _looks_like_code(block: QtGui.QTextBlock) -> bool:
        if block.blockFormat().nonBreakableLines():
            return True
        cursor = QtGui.QTextCursor(block)
        return cursor.currentTable() is not None and block.charFormat().fontFixedPitch()

    def copy_code_block(self, index: int):
        """Copy the code block with the given index to the clipboard."""
        if 0 <= index < len(self._code_blocks):
            text = self._code_blocks[index]
            _copy_to_clipboard(text)
            self.copied.emit(text)

    def copy_message(self):
        """Copy the message's source text (Markdown) to the clipboard."""
        _copy_to_clipboard(self._text)
        self.copied.emit(self._text)

    def _on_anchor(self, url: QtCore.QUrl):
        if url.scheme() == COPY_SCHEME:
            if (index := _copy_index(url.toString())) is not None:
                self.copy_code_block(index)
        else:
            self.link_activated.emit(url.toString())


class ChatEntry(QtWidgets.QFrame):
    """Base of the widgets a `ChatView` stacks (it paints a rounded background).

    `translate` translates the entry's own texts; `retranslate()` re-applies it.
    """

    def __init__(
        self,
        entry_id: str,
        parent: QtWidgets.QWidget | None = None,
        *,
        translate: Translator | None = None,
    ):
        super().__init__(parent)
        self.entry_id = entry_id
        self._translate = translate
        self.setSizePolicy(_hfw_policy())

    def _tr(self, text: str, **kwargs: Any) -> str:
        return translated(self._translate, text, **kwargs)

    def set_translate(self, translate: Translator | None):
        """Set the translation function of the entry's own texts and apply it."""
        self._translate = translate
        for browser in self.findChildren(MessageBrowser):
            browser.set_translate(translate)
        self.retranslate()

    def get_translate(self) -> Translator | None:
        return self._translate

    def retranslate(self):
        """Re-apply `translate` to the entry's own texts (after a language change)."""

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.LanguageChange:
            self.retranslate()

    def background_color(self) -> QtGui.QColor | None:
        """Fill colour of the entry (None: no background)."""
        return None

    def border_color(self) -> QtGui.QColor | None:
        return None

    def paintEvent(self, event: QtGui.QPaintEvent):
        fill = self.background_color()
        border = self.border_color()
        if fill is None and border is None:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QtGui.QPen(border, 1) if border else QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(fill if fill is not None else QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 6, 6)
        painter.end()

    def _base(self) -> QtGui.QColor:
        return self.palette().color(CR.Base)

    def _text_color(self) -> QtGui.QColor:
        return self.palette().color(CR.Text)

    def to_markdown(self) -> str:
        """The entry as Markdown (for a transcript)."""
        return ""


class ChatMessageWidget(ChatEntry):
    """A message: a header (name, copy button) above the rendered text.

    The role sets the look: "user" on a tinted background, "assistant" plain,
    "system" muted with a border, "tool" on a neutral background.
    """

    def __init__(
        self,
        entry_id: str,
        role: RoleStr,
        text: str = "",
        *,
        name: str | None = None,
        markdown: bool | None = None,
        renderer: MarkdownRenderer | None = None,
        translate: Translator | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(entry_id, parent, translate=translate)
        if role not in ROLES:
            msg = f"Invalid role {role!r}, use one of {list(ROLES)}"
            raise ValueError(msg)
        self.role: RoleStr = role
        self.streaming = False
        self._name = name
        self.setObjectName(f"chat_message_{role}")
        layout = QtWidgets.QVBoxLayout(self)
        if role == "assistant":
            layout.setContentsMargins(2, 2, 2, 4)
        else:
            layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(2)
        header = QtWidgets.QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        self.name_label = QtWidgets.QLabel(self)
        self.name_label.setObjectName("chat_message_name")
        self.name_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        font = small_font(self.font())
        font.setBold(True)
        self.name_label.setFont(font)
        self.copy_button = _tool_button("mdi.content-copy", "", self, "chat_message_copy")
        self.copy_button.setIconSize(QtCore.QSize(12, 12))
        header.addWidget(self.name_label)
        header.addStretch()
        header.addWidget(self.copy_button)
        layout.addLayout(header)
        if markdown is None:
            markdown = role != "user"
        self.browser = MessageBrowser(
            self, renderer=renderer, markdown=markdown, translate=translate
        )
        self.browser.setObjectName("chat_message_text")
        if role == "system":
            self.browser.setFont(small_font(self.font(), 0.95))
        layout.addWidget(self.browser)
        self._attachments: QtWidgets.QWidget | None = None
        self.attachments: list[tuple[str, str]] = []
        """(kind, name or url) of the images and resource links added."""
        self.copy_button.clicked.connect(self.browser.copy_message)
        self._update_colors()
        self.retranslate()
        if text:
            self.browser.set_message_text(text)

    def retranslate(self):
        self.name_label.setText(self._name_text())
        self.copy_button.setToolTip(self._tr(COPY_MESSAGE_TEXT))
        self.browser.retranslate()

    def _attachment_area(self) -> QtWidgets.QWidget:
        if self._attachments is None:
            from prettyqt.custom_widgets.layouts.flowlayout import FlowLayout

            self._attachments = QtWidgets.QWidget(self)
            self._attachments.setObjectName("chat_message_attachments")
            flow = FlowLayout(self._attachments)
            flow.setContentsMargins(0, 2, 0, 2)
            layout = self.layout()
            assert layout is not None
            layout.addWidget(self._attachments)
        return self._attachments

    def add_image(
        self, image: QtGui.QImage | bytes, *, name: str = "", max_size: int = 240
    ) -> QtWidgets.QLabel:
        """Show an image (a thumbnail up to max_size px) below the text."""
        if isinstance(image, bytes):
            image = QtGui.QImage.fromData(image)
        area = self._attachment_area()
        label = QtWidgets.QLabel(area)
        label.setObjectName(f"chat_message_image_{len(self.attachments)}")
        pixmap = QtGui.QPixmap.fromImage(image)
        if pixmap.width() > max_size or pixmap.height() > max_size:
            pixmap = pixmap.scaled(
                max_size,
                max_size,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
        label.setPixmap(pixmap)
        label.setToolTip(tooltip_text(name or f"{image.width()} x {image.height()}"))
        area_layout = area.layout()
        assert area_layout is not None
        area_layout.addWidget(label)
        self.attachments.append(("image", name))
        self.updateGeometry()
        return label

    def _on_chip(self):
        if (chip := self.sender()) is not None:
            self.browser.link_activated.emit(str(chip.property("chat_uri")))

    def add_resource_link(
        self, uri: str, name: str = "", *, description: str = "", icon: str | None = None
    ) -> QtWidgets.QToolButton:
        """Show a link to a resource (a file, a URL) as a chip below the text.

        Clicking it emits `link_activated` (with the uri).
        """
        area = self._attachment_area()
        chip = QtWidgets.QToolButton(area)
        chip.setObjectName(f"chat_message_link_{len(self.attachments)}")
        chip.setText(button_text(name or uri.rstrip("/").rsplit("/", 1)[-1] or uri))
        chip.setToolTip(tooltip_text(f"{description}\n{uri}".strip()))
        chip.setIcon(
            iconprovider.get_icon(icon or "mdi.file-document-outline", as_qicon=True)
        )
        chip.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        chip.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        chip.setProperty("chat_uri", uri)
        chip.clicked.connect(self._on_chip)  # a bound method: no reference cycle
        area_layout = area.layout()
        assert area_layout is not None
        area_layout.addWidget(chip)
        self.attachments.append(("link", uri))
        self.updateGeometry()
        return chip

    def __repr__(self):
        return f"{type(self).__name__}({self.entry_id!r}, {self.role!r})"

    def set_name(self, name: str):
        """Set the name shown above the text ("": the role's name)."""
        self._name = name
        self.name_label.setText(self._name_text())

    def _name_text(self) -> str:
        return label_text(self.get_name())

    def get_name(self) -> str:
        return self._name or self._tr(DEFAULT_ROLE_NAMES[self.role])

    def set_text(self, text: str):
        self.browser.set_message_text(text)

    def get_text(self) -> str:
        return self.browser.get_message_text()

    def background_color(self) -> QtGui.QColor | None:
        palette = self.palette()
        match self.role:
            case "user":
                return blend(self._base(), palette.color(CR.Highlight), 0.13)
            case "tool":
                return blend(self._base(), self._text_color(), 0.04)
        return None

    def border_color(self) -> QtGui.QColor | None:
        if self.role in ("system", "tool"):
            return blend(self._base(), self._text_color(), 0.2)
        return None

    def _update_colors(self):
        palette = self.name_label.palette()
        muted = blend(self._base(), self._text_color(), 0.6)
        palette.setColor(CR.WindowText, muted)
        self.name_label.setPalette(palette)
        if self.role == "system":
            self.browser.set_text_color(muted)

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange:
            self._update_colors()

    def to_markdown(self) -> str:
        return f"**{self.get_name()}:**\n\n{self.get_text()}"


class _ToggleHeader(QtWidgets.QToolButton):
    """A flat header button with an arrow which opens / closes a section."""

    def __init__(self, text: str, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setArrowType(QtCore.Qt.ArrowType.RightArrow)
        self.setSizePolicy(SP.Expanding, SP.Fixed)
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool):
        arrow = (
            QtCore.Qt.ArrowType.DownArrow if checked else QtCore.Qt.ArrowType.RightArrow
        )
        self.setArrowType(arrow)


class ThinkingBlock(ChatEntry):
    """The model's reasoning: a collapsed header, the text (muted) when opened."""

    toggled = core.Signal(bool)

    def __init__(
        self,
        entry_id: str,
        text: str = "",
        *,
        renderer: MarkdownRenderer | None = None,
        expanded: bool = False,
        translate: Translator | None = None,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(entry_id, parent, translate=translate)
        self.setObjectName("chat_thinking")
        self.streaming = False
        self._started = time.monotonic()
        self._duration: float | None = None
        self._initial_title = True  # "Thinking…" until streamed or finished
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.header = _ToggleHeader(self._tr(THINKING_TEXT), self)
        self.header.setObjectName("chat_thinking_header")
        self.header.setSizePolicy(SP.Maximum, SP.Fixed)
        self.preview = ElidingLabel("", self)
        self.preview.setObjectName("chat_thinking_preview")
        self.preview.setVisible(False)
        row.addWidget(self.header, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        row.addWidget(self.preview, 1)
        layout.addLayout(row)
        # indented by a container: Qt resets the margins of a shown scroll area
        self.body = QtWidgets.QWidget(self)
        self.body.setObjectName("chat_thinking_body")
        body_layout = QtWidgets.QVBoxLayout(self.body)
        body_layout.setContentsMargins(18, 0, 0, 4)
        self.browser = MessageBrowser(self.body, renderer=renderer, translate=translate)
        self.browser.setObjectName("chat_thinking_text")
        body_layout.addWidget(self.browser)
        self.body.setVisible(expanded)
        layout.addWidget(self.body)
        self.header.setChecked(expanded)
        self.header.toggled.connect(self.set_expanded)
        self._update_colors()
        if text:
            self.set_text(text)

    def __repr__(self):
        return f"{type(self).__name__}({self.entry_id!r})"

    def set_text(self, text: str):
        self.browser.set_message_text(text)
        lines = [line for line in text.splitlines() if line.strip()]
        self.preview.set_full_text(lines[-1] if lines else "")

    def get_text(self) -> str:
        return self.browser.get_message_text()

    def set_expanded(self, expanded: bool):
        if self.header.isChecked() != expanded:
            self.header.setChecked(expanded)  # calls back here
            return
        self.body.setVisible(expanded)
        self.preview.setVisible(not expanded and self.streaming)
        self.updateGeometry()
        self.toggled.emit(expanded)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_streaming(self, streaming: bool):
        self.streaming = streaming
        if not streaming and self._duration is None:
            self._duration = time.monotonic() - self._started
        self.preview.setVisible(streaming and not self.is_expanded())
        self._update_title()

    def set_duration(self, seconds: float | None):
        """Set the thinking time shown in the header (None: no time)."""
        self._duration = seconds
        self._update_title()

    def _update_title(self):
        self._initial_title = False
        if self.streaming:
            title = self._tr(THINKING_TEXT)
        elif self._duration is None or self._duration < 1:
            title = self._tr(THOUGHT_TEXT)
        else:
            title = self._tr(THOUGHT_FOR_TEXT, seconds=round(self._duration))
        self.header.setText(title)

    def retranslate(self):
        if self._initial_title:
            self.header.setText(self._tr(THINKING_TEXT))
        else:
            self._update_title()
        self.browser.retranslate()

    def _update_colors(self):
        muted = blend(self._base(), self._text_color(), 0.6)
        for widget in (self.header, self.preview):
            palette = widget.palette()
            palette.setColor(CR.WindowText, muted)
            palette.setColor(CR.ButtonText, muted)
            widget.setPalette(palette)
        self.browser.set_text_color(muted)

    def changeEvent(self, event: QtCore.QEvent):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange:
            self._update_colors()

    def to_markdown(self) -> str:
        quoted = "\n".join(f"> {line}" for line in self.get_text().splitlines())
        return f"*{self.header.text()}*\n\n{quoted}"
