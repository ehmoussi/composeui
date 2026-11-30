"""Color scales' legends and colored tables, shared by the backend tests."""

from __future__ import annotations

import math

import attrs
from attrs import Factory

from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    ColorLegendView,
    Column,
    ListSource,
    MainView,
    RecordTableView,
    SourceTableView,
    VerticalView,
    child,
    define_view,
)


@define_view
class LegendsView(VerticalView):
    #: a scale with its own range
    temperature: ColorLegendView = child(
        ColorLegendView, scale=ColorScale.sequential(low=0, high=10), title="Temperature (K)"
    )
    #: a scale without a range until the app gives it one
    stress: ColorLegendView = child(ColorLegendView, scale=ColorScale.diverging())


@define_view
class ColorsMainView(MainView):
    app_title = "Colors"
    extension = ".colors"

    legends: LegendsView = Factory(LegendsView)


@attrs.frozen
class Sample:
    name: str
    temperature: float


#: the rows of the colored tables: their temperatures from 0 to 10, and one unknown
SAMPLES = (Sample("a", 0.0), Sample("b", 5.0), Sample("c", 10.0), Sample("d", math.nan))


@define_view
class ColoredTablesView(VerticalView):
    #: a small table, its temperatures colored, a scale without a range
    records: RecordTableView[Sample] = child(
        RecordTableView[Sample],
        columns=[
            Column("name", "Name", filterable=True),
            Column("temperature", "Temperature", color_scale=ColorScale.sequential()),
        ],
        records=list(SAMPLES),
    )
    #: a large table of the same rows, colored the same
    source: SourceTableView = child(
        SourceTableView,
        source=ListSource(Sample, {"name": "Name", "temperature": "Temperature"}, SAMPLES),
        column_colors={"temperature": ColorScale.sequential()},
        filterable_columns=["name"],
    )


@define_view
class ColoredTablesMainView(MainView):
    app_title = "Colored tables"
    extension = ".colored"

    tables: ColoredTablesView = Factory(ColoredTablesView)
