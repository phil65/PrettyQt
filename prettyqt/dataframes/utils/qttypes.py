"""Typing helpers for Qt method signatures and models behind views."""

from prettyqt import core, widgets


type IndexLike = core.QModelIndex | core.QPersistentModelIndex
"""The index type Qt passes to model and delegate overrides (`data`, `flags`, ...)."""


def source_model[M](view: widgets.QAbstractItemView, cls: type[M]) -> M:
    """The view's model below any proxy models, checked to be a `cls`."""
    model = view.model()
    while isinstance(model, core.QAbstractProxyModel):
        model = model.sourceModel()
    if not isinstance(model, cls):
        msg = f"{type(view).__name__} needs a {cls.__name__}, got {type(model).__name__}"
        raise TypeError(msg)
    return model
