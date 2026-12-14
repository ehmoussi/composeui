"""Links between the pages of a router, shared by the core, contract and backend tests."""

from __future__ import annotations

import attrs
from typing_extensions import override

from composeui.core.view import (
    BreadcrumbView,
    CellWidget,
    Column,
    Crumb,
    LabelView,
    LinkView,
    MainView,
    PageView,
    RecordTableView,
    Router,
    TableView,
    child,
    define_view,
)


@attrs.frozen
class RunFile:
    """A file that a run made: the table shows its name, not its run."""

    name: str
    run: str


@define_view
class RunFilesTable(RecordTableView[RunFile]):
    """Files whose View link opens their run's page, by their run and their study."""

    #: the study the files are of, which no row shows; private: no renderer shows it
    _study: str = "12"

    @override
    def link_query(self, row: int, column: int) -> dict[str, str]:
        record = self.records[row]
        return {"study": self._study, "run": record.run, "file": record.name}


@define_view
class RunsPage(PageView):
    route = "runs"
    page_title = "Runs"

    latest: LinkView = child(LinkView, text="Run 42", route="run", query={"run": "42"})
    runs: TableView = child(
        TableView,
        headers=["Run", "Results"],
        rows=[["7", "Results of 7"], ["8", "Results of 8"]],
        sortable_columns=[0],
        cell_widgets={1: CellWidget.link("run", {"run": 0})},
    )
    files: RunFilesTable = child(
        RunFilesTable,
        columns=[Column("name", "File"), Column("name", "", widget=CellWidget.link("run"))],
        records=[RunFile("resu.rmed", "7")],
    )


@define_view
class RunPage(PageView):
    route = "run"
    page_title = "Run"

    crumbs: BreadcrumbView = child(BreadcrumbView)
    shown: LabelView = child(LabelView)
    #: the same page, for the next run
    next_run: LinkView = child(LinkView, text="Next run", route="run")


@define_view
class LinksRouter(Router):
    runs: RunsPage = child(RunsPage)
    run: RunPage = child(RunPage)


@define_view
class LinksMainView(MainView):
    """Runs, a page per run that its address names, and a breadcrumb back to the runs."""

    router: LinksRouter = child(LinksRouter)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.router.route_changed.connect(self._show_run)

    def _show_run(self) -> None:
        run = self.router.current_query.get("run", "")
        self.router.run.shown.text = f"Run {run}"
        self.router.run.crumbs.crumbs = (Crumb("Runs", route="runs"), Crumb(f"Run {run}"))
        if run.isdigit():
            self.router.run.next_run.query = {"run": str(int(run) + 1)}
