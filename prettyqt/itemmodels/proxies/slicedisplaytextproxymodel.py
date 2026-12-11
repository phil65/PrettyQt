import datetime as dt
import logging

from prettyqt import constants, core, itemmodels


logger = logging.getLogger(__name__)


class SliceDisplayTextProxyModel(itemmodels.SliceIdentityProxyModel):
    """Proxy model to convert and format non-str values for the DisplayRole.

    Usually, formatting of numbers etc is done by the ItemDelegate.
    By moving the formatting into a proxy layer instead, we can keep the ItemDelegate
    spot free for other stuff.

    Defaults: ints as "{:d}" (1 -> "1"), floats as "{:.4f}" (1.5 -> "1.5000").

    Information about string formatting:

    https://docs.python.org/3/library/string.html#format-specification-mini-language

    ### Example

    ```py
    model = MyModel()
    table = widgets.TableView()
    table.set_model(model)
    table.proxifier[:, :3].set_format(int_format="{:0>2d}")
    table.show()
    # or
    indexer = (slice(None), slice(None, 3))
    proxy = SliceDisplayTextProxyModel(indexer=indexer, float_format="{:.4f}")
    proxy.set_source_model(model)
    table.set_model(proxy)
    table.show()
    ```
    """

    def __init__(self, *args, **kwargs):
        self._int_format = "{:d}"
        self._float_format = "{:.4f}"
        self._datetime_format = "%m/%d/%Y, %H:%M:%S"
        self._date_format = "%m/%d/%Y"
        self._time_format = "%H:%M:%S"
        # self._force_override = False
        super().__init__(*args, **kwargs)

    def data(
        self,
        index: core.ModelIndex,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        if role != constants.DISPLAY_ROLE or not self.indexer_contains(index):
            return super().data(index, role)
        data = super().data(index, role)
        try:
            return self._format(data)
        except Exception:
            # an exception escaping data() is fatal on PyQt6: show the raw value.
            logger.debug("Could not format %r", data, exc_info=True)
            return data

    def _format(self, data):  # noqa: PLR0911
        match data:
            case bool():
                return data
            case int():
                return self._int_format.format(data)
            case float():
                return self._float_format.format(data)
            case core.QDateTime():
                return data.toPython().strftime(self._datetime_format)
            case dt.datetime():
                return data.strftime(self._datetime_format)
            case core.QTime():
                return data.toPython().strftime(self._time_format)
            case dt.time():
                return data.strftime(self._time_format)
            case core.QDate():
                return data.toPython().strftime(self._date_format)
            case dt.date():
                return data.strftime(self._date_format)
            case _:
                return data

    def _slice_roles(self) -> list[int]:
        return [constants.DISPLAY_ROLE]

    def set_int_format(self, fmt: str):
        self._int_format = fmt
        self._emit_slice_data_changed()

    def get_int_format(self) -> str:
        return self._int_format

    def set_float_format(self, fmt: str):
        self._float_format = fmt
        self._emit_slice_data_changed()

    def get_float_format(self) -> str:
        return self._float_format

    def set_datetime_format(self, fmt: str):
        self._datetime_format = fmt
        self._emit_slice_data_changed()

    def get_datetime_format(self) -> str:
        return self._datetime_format

    def set_date_format(self, fmt: str):
        self._date_format = fmt
        self._emit_slice_data_changed()

    def get_date_format(self) -> str:
        return self._date_format

    def set_time_format(self, fmt: str):
        self._time_format = fmt
        self._emit_slice_data_changed()

    def get_time_format(self) -> str:
        return self._time_format

    int_format = core.Property(
        str,
        get_int_format,
        set_int_format,
        doc="String format for integers",
    )
    float_format = core.Property(
        str,
        get_float_format,
        set_float_format,
        doc="String format for floats",
    )
    datetime_format = core.Property(
        str,
        get_datetime_format,
        set_datetime_format,
        doc="String format for datetime objects",
    )
    date_format = core.Property(
        str,
        get_date_format,
        set_date_format,
        doc="String format for date objects",
    )
    time_format = core.Property(
        str,
        get_time_format,
        set_time_format,
        doc="String format for time objects",
    )


if __name__ == "__main__":
    from prettyqt import debugging, widgets

    app = widgets.app()

    table = debugging.example_table()
    table.proxifier[1:4, :].set_format()
    table.show()
    with app.debug_mode():
        app.exec()
