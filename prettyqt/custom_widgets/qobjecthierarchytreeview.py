import logging

from prettyqt import core, custom_widgets, itemmodels, widgets


logger = logging.getLogger(__name__)


class QObjectHierarchyTreeView(widgets.TreeView):
    object_selected = core.Signal(core.QObject)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_indentation(10)
        self.h_header.resize_sections()
        self.setRootIsDecorated(True)
        self.setWordWrap(True)

    def select_object(self, qobject: core.QObject):
        model = self.get_model(skip_proxies=True)
        if not isinstance(model, itemmodels.WidgetHierarchyModel):
            return
        if not (found := model.search_tree(qobject, role=model.Roles.WidgetRole)):
            return
        # the view shows the model through the FilterHeader's proxy
        index = self.proxifier.map_from(found[0], model)
        if not isinstance(index, core.QModelIndex) or not index.isValid():
            return  # filtered out
        self.set_current_index(index, current=True)
        self.scroll_to(index)

    def set_qobject(self, qobject: core.QObject):
        old = self.get_model(skip_proxies=True)
        model = itemmodels.WidgetHierarchyModel(qobject, parent=self)
        # an installed FilterHeader puts its filter proxy on top of the new model
        self.set_model(model)
        # the hierarchy models watch the objects they show: drop the previous one
        if isinstance(old, itemmodels.WidgetHierarchyModel) and old.parent() is self:
            old.deleteLater()
        if not isinstance(self.header(), custom_widgets.FilterHeader):
            self.h_header = custom_widgets.FilterHeader(self)
        self.expandAll()


if __name__ == "__main__":
    app = widgets.app()
    test = custom_widgets.RectFEdit()
    with app.debug_mode():
        w = QObjectHierarchyTreeView()
        w.set_qobject(test)
        w.show()
        app.exec()
