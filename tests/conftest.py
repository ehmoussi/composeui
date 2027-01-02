"""Settings shared by the tests."""

from __future__ import annotations

import gc
import importlib.util
import os
import sys
from typing import TYPE_CHECKING, NoReturn

import pytest
from hypothesis import settings

from composeui.core.application import ALLOWED_HOSTS_VARIABLE
from composeui.core.registry import _entry_points
from tests.contracts.worked_views import WorkedViews
from tests.slow_runner import LATENESS, make_late

if TYPE_CHECKING:
    from collections.abc import Iterator

# no time limit per example: a loaded or slow runner (`make test`'s workers, Windows CI on
# Python 3.9) takes longer than Hypothesis's 200 ms, which fails a correct property
settings.register_profile("composeui", settings.get_profile("default"), deadline=None)
# on CI, Hypothesis's own profile: the same examples each run (`derandomize`), without a
# time limit, so that a pull request fails for its change, not for a new random draw
settings.load_profile("ci" if os.environ.get("CI") else "composeui")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--slow-runner",
        choices=sorted(LATENESS),
        help="make one side of the tests' races late, as on a slow runner (tests/slow_runner.py)",
    )


#: the patches of `--slow-runner`, for the whole run
_SLOW_RUNNER = pytest.MonkeyPatch()


#: the catalogue of the earthquakes application and analysis, for the whole run
_CATALOGUE = pytest.MonkeyPatch()


def pytest_configure(config: pytest.Config) -> None:
    lateness = config.getoption("--slow-runner")
    if lateness is not None:
        make_late(lateness, _SLOW_RUNNER)
    if not hasattr(config, "workerinput"):  # the process that pytest-xdist's workers report to
        config.pluginmanager.register(WorkedViews())
    if importlib.util.find_spec("polars") is not None:
        from examples.earthquakes import application, dashboard  # noqa: PLC0415 (with Polars)

        # the sample: the tests that start the app don't download the catalogue (21 MB)
        _CATALOGUE.setattr(application, "CATALOGUE", dashboard.SAMPLE)
        if importlib.util.find_spec("matplotlib") is not None:
            from examples.earthquakes import analysis_app  # noqa: PLC0415 (with Matplotlib)

            _CATALOGUE.setattr(analysis_app, "CATALOGUE", dashboard.SAMPLE)


def pytest_unconfigure() -> None:
    _SLOW_RUNNER.undo()
    _CATALOGUE.undo()


@pytest.fixture
def packages(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give the test its own `sys.path`, and forget the packages that it installs there."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    _entry_points.cache_clear()
    yield
    _entry_points.cache_clear()
    for name in (
        "fake_widgets",
        "broken_widgets",
        "tests_solid",
        "tests_turn",
        "fake_paper",
        "fake_stamps",
        "fake_seal",
    ):
        sys.modules.pop(name, None)


#: whether the pyside6 extra is installed: else pytest-qt can't start (run pytest with
#: `-p no:pytest-qt`), and no Qt test can run
HAS_QT = importlib.util.find_spec("PySide6") is not None
#: the folders whose every test needs an extra that isn't installed
collect_ignore_glob = [] if HAS_QT else ["qtcore/*"]

if not HAS_QT:

    @pytest.fixture
    def qtbot() -> NoReturn:
        """Skip a Qt test, as pytest-qt's own fixture would need Qt."""
        # ty misbinds pytest's decorated helpers; the public exception keeps the outcome
        reason = "Qt isn't installed: the pyside6 extra"
        raise pytest.skip.Exception(reason)


@pytest.fixture(autouse=True)
def no_allowed_hosts_of_the_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve only the names that a test gives: a developer's shell may allow others."""
    monkeypatch.delenv(ALLOWED_HOSTS_VARIABLE, raising=False)


@pytest.fixture(autouse=True)
def collect_garbage_on_the_main_thread() -> Iterator[None]:
    """Collect once each test is over, here, and never on the thread of a job.

    PySide can crash when another thread collects a main view that a test dropped: a
    `QMainWindow` and its `QToolBar` are enough. It deletes them later, on the main thread, and
    a worker dies with a segmentation fault wherever that thread is. This was 1 run in 25.

    The objects left are frozen: the next collection skips them. A full collection of a worker's
    whole heap took about 450 ms, 70% of the suite's time; one of only the last test's objects
    takes a few milliseconds.
    """
    gc.disable()
    yield
    gc.collect()
    gc.freeze()
