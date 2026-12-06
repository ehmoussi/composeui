"""Links between the pages of a router, shared by the core, contract and backend tests."""

from __future__ import annotations

from typing_extensions import override

from composeui.core.view import (
    BreadcrumbView,
    CellWidget,
    Crumb,
    LabelView,
    LinkView,
    MainView,
    PageView,
    Router,
    TableView,
    child,
    define_view,
)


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
