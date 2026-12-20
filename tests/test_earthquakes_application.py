"""The earthquakes application finds aftershock sequences, and saves their review in a study."""

from __future__ import annotations

import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import TYPE_CHECKING

import attrs
import pytest

pytest.importorskip("polars")

import polars as pl

from composeui.core.application import ModelApplication
from composeui.core.study import open_study, save_study
from composeui.core.view import LabelView
from examples.earthquakes import application, dashboard
from examples.earthquakes.application import (
    EarthquakesApplication,
    EarthquakesModel,
    find_sequences,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

START = datetime(2025, 7, 29, 23, 24, 50, tzinfo=timezone.utc)


def _unloaded_app() -> ModelApplication[EarthquakesApplication, EarthquakesModel]:
    return ModelApplication(
        build_main_view=EarthquakesApplication,
        build_model=EarthquakesModel,
        setup_model=EarthquakesApplication.connect_model,
    )


def _app() -> ModelApplication[EarthquakesApplication, EarthquakesModel]:
    app = _unloaded_app()
    app.main_view.loaded.emit()  # as the app's start does
    app.main_view.jobs.wait()
    return app


def _forget() -> None:
    application.read_earthquakes.forget()
    application.read_sequences.forget()


@pytest.fixture
def unread() -> Iterator[None]:
    """Read the catalogue again in the test, and again after it, in place of the shared one."""
    _forget()
    yield
    _forget()


def _annotate(view: EarthquakesApplication, row: int, region: str) -> None:
    table = view.pages.sequences.browser.table
    assert table.open_row_menu(row)
    table.menu.annotate.triggered.emit()
    view.annotation.form.region.text = region
    view.annotation.accept()


def test_a_sequence_counts_the_earthquakes_near_its_great_one_in_the_next_30_days() -> None:
    def earthquake(days: float, latitude: float, magnitude: float) -> tuple[object, ...]:
        return (START + timedelta(days=days), latitude, 0.0, 10.0, magnitude, "mww", "e", "P")

    earthquakes = pl.DataFrame(
        [
            earthquake(-1, 0, 5.0),  # before
            earthquake(0, 0, 7.5),  # within 82 km of it, for a magnitude of 7.5
            earthquake(1, 0.1, 5.0),  # 11 km
            earthquake(29, 0.7, 6.0),  # 78 km
            earthquake(29, 0.8, 6.5),  # 89 km: too far
            earthquake(31, 0, 5.5),  # too late
            earthquake(60, 40, 7.0),  # another, alone
        ],
        schema=pl.read_parquet(dashboard.SAMPLE).schema,
        orient="row",
    )

    sequences = find_sequences(earthquakes)

    assert sequences.select(dashboard.TIME, "aftershocks", "largest").rows() == [
        (START + timedelta(days=60), 0, None),
        (START, 2, 6.0),
    ]


def test_an_annotation_needs_a_region_and_moves_its_sequence_in_the_tree() -> None:
    app = _app()  # it holds the model
    view = app.main_view
    table = view.pages.sequences.browser.table
    regions = view.pages.sequences.browser.regions
    assert len(table.records) == 16  # the sample's earthquakes of magnitude 7 or more
    assert view.pages.sequences.badge == "16"

    # the tree's region shows its sequences alone
    regions.selected = ("Russia",)
    assert {record.region for record in table.records} == {"Russia"}
    kamchatka = next(record for record in table.records if record.magnitude == 8.8)
    _annotate(view, table.records.index(kamchatka), " ")
    assert view.annotation.is_visible
    assert view.annotation.log_view.log_message == "- Enter a region."
    view.annotation.form.region.text = "Kamchatka"
    view.annotation.form.mechanism.value = "thrust"
    view.annotation.form.comment.text = "Subduction of the Pacific plate."
    view.annotation.accept()

    assert not view.annotation.is_visible
    assert view.notification.message == f"Annotated the sequence of {kamchatka.place}."
    assert view.pages.sequences.badge == "15"
    sequences_of = {node.label: {leaf.key for leaf in node.children} for node in regions.nodes}
    assert kamchatka.key not in sequences_of["Russia"]
    assert sequences_of["Kamchatka"] == {kamchatka.key}
    regions.selected = ("Kamchatka",)
    assert [record.key for record in table.records] == [kamchatka.key]
    table.toggle_detail(0)
    detail = table.detail_view(0)
    assert isinstance(detail, LabelView)
    assert detail.text == (
        "861 aftershocks within 118 km and 30 days, the largest of magnitude 6.9."
        " Subduction of the Pacific plate."
    )
    # the dialog opens again with the annotation
    assert table.open_row_menu(0)
    table.menu.annotate.triggered.emit()
    assert (view.annotation.form.mechanism.value, view.annotation.form.comment.text) == (
        "thrust",
        "Subduction of the Pacific plate.",
    )
    view.annotation.reject()
    quiet = attrs.evolve(kamchatka, aftershocks=0, largest=None)
    assert table.build_detail(quiet).text == "0 aftershocks within 118 km and 30 days"


def test_a_menu_closed_by_new_rows_opens_no_dialog() -> None:
    app = _app()
    view = app.main_view
    table = view.pages.sequences.browser.table
    assert table.open_row_menu(0)
    view.filters.magnitude.value = (8.0, view.filters.magnitude.maximum)  # its row leaves
    table.menu.annotate.triggered.emit()
    table.menu.delete.triggered.emit()
    assert not view.annotation.is_visible
    assert not view.confirmation.is_visible


def test_the_sequences_found_before_the_loader_ends_wait_for_its_filters() -> None:
    """In a second session, the finder can end first: its sequences wait for the filters."""
    view = _unloaded_app().main_view
    totals = view.pages.report.totals
    view.finder.start()
    view.jobs.wait()
    assert view.finder.result is not None
    assert view.loader.result is None
    # not taken before the loader's result fills the filters
    assert totals.unreviewed.value == ""

    view.loader.start()
    view.jobs.wait()

    assert totals.unreviewed.value == "16"
    assert len(view.pages.sequences.browser.table.records) == 16


def test_a_review_is_saved_in_a_study_and_opened_again(tmp_path: Path) -> None:
    app = _app()
    view = app.main_view
    table = view.pages.sequences.browser.table
    totals = view.pages.report.totals
    strongest = max(table.records, key=lambda record: record.magnitude)
    _annotate(view, table.records.index(strongest), "Kamchatka")
    assert table.open_row_menu(0)
    table.menu.delete.triggered.emit()
    view.confirmation.reject()
    assert len(table.records) == 16
    table.menu.delete.triggered.emit()
    view.confirmation.accept()
    assert len(table.records) == 15
    assert (totals.unreviewed.value, totals.annotated.value, totals.deleted.value) == (
        "14",
        "1",
        "1",
    )
    view.filters.magnitude.value = (8.0, view.filters.magnitude.maximum)
    assert [record.key for record in table.records] == [strongest.key]
    kept_types = [kind for kind in view.filters.event_types.selected if kind != "explosion"]
    view.filters.event_types.selected = kept_types

    study = tmp_path / "review.earthquakes"
    save_study(view, app.model, study)
    reopened = _app()
    restored = reopened.main_view
    open_study(restored, reopened.model, study)
    restored.jobs.wait()
    restored.set_language("fr")

    restored_table = restored.pages.sequences.browser.table
    assert restored.filters.magnitude.value[0] == 8.0
    assert restored.filters.event_types.selected == kept_types
    assert [(record.region, record.status) for record in restored_table.records] == [
        ("Kamchatka", "Annotée")
    ]
    assert restored.pages.report.title == "Rapport"
    charts = restored.pages.overview.overview.charts
    assert [charts.magnitudes.series[0].name, charts.daily.series[0].name] == ["Événements"] * 2
    # the report counts the sequences that pass the filters
    magnitude = restored.filters.magnitude
    magnitude.value = (magnitude.minimum, magnitude.maximum)
    assert restored.pages.report.totals.deleted.value == "1"
    restored.file_menu.new.triggered.emit()
    assert restored.discard_changes.is_visible  # the filter changed since it opened
    restored.discard_changes.accept()
    restored.jobs.wait()
    assert len(restored_table.records) == 16
    assert restored.pages.report.totals.annotated.value == "0"


@pytest.mark.usefixtures("unread")
def test_without_the_catalogue_beside_it_the_script_downloads_it_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue = tmp_path / "earthquakes-catalogue.parquet"
    monkeypatch.setattr(application, "CATALOGUE", catalogue)
    monkeypatch.setattr(application, "CATALOGUE_URL", dashboard.SAMPLE.as_uri())

    view = _app().main_view

    assert view.pages.overview.metrics.count.value == "29,339"
    assert sorted(path.name for path in tmp_path.iterdir()) == [catalogue.name]
    monkeypatch.setattr(application, "CATALOGUE_URL", (tmp_path / "unpublished").as_uri())
    _forget()
    assert _app().main_view.pages.overview.metrics.count.value == "29,339"


@pytest.mark.usefixtures("unread")
class _CutDownload(BaseHTTPRequestHandler):
    """Promise the sample, then stop after its first bytes, as a broken connection does."""

    def do_GET(self) -> None:
        data = dashboard.SAMPLE.read_bytes()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data[:1000])


@pytest.mark.usefixtures("unread")
def test_a_download_cut_short_says_why_and_the_next_start_downloads_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue = tmp_path / "earthquakes-catalogue.parquet"
    monkeypatch.setattr(application, "CATALOGUE", catalogue)
    with HTTPServer(("127.0.0.1", 0), _CutDownload) as server:
        # each start cuts: the sequences' job downloads again when it comes after the failure
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            monkeypatch.setattr(application, "CATALOGUE_URL", url)
            view = _app().main_view
        finally:
            server.shutdown()
            thread.join()

    assert view.status.text.startswith("Failed:")
    assert not view.pages.is_visible
    assert not catalogue.exists()
    _forget()
    monkeypatch.setattr(application, "CATALOGUE_URL", dashboard.SAMPLE.as_uri())
    assert _app().main_view.pages.overview.metrics.count.value == "29,339"


def test_the_application_runs_as_a_script_beside_the_dashboard() -> None:
    pytest.importorskip("starlette")
    script = Path(application.__file__)
    help_text = subprocess.run(  # noqa: S603 (the checked-in example)
        [sys.executable, str(script), "--help"],
        capture_output=True,
        check=True,
        text=True,
        timeout=60,
    ).stdout
    assert "--language" in help_text
