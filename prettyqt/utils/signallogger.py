import logging

from prettyqt import core


def format_message(record: logging.LogRecord) -> str:
    """Return the message of a record (a logged exception: its traceback).

    Never raises: the record can come from any logger, also with arguments which don't
    fit the message.
    """
    exc = record.msg
    try:
        if isinstance(exc, BaseException):
            info = (type(exc), exc, exc.__traceback__)
            return logging.Formatter().formatException(info)
        return record.getMessage()
    except Exception:  # noqa: BLE001
        pass
    try:
        return f"{record.msg} {record.args!r}"
    except Exception:  # noqa: BLE001
        return f"<{type(record.msg).__name__}>"


class Signals(core.Object):
    formatted_line = core.Signal(str)
    log_record = core.Signal(logging.LogRecord)


class SignalLogger(logging.Handler):
    # formatted_line = core.Signal(str)
    # log_record = core.Signal(logging.LogRecord)
    # multiple inheritance doesnt work for PySide6 here
    def __init__(self):
        super().__init__()
        # core.Object.__init__(self)
        self.signals = Signals()

    def emit(self, record):
        try:
            msg = self.format(record)
        except Exception:  # noqa: BLE001
            self.handleError(record)  # reports it, never raises into the logging call
            msg = None
        try:
            if msg is not None:
                self.signals.formatted_line.emit(msg)
            self.signals.log_record.emit(record)
        except RuntimeError:
            pass
