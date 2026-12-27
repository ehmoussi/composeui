"""Campaign explorer: a team looks for the heat sinks to build among thousands."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any

import attrs
import composeui as cui
import numpy as np

from campaign import Campaign
from charts import (
    MASS_AXES,
    PRESSURE_AXES,
    PointsAxes,
    Selection,
    curve_series,
    find_near,
    histogram_series,
    points_series,
)
from decisions import DATA, Decisions, ExplorerModel, Step
from runs import CAMPAIGNS, FILTERS, KEPT, REJECTED, Range, RunSource, find_shown
from views import Body

HISTOGRAMS = {
    "Fin height (mm)": np.linspace(10, 60, 26),
    "Power (W)": np.linspace(20, 120, 21),
}


@attrs.frozen
class Chosen:
    """What a page has chosen beside its filters, which nobody else sees."""

    #: by the column of the x axis of their chart
    selections: dict[str, Selection] = attrs.field(factory=dict)
    current: int | None = None
    pointed: int | None = None
    done: tuple[Step, ...] = ()
    undone: tuple[Step, ...] = ()


@cui.define_view
class ExplorerPage(cui.PageView):
    route = "explorer"
    page_title = "Explorer"
    width = cui.PageWidth.FULL

    body: Body = cui.child(Body)
    #: the session keeps it for a restart of the server
    chosen: Chosen = attrs.field(factory=Chosen, metadata={cui.OMIT: True, cui.SESSION: True})


@cui.define_view
class Pages(cui.Router):
    explorer: ExplorerPage = cui.child(ExplorerPage)


@cui.define_view
class ExplorerView(cui.DashboardView):
    app_title = "Campaign explorer"

    pages: Pages = cui.child(Pages)

    def keeps_live(self) -> bool:
        return True  # an engineer reads the page, and follows the team, without a click


class Explorer:
    """What the page does: it shows the runs that the filters leave, and decides on them."""

    def __init__(self, view: ExplorerView, decisions: Decisions) -> None:
        self._pages, self._page = view.pages, view.pages.explorer
        body = self._page.body
        self._side, self._results = body.side, body.results
        self._decisions = decisions
        self._source = RunSource()
        view.loaded.connect(self._load)
        view.session_restored.connect(self._show)
        self._connect()

    def _connect(self) -> None:
        side = self._side
        side.campaign.value_changed.connect(self._change_campaign)
        side.reset.clicked.connect(self._reset)
        for run_filter in FILTERS:
            side.filters.of(run_filter).slider.value_changed.connect(self._filter)
        for axes, chart in self._points_charts().items():
            chart.region_changed.connect(partial(self._select, axes))
            chart.clicked.connect(partial(self._click, axes))
        self._results.runs.table.selection_changed.connect(self._pick)
        side.decide.keep.clicked.connect(partial(self._decide, KEPT))
        side.decide.reject.clicked.connect(partial(self._decide, REJECTED))
        side.decide.clear.clicked.connect(partial(self._decide, ""))
        side.steps.undo.clicked.connect(self._undo)
        side.steps.redo.clicked.connect(self._redo)
        self._decisions.changed.connect(self._show)
        self._pages.route_changed.connect(self._read_address)

    def _points_charts(self) -> dict[PointsAxes, cui.ChartView]:
        row = self._results.points
        return {MASS_AXES: row.mass.chart, PRESSURE_AXES: row.pressure.chart}

    def _choose(self, **changes: Any) -> None:
        self._page.chosen = attrs.evolve(self._page.chosen, **changes)

    # the filters and the selections

    def _load(self) -> None:
        """Show the campaign and the filters of a new session, or of one saved at a restart."""
        self._source.open(self._side.campaign.value or next(iter(CAMPAIGNS)))
        self._results.runs.table.source = self._source
        self._show()

    def _open(self, size: str) -> None:
        self._source.open(size)
        self._page.chosen = Chosen()
        self._side.message.text = ""

    def _change_campaign(self) -> None:
        if (size := self._side.campaign.value) is not None:
            self._open(size)
            self._reset()

    def _reset(self) -> None:
        for run_filter in FILTERS:
            self._side.filters.of(run_filter).slider.value = run_filter.limits
        self._choose(selections={})
        self._show()
        self._write_address()

    def _filter(self) -> None:
        self._show()
        self._write_address()

    def _select(self, axes: PointsAxes) -> None:
        """Take the rectangle that the user dragged, and show the whole chart again."""
        chart = self._points_charts()[axes]
        region = chart.region
        chart.region = None
        if region is not None:
            selection = Selection(region.x or axes.x_limits, region.y or axes.y_limits)
            self._choose(selections={**self._page.chosen.selections, axes.x: selection})
            self._show()

    def _click(self, axes: PointsAxes, x: float, y: float) -> None:
        """Remove the rectangle, and point at the run clicked: no view tells a hover."""
        selections = self._page.chosen.selections
        self._choose(selections={key: one for key, one in selections.items() if key != axes.x})
        self._choose(pointed=find_near(self._campaign, axes, self._find_shown(), (x, y)))
        self._show()

    def _ranges(self) -> list[tuple[str, Range]]:
        """Get the ranges that leave out runs."""
        sliders = ((item, self._side.filters.of(item).slider) for item in FILTERS)
        ranges = [(item.column, slider.value) for item, slider in sliders]
        limits = [(item.column, item.limits) for item in FILTERS]
        ranges = [chosen for chosen, limit in zip(ranges, limits, strict=True) if chosen != limit]
        for axes in (MASS_AXES, PRESSURE_AXES):
            if (selection := self._page.chosen.selections.get(axes.x)) is not None:
                ranges += [(axes.x, selection.x), (axes.y, selection.y)]
        return ranges

    def _find_shown(self) -> np.ndarray:
        return find_shown(self._campaign, self._ranges())

    # the address, which opens the same filters elsewhere

    def _write_address(self) -> None:
        sliders = ((item, self._side.filters.of(item).slider.value) for item in FILTERS)
        query = {
            item.key: f"{value[0]:g}-{value[1]:g}"
            for item, value in sliders
            if value != item.limits
        }
        if self._source.size != next(iter(CAMPAIGNS)):
            query["campaign"] = self._source.size
        self._pages.navigate("explorer", query, replace=True)

    def _read_address(self) -> None:
        query = self._pages.current_query
        size = query.get("campaign", next(iter(CAMPAIGNS)))
        if size in CAMPAIGNS and size != self._source.size:
            self._side.campaign.value = size
            self._open(size)
        for item in FILTERS:
            self._side.filters.of(item).slider.value = item.parse(query.get(item.key, ""))
        self._show()

    # the table and the decisions

    def _pick(self, runs: list[int]) -> None:
        self._choose(current=self._if_shown(runs[0] if runs else None))
        self._show_marks()

    def _decide(self, value: str) -> None:
        chosen = self._page.chosen
        if chosen.current is None:
            return
        step = self._decisions.decide(len(self._campaign), chosen.current, value)
        if step is not None:
            self._choose(done=(*chosen.done, step), undone=())
            self._side.message.text = ""

    def _undo(self) -> None:
        chosen = self._page.chosen
        if chosen.done:
            *done, step = chosen.done
            is_done = self._replace("Undo", step.run, step.after, step.before)
            undone = (*chosen.undone, step) if is_done else chosen.undone
            self._choose(done=tuple(done), undone=undone)

    def _redo(self) -> None:
        chosen = self._page.chosen
        if chosen.undone:
            *undone, step = chosen.undone
            is_done = self._replace("Redo", step.run, step.before, step.after)
            done = (*chosen.done, step) if is_done else chosen.done
            self._choose(done=done, undone=tuple(undone))

    def _replace(self, name: str, run: int, old: object, new: object) -> bool:
        is_done = self._decisions.replace(len(self._campaign), run, old, new)
        text = "" if is_done else f"{name}: run {run} was changed by someone else"
        self._side.message.text = text
        return is_done

    @property
    def _campaign(self) -> Campaign:
        return CAMPAIGNS[self._source.size]

    # what the page shows

    def _show(self) -> None:
        """Show the runs of the filters, the selections and the decisions as they are now."""
        side, results, campaign = self._side, self._results, self._campaign
        self._shown = shown = self._find_shown()
        self._decided = self._decisions.of(len(campaign))
        chosen = self._page.chosen
        self._choose(current=self._if_shown(chosen.current), pointed=self._if_shown(chosen.pointed))
        self._source.show(shown, self._decided)
        side.count.text = f"{np.count_nonzero(shown)} of {len(campaign)} runs"
        kept = sum(value == KEPT for value in self._decided.values())
        side.decided.text = f"Kept: {kept}, rejected: {len(self._decided) - kept}"
        for item in FILTERS:
            view = side.filters.of(item)
            low, high = view.slider.value
            digits = item.decimals
            view.title.text = f"{item.column}: {low:.{digits}f} – {high:.{digits}f}"
        histograms = (results.small.heights.chart, results.small.powers.chart)
        for chart, (column, edges) in zip(histograms, HISTOGRAMS.items(), strict=True):
            chart.series = histogram_series(campaign.columns[column][shown], edges)
        self._show_marks()

    def _if_shown(self, run: int | None) -> int | None:
        return run if run is not None and self._shown[run - 1] else None

    def _show_marks(self) -> None:
        """Show the current and the pointed run."""
        chosen = self._page.chosen
        current, pointed = chosen.current, chosen.pointed
        for axes, chart in self._points_charts().items():
            selection = chosen.selections.get(axes.x)
            chart.series = points_series(
                self._campaign, axes, self._shown, self._decided, selection, current, pointed
            )
        self._results.small.warm_up.chart.series = curve_series(self._source.size, current, pointed)
        self._results.runs.table.selected_ids = [] if current is None else [current]
        self._side.current.text = f"Current: {_run_text(current)}"
        self._side.pointed.text = f"Pointed: {_run_text(pointed)}"


def _run_text(run: int | None) -> str:
    return "none" if run is None else f"run {run}"


def setup_model(view: ExplorerView, model: ExplorerModel) -> None:
    Explorer(view, model.team.decisions)


if __name__ == "__main__":
    cui.run(
        ExplorerView,
        build_model=ExplorerModel,
        setup_model=setup_model,
        web_settings=cui.WebSettings(session_per_tab=True, session_folder=DATA / "sessions"),
        web_style=cui.WebStyle(
            folder=Path(__file__).parent / "style", stylesheets=("explorer.css",)
        ),
    )
