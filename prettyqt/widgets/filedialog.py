import os
import pathlib
from typing import TYPE_CHECKING, Literal

from prettyqt import core, widgets
from prettyqt.utils import bidict


if TYPE_CHECKING:
    from prettyqt.utils import datatypes


FileModeStr = Literal["existing_file", "existing_files", "any_file", "directory"]

FILE_MODE: bidict[FileModeStr, widgets.QFileDialog.FileMode] = bidict(
    existing_file=widgets.QFileDialog.FileMode.ExistingFile,
    existing_files=widgets.QFileDialog.FileMode.ExistingFiles,
    any_file=widgets.QFileDialog.FileMode.AnyFile,
    directory=widgets.QFileDialog.FileMode.Directory,
)

LabelStr = Literal["look_in", "filename", "filetype", "accept", "reject"]

LABEL: bidict[LabelStr, widgets.QFileDialog.DialogLabel] = bidict(
    look_in=widgets.QFileDialog.DialogLabel.LookIn,
    filename=widgets.QFileDialog.DialogLabel.FileName,
    filetype=widgets.QFileDialog.DialogLabel.FileType,
    accept=widgets.QFileDialog.DialogLabel.Accept,
    reject=widgets.QFileDialog.DialogLabel.Reject,
)

AcceptModeStr = Literal["save", "open"]

ACCEPT_MODE: bidict[AcceptModeStr, widgets.QFileDialog.AcceptMode] = bidict(
    save=widgets.QFileDialog.AcceptMode.AcceptSave,
    open=widgets.QFileDialog.AcceptMode.AcceptOpen,
)

ViewModeStr = Literal["detail", "list"]

VIEW_MODE: bidict[ViewModeStr, widgets.QFileDialog.ViewMode] = bidict(
    detail=widgets.QFileDialog.ViewMode.Detail, list=widgets.QFileDialog.ViewMode.List
)


class FileDialog(widgets.DialogMixin, widgets.QFileDialog):
    """Dialog that allow users to select files or directories."""

    def __init__(
        self,
        path: datatypes.PathType | None = None,
        mode: AcceptModeStr | None = None,
        caption: str | None = None,
        path_id: str | None = None,
        extension_filter: dict | None = None,
        file_mode: FileModeStr | None = None,
        **kwargs,
    ):
        if mode is not None:
            kwargs["accept_mode"] = mode
        elif "acceptMode" not in kwargs:
            kwargs.setdefault("accept_mode", "open")
        if file_mode is not None:
            kwargs["file_mode"] = file_mode
        elif "fileMode" not in kwargs:
            kwargs.setdefault("file_mode", "existing_files")
        super().__init__(**kwargs)
        if caption is not None:
            self.set_title(caption)
        self.path_id = path_id
        if extension_filter:
            self.set_extension_filter(extension_filter)
        if path_id is not None and path is None:
            settings = core.Settings()
            path = settings.get(path_id, "")
        if path is not None:
            self.set_directory(path)

    def _get_map(self):
        maps = super()._get_map()
        maps |= {
            "acceptMode": ACCEPT_MODE,
            "fileMode": FILE_MODE,
            "viewMode": VIEW_MODE,
        }
        return maps

    def set_accept_mode(self, mode: AcceptModeStr | widgets.QFileDialog.AcceptMode):
        """Set accept mode.

        Args:
            mode: accept mode to use
        """
        self.setAcceptMode(ACCEPT_MODE.get_enum_value(mode))

    def get_accept_mode(self) -> AcceptModeStr:
        """Return accept mode.

        Returns:
            accept mode
        """
        return ACCEPT_MODE.inverse[self.acceptMode()]

    def set_view_mode(self, mode: ViewModeStr | widgets.QFileDialog.ViewMode):
        """Set view mode.

        Args:
            mode: view mode to use
        """
        self.setViewMode(VIEW_MODE.get_enum_value(mode))

    def get_view_mode(self) -> ViewModeStr:
        """Return view mode.

        Returns:
            view mode
        """
        return VIEW_MODE.inverse[self.viewMode()]

    def set_label_text(
        self, label: LabelStr | widgets.QFileDialog.DialogLabel, text: str
    ):
        """Set the label text for button label.

        Args:
            label: button to set text for
            text: text to use
        """
        self.setLabelText(LABEL.get_enum_value(label), text)

    def get_label_text(self, label: LabelStr | widgets.QFileDialog.DialogLabel) -> str:
        """Return label text.

        Returns:
            label text
        """
        return self.labelText(LABEL.get_enum_value(label))

    def get_file_mode(self) -> FileModeStr:
        """Return file mode.

        Returns:
            file mode
        """
        return FILE_MODE.inverse[self.fileMode()]

    def set_file_mode(self, mode: FileModeStr | widgets.QFileDialog.FileMode):
        """Set the file mode of the dialog.

        Args:
            mode: mode to use
        """
        self.setFileMode(FILE_MODE.get_enum_value(mode))

    def selected_files(self) -> list[pathlib.Path]:
        return [pathlib.Path(p) for p in self.selectedFiles()]

    def selected_file(self) -> pathlib.Path | None:
        selected = self.selectedFiles()
        return pathlib.Path(selected[0]) if selected else None

    def choose_folder(self) -> list[pathlib.Path] | None:
        self.set_file_mode("directory")
        return self.choose()

    def open_file(self) -> list[pathlib.Path] | None:
        self.set_file_mode("existing_file")
        return self.choose()

    def choose(self) -> list[pathlib.Path] | None:
        result = self.exec()
        if result != self.DialogCode.Accepted:
            return None
        paths = self.selected_files()
        if self.path_id:
            settings = core.Settings()
            folder_path = paths[0].parent
            settings.setValue(self.path_id, str(folder_path))
        return paths

    def set_extension_filter(self, extension_dict: dict[str, list[str]]):
        """Set filter based on given dictionary.

        dict must contain "'name': ['.ext1', '.ext2']" as key-value pairs

        Args:
            extension_dict: filter dictionary
        """
        items = [
            f"{k} ({' '.join(f'*{ext}' for ext in v)})" for k, v in extension_dict.items()
        ]
        filter_str = ";;".join(items)
        self.setNameFilter(filter_str)

    def get_directory(self) -> pathlib.Path:
        """Return current directory.

        returns current directory level as a Pathlib object

        Returns:
            Pathlib object
        """
        return pathlib.Path(self.directory().absolutePath())

    def set_directory(self, path: datatypes.PathType):
        """Set start directory."""
        path = os.fspath(path)
        self.setDirectory(path)

    def set_filter(self, *filters: core.dir.FilterStr):
        flags = core.dir.FILTERS.merge_flags(filters)
        self.setFilter(flags)

    def get_filter(self) -> list[core.dir.FilterStr]:
        return core.dir.FILTERS.get_list(self.filter())


if __name__ == "__main__":
    app = widgets.app()
    widget = FileDialog()
    widget.show()
    app.exec()
