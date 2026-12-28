"""Pages inside a page, on two and three layers, for the tests of the routers inside a page."""

from __future__ import annotations

from composeui.core.view import (
    ButtonView,
    LabelView,
    LinkView,
    MainView,
    PageNavigation,
    PageView,
    Router,
    SidebarView,
    child,
    define_view,
)


@define_view
class PressurePage(PageView):
    route = "pressure"
    page_title = "Pressure"

    label: LabelView = child(LabelView, text="The pressure")


@define_view
class FlowPage(PageView):
    route = "flow"
    page_title = "Flow"

    button: ButtonView = child(ButtonView, text="Compute the flow")


@define_view
class ChartPages(Router):
    pressure: PressurePage = child(PressurePage)
    flow: FlowPage = child(FlowPage)


@define_view
class HiddenChartPages(ChartPages):
    navigation = PageNavigation.NONE


@define_view
class TablesPage(PageView):
    route = "tables"
    page_title = "Tables"

    label: LabelView = child(LabelView, text="The tables")


@define_view
class ChartsPage(PageView):
    route = "charts"
    page_title = "Charts"

    pages: ChartPages = child(ChartPages)


@define_view
class PlainChartsPage(PageView):
    route = "charts"
    page_title = "Charts"

    label: LabelView = child(LabelView, text="The charts")


@define_view
class HiddenChartsPage(ChartsPage):
    pages: ChartPages = child(HiddenChartPages)


@define_view
class ResultPages(Router):
    """Pages on three layers: the charts have pages of their own."""

    tables: TablesPage = child(TablesPage)
    charts: ChartsPage = child(ChartsPage)


@define_view
class ToolbarResultPages(ResultPages):
    navigation = PageNavigation.TOOLBAR


@define_view
class NoResultPages(ResultPages):
    navigation = PageNavigation.NONE


@define_view
class HiddenLastResultPages(ResultPages):
    charts: ChartsPage = child(HiddenChartsPage)


@define_view
class PlainResultPages(Router):
    """Pages on two layers."""

    tables: TablesPage = child(TablesPage)
    charts: PlainChartsPage = child(PlainChartsPage)


@define_view
class TrailResultPages(PlainResultPages):
    navigation = PageNavigation.BREADCRUMB


@define_view
class EmptyPages(Router):
    """A router whose app has no page for it yet."""


@define_view
class HomePage(PageView):
    route = "home"
    page_title = "Home"

    link: LinkView = child(LinkView, text="Run 42", route="results/charts", query={"run": "42"})


@define_view
class ResultsPage(PageView):
    route = "results"
    page_title = "Results"

    pages: Router = child(ResultPages)


@define_view
class MainPages(Router):
    home: HomePage = child(HomePage)
    results: ResultsPage = child(ResultsPage)


@define_view
class InnerPagesMainView(MainView):
    app_title = "Inner pages"
    extension = ".inner"

    router: MainPages = child(MainPages)


@define_view
class PlainResultsPage(ResultsPage):
    pages: Router = child(PlainResultPages)


@define_view
class SideListPages(MainPages):
    navigation = PageNavigation.SIDE_LIST

    results: ResultsPage = child(PlainResultsPage)


@define_view
class SideListInnerMainView(InnerPagesMainView):
    """The main pages listed in a sidebar, not in the toolbar."""

    sidebar: SidebarView = child(SidebarView, title="Pages")
    router: MainPages = child(SideListPages)


def inner_pages_view(pages: type[Router]) -> InnerPagesMainView:
    """Build the main view whose page of the results holds the router `pages`."""
    return InnerPagesMainView(router=MainPages(results=ResultsPage(pages=pages())))
