import contextlib
import enum
import logging
from typing import Literal, cast

from prettyqt import constants, core, gui, itemmodels, widgets
from prettyqt.utils import bidict


logger = logging.getLogger(__name__)


class SectionWidget(widgets.Widget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_layout("vertical", margin=0, spacing=0)
        self.set_margin(0)
        header = widgets.Label(self.windowTitle()).set_bold()
        header.set_point_size(header.font().pointSize() * 2)
        self.box.add(header)
        for i in range(5):
            subitem = widgets.CheckBox(f"sub item {i}")
            self.box.add(subitem)


class ScrollAreaTocModel(itemmodels.TreeModel):
    def __init__(
        self, *args, widget_class: type[widgets.QWidget] = widgets.QWidget, **kwargs
    ):
        self._highlight_font = gui.QFont()
        self._highlight_font.setBold(True)
        self._Class = widget_class
        self._current_widgets: list[widgets.QWidget] = []
        self._header_property = "windowTitle"
        super().__init__(*args, **kwargs)

    def set_highlighted_widgets(self, widgets: list[widgets.QWidget]):
        self._current_widgets = widgets
        self.update_all()

    def columnCount(self, parent=None):
        return 1

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if not index.isValid():
            return None
        widget = self.data_by_index(index).obj
        try:
            widget.objectName()  # raises for a deleted widget
            return self._widget_data(widget, role)
        except RuntimeError:  # deleted: the TOC gets rebuilt on the next event loop
            return None

    def _widget_data(self, widget: widgets.QWidget, role: int):
        match role:
            case constants.DISPLAY_ROLE if widget in self._current_widgets:
                return f"> {widget.property(self._header_property)}"
            case constants.DISPLAY_ROLE:
                return widget.property(self._header_property)
            case constants.DECORATION_ROLE:
                return widget.windowIcon()
            case constants.USER_ROLE:
                return widget
            case constants.FONT_ROLE if widget in self._current_widgets:
                # if not index.parent().isValid():
                return self._highlight_font

    def _fetch_object_children(
        self, item: ScrollAreaTocModel.TreeItem
    ) -> list[ScrollAreaTocModel.TreeItem]:
        flag = constants.FindChildOption.FindDirectChildrenOnly
        children = item.obj.findChildren(self._Class, None, flag)
        children = [i for i in children if i.property(self.header_property)]
        return [self.TreeItem(obj=i) for i in children]

    def _has_children(self, item: ScrollAreaTocModel.TreeItem) -> bool:
        flag = constants.FindChildOption.FindDirectChildrenOnly
        children = item.obj.findChildren(self._Class, None, flag)
        children = [i for i in children if i.property(self.header_property)]
        return bool(children)

    def set_highlight_font(self, font: gui.QFont):
        self._highlight_font = font

    def get_highlight_font(self) -> gui.QFont:
        return self._highlight_font

    def set_header_property(self, prop: str):
        self._header_property = prop

    def get_header_property(self) -> str:
        return self._header_property

    highlight_font = core.Property(
        gui.QFont,
        get_highlight_font,
        set_highlight_font,
        doc="Font to use for highlighting",
    )
    header_property = core.Property(
        str,
        get_header_property,
        set_header_property,
        doc="Property to use for the list labels",
    )


class ScrollMode(enum.Enum):
    Single = 1
    Multi = 2
    HeadersOnly = 4


ScrollModeStr = Literal["single", "multi", "headers_only"]

SCROLL_MODE: bidict[ScrollModeStr, ScrollMode] = bidict(
    single=ScrollMode.Single, multi=ScrollMode.Multi, headers_only=ScrollMode.HeadersOnly
)


class ScrollAreaTocWidget(widgets.TreeView):
    section_changed = core.Signal()

    ScrollMode = ScrollMode
    core.Enum(ScrollMode)

    def __init__(
        self,
        scrollarea: widgets.ScrollArea,
        orientation: (
            constants.Orientation | constants.OrientationStr
        ) = constants.VERTICAL,
        widget_class: type[widgets.QWidget] = widgets.QWidget,
        **kwargs,
    ) -> None:
        """A TreeView which can show a Table-of-contents list based on a given ScrollArea.

        With default settings, it will scan the widgets contained in the scrollArea for
         a windowTitle.
        These widgets will be shown in the TreeView, and the TreeView selection will be
        synced to what is currently visible in the ScrollArea.
        This basically emulates the behaviour of many websites
        (like the [Qt Website][https://doc.qt.io/qt-6/supported-platforms.html])
        or from VS code settings.

        You can set up the Toc Tree by passing a ScrollArea instance:

        ```py
        widget = widgets.Widget()
        layout = widget.set_layout("horizontal")
        scrollarea = widgets.ScrollArea()
        # add some widgets to the ScrollArea here
        # ...
        toc = ScrollAreaTocWidget(scrollarea)
        layout.add(toc)
        layout.add(scrollarea)
        ```

        The Toc tree can be configured to use other properties for populating
        than windowTitle.
        You can also set a widget class filter if you only want a specific widget
        class to be shown.

        The widget supports 3 different scroll modes:

        1) Single: Only one row in the Tree will be highlighted. (the one which equals
        the topmost one from the scrollArea; at the end of the scroll range the last
        visible one, so the last sections can become current as well)
        2) Multi: All rows which equal to visible widgets in the ScrollArea will be shown.
        3) HeadersOnly: like Single, but only highlights top-level widgets from the
                        ScrollArea.

        There are also two different expand modes to choose from:

        1) ExpandAll: All subsections are always expanded.
        2) on_focus: Only the section containing the focused item is expanded.

        This widget is used by [ConfigWidget](ConfigWidget.md).
        """
        # TODO: not sure if parent should always equal scrollarea..."""
        self._WidgetClass = widget_class
        self._scroll_mode = ScrollMode.Single
        self._always_expanded = False
        # the highlighted state applied last (mode, widgets): None forces an update
        self._last_visible: tuple[ScrollMode, list[widgets.QWidget]] | None = None
        self.scrollarea = scrollarea
        self._watched: list[widgets.QWidget] = []
        self._scrollbar: widgets.QScrollBar | None = None
        self._toc_model: ScrollAreaTocModel | None = None
        self.proxy: core.SortFilterProxyModel | None = None
        super().__init__(scrollarea, **kwargs)
        # sections added or removed: rebuild once the changes are done
        self._rebuild_timer = core.Timer(self, single_shot=True, interval=0)
        self._rebuild_timer.timeout.connect(self._rebuild)
        self._orientation = constants.ORIENTATION.get_enum_value(orientation)
        self.setFixedWidth(200)
        self.h_header.hide()
        self.h_header.setStretchLastSection(True)
        self.setAlternatingRowColors(False)
        self.setRootIsDecorated(False)
        # self.setStyleSheet(
        #     """::item:hover {background: transparent; border-color:transparent}
        #     ::item:selected { border-color:transparent;
        #     border-style:outset; border-width:2px; color:black; }"""
        # )
        self.set_widget(scrollarea)

    def _get_map(self):
        maps = super()._get_map()
        maps |= {"scrollMode": SCROLL_MODE}
        return maps

    def showEvent(self, event):
        super().showEvent(event)
        self._on_scroll()

    # @classmethod
    # def setup_example(cls):
    #     scrollarea = widgets.ScrollArea()
    #     w = widgets.Widget()
    #     scrollarea.set_widget(w)
    #     return cls(scrollarea)

    def set_widget(self, widget: widgets.ScrollArea):
        """Set the ScrollArea widget to follow.

        The TOC stops following the previous ScrollArea; the model and the proxy
        created for it are deleted.
        """
        if (inner := widget.widget()) is None:
            msg = "No widget set on ScrollArea."
            raise RuntimeError(msg)
        old_model, old_proxy = self._toc_model, self.proxy
        self._follow_scrollbar(widget)
        self.scrollarea = widget
        model = ScrollAreaTocModel(
            inner,
            show_root=True,
            parent=self,
            widget_class=self._WidgetClass,
        )
        self._toc_model = model
        self.set_model(model)
        self.proxy = self.proxifier.set_sort_filter_proxy(
            recursive_filtering_enabled=True
        )
        self.proxy.set_filter_case_sensitive(False)
        self.show_root(False)
        self.selectionModel().currentRowChanged.connect(self._on_current_change)
        self.selectionModel().selectionChanged.connect(self._on_selection_change)
        # if self._always_expanded:
        self.expandAll()
        self._watch_sections()
        self._last_visible = None
        for obj in (old_proxy, old_model):
            # the view may have released (deleted) it already
            with contextlib.suppress(RuntimeError):
                if obj is not None:
                    obj.deleteLater()
        if self.isVisible():
            self._on_scroll()

    def _follow_scrollbar(self, area: widgets.ScrollArea):
        """Follow the scrollbar of given area (and no other one)."""
        if self._scrollbar is not None:
            with contextlib.suppress(RuntimeError, TypeError):
                self._scrollbar.valueChanged.disconnect(self._on_scroll)
        is_vertical = self._orientation == constants.VERTICAL
        self._scrollbar = area.v_scrollbar if is_vertical else area.h_scrollbar
        self._scrollbar.valueChanged.connect(self._on_scroll)

    def _is_scrolled_to_end(self) -> bool:
        bar = self._scrollbar
        return (
            bar is not None
            and bar.maximum() > bar.minimum()
            and bar.value() >= bar.maximum()
        )

    def _watch_sections(self):
        """Install the event filter on the inner widget and on every listed section."""
        for widget in self._watched:
            with contextlib.suppress(RuntimeError):
                widget.removeEventFilter(self)
        self._watched = []
        if (inner := self.scrollarea.widget()) is None:
            return
        model = self.model()
        watched = [inner]
        pending = [self.rootIndex()]
        while pending:
            parent = pending.pop()
            for row in range(model.rowCount(parent)):
                index = model.index(row, 0, parent)
                if (widget := index.data(constants.USER_ROLE)) is not None:
                    watched.append(widget)
                pending.append(index)
        for widget in watched:
            widget.installEventFilter(self)
        self._watched = watched

    def _rebuild(self):
        """Read the sections again (after children were added or removed)."""
        source_model = self.get_model(skip_proxies=True)
        if not isinstance(source_model, ScrollAreaTocModel):
            return
        if (inner := self.scrollarea.widget()) is None:
            return
        source_model.set_root_item(inner)
        self.show_root(False)
        self.expandAll()
        self._watch_sections()
        self._last_visible = None
        self._on_scroll()

    def _on_current_change(self, new, old):
        if self.model() is None:
            return
        widget = self.model().data(new, role=constants.USER_ROLE)
        if widget is None:  # no current entry
            return
        # chosen by the user: the next scroll has to update the TOC again
        self._last_visible = None
        is_vertical = self._orientation == constants.VERTICAL
        area = self.scrollarea
        scrollbar = area.v_scrollbar if is_vertical else area.h_scrollbar
        with self.signal_blocked(scrollbar.valueChanged, self._on_scroll):
            area.scroll_to_bottom()
            area.ensureWidgetVisible(widget, 10, 10)

    def _on_selection_change(self, new, old):
        if self.model() is None:
            return
        selected_widgets = [i.data(constants.USER_ROLE) for i in self.selected_indexes()]
        source_model = self.get_model(skip_proxies=True)
        if isinstance(source_model, ScrollAreaTocModel):
            source_model.set_highlighted_widgets(selected_widgets)

    def _on_scroll(self):
        model = cast("core.AbstractItemModel | None", self.model())
        if model is None:
            return
        visible_widgets = self.scrollarea.get_visible_widgets(typ=self._WidgetClass)
        if not visible_widgets:
            return
        mode = self.get_scroll_mode()
        match mode:
            case "multi":
                indexes = model.search_tree(visible_widgets, role=constants.USER_ROLE)
                # highlight when no children or when first child is visible.
                targets = [
                    index
                    for index in indexes
                    if not (children := model.get_child_indexes(index))
                    or children[0] in indexes
                ]
            case "headers_only":
                indexes = model.search_tree(
                    visible_widgets, role=constants.USER_ROLE, max_results=1
                )
                targets = list(indexes)
            case "single":
                indexes = model.search_tree(visible_widgets, role=constants.USER_ROLE)
                targets = [self._get_single_target(indexes)] if indexes else []
            case _:
                raise ValueError(self._scroll_mode)
        # skip when the same entries are highlighted already (no flicker while
        # scrolling inside a section); the targets, not the visible widgets, decide
        # (multi mode also expands every visible entry)
        shown = indexes if mode == "multi" else targets
        state = (self._scroll_mode, [i.data(constants.USER_ROLE) for i in shown])
        if state == self._last_visible:
            return
        self._last_visible = state
        sig = self.selectionModel().currentRowChanged
        with self.signal_blocked(sig, self._on_current_change):
            self.select_index(None)
            if not self._always_expanded:
                self.collapseAll()
            if mode == "multi":
                for index in targets:
                    self.select_index(index, clear=False)
                if indexes:
                    self.set_expanded(indexes)
                    self.scroll_to(indexes[0])
                    self.scroll_to(indexes[-1])
            elif targets:
                model.fetchMore(targets[0])
                self.set_current_index(targets[0])
                self.scroll_to(targets[0])

    def _get_single_target(self, indexes: list[core.ModelIndex]) -> core.ModelIndex:
        """The entry for single mode: the section nearest to the top.

        At the end of the scroll range the last visible section: the last sections
        could never reach the top.
        """
        viewport = self.scrollarea.viewport()

        def top(index: core.ModelIndex) -> int:
            widget = index.data(constants.USER_ROLE)
            return widget.mapTo(viewport, core.QPoint(0, 0)).y()

        if self._is_scrolled_to_end():
            # the lowest section; on a tie the later (nested) one
            return max(enumerate(indexes), key=lambda pair: (top(pair[1]), pair[0]))[1]
        return min(indexes, key=lambda index: abs(top(index)))

    def wheelEvent(self, e):
        self.scrollarea.wheelEvent(e)

    def eventFilter(self, source: core.QObject, event: core.QEvent) -> bool:
        match event.type():
            case core.Event.Type.ChildAdded if source in self._watched:
                if isinstance(event, core.QChildEvent) and event.child().isWidgetType():
                    self._rebuild_timer.start()
                return False
            case core.Event.Type.ChildRemoved if source in self._watched:
                # the child may be half destroyed: don't look at it
                self._rebuild_timer.start()
                return False
        return super().eventFilter(source, event)

    def _scrollMode(self) -> ScrollMode:
        return self._scroll_mode

    def get_scroll_mode(self) -> ScrollModeStr:
        return SCROLL_MODE.inverse[self._scrollMode()]

    def set_scroll_mode(self, mode: ScrollMode | ScrollModeStr):
        self._scroll_mode = SCROLL_MODE.get_enum_value(mode)
        self._last_visible = None

    def is_always_expanded(self) -> bool:
        return self._always_expanded

    def set_always_expanded(self, always_expanded: bool):
        self._always_expanded = always_expanded
        self._last_visible = None

    scrollMode = core.Property(  # noqa: N815
        enum.Enum,
        _scrollMode,
        set_scroll_mode,
        doc="Scrolling mode",
    )
    always_expanded = core.Property(
        bool,
        is_always_expanded,
        set_always_expanded,
        doc="Whether the tree is always expanded.",
    )


if __name__ == "__main__":
    app = widgets.app()
    with app.debug_mode():
        window = widgets.Widget(object_name="window")
        layout = window.set_layout("horizontal")
        scrollarea = widgets.ScrollArea(
            object_name="scroll", parent=window, widget_resizable=True
        )
        widget = widgets.Widget(object_name="scrollarea_widget")
        scrollarea.setWidget(widget)
        toc_widget = ScrollAreaTocWidget(
            scrollarea,
            scroll_mode="headers_only",
            widget_class=SectionWidget,
        )
        layout.add(toc_widget)
        scroll_layout = widget.set_layout("vertical")
        layout.add(scrollarea)
        for i in range(10):
            section = SectionWidget(window_title=f"test{i}")
            section.box.add(SectionWidget(window_title=f"{i}nested"))
            section.box.add(SectionWidget(window_title=f"{i * 10}nested"))
            scroll_layout.add(section)
        window.show()
        app.exec()
