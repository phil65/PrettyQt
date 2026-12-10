import logging
from typing import ClassVar

from prettyqt import constants, core
from prettyqt.qt import QtGui


logger = logging.getLogger(__name__)


class QObjectPropertiesModel(core.AbstractTableModel):
    """Table model showing the meta properties of a QObject, one per row.

    Values are read whenever a cell is painted; the model does not watch the object
    (`QObjectPropertiesTableView` connects the notify signals). Dynamic properties
    are not shown. If the object gets deleted, the values are empty.
    """

    HEADER: ClassVar = [
        "Property name",
        "Value",
        "Type",
        "User property",
        "Readable",
        "Writable",
        "Resettable",
        "Bindable",
        "Designable",
        "Constant",
        "Final",
        "Required",
        "Valid",
        "Stored",
        "Notifier",
        "User Type",
        # "Enumerator",
    ]
    SUPPORTS = core.QObject

    def __init__(self, qobject: core.QObject, **kwargs):
        self._qobject = qobject
        self._props = self._read_properties(qobject)
        super().__init__(**kwargs)

    @staticmethod
    def _read_properties(qobject: core.QObject) -> list[core.MetaProperty]:
        """The object's properties, read once.

        QMetaProperty copies stay valid; PySide6 shares the QMetaObject wrapper of a
        class between its objects and invalidates it when one of them is deleted, so
        a stored metaObject() would raise "already deleted" later (also for other
        objects of the class).
        """
        metaobj = core.MetaObject(qobject.metaObject())
        return [metaobj.get_property(i) for i in range(metaobj.propertyCount())]

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, core.QObject)

    def set_qobject(self, qobject):
        with self.reset_model():
            self._qobject = qobject
            self._props = self._read_properties(qobject)

    def columnCount(self, parent=None) -> int:
        return len(self.HEADER)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ) -> str | None:
        match orientation, role:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE if (
                0 <= section < len(self.HEADER)
            ):
                return self.HEADER[section]
            case constants.VERTICAL, constants.DISPLAY_ROLE if (
                0 <= section < self.rowCount()
            ):
                return str(section)
        return None

    def _read(self, prop: core.MetaProperty):
        try:
            return prop.read(self._qobject)
        except RuntimeError:  # the inspected object was deleted
            return None

    def data(  # noqa: PLR0911
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        prop = self._props[index.row()]
        match role, index.column():
            case constants.BACKGROUND_ROLE, _:
                return QtGui.QColor("lightblue") if prop.isUser() else None
            case constants.DISPLAY_ROLE, 0:
                return prop.name()
            case constants.FONT_ROLE, 0:
                font = QtGui.QFont()
                font.setBold(True)
                return font
            case constants.DISPLAY_ROLE, 1:
                return self.to_display_text(self._read(prop))
            case constants.EDIT_ROLE, 1:
                return self._read(prop)
            case constants.DISPLAY_ROLE, 2:
                return prop.get_meta_type().get_name()
            case constants.FONT_ROLE, 2:
                font = QtGui.QFont()
                font.setItalic(True)
                return font
            case constants.CHECKSTATE_ROLE, 3:
                return self.to_checkstate(prop.isUser())
            case constants.CHECKSTATE_ROLE, 4:
                return self.to_checkstate(prop.isReadable())
            case constants.CHECKSTATE_ROLE, 5:
                return self.to_checkstate(prop.isWritable())
            case constants.CHECKSTATE_ROLE, 6:
                return self.to_checkstate(prop.isResettable())
            case constants.CHECKSTATE_ROLE, 7:
                return self.to_checkstate(prop.isBindable())
            case constants.CHECKSTATE_ROLE, 8:
                return self.to_checkstate(prop.isDesignable())
            case constants.CHECKSTATE_ROLE, 9:
                return self.to_checkstate(prop.isConstant())
            case constants.CHECKSTATE_ROLE, 10:
                return self.to_checkstate(prop.isFinal())
            case constants.CHECKSTATE_ROLE, 11:
                return self.to_checkstate(prop.isRequired())
            case constants.CHECKSTATE_ROLE, 12:
                return self.to_checkstate(prop.isValid())
            case constants.CHECKSTATE_ROLE, 13:
                return self.to_checkstate(prop.isStored())
            case constants.DISPLAY_ROLE, 14:
                notifier = prop.get_notify_signal()
                return "" if notifier is None else notifier.get_name()
            case constants.DISPLAY_ROLE, 15:
                return str(prop.userType())
            # case constants.DISPLAY_ROLE, 8:
            #     enumerator = prop.get_enumerator()
            #     return "" if enumerator is None else enumerator.get_name()
            case constants.USER_ROLE, _:
                return self._read(prop)
        return None

    def setData(
        self,
        index: core.ModelIndex,
        value,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if not index.isValid():
            return False
        prop = self._props[index.row()]
        match role, index.column():
            case (constants.USER_ROLE, _) | (constants.EDIT_ROLE, 1):
                try:
                    if not prop.write(self._qobject, value):
                        return False
                except RuntimeError:  # the inspected object was deleted
                    return False
                self.update_row(index.row())
                return True
        return False

    def rowCount(self, parent: core.QModelIndex | None = None) -> int:
        """Override for AbstractitemModel base method."""
        parent = parent or core.ModelIndex()
        if parent.column() > 0:
            return 0
        return 0 if parent.isValid() else len(self._props)

    def flags(self, index: core.QModelIndex) -> constants.ItemFlag:
        if not index.isValid():
            return super().flags(index)
        prop = self._props[index.row()]
        if index.column() == 1 and prop.isWritable():
            return super().flags(index) | constants.IS_EDITABLE
        return super().flags(index)


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app()
    widget = debugging.example_widget()
    view = widgets.TableView()
    view.set_icon("mdi.folder")
    with app.debug_mode():
        model = QObjectPropertiesModel(widget)
        model.dataChanged.connect(view.repaint)
        view.set_model(model)
        view.set_selection_behavior("rows")
        view.setEditTriggers(view.EditTrigger.AllEditTriggers)
        view.set_delegate("editor", column=1)
        view.show()
        widget.show()
        view.resize(500, 300)
        app.exec()
