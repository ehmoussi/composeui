"""The view of a column that takes its spare height (`FILL`), whatever renders it."""

from __future__ import annotations

import attrs
import pytest

from composeui.core._views.base import filled_view, filled_views
from composeui.core.view import (
    FILL,
    ConsoleView,
    HorizontalView,
    LabelView,
    MainView,
    TableView,
    View,
    child,
    define_view,
)
from tests.filling import Actions, RunsRow


@define_view
class TableFillsView(MainView):
    rows: TableView = attrs.field(factory=TableView, metadata={FILL: True})


@define_view
class TwoFillsView(MainView):
    first: ConsoleView = attrs.field(factory=ConsoleView, metadata={FILL: True})
    between: LabelView = child(LabelView, text="Second")
    second: ConsoleView = attrs.field(factory=ConsoleView, metadata={FILL: True})


@define_view
class ButtonsFillView(MainView):
    buttons: Actions = attrs.field(factory=Actions, metadata={FILL: True})


@define_view
class TableFillsRow(HorizontalView):
    rows: TableView = attrs.field(factory=TableView, metadata={FILL: True})


@pytest.mark.parametrize(
    ("view_class", "error"),
    [
        (TableFillsView, r"TableFillsView\.rows .* its view can't fill"),
        (TwoFillsView, r"TwoFillsView\.second .* another field of the column does"),
        # its buttons keep their own widths, in lines at its top
        (ButtonsFillView, r"ButtonsFillView\.buttons .* its view can't fill"),
    ],
    ids=["a view that can't fill", "a second fill", "a row whose views take no share"],
)
def test_a_column_refuses_a_fill_it_cannot_give(view_class: type[MainView], error: str) -> None:
    with pytest.raises(TypeError, match=error):
        filled_view(view_class())


def test_a_row_takes_several_views_that_fill_but_refuses_one_that_cannot() -> None:
    row = RunsRow()

    filled: list[View] = [row.history, row.run]
    assert filled_views(row) == filled
    with pytest.raises(TypeError, match=r"TableFillsRow\.rows .* its view can't fill"):
        filled_views(TableFillsRow())
