"""The view of a column that takes its spare height (`FILL`), whatever renders it."""

from __future__ import annotations

import attrs
import pytest

from composeui.core._views.base import filled_view
from composeui.core.view import (
    FILL,
    ConsoleView,
    LabelView,
    MainView,
    TableView,
    child,
    define_view,
)


@define_view
class TableFillsView(MainView):
    rows: TableView = attrs.field(factory=TableView, metadata={FILL: True})


@define_view
class TwoFillsView(MainView):
    first: ConsoleView = attrs.field(factory=ConsoleView, metadata={FILL: True})
    between: LabelView = child(LabelView, text="Second")
    second: ConsoleView = attrs.field(factory=ConsoleView, metadata={FILL: True})


@pytest.mark.parametrize(
    ("view_class", "error"),
    [
        (TableFillsView, r"TableFillsView\.rows .* its view can't fill"),
        (TwoFillsView, r"TwoFillsView\.second .* another field of the column does"),
    ],
    ids=["a view that can't fill", "a second fill"],
)
def test_a_column_refuses_a_fill_it_cannot_give(view_class: type[MainView], error: str) -> None:
    with pytest.raises(TypeError, match=error):
        filled_view(view_class())
