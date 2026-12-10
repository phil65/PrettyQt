from collections.abc import Iterable, Sequence
import datetime as dt
import logging
import traceback
from typing import Any, ClassVar

from prettyqt import constants, core, itemmodels


logger = logging.getLogger(__name__)


class LevelNameColumn(itemmodels.ColumnItem):
    name = "Level"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.levelname


class FileNameColumn(itemmodels.ColumnItem):
    name = "File name"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.filename


class FunctionNameColumn(itemmodels.ColumnItem):
    name = "Function name"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.funcName


class LineNoColumn(itemmodels.ColumnItem):
    name = "Line number"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return str(item.lineno)


class ModuleColumn(itemmodels.ColumnItem):
    name = "Module"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.module


class CreatedColumn(itemmodels.ColumnItem):
    name = "Created"
    display_format = "yyyy-MM-dd hh:mm:ss.zzzzzz"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                dt = core.DateTime.from_seconds(item.created)
                return dt.toString(self.display_format)
            case constants.USER_ROLE:
                return core.DateTime.from_seconds(item.created)


class ProcessColumn(itemmodels.ColumnItem):
    name = "Process"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return str(item.process)
            case constants.USER_ROLE:
                return item.process


class ThreadColumn(itemmodels.ColumnItem):
    name = "Thread"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return str(item.thread)
            case constants.USER_ROLE:
                return item.thread


class ProcessNameColumn(itemmodels.ColumnItem):
    name = "Process name"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.processName or ""


class ThreadNameColumn(itemmodels.ColumnItem):
    name = "Thread name"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.threadName or ""


class RelativeCreatedColumn(itemmodels.ColumnItem):
    name = "Relative created"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return str(dt.timedelta(milliseconds=item.relativeCreated))


class NameColumn(itemmodels.ColumnItem):
    name = "Name"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.name


class PathNameColumn(itemmodels.ColumnItem):
    name = "Path name"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.pathname


class MessageColumn(itemmodels.ColumnItem):
    name = "Message"

    def get_data(self, item: logging.LogRecord, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return (
                    traceback.format_exc()
                    if isinstance(item.msg, Exception)
                    else item.msg % item.args
                )


class LogRecordModel(itemmodels.ColumnTableModel):
    """Model to display a list of logging.LogRecords.

    Holds at most `max_rows` records (default 10_000, None: unlimited): adding more
    drops the oldest rows first (with the row removal signals), so a chatty logger
    does not grow the model without bound.
    """

    DEFAULT_MAX_ROWS: ClassVar[int] = 10_000

    COLUMNS: ClassVar = [
        LevelNameColumn,
        FileNameColumn,
        FunctionNameColumn,
        LineNoColumn,
        MessageColumn,
        ModuleColumn,
        CreatedColumn,
        ProcessColumn,
        ThreadColumn,
        ProcessNameColumn,
        ThreadNameColumn,
        RelativeCreatedColumn,
        NameColumn,
        PathNameColumn,
    ]
    SUPPORTS = Sequence[logging.LogRecord]

    def __init__(
        self,
        items: Sequence[logging.LogRecord] | None = None,
        max_rows: int | None = DEFAULT_MAX_ROWS,
        **kwargs,
    ):
        self._max_rows = self._check_max_rows(max_rows)
        items = list(items or [])
        if max_rows is not None:
            items = items[-max_rows:]
        super().__init__(items=items, columns=self.COLUMNS, **kwargs)

    @staticmethod
    def _check_max_rows(max_rows: int | None) -> int | None:
        if max_rows is not None and max_rows < 1:
            msg = f"max_rows must be at least 1 or None, got {max_rows}"
            raise ValueError(msg)
        return max_rows

    def get_max_rows(self) -> int | None:
        """Return the row limit (None: unlimited)."""
        return self._max_rows

    def set_max_rows(self, max_rows: int | None):
        """Set the row limit (None: unlimited), dropping the oldest rows above it."""
        self._max_rows = self._check_max_rows(max_rows)
        if max_rows is not None:
            self._drop_oldest(len(self.items) - max_rows)

    def _drop_oldest(self, count: int):
        """Remove the given number of rows from the start."""
        count = min(count, len(self.items))
        if count > 0:
            self.removeRows(0, count)

    def add_items(self, items: Iterable[Any], position: int | None = None):
        """Insert records at given position (default: append), keeping the limit.

        The oldest rows are dropped first; when more records are added than the limit
        allows, only the last ones are kept.
        """
        items = list(items)
        if not items or (limit := self._max_rows) is None:
            return super().add_items(items, position)
        items = items[-limit:]
        count = len(self.items)
        position = count if position is None else min(max(position, 0), count)
        overflow = count + len(items) - limit
        self._drop_oldest(overflow)
        return super().add_items(items, max(position - max(overflow, 0), 0))

    def insert(self, row: int, value):
        self.add_items([value], position=row)

    def set_list(self, values: Sequence):
        if self._max_rows is not None:
            values = list(values)[-self._max_rows :]
        super().set_list(values)

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case (logging.LogRecord(), *_):
                return True
            case _:
                return False


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    logger = logging.getLogger()

    app = widgets.app()
    with app.debug_mode():
        with debugging.Stalker(app) as stalker:
            stalker.show()
        app.exec()
        # def raise_exc():
        #     try:
        #         raise Exception("test")
        #     except Exception as e:
        #         logger.exception(e)
