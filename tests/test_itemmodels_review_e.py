"""Regression tests for the introspection models (AST, classes, modules, dists)."""

import abc
import pkgutil
import sys
import types
import typing

import pytest

from prettyqt import constants, core, itemmodels
from prettyqt.debugging import dump_model


ROLES = [
    constants.DISPLAY_ROLE,
    constants.EDIT_ROLE,
    constants.TOOLTIP_ROLE,
    constants.DECORATION_ROLE,
    constants.CHECKSTATE_ROLE,
    constants.USER_ROLE,
    constants.FONT_ROLE,
]


def touch(model, parent=None, depth: int = 0, maxdepth: int = 3):
    """Call every read method on a part of the tree (exceptions are fatal on PyQt6)."""
    parent = parent or core.ModelIndex()
    if depth > maxdepth:
        return
    model.hasChildren(parent)
    if model.canFetchMore(parent):
        model.fetchMore(parent)
    for i in range(model.rowCount(parent)):
        for j in range(model.columnCount(parent)):
            idx = model.index(i, j, parent)
            model.flags(idx)
            for role in [*ROLES, *(int(r) for r in getattr(model, "Roles", []))]:
                model.data(idx, role)
        touch(model, model.index(i, 0, parent), depth + 1, maxdepth)


def assert_header_range(model):
    count = model.columnCount()
    for section in (-1, count, count + 5):
        for role in (constants.DISPLAY_ROLE, constants.TOOLTIP_ROLE):
            assert model.headerData(section, constants.HORIZONTAL, role) is None


# --- class tree models ---


class UnhashableMeta(type):
    def __eq__(cls, other):
        return cls is other

    __hash__ = None


class UnhashableClass(metaclass=UnhashableMeta):
    pass


def test_classtree_header_out_of_range(qapp):
    assert_header_range(itemmodels.ParentClassTreeModel(int))
    assert_header_range(itemmodels.SubClassTreeModel(int))


def test_subclasstree_union_with_non_class_args(qapp):
    model = itemmodels.SubClassTreeModel(list[int] | typing.Optional["Foo"])  # noqa: F821  # ty: ignore[unresolved-reference]
    touch(model)
    text = dump_model(model, fetch_more=True)
    assert "list[int]" in text
    assert "NoneType" in text


def test_classtree_source_of_builtin_class(qapp):
    model = itemmodels.ParentClassTreeModel(int)
    index = model.index(0, 0)
    assert model.data(index, model.Roles.SourceRole) is None
    touch(model)


def test_classtree_class_from_main_without_file(qapp, monkeypatch):
    monkeypatch.setitem(sys.modules, "__main__", types.ModuleType("__main__"))
    klass = type("Interactive", (), {"__module__": "__main__"})
    model = itemmodels.ParentClassTreeModel(klass)
    assert model.data(model.index(0, 4)) is None
    assert model.data(model.index(0, 0), model.Roles.SourceRole) is None
    touch(model)


def test_classtree_unhashable_class(qapp):
    model = itemmodels.ParentClassTreeModel(UnhashableClass)
    assert model.data(model.index(0, 0)) == "UnhashableClass"
    touch(model)


def test_parentclasstree_mro_of_metaclass(qapp):
    model = itemmodels.ParentClassTreeModel(abc.ABCMeta, show_mro=True)
    touch(model)
    root = model.index(0, 0)
    names = [model.index(i, 0, root).data() for i in range(model.rowCount(root))]
    assert names == ["type", "object"]


# --- module info model ---


def test_moduleinfo_header_out_of_range(qapp):
    assert_header_range(itemmodels.ModuleInfoModel(itemmodels))


def test_moduleinfo_finder_without_path(qapp):
    class ZipLikeFinder:
        archive = "x.zip"
        prefix = ""

    info = pkgutil.ModuleInfo(ZipLikeFinder(), "foo", True)  # ty: ignore[invalid-argument-type]
    model = itemmodels.ModuleInfoModel(info)
    assert model.data(model.index(0, 0)) == "foo"
    touch(model)


def test_moduleinfo_builtin_module_raises_typeerror(qapp):
    with pytest.raises(TypeError):
        itemmodels.ModuleInfoModel(sys)
