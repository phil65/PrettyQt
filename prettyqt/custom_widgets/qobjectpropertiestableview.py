import contextlib
import logging

from prettyqt import core, eventfilters, itemmodels, widgets


logger = logging.getLogger(__name__)


class QObjectPropertiesTableView(widgets.TableView):
    def __init__(self, *args, **kwargs):
        self.event_catcher = None
        self._handles: list[core.QMetaObject.Connection] = []
        super().__init__(*args, **kwargs)
        self.set_icon("mdi.folder")
        self.set_selection_behavior("rows")
        self.setEditTriggers(self.EditTrigger.AllEditTriggers)
        self.set_delegate("editor", column=1)

    def set_qobject(
        self,
        qobject: core.QObject,
        update_on_event: bool = True,
        update_on_signal_emission: bool = True,
    ):
        prev_model = self.get_model(skip_proxies=True)
        self.unhook()
        model = itemmodels.QObjectPropertiesModel(qobject, parent=self)
        # model.dataChanged.connect(self.repaint)
        self.set_model(model)
        # the models watch the objects they show: drop the previous one
        if (
            isinstance(prev_model, itemmodels.QObjectPropertiesModel)
            and prev_model.parent() is self
        ):
            prev_model.deleteLater()
        if update_on_event:
            # owned by the view: inspecting must not add children to the object
            self.event_catcher = eventfilters.EventCatcher(
                include=["resize", "move"], parent=self
            )
            logger.debug("Connected %r to %r", qobject, model)
            self.event_catcher.caught.connect(model.force_layoutchange)
            qobject.installEventFilter(self.event_catcher)
        if update_on_signal_emission:
            metaobj = core.MetaObject(qobject.metaObject())
            self._handles = metaobj.connect_signals(
                qobject, model.force_layoutchange, only_notifiers=True
            )

    def unhook(self):
        """Stop following the inspected object."""
        # the inspected object may already be deleted (its connections with it)
        for handle in self._handles:
            with contextlib.suppress(RuntimeError, TypeError):
                core.QObject.disconnect(handle)
        self._handles = []
        if (catcher := self.event_catcher) is None:
            return
        self.event_catcher = None
        model = self.get_model(skip_proxies=True)
        # None once deleted; an unchecked button is falsy
        qobject = getattr(model, "_qobject", None)
        if qobject is not None:
            with contextlib.suppress(RuntimeError):
                qobject.removeEventFilter(catcher)
        catcher.deleteLater()
        logger.debug("Disconnected %r from %r", qobject, self)


if __name__ == "__main__":
    app = widgets.app()
    with app.debug_mode():
        w = QObjectPropertiesTableView()
        w.set_qobject(app)
        w.show()
        app.exec()
