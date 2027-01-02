"""Check, once a run of every shared test ends, that a test worked each view of `VIEWS`.

Each test notes the views that its driver worked (the `driver` fixture), and pytest sends the
notes with the test's report: the tests run in several processes, and no test sees the others'.
The run then fails for a view declared without a test that works it, on each backend that shows it.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Set as AbstractSet

    from composeui.core.registry import RendererType

#: the name of a test's note: the backend, then the keys of the views worked
NOTE = "worked_views"


class WorkedViews:
    """The plugin of the process that receives every report (`tests/conftest.py`)."""

    def __init__(self) -> None:
        self._worked: dict[str, set[str]] = {}
        self._wrong: list[str] = []

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        for name, note in report.user_properties:
            if name == NOTE:
                assert isinstance(note, (list, tuple))
                backend, *keys = note
                self._worked.setdefault(backend, set()).update(keys)

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if session.exitstatus != pytest.ExitCode.OK or not _runs_every_test(session.config):
            return
        from composeui.core.registry import RendererType  # noqa: PLC0415 (once the tests ran)

        # a backend whose extra isn't installed notes nothing
        for backend, worked in sorted(self._worked.items()):
            self._wrong += views_not_worked(getattr(RendererType, backend), worked)
        if self._wrong:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        if self._wrong:
            terminalreporter.section("views declared without a shared test", red=True)
            for line in self._wrong:
                terminalreporter.write_line(line)


def views_not_worked(backend: RendererType, worked: AbstractSet[str]) -> list[str]:
    """Name the views of `VIEWS` that `backend` shows and that are not in `worked`."""
    from composeui.core.registry import has_renderer  # noqa: PLC0415 (once the tests ran)
    from tests.contracts.driver import WORKED_VIEWS  # noqa: PLC0415 (once the tests ran)

    return [
        f"{key!r} is in a `VIEWS` of tests/contracts/driver, but no test works it on {backend.name}"
        for key in sorted(WORKED_VIEWS - worked)
        if has_renderer(backend, key)
    ]


def _runs_every_test(config: pytest.Config) -> bool:
    """Tell whether the run takes this whole folder: a part of it works only some views."""
    folder = Path(__file__).parent
    paths = [Path(config.invocation_params.dir, argument) for argument in config.args]
    return any(path.resolve() in {folder, *folder.parents} for path in paths) and not any(
        config.getoption(option, None)
        for option in ("keyword", "deselect", "ignore", "ignore_glob", "lf", "stepwise")
    )
