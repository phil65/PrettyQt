import logging

from prettyqt import constants, core, custom_widgets, gui, itemmodels, widgets
from prettyqt.utils import signallogger


logger = logging.getLogger(__name__)


def color_log(x):
    match x:
        case "DEBUG":
            return gui.QColor("lightblue")
        case "INFO":
            return gui.QColor("lightgreen")
        case "WARNING":
            return gui.QColor("orange")
        case "ERROR":
            return gui.QColor("red")


class LogRecordTableView(widgets.TableView):
    """Table view showing a log table.

    Keeps at most `max_rows` records (default 10_000, None: unlimited), dropping the
    oldest ones (see `itemmodels.LogRecordModel`).
    """

    def __init__(
        self,
        *args,
        max_rows: int | None = itemmodels.LogRecordModel.DEFAULT_MAX_ROWS,
        **kwargs,
    ):
        if "selectionBehavior" not in kwargs:
            kwargs.setdefault("selection_behavior", "rows")
        if "wordWrap" not in kwargs:
            kwargs.setdefault("word_wrap", True)
        super().__init__(*args, **kwargs)
        self.handler = signallogger.SignalLogger()
        self._model: itemmodels.LogRecordModel | None = None
        self._max_rows: int | None = None
        self.set_max_rows(max_rows)
        loggers: list[logging.Logger] = []
        self._loggers = loggers
        handler = self.handler

        def detach():
            for attached in loggers:
                attached.removeHandler(handler)
            loggers.clear()

        # no reference to self here: the closures outlive the view
        core.CoreApplication.call_on_exit(detach)
        self.destroyed.connect(detach)

    def set_logger(self, logger: logging.Logger, level=logging.DEBUG):
        """Show the records of given logger (in a cleared table)."""
        logger.addHandler(self.handler)
        if logger not in self._loggers:
            self._loggers.append(logger)
        self.handler.setLevel(level)
        if self._model is not None:
            # the model, its color proxy and the filter header are set up already
            self._model.set_list([])
            return
        model = itemmodels.LogRecordModel(max_rows=self._max_rows, parent=self)
        self._model = model
        self.handler.signals.log_record.connect(model.add)
        self.set_model(model)
        self.proxifier[0].modify(color_log, role=constants.BACKGROUND_ROLE)
        self.h_header = custom_widgets.FilterHeader(self)

    def get_max_rows(self) -> int | None:
        """Return the row limit (None: unlimited)."""
        return self._max_rows

    def set_max_rows(self, max_rows: int | None):
        """Set the row limit (None: unlimited), dropping the oldest rows above it."""
        if self._model is not None:
            self._model.set_max_rows(max_rows)  # validates
        elif max_rows is not None and max_rows < 1:
            msg = f"max_rows must be at least 1 or None, got {max_rows}"
            raise ValueError(msg)
        self._max_rows = max_rows


if __name__ == "__main__":
    from prettyqt import debugging

    app = widgets.app()
    widget = widgets.LineEdit()
    widget.show()
    with app.debug_mode(), debugging.Stalker(widget, log_level=logging.INFO) as stalker:
        stalker.eventsignals.MouseButtonPress.connect(print)
        stalker.show()
        app.exec()
