import collections
import contextlib
import logging
import pathlib
from typing import TYPE_CHECKING
import weakref

from prettyqt import constants, core, gui, itemmodels, widgets
from prettyqt.utils import colors


if TYPE_CHECKING:
    from collections.abc import Iterable

    from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)

COMMANDS = collections.defaultdict(list)

PALETTE_KEYS = frozenset({
    constants.Key.Key_Escape,
    constants.Key.Key_Return,
    constants.Key.Key_Enter,
    constants.Key.Key_Up,
    constants.Key.Key_Down,
})


class CommandGroup:
    def __init__(self, group_name: str):
        self.group_name = group_name

    def register(
        self, text: str, icon: datatypes.IconType | None = None, shortcut: str = ""
    ):
        def decorator(fn):
            COMMANDS[self.group_name].append((text, icon, shortcut, fn))
            return fn

        return decorator


class CommandTable(widgets.TableView):
    """TableView showing a Command Palette."""

    action_clicked = core.Signal(int)
    """A row was clicked: its row in the palette's actions (the source model).

    The row does not depend on the search term or the sorting, so
    `palette.get_actions()[row]` is the clicked action.
    """

    def __init__(self, parent: widgets.Widget | None = None) -> None:
        super().__init__(
            parent,
            selection_mode="single",
            selection_behavior="rows",
            sorting_enabled=True,
        )
        # self.set_cursor("pointing_hand")
        self._model = itemmodels.ActionsModel([], parent=self)
        self._proxy = itemmodels.FuzzyFilterProxyModel(
            filter_key_column=0, invalidated=self.select_first_row
        )
        self._proxy.set_filter_case_sensitive(False)
        # self._proxy.set_sort_role(constants.SORT_ROLE)
        self._proxy.setSourceModel(self._model)
        self.setModel(self._proxy)
        self.h_header.hide()
        self.v_header.hide()
        for col in range(3, self._model.columnCount()):
            self.setColumnHidden(col, True)
        resize_mode = widgets.QHeaderView.ResizeMode
        self.h_header.setSectionResizeMode(0, resize_mode.Interactive)
        self.h_header.setSectionResizeMode(1, resize_mode.Stretch)
        self.h_header.setSectionResizeMode(2, resize_mode.ResizeToContents)
        self.setColumnWidth(0, 220)
        self.clicked.connect(self._on_clicked)  # left button only
        self._watched_actions: weakref.WeakSet[gui.QAction] = weakref.WeakSet()
        self.set_delegate("html", column=0)
        self._proxy.set_match_color("#468cc6")
        self.setShowGrid(False)

    @core.Property(gui.QColor)
    def matchColor(self) -> gui.QColor:
        return self._proxy.get_match_color()

    @matchColor.setter
    def matchColor(self, color: gui.QColor):
        self._proxy.set_match_color(color)

    def _on_clicked(self, index: core.ModelIndex) -> None:
        if not index.isValid():
            return
        data = index.data(self._model.ExtraRoles.TreeItemRole)
        # emit the row in the actions model, not in the filtered / sorted proxy
        source = index
        while source.model() is not self._model:
            model = source.model()
            if not isinstance(model, core.QAbstractProxyModel):
                return
            source = model.mapToSource(source)
        self.action_clicked.emit(source.row())
        if data is not None:
            data.trigger()

    def watch_actions(self, actions: Iterable[gui.QAction]):
        """Remove the rows of these actions when the actions get deleted."""
        table_ref = weakref.ref(self)  # the actions must not keep the table alive
        for action in actions:
            if action in self._watched_actions:
                continue
            self._watched_actions.add(action)
            action_ref = weakref.ref(action)

            def _on_destroyed(*_, action_ref=action_ref):
                table = table_ref()
                action = action_ref()
                if table is not None and action is not None:
                    with contextlib.suppress(RuntimeError):  # table deleted, too
                        table._remove_action(action)

            action.destroyed.connect(_on_destroyed)

    def _remove_action(self, action: gui.QAction):
        # the action is half destroyed: no call into it, only compare the wrapper
        self._watched_actions.discard(action)
        rows = [row for row, item in enumerate(self._model.items) if item is action]
        self._model.remove_items(rows)

    def execute_focused(self):
        """Trigger the action of the current row."""
        action = self.current_data(role=self._model.ExtraRoles.TreeItemRole)
        if action is not None:
            action.trigger()


class CommandPalette(widgets.Widget):
    """A Qt command palette widget."""

    def __init__(self, parent: widgets.QWidget | None = None):
        super().__init__(parent=parent)
        self.setWindowFlags(
            constants.WindowType.WindowStaysOnTopHint
            | constants.WindowType.FramelessWindowHint
            # | constants.WindowType.ToolTip
        )
        self.setAutoFillBackground(True)
        self.setAttribute(constants.WidgetAttribute.WA_StyledBackground, True)
        self.set_focus_policy("strong")
        self.setMinimumWidth(420)
        self._line = widgets.LineEdit()
        self.setFocusProxy(self._line)
        self._table = CommandTable()
        # self._line.value_changed.connect(self._table.select_first_row)
        self._line.value_changed.connect(self._table._proxy.set_search_term)
        self._table.action_clicked.connect(self.hide)
        layout = self.set_layout("vertical")
        layout.addWidget(self._line)
        layout.addWidget(self._table)
        self.add_shortcut("Ctrl+P", callback=self.close)
        self._line.installEventFilter(self)

        # self._line.textChanged.connect(self._on_text_changed)
        # self._table.action_clicked.connect(self._on_action_clicked)
        # self._line.editingFinished.connect(self.hide)

    def eventFilter(self, source: core.QObject, e: core.QEvent) -> bool:
        # Unhandled events: plain False (what QObject.eventFilter returns), no call
        # into the base: while the palette is being destroyed its line edit still
        # sends events here (focus / hide on Windows) and the wrapper is gone.
        if (
            source != self._line
            or e.type()
            not in (core.QEvent.Type.KeyPress, core.QEvent.Type.ShortcutOverride)
            or not isinstance(e, gui.QKeyEvent)
        ):
            return False
        if (
            e.modifiers()
            not in (
                constants.KeyboardModifier.NoModifier,
                constants.KeyboardModifier.KeypadModifier,
            )
            or e.key() not in PALETTE_KEYS
        ):
            return False
        if e.type() == core.QEvent.Type.ShortcutOverride:
            # Qt tries shortcuts before the key press: claim the palette's keys, so
            # window-level shortcuts on Esc / Enter / arrows don't steal them.
            if not self.isVisible():
                return False
            e.accept()
            return True
        self._handle_key(e.key())
        return True

    def _handle_key(self, key: int):
        match key:
            case constants.Key.Key_Escape:
                self.hide()
            case constants.Key.Key_Return | constants.Key.Key_Enter:
                self.hide()
                self._table.execute_focused()
            case constants.Key.Key_Up:
                self._table.move_row_selection(-1)
            case constants.Key.Key_Down:
                self._table.move_row_selection(1)

    def populate_from_widget(self, widget: widgets.QWidget):
        self.add_actions(widget.actions())
        if not callable(widget.parent):
            return
        obj: core.QObject | None = widget
        while (obj := obj.parent()) is not None:
            if isinstance(obj, widgets.QWidget):
                self.add_actions(obj.actions())

    def add_path_actions(self, path):
        path = pathlib.Path(path)
        actions = [gui.Action(str(p)) for p in path.rglob("*") if p.is_file()]
        self.add_actions(actions)

    def match_color(self) -> str:
        """The color used for the matched characters."""
        return self._table._proxy.get_match_color().name()

    def set_match_color(self, color: datatypes.ColorType):
        """Set the color used for the matched characters."""
        self._table._proxy.set_match_color(colors.get_color(color))

    def install_to(self, parent: widgets.QWidget):
        self.setParent(parent, constants.WindowType.SubWindow)
        self.hide()

    # def focusOutEvent(self, a0: gui.QFocusEvent) -> None:
    #     self.hide()
    #     return super().focusOutEvent(a0)

    def add_actions(self, actions: Iterable[gui.QAction]):
        """Append actions to the palette."""
        actions = self._table._model.add_items(actions)
        self._table.watch_actions(actions)

    def set_actions(self, actions: Iterable[gui.QAction]):
        """Replace all actions of the palette (also refreshes changed action texts)."""
        actions = list(actions)
        self._table._model.set_list(actions)
        self._table.watch_actions(actions)

    def get_actions(self) -> list[gui.QAction]:
        """Return the actions of the palette."""
        return list(self._table._model.items)

    def clear(self):
        """Remove all actions from the palette."""
        self.set_actions([])

    def show(self):
        self._line.setText("")
        parent = self.parentWidget()
        if parent is not None and self.windowType() == constants.WindowType.SubWindow:
            width = min(680, max(420, parent.width() - 80))
            height = min(380, max(240, parent.height() - 120))
            x = max(12, (parent.width() - width) // 2)
            y = max(36, int(parent.height() * 0.12))
            self.setGeometry(x, y, width, height)
        else:
            self.resize(1000, 300)
            self.position_on("screen")
        super().show()
        self.raise_()
        self._line.setFocus()
        # Return runs the first entry, the arrow keys move from there
        self._table.select_first_row()


if __name__ == "__main__":
    import random
    import string

    app = widgets.app()
    window = widgets.MainWindow()
    window.setCentralWidget(widgets.Label("Press Ctrl+P"))
    window.add_action(text="MainWindowAction", parent=window, triggered=window.close)
    pal = CommandPalette()
    window.add_shortcut("Ctrl+P", callback=pal.show)
    actions = [
        gui.Action(
            text="super duper action",
            shortcut="Ctrl+A",
            tool_tip="some Tooltip text",
            icon="mdi.folder",
            triggered=lambda: print("test"),
        ),
        gui.Action(
            text="this is an action",
            shortcut="Ctrl+B",
            tool_tip="Tooltip",
            icon="mdi.folder-outline",
            checked=True,
            checkable=True,
        ),
        gui.Action(
            text="another one P",
            shortcut="Ctrl+Alt+A",
            tool_tip="Some longer tooltiPpp",
            icon="mdi.folder",
        ),
        gui.Action(
            text="another onpe P",
            shortcut="Ctrl+Alt+A",
            tool_tip="Some longer tooltiPpp",
            icon="mdi.folder",
        ),
        gui.Action(text="a", shortcut="Ctrl+A", tool_tip="Tooltip", icon="mdi.folder"),
    ]
    pal.populate_from_widget(window)
    pal.add_actions(actions)
    for _ in range(1000):
        label = "".join(random.choices(string.ascii_uppercase, k=10))
        pal.add_actions([gui.Action(text=label)])
    window.show()
    with app.debug_mode():
        app.exec()
