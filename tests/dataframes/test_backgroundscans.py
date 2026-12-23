"""Column scans off the GUI thread: `BackgroundScans` and the models using it."""

import threading

import numpy as np
import pandas as pd

from prettyqt import constants
from prettyqt.dataframes import frames, pandasmodels
from prettyqt.dataframes.pandasmodels.backgroundscans import BackgroundScans


Roles = pandasmodels.DataFrameModel.Roles
PENDING = BackgroundScans.PENDING


def test_scans_compute_once_and_emit(qtbot):
    scans = BackgroundScans()
    calls = []

    def scan():
        calls.append(1)
        return 42

    with qtbot.waitSignal(scans.ready) as blocker:
        assert scans.get("k", scan) is PENDING
        assert scans.get("k", scan) is PENDING  # queued once
        assert scans.is_pending()
    assert blocker.args == ["k", 42]
    assert scans.get("k", scan) == 42
    assert calls == [1]
    assert not scans.is_pending()


def test_reset_drops_running_and_queued_scans(qtbot):
    scans = BackgroundScans()
    started, release = threading.Event(), threading.Event()
    results = []
    scans.ready.connect(lambda key, value: results.append((key, value)))

    def slow():
        started.set()
        release.wait(5)
        return "old"

    assert scans.get("a", slow) is PENDING
    assert scans.get("b", lambda: "queued") is PENDING
    qtbot.waitUntil(started.is_set)  # the worker starts from the event loop
    scans.reset()  # e.g. the frame was replaced
    with qtbot.waitSignal(scans.ready) as blocker:
        assert scans.get("a", lambda: "new") is PENDING
        release.set()
    assert blocker.args == ["a", "new"]
    qtbot.wait(50)
    assert results == [("a", "new")]  # neither "old" nor the dropped "b"


def test_discard_drops_one_key(qtbot):
    scans = BackgroundScans()
    release = threading.Event()
    results = []
    scans.ready.connect(lambda key, value: results.append((key, value)))
    scans.get("a", lambda: release.wait(5) and "old")
    scans.get("b", lambda: "b")
    scans.discard("a")  # e.g. a cell of column "a" was edited
    release.set()
    qtbot.waitUntil(lambda: ("b", "b") in results)
    qtbot.wait(20)
    assert results == [("b", "b")]
    with qtbot.waitSignal(scans.ready) as blocker:
        assert scans.get("a", lambda: "new") is PENDING
    assert blocker.args == ["a", "new"]


def test_discarded_scans_in_the_queue_do_not_run(qtbot):
    scans = BackgroundScans()
    ran = []
    for number in range(3):  # e.g. three edits of a column before the worker starts
        scans.get("a", lambda number=number: ran.append(number) or number)
        if number < 2:
            scans.discard("a")
    with qtbot.waitSignal(scans.ready) as blocker:
        pass
    assert blocker.args == ["a", 2]
    assert ran == [2]


def test_set_drops_a_running_scan(qtbot):
    scans = BackgroundScans()
    started, release = threading.Event(), threading.Event()
    results = []
    scans.ready.connect(lambda key, value: results.append((key, value)))
    scans.get("a", lambda: started.set() or (release.wait(5) and "old"))
    qtbot.waitUntil(started.is_set)
    scans.set("a", "new")
    scans.get("b", lambda: "b")
    release.set()
    qtbot.waitUntil(lambda: ("b", "b") in results)
    assert results == [("b", "b")]
    assert scans.get("a", lambda: "unused") == "new"


def test_failed_scan_gives_none(qtbot):
    scans = BackgroundScans()

    def broken():
        raise ValueError

    with qtbot.waitSignal(scans.ready) as blocker:
        scans.get("k", broken)
    assert blocker.args == ["k", None]


def large_model(df: pd.DataFrame, **kwargs) -> pandasmodels.DataFrameModel:
    model = pandasmodels.DataFrameModel(df, color_values=True, **kwargs)
    model.sync_scan_rows = 0  # treat every frame as large
    return model


def test_dataframemodel_colours_arrive_after_scan(qtbot):
    model = large_model(pd.DataFrame({"n": [10, 20, 30], "b": [True, False, True]}))
    first, last = model.index(0, 0), model.index(2, 0)
    with qtbot.waitSignal(model.dataChanged) as blocker:
        # not known yet: shown without colour instead of blocking
        assert model.data(first, constants.BACKGROUND_ROLE) is None
        assert model.data(first, Roles.NormalizedRole) is None
        assert model.data(first, constants.DISPLAY_ROLE) == "10"
        assert model.is_scanning()
    top_left, bottom_right, roles = blocker.args
    assert (top_left.row(), top_left.column()) == (0, 0)
    assert (bottom_right.row(), bottom_right.column()) == (2, 0)
    assert int(constants.BACKGROUND_ROLE) in roles
    assert not model.is_scanning()
    assert model.data(first, Roles.NormalizedRole) == 0.0
    assert model.data(last, Roles.NormalizedRole) == 1.0
    assert model.data(first, constants.BACKGROUND_ROLE) is not None
    # booleans need no scan
    assert model.data(model.index(0, 1), constants.BACKGROUND_ROLE) is not None


def test_dataframemodel_drops_range_of_replaced_frame(qtbot):
    model = large_model(pd.DataFrame({"n": np.arange(3.0)}))
    model.data(model.index(0, 0), Roles.NormalizedRole)  # scan of the old frame
    model.df = pd.DataFrame({"n": [5.0, 15.0, 10.0]})
    with qtbot.waitSignal(model.dataChanged):
        assert model.data(model.index(2, 0), Roles.NormalizedRole) is None
    qtbot.waitUntil(lambda: not model.is_scanning())
    assert model.data(model.index(2, 0), Roles.NormalizedRole) == 0.5


def test_dataframemodel_prefetch_computes_range_in_place():
    model = large_model(pd.DataFrame({"n": [1.0, 3.0, 2.0]}))
    worker = threading.Thread(target=model.prefetch, args=(0, 2))
    worker.start()
    worker.join()
    # the prefetch worker computed the range: no scan needed on the GUI thread
    assert model.data(model.index(2, 0), Roles.NormalizedRole) == 0.5
    assert not model.is_scanning()


def test_schemamodel_null_counts_arrive_after_scan(qtbot):
    df = pd.DataFrame({"a": [1.0, None, None], "b": ["x", "y", None]})
    model = pandasmodels.SchemaModel(df)
    model.sync_scan_rows = 0
    index = model.index(0, 2)
    with qtbot.waitSignal(model.dataChanged):
        assert model.data(index, constants.DISPLAY_ROLE) == "…"
    qtbot.waitUntil(lambda: not model.is_scanning())
    assert model.data(index, constants.DISPLAY_ROLE) == "2"
    assert model.data(model.index(1, 2), constants.SORT_ROLE) == 1  # right away
    assert model.data(model.index(1, 2), constants.DISPLAY_ROLE) == "1"


def test_column_profile_computed_in_background(qtbot):
    from prettyqt.dataframes import pandaswidgets

    df = pd.DataFrame({"a": [1, 2, 2, None], "b": ["x", "y", "y", "y"]})
    widget = pandaswidgets.ColumnProfileWidget()
    qtbot.addWidget(widget)
    widget.sync_scan_rows = 0
    with qtbot.waitSignal(widget.stats_ready) as blocker:
        widget.set_column(df, "a")
        widget.set_column(df, "b")  # the pending result for "a" is dropped
        assert widget.value_labels["Unique"].text() == "…"
        assert widget.is_scanning()
    info, stats = blocker.args
    assert info.name == "b"
    assert stats.top[0] == ("y", 3)
    assert widget.value_labels["Unique"].text() == "2"
    qtbot.wait(50)
    assert widget.value_labels["Unique"].text() == "2"  # no late result for "a"


def test_set_stats_drops_the_pending_column(qtbot):
    from prettyqt.dataframes import pandaswidgets

    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "y"]})
    source = frames.as_source(df)
    widget = pandaswidgets.ColumnProfileWidget()
    qtbot.addWidget(widget)
    widget.sync_scan_rows = 0
    widget.set_column(df, "a")
    widget.set_stats(source.columns[1], source.describe(1))  # computed elsewhere
    assert not widget.is_scanning()
    qtbot.wait(150)
    assert "<b>b</b>" in widget.title.text()
    assert widget.value_labels["Unique"].text() == "2"
