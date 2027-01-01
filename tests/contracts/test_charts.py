"""What the user reads around a chart, a pie or a heatmap, and does on it, on every backend.

The drawing itself, its shapes and its colors, is for each backend's own tests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import attrs
import pytest

from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    Axis,
    BarMode,
    ChartRegion,
    ChartView,
    ColorLegendView,
    DragMode,
    HeatmapGrid,
    HeatmapView,
    MainView,
    PieChartView,
    Scale,
    Series,
    Slice,
    child,
    define_view,
)

if TYPE_CHECKING:
    from tests.contracts.driver import Driver

#: a text that a toolkit could take for its own markup: HTML's, Textual's, a shortcut's letter
_PLAIN = "R&D <b>fan</b> [b]"


@define_view
class _FanMainView(MainView):
    #: 0 to 4 along the x, 0 to 40 along the y
    fan: ChartView = child(
        ChartView,
        title="Fan",
        x=Axis("Flow", unit="L/s"),
        y=Axis("Pressure", unit="kPa"),
        series=[
            Series.line("Measured", [0, 2, 4], [0, 20, 40]),
            Series.line("Computed", [0, 2, 4], [0, 10, 40], key="model"),
        ],
    )


@pytest.mark.asyncio
async def test_a_chart_shows_its_titles_with_their_units_and_the_names_of_its_series(
    driver: Driver,
) -> None:
    view = _FanMainView()
    async with driver.open(view):
        assert driver.figure_title(view.fan) == "Fan"
        assert driver.axis_titles(view.fan) == ("Flow (L/s)", "Pressure (kPa)")
        assert driver.series_shown(view.fan) == ["Measured", "Computed"]

        async with driver.by_code():
            view.fan.title = ""
            view.fan.x = Axis("Time", unit="s")
            view.fan.series = [Series.line("Night", [0, 2, 4], [0, 20, 40])]
        assert driver.figure_title(view.fan) == ""
        assert driver.axis_titles(view.fan) == ("Time (s)", "Pressure (kPa)")
        assert driver.series_shown(view.fan) == ["Night"]

        async with driver.by_code():
            view.fan.y2 = Axis("Speed", unit="rpm")
            view.fan.series = [
                Series.line("Night", [0, 2, 4], [0, 20, 40]),
                Series.line("Fan speed", [0, 2, 4], [900, 950, 990], on_y2=True),
            ]
        assert driver.axis_titles(view.fan) == ("Time (s)", "Pressure (kPa)")
        assert driver.series_shown(view.fan) == ["Night", "Fan speed"]

        async with driver.by_code():
            view.fan.series = []
        assert driver.axis_titles(view.fan) == ("Time (s)", "Pressure (kPa)")
        assert driver.series_shown(view.fan) == []


@pytest.mark.asyncio
async def test_a_chart_shows_its_texts_as_they_are(driver: Driver) -> None:
    """A name from the user's data isn't markup."""
    view = _FanMainView()
    async with driver.open(view):
        async with driver.by_code():
            view.fan.title = _PLAIN
            view.fan.x = Axis(_PLAIN, unit="<i>")
            view.fan.y = Axis("a < b")
            view.fan.series = [Series.line(_PLAIN, [0, 2, 4], [0, 20, 40])]
        assert driver.figure_title(view.fan) == _PLAIN
        assert driver.axis_titles(view.fan) == (f"{_PLAIN} (<i>)", "a < b")
        assert driver.series_shown(view.fan) == [_PLAIN]


@pytest.mark.asyncio
async def test_the_legend_names_the_series_of_a_stack_in_their_order(driver: Driver) -> None:
    view = _FanMainView()
    async with driver.open(view):
        for series in (
            [Series.bars("Day", [3, 2]), Series.bars("Night", [2, 4])],
            [
                Series.histogram("Day", [0, 1, 2], [3, 2]),
                Series.histogram("Night", [0, 1, 2], [2, 4]),
            ],
        ):
            async with driver.by_code():
                view.fan.bar_mode = BarMode.STACKED
                view.fan.series = [*series]
            assert driver.series_shown(view.fan) == ["Day", "Night"]


@pytest.mark.asyncio
async def test_an_axis_of_large_or_small_numbers_shows_its_unit_as_it_is(driver: Driver) -> None:
    """5,000 m² isn't 5 km²."""
    view = _FanMainView()
    async with driver.open(view):
        async with driver.by_code():
            view.fan.x = Axis("Area", unit="m²")
            view.fan.y = Axis("Time", unit="s")
            view.fan.series = [Series.line("Run", [0, 5000], [0, 0.004])]
        assert driver.axis_titles(view.fan) == ("Area (m²)", "Time (s)")


@pytest.mark.asyncio
async def test_an_axis_of_names_shows_its_unit_as_it_is(driver: Driver) -> None:
    """A single name too, at 0: its place isn't a small number of kilometers."""
    view = _FanMainView()
    async with driver.open(view):
        async with driver.by_code():
            view.fan.categories = ["Near"]
            view.fan.x = Axis("Distance", unit="km")
            view.fan.series = [Series.bars("Trips", [3])]
        assert driver.axis_titles(view.fan) == ("Distance (km)", "Pressure (kPa)")


@pytest.mark.asyncio
async def test_a_horizontal_chart_keeps_the_titles_and_the_values_of_its_axes(
    driver: Driver,
) -> None:
    view = _FanMainView()
    clicks: list[tuple[float, float]] = []
    view.fan.clicked.connect(lambda x, y: clicks.append((x, y)))
    async with driver.open(view):
        async with driver.by_code():
            view.fan.x = Axis("")
            view.fan.series = [Series.bars("(raw)", [10, 40])]
            view.fan.categories = ["Near", "Far"]
            view.fan.horizontal = True
        assert driver.axis_titles(view.fan) == ("", "Pressure (kPa)")
        assert driver.series_shown(view.fan) == ["(raw)"]
        async with driver.by_code():
            view.fan.x = Axis("Place")
        assert driver.axis_titles(view.fan) == ("Place", "Pressure (kPa)")

        await driver.click_plot(view.fan, 0, 30)  # away from the legend, which takes the clicks
        assert clicks == [(pytest.approx(0, abs=0.05), pytest.approx(30, abs=0.5))]


@pytest.mark.asyncio
async def test_the_app_hides_and_shows_a_series_by_its_key(driver: Driver) -> None:
    view = _FanMainView()
    toggles: list[tuple[str, bool]] = []
    view.fan.series_toggled.connect(lambda key, is_hidden: toggles.append((key, is_hidden)))
    async with driver.open(view):
        async with driver.by_code():
            view.fan.hidden_series = ["model"]
        assert driver.series_shown(view.fan) == ["Measured"]
        async with driver.by_code():
            view.fan.hidden_series = []
        assert driver.series_shown(view.fan) == ["Measured", "Computed"]
        assert toggles == []  # the app's changes, not the user's


@pytest.mark.asyncio
async def test_a_click_in_the_legend_hides_the_series_then_shows_it_again(driver: Driver) -> None:
    view = _FanMainView()
    toggles: list[tuple[str, bool, list[str]]] = []
    view.fan.series_toggled.connect(
        lambda key, is_hidden: toggles.append((key, is_hidden, list(view.fan.hidden_series)))
    )
    async with driver.open(view):
        await driver.click_series(view.fan, "Computed")
        assert driver.series_shown(view.fan) == ["Measured"]
        await driver.click_series(view.fan, "Computed")
        assert driver.series_shown(view.fan) == ["Measured", "Computed"]
        assert toggles == [("model", True, ["model"]), ("model", False, [])]

        async with driver.by_code():
            view.fan.is_enabled = False
        await driver.click_series(view.fan, "Computed")
        assert driver.series_shown(view.fan) == ["Measured", "Computed"]
        assert len(toggles) == 2


@pytest.mark.asyncio
async def test_a_click_on_a_chart_gives_its_place_by_the_axes_values(driver: Driver) -> None:
    view = _FanMainView()
    clicks: list[tuple[float, float]] = []
    view.fan.clicked.connect(lambda x, y: clicks.append((x, y)))
    async with driver.open(view):
        await driver.click_plot(view.fan, 3, 10)  # away from the legend, which takes the clicks
        assert clicks == [(pytest.approx(3, abs=0.05), pytest.approx(10, abs=0.5))]

        async with driver.by_code():
            view.fan.is_enabled = False
        await driver.click_plot(view.fan, 3, 10)
        assert len(clicks) == 1

        async with driver.by_code():
            view.fan.is_enabled = True
            view.fan.y = Axis("Pressure", scale=Scale.LOG)
            view.fan.series = [Series.line("Measured", [0, 2, 4], [1, 10, 1000])]
        await driver.click_plot(view.fan, 3, 10)
        assert clicks[1:] == [(pytest.approx(3, abs=0.05), pytest.approx(10, rel=0.05))]


@pytest.mark.asyncio
async def test_a_drag_that_zooms_gives_the_app_the_region_shown(driver: Driver) -> None:
    view = _FanMainView()
    regions: list[Optional[ChartRegion]] = []
    view.fan.region_changed.connect(lambda: regions.append(view.fan.region))
    async with driver.open(view):
        async with driver.by_code():
            view.fan.region = ChartRegion(x=(0, 2))
            view.fan.region = None
            view.fan.drag_mode = DragMode.ZOOM
        assert regions == []  # the app's changes, not the user's

        await driver.zoom_plot(view.fan, (1, 3), (10, 30))
        assert len(regions) == 1
        region = regions[0]
        assert region is not None
        assert region.x == pytest.approx((1, 3), abs=0.1)
        assert region.y == pytest.approx((10, 30), abs=1)


@define_view
class _TripsMainView(MainView):
    trips: HeatmapView = child(
        HeatmapView,
        title="Trips",
        x=Axis("Hour"),
        y=Axis("Distance", unit="km"),
        legend_title="Count",
        # the first row at the top: names
        grid=HeatmapGrid(
            [[0, 20, 30], [40, None, 100]], columns=["0h", "8h", "16h"], rows=["Mon", "Tue"]
        ),
    )


@pytest.mark.asyncio
async def test_a_heatmap_shows_its_titles_and_the_values_of_its_colors(driver: Driver) -> None:
    view = _TripsMainView()
    async with driver.open(view):
        assert driver.figure_title(view.trips) == "Trips"
        assert driver.axis_titles(view.trips) == ("Hour", "Distance (km)")
        assert driver.color_legend(view.trips) == ["Count", "0", "20", "40", "60", "80", "100"]

        async with driver.by_code():
            view.trips.title = view.trips.legend_title = _PLAIN
            view.trips.x = Axis(_PLAIN)
            view.trips.grid = HeatmapGrid([[0, 5, 10]], columns=["a", "b", "c"], rows=["Mon"])
        assert driver.figure_title(view.trips) == _PLAIN
        assert driver.axis_titles(view.trips) == (_PLAIN, "Distance (km)")
        assert driver.color_legend(view.trips) == [_PLAIN, "0", "2", "4", "6", "8", "10"]

        async with driver.by_code():
            view.trips.title = ""
            view.trips.x = view.trips.y = Axis()
        assert driver.figure_title(view.trips) == ""
        assert driver.axis_titles(view.trips) == ("", "")


@pytest.mark.asyncio
async def test_a_click_on_a_heatmap_gives_the_cell_there(driver: Driver) -> None:
    view = _TripsMainView()
    cells: list[tuple[int, int]] = []
    view.trips.clicked.connect(lambda column, row: cells.append((column, row)))
    async with driver.open(view):
        await driver.click_plot(view.trips, 1.8, 0.3)
        assert cells == [(2, 0)]

        async with driver.by_code():
            view.trips.is_enabled = False
        await driver.click_plot(view.trips, 0, 1)
        assert len(cells) == 1


@define_view
class _BudgetMainView(MainView):
    budget: PieChartView = child(
        PieChartView,
        title="Budget",
        slices=[Slice("Rent", 500), Slice("Food", 300), Slice("Fun", 150), Slice("Gifts", 50)],
        max_slices=3,
    )


@pytest.mark.asyncio
async def test_a_pie_lists_its_slices_with_their_shares_the_smallest_ones_together(
    driver: Driver,
) -> None:
    view = _BudgetMainView()
    async with driver.open(view):
        assert driver.figure_title(view.budget) == "Budget"
        assert driver.slices(view.budget) == [
            "Rent: 500 (50%)",
            "Food: 300 (30%)",
            "Other: 200 (20%)",
        ]

        async with driver.by_code():
            view.budget.title = _PLAIN
            view.budget.slices = [Slice(_PLAIN, 1), Slice("Food", 3)]
        assert driver.figure_title(view.budget) == _PLAIN
        assert driver.slices(view.budget) == [f"{_PLAIN}: 1 (25%)", "Food: 3 (75%)"]

        async with driver.by_code():
            view.budget.title = ""
        assert driver.figure_title(view.budget) == ""


@define_view
class _StressMainView(MainView):
    stress: ColorLegendView = child(ColorLegendView, scale=ColorScale.diverging())


@pytest.mark.asyncio
async def test_a_color_legend_shows_its_title_and_round_values_once_it_has_a_range(
    driver: Driver,
) -> None:
    view = _StressMainView()
    async with driver.open(view):
        assert driver.color_legend(view.stress) == []

        async with driver.by_code():
            view.stress.low, view.stress.high = -2, 2
            view.stress.title = _PLAIN
        assert driver.color_legend(view.stress) == [_PLAIN, "-2", "-1", "0", "1", "2"]

        async with driver.by_code():
            view.stress.value_format = "{:.1f}"
            view.stress.scale = attrs.evolve(view.stress.scale, bands=2)
        assert driver.color_legend(view.stress) == [_PLAIN, "-2.0", "0.0", "2.0"]


def _from_zero(region: Optional[ChartRegion]) -> Optional[ChartRegion]:
    if region is None or region.x is None:
        return region
    return attrs.evolve(region, x=(0, region.x[1]))


def _without_model(keys: list[str]) -> list[str]:
    keys[:] = [key for key in keys if key != "model"]  # in place: no new list
    return keys


@define_view
class _FanFromZero(ChartView):
    """The app always shows the start of the x axis, and never hides the series "model"."""

    region: Optional[ChartRegion] = attrs.field(default=None, converter=_from_zero)
    hidden_series: list[str] = attrs.field(factory=list, converter=_without_model)


@define_view
class _CellsFromZero(HeatmapView):
    region: Optional[ChartRegion] = attrs.field(default=None, converter=_from_zero)


@define_view
class _FromZeroMainView(MainView):
    fan: _FanFromZero = child(
        _FanFromZero,
        drag_mode=DragMode.ZOOM,
        series=[
            Series.line("Measured", [0, 2, 4], [0, 20, 40]),
            Series.line("Computed", [0, 2, 4], [0, 10, 40], key="model"),
        ],
    )
    cells: _CellsFromZero = child(
        _CellsFromZero,
        drag_mode=DragMode.ZOOM,
        grid=HeatmapGrid([[1] * 5] * 5, columns=[0, 1, 2, 3, 4], rows=[0, 10, 20, 30, 40]),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["fan", "cells"])
async def test_a_plot_shows_the_region_that_the_app_s_converter_gives(
    driver: Driver, name: str
) -> None:
    main_view = _FromZeroMainView()
    view = main_view.fan if name == "fan" else main_view.cells
    regions: list[Optional[ChartRegion]] = []
    view.region_changed.connect(lambda: regions.append(view.region))
    async with driver.open(main_view):
        for end in (3.0, 2.0):  # the second zoom too
            await driver.zoom_plot(view, (1, end), (10, 30))
            assert view.region is not None
            assert view.region.x == pytest.approx((0, end), abs=0.1)
            assert driver.plot_range(view) == pytest.approx((0, end), abs=0.1)
        assert len(regions) == 2


@define_view
class _WholeFan(ChartView):
    """The app always shows all the data."""

    region: Optional[ChartRegion] = attrs.field(default=None, converter=lambda _region: None)


@define_view
class _WholeCells(HeatmapView):
    region: Optional[ChartRegion] = attrs.field(default=None, converter=lambda _region: None)


@define_view
class _WholeMainView(MainView):
    fan: _WholeFan = child(
        _WholeFan,
        drag_mode=DragMode.ZOOM,
        series=[Series.line("Measured", [0, 2, 4], [0, 20, 40])],
    )
    cells: _WholeCells = child(
        _WholeCells,
        drag_mode=DragMode.ZOOM,
        grid=HeatmapGrid([[1] * 5] * 5, columns=[0, 1, 2, 3, 4], rows=[0, 10, 20, 30, 40]),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["fan", "cells"])
async def test_a_zoom_that_the_app_s_converter_undoes_is_not_reported(
    driver: Driver, name: str
) -> None:
    main_view = _WholeMainView()
    view = main_view.fan if name == "fan" else main_view.cells
    regions: list[Optional[ChartRegion]] = []
    view.region_changed.connect(lambda: regions.append(view.region))
    async with driver.open(main_view):
        await driver.zoom_plot(view, (1, 3), (10, 30))
        assert (view.region, regions) == (None, [])


@pytest.mark.asyncio
async def test_a_chart_shows_the_series_that_the_app_s_converter_keeps(driver: Driver) -> None:
    main_view = _FromZeroMainView()
    view = main_view.fan
    toggles: list[tuple[str, bool]] = []
    view.series_toggled.connect(lambda key, is_hidden: toggles.append((key, is_hidden)))
    async with driver.open(main_view):
        for _ in range(2):  # the second one too
            await driver.click_series(view, "Computed")
            assert driver.series_shown(view) == ["Measured", "Computed"]
        await driver.click_series(view, "Measured")
        assert driver.series_shown(view) == ["Computed"]
        assert toggles == [("Measured", True)]
