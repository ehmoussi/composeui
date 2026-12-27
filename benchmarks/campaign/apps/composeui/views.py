"""The views of the page and their places; `explorer.py` makes them work."""

from __future__ import annotations

import attrs
import composeui as cui

from campaign import INPUTS, RESULTS, SIZES, TIMES
from charts import MASS_AXES, PRESSURE_AXES, PointsAxes
from live_controls import EachClickButtonView, LiveRangeView
from runs import FILTERS, RunFilter

POINTS_HEIGHT, SMALL_HEIGHT, TABLE_HEIGHT = 250, 188, 180


@cui.define_view
class ChartFrame(cui.VerticalView):
    """A chart in a frame that has its title: a group of this name for a screen reader."""

    chart: cui.ChartView = cui.child(cui.ChartView, show_toolbar=False)


def _chart(title: str, x: cui.Axis, y: cui.Axis, height: int) -> ChartFrame:
    chart = cui.ChartView(x=x, y=y, height=height, show_toolbar=False)
    return ChartFrame(frame=cui.Frame(title=title), chart=chart)


def _points_chart(title: str, axes: PointsAxes) -> ChartFrame:
    x = cui.Axis(axes.x, minimum=axes.x_limits[0], maximum=axes.x_limits[1])
    y = cui.Axis(axes.y, minimum=axes.y_limits[0], maximum=axes.y_limits[1])
    return _chart(title, x, y, POINTS_HEIGHT)


def _histogram(title: str, x: str) -> ChartFrame:
    return _chart(title, cui.Axis(x), cui.Axis("Runs", minimum=0), SMALL_HEIGHT)


@cui.define_view
class FilterView(cui.VerticalView):
    """A range slider under its label and its two values."""

    title: cui.LabelView = cui.child(cui.LabelView)
    slider: LiveRangeView = cui.child(LiveRangeView)


def _filter(run_filter: RunFilter) -> FilterView:
    low, high = run_filter.limits
    slider = LiveRangeView(
        minimum=low,
        maximum=high,
        step=run_filter.step,
        value=run_filter.limits,
        low_text=f"{run_filter.column}, one end",
        high_text=f"{run_filter.column}, other end",
    )
    return FilterView(slider=slider)


@cui.define_view
class FiltersView(cui.VerticalView):
    temperature: FilterView = cui.child(_filter, FILTERS[0])
    mass: FilterView = cui.child(_filter, FILTERS[1])
    pressure: FilterView = cui.child(_filter, FILTERS[2])
    cost: FilterView = cui.child(_filter, FILTERS[3])
    fins: FilterView = cui.child(_filter, FILTERS[4])
    speed: FilterView = cui.child(_filter, FILTERS[5])

    def of(self, run_filter: RunFilter) -> FilterView:
        view: FilterView = getattr(self, run_filter.key)
        return view


@cui.define_view
class DecisionButtons(cui.HorizontalView):
    keep: EachClickButtonView = cui.child(EachClickButtonView, text="Keep")
    reject: EachClickButtonView = cui.child(EachClickButtonView, text="Reject")
    clear: EachClickButtonView = cui.child(EachClickButtonView, text="Clear")


@cui.define_view
class StepButtons(cui.HorizontalView):
    undo: EachClickButtonView = cui.child(EachClickButtonView, text="Undo")
    redo: EachClickButtonView = cui.child(EachClickButtonView, text="Redo")


@cui.define_view
class SideView(cui.VerticalView):
    campaign: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView,
        label="Campaign",
        values={size: size for size in SIZES},
        value=next(iter(SIZES)),
    )
    count: cui.LabelView = cui.child(cui.LabelView, role=cui.TextRole.SUBTITLE)
    filters: FiltersView = cui.child(FiltersView)
    reset: cui.ButtonView = cui.child(
        cui.ButtonView, text="Reset filters", variant=cui.ButtonVariant.SECONDARY
    )
    pointed: cui.LabelView = cui.child(cui.LabelView)
    current: cui.LabelView = cui.child(cui.LabelView)
    decide: DecisionButtons = cui.child(DecisionButtons)
    decided: cui.LabelView = cui.child(cui.LabelView)
    steps: StepButtons = cui.child(StepButtons)
    message: cui.LabelView = cui.child(cui.LabelView, role=cui.TextRole.WARNING)


@cui.define_view
class PointsRow(cui.HorizontalView):
    mass: ChartFrame = cui.child(_points_chart, "Mass and temperature", MASS_AXES)
    pressure: ChartFrame = cui.child(_points_chart, "Pressure and cost", PRESSURE_AXES)


_TIME = cui.Axis("Time (s)", minimum=TIMES[0], maximum=TIMES[-1])


@cui.define_view
class SmallRow(cui.HorizontalView):
    warm_up: ChartFrame = cui.child(
        _chart, "Warm-up", _TIME, cui.Axis("Temperature (°C)", minimum=0), SMALL_HEIGHT
    )
    heights: ChartFrame = cui.child(_histogram, "Fin heights", "Fin height (mm)")
    powers: ChartFrame = cui.child(_histogram, "Powers", "Power (W)")


_DECIMALS = {**{name: decimals for name, (_, _, decimals) in INPUTS.items()}, **RESULTS}


@cui.define_view
class RunsView(cui.VerticalView):
    """The table, in a frame that gives it its name: a table of ComposeUI takes none."""

    table: cui.SourceTableView = cui.child(
        cui.SourceTableView,
        column_formats={name: f".{decimals}f" for name, decimals in _DECIMALS.items()},
        max_height=TABLE_HEIGHT,
        shows_row_numbers=False,
        export_filename="runs.csv",
        texts={"export": "Download CSV"},
    )


@cui.define_view
class ResultsView(cui.VerticalView):
    points: PointsRow = cui.child(PointsRow)
    small: SmallRow = cui.child(SmallRow)
    runs: RunsView = cui.child(RunsView, frame=cui.Frame(title="Runs"))


@cui.define_view
class Body(cui.HorizontalView):
    side: SideView = attrs.field(default=cui.child(SideView), metadata={cui.STRETCH: 2})
    results: ResultsView = attrs.field(default=cui.child(ResultsView), metadata={cui.STRETCH: 9})
