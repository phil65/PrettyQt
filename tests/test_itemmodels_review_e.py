"""Regression tests for the introspection models (AST, classes, modules, dists)."""

import abc
import ast
from importlib import metadata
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


# --- AST model ---


def test_ast_header_out_of_range(qapp):
    assert_header_range(itemmodels.AstModel("x = 1"))


def test_ast_without_root(qapp):
    model = itemmodels.AstModel("x = 1\ny = 2", show_root=False)
    names = [model.index(i, 0).data() for i in range(model.rowCount())]
    assert names == ["Assign", "Assign"]
    touch(model)


def test_ast_syntax_error_gives_empty_model(qapp, qtmodeltester):
    model = itemmodels.AstModel("def (")
    assert model.rowCount() == 0
    assert not model.hasChildren()
    qtmodeltester.check(model, force_py=True)


def test_ast_keeps_expression_mode(qapp):
    model = itemmodels.AstModel(ast.parse("x + 1", mode="eval"))
    assert isinstance(model.ast_tree, ast.Expression)
    assert model.index(0, 0).data() == "Expression"


def test_ast_name_column(qapp):
    model = itemmodels.AstModel("async def f(): pass\n-x\n+x\n1 << 2\n1 >> 2\n")
    text = dump_model(model, fetch_more=True)
    assert "'AsyncFunctionDef' | 'f'" in text
    assert "'USub' | '-'" in text
    assert "'UAdd' | '+'" in text
    assert "'LShift' | '<<'" in text
    assert "'RShift' | '>>'" in text


def test_ast_source_segments_match_ast(qapp):
    code = (
        "x = 'äöü'  # unicode\r\n"
        "def f(a,\r\n      b):\r\n    return a\x0c + b\n"
        "class C:\r    y = [1,\n         2]\n"
    )
    model = itemmodels.AstModel(code)
    nodes = []

    def collect(parent):
        if model.canFetchMore(parent):
            model.fetchMore(parent)
        for i in range(model.rowCount(parent)):
            idx = model.index(i, 4, parent)
            nodes.append((idx.data(model.Roles.NodeRole), idx.data()))
            collect(model.index(i, 0, parent))

    collect(core.ModelIndex())
    assert len(nodes) > 10  # noqa: PLR2004
    for node, segment in nodes:
        assert segment == ast.get_source_segment(model.code, node)


# --- importlib distribution model ---


@pytest.fixture
def broken_dists(tmp_path):
    no_metadata = tmp_path / "nometa-1.0.dist-info"
    no_metadata.mkdir()
    no_version = tmp_path / "noversion-1.0.dist-info"
    no_version.mkdir()
    (no_version / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: noversion\nRequires-Dist: nometa\n"
    )
    return [
        metadata.PathDistribution(no_metadata),
        metadata.PathDistribution(no_version),
    ]


def test_importlib_broken_distributions(qapp, broken_dists):
    model = itemmodels.ImportlibTreeModel(broken_dists)
    assert model.rowCount() == 2  # noqa: PLR2004
    touch(model)
    assert model.index(1, 0).data() == "noversion"
    assert model.index(1, 1).data() == ""


def test_importlib_list_system_modules_skips_broken(qapp, broken_dists, monkeypatch):
    from prettyqt.itemmodels import importlibdistributionmodel as mod

    monkeypatch.setattr(mod.metadata, "distributions", lambda: iter(broken_dists))
    dists = mod.list_system_modules()
    assert [d.metadata["Name"] for d in dists] == ["noversion"]


# --- contract checks for the odd inputs above ---


def odd_models(tmp_path):
    no_metadata = tmp_path / "nometa-1.0.dist-info"
    no_metadata.mkdir()
    return {
        "subclass_union": lambda: itemmodels.SubClassTreeModel(list[int] | None),
        "parent_mro_meta": lambda: itemmodels.ParentClassTreeModel(
            abc.ABCMeta, show_mro=True
        ),
        "ast_no_root": lambda: itemmodels.AstModel("x = 1", show_root=False),
        "ast_eval": lambda: itemmodels.AstModel(ast.parse("x + 1", mode="eval")),
        "moduleinfo": lambda: itemmodels.ModuleInfoModel(itemmodels),
        "importlib_broken": lambda: itemmodels.ImportlibTreeModel([
            metadata.PathDistribution(no_metadata)
        ]),
    }


@pytest.mark.parametrize(
    "name",
    [
        "subclass_union",
        "parent_mro_meta",
        "ast_no_root",
        "ast_eval",
        "moduleinfo",
        "importlib_broken",
    ],
)
def test_odd_inputs_contract(name, tmp_path, qtmodeltester):
    model = odd_models(tmp_path)[name]()
    touch(model, maxdepth=2)
    qtmodeltester.check(model, force_py=True)
    qtmodeltester.check(model, force_py=False)


# --- class tree caches don't keep classes alive ---


@pytest.mark.parametrize("model_cls", ["parent", "sub"])
def test_classtree_cache_does_not_keep_dynamic_class_alive(qapp, model_cls):
    import gc
    import weakref

    class Base:
        pass

    klass = type("Dynamic", (Base,), {"__doc__": "dynamic doc"})
    ref = weakref.ref(klass)
    if model_cls == "parent":
        model = itemmodels.ParentClassTreeModel(klass)
        index = model.index(0, 1)
    else:
        model = itemmodels.SubClassTreeModel(Base)
        root = model.index(0, 0)
        model.fetchMore(root)
        index = model.index(0, 1, root)
    assert index.data() == "dynamic doc"
    touch(model)
    del model, index, klass
    if model_cls == "sub":
        del root
    gc.collect()
    assert ref() is None


def test_classtree_cache_is_used(qapp, monkeypatch):
    from prettyqt.itemmodels import classtreemodel

    calls = []
    real = classtreemodel.inspect.getdoc

    def counting(obj):
        calls.append(obj)
        return real(obj)

    monkeypatch.setattr(classtreemodel.inspect, "getdoc", counting)
    klass = type("Cached", (), {"__doc__": "x"})
    model = itemmodels.ParentClassTreeModel(klass)
    for _ in range(3):
        assert model.index(0, 1).data() == "x"
    assert calls.count(klass) == 1
    # unhashable classes and non-class union members still work (no caching)
    assert itemmodels.ParentClassTreeModel(UnhashableClass).index(0, 1).data() is None


# --- module info: own path, cached _has_children ---


def test_moduleinfo_path_column_shows_own_path(qapp):
    import pathlib

    from prettyqt.itemmodels import proxies, treemodel

    model = itemmodels.ModuleInfoModel(itemmodels)
    root = model.index(0, 0)
    assert model.index(0, 1).data() == str(pathlib.Path(itemmodels.__file__).parent)
    model.fetchMore(root)
    paths = {
        model.index(i, 0, root).data(): model.index(i, 1, root).data()
        for i in range(model.rowCount(root))
    }
    assert paths["treemodel"] == treemodel.__file__
    assert paths["proxies"] == str(pathlib.Path(proxies.__file__).parent)
    assert len(set(paths.values())) == len(paths)


def test_moduleinfo_has_children_is_cached(qapp, monkeypatch):
    from prettyqt.itemmodels import moduleinfomodel

    calls = []
    real = moduleinfomodel.pkgutil.iter_modules

    def counting(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(moduleinfomodel.pkgutil, "iter_modules", counting)
    model = itemmodels.ModuleInfoModel(itemmodels, show_root=False)
    rows = range(model.rowCount())
    for _ in range(3):
        for row in rows:
            model.hasChildren(model.index(row, 0))
    # one listing for the root's children, at most one per child package
    role = model.Roles.ModuleInfoRole
    packages = sum(model.index(row, 0).data(role).ispkg for row in rows)
    assert packages
    assert len(calls) <= 1 + packages


# --- importlib: only installed requirements count as children ---


@pytest.fixture
def requiring_dists(tmp_path):
    def make(name: str, *requires: str):
        folder = tmp_path / f"{name}-1.0.dist-info"
        folder.mkdir()
        lines = [f"Requires-Dist: {req}" for req in requires]
        text = "\n".join(["Metadata-Version: 2.1", f"Name: {name}", *lines, ""])
        (folder / "METADATA").write_text(text)
        return metadata.PathDistribution(folder)

    return [
        make("onlyextras", "notinstalledxyz; extra == 'foo'", "alsomissingxyz"),
        make("needspackaging", "notinstalledxyz", "packaging"),
    ]


def test_importlib_has_children_only_for_installed_requirements(
    qapp, requiring_dists, monkeypatch
):
    from prettyqt.itemmodels import importlibdistributionmodel as mod

    model = itemmodels.ImportlibTreeModel(requiring_dists)
    extras, needs = model.index(0, 0), model.index(1, 0)
    assert not model.hasChildren(extras)
    assert model.hasChildren(needs)
    # consistent with fetchMore
    for index in (extras, needs):
        if model.canFetchMore(index):
            model.fetchMore(index)
    assert model.rowCount(extras) == 0
    assert [model.index(i, 0, needs).data() for i in range(model.rowCount(needs))] == [
        "packaging"
    ]
    # resolved once per item, not on every hasChildren call
    calls = []
    real = mod.load_dist_info
    monkeypatch.setattr(mod, "load_dist_info", lambda n: calls.append(n) or real(n))
    fresh = itemmodels.ImportlibTreeModel(requiring_dists)
    for _ in range(3):
        fresh.hasChildren(fresh.index(0, 0))
        fresh.hasChildren(fresh.index(1, 0))
    fresh.fetchMore(fresh.index(1, 0))
    assert sorted(calls) == sorted([
        "notinstalledxyz",
        "alsomissingxyz",
        "notinstalledxyz",
        "packaging",
    ])
