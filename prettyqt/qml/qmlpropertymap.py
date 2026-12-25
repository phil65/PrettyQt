from collections.abc import Mapping, MutableMapping
from typing import TYPE_CHECKING

from prettyqt import core
from prettyqt.qt import QtQml
from prettyqt.utils import datatypes, get_repr


if TYPE_CHECKING:
    _QmlPropertyMapBase = QtQml.QQmlPropertyMap
else:
    _QmlPropertyMapBase = object


class QmlPropertyMapMixin(core.ObjectMixin, _QmlPropertyMapBase):
    pass


class QmlPropertyMap(
    QmlPropertyMapMixin,
    QtQml.QQmlPropertyMap,
    MutableMapping,
    metaclass=datatypes.QABCMeta,
):
    """Allows you to set key-value pairs that can be used in QML bindings."""

    def __init__(self, *args, **kwargs):
        self._deleted: set[str] = set()
        super().__init__(*args, **kwargs)
        self.valueChanged.connect(self._on_value_changed)

    def _on_value_changed(self, key: str, _value: datatypes.Variant):
        self._deleted.discard(key)

    def __repr__(self):
        return get_repr(self, dict(self))

    def insert(self, *args, **kwargs):
        if args:
            if isinstance(args[0], str):
                self._deleted.discard(args[0])
            elif isinstance(args[0], Mapping):
                self._deleted.difference_update(args[0])
        super().insert(*args, **kwargs)

    def __setitem__(self, key: str, value: datatypes.Variant):
        self.insert(key, value)

    def __getitem__(self, key: str) -> datatypes.Variant:
        if key not in self:
            raise KeyError(key)
        return self.value(key)

    def __delitem__(self, key: str):
        if key not in self:
            raise KeyError(key)
        self._deleted.add(key)
        super().clear(key)

    def __contains__(self, key):
        return isinstance(key, str) and key not in self._deleted and self.contains(key)

    def __bool__(self):
        return len(self) > 0

    def __iter__(self):
        return (k for k in self.keys() if k not in self._deleted)

    def __len__(self):
        return sum(1 for k in self.keys() if k not in self._deleted)


if __name__ == "__main__":
    propmap = QmlPropertyMap()
    propmap["a"] = 2
    propmap.pop("a")
    print(len(propmap))
