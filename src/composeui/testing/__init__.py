"""Tests for a widget of your own, run on each backend that it has.

It needs pytest and pytest-asyncio, which the `testing` extra installs. The tools of each backend
are in `composeui.testing.qt`, `composeui.testing.textual` and `composeui.testing.web`.
"""

from __future__ import annotations

import pytest

# before they are imported: pytest then tells the values of an assertion that fails there
pytest.register_assert_rewrite("composeui.testing.rules", "composeui.testing.web")

from composeui.testing.rules import (  # noqa: E402 (once registered)
    SelectionWidgetTests,
    ValueWidgetTests,
    WidgetTests,
)

__all__ = ["SelectionWidgetTests", "ValueWidgetTests", "WidgetTests"]
