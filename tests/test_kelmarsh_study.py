"""A Kelmarsh study finds, reviews and saves periods of underproduction."""

from __future__ import annotations

import subprocess
import sys
from argparse import Namespace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("polars")

import polars as pl

from composeui.core.application import ModelApplication
from composeui.core.study import open_study, save_study
from examples import kelmarsh, kelmarsh_study
from examples.kelmarsh import AVAILABILITY, POWER, TIME, TURBINE, WIND
from examples.kelmarsh_study import (
    AnomalyDetail,
    KelmarshStudy,
    KelmarshStudyModel,
    underproduction,
)

if TYPE_CHECKING:
    from composeui.core.jobs import Job


def test_study_runs_as_a_standalone_script() -> None:
    pytest.importorskip("starlette")
    script = Path(kelmarsh_study.__file__)
    help_text = subprocess.run(  # noqa: S603 (the checked-in example)
        [sys.executable, str(script), "--help"],
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    ).stdout
    assert "--full" in help_text
    assert "--language" in help_text


def test_underproduction_checks_each_turbine_and_breaks_at_a_gap() -> None:
    start = datetime(2016, 11, 1, tzinfo=timezone.utc)
    sample = pl.DataFrame(
        [
            # Only the available readings contribute to the reference.
            ("A", start, 8.5, 500.0, 1.0),
            ("A", start + timedelta(minutes=10), 8.0, 250.0, 0.0),
            ("A", start + timedelta(minutes=20), 8.5, 200.0, 0.0),
            ("A", start + timedelta(minutes=30), 8.9, 150.0, 0.0),
            ("A", start + timedelta(minutes=50), 8.0, 150.0, 0.0),
            ("A", start + timedelta(minutes=60), 8.0, 150.0, 0.0),
            ("A", start + timedelta(minutes=70), 8.0, 300.0, 0.0),
            ("B", start, 8.0, 250.0, 1.0),
            ("B", start + timedelta(minutes=10), 8.0, 200.0, 0.0),
            ("B", start + timedelta(minutes=20), 8.0, 200.0, 0.0),
            ("B", start + timedelta(minutes=30), 8.0, 200.0, 0.0),
        ],
        schema=[TURBINE, TIME, WIND, POWER, AVAILABILITY],
        orient="row",
    )

    periods = underproduction(sample.reverse())

    assert periods.select(TURBINE, TIME, "End", POWER, "Expected").rows() == [
        ("A", start + timedelta(minutes=10), start + timedelta(minutes=40), 200.0, 500.0)
    ]


def _app() -> ModelApplication[KelmarshStudy, KelmarshStudyModel]:
    return ModelApplication(
        build_main_view=KelmarshStudy,
        build_model=KelmarshStudyModel,
        setup_model=KelmarshStudy.connect_model,
    )


@pytest.fixture
def loaded_app() -> ModelApplication[KelmarshStudy, KelmarshStudyModel]:
    app = _app()
    view = app.main_view
    view.apply_arguments(Namespace(full=False))
    view.jobs.wait()
    return app


def test_review_study_filters_and_annotations_round_trip_without_browser(
    loaded_app: ModelApplication[KelmarshStudy, KelmarshStudyModel], tmp_path: Path
) -> None:
    view = loaded_app.main_view
    study = tmp_path / "review.kelmarsh"
    save_study(view, loaded_app.model, study)

    view.filters.turbines.selected = ["Kelmarsh 1"]
    first_day = date(2016, 11, 1)
    view.filters.dates.value = (first_day, None)
    table = view.pages.anomalies.table
    totals = view.pages.report.totals
    count = len(table.records)
    assert {record.turbine for record in table.records} == {"Kelmarsh 1"}

    assert table.open_row_menu(0)
    table.menu.annotate.triggered.emit()
    view.annotation.form.cause.text = "  Grid curtailment  "
    view.annotation.form.severity.value = "high"
    view.annotation.form.comment.text = "Check the operator log."
    view.annotation.accept()
    assert not view.annotation.is_visible
    assert totals.annotated.value == "1"
    assert table.records[0].cause == "Grid curtailment"

    assert table.open_row_menu(1)
    table.menu.dismiss.triggered.emit()
    view.confirmation.accept()
    assert len(table.records) == count - 1
    # on the page's entry, the anomalies neither annotated nor dismissed
    assert (totals.dismissed.value, view.pages.anomalies.badge) == ("1", str(count - 2))

    view.file_menu.save.triggered.emit()
    assert not view.has_unsaved_changes()

    # Open a study before running its loading job, as with `-f FILE`.
    reopened = _app()
    restored = reopened.main_view
    open_study(restored, reopened.model, study)
    restored.apply_arguments(Namespace(full=False))
    restored.jobs.wait()
    restored.set_language("fr")
    assert restored.filters.turbines.selected == ["Kelmarsh 1"]
    assert restored.filters.dates.value == (first_day, None)
    assert restored.pages.report.title == "Rapport"
    assert restored.pages.report.totals.dismissed.value == "1"
    assert len(restored.pages.anomalies.table.records) == count - 1
    assert restored.pages.anomalies.table.records[0].severity == "Élevée"
    restored_table = restored.pages.anomalies.table
    restored_table.search = "operator log"
    assert restored_table.shown_rows == [0]
    restored_table.toggle_detail(0)
    detail = restored_table.detail_view(0)
    assert isinstance(detail, AnomalyDetail)
    assert detail.comment.text == "Check the operator log."

    restored.file_menu.new.triggered.emit()
    assert not restored.discard_changes.is_visible
    assert len(restored.filters.turbines.selected) == 6
    assert restored.pages.report.totals.annotated.value == "0"
    assert restored.pages.report.totals.dismissed.value == "0"


def test_review_rejects_an_incomplete_annotation_and_preserves_canceled_changes(
    loaded_app: ModelApplication[KelmarshStudy, KelmarshStudyModel], tmp_path: Path
) -> None:
    view = loaded_app.main_view
    table = view.pages.anomalies.table
    save_study(view, loaded_app.model, tmp_path / "review.kelmarsh")
    count = len(table.records)

    assert table.open_row_menu(0)
    actions = table.menu
    actions.annotate.triggered.emit()
    assert view.annotation.is_visible
    view.annotation.accept()
    assert view.annotation.is_visible
    assert view.pages.report.totals.annotated.value == "0"
    view.annotation.reject()

    actions.dismiss.triggered.emit()
    view.confirmation.reject()
    assert len(table.records) == count

    assert table.open_row_menu(0)
    view.filters.turbines.selected = []
    actions.annotate.triggered.emit()
    actions.dismiss.triggered.emit()
    assert not view.annotation.is_visible
    assert not view.confirmation.is_visible

    view.filters.turbines.selected = ["Kelmarsh 1"]
    view.file_menu.new.triggered.emit()
    assert view.discard_changes.is_visible
    view.discard_changes.reject()
    assert view.filters.turbines.selected == ["Kelmarsh 1"]


def test_study_remembers_the_archive_and_new_returns_to_the_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Use one turbine from the local data to represent the archive without a download.
    monkeypatch.setattr(
        kelmarsh,
        "read_full",
        lambda job: kelmarsh.read_sample(job).filter(pl.col(TURBINE) == "Kelmarsh 1"),
    )
    app = _app()
    monkeypatch.setattr(sys, "argv", ["kelmarsh_study.py", "--full"])
    app.run()
    app.main_view.jobs.wait()
    study = tmp_path / "archive.kelmarsh"
    save_study(app.main_view, app.model, study)

    reopened = _app()
    restored = reopened.main_view
    monkeypatch.setattr(sys, "argv", ["kelmarsh_study.py", "-f", str(study)])
    reopened.run()
    restored.jobs.wait()
    assert restored.pages.power.table.row_count == 2016

    restored.file_menu.new.triggered.emit()
    assert not restored.discard_changes.is_visible
    restored.jobs.wait()
    assert restored.pages.power.table.row_count == 12096


def test_study_shows_why_measurements_could_not_load(monkeypatch: pytest.MonkeyPatch) -> None:
    message = "the sample could not be read"

    def unreadable(
        _job: Job[kelmarsh_study.Measurements, str], _full: bool
    ) -> kelmarsh_study.Measurements:
        raise OSError(message)

    monkeypatch.setattr(kelmarsh_study, "load_study_measurements", unreadable)
    view = _app().main_view
    view.apply_arguments(Namespace(full=False))
    view.jobs.wait()
    assert view.status.is_visible
    assert view.status.text == f"Could not load measurements: {message}"
    assert not view.pages.is_visible
