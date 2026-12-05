"""Fixtures shared by the Qt tests."""

from __future__ import annotations

import gc
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(autouse=True)
def _collect_between_tests() -> Iterator[None]:
    """Destroy the windows tests leave to the garbage collector only between tests, hidden.

    Collected while pyqtgraph paints (its items paint in Python, where a collection can
    run), a window's widgets die under a painter, which crashes.
    """
    gc.collect()
    gc.disable()
    yield
    # pytest loads this file without the pyside6 extra too, whose absence skips the tests
    from qtpy.QtWidgets import QApplication  # noqa: PLC0415 (its backend only)

    # a window or a dialog a test leaves shown, which the collection may not destroy yet,
    # takes the pointer's moves of the next tests, and a modal one blocks their windows
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.hide()
    gc.enable()
    gc.collect()
