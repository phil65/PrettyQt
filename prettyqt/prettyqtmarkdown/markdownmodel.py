import logging
from typing import TYPE_CHECKING, ClassVar

import mknodes

from prettyqt import constants, itemmodels
from prettyqt.utils import helpers


if TYPE_CHECKING:
    from prettyqt import core


logger = logging.getLogger(__name__)


class MkNodesModel(itemmodels.TreeModel):
    """An ItemModel for displaying a mknodes tree."""

    HEADER: ClassVar = ["Repr", "Type", "Files"]

    class Roles:
        MarkdownRole = constants.USER_ROLE + 5325

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        match orientation, role, section:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE, _:
                return self.HEADER[section]
        return None

    def columnCount(self, index: core.ModelIndex | None = None) -> int:
        return len(self.HEADER)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        node = self.data_by_index(index).obj
        match role, index.column():
            case constants.DISPLAY_ROLE, 0:
                match node:
                    case mknodes.MkNav():
                        return f"{node.title}/"
                    case mknodes.MkPage():
                        return node.path
                    case _:
                        return repr(node)
            # case constants.DISPLAY_ROLE, 1:
            #     with contextlib.suppress(AttributeError):
            #         return node._to_markdown().count("\n")
            case constants.DISPLAY_ROLE, 1:
                return type(node).__name__
            case constants.DISPLAY_ROLE, 2:
                keys = node.get_resources().keys()
                return ", ".join(keys)
            case self.Roles.MarkdownRole, _:
                return node.to_markdown()

    @staticmethod
    def _children(node) -> list:
        # mknodes 6 has get_children() instead of the children attribute
        if (getter := getattr(node, "get_children", None)) is not None:
            return list(getter())
        return list(getattr(node, "children", []))

    def _fetch_object_children(self, item) -> list[MkNodesModel.TreeItem]:
        return [self.TreeItem(i) for i in self._children(item.obj)]

    def _has_children(self, item) -> bool:
        return len(self._children(item.obj)) > 0


if __name__ == "__main__":
    page = mknodes.MkPage()
    page += mknodes.MkAdmonition("test")
    data = [["1", "c"], ["2", "D"]]
    page += mknodes.MkTable(data=data, columns=["a", "b"])
    page += mknodes.MkDocStrings(helpers, header="DocStrings")
    model = MkNodesModel(page)
    print(page.to_markdown())
