# Tabs, panes, and a list of views

These views share the space of a page between several views: tabs show one at a time, panes
show them together, with borders that the user drags, and a list shows a view per record.

## Tabs

A `TabView` shows its views one tab at a time. The user picks a tab from a row of tabs, for
example the details of a record and its history. Its `TabPage` fields are the tabs, in
order. Each tab shows its `title` and has its view fields as its content, in a column:

```python
import composeui as cui


@cui.define_view
class DetailsTab(cui.TabPage):
    length: cui.LabelView = cui.child(cui.LabelView, text="Length: 12 m")


@cui.define_view
class HistoryTab(cui.TabPage):
    last_change: cui.LabelView = cui.child(cui.LabelView, text="Installed in 2019")


@cui.define_view
class PipeTabs(cui.TabView):
    details: DetailsTab = cui.child(DetailsTab, title="Details")
    history: HistoryTab = cui.child(HistoryTab, title="History")


@cui.define_view
class PipeMainView(cui.MainView):
    tabs: PipeTabs = cui.child(PipeTabs)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser Details tab shows Length: 12 m](../images/guide/tabs-web.png) | ![The Details tab shows Length: 12 m beside the History tab](../images/guide/tabs-qt.png) | ![The terminal Details tab shows Length: 12 m](../images/guide/tabs-textual.png) |

The view starts on the first tab. Code shows another tab with `current_index`, counted from
0. `current_tab` is the tab shown. `current_changed` reports the user's picks.

- **Not study data.** The tab shown is navigation, as for pages. The
  [session](../user-guide/saving-and-loading-state.md#what-a-session-keeps) keeps it.
- **Hidden and disabled tabs.** A hidden tab page hides its tab. The user cannot pick a disabled
  tab page.
- **Not [pages](organizing-the-window.md#pages).** Tabs live inside a page or a form, and have no
  address of their own. In a form, the form checks the rows of every tab, also of the tabs not shown
  (see [Form dialogs](dialogs.md#form-dialogs)).
- **A count on a tab.** A tab page's `badge` shows a short text after its title, in a small
  rounded badge, such as the number of runs that the tab lists. The app sets it as the count
  changes. Empty, the default, no badge shows. The badge is not part of the title, so it is
  never translated. A screen reader reads it with the title, as the tab's name. A study doesn't
  save it: Open keeps it, and New sets it back. A session keeps it.

Qt shows a `QTabWidget`, Textual a `TabbedContent`, and the web a row of tabs. On the web,
the arrow keys move between the tabs. The web sends only the shown tab's views: a tab's views
arrive when the user picks it. Qt and the web build a tab's views the first time the tab shows,
as they do a page. The title, badge and state of a tab show on its tab at once. Qt shows the
badge as a gray label on the tab, Textual in reverse colors, and the web as a daisyUI badge.
[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) shows its charts on the
Results tab, and the points that they plot, as a table, on the Points tab.

## Resizable panes

A `SplitterView` lays out its view fields side by side, as panes. The user drags the border
between two panes to resize them, for example a study tree beside its result. Each pane
starts with its share of the width. The `stretch` of its field sets the share, as in
a `HorizontalView`:

```python
import composeui as cui


@cui.define_view
class StudySplitter(cui.SplitterView):
    study: cui.TreeView = cui.child(
        cui.TreeView,
        nodes=[cui.TreeNode("Study 1", [cui.TreeNode("Monte Carlo"), cui.TreeNode("Sobol")])],
        expanded=[("Study 1",)],
    )
    result: cui.TableView = cui.field(
        cui.child(cui.TableView, headers=["Input", "Index"], rows=[["Radius", "0.82"]]), stretch=3
    )


@cui.define_view
class StudyMainView(cui.MainView):
    panes: StudySplitter = cui.child(StudySplitter)
```

| Desktop web | Narrow web | Qt | Textual |
| --- | --- | --- | --- |
| ![A divider separates the panes at desktop width](../images/widgets/SplitterView-web.png) | ![A narrow page stacks the same panes](../images/guide/narrow-splitter-web.png) | ![Room and detail panes sit beside each other](../images/widgets/SplitterView-qt.png) | ![The panes sit beside each other in a terminal](../images/widgets/SplitterView-textual.png) |

`sizes` holds the shares of the panes (here `[1, 3]`). To share the width differently, code
sets `sizes`.

The user drags a border, or moves it with the arrow keys once the border has the focus.
After that, `sizes` holds the panes shown, in percent of their width. `resized` reports
them once the user drops the border. It never reports them when code sets `sizes`.

- A pane never shrinks to nothing. A hidden pane leaves its width to the other panes.
- When `sizes` has a `converter` that rounds, such as to quarters of the width, an arrow key moves
  the border to the next sizes that the converter gives. When there are none before a pane's
  minimum, the border stays.
- The width of the panes is layout, not study data: a study never saves, loads, or resets it.
  The [session](../user-guide/saving-and-loading-state.md#what-a-session-keeps) keeps it.

Qt shows a `QSplitter`. Textual shows a row of panes with a `│` border between two panes.
The web shows an ARIA window splitter. Side by side, each pane is at least 12rem wide, so
that its text stays readable: the border stops there. When a splitter is narrower than 42rem,
the web stacks its panes without borders. It stacks the views of a row in the same way, but
puts a row of [form fields](../user-guide/laying-out-views.md#form-fields-in-a-narrow-panel) in
columns.
[`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py) shows its tree of pipes
by material in a splitter, beside the expanders of the pipes.

### Panes one above the other

A subclass that sets `orientation` to `Orientation.VERTICAL` lays out its panes one above
the other instead. The panes then share its height, for example a chart above its table:

```python
import composeui as cui


@cui.define_view
class ResultSplitter(cui.SplitterView):
    orientation = cui.Orientation.VERTICAL

    chart: cui.ChartView = cui.field(
        cui.child(
            cui.ChartView,
            title="Pressure Drop",
            x=cui.Axis("Flow rate", unit="L/s"),
            y=cui.Axis("Pressure drop", unit="kPa"),
            height=235,
            series=[
                cui.Series.line("Computed", [1, 2, 3, 4], [4, 9, 15, 23]),
                cui.Series.scatter("Measured", [1, 2, 3, 4], [4.2, 8.9, 14.8, 23.6]),
            ],
        ),
        stretch=2,
    )
    measurements: cui.TableView = cui.child(
        cui.TableView,
        headers=["Flow rate (L/s)", "Measured (kPa)", "Computed (kPa)"],
        rows=[["1", "4.2", "4"], ["2", "8.9", "9"], ["3", "14.8", "15"], ["4", "23.6", "23"]],
    )


@cui.define_view
class ResultMainView(cui.MainView):
    panes: ResultSplitter = cui.child(ResultSplitter)
```

Its `sizes` are then shares of its height. The user drags a horizontal border, or moves it
with the up and down keys.

- Qt shares the spare height of the window.
- Textual shares a height of 24 rows, and the web a height of 32rem. Each pane scrolls
  within its share.

On a narrow screen, the web keeps the borders of the panes of a vertical splitter.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A focused horizontal handle separates the pressure drop chart from the measurements table](../images/guide/vertical-splitter-web.png) | ![The pressure drop chart stands over the measurements table, on Qt](../images/guide/vertical-splitter-qt.png) | ![A line separates the pressure drop chart from the measurements table, in a terminal](../images/guide/vertical-splitter-textual.png) |

## A list of views

A `ListView` shows a view per record, one above the other. For example, it shows an
expander per record, with the details of the record and its Delete button. A subclass
builds the view of a record. Set `items` to the records, for example the model's, to show
them:

```python
import attrs

import composeui as cui


@attrs.frozen
class Pipe:
    name: str
    length: float


@cui.define_view
class PipeExpander(cui.ExpanderView):
    length: cui.LabelView = cui.child(cui.LabelView)


@cui.define_view
class PipeList(cui.ListView[Pipe]):
    def build_item(self, item: Pipe) -> cui.View:
        view = PipeExpander(title=item.name)
        self.update_item(view, item)
        return view

    def item_key(self, item: Pipe) -> str:
        return item.name

    def update_item(self, view: cui.View, item: Pipe) -> bool:
        view.length.text = f"Length: {item.length:g} m"
        return True


@cui.define_view
class PipesMainView(cui.MainView):
    pipes: PipeList = cui.child(PipeList)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.pipes.items = [Pipe("Feed", 12), Pipe("Drain", 8)]
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Feed expander shows its length above the Drain expander](../images/guide/pipe-list-web.png) | ![The Feed expander shows its length above the Drain expander, on Qt](../images/guide/pipe-list-qt.png) | ![The Feed expander shows its length above the Drain expander, in a terminal](../images/guide/pipe-list-textual.png) |

`item_key` tells the records apart. By default, the key is the record itself.

- **A new record** gets a view of its own.
- **A record that is gone** has its view removed.
- **A record that is still there** keeps its view.
- **A changed record** keeps its view if `update_item` shows the change in the view and returns
  True. The view then keeps what the user did to it: an expander stays expanded. Otherwise,
  the record gets a new view.

A view built later is set up like the other views. Its signals pass `main_view` and `model`
to the callbacks that ask for them, and it shows the main view's language.

The records and their views belong to the model. They are not study data: saving, opening,
and New leave them alone.

On the web, a change swaps only the views of the records that it adds or removes, never the
other views, unless it reorders them.

The list stays compact, however many records there are. On Qt, it scrolls within itself and
takes the spare height of the page. Expanders in a list join in one box on the web, and are
a line apart on Textual.

[`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py) lists its pipes this
way, each with a Delete button.
