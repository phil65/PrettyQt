"""Chat widgets: a conversation view, an input area and both combined.

Generic (no agent framework, no model): a backend feeds the view through ids
(`add_message`, `append_text`, `finish`, `add_tool_call`, `add_card`, ...).
Markdown is rendered with comrak when installed (extra `markdown`), else with Qt's
own parser; see `markdownrenderer`.

Translation: the widgets take a `translate` function (e.g. `gettext`) for their own
texts; `MESSAGES` lists these msgids, so a host can add them to its catalog.
"""

from .markdownrenderer import (
    COPY_TEXT,
    ComrakRenderer,
    MarkdownRenderer,
    QtMarkdownRenderer,
    RenderTheme,
    get_default_renderer,
)
from .chatentries import (
    ENTRY_MESSAGES,
    ChatEntry,
    ChatMessageWidget,
    MessageBrowser,
    RoleStr,
    ThinkingBlock,
    Translator,
)
from .chatcards import (
    CARD_MESSAGES,
    ChatCard,
    PermissionCard,
    PermissionOption,
    PlanCard,
    PlanItem,
    ToolCallCard,
    ToolStatusStr,
)
from .chatview import JUMP_TEXT, ChatView
from .chatinput import INPUT_MESSAGES, ChatInput
from .chatwidget import WAITING_PLACEHOLDER, ChatWidget

MESSAGES: tuple[str, ...] = tuple(
    dict.fromkeys([
        *ENTRY_MESSAGES,
        *CARD_MESSAGES,
        JUMP_TEXT,
        *INPUT_MESSAGES,
        WAITING_PLACEHOLDER,
        COPY_TEXT,
    ])
)
"""Every fixed text of the chat widgets passed through `translate` (for a catalog)."""

__all__ = [
    "MESSAGES",
    "ChatCard",
    "ChatEntry",
    "ChatInput",
    "ChatMessageWidget",
    "ChatView",
    "ChatWidget",
    "ComrakRenderer",
    "MarkdownRenderer",
    "MessageBrowser",
    "PermissionCard",
    "PermissionOption",
    "PlanCard",
    "PlanItem",
    "QtMarkdownRenderer",
    "RenderTheme",
    "RoleStr",
    "ThinkingBlock",
    "ToolCallCard",
    "ToolStatusStr",
    "Translator",
    "get_default_renderer",
]
