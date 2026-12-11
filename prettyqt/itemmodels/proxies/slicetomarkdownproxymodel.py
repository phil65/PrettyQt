import logging
import re
from typing import TYPE_CHECKING

from prettyqt import constants, gui, itemmodels


if TYPE_CHECKING:
    from prettyqt import core


def escaped(text: str, entity_type: str | None = None) -> str:
    """Helper function to escape telegram markup symbols.

    Args:
        text: The text.
        entity_type: For the entity types ``PRE``, ``CODE`` and the link
                     part of ``TEXT_LINKS``, only certain characters need to be escaped.
    """
    if entity_type in ["pre", "code"]:
        escape_chars = r"\`"
    elif entity_type == "text_link":
        escape_chars = r"\)"
    else:
        # backslashes and HTML (<, &) too, the text ends up in markdown with HTML.
        escape_chars = r"\_*[]()~`<>&#+-=|{}.!"

    return re.sub(f"([{re.escape(escape_chars)}])", r"\\\1", text)


logger = logging.getLogger(__name__)

# roles which end up in the markdown text (or have no markdown equivalent):
# None for them inside the slice, every other role passes through.
FOLDED_ROLES = frozenset({
    constants.FONT_ROLE,
    constants.FOREGROUND_ROLE,
    constants.BACKGROUND_ROLE,
    constants.CHECKSTATE_ROLE,
})

# HTML <h{i}> to font px size map
FONT_SIZE_MAP = {1: 34, 2: 30, 3: 24, 4: 20, 5: 18, 6: 16}


class SliceToMarkdownProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model which transforms cell contents to markdown.

    Mainly used for documentation files.
    Inside the slice, the display text is formatted based on the font, foreground
    and check state roles; those roles and the background role return None there.
    All other roles (edit, tooltip, user roles, ...) pass through.
    """

    ID = "to_markdown"
    ICON = "mdi.palette-outline"

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not self.indexer_contains(index):
            return super().data(index, role)
        if role in FOLDED_ROLES:
            return None  # part of the markdown text
        if role != constants.DISPLAY_ROLE:
            return super().data(index, role)
        label = super().data(index, constants.DISPLAY_ROLE)
        checkstate = super().data(index, constants.CHECKSTATE_ROLE)
        # if not label and checkstate is None:
        #     return ""
        label = escaped(str(label) if label is not None else "")
        if label:
            # background = super().data(index, constants.BACKGROUND_ROLE)
            foreground = super().data(index, constants.FOREGROUND_ROLE)
            if isinstance(foreground, gui.QBrush):  # StandardItem.setForeground()
                foreground = foreground.color()
            if isinstance(foreground, gui.QColor):
                label = f'<span style="color:{foreground.name()}">{label}</span>'
            font = super().data(index, constants.FONT_ROLE)
            # anything else than a QFont would raise, fatal in data() on PyQt6.
            if isinstance(font, gui.QFont) and font.bold():
                label = f"**{label}**"
            if isinstance(font, gui.QFont) and font.italic():
                label = f"*{label}*"
        match checkstate:
            case True | constants.CheckState.Checked | 2:
                # :black_square_button:
                label = f"☑ {label}"
            case False | constants.CheckState.Unchecked | 0:
                # :heavy_check_mark:
                label = f"☐ {label}"
        return label

    # def is_using_display_role(self):
    #     return True

    # def use_display_role(self, val: bool):
    #     pass

    # use_display_role = core.Property(bool, is_using_display_role, use_display_role)


if __name__ == "__main__":
    from prettyqt import debugging, itemdelegates, itemmodels, widgets

    app = widgets.app()

    model = itemmodels.QObjectPropertiesModel(app)
    table = widgets.TableView()
    table.set_model(model)
    # table.proxifier[:, :].color_categories()
    font = gui.QFont()
    font.setBold(True)
    table.proxifier[:, :].style(font=font, foreground="red")
    table.proxifier.get_proxy("to_markdown")
    table.set_size_adjust_policy("content")
    table.setWindowTitle("Color values")
    table.set_icon("mdi.palette")
    # table.show()
    table.adjustSize()
    delegate = itemdelegates.MarkdownItemDelegate(mode="commonmark")
    widget = debugging.ProxyComparerWidget(table.model(), delegate=None)

    widget.show()
    with app.debug_mode():
        app.exec()
