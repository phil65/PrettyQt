"""Module containing helper functions."""

import enum
import functools
import logging
import operator

from typing import TYPE_CHECKING, Any, TypeVar, cast

import bidict as bdct

if TYPE_CHECKING:
    from collections.abc import Iterable


logger = logging.getLogger(__name__)

KT = TypeVar("KT", bound=str)
# Values are Qt enums, a few maps (ITEM_DATA_ROLE, EVENT_PRIORITY) also hold ints.
VT = TypeVar("VT", bound=enum.Enum | int)


class bidict(bdct.bidict[KT, VT]):  # noqa: N801
    def __init__(self, *args, **kwargs):
        mapping: dict[Any, Any]
        match args:
            case (dict(),):
                mapping = args[0]
            case _:
                mapping = kwargs
        # Some bindings / platforms alias enum members (e.g. PySide6 on Windows
        # with Python 3.15 resolves AutoAll to AutoBulletList), so keep the
        # first key for a duplicated value instead of failing on import.
        deduped: dict[Any, Any] = {}
        seen: set = set()
        for k, v in mapping.items():
            if v in seen:
                continue
            seen.add(v)
            deduped[k] = v
        super().__init__(deduped)

    def __getitem__(self, item) -> VT:
        try:
            return super().__getitem__(item)
        except KeyError as e:
            raise InvalidParamError(item, list(self.keys())) from e

    def get_list(self, flag: enum.Flag) -> list[KT]:
        # only meaningful for Flag enums
        return [k for k, v in self.items() if cast("enum.Flag", v) & flag]

    def get_dict(self, flag: enum.Flag) -> dict[KT, VT]:
        return {k: cast("VT", cast("enum.Flag", v) & flag) for k, v in self.items()}

    # def get_flag(self, **kwargs) -> dict[str, Any]:
    #     for k, v in kwargs.items():
    #     if isinstance(flag, enum.Enum):
    #         flag = flag.value
    #     return {k: v & flag for k, v in self.items()}

    def merge_flags(self, flags: Iterable[KT]) -> VT:
        flag_list = [self[t] for t in flags]
        if not flag_list:
            if not self:
                return cast("VT", 0)
            first_val = next(iter(self.values()))
            return type(first_val)(0)
        return functools.reduce(cast("Any", operator.ior), flag_list)

    def get_enum_value(self, value: KT | VT) -> VT:
        return self[value] if isinstance(value, str) else value

    def get_str_value(self, value: KT | VT) -> KT:
        if isinstance(value, str):
            return cast("KT", value)
        return self.inverse[value]


class InvalidParamError(ValueError):
    """Exception raised for invalid params in method calls.

    Args:
        value: param value which caused the error
        valid_options: allowed options
    """

    def __init__(self, value: Any, valid_options: Iterable):
        self.value = value
        opts = " / ".join(repr(opt) for opt in valid_options)
        self.message = f"Invalid value: {value!r}. Allowed options are {opts}."
        super().__init__(self.message)


def get_repr(_obj: Any, *args: Any, **kwargs: Any) -> str:
    """Get a suitable __repr__ string for an object.

    Args:
        _obj: The object to get a repr for.
        *args: Arguments for the repr
        **kwargs: Keyword arguments for the repr
    """
    classname = type(_obj).__name__
    parts = [repr(val) for val in args]
    kw_parts = [f"{name}={val!r}" for name, val in kwargs.items()]
    return f"{classname}({', '.join(parts + kw_parts)})"
