"""Review of the file system models (FSSpecTreeModel, StorageInfoModel)."""

import pytest

from prettyqt import constants, core, itemmodels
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


# rename


def test_fsspec_rename_loaded_folder_removes_children(mem_model, qtbot):
    """The children of a renamed folder go away with rowsRemoved, not silently."""
    model = mem_model
    _names(model, "/d/sub")
    child = core.PersistentModelIndex(model.index("/d/sub/c.txt"))
    d = model.index("/d")
    with qtbot.waitSignal(model.rowsRemoved) as blocker:
        assert model.rename("/d", "e")
    assert blocker.args[1:] == [0, 2]
    assert not child.isValid()
    assert model.rowCount(d) == 0
    assert model.canFetchMore(d)
    assert _names(model, "/e/sub") == ["c.txt"]
    assert model.filePath(model.index("/e/sub/c.txt")) == "/e/sub/c.txt"


def test_fsspec_rename_emits_data_changed_for_row(mem_model, qtbot):
    model = mem_model
    index = model.index("/z.txt")
    last = model.columnCount() - 1
    with qtbot.waitSignal(model.dataChanged) as blocker:
        assert model.setData(index, "y.txt")
    assert blocker.args[0].column() == 0
    assert blocker.args[1].column() == last


def test_fsspec_rename_does_not_overwrite(mem_model):
    model = mem_model
    fs = model.fs
    fs.pipe("/d/x.txt", b"x")
    model.refresh("/d")
    assert not model.rename("/d/x.txt", "b.txt")
    assert not model.setData(model.index("/d/x.txt"), "a.py")
    assert fs.cat("/d/b.txt") == b"xx"
    assert fs.cat("/d/x.txt") == b"x"


def test_fsspec_rename_refuses_separator(mem_model):
    """Like QFileSystemModel: a new name with a separator would move the file."""
    model = mem_model
    assert not model.rename("/d/a.py", "sub/a.py")
    assert model.fs.exists("/d/a.py")


def test_fsspec_rename_top_level_item_keeps_absolute_path(mem_model, monkeypatch):
    """Renaming "/z.txt" must target "/y.txt", not "y.txt" (relative to the CWD)."""
    model = mem_model
    fs = model.fs
    targets = []
    mv = fs.mv

    def spy(path1, path2, **kwargs):
        targets.append(path2)
        return mv(path1, path2, **kwargs)

    monkeypatch.setattr(fs, "mv", spy)
    assert model.rename("/z.txt", "y.txt")
    assert targets == ["/y.txt"]
    mime = model.mimeData([model.index("/d/b.txt")])
    # dropped onto a top-level file: goes to its folder, the root.
    assert model.dropMimeData(mime, MOVE, -1, 0, model.index("/y.txt"))
    assert targets[-1] == "/b.txt"


# drag and drop


def test_fsspec_drop_does_not_overwrite(mem_model):
    model = mem_model
    fs = model.fs
    fs.pipe("/d/sub/z.txt", b"other")
    mime = model.mimeData([model.index("/z.txt")])
    assert not model.dropMimeData(mime, MOVE, -1, 0, model.index("/d/sub"))
    assert not model.dropMimeData(mime, COPY, -1, 0, model.index("/d/sub"))
    assert fs.cat("/d/sub/z.txt") == b"other"
    assert fs.exists("/z.txt")


# mkdir


def test_fsspec_mkdir_keeps_siblings(mem_model):
    """Creating a folder inserts one row: indexes into sibling folders stay valid."""
    model = mem_model
    _names(model, "/d/sub")
    child = core.PersistentModelIndex(model.index("/d/sub/c.txt"))
    index = model.mkdir("/d", "new")
    assert index.isValid()
    assert model.filePath(index) == "/d/new"
    assert child.isValid()
    assert child.data() == "c.txt"
    assert _names(model, "/d") == ["new", "sub", "a.py", "b.txt"]


def test_fsspec_mkdir_on_invisible_root(qapp, mem_model):
    model = fsspecmodel.FSSpecTreeModel("memory", root="/d", show_root=True)
    assert not model.mkdir(core.ModelIndex(), "x").isValid()
    assert not model.fs.exists("/x")
    assert model.mkdir(model.index(0, 0), "x").isValid()
    assert model.fs.isdir("/d/x")


# StorageInfoModel


class FakeVolume(core.StorageInfo):
    def __init__(self, name: str, total: int, ready: bool = True):
        super().__init__()
        self._name = name
        self._total = total
        self._ready = ready
        self.refreshed = 0

    def rootPath(self):
        return self._name

    def bytesTotal(self):
        return self._total

    def bytesFree(self):
        return self._total // 2

    def bytesAvailable(self):
        return self._total // 4

    def isReady(self):
        return self._ready

    def refresh(self):
        self.refreshed += 1


GIB = 1024**3


@pytest.mark.parametrize("column", [4, 5, 6])
def test_storageinfo_sorts_sizes_by_bytes(qapp, column):
    """Sizes sort by their byte count, not by the formatted text ("9 GiB" > "10 TiB")."""
    volumes = [FakeVolume("a", 9 * GIB), FakeVolume("b", 10 * 1024 * GIB)]
    volumes.append(FakeVolume("c", 10 * GIB))
    model = itemmodels.StorageInfoModel(volumes)
    divisor = {4: 1, 5: 2, 6: 4}[column]
    assert model.index(0, column).data(constants.SORT_ROLE) == 9 * GIB // divisor
    model.sort(column, constants.ASCENDING)
    assert [model.index(i, 0).data() for i in range(3)] == ["a", "c", "b"]


def test_storageinfo_sorts_check_columns(qapp):
    model = itemmodels.StorageInfoModel([FakeVolume("a", 1), FakeVolume("b", 1, False)])
    model.sort(7, constants.ASCENDING)
    assert [model.index(i, 0).data() for i in range(2)] == ["b", "a"]


def test_storageinfo_refresh(qapp, qtbot):
    volumes = [FakeVolume("a", 1), FakeVolume("b", 2)]
    model = itemmodels.StorageInfoModel(volumes)
    with qtbot.waitSignal(model.dataChanged) as blocker:
        model.refresh()
    assert [v.refreshed for v in volumes] == [1, 1]
    top_left, bottom_right = blocker.args[:2]
    assert (top_left.row(), top_left.column()) == (0, 0)
    assert (bottom_right.row(), bottom_right.column()) == (1, model.columnCount() - 1)
    empty = itemmodels.StorageInfoModel([])
    with qtbot.assertNotEmitted(empty.dataChanged):
        empty.refresh()
