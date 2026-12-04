"""Pie charts, shared by the backend tests of `PieChartView`."""

from __future__ import annotations

import math

from attrs import Factory

from composeui.core.view import MainView, PieChartView, Slice, VerticalView, child, define_view

#: a total of 1000: Fun and Gifts, the smallest past `max_slices`, go into the rest, Fun as
#: Transport's equal comes after it; Unknown isn't drawn
EXPENSES = [
    Slice("Rent", 500),
    Slice("Food", 250),
    Slice("Transport", 100),
    Slice("Fun", 100),
    Slice("Unknown", math.nan),
    Slice("Gifts", 50),
]


@define_view
class PiesView(VerticalView):
    #: a ring, its rest last: Rent 0 to 0.5 of a turn, Food to 0.75, Transport to 0.85,
    #: Other to 1
    expenses: PieChartView = child(
        PieChartView, title="Expenses", slices=EXPENSES, max_slices=4, hole=0.5
    )
    #: a pie, a slice of the app's color: Yes from 0 to 0.6 of a turn, No to 1
    votes: PieChartView = child(
        PieChartView,
        title="Votes",
        slices=[Slice("Yes", 60, color="#228833"), Slice("No", 40)],
        height=160,
    )


@define_view
class PiesMainView(MainView):
    app_title = "Pies"
    extension = ".pies"

    pies: PiesView = Factory(PiesView)
