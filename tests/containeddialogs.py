"""Dialogs held by layouts, a form and a list's records, shared by the backend tests."""

from __future__ import annotations

import functools
from typing import Union

import attrs
from typing_extensions import override

from composeui.core.view import (
    ButtonView,
    DialogView,
    ExpanderView,
    FormView,
    GridView,
    HorizontalView,
    LabelRowInputView,
    LabelView,
    ListView,
    MainView,
    SplitterView,
    TypedFormDialogView,
    VerticalView,
    View,
    child,
    define_view,
    grid_cell,
)

#: the fields of `HolderMainView` holding a form dialog and a message
HOLDERS = ("column", "row", "grid", "splitter", "expander", "form")


@define_view
class NameForm(FormView):
    name: LabelRowInputView = child(LabelRowInputView, label="Name")


@define_view
class NameDialog(TypedFormDialogView[NameForm]):
    form: NameForm = attrs.Factory(NameForm)


@define_view
class DialogsColumn(VerticalView):
    text: LabelView = child(LabelView, text="Machines")
    editor: NameDialog = attrs.Factory(NameDialog)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


@define_view
class DialogsRow(HorizontalView):
    text: LabelView = child(LabelView, text="Machines")
    editor: NameDialog = attrs.Factory(NameDialog)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


@define_view
class DialogsGrid(GridView):
    text: LabelView = grid_cell((0, 0), LabelView, text="Machines")
    # no cell: a dialog takes none
    editor: NameDialog = attrs.Factory(NameDialog)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


@define_view
class DialogsSplitter(SplitterView):
    text: LabelView = child(LabelView, text="Machines")
    editor: NameDialog = attrs.Factory(NameDialog)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


@define_view
class DialogsExpander(ExpanderView):
    text: LabelView = child(LabelView, text="Machines")
    editor: NameDialog = attrs.Factory(NameDialog)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


@define_view
class DialogsForm(FormView):
    host: LabelRowInputView = child(LabelRowInputView, label="Host")
    editor: NameDialog = attrs.Factory(NameDialog)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


Holder = Union[
    DialogsColumn, DialogsRow, DialogsGrid, DialogsSplitter, DialogsExpander, DialogsForm
]
HOLDER_TYPES = (
    DialogsColumn,
    DialogsRow,
    DialogsGrid,
    DialogsSplitter,
    DialogsExpander,
    DialogsForm,
)


@define_view
class Machine(VerticalView):
    text: LabelView = child(LabelView)
    confirm: DialogView = child(DialogView, text="Delete the machine?")


@define_view
class Machines(ListView[str]):
    @override
    def build_item(self, item: str) -> View:
        view = Machine(text=LabelView(text=item))
        # its confirmation deletes it
        view.confirm.accepted.connect(functools.partial(self._delete, item))
        return view

    def _delete(self, item: str) -> None:
        self.items = [other for other in self.items if other != item]


@define_view
class HolderMainView(MainView):
    app_title = "Machines"

    column: DialogsColumn = attrs.Factory(DialogsColumn)
    row: DialogsRow = attrs.Factory(DialogsRow)
    grid: DialogsGrid = attrs.Factory(DialogsGrid)
    splitter: DialogsSplitter = attrs.Factory(DialogsSplitter)
    expander: DialogsExpander = attrs.Factory(DialogsExpander)
    form: DialogsForm = attrs.Factory(DialogsForm)
    add: ButtonView = child(ButtonView, text="Add a machine")
    machines: Machines = attrs.Factory(Machines)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(self._add)

    def _add(self) -> None:
        """Add a machine, and ask at once whether to delete it."""
        self.machines.items = [*self.machines.items, f"Machine {len(self.machines.items) + 1}"]
        machine = self.machines.item_views[-1]
        assert isinstance(machine, Machine)
        machine.confirm.open()

    def holder(self, name: str) -> Holder:
        """Get the view `name` of `HOLDERS`."""
        holder = getattr(self, name)
        assert isinstance(holder, HOLDER_TYPES)
        return holder
