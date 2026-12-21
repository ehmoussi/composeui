# /// script
# requires-python = ">=3.9"
# dependencies = ["attrs", "composeui[web]>=0.5.0", "polars>=1.36.1", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "a2bb4139558c479287059ca5780039496b1a43eb"
# ///
"""Review the aftershock sequences of the world's great earthquakes since 1970.

The earthquakes dashboard grown into an application: its overview is now one page of three.
Run ``uv run application.py`` for the web, with ``dashboard.py`` beside it. For Qt and
Textual, run ``uv run --with "composeui[pyside6]" application.py --backend qt`` or
``uv run --with "composeui[tui]" application.py --backend textual`` (no map on Textual).

The first start downloads the USGS catalogue beside the script (21 MB), which every session
then shares. A sequence is an earthquake of magnitude 7 or more and those that follow it within
30 days and a distance that grows with its magnitude. The user annotates or deletes each
sequence; a study saves the annotations and the filters.

Data from the U.S. Geological Survey, in the public domain (https://earthquake.usgs.gov/).
"""

from __future__ import annotations

import re
from datetime import datetime
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Optional, cast
from urllib.request import urlretrieve

import attrs
import polars as pl
from typing_extensions import override

from composeui.core.application import run
from composeui.core.dashboard import DashboardView, fill_filters, filtered
from composeui.core.reactivity import reactive
from composeui.core.shared import shared_data
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    as_parameters,
    per_session,
    table,
)
from composeui.core.translation import T
from composeui.core.view import (
    OMIT,
    STRETCH,
    ActionView,
    Column,
    DialogKind,
    DialogView,
    FormComboBoxView,
    FormInputView,
    FormTextAreaView,
    FormView,
    HorizontalView,
    LabelView,
    LanguageMenu,
    Menu,
    MetricView,
    PageNavigation,
    PageView,
    PageWidth,
    RecordTableView,
    Router,
    SourceTableView,
    SplitterView,
    TreeNode,
    TreeView,
    TypedFormDialogView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from composeui.core.jobs import Job

if TYPE_CHECKING or __package__:
    from examples.earthquakes import dashboard
else:
    dashboard = import_module("dashboard")

CATALOGUE = Path(__file__).with_name("earthquakes-catalogue.parquet")
CATALOGUE_URL = (
    "https://github.com/ehmoussi/composeui/releases/download/"
    "earthquakes-catalogue/earthquakes-catalogue.parquet"
)
GREAT = 7.0  # the magnitude from which an earthquake starts a sequence
DAYS = 30  # how long a sequence lasts
TIME, MAGNITUDE, PLACE = dashboard.TIME, dashboard.MAGNITUDE, "Place"
MECHANISMS: dict[str, str] = {
    T("Thrust"): "thrust",
    T("Normal"): "normal",
    T("Strike-slip"): "strike-slip",
}


@shared_data
def read_earthquakes(_job: Job[pl.DataFrame]) -> pl.DataFrame:
    """Read the earthquakes once, for every session, the latest first."""
    if not CATALOGUE.is_file():  # once; a failed download leaves no catalogue
        part = CATALOGUE.with_suffix(".part")
        urlretrieve(CATALOGUE_URL, part)  # noqa: S310 (fixed HTTPS URL)
        part.replace(CATALOGUE)
    return pl.read_parquet(CATALOGUE).reverse()  # once: a reverse per session would copy it


@shared_data
def read_sequences(job: Job[pl.DataFrame]) -> pl.DataFrame:
    """Find the sequences once, for every session."""
    return find_sequences(read_earthquakes(job))


def find_sequences(earthquakes: pl.DataFrame) -> pl.DataFrame:
    """Count each great earthquake's aftershocks: in the next 30 days, and close enough."""
    great = earthquakes.filter(pl.col(MAGNITUDE) >= GREAT).with_columns(
        key=pl.col(TIME).dt.strftime("%Y-%m-%dT%H:%M:%S"),
        # the distance of Gardner and Knopoff (1974), in km
        radius=10 ** (0.1238 * pl.col(MAGNITUDE) + 0.983),
    )
    # only the columns needed: the pairs are many, over a million in the whole catalogue
    windows = great.select(
        "key", "radius", "Latitude", "Longitude", TIME, end=pl.col(TIME) + pl.duration(days=DAYS)
    )
    after = earthquakes.select(TIME, "Latitude", "Longitude", MAGNITUDE)
    pairs = windows.join_where(
        after,
        pl.col(f"{TIME}_after") > pl.col(TIME),
        pl.col(f"{TIME}_after") <= pl.col("end"),
        suffix="_after",
    )
    lat, lat0 = pl.col("Latitude_after").radians(), pl.col("Latitude").radians()
    half = ((lat - lat0) / 2).sin() ** 2 + lat.cos() * lat0.cos() * (
        (pl.col("Longitude_after").radians() - pl.col("Longitude").radians()) / 2
    ).sin() ** 2
    counts = (
        pairs.filter(2 * 6371 * half.sqrt().arcsin() <= pl.col("radius"))
        .group_by("key")
        .agg(aftershocks=pl.len(), largest=pl.col(MAGNITUDE).max())
    )
    return (
        great.join(counts, on="key", how="left")
        .with_columns(pl.col("aftershocks").fill_null(0))
        .sort(TIME, descending=True)
    )


@attrs.frozen
class Annotation:
    sequence: str
    region: str
    mechanism: str
    comment: str
    deleted: bool = False


class Annotations(SqliteTable):
    create = """
        CREATE TABLE annotation (
            sequence TEXT PRIMARY KEY NOT NULL,
            region TEXT NOT NULL,
            mechanism TEXT NOT NULL CHECK (mechanism IN ('', 'thrust', 'normal', 'strike-slip')),
            comment TEXT NOT NULL,
            deleted INTEGER NOT NULL CHECK (deleted IN (0, 1)),
            CHECK (deleted = 1 OR trim(region) <> '')
        );
    """

    def annotations(self) -> dict[str, Annotation]:
        rows = self.fetch(Annotation, "SELECT * FROM annotation")
        return {annotation.sequence: annotation for annotation in rows}

    def save(self, annotation: Annotation) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO annotation"
                " VALUES (:sequence, :region, :mechanism, :comment, :deleted)",
                as_parameters(annotation),
            )


class StudyDatabase(SqliteDatabase):
    annotations = table(Annotations)


class EarthquakesModel(DatabaseModel):
    study = per_session(StudyDatabase, data_name="annotations.sqlite")


def region_of(place: str) -> str:
    """Get the region of a place, e.g. Japan for "2025 Aomori Prefecture, Japan Earthquake"."""
    return re.sub(r"^\d{4} | Earthquake$", "", place).rsplit(", ", 1)[-1]


@attrs.frozen
class AftershockSequence:
    key: str
    time: datetime
    magnitude: float
    place: str
    region: str
    aftershocks: int
    largest: Optional[float]
    radius: float
    note: Optional[Annotation]
    status: str = ""  # in the user's language


@define_view
class OverviewPage(PageView):
    route = "overview"
    page_title = T("Overview")
    width = PageWidth.WIDE

    metrics: dashboard.Metrics = child(dashboard.Metrics)
    overview: dashboard.Overview = child(dashboard.Overview)
    table: SourceTableView = child(
        SourceTableView,
        export_filename="earthquakes.csv",
        column_formats=dashboard.COLUMN_FORMATS,
    )


@define_view
class SequenceMenu(Menu):
    annotate: ActionView = child(ActionView, text=T("Annotate"))
    delete: ActionView = child(ActionView, text=T("Delete"))


@define_view
class SequenceTable(RecordTableView[AftershockSequence]):
    row_menu: Optional[Menu] = child(SequenceMenu)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.menu.annotate.triggered.connect(self._annotate)
        self.menu.delete.triggered.connect(self._delete)

    @property
    def menu(self) -> SequenceMenu:
        return cast("SequenceMenu", self.row_menu)

    def _annotate(self, *, main_view: EarthquakesApplication) -> None:
        if (row := self.menu_row) is not None:
            main_view.edit_annotation(self.records[row])

    def _delete(self, *, main_view: EarthquakesApplication) -> None:
        if (row := self.menu_row) is not None:
            main_view.confirm_deletion(self.records[row])

    @override
    def detail_key(self, record: AftershockSequence) -> str:
        return record.key

    @override
    def build_detail(self, record: AftershockSequence) -> LabelView:
        text: str = self.tr("{count} aftershocks within {radius:.0f} km and 30 days").format(
            count=record.aftershocks, radius=record.radius
        )
        if record.largest is not None:
            text += self.tr(", the largest of magnitude {largest:.1f}").format(
                largest=record.largest
            )
        if (note := record.note) is not None and note.comment:
            text += f". {note.comment}"
        return LabelView(text=text)


def _time_text(time: datetime) -> str:
    return f"{time:%Y-%m-%d %H:%M}"


@define_view
class SequenceBrowser(SplitterView):
    regions: TreeView = attrs.field(factory=TreeView, metadata={STRETCH: 1})
    table: SequenceTable = attrs.field(
        factory=lambda: SequenceTable(
            columns=[
                Column("time", T("Time (UTC)"), sortable=True, text=_time_text),
                Column("magnitude", T("Magnitude"), sortable=True),
                Column("place", T("Place")),
                Column("aftershocks", T("Aftershocks"), sortable=True),
                Column("status", T("Status"), filterable=True),
            ]
        ),
        metadata={STRETCH: 3},
    )


@define_view
class SequencesPage(PageView):
    route = "sequences"
    page_title = T("Sequences")
    width = PageWidth.WIDE

    help: LabelView = child(
        LabelView, text=T("Pick a region in the tree. Annotate or delete a sequence by its menu.")
    )
    browser: SequenceBrowser = child(SequenceBrowser)


@define_view
class Totals(HorizontalView):
    unreviewed: MetricView = child(MetricView, label=T("To review"))
    annotated: MetricView = child(MetricView, label=T("Annotated"))
    deleted: MetricView = child(MetricView, label=T("Deleted"))


@define_view
class ReportPage(PageView):
    route = "report"
    page_title = T("Report")

    scope: LabelView = child(LabelView, text=T("Sequences of the earthquakes filtered."))
    totals: Totals = child(Totals)


@define_view
class Pages(Router):
    navigation = PageNavigation.SIDE_LIST
    overview: OverviewPage = child(OverviewPage)
    sequences: SequencesPage = child(SequencesPage)
    report: ReportPage = child(ReportPage)


@define_view
class AnnotationForm(FormView):
    region: FormInputView = child(FormInputView, label=T("Region"))
    mechanism: FormComboBoxView[str] = child(
        FormComboBoxView[str], label=T("Mechanism"), values=MECHANISMS
    )
    comment: FormTextAreaView = child(FormTextAreaView, label=T("Comment"))


@define_view
class AnnotationDialog(TypedFormDialogView[AnnotationForm]):
    form: AnnotationForm = child(AnnotationForm)
    title: str = T("Annotate the sequence")
    accept_text: str = T("Save")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add_check(self._check_region, self.form.region.text_edited)

    def _check_region(self) -> Optional[str]:
        return None if self.form.region.text.strip() else self.tr("Enter a region.")


@define_view
class DeleteDialog(DialogView):
    kind: DialogKind = DialogKind.CONFIRM
    title: str = T("Delete the sequence")
    text: str = T("Remove this sequence from the review?")
    accept_text: str = T("Delete")
    is_destructive: bool = True


@define_view
class EarthquakesApplication(DashboardView):
    app_title = T("Earthquake sequences")
    extension = ".earthquakes"
    has_file_menu = True
    autosave = True
    translations_dir = Path(__file__).with_name("locales")

    language_menu: LanguageMenu = child(LanguageMenu)
    filters: dashboard.Filters = child(dashboard.Filters, title=T("Filters"))
    status: LabelView = attrs.field(factory=LabelView, metadata={OMIT: True})
    pages: Pages = attrs.field(factory=Pages, metadata={OMIT: True})
    annotation: AnnotationDialog = attrs.field(factory=AnnotationDialog, metadata={OMIT: True})
    confirmation: DeleteDialog = attrs.field(factory=DeleteDialog, metadata={OMIT: True})
    # App state can trigger reactions without asking the main renderer to display it.
    annotations: dict[str, Annotation] = attrs.field(
        factory=dict, init=False, on_setattr=attrs.setters.NO_OP, metadata={OMIT: True}
    )
    sequences: list[AftershockSequence] = attrs.field(
        factory=list, init=False, on_setattr=attrs.setters.NO_OP, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self._chosen: Optional[AftershockSequence] = None  # by a row's menu
        self.loader = self.jobs.task(read_earthquakes)
        self.finder = self.jobs.task(read_sequences)
        self.loader.show_state(
            self.status, views=[self.pages], loading_text=T("Loading the catalogue…")
        )
        self.annotation.accepting.connect(self._save_annotation)
        self.confirmation.accepted.connect(self._delete_sequence)
        # at the start, and after New and Open, which drop the loader's result
        self.loaded.connect(self._load)

    def connect_model(self, model: EarthquakesModel) -> None:
        model.study.annotations.changed.connect(self._read_annotations, now=True)

    def _read_annotations(self, model: EarthquakesModel) -> None:
        self.annotations = model.study.annotations.annotations()

    def _load(self) -> None:
        self.loader.start()
        self.finder.start()

    @reactive
    def fill(self) -> None:
        if (earthquakes := self.loader.result) is not None:
            fill_filters(self.filters, earthquakes)

    @reactive
    def show_overview(self) -> None:
        if (earthquakes := self.loader.result) is not None:
            page = self.pages.overview
            rows = filtered(earthquakes, self.filters)
            dashboard.show_earthquakes(rows, page.metrics, page.overview, page.table)

    @reactive
    def take_sequences(self) -> None:  # after the loader, which fills the filters: else twice
        if self.loader.result is None or (found := self.finder.result) is None:
            return
        sequences = []
        deleted = 0
        # a sequence passes the filters as its great earthquake does
        for row in filtered(found, self.filters).iter_rows(named=True):
            note = self.annotations.get(row["key"])
            if note is not None and note.deleted:
                deleted += 1
                continue
            place = row[PLACE] or ""
            sequences.append(
                AftershockSequence(
                    row["key"],
                    row[TIME],
                    row[MAGNITUDE],
                    place,
                    region_of(place) if note is None else note.region,
                    row["aftershocks"],
                    row["largest"],
                    row["radius"],
                    note,
                )
            )
        self.sequences = sequences
        self.pages.sequences.browser.regions.nodes = [
            TreeNode(
                region,
                [
                    TreeNode(f"M{s.magnitude:.1f} {s.time:%Y-%m-%d}", key=s.key)
                    for s in sequences
                    if s.region == region
                ],
            )
            for region in sorted({sequence.region for sequence in sequences})
        ]
        unreviewed = sum(sequence.note is None for sequence in sequences)
        totals = self.pages.report.totals
        totals.unreviewed.value = str(unreviewed)
        totals.annotated.value = str(len(sequences) - unreviewed)
        totals.deleted.value = str(deleted)
        self.pages.sequences.badge = str(unreviewed) if unreviewed > 0 else ""

    @reactive
    def show_region(self) -> None:
        browser = self.pages.sequences.browser
        selected = browser.regions.selected
        browser.table.records = [
            attrs.evolve(
                sequence,
                status=self.tr("To review") if sequence.note is None else self.tr("Annotated"),
            )
            for sequence in self.sequences
            if selected is None or sequence.region == selected[0]
        ]

    @override
    def retranslate(self) -> None:
        super().retranslate()
        self.show_region()
        if hasattr(self, "loader"):  # not on its first call, as the view is built
            self.show_overview()  # the charts' series, named in the language

    def edit_annotation(self, sequence: AftershockSequence) -> None:
        form, note = self.annotation.form, sequence.note
        form.region.text = sequence.region
        form.mechanism.value = None if note is None or not note.mechanism else note.mechanism
        form.comment.text = "" if note is None else note.comment
        self._chosen = sequence
        self.annotation.open()

    def confirm_deletion(self, sequence: AftershockSequence) -> None:
        self._chosen = sequence
        self.confirmation.open()

    def _save_annotation(self, *, model: EarthquakesModel) -> None:
        form, sequence = self.annotation.form, self._chosen
        assert sequence is not None  # set by the row's menu, as the dialog opens
        region, mechanism = form.region.text.strip(), form.mechanism.value or ""
        with self.annotation.refusing(self.tr("Could not save the annotation: {error}")):
            model.study.annotations.save(
                Annotation(sequence.key, region, mechanism, form.comment.text)
            )
            self.notify(self.tr("Annotated the sequence of {place}.").format(place=sequence.place))

    def _delete_sequence(self, *, model: EarthquakesModel) -> None:
        sequence = self._chosen
        assert sequence is not None  # set by the row's menu, as the dialog opens
        note = sequence.note or Annotation(sequence.key, "", "", "")
        with self.refusing(self.tr("Could not delete the sequence: {error}")):
            model.study.annotations.save(attrs.evolve(note, deleted=True))


def main() -> None:
    run(
        EarthquakesApplication,
        build_model=EarthquakesModel,
        setup_model=EarthquakesApplication.connect_model,
    )


if __name__ == "__main__":
    main()
