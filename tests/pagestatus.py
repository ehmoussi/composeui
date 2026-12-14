"""A status bar on a page not built yet, which a label of the page shown copies.

Shared by the backend tests of the timer that clears its message.
"""

from __future__ import annotations

import threading

import attrs

from composeui.core.reactivity import reactive
from composeui.core.view import (
    OMIT,
    ButtonView,
    LabelView,
    MainView,
    PageView,
    Router,
    StatusBar,
    child,
    define_view,
)


class CopyThreads:
    """The threads that copied the report's message, in order."""

    def __init__(self) -> None:
        self.threads: list[threading.Thread] = []


@define_view
class HomePage(PageView):
    route = "home"
    page_title = "Home"

    report_status: LabelView = child(LabelView, text="")
    save: ButtonView = child(ButtonView, text="Save")


@define_view
class ReportPage(PageView):
    route = "report"
    page_title = "Report"

    status: StatusBar = child(StatusBar, timeout=0.01)


@define_view
class ReportRouter(Router):
    home: HomePage = child(HomePage)
    report: ReportPage = child(ReportPage)


@define_view
class ReportMainView(MainView):
    router: ReportRouter = child(ReportRouter)
    copy_threads: CopyThreads = attrs.field(
        factory=CopyThreads, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @reactive
    def copy_report_status(self) -> None:
        self.router.home.report_status.text = self.router.report.status.message
        self.copy_threads.threads.append(threading.current_thread())


def report_main_view() -> ReportMainView:
    """Build the app: Save shows a message on the report page, not built yet."""
    main_view = ReportMainView()
    report = main_view.router.report
    main_view.router.home.save.clicked.connect(lambda: report.status.show_message("Saved"))
    return main_view
