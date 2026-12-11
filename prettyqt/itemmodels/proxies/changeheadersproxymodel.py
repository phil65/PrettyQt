from typing import Any

from prettyqt import constants, core


class ChangeHeadersProxyModel(core.IdentityProxyModel):
    """Proxy model for changing the header data (either horizontal or vertical).

    Header data can either be changed by passing a list with same length as source length
    or by passing a dictionary with index as key and new value as value
    (Example: {1: "abc", 3: "def"} changes section 1 to "abc" and section 3 to "def")
    Apart from the regular use case of changing the text, the other roles can be changed,
    too.

    ### Example

    ```py
    table.proxifier.change_headers(
        header=["x", "y", "z"],
        orientation=constants.HORIZONTAL,
        role=constants.DISPLAY_ROLE,
    )
    table.show()
    # or
    model = MyModel()
    proxy = ChangeHeadersProxyModel(
        header=["x", "y", "z"], orientation=constants.VERTICAL
    )
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    ID = "change_headers"
    ICON = "table-headers-eye"

    def __init__(
        self,
        header: list[Any] | dict[int, Any],
        orientation: constants.Orientation
        | constants.OrientationStr = constants.HORIZONTAL,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
        **kwargs,
    ):
        # set before super().__init__: a source_model kwarg calls setSourceModel there
        self._orientation = constants.ORIENTATION.get_enum_value(orientation)
        self._header = header
        self._role = role
        self._layout_sections: (
            list[tuple[core.QPersistentModelIndex | None, int, Any]] | None
        ) = None
        # an exception escaping setSourceModel while Qt sets the source_model
        # property is fatal on PyQt6: check the length here
        for key in ("source_model", "sourceModel"):
            if (model := kwargs.get(key)) is not None:
                self._check_length(model)
        super().__init__(**kwargs)
        self.rowsInserted.connect(self._on_rows_inserted)
        self.rowsRemoved.connect(self._on_rows_removed)
        self.rowsMoved.connect(self._on_rows_moved)
        self.columnsInserted.connect(self._on_columns_inserted)
        self.columnsRemoved.connect(self._on_columns_removed)
        self.columnsMoved.connect(self._on_columns_moved)
        self.layoutAboutToBeChanged.connect(self._before_layout_change)
        self.layoutChanged.connect(self._after_layout_change)

    def _check_length(self, model: core.QAbstractItemModel):
        header_len = (
            model.columnCount()
            if self._orientation == constants.HORIZONTAL
            else model.rowCount()
        )
        if isinstance(self._header, list) and len(self._header) != header_len:
            msg = "header list needs to have the same length as the source header"
            raise ValueError(msg)

    def setSourceModel(self, model):
        if model is not None:
            self._check_length(model)
        super().setSourceModel(model)

    def _is_overridden(self, section: int) -> bool:
        if isinstance(self._header, dict):
            return section in self._header
        return 0 <= section < len(self._header)

    def _section_count(self, orientation: constants.Orientation) -> int:
        if orientation == constants.HORIZONTAL:
            return self.columnCount()
        return self.rowCount()

    def _emit_all_changed(self, orientation: constants.Orientation):
        if count := self._section_count(orientation):
            self.headerDataChanged.emit(orientation, 0, count - 1)

    # the overrides follow their sections when the source inserts, removes or moves
    # top-level rows / columns (a list header becomes a dict then)

    def _remap(self, new_section):
        """Move each override to new_section(section); None drops it."""
        items = (
            self._header.items()
            if isinstance(self._header, dict)
            else enumerate(self._header)
        )
        header = {}
        for section, value in items:
            if (new := new_section(section)) is not None:
                header[new] = value
        self._header = header

    def _on_inserted(self, first: int, last: int):
        count = last - first + 1
        self._remap(lambda s: s + count if s >= first else s)

    def _on_removed(self, first: int, last: int):
        count = last - first + 1

        def new_section(section: int) -> int | None:
            if section < first:
                return section
            if section > last:
                return section - count
            return None

        self._remap(new_section)

    def _on_moved(self, src_parent, start: int, end: int, dst_parent, dest: int):
        match src_parent.isValid(), dst_parent.isValid():
            case False, True:
                self._on_removed(start, end)
                return
            case True, False:
                self._on_inserted(dest, dest + end - start)
                return
            case True, True:
                return
        count = end - start + 1
        new_start = dest if dest < start else dest - count

        def new_section(section: int) -> int:
            if start <= section <= end:
                return new_start + section - start
            if dest <= section < start:
                return section + count
            if end < section < dest:
                return section - count
            return section

        self._remap(new_section)

    def _on_rows_inserted(self, parent: core.ModelIndex, first: int, last: int):
        if self._orientation == constants.VERTICAL and not parent.isValid():
            self._on_inserted(first, last)

    def _on_rows_removed(self, parent: core.ModelIndex, first: int, last: int):
        if self._orientation == constants.VERTICAL and not parent.isValid():
            self._on_removed(first, last)

    def _on_rows_moved(self, parent, start: int, end: int, destination, row: int):
        if self._orientation == constants.VERTICAL:
            self._on_moved(parent, start, end, destination, row)

    def _on_columns_inserted(self, parent: core.ModelIndex, first: int, last: int):
        if self._orientation == constants.HORIZONTAL and not parent.isValid():
            self._on_inserted(first, last)

    def _on_columns_removed(self, parent: core.ModelIndex, first: int, last: int):
        if self._orientation == constants.HORIZONTAL and not parent.isValid():
            self._on_removed(first, last)

    def _on_columns_moved(self, parent, start: int, end: int, destination, column: int):
        if self._orientation == constants.HORIZONTAL:
            self._on_moved(parent, start, end, destination, column)

    def _before_layout_change(self, parents=(), _hint=None):
        """Remember the overridden sections as persistent indexes (e.g. for sorting)."""
        self._layout_sections = None
        if parents and all(parent.isValid() for parent in parents):
            return  # only child rows change
        items = (
            self._header.items()
            if isinstance(self._header, dict)
            else enumerate(self._header)
        )
        sections = []
        for section, value in items:
            index = (
                self.index(0, section)
                if self._orientation == constants.HORIZONTAL
                else self.index(section, 0)
            )
            # no index (e.g. no rows, or out of range): the override keeps its section
            persistent = core.QPersistentModelIndex(index) if index.isValid() else None
            sections.append((persistent, section, value))
        self._layout_sections = sections

    def _after_layout_change(self, *_args):
        if (sections := self._layout_sections) is None:
            return
        self._layout_sections = None
        horizontal = self._orientation == constants.HORIZONTAL
        header = {}
        for persistent, section, value in sections:
            if persistent is None:
                header[section] = value
            elif persistent.isValid():
                header[persistent.column() if horizontal else persistent.row()] = value
        if list(header) != [section for _, section, _ in sections]:  # sections moved
            self._header = header

    def get_header(self) -> list[Any] | dict[int, Any]:
        return self._header

    def set_header(
        self,
        header: list[Any] | dict[int, Any],
        orientation: constants.Orientation | constants.OrientationStr | None = None,
        role: constants.ItemDataRole | None = None,
    ):
        """Set new headers; orientation and role default to the current ones."""
        old_orientation = self._orientation
        self._header = header
        if orientation is not None:
            self._orientation = constants.ORIENTATION.get_enum_value(orientation)
        if role is not None:
            self._role = role
        self._emit_all_changed(old_orientation)
        if self._orientation != old_orientation:
            self._emit_all_changed(self._orientation)

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if (
            orientation == self._orientation
            and role == self._role
            and self._is_overridden(section)
        ):
            return self._header[section]
        source = self.sourceModel()
        if source is None:
            return None
        return source.headerData(section, orientation, role)

    def setHeaderData(
        self,
        section: int,
        orientation: constants.Orientation,
        value: Any,
        role: constants.ItemDataRole = constants.EDIT_ROLE,
    ) -> bool:
        if not 0 <= section < self._section_count(orientation):
            return False
        # like for items, the edit role writes the display role
        if role == constants.EDIT_ROLE and self._role == constants.DISPLAY_ROLE:
            role = constants.DISPLAY_ROLE
        if (
            orientation == self._orientation
            and role == self._role
            and self._is_overridden(section)
        ):
            self._header[section] = value
            self.headerDataChanged.emit(orientation, section, section)
            return True
        return super().setHeaderData(section, orientation, value, role)

    header = core.Property(
        object,
        get_header,
        set_header,
        doc="New headers (dict / list)",
    )


if __name__ == "__main__":
    from prettyqt import gui, widgets

    data = dict(
        a=["abcdedf", "abcdedf", "abcdedf", "abcdedf", "abcdedf", "abcdedfaa"],
        b=[10000000, 2, 3, 4, 5, 6],
        c=[1, 2, 3, 4, 5, 6],
        d=[100000000, 2, 3, 4, 5, 6],
        e=[1000000, 2, 3, 4, 5, 6],
    )
    source_model = gui.StandardItemModel.from_dict(data)
    app = widgets.app()
    table = widgets.TableView()
    model = ChangeHeadersProxyModel(
        {0: constants.ALIGN_RIGHT}, role=constants.ALIGNMENT_ROLE, parent=table
    )
    model.setSourceModel(source_model)
    table.set_model(model)
    table.show()
    with app.debug_mode():
        app.exec()
