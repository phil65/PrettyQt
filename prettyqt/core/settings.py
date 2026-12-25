from collections.abc import MutableMapping
import contextlib
import datetime as dt
import decimal
import enum
import importlib
import logging
import os
import pathlib
import sys
from typing import TYPE_CHECKING, Any, Literal, Self
import uuid
import weakref
import zoneinfo

from prettyqt import core
from prettyqt.utils import bidict, datatypes


if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence


logger = logging.getLogger(__name__)

_TYPE_KEY = "__prettyqt_type__"
_PLAIN_TYPES = (type(None), bool, int, float, str, bytes, bytearray, complex)
_LOCAL_ENUMS: weakref.WeakValueDictionary[tuple[str, str], type[enum.Enum]] = (
    weakref.WeakValueDictionary()
)


def _encode_qt_subclass(value: Any) -> Any:
    typ = type(value)
    if not typ.__module__.startswith("prettyqt.") or isinstance(value, core.QObject):
        return value
    for base in typ.__mro__[1:]:
        if base.__module__.startswith(("PySide6.", "PyQt6.")):
            copy_fn = getattr(base, "__copy__", None)
            try:
                raw = copy_fn(value) if copy_fn is not None else base(value)
            except TypeError:
                break
            return {
                _TYPE_KEY: "qt_subclass",
                "module": typ.__module__,
                "qualname": typ.__qualname__,
                "value": raw,
            }
    return value


def _encode_container(value: Any) -> Any:
    typ = type(value)
    result: Any = value
    if typ is list:
        result = [_encode_value(v) for v in value]
    elif typ is tuple:
        encoded = [_encode_value(v) for v in value]
        if any(e is not orig for e, orig in zip(encoded, value)):
            result = {_TYPE_KEY: "tuple", "value": encoded}
    elif typ in (set, frozenset):
        items = list(value)
        encoded = [_encode_value(v) for v in items]
        if any(e is not orig for e, orig in zip(encoded, items)):
            tag = "frozenset" if typ is frozenset else "set"
            result = {_TYPE_KEY: tag, "value": encoded}
    elif typ is dict:
        if _TYPE_KEY in value or any(type(k) not in _PLAIN_TYPES for k in value):
            result = {
                _TYPE_KEY: "dict",
                "items": [[_encode_value(k), _encode_value(v)] for k, v in value.items()],
            }
        else:
            result = {k: _encode_value(v) for k, v in value.items()}
    else:
        result = _encode_qt_subclass(value)
    return result


def _encode_stdlib(value: Any) -> Any:
    typ = type(value)
    if isinstance(value, pathlib.PurePath):
        kind = (
            "pure_posix"
            if typ is pathlib.PurePosixPath
            else "pure_windows"
            if typ is pathlib.PureWindowsPath
            else "path"
        )
        result: Any = {_TYPE_KEY: "path", "kind": kind, "value": os.fspath(value)}
    elif isinstance(value, dt.datetime):
        tz = value.tzinfo.key if isinstance(value.tzinfo, zoneinfo.ZoneInfo) else None
        result = {_TYPE_KEY: "datetime", "value": value.isoformat(), "tz": tz}
    elif isinstance(value, dt.date):
        result = {_TYPE_KEY: "date", "value": value.isoformat()}
    elif isinstance(value, dt.time):
        tz = value.tzinfo.key if isinstance(value.tzinfo, zoneinfo.ZoneInfo) else None
        result = {_TYPE_KEY: "time", "value": value.isoformat(), "tz": tz}
    elif isinstance(value, dt.timedelta):
        result = {
            _TYPE_KEY: "timedelta",
            "value": [value.days, value.seconds, value.microseconds],
        }
    elif isinstance(value, decimal.Decimal):
        result = {_TYPE_KEY: "decimal", "value": str(value)}
    elif isinstance(value, uuid.UUID):
        result = {_TYPE_KEY: "uuid", "value": str(value)}
    else:
        result = _encode_container(value)
    return result


def _encode_value(value: Any) -> Any:
    """Convert non-builtin Python values into Qt-safe builtin structures.

    PySide6's QDataStream deserialization rejects pickled non-builtin Python
    objects across processes. Encoding common stdlib types and PrettyQt Qt-value
    subclasses into tagged dicts preserves types safely across both bindings.
    """
    typ = type(value)
    if typ in _PLAIN_TYPES:
        return value
    if isinstance(value, enum.Enum):
        if typ.__module__.startswith(("PySide6.", "PyQt6.")):
            return value
        if "<locals>" in typ.__qualname__:
            _LOCAL_ENUMS[(typ.__module__, typ.__qualname__)] = typ
        return {
            _TYPE_KEY: "enum",
            "module": typ.__module__,
            "qualname": typ.__qualname__,
            "value": _encode_value(value.value),
        }
    return _encode_stdlib(value)


def _resolve_enum_class(module: str, qualname: str) -> type[enum.Enum] | None:
    if (cached := _LOCAL_ENUMS.get((module, qualname))) is not None:
        return cached
    if "<locals>" in qualname:
        return None
    try:
        obj: Any = importlib.import_module(module)
        for part in qualname.split("."):
            obj = getattr(obj, part)
    except ImportError, AttributeError, ValueError:
        return None
    if isinstance(obj, type) and issubclass(obj, enum.Enum):
        return obj
    return None


def _resolve_prettyqt_class(module: str, qualname: str) -> type | None:
    if not module.startswith("prettyqt.") or "<locals>" in qualname:
        return None
    try:
        obj: Any = importlib.import_module(module)
        for part in qualname.split("."):
            obj = getattr(obj, part)
    except ImportError, AttributeError, ValueError:
        return None
    return obj if isinstance(obj, type) else None


def _decode_path(data: dict[str, Any]) -> pathlib.PurePath:
    kind = data.get("kind")
    if kind == "pure_posix":
        return pathlib.PurePosixPath(data["value"])
    if kind == "pure_windows":
        return pathlib.PureWindowsPath(data["value"])
    return pathlib.Path(data["value"])


def _decode_datetime(data: dict[str, Any]) -> dt.datetime:
    val = dt.datetime.fromisoformat(data["value"])
    if tz := data.get("tz"):
        val = val.replace(tzinfo=zoneinfo.ZoneInfo(tz))
    return val


def _decode_time(data: dict[str, Any]) -> dt.time:
    val = dt.time.fromisoformat(data["value"])
    if tz := data.get("tz"):
        val = val.replace(tzinfo=zoneinfo.ZoneInfo(tz))
    return val


def _decode_enum(data: dict[str, Any]) -> Any:
    decoded_val = _decode_value(data["value"])
    cls = _resolve_enum_class(data["module"], data["qualname"])
    if cls is not None:
        with contextlib.suppress(ValueError, TypeError):
            return cls(decoded_val)
    return decoded_val


def _decode_qt_subclass(data: dict[str, Any]) -> Any:
    raw = data["value"]
    cls = _resolve_prettyqt_class(data["module"], data["qualname"])
    if cls is not None:
        with contextlib.suppress(TypeError, ValueError):
            return cls(raw)
    return raw


_TAG_DECODERS: dict[str, Any] = {
    "path": _decode_path,
    "datetime": _decode_datetime,
    "date": lambda d: dt.date.fromisoformat(d["value"]),
    "time": _decode_time,
    "timedelta": lambda d: dt.timedelta(*d["value"]),
    "decimal": lambda d: decimal.Decimal(d["value"]),
    "uuid": lambda d: uuid.UUID(d["value"]),
    "enum": _decode_enum,
    "tuple": lambda d: tuple(_decode_value(v) for v in d["value"]),
    "set": lambda d: {_decode_value(v) for v in d["value"]},
    "frozenset": lambda d: frozenset(_decode_value(v) for v in d["value"]),
    "dict": lambda d: {_decode_value(k): _decode_value(v) for k, v in d["items"]},
    "qt_subclass": _decode_qt_subclass,
}


def _decode_value(value: Any) -> Any:
    if isinstance(value, list):
        return [_decode_value(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_decode_value(v) for v in value)
    if isinstance(value, dict):
        if (tag := value.get(_TYPE_KEY)) is not None and (
            decoder := _TAG_DECODERS.get(tag)
        ) is not None:
            return decoder(value)
        return {k: _decode_value(v) for k, v in value.items()}
    return value


FormatStr = Literal["native", "ini"]

FORMAT: bidict[FormatStr, core.QSettings.Format] = bidict(
    native=core.QSettings.Format.NativeFormat, ini=core.QSettings.Format.IniFormat
)

ScopeStr = Literal["user", "system"]

SCOPE: bidict[ScopeStr, core.QSettings.Scope] = bidict(
    user=core.QSettings.Scope.UserScope, system=core.QSettings.Scope.SystemScope
)


class Settings_(
    core.ObjectMixin, core.QSettings, MutableMapping, metaclass=datatypes.QABCMeta
):
    """Persistent platform-independent application settings."""

    # Setting class with original behavior, compatible with original QSettings
    def __init__(self, *args, settings_id: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.settings_id = settings_id

    def __repr__(self):
        return f"{type(self).__name__}({dict(self)})"

    def __contains__(self, key: str) -> bool:
        return self.contains(key)

    def __enter__(self):
        if self.settings_id:
            self.beginGroup(self.settings_id)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if self.settings_id:
            self.endGroup()

    def __getitem__(self, index: str):
        if index not in self.allKeys():
            raise KeyError(index)
        return self.get_value(index)

    def __setitem__(self, name: str, value):
        return self.set_value(name, value)

    def __delitem__(self, key: str):
        if not self.contains(key):
            raise KeyError(key)
        return self.remove(key)

    def __iter__(self) -> Iterator[str]:
        return iter(self.allKeys())

    def __len__(self) -> int:
        return len(self.allKeys())

    def __ior__(self, other: Mapping):
        self.update(other)
        return self

    def set_value(self, key: str, value):
        if not self.applicationName():
            msg = "no app name defined"
            raise RuntimeError(msg)
        if isinstance(value, Settings_):
            value = dict(value)
        self.setValue(key, value)

    def get_value(self, key: str, default=None):
        return self.value(key) if self.contains(key) else default

    @classmethod
    def set_default_format(cls, fmt: FormatStr | core.QSettings.Format):
        """Set the default format.

        Args:
            fmt: the default format to use
        """
        cls.setDefaultFormat(FORMAT.get_enum_value(fmt))

    @classmethod
    def get_default_format(cls) -> FormatStr:
        """Return default settings format.

        Returns:
            default settings format
        """
        return FORMAT.inverse[cls.defaultFormat()]

    def get_scope(self) -> ScopeStr:
        """Return scope.

        Returns:
            scope
        """
        return SCOPE.inverse[self.scope()]

    @classmethod
    def set_path(
        cls,
        fmt: FormatStr | core.QSettings.Format,
        scope: ScopeStr | core.QSettings.Scope,
        path: datatypes.PathType,
    ):
        """Set the path to the settings file.

        Args:
            fmt: the default format to use
            scope: the scope to use
            path: the path to set
        """
        fmt_val = FORMAT.get_enum_value(fmt)
        scope_val = SCOPE.get_enum_value(scope)
        cls.setPath(fmt_val, scope_val, os.fspath(path))

    @contextlib.contextmanager
    def edit_group(self, prefix: str):
        """Context manager for setting groups.

        Args:
            prefix: setting prefix for group
        """
        self.beginGroup(prefix)
        try:
            yield None
        finally:
            self.endGroup()

    def write_array(self, prefix: str, array: Sequence) -> Iterator[tuple[Self, Any]]:
        """Context manager for writing arrays.

        Args:
            prefix: prefix for settings array
            array: array used to write settings

        Returns:
            Iterator yielding (setting, arrayitem) items
        """
        self.beginWriteArray(prefix, len(array))
        for i, _ in enumerate(array):
            self.setArrayIndex(i)
            yield (self, array[i])
        self.endArray()

    def read_array(self, prefix: str) -> Iterator[Settings_]:
        """Context manager for reading arrays.

        Args:
            prefix: prefix for settings array
        """
        size = self.beginReadArray(prefix)
        for i in range(size):
            self.setArrayIndex(i)
            yield self
        self.endArray()

    # MutableMapping overrides

    def keys(self) -> list[str]:
        return self.allKeys()

    def setdefault(self, key: str, default: Any = None) -> Any:
        if not self.contains(key):
            self.set_value(key, default)
            return default
        return self.get_value(key)

    @classmethod
    def register_extensions(
        cls,
        *exts: str,
        app_name: str | None = None,
        app_path: datatypes.PathType | None = None,
    ):
        logger.debug("assigning extensions %s to %r", exts, app_name)
        s = cls("HKEY_CURRENT_USER\\SOFTWARE\\Classes", Settings.Format.NativeFormat)
        if app_path is None:
            app_path = str(core.CoreApplication.get_application_file_path())
        app_path = os.fspath(app_path)
        if app_name is None:
            app_name = core.CoreApplication.applicationName()
        for ext in exts:
            s.setValue(f"{ext}/DefaultIcon/.", app_path)  # perhaps ,0 after app_path
            s.setValue(f"{ext}/.", app_name)
        if getattr(sys, "frozen", False):
            s.setValue(f"{app_name}/shell/open/command/.", f"{app_path} %1")
        else:
            command_value = rf'{sys.executable} -m {app_path} "%V"'
            s.setValue(f"{app_name}/shell/open/command/.", f"{command_value} %1")


class Settings(Settings_):
    """Settings class which wraps everything into a dict to preserve data types."""

    def set_value(self, key: str, value):
        match value:
            case Settings_():
                setting = dict(value=_encode_value(dict(value)), typ="subsetting")
            case _:
                setting = dict(value=_encode_value(value), typ="regular")
        super().set_value(key, setting)

    def get_value(self, key: str, default=None):
        if not self.contains(key):
            return default
        val = self.value(key)
        # TODO: convert settings dicts back?
        match val:
            case {"value": setting}:
                return _decode_value(setting)
            case _:
                # this is for migration
                self.set_value(key, val)
                return val


if __name__ == "__main__":
    settings = Settings("1", "2")
    settings["1"] = True
    settings |= dict(abc="abc")
