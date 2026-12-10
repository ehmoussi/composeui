"""A pipe's details in tabs, shared by the backend tests of `TabView`."""

from __future__ import annotations

import attrs

from composeui.core.view import (
    ButtonView,
    FormView,
    LabelView,
    MainView,
    TabPage,
    TabView,
    TypedFormDialogView,
    child,
    define_view,
)


@define_view
class DetailsTab(TabPage):
    length: LabelView = child(LabelView, text="Length: 12 m")
    edit: ButtonView = child(ButtonView, text="Edit")


@define_view
class HistoryTab(TabPage):
    created: LabelView = child(LabelView, text="Created on Monday")


@define_view
class NotesTab(TabPage):
    note: LabelView = child(LabelView, text="Insulated in 2024")


@define_view
class PipeTabs(TabView):
    details: DetailsTab = child(DetailsTab, title="Details")
    history: HistoryTab = child(HistoryTab, title="History")
    notes: NotesTab = child(NotesTab, title="Notes")


@define_view
class TabsMainView(MainView):
    app_title = "Pipe"
    extension = ".pipe"

    tabs: PipeTabs = attrs.Factory(PipeTabs)


@define_view
class PipeTabsForm(FormView):
    tabs: PipeTabs = attrs.Factory(PipeTabs)


@define_view
class PipeTabsDialog(TypedFormDialogView[PipeTabsForm]):
    form: PipeTabsForm = attrs.Factory(PipeTabsForm)


@define_view
class TabsDialogMainView(MainView):
    app_title = "Pipe"
    extension = ".pipe"

    dialog: PipeTabsDialog = attrs.Factory(PipeTabsDialog)
