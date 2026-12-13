"""Dialogs held by layouts, a form and a list's records, shared by the backend tests."""

from __future__ import annotations

import functools
from typing import Union

import attrs
from typing_extensions import override

from composeui.core.view import (
    ButtonView,
    Column,
    DialogView,
    ExpanderView,
    FormView,
    GridView,
    HorizontalView,
    LabelRowInputView,
    LabelView,
    ListView,
    MainView,
    RecordTableView,
    SplitterView,
    TypedFormDialogView,
    VerticalView,
    View,
    child,
    define_view,
    grid_cell,
)
from tests.tables import ORDERS, Order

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


@define_view
class CachedMachines(Machines):
    """Machines whose views it keeps, by name: a machine shown again gets its view back."""

    @override
    def build_item(self, item: str) -> View:
        cache: dict[str, View] = self.__dict__.setdefault("_cache", {})
        if item not in cache:
            cache[item] = super().build_item(item)
        return cache[item]


@define_view
class CachedMachinesMainView(MainView):
    """A machine that Hide hides and Show shows again, with its view and its dialog."""

    app_title = "Machines"

    hide: ButtonView = child(ButtonView, text="Hide")
    show: ButtonView = child(ButtonView, text="Show")
    machines: CachedMachines = attrs.Factory(CachedMachines)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.machines.items = ["Machine 1"]
        self.hide.clicked.connect(lambda: setattr(self.machines, "items", []))
        self.show.clicked.connect(lambda: setattr(self.machines, "items", ["Machine 1"]))


@define_view
class CachedMachineOrders(RecordTableView[Order]):
    """Orders whose details, a machine with its dialog each, it keeps by number."""

    @override
    def build_detail(self, record: Order) -> View:
        cache: dict[int, View] = self.__dict__.setdefault("_cache", {})
        if record.number not in cache:
            cache[record.number] = Machine(text=LabelView(text=record.client))
        return cache[record.number]


@define_view
class CachedMachineOrdersMainView(MainView):
    """An order's detail that Hide hides and Show shows again, with its dialog."""

    app_title = "Orders"

    hide: ButtonView = child(ButtonView, text="Hide")
    show: ButtonView = child(ButtonView, text="Show")
    orders: CachedMachineOrders = child(CachedMachineOrders, columns=[Column("number", "Order")])

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.orders.records = list(ORDERS)
        self.orders.expanded_rows = [0]
        self.hide.clicked.connect(self._hide)
        self.show.clicked.connect(self._show)

    def _hide(self) -> None:
        self.orders.records = list(ORDERS[1:])

    def _show(self) -> None:
        self.orders.records = list(ORDERS)
        self.orders.expanded_rows = [0]
