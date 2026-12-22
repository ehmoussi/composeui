"""The earthquake analysis example: a notebook's functions, and the app that calls them."""

from __future__ import annotations

import io
import math
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("polars")
pytest.importorskip("matplotlib")

import numpy as np
import polars as pl

from composeui.core.application import Application
from composeui.core.reload import load_reloaded_state, save_reloaded_state
from examples.earthquakes import analysis, analysis_app
from examples.earthquakes.analysis_app import AnalysisApp

if TYPE_CHECKING:
    from collections.abc import Iterator


def _magnitudes(lowest: int, events: int) -> list[float]:
    """Get magnitudes with b = 1 from `lowest` tenths: 10 times fewer events per unit."""
    steps = range(40)
    counts = [round(events * 10 ** (-step / 10)) for step in steps]
    return [(lowest + step) / 10 for step in steps for _ in range(counts[step])]


def _catalogue(rows: dict[tuple[str, int], list[float]]) -> pl.DataFrame:
    """Get a catalogue as USGS gives it: the magnitudes of each place and year."""
    frames = [
        pl.DataFrame({"Magnitude": magnitudes}).with_columns(
            pl.lit(datetime(year, 6, 1, tzinfo=timezone.utc)).alias("Time (UTC)"),
            pl.lit("earthquake").alias("Event type"),
            pl.lit(place).alias("Place"),
        )
        for (place, year), magnitudes in rows.items()
    ]
    return pl.concat(frames)


@pytest.fixture
def catalogue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Write a catalogue where California is complete from 2.5, and Japan from 4.5 only."""
    path = tmp_path / "catalogue.parquet"
    _catalogue(
        {
            ("10 km S of Ridgecrest, CA", 1992): _magnitudes(25, 1000),
            ("Honshu, Japan", 2011): _magnitudes(45, 500),
        }
    ).write_parquet(path)
    monkeypatch.setattr(analysis_app, "CATALOGUE", path)
    analysis_app.read_earthquakes.forget()
    yield path
    analysis_app.read_earthquakes.forget()


def _started() -> AnalysisApp:
    main_view = Application(build_main_view=AnalysisApp).main_view
    main_view.loaded.emit()  # as the app's start does
    return main_view


@pytest.fixture
def app(catalogue: Path) -> AnalysisApp:
    assert catalogue.is_file()
    main_view = _started()
    main_view.jobs.wait()
    return main_view


def _pick(app: AnalysisApp, region: str) -> None:
    app.parameters.region.value = region
    app.parameters.region.value_changed.emit(region)
    app.jobs.wait()


def _completeness_and_b(app: AnalysisApp) -> tuple[float, float]:
    return app.parameters.completeness.value, round(float(app.metrics.b.value.split()[0]), 1)


def test_the_app_imports_the_notebook_s_module_beside_it_which_needs_no_composeui() -> None:
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import analysis; assert 'composeui' not in sys.modules;"
        "import analysis_app; assert analysis_app.analysis is analysis"
    )
    folder = str(Path(analysis.__file__).parent)

    subprocess.run([sys.executable, "-c", code, folder], check=True)  # noqa: S603 (fixed code)


def test_the_catalogue_keeps_its_earthquakes_with_their_magnitude_in_tenths() -> None:
    catalogue = _catalogue(
        {
            ("10 km S of Ridgecrest, CA", 1992): [3.14, 2.4],  # 2.4 is below the lowest kept
            ("Fiji region", 2011): [5.26, 2.46],
        }
    )
    explosion = catalogue.head(1).with_columns(pl.lit("explosion").alias("Event type"))

    kept = analysis.prepare(pl.concat([catalogue, explosion]))

    assert kept.rows() == [
        (3.1, 1992, "California"),
        (5.3, 2011, "Fiji region"),
        (2.5, 2011, "Fiji region"),
    ]


def test_the_events_are_counted_at_each_magnitude_and_above() -> None:
    counts = analysis.count_magnitudes(pl.DataFrame({"Magnitude": [3.5, 3.0, 3.1, 3.0]}))

    assert counts.rows() == [(3.0, 2, 4), (3.1, 1, 2), (3.5, 1, 1)]


def test_a_law_is_found_again_in_magnitudes_drawn_from_it() -> None:
    magnitudes = pl.DataFrame({"Magnitude": _magnitudes(30, 100_000)})

    fit = analysis.fit_law(magnitudes, 4.0)

    assert fit.b == pytest.approx(1.0, abs=0.01)
    # a tenth of the events left at each unit, and the error of Aki (1965) for no steps: b / √N
    assert fit.events == pytest.approx(magnitudes.height / 10, rel=0.01)
    assert fit.error == pytest.approx(fit.b / math.sqrt(fit.events), rel=0.02)
    assert 10 ** (fit.a - fit.b * 4.0) == pytest.approx(fit.events)


@pytest.mark.parametrize("magnitudes", [[], [5.3], [5.0, 5.0, 5.0], [5.2, 5.2]])
def test_magnitudes_without_a_spread_have_no_slope(magnitudes: list[float]) -> None:
    frame = pl.DataFrame({"Magnitude": magnitudes}, schema={"Magnitude": pl.Float64})

    fit = analysis.fit_law(frame, 5.0)

    assert math.isnan(fit.b)
    assert fit.events == len(magnitudes)


def test_the_law_s_figure_shows_the_counts_and_the_line_fitted_to_them() -> None:
    magnitudes = pl.DataFrame({"Magnitude": _magnitudes(30, 100_000)})
    counts, fit = analysis.count_magnitudes(magnitudes), analysis.fit_law(magnitudes, 4.0)

    above, _, law, _ = analysis.draw_law(counts, fit).axes[0].get_lines()

    assert np.asarray(above.get_ydata()).tolist() == counts["Total"].to_list()
    assert np.asarray(law.get_xdata()).tolist() == [4.0, counts["Magnitude"][-1]]
    assert float(np.asarray(law.get_ydata())[0]) == pytest.approx(fit.events)
    assert law.get_label() == f"b = {fit.b:.2f}"


def test_the_stability_figure_shows_b_fall_below_the_completeness() -> None:
    # as many events of 3.0 to 3.9 as of 4.0: the catalogue misses the small ones
    missing = [tenths / 10 for tenths in range(30, 40) for _ in range(10_000)]
    magnitudes = pl.DataFrame({"Magnitude": missing + _magnitudes(40, 10_000)})

    figure = analysis.draw_stability(magnitudes, analysis.fit_law(magnitudes, 4.0))

    curve = figure.axes[0].get_lines()[0]
    x, y = np.asarray(curve.get_xdata()), np.asarray(curve.get_ydata())
    b = {round(float(tried), 1): float(value) for tried, value in zip(x, y)}
    assert b[3.0] < 0.6
    assert b[4.0] == pytest.approx(1.0, abs=0.01)
    assert b[4.5] == pytest.approx(1.0, abs=0.01)


def test_a_region_or_a_period_estimates_the_completeness_again(app: AnalysisApp) -> None:
    # the world: the most frequent magnitude is California's, 2.5, and Japan's events bend the line
    assert list(app.parameters.region.values) == ["World", "California", "Japan"]
    completeness, b = _completeness_and_b(app)
    assert (completeness, b < 0.9) == (2.7, True)

    _pick(app, "Japan")
    assert _completeness_and_b(app) == (4.7, 1.0)

    _pick(app, "World")
    app.results.law.chart.clicked.emit(4.5, 300.0)
    app.jobs.wait()
    app.parameters.years.value = (1980, 2000)
    app.parameters.years.value_changed.emit((1980, 2000))
    app.jobs.wait()
    assert _completeness_and_b(app) == (2.7, 1.0)  # California alone


def test_a_click_on_the_chart_chooses_the_completeness(app: AnalysisApp) -> None:
    chart, stability = app.results.law.chart, app.results.law.stability
    first = stability.image

    chart.clicked.emit(4.52, 300.0)
    app.jobs.wait()

    assert _completeness_and_b(app) == (4.5, 1.0)
    assert [line.value for line in chart.reference_lines] == [4.5]
    counted, _, law = chart.series
    # the law starts there, at the count of the earthquakes used
    assert law.x[0] == 4.5
    assert law.y[0] == pytest.approx(dict(zip(counted.x, counted.y))[4.5])
    assert f"{law.y[0]:,.0f}" == app.metrics.events.value
    assert stability.image not in (None, first)

    chart.clicked.emit(0.3, 300.0)  # left of the magnitudes to try
    app.jobs.wait()
    assert app.parameters.completeness.value == analysis.LOWEST
    chart.clicked.emit(9.1, 1.0)  # and right of them
    app.jobs.wait()
    assert app.parameters.completeness.value == analysis.HIGHEST


def test_the_slider_keeps_each_move_and_its_last_value_is_fitted(app: AnalysisApp) -> None:
    slider = app.parameters.completeness

    for value in (4.0, 5.0):
        slider.value = value
        slider.value_changed.emit(value)
        assert app.study.is_running
        assert slider.value == value

    app.jobs.wait()
    assert _completeness_and_b(app) == (5.0, 1.0)


def test_a_choice_without_earthquakes_says_so_until_the_next_one(app: AnalysisApp) -> None:
    _pick(app, "Japan")
    app.parameters.years.value = (1980, 2000)
    app.parameters.years.value_changed.emit((1980, 2000))
    app.jobs.wait()

    assert app.status.is_visible
    assert app.status.text == "Failed: no earthquake in this region and period"
    assert not app.results.is_visible

    _pick(app, "California")

    assert not app.status.is_visible
    assert app.results.is_visible


def test_no_earthquake_above_the_completeness_shows_no_b_value(app: AnalysisApp) -> None:
    _pick(app, "California")

    app.results.law.chart.clicked.emit(7.0, 1.0)  # above its strongest earthquake
    app.jobs.wait()

    assert (app.metrics.events.value, app.metrics.b.value) == ("0", "—")


def test_a_choice_made_while_the_catalogue_loads_is_the_first_studied(catalogue: Path) -> None:
    assert catalogue.is_file()
    app = _started()
    app.parameters.years.value = (2000, 2020)
    app.parameters.years.value_changed.emit((2000, 2020))  # the main thread has no result yet
    assert not app.study.is_running

    app.jobs.wait()

    assert _completeness_and_b(app) == (4.7, 1.0)  # Japan alone


def test_two_quick_choices_show_the_last_one(app: AnalysisApp) -> None:
    for region in ("Japan", "California"):
        app.parameters.region.value = region
        app.parameters.region.value_changed.emit(region)

    app.jobs.wait()

    assert _completeness_and_b(app) == (2.7, 1.0)
    assert "California" in app.results.report.text.text


def test_a_session_that_wakes_reads_the_catalogue_again(app: AnalysisApp, tmp_path: Path) -> None:
    _pick(app, "Japan")
    save_reloaded_state(app, None, tmp_path)
    woken = Application(build_main_view=AnalysisApp).main_view

    load_reloaded_state(woken, None, tmp_path)
    assert not woken.results.report.download.is_enabled  # no result to put in the file yet
    woken.jobs.wait()

    assert woken.parameters.region.value == "World"  # Japan wasn't in the list yet
    assert "# Earthquakes: World" in woken.results.report.text.text
    assert woken.results.report.download.is_enabled


def test_the_report_holds_the_numbers_shown_and_the_notebook_s_figures(app: AnalysisApp) -> None:
    _pick(app, "Japan")
    content = app.results.report.download.content
    assert content is not None

    files = content()

    assert isinstance(files, bytes)
    with zipfile.ZipFile(io.BytesIO(files)) as archive:
        report = archive.read("report.md").decode()
        figures = {name: archive.read(name) for name in archive.namelist() if name != "report.md"}
    assert report.startswith(app.results.report.text.text)
    assert "# Earthquakes: Japan, 1970 to 2026\n" in report
    assert "- Magnitude of completeness: 4.7\n" in report
    assert f"- Earthquakes of this magnitude or more: {app.metrics.events.value}\n" in report
    assert f"- b-value: {app.metrics.b.value}\n" in report
    assert figures["law.png"] != figures["stability.png"]
    for name, image in figures.items():
        assert f"({name})" in report
        assert image.startswith(b"\x89PNG")


def test_the_catalogue_is_read_from_the_web_when_it_isn_t_beside_the_script(
    catalogue: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_app, "CATALOGUE_URL", catalogue.as_uri())
    monkeypatch.setattr(analysis_app, "CATALOGUE", catalogue.with_name("absent.parquet"))

    app = _started()
    app.jobs.wait()

    assert app.loader.error is None
    assert app.results.is_visible
