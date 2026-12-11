"""Shared pytest fixtures."""

import os
import sys
from typing import TYPE_CHECKING

import pytest

from prettyqt import constants, gui, widgets
from prettyqt.qt import QtCore


if TYPE_CHECKING:
    from prettyqt.qt import QtWidgets


@pytest.hookimpl(trylast=True)  # after pytest-xvfb started its server
def pytest_configure(config: pytest.Config):
    """Keep test windows off the screen.

    On a Wayland desktop Qt prefers Wayland even when pytest-xvfb has started a
    virtual X server (it only sets DISPLAY), so windows popped up on the real
    screen. Use the virtual X server (xcb) when it runs, else draw offscreen. An
    explicit QT_QPA_PLATFORM wins.
    """
    if "QT_QPA_PLATFORM" in os.environ or not sys.platform.startswith("linux"):
        return
    try:
        import pytest_xvfb
    except ImportError:
        xvfb_running = False
    else:
        xvfb_running = pytest_xvfb.xvfb_instance is not None
    if xvfb_running:
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    elif os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    else:
        return
    # Chromium's GPU process finds no surface there and crashes QtWebEngine
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")


# import pytest


@pytest.fixture
def tablewidget():
    widget = widgets.TableWidget()
    widget.setColumnCount(3)
    widget.insertRow(0)
    widget.setHorizontalHeaderLabels(["LIB", "CELL", "area"])
    item = widgets.TableWidgetItem("test")
    widget.setItem(0, 0, item)
    widget.setItem(1, 1, widgets.TableWidgetItem("test"))
    return widget


@pytest.fixture
def qtbot(qtbot):
    """pytest-qt's qtbot, keeping the widgets given to addWidget until it closed them.

    pytest-qt holds them weakly: a widget only the test function referenced is
    deleted when the function returns, before pytest-qt processes the pending
    events and closes it (and with it the models / proxies it owns).
    """
    kept = []
    add_widget = qtbot.addWidget

    def keep_widget(widget, **kwargs):
        kept.append(widget)
        add_widget(widget, **kwargs)

    qtbot.addWidget = qtbot.add_widget = keep_widget
    yield qtbot
    kept.clear()


@pytest.fixture(scope="session")
def qapp_cls():
    return widgets.Application


@pytest.fixture(scope="session")
def qapp_args():
    return sys.argv


class QtTester:
    @staticmethod
    def send_keypress(widget: QtWidgets.QWidget, key):
        event = gui.QKeyEvent(
            QtCore.QEvent.Type.KeyPress,
            key,
            constants.KeyboardModifier(0),  # type: ignore
        )
        widgets.Application.sendEvent(widget, event)

    @staticmethod
    def send_mousepress(widget: QtWidgets.QWidget, key):
        event = gui.QMouseEvent(  # type: ignore
            QtCore.QEvent.Type.MouseButtonRelease,
            QtCore.QPointF(0, 0),
            QtCore.QPointF(0, 0),
            key,
            constants.MouseButton.NoButton,
            constants.KeyboardModifier(0),  # type: ignore
        )
        widgets.Application.sendEvent(widget, event)

    @staticmethod
    def send_mousemove(
        widget: QtWidgets.QWidget, target: QtCore.QPointF | None = None, delay: int = 0
    ):
        if target is None:
            target = QtCore.QPointF(0, 0)
        event = gui.QMouseEvent(  # type: ignore
            QtCore.QEvent.Type.MouseButtonRelease,
            target,
            QtCore.QPointF(0, 0),
            constants.MouseButton.NoButton,
            constants.MouseButton.NoButton,
            constants.KeyboardModifier(0),  # type: ignore
        )
        widgets.Application.sendEvent(widget, event)

    # @staticmethod
    # def test_model(model: QtCore.QAbstractItemModel, force_py: bool = False):
    #     tester = modeltest.ModelTester(model)
    #     tester.check(force_py=force_py)
    #     tester._cleanup()


@pytest.fixture
def qttester() -> type[QtTester]:
    return QtTester
