# Details and menus of a row

A row of a [table of records](tables.md#a-table-of-records) can expand to show a detail, and give
a menu of actions.

## Details under a row

A row of a `RecordTableView` can expand to show a detail under it: a view of its own, such as a
table of an order's parts. Subclass the table and override `build_detail`:

```python
from collections.abc import Hashable

import attrs

import composeui as cui


@attrs.frozen
class Part:
    name: str
    quantity: int


@attrs.frozen
class Order:
    number: int
    client: str
    parts: tuple[Part, ...] = ()


@cui.define_view
class PartsTableView(cui.RecordTableView[Part]):
    pass


@cui.define_view
class OrderDetail(cui.VerticalView):
    parts: PartsTableView


@cui.define_view
class OrdersTableView(cui.RecordTableView[Order]):
    def build_detail(self, record: Order) -> OrderDetail:
        return OrderDetail(
            frame=cui.Frame(title=f"Order {record.number} items"),
            parts=PartsTableView(
                columns=[cui.Column("name", "Part"), cui.Column("quantity", "Quantity")],
                records=list(record.parts),
            ),
        )

    def has_detail(self, record: Order) -> bool:
        return len(record.parts) > 0

    def detail_key(self, record: Order) -> Hashable:
        return record.number

    def detail_text(self, record: Order) -> str:
        return " ".join(part.name for part in record.parts)


@cui.define_view
class OrdersMainView(cui.MainView):
    orders: OrdersTableView = cui.child(
        OrdersTableView,
        columns=[cui.Column("number", "Order"), cui.Column("client", "Client")],
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.orders.records = [
            Order(101, "Martin", (Part("Pump", 2), Part("Sensor", 7))),
            Order(102, "Dupont"),
        ]
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The expanded row contains a framed Order 101 items table with Pump and Sensor](../images/guide/table-details-web.png) | ![The expanded row contains a framed Order 101 items table with Pump and Sensor, on Qt](../images/guide/table-details-qt.png) | ![The Order 101 items table shows under the table of the orders, titled 101 Martin, in a terminal](../images/guide/table-details-textual.png) |

- **Which rows expand.** `has_detail` says which records have a detail: all of them by
  default. A row with a detail starts with an arrow. A click on the arrow expands or collapses
  the row, and doesn't select or open it.
- **Expand on a click.** Set `expands_on_click = True` to expand or collapse a row with a click
  anywhere on it, as its arrow does. The click selects the row too, so the keys go on from it.
  A double click expands or collapses the row once, and opens nothing: Enter still opens the
  row. A click on a cell that edits, on a button or on a link, or with Ctrl or Shift, does what
  it does without the option. A click on a row without a detail only selects it. When a
  `selection_changed` callback gives new records, the row selected expands, wherever it moved.
  A click does one thing: setting `expands_on_click` and `activates_on_click` together raises
  a `ValueError`. The app sets the option: a study does not save it. Qt tints the row under the
  pointer if it has a detail.
- **The rows expanded.** `expanded_rows` holds the indexes in `records` of the rows expanded.
  The app sets it to expand rows itself. `expanded_changed` emits the new list when the user
  expands or collapses a row, not when the app sets it. `detail_view(row)` gives a row's detail,
  or `None` before it first expands.
- **A detail is built once.** The table builds a row's detail when the row first expands, and
  keeps it while the row is collapsed, with what the user did in it. Its signals get the main
  view and the model, as the table's do.
- **New records.** When `records` changes, each record keeps its detail and stays expanded if
  its key stays: `detail_key` gives the key, the record itself by default. A changed record
  with the same key gets a new detail, unless `update_detail(view, record)` shows the change
  in the detail and returns `True`. A record that the user edits in the table keeps its detail
  under its new key. Two records with the same key raise a `ValueError`. The table refuses a
  user's edit that would give a record the key of another one, and says why in a notification.
- **Search.** The table's search finds a row by the text of its cells, and by the text that
  `detail_text` gives: none by default.
- **Not saved.** The details and `expanded_rows` are the app's: the study doesn't save, load
  or reset them.

Qt shows the detail's widget under the row's cells, inset in a band across the table, and
the arrow in the row's header. The + and - keys expand and collapse the current row. On the
web, the arrow is a button in the row's first cell, and the detail is a row under it. Textual
tables show only text: the arrow is in the row's label, the + and - keys work as on Qt, and the
details show under the table, each with its row's text as its title. The names of the arrow
for screen readers are `expand_text` and `collapse_text`.

## A menu on each row

A table can give each row a menu of actions, such as Open and Delete the results for a list of
studies. Set its `row_menu` to a `Menu`, whose `ActionView` and `SeparatorAction` fields are the
entries, in order, as in a menu of the window:

```python
from typing import Optional, cast

import attrs

import composeui as cui


@attrs.frozen
class Study:
    name: str
    has_results: bool = False


@cui.define_view
class StudyMenu(cui.Menu):
    open_study: cui.ActionView = cui.child(cui.ActionView, text="Open")
    separator: cui.SeparatorAction = cui.child(cui.SeparatorAction)
    delete_results: cui.ActionView = cui.child(cui.ActionView, text="Delete the results")


@cui.define_view
class StudiesTableView(cui.RecordTableView[Study]):
    row_menu: Optional[cui.Menu] = cui.child(StudyMenu)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.row_menu_opened.connect(self._enable_entries)
        self.menu.delete_results.triggered.connect(self._delete_results)

    @property
    def menu(self) -> StudyMenu:
        return cast("StudyMenu", self.row_menu)

    def _enable_entries(self, row: int) -> None:
        self.menu.delete_results.is_enabled = self.records[row].has_results

    def _delete_results(self) -> None:
        row = self.menu_row
        if row is not None:  # None when the row is gone since the menu opened
            records = list(self.records)
            records[row] = attrs.evolve(records[row], has_results=False)
            self.records = records


@cui.define_view
class StudiesMainView(cui.MainView):
    studies: StudiesTableView = cui.child(StudiesTableView, columns=[cui.Column("name", "Study")])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.studies.records = [Study("Beam", has_results=True), Study("Plate")]
```

- **Entries for the row.** `row_menu_opened` emits the row's index in `rows` when the user opens
  its menu, before the menu shows. Its callbacks enable, disable, check or hide the entries for
  that row.
- **The menu's row.** `menu_row` holds the index of the row whose menu the user opened last. An
  entry's `triggered` callbacks read it to act on that row. It is `None` before the first
  opening, and once the row is gone.
- **New rows.** When `rows` changes, `menu_row` follows its row if the new rows hold the row's
  cells exactly once. A `RecordTableView` finds the row's record by `detail_key` instead, so a
  record that changes but keeps its key keeps its menu, and so does a record that the user
  edits in the table, under its new key. Else the menu closes, and `menu_row` becomes `None`.
- **Set once.** Give `row_menu` when the table is built, as a field's default or an argument:
  it can't change after.
- **Entries only.** A row's menu holds `ActionView` and `SeparatorAction` fields. A submenu or
  a file action (a `PickFileAction`, or the Open, Save, or Save As entry of `FileMenu`) raises a
  `TypeError`. An entry's `shortcut` does nothing there: the menu acts on the row it opened on.
- **Not saved.** The study doesn't save, load or reset the menu, its entries, or `menu_row`.

Qt pops up a `QMenu` at the pointer on a right click on a row, and under the current cell on
the keyboard's menu key or Shift+F10. Textual shows a list under the selected row on Shift+F10.

On the web, each row ends with a "⋮" button. Its list opens under it, or over it where the
window has no room under it. The keyboard's menu key or Shift+F10 on a row opens it too. The
arrow keys move through the entries, and Escape closes the list. An entry that changes while
its list is open shows the change at the next opening. The name of the button for screen
readers is `menu_text`.
