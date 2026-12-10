from typing import TYPE_CHECKING, Any, Literal

from prettyqt import constants, gui, iconprovider
from prettyqt.qt import QtWidgets
from prettyqt.utils import bidict, datatypes, get_repr, listdelegators, serializemixin


if TYPE_CHECKING:
    from collections.abc import Iterator


mod = QtWidgets.QTreeWidgetItem

ChildIndicatorPolicyStr = Literal["show", "dont_show", "dont_show_when_childless"]

CHILD_INDICATOR_POLICY: bidict[ChildIndicatorPolicyStr, mod.ChildIndicatorPolicy] = (
    bidict(
        show=mod.ChildIndicatorPolicy.ShowIndicator,
        dont_show=mod.ChildIndicatorPolicy.DontShowIndicator,
        dont_show_when_childless=mod.ChildIndicatorPolicy.DontShowIndicatorWhenChildless,
    )
)


class TreeWidgetItem(serializemixin.SerializeMixin, QtWidgets.QTreeWidgetItem):
    def __init__(self, *args: Any, **kwargs: Any):
        # PySide6 takes a sequence as the `strings` argument, and a TreeWidgetItem is a
        # sequence of its children: `TreeWidgetItem(parent_item)` stayed an orphan,
        # `TreeWidgetItem(parent_item, ["text"])` raised TypeError and
        # `TreeWidgetItem(parent, after)` ignored `after`. Attach to the parent here
        # instead, the way Qt's constructors do.
        if not args or not isinstance(
            args[0], QtWidgets.QTreeWidgetItem | QtWidgets.QTreeWidget
        ):
            super().__init__(*args, **kwargs)
            return
        parent, *rest = args
        after = None
        if rest and isinstance(rest[0], QtWidgets.QTreeWidgetItem):
            after = rest.pop(0)
        super().__init__(*rest, **kwargs)
        if isinstance(parent, QtWidgets.QTreeWidget):
            parent = parent.invisibleRootItem()
        if after is None:
            parent.addChild(self)
        else:
            parent.insertChild(parent.indexOfChild(after) + 1, self)

    def __repr__(self):
        return get_repr(self)

    def __bool__(self) -> bool:
        # __len__ counts the children; an item without children is still an item.
        return True

    def serialize_fields(self):
        data = [self.data(i, constants.USER_ROLE) for i in range(self.columnCount())]
        return dict(
            text=[self.text(i) for i in range(self.columnCount())],
            tool_tip=[self.toolTip(i) for i in range(self.columnCount())],
            status_tip=[self.statusTip(i) for i in range(self.columnCount())],
            checkstate=[self.get_checkstate(i) for i in range(self.columnCount())],
            icon=[self.get_icon(i) for i in range(self.columnCount())],
            data=data,
        )

    def __iter__(self) -> Iterator[QtWidgets.QTreeWidgetItem]:
        return iter(
            c for i in range(self.childCount()) if (c := self.child(i)) is not None
        )

    def __len__(self):
        return self.childCount()

    def __getitem__(
        self, index: int | slice
    ) -> (
        QtWidgets.QTreeWidgetItem
        | listdelegators.ListDelegator[QtWidgets.QTreeWidgetItem]
    ):
        match index:
            case int():
                item = self.child(index + self.childCount() if index < 0 else index)
                if item is None:
                    raise KeyError(index)
                return item
            case slice():
                ls = [self.child(i) for i in range(self.childCount())[index]]
                return listdelegators.ListDelegator(ls)
            case _:
                raise TypeError(index)

    def __delitem__(self, index: int):
        if self.takeChild(index + self.childCount() if index < 0 else index) is None:
            raise KeyError(index)

    def __add__(self, other: QtWidgets.QTreeWidgetItem) -> TreeWidgetItem:
        self.addChild(other)
        return self

    def setChecked(self, column: int, checked: bool):
        self.setCheckState(
            column,
            constants.CheckState.Checked if checked else constants.CheckState.Unchecked,
        )

    def isChecked(self, col: int) -> bool:
        return self.checkState(col) == constants.CheckState.Checked

    def get_children(
        self, recursive: bool = False
    ) -> listdelegators.ListDelegator[QtWidgets.QTreeWidgetItem]:
        """Get children of this item.

        recursive option is written iteratively to also support original QTreeWidgetItems.
        """
        if not recursive:
            children = [self.child(i) for i in range(self.childCount())]
            return listdelegators.ListDelegator([i for i in children if i is not None])
        results = []
        nodes = [self]
        while nodes:
            items = []
            for node in nodes:
                results.append(node)
                items.extend(node.child(i) for i in range(node.childCount()))
            nodes = items
        return listdelegators.ListDelegator(results[1:])

    def collapse(self, recursive: bool = False):
        if recursive:
            for i in range(self.childCount()):
                if isinstance(child := self.child(i), TreeWidgetItem):
                    child.collapse(True)
        self.setExpanded(False)

    def expand(self, recursive: bool = False):
        self.setExpanded(True)
        if recursive:
            for i in range(self.childCount()):
                if isinstance(child := self.child(i), TreeWidgetItem):
                    child.expand(True)

    def set_size_hint(self, hint: datatypes.SizeType, column: int = 0):
        self.setSizeHint(column, datatypes.to_size(hint))

    def sort_children(self, column: int, descending: bool = False):
        order = constants.DESCENDING if descending else constants.ASCENDING
        self.sortChildren(column, order)

    def set_data(
        self,
        data: Any,
        role: constants.ItemDataRoleStr | constants.ItemDataRole | int,
        column: int = 0,
    ):
        if isinstance(role, str):
            role = constants.ITEM_DATA_ROLE[role]
        super().setData(column, role, data)

    def get_data(
        self,
        role: constants.ItemDataRoleStr | constants.ItemDataRole | int,
        column: int = 0,
    ) -> Any:
        if isinstance(role, str):
            role = constants.ITEM_DATA_ROLE[role]
        return super().data(column, role)

    def set_icon(self, icon: datatypes.IconType, column: int = 0):
        """Set the icon for the action.

        Args:
            icon: icon to use
            column: column
        """
        icon = iconprovider.get_icon(icon)
        self.setIcon(column, icon)

    def get_background(self, column: int = 0) -> gui.Brush:
        return gui.Brush(self.background(column))

    def get_foreground(self, column: int = 0) -> gui.Brush:
        return gui.Brush(self.foreground(column))

    def get_font(self, column: int = 0) -> gui.Font:
        return gui.Font(self.font(column))

    def get_icon(self, column: int = 0) -> gui.Icon | None:
        return None if (icon := self.icon(column)).isNull() else gui.Icon(icon)

    def set_checkstate(
        self, state: constants.CheckStateStr | constants.CheckState, column: int = 0
    ):
        """Set checkstate of the checkbox.

        Args:
            state: checkstate to use
            column: column
        """
        self.setCheckState(column, constants.CHECK_STATE.get_enum_value(state))

    def get_checkstate(self, column: int = 0) -> constants.CheckStateStr:
        """Return checkstate.

        Args:
            column: column

        Returns:
            checkstate
        """
        return constants.CHECK_STATE.inverse[self.checkState(column)]

    def set_child_indicator_policy(
        self, policy: ChildIndicatorPolicyStr | mod.ChildIndicatorPolicy
    ):
        """Set the child indicator policy.

        Args:
            policy: child indicator policy
        """
        self.setChildIndicatorPolicy(CHILD_INDICATOR_POLICY.get_enum_value(policy))

    def get_child_indicator_policy(self) -> ChildIndicatorPolicyStr:
        """Return current child indicator policy.

        Returns:
            child indicator policy
        """
        return CHILD_INDICATOR_POLICY.inverse[self.childIndicatorPolicy()]

    def get_text_alignment(self, column: int) -> constants.AlignmentStr:
        return constants.ALIGNMENTS.inverse[
            constants.AlignmentFlag(self.textAlignment(column))
        ]


if __name__ == "__main__":
    item = TreeWidgetItem()
