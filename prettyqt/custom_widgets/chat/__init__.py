"""Chat widgets: a conversation view, an input area and both combined.

Generic (no agent framework, no model): a backend feeds the view through ids
(`add_message`, `append_text`, `finish`, `add_tool_call`, `add_card`, ...).
Markdown is rendered with comrak when installed (extra `markdown`), else with Qt's
own parser; see `markdownrenderer`.
"""

from .markdownrenderer import (
    ComrakRenderer,
    MarkdownRenderer,
    QtMarkdownRenderer,
    RenderTheme,
    get_default_renderer,
)
from .chatentries import (
    ChatEntry,
    ChatMessageWidget,
    MessageBrowser,
    RoleStr,
    ThinkingBlock,
)
from .chatcards import (
    ChatCard,
    PermissionCard,
    PermissionOption,
    PlanCard,
    PlanItem,
    ToolCallCard,
    ToolStatusStr,
)
from .chatview import ChatView
from .chatinput import ChatInput
from .chatwidget import ChatWidget

__all__ = [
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
    "get_default_renderer",
]
