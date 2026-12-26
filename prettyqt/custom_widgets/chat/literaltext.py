"""Show text from outside (an agent, a file, a web page) as it is.

Cards and tooltips show texts the user decides on. Three things can hide a part of
them: characters without a glyph (zero width spaces, tags, fillers), characters which
reorder the text around them (the bidirectional controls) and Qt's guess that a text
with a tag is HTML.
"""

import html
import re
import unicodedata


# No glyph, but not in a format / control / separator category.
_BLANK_LETTERS = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0")
_HIDDEN_CATEGORIES = frozenset(("Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp", "Zs"))
_SYMBOL_CATEGORIES = frozenset(("So", "Sk", "Sm"))
_ZERO_WIDTH_JOINER = "\u200d"
_EMOJI_STYLE = "\ufe0f"
_LONG_WORD_RE = re.compile(r"\S{25,}")
_WORD_PART_RE = re.compile(r"(\S{8})(?=\S)")


def _is_hidden(char: str) -> bool:
    return (
        unicodedata.category(char) in _HIDDEN_CATEGORIES
        or char in _BLANK_LETTERS
        or "\u180b" <= char <= "\u180f"  # Mongolian variation selectors
        or "\ufe00" <= char <= "\ufe0f"  # variation selectors
        or "\U000e0000" <= char <= "\U000e0fff"  # tags, variation selectors
    )


def _belongs_to_emoji(text: str, index: int) -> bool:
    """Whether the invisible character at index only joins or styles an emoji."""
    if index == 0:
        return False
    previous = text[index - 1]
    if text[index] == _EMOJI_STYLE:
        return unicodedata.category(previous) in _SYMBOL_CATEGORIES
    if text[index] != _ZERO_WIDTH_JOINER or index + 1 == len(text):
        return False
    if previous == _EMOJI_STYLE:
        return (
            _belongs_to_emoji(text, index - 1)
            and unicodedata.category(text[index + 1]) == "So"
        )
    return (
        unicodedata.category(previous) in ("So", "Sk")
        and unicodedata.category(text[index + 1]) == "So"
    )


def reveal_invisible(text: str, *, one_line: bool = False) -> str:
    r"""Replace invisible and direction-changing characters by their code.

    A zero width space becomes `<U+200B>`, a right-to-left override `<U+202E>`. Line
    breaks and tabs stay (with one_line, they are shown as codes, too), as do the
    characters which join or style emoji.
    """
    text = text.replace("\r\n", "\n")
    kept = " " if one_line else " \n\t"
    if text.isascii() and text.isprintable():
        return text
    return "".join(
        f"<U+{ord(char):04X}>"
        if char not in kept and _is_hidden(char) and not _belongs_to_emoji(text, i)
        else char
        for i, char in enumerate(text)
    )


def label_text(text: str) -> str:
    """Text for a plain text label with word wrap: nothing hidden, nothing cut off.

    A `QLabel` only wraps between words, so long words (paths, URLs, encoded data) get
    places to wrap at.
    """
    return _LONG_WORD_RE.sub(
        lambda match: _WORD_PART_RE.sub("\\1\u200b", match.group()),
        reveal_invisible(text),
    )


def button_text(text: str) -> str:
    """Text for a button: "&" is shown, it does not mark a shortcut."""
    return reveal_invisible(text, one_line=True).replace("&", "&&")


def tooltip_text(text: str) -> str:
    """Text for a tooltip: escaped if Qt could take it for HTML."""
    text = reveal_invisible(text)
    if "<" not in text and "&lt;" not in text:
        return text
    return f'<p style="white-space: pre-wrap">{html.escape(text)}</p>'
