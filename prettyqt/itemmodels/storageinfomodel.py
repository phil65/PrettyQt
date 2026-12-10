from collections.abc import Sequence
from typing import ClassVar

from prettyqt import constants, core, itemmodels


class RootPathColumn(itemmodels.ColumnItem):
    name = "Root path"
    doc = "Root path"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.rootPath()


class VolumeNameColumn(itemmodels.ColumnItem):
    name = "Volume name"
    doc = "Volume name"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.name()


class DeviceColumn(itemmodels.ColumnItem):
    name = "Device"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return bytes(item.device().data()).decode()


class FileSystemColumn(itemmodels.ColumnItem):
    name = "File system"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return bytes(item.fileSystemType().data()).decode()


class TotalColumn(itemmodels.ColumnItem):
    name = "Total"
    precision = 2
    fmt: core._locale.DataSizeFormatStr = "iec"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return core.Locale().get_formatted_data_size(
                    item.bytesTotal(), precision=self.precision, fmt=self.fmt
                )
            case constants.SORT_ROLE:
                return item.bytesTotal()


class FreeColumn(itemmodels.ColumnItem):
    name = "Free"
    precision = 2
    fmt: core._locale.DataSizeFormatStr = "iec"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return core.Locale().get_formatted_data_size(
                    item.bytesFree(), precision=self.precision, fmt=self.fmt
                )
            case constants.SORT_ROLE:
                return item.bytesFree()


class AvailableColumn(itemmodels.ColumnItem):
    name = "Available"
    precision = 2
    fmt: core._locale.DataSizeFormatStr = "iec"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return core.Locale().get_formatted_data_size(
                    item.bytesAvailable(), precision=self.precision, fmt=self.fmt
                )
            case constants.SORT_ROLE:
                return item.bytesAvailable()


class ReadyColumn(itemmodels.ColumnItem):
    name = "Is ready"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(item.isReady())
            case constants.SORT_ROLE:
                return item.isReady()


class ReadOnlyColumn(itemmodels.ColumnItem):
    name = "Read-only"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(item.isReadOnly())
            case constants.SORT_ROLE:
                return item.isReadOnly()


class ValidColumn(itemmodels.ColumnItem):
    name = "Valid"

    def get_data(self, item: core.QStorageInfo, role: constants.ItemDataRole):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(item.isValid())
            case constants.SORT_ROLE:
                return item.isValid()


class StorageInfoModel(itemmodels.ColumnTableModel):
    """Model to display a list of core.QStorageInfos."""

    COLUMNS: ClassVar = [
        RootPathColumn,
        VolumeNameColumn,
        DeviceColumn,
        FileSystemColumn,
        TotalColumn,
        FreeColumn,
        AvailableColumn,
        ReadyColumn,
        ReadOnlyColumn,
        ValidColumn,
    ]
    SUPPORTS = Sequence[core.QStorageInfo]

    def __init__(self, volumes: Sequence[core.QStorageInfo], parent=None):
        super().__init__(volumes, self.COLUMNS, parent=parent)

    def refresh(self):
        """Update the storage values of all volumes."""
        for volume in self.items:
            volume.refresh()
        if self.items:
            self.update_all()

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case (core.QStorageInfo(), *_):
                return True
            case _:
                return False


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    view = widgets.TreeView()
    volumes = core.StorageInfo.get_mounted_volumes()
    model = StorageInfoModel(volumes, parent=view)
    view.setModel(model)
    view.resize(640, 480)
    view.set_selection_behavior("rows")
    view.adapt_sizes()
    view.show()
    app.exec()
