import logging
import os
import pathlib
from typing import TYPE_CHECKING, cast

from prettyqt import core, widgets
from prettyqt.gui.action import Action
from prettyqt.utils import helpers


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)


class FileTree(widgets.TreeView):
    def __init__(self, *args, filters: list[str] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        # The mode comes first, it changes the others.
        names = ("dragDropMode", "dragEnabled", "acceptDrops")
        names += ("defaultDropAction", "showDropIndicator")
        given = {helpers.to_lower_camel(k) for k in kwargs}
        passed = {name: self.property(name) for name in names if name in given}
        self.setup_dragdrop_move()
        for name, value in passed.items():
            self.setProperty(name, value)
        self._model = widgets.FileSystemModel()
        self._model.resolve_sym_links(False)
        if filters:
            self._model.set_name_filters(filters, hide=False)
        self.set_model(self._model)
        self._expanded_ids: list[str] = []

    def get_expanded_state(self, root_index: core.ModelIndex | None = None) -> list[str]:
        """Get a list of all expanded paths.

        Can be used to re-expand to the same state.
        """
        root = root_index or self.rootIndex()
        model = self.model()
        self._expanded_ids = []

        def _save_expanded_on_level(index: core.ModelIndex):
            if not self.isExpanded(index):
                return
            if index.isValid():
                path = model.data(index, self._model.Roles.FilePathRole)
                self._expanded_ids.append(path)
            for i in range(model.rowCount(index)):
                val = model.index(i, 0, index)
                _save_expanded_on_level(val)

        for i in range(model.rowCount(root)):
            _save_expanded_on_level(model.index(i, 0, root))
        return self._expanded_ids

    def set_expanded_state(
        self, state: list[str], root_index: core.ModelIndex | None = None
    ):
        """Set all indexes which correspond to given paths to expanded.

        A path is expanded when its parent is the root or expanded itself (like
        `get_expanded_state()` returns them). Paths which no longer exist or lie
        outside the root are skipped. Works before the folders are listed.
        """
        root = root_index or self.rootIndex()
        model = self.model()
        self._expanded_ids = state
        role = self._model.Roles.FilePathRole
        expanded: set[str] = set()
        with self.updates_off():
            # parents sort before their children
            for path in sorted(set(state), key=len):
                index = self._model.index(path)  # no listing needed
                if model is not self._model:
                    index = self.proxifier.map_from(index, self._model)
                if not isinstance(index, core.QModelIndex) or not index.isValid():
                    continue
                parent = index.parent()
                if parent != root and parent.data(role) not in expanded:
                    continue
                self.setExpanded(index, True)
                expanded.add(index.data(role))

    def set_root_path(self, path: datatypes.PathType):
        """Set tree rootpath to given path.

        Raises:
            FileNotFoundError: The path does not exist (the root stays unchanged).
        """
        path = os.fspath(path)
        if not pathlib.Path(path).exists():
            msg = f"No such file or directory: {path!r}"
            raise FileNotFoundError(msg)
        self._model.set_root_path(path)
        index = self._model.index(path)
        if self.model() is not self._model:  # proxies on top: a root of the view model
            index = cast("core.ModelIndex", self.proxifier.map_from(index, self._model))
        self.setRootIndex(index)


class BreadCrumbsToolBar(widgets.ToolBar):
    path_clicked = core.Signal(pathlib.Path)

    def set_breadcrumbs(self, path: datatypes.PathType):
        self.clear()
        path = pathlib.Path(path)
        logger.info("Setting breadrumbs to %s", path)
        if path.parents:
            action = self.add_action(
                text=str(path.parents[-1]), callback=self._on_button_clicked
            )
            action.setData(path.parents[-1])
        for p in reversed(path.parents[:-1]):
            action = self.add_action(text=p.name, callback=self._on_button_clicked)
            action.setData(p)
        if path.is_dir():
            action = self.add_action(text=path.name, callback=self._on_button_clicked)
            action.setData(path)

    def _on_button_clicked(self, button):
        if action := self.get_sender(Action):
            path = action.data()
            self.path_clicked.emit(path)


class FileExplorer(widgets.Widget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._file_edit = widgets.LineEdit()
        self._file_tree = FileTree(self)
        self.tool_bar = BreadCrumbsToolBar(self)

        self._file_tree.selectionModel().currentRowChanged.connect(
            self._on_current_changed
        )
        self.tool_bar.path_clicked.connect(self._on_breadcrumbs_clicked)
        self._file_edit.value_changed.connect(self._update_root)

        with widgets.VBoxLayout(self) as layout:
            layout.addWidget(self.tool_bar)
            # layout.addWidget(self._file_edit)
            layout.addWidget(self._file_tree)
        # self._update_root(curpath)

    def _on_breadcrumbs_clicked(self, path: pathlib.Path):
        model = cast("widgets.FileSystemModel", self._file_tree.model())
        index = model.index(str(path))
        self._file_tree.set_current_index(index)

    def _on_current_changed(self, new, _):
        if (model := new.model()) is not None:
            path = new.data(model.Roles.FilePathRole)
            self.tool_bar.set_breadcrumbs(path)

    def _update_root(self, path: os.PathLike[str]):
        if pathlib.Path(path).exists():
            self._file_tree.set_root_path(os.fspath(path))


if __name__ == "__main__":
    app = widgets.app()
    w = FileTree()
    w.set_root_path("C:/")
    w.show()
    app.exec()
    print(w.get_expanded_state())
