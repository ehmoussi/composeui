"""A form creating a record beside two pages, shared by the backend tests of `SidebarView`."""

from __future__ import annotations

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ButtonView,
    FormView,
    LabelRowInputView,
    MainView,
    PageNavigation,
    SidebarView,
    child,
    define_view,
)
from tests.pages import PagesRouter


@define_view
class NewRecordForm(FormView):
    name: LabelRowInputView = child(LabelRowInputView, label="Name")


@define_view
class NewRecordSidebar(SidebarView):
    form: NewRecordForm = Factory(NewRecordForm)
    create: ButtonView = child(ButtonView, text="Create")


@define_view
class SidebarMainView(MainView):
    app_title = "Records"
    extension = ".records"

    sidebar: NewRecordSidebar = child(NewRecordSidebar, title="New record")
    router: PagesRouter = Factory(PagesRouter)


@define_view
class SideListRouter(PagesRouter):
    navigation = PageNavigation.SIDE_LIST


@define_view
class SideListMainView(MainView):
    """The pages listed in the sidebar, above its form, each page in a section of its own."""

    app_title = "Records"
    extension = ".records"

    sidebar: NewRecordSidebar = child(NewRecordSidebar, title="New record")
    router: SideListRouter = Factory(SideListRouter)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.router.inputs.section = "Study"
        self.router.results.section = "Analysis"
