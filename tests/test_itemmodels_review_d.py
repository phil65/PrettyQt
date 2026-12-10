"""Review of the file system models (FSSpecTreeModel, StorageInfoModel)."""

import pytest

from prettyqt import constants, core
from prettyqt.debugging import dump_model
from prettyqt.itemmodels import fsspecmodel


MOVE = constants.DropAction.MoveAction
COPY = constants.DropAction.CopyAction


@pytest.fixture
def mem_model(qapp):
    """Memory file system model with some files, the root is fetched."""
    model = fsspecmodel.FSSpecTreeModel("memory")
    fs = model.fs
    for path in fs.find("/", withdirs=True)[::-1]:
        fs.rm(path, recursive=True)
    for path in ["/d/b.txt", "/d/a.py", "/z.txt"]:
        fs.pipe(path, b"xx")
    fs.mkdir("/d/sub")
    fs.pipe("/d/sub/c.txt", b"x")
    model.refresh()
    return model


@pytest.fixture
def local_model(qapp, tmp_path):
    (tmp_path / "d" / "sub").mkdir(parents=True)
    (tmp_path / "d" / "b.txt").write_text("xx")
    (tmp_path / "d" / "sub" / "c.txt").write_text("x")
    (tmp_path / "z.txt").write_text("xx")
    return fsspecmodel.FSSpecTreeModel("file", root=tmp_path.as_posix())


def _names(model, path=None):
    parent = core.ModelIndex() if path is None else model.index(path)
    if model.canFetchMore(parent):
        model.fetchMore(parent)
    return [model.index(i, 0, parent).data() for i in range(model.rowCount(parent))]


# contract (FSSpecTreeModel is not in test_itemmodels_contract.py yet)


@pytest.mark.parametrize("show_root", [False, True])
def test_fsspec_contract_memory(mem_model, qtmodeltester, show_root):
    model = fsspecmodel.FSSpecTreeModel("memory", show_root=show_root)
    qtmodeltester.check(model, force_py=True)


def test_fsspec_contract_local(local_model, qtmodeltester):
    qtmodeltester.check(local_model, force_py=True)


class ChangeSpy:
    """Record begin / end signals and assert that changes are never nested."""

    PAIRS = (
        ("rowsAboutToBeInserted", "rowsInserted"),
        ("rowsAboutToBeRemoved", "rowsRemoved"),
        ("layoutAboutToBeChanged", "layoutChanged"),
        ("modelAboutToBeReset", "modelReset"),
    )

    def __init__(self, model):
        self.in_flight: str | None = None
        self.errors: list[str] = []
        for begin, end in self.PAIRS:
            getattr(model, begin).connect(lambda *_, b=begin: self._begin(b))
            getattr(model, end).connect(lambda *_, b=begin: self._end(b))

    def _begin(self, name: str):
        if self.in_flight is not None:
            self.errors.append(f"{name} while {self.in_flight} in flight")
        self.in_flight = name

    def _end(self, name: str):
        if self.in_flight != name:
            self.errors.append(f"end of {name}, but {self.in_flight} in flight")
        self.in_flight = None


def check_model(request, model):
    """Run pytest-qt's model checks once and disconnect again.

    Its tester can't stay connected for lazy models: it fetches unfetched folders
    on rowsInserted / modelReset before it clears its "change in flight" state.
    """
    from pytestqt.modeltest import ModelTester

    tester = ModelTester(request.config)
    try:
        tester.check(model, force_py=True)
    finally:
        tester._cleanup()


def test_fsspec_contract_while_modifying(mem_model, request):
    model = mem_model
    spy = ChangeSpy(model)
    _names(model, "/d/sub")
    steps = [
        lambda: model.sort(1, constants.DESCENDING),
        lambda: model.sort(0, constants.ASCENDING),
        lambda: model.mkdir("/d", "new").isValid(),
        lambda: model.rename("/d/sub", "sub2"),
        lambda: _names(model, "/d/sub2"),
        lambda: model.remove("/d/a.py"),
        lambda: model.dropMimeData(
            model.mimeData([model.index("/z.txt")]), MOVE, -1, 0, model.index("/d/new")
        ),
        lambda: model.refresh("/d"),
        lambda: model.setNameFilters(["*.txt"]),
        lambda: model.setRootPath("/d"),
    ]
    for step in steps:
        assert step() is not False
        check_model(request, model)
    assert spy.errors == []
    assert spy.in_flight is None


# lazy loading


def test_fsspec_file_is_not_fetched_as_folder(mem_model):
    """fs.ls() on a file lists the file itself: it must not become its own child."""
    model = mem_model
    index = model.index("/z.txt")
    assert not model.canFetchMore(index)
    model.fetchMore(index)
    model.refresh(index)
    assert model.rowCount(index) == 0
    assert not model.hasChildren(index)
    assert model.flags(index) & constants.NO_CHILDREN
    assert not model.flags(model.index("/d")) & constants.NO_CHILDREN


def test_fsspec_directory_loaded_after_rows_inserted(mem_model):
    """The directoryLoaded signal comes after the rows are in (like QFileSystemModel).

    A slot looking up a child must find it and must not fetch the folder again.
    """
    model = mem_model
    loaded = []

    def on_loaded(path):
        index = model.index(path)
        loaded.append((path, model.rowCount(index), model.index(f"{path}/c.txt")))

    model.directoryLoaded.connect(on_loaded)
    assert model.index("/d/sub/c.txt").isValid()
    assert [(p, n) for p, n, _ in loaded] == [("/d", 3), ("/d/sub", 1)]
    assert loaded[1][2].isValid()


def test_fsspec_dump(mem_model):
    text = dump_model(mem_model, fetch_more=True)
    assert "c.txt" in text
