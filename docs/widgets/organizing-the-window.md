# Organizing the window

These views organize the window: pages, tabs, panes, a list of views, menus, buttons with a
menu, toolbars, a sidebar, and dialogs. To place views in rows, columns, and grids, see
[Laying out views](../user-guide/laying-out-views.md).

## Pages

A `Router` shows one page at a time. It adds a toolbar with an entry per page, or a side list
(see [Pages in a side list](#pages-in-a-side-list)). Each page is
a `PageView` with:

- a `route`: a unique name made of letters, digits, `_`, and `-`;
- a `page_title`: its entry in the toolbar.

| Qt | Textual | Web |
| --- | --- | --- |
| ![The Results page shows two pipes and their radii on Qt](../images/guide/pages-qt.png) | ![The terminal shows the same results table](../images/guide/pages-textual.png) | ![The Results link is selected above the browser table](../images/guide/pages-web.png) |

The view fields of a page are its content, laid out in a column:

```python
import composeui as cui


@cui.define_view
class FormPage(cui.PageView):
    route = "form"
    page_title = "Form"

    pipe_name: cui.InputView = cui.child(cui.InputView, placeholder="Name of the pipe")


@cui.define_view
class ResultsPage(cui.PageView):
    route = "results"
    page_title = "Results"

    summary: cui.TableView = cui.child(
        cui.TableView,
        headers=["Pipe", "Radius"],
        rows=[["Main pipe", "50"], ["Branch pipe", "25"]],
    )


@cui.define_view
class Pages(cui.Router):
    form: FormPage = cui.child(FormPage)  # the first page shows at first
    results: ResultsPage = cui.child(ResultsPage)


@cui.define_view
class AppMainView(cui.MainView):
    pages: Pages = cui.child(Pages)
```

A click on a toolbar entry triggers the page's `action`, which shows the page. Code does the
same with `pages.navigate("results")`, and reacts to it through `pages.route_changed`.

The page shown is navigation, not [study](../user-guide/core-concepts.md#studies) data: saving,
opening, and New leave it alone.

Qt docks the toolbar as a `QToolBar`. Textual shows a row of buttons at the top. The web puts the
toolbar in the page header, with a web address per page. Each page shown goes in the browser's
history: Back and Forward show the page again. A page that code shows outside a request, such as
in a job's `finished` callback, goes in the history too, with the update that shows it. A page
that code shows with `replace` takes the place of the current entry instead (see
[Links between pages](#links-between-pages)). A middle click, or a click with Ctrl, on a toolbar
entry opens its page in a new tab of the browser.

Qt and Textual keep a history of the pages shown too, for Back and Forward:

- **Keys.** On Qt, Back is Alt+Left and Forward is Alt+Right (Cmd+[ and Cmd+] on macOS). On
  Textual, they are Alt+Left and Alt+Right. A terminal can keep Alt with an arrow for itself:
  then the keys do not reach the app.
- **Back** shows the page shown before, with its query. **Forward** shows the page that Back
  left, until another page is shown. Back reaches the last 50 pages.
- **As a navigation.** The page reads its query again, and `route_changed` emits, as on the web.
  A page that a callback of `route_changed` sends elsewhere, such as a run deleted since, stays
  out of the history: the history keeps the page where the user arrived.
- **Not behind a dialog.** The keys do nothing while a dialog is open.

The history is most useful with [links between pages](#links-between-pages), which take the
user from a page to the record that it shows. The history is navigation, not study data:
saving, opening, and New leave it alone.

A page taller than the window scrolls on every backend, and its views keep their height. On
Qt, a page wider than the window also scrolls sideways.

Qt and the web build a page the first time it shows, and the web sends only the shown page. So
an app with many pages starts as fast as one with a few, and on the web each session builds only
the pages that its user opens. A page shows every change that code made to its views before it
was built. Its dialogs open from any page.
[`src/examples/pipeform.py`](../../src/examples/pipeform.py) is an app with three pages: Inputs,
Results, and Help.

### Links between pages

A page can show one record of many, such as one run among the runs. A query says which one:
`navigate("run", {"run": "42"})` shows the page on the route `run`, and the page reads the
query in its router's `current_query`. A new query on the same page is a change too:
`route_changed` emits the route again. The toolbar's entries show their pages without a query.

Each navigation adds an entry to the history, which Back leaves. A choice that only refines what
the page shows, such as a run chosen in a list, can replace the current entry instead:
`navigate("runs", {"run": "42"}, replace=True)`. Then Back leaves the page in one step, and does
not go through each run chosen. Forward still shows the pages that Back left. When the callbacks
of `route_changed` navigate too, one navigation without `replace` that changes the page or its
query is enough to add an entry. On the web, `replace` replaces the browser's address in its
history. Qt and Textual replace the page shown in their own history.

A `LinkView` is a link to a page, with its `text`, its `route`, and its `query`. A click shows
the page, then emits `clicked`. A link without a route only emits `clicked`, as a button does.

```python
import composeui as cui


@cui.define_view
class RunsPage(cui.PageView):
    route = "runs"
    page_title = "Runs"

    latest: cui.LinkView = cui.child(cui.LinkView, text="Run 42", route="run", query={"run": "42"})


@cui.define_view
class RunPage(cui.PageView):
    route = "run"
    page_title = "Run"

    shown: cui.LabelView = cui.child(cui.LabelView)


@cui.define_view
class Pages(cui.Router):
    runs: RunsPage = cui.child(RunsPage)
    run: RunPage = cui.child(RunPage)


@cui.define_view
class AppMainView(cui.MainView):
    pages: Pages = cui.child(Pages)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.pages.route_changed.connect(self.show_run)

    def show_run(self) -> None:
        run = self.pages.current_query.get("run", "")
        self.pages.run.shown.text = f"Run {run}"
```

A route of a link must be a route that a page can have. A query holds text only, and never the
key `tab`, which the web's addresses take. The query is navigation, as the page shown is: saving,
opening, and New leave it alone. A table's cell can be a link too (see
[Widgets in cells](tables.md#widgets-in-cells)), with a query of values that the table doesn't
show (see [A link's query from the record](tables.md#a-links-query-from-the-record)).

On the web, a link has its page's address, such as `/run?run=42`. A click shows the page in the tab,
and puts the address in the browser's history. A middle click, or a click with Ctrl, opens the
address in a new tab. The address shows the page with its query in the new tab. Give each tab a
session of its own with `WebSettings(session_per_tab=True)` (see
[A session per tab](../user-guide/running-the-app.md#a-session-per-tab)): without it, the new tab
shares the first tab's session, and the first tab no longer shows what its session shows. Qt shows a
`QLabel` with a link, and Textual underlined text: a click, or Enter, shows the page in the window.

Any site can link to an address of the app, with any query. Check each value of the query that
the page reads, such as a run that does not exist, and only show what it names. Never delete
data or start work because of a query.

A `BreadcrumbView` shows where the page is, such as "Runs › Run 42 › resu.med". Its `crumbs`
are `Crumb` items, each with its `text`, and the `route` and `query` of its page, as a link's.
Each crumb but the last is a link: a click shows its page, then `crumb_clicked` emits the
crumb's index. The last crumb is the page shown, and is never a link.

```python
import composeui as cui

trail.crumbs = (cui.Crumb("Runs", route="runs"), cui.Crumb("Run 42"))  # `trail` is a BreadcrumbView
```

Qt shows the crumbs in a `QLabel`, Textual in a row, and the web in a `<nav>` that a screen reader
names with `label` ("Breadcrumb" by default).

### Page width

On the web, the page shown sets how wide the content grows. A subclass sets its `width`, a
`PageWidth`:

- **`NARROW`,** the default, keeps a column of fields easy to read (at most 48rem).
- **`WIDE`** gives room for views side by side, such as tables (at most 72rem).
- **`FULL`** takes the whole window.

| Narrow page | Wide page | Full-width page |
| --- | --- | --- |
| ![A narrow page leaves space on both sides of its views](../images/guide/narrow-page-web.png) | ![A wide page gives its views more room](../images/guide/wide-page-web.png) | ![A full-width page extends its views to the sides of the window](../images/guide/full-page-web.png) |

```python
import composeui as cui


@cui.define_view
class ResultsPage(cui.PageView):
    route = "results"
    width = cui.PageWidth.WIDE
```

An app without pages sets `width` on its `MainView` subclass:

```python
import composeui as cui


@cui.define_view
class WideMainView(cui.MainView):
    width = cui.PageWidth.WIDE
```

The `width` of the main view is the default of its pages, `NARROW` unless it sets one. A
page shown with `WIDE` or `FULL` replaces this default, and a `NARROW` page keeps it. The
[Uber pickups example](../../src/examples/uberpickups.py) has a wide main view without pages.

On Qt and Textual, the window sets the width, and `width` changes nothing.

### Sections without a page card

On the web, the content of each page is in a card: on the page's surface, a margin around the
content. A page whose sections are cards of their own, such as a home page, sets `has_card = False`.
Its content then goes to the edges of the page's column, and each section with `Frame(card=True)` is
a card (see [Frame a layout](../user-guide/laying-out-views.md#frame-a-layout)):

```python
import composeui as cui


@cui.define_view
class NewStudyView(cui.VerticalView):
    pass


@cui.define_view
class StudiesView(cui.VerticalView):
    pass


@cui.define_view
class HomePage(cui.PageView):
    route = "home"
    has_card = False

    new_study: NewStudyView = cui.child(NewStudyView, frame=cui.Frame(title="New study", card=True))
    studies: StudiesView = cui.child(StudiesView, frame=cui.Frame(title="My studies", card=True))
```

The card comes back when the user goes to a page that has one. An app without pages sets
`has_card = False` on its `MainView` subclass. Then no page shows a card, whatever its own
`has_card` is.

On Qt and Textual, a page has no card, and `has_card` changes nothing.

### A badge on a page's entry

A page's `badge` shows after its title, in its entry, for example the number of runs left to
review in a page `anomalies`:

```python
main_view.pages.anomalies.badge = "3"  # an empty text shows no badge
```

The page's entry is its `action`, a `PageAction`: the `ActionView` that also holds its
`badge` and its `section` (see [Pages in a side list](#pages-in-a-side-list)). The badge
shows on the page's entry also before the page is shown for the first time. The app sets it,
and it is never translated. It shows what the app counts now, not study data: saving, opening,
and New leave it alone. A session keeps it (see
[What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).

Qt shows it in a gray rounded label after the entry's button, as on a tab. Textual shows it in
reverse colors, and the web in a small rounded badge.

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

| Qt | Textual | Web |
| --- | --- | --- |
| ![The Details tab shows Length: 12 m beside the History tab](../images/guide/tabs-qt.png) | ![The terminal Details tab shows Length: 12 m](../images/guide/tabs-textual.png) | ![The browser Details tab shows Length: 12 m](../images/guide/tabs-web.png) |

The view starts on the first tab. Code shows another tab with `current_index`, counted from
0. `current_tab` is the tab shown. `current_changed` reports the user's picks.

- **Not study data.** The tab shown is navigation, as for pages. The
  [session](../user-guide/saving-and-loading-state.md#what-a-session-keeps) keeps it.
- **Hidden and disabled tabs.** A hidden tab page hides its tab. The user cannot pick a disabled
  tab page.
- **Not [pages](#pages).** Tabs live inside a page or a form, and have no address of their own.
  In a form, the form checks the rows of every tab, also of the tabs not shown (see
  [Form dialogs](#form-dialogs)).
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
[`src/examples/pipechart.py`](../../src/examples/pipechart.py) shows its chart on one tab, and
the measurements plotted on it, as a table, on another tab.

## Resizable panes

A `SplitterView` lays out its view fields side by side, as panes. The user drags the border
between two panes to resize them, for example a study tree beside its result. Each pane
starts with its share of the width. The `STRETCH` metadata of its field sets the share, as in
a `HorizontalView`:

```python
import attrs

import composeui as cui


@cui.define_view
class StudySplitter(cui.SplitterView):
    study: cui.TreeView = cui.child(
        cui.TreeView,
        nodes=[cui.TreeNode("Study 1", [cui.TreeNode("Monte Carlo"), cui.TreeNode("Sobol")])],
        expanded=[("Study 1",)],
    )
    result: cui.TableView = attrs.field(
        default=cui.child(cui.TableView, headers=["Input", "Index"], rows=[["Radius", "0.82"]]),
        metadata={cui.STRETCH: 3},
    )


@cui.define_view
class StudyMainView(cui.MainView):
    panes: StudySplitter = cui.child(StudySplitter)
```

| Qt | Desktop web | Narrow web |
| --- | --- | --- |
| ![Room and detail panes sit beside each other](../images/widgets/SplitterView-qt.png) | ![A divider separates the panes at desktop width](../images/widgets/SplitterView-web.png) | ![A narrow page stacks the same panes](../images/guide/narrow-splitter-web.png) |

`sizes` holds the shares of the panes (here `[1, 3]`). To share the width differently, code
sets `sizes`.

The user drags a border, or moves it with the arrow keys once the border has the focus.
After that, `sizes` holds the panes shown, in percent of their width. `resized` reports
them once the user drops the border. It never reports them when code sets `sizes`.

- A pane never shrinks to nothing. A hidden pane leaves its width to the other panes.
- The width of the panes is layout, not study data: a study never saves, loads, or resets it.
  The [session](../user-guide/saving-and-loading-state.md#what-a-session-keeps) keeps it.

Qt shows a `QSplitter`. Textual shows a row of panes with a `│` border between two panes.
The web shows an ARIA window splitter. Side by side, each pane is at least 12rem wide, so
that its text stays readable: the border stops there. When a splitter is narrower than 42rem,
the web stacks its panes without borders. It stacks the views of a row in the same way.
[`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py) shows its tree of pipes
by material in a splitter, beside the expanders of the pipes.

### Panes one above the other

A subclass that sets `orientation` to `Orientation.VERTICAL` lays out its panes one above
the other instead. The panes then share its height, for example a chart above its table:

```python
import attrs

import composeui as cui


@cui.define_view
class ResultSplitter(cui.SplitterView):
    orientation = cui.Orientation.VERTICAL

    chart: cui.ChartView = attrs.field(
        default=cui.child(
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
        metadata={cui.STRETCH: 2},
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

![A focused horizontal handle separates the pressure drop chart from the measurements table](../images/guide/vertical-splitter-web.png)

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

![The Feed expander shows its length above the Drain expander](../images/guide/pipe-list-web.png)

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

## Menus

A `Menu` groups actions under a title in the window's menu bar, for example the commands
that act on a pipe. Its `ActionView` and `SeparatorAction` fields are its entries, in order.
Make the menu a field of the main view:

```python
import composeui as cui


@cui.define_view
class PipeMenu(cui.Menu):
    reset_dimensions: cui.ActionView = cui.child(cui.ActionView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Pipe"
        self.reset_dimensions.text = "Reset Dimensions"
        self.reset_dimensions.shortcut = "Ctrl+r"


@cui.define_view
class AppMainView(cui.MainView):
    pipe_menu: PipeMenu = cui.child(PipeMenu)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.pipe_menu.reset_dimensions.triggered.connect(self.reset_state)
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![The Pipe menu has a Reset Dimensions action](../images/guide/pipe-menu-qt.png) | ![The terminal shows the Reset Dimensions shortcut](../images/guide/pipe-menu-textual.png) | ![The open Pipe menu shows Reset Dimensions](../images/guide/pipe-menu-web.png) |

- `triggered` emits when the user picks the entry, or presses its `shortcut`.
- The shortcut of a hidden or disabled entry does nothing. Two entries can share a shortcut
  when only one of them is shown and enabled at a time, such as Run and Stop: it runs that one.
- A checkable entry (`is_checkable`) changes `is_checked` before `triggered` emits, so the
  callbacks see the new state.

Qt shows the menu in the menu bar of the window, as a `QMenu`. The web shows it as a
drop-down list in the page header. Browsers keep the Ctrl shortcuts, so a shortcut of Ctrl
and a letter or a digit becomes Alt+Shift: Ctrl+r becomes Alt+Shift+R. The web has no
equivalent for other shortcuts, such as Ctrl+Shift+s. Textual has no menu bar: an
entry with a `shortcut` is a key binding, which the footer lists. On Textual, the user
cannot reach an entry without a shortcut.

The File menu is built in (see
[The File menu and picking a file](../user-guide/main-view.md#the-file-menu-and-picking-a-file)),
and a [`LanguageMenu`](../user-guide/translation.md) lets the user switch languages, and a
[`ThemeMenu`](../user-guide/running-the-app.md#let-the-user-pick-light-or-dark) between light and
dark. In [`src/examples/pipeform.py`](../../src/examples/pipeform.py), the Pipe menu resets the
dimensions.

### A button with a menu

A `MenuButtonView` is a button of a page that opens a list of actions, for example a More
button that keeps the actions a page seldom needs out of the way. Its `ActionView` and
`SeparatorAction` fields are its entries, in order, as in a menu. Put it in a page or a row,
as a `ButtonView`:

```python
import composeui as cui


@cui.define_view
class MoreButton(cui.MenuButtonView):
    reload: cui.ActionView = cui.child(cui.ActionView)
    separator: cui.SeparatorAction = cui.child(cui.SeparatorAction)
    profiles: cui.ActionView = cui.child(cui.ActionView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.text = "More"
        self.reload.text = "Reload original study"
        self.profiles.text = "Save or load profiles"


@cui.define_view
class StudyActions(cui.HorizontalView):
    export: cui.ButtonView = cui.child(cui.ButtonView)
    more: MoreButton = cui.child(MoreButton)
```

![More opens Reload original study and Save or load profiles](../images/guide/menu-button-web.png)

- An entry's `triggered` emits when the user picks it, or presses its `shortcut`, as in a
  menu.
- `variant` sets how much the button stands out, as for a `ButtonView`. It is
  `ButtonVariant.SECONDARY` by default.
- While the button is disabled or hidden, its entries are disabled too, their shortcuts
  included.

Qt shows a `QPushButton` with an arrow, which opens a `QMenu`. The web shows a button with a
chevron, which opens a drop-down list, and Escape closes it. Textual shows a button with a ▾
sign, which opens a list of the entries under it. On Textual, the user picks an entry with a
click, or with the arrow keys and Enter. Escape or a click outside closes the list. Unlike a
menu's, every entry is within the user's reach on Textual, with or without a shortcut.

## Toolbars

A `ToolBar` is a row of the actions that the user runs most, docked at the top of the window.
Its `ActionView` and `SeparatorAction` fields are its entries, in order. Make the toolbar a
field of the main view:

```python
import composeui as cui


@cui.define_view
class RunToolBar(cui.ToolBar):
    run: cui.ActionView = cui.child(cui.ActionView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Run"  # names it, e.g. for a screen reader
        self.run.text = "Run"
        self.run.shortcut = "Ctrl+r"


@cui.define_view
class AppMainView(cui.MainView):
    toolbar: RunToolBar = cui.child(RunToolBar)
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![The Qt toolbar has a Run action](../images/guide/toolbar-qt.png) | ![The terminal toolbar shows Run](../images/guide/toolbar-textual.png) | ![The browser header has a Run button](../images/guide/toolbar-web.png) |

- A click on an entry triggers its action.
- A checkable entry shows as pressed while it is checked.
- When code disables the toolbar, its entries are disabled too.

Qt docks the toolbar as a `QToolBar`. Textual shows a row of buttons at the top, above the
buttons of a router. The web puts its buttons in the page header, before the menus.

The `icon` of an action is the path of an image file. Qt and the web show it, and a
terminal shows the text. On the web, an SVG icon takes the color of the text (see
[How the web differs from a window](../user-guide/running-the-app.md#how-the-web-differs-from-a-window)). The
app's code sets an icon, so an icon is not study data: it is never saved, loaded, or reset.

## Ribbon

A `Ribbon` shows the window's commands as tabs, each a row of titled groups of large buttons,
for an app with many commands, such as a simulation app's Project and Compute tabs. Its
`RibbonTab` fields are its tabs, in order. A tab's `RibbonGroup` fields are its groups, and a
group's `ActionView` fields are its buttons. Make the ribbon a field of the main view:

```python
import composeui as cui


@cui.define_view
class StudyGroup(cui.RibbonGroup):
    new_study: cui.ActionView = cui.child(cui.ActionView)
    check: cui.ActionView = cui.child(cui.ActionView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Study"
        self.new_study.text = "New"
        self.new_study.icon = "icons/new.svg"
        self.check.text = "Check"
        self.check.icon = "icons/check.svg"


@cui.define_view
class GeometryGroup(cui.RibbonGroup):
    mesh: cui.ActionView = cui.child(cui.ActionView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Geometry"
        self.mesh.text = "Mesh"
        self.mesh.icon = "icons/mesh.svg"


@cui.define_view
class ProjectTab(cui.RibbonTab):
    study: StudyGroup = cui.child(StudyGroup)
    geometry: GeometryGroup = cui.child(GeometryGroup)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Project"


@cui.define_view
class RunGroup(cui.RibbonGroup):
    run: cui.ActionView = cui.child(cui.ActionView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Run"
        self.run.text = "Run"
        self.run.icon = "icons/run.svg"
        self.run.shortcut = "Ctrl+r"


@cui.define_view
class ComputeTab(cui.RibbonTab):
    run: RunGroup = cui.child(RunGroup)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Compute"


@cui.define_view
class AppRibbon(cui.Ribbon):
    project: ProjectTab = cui.child(ProjectTab)
    compute: ComputeTab = cui.child(ComputeTab)


@cui.define_view
class AppMainView(cui.MainView):
    ribbon: AppRibbon = cui.child(AppRibbon)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.ribbon.compute.run.run.triggered.connect(self.start_run)

    def start_run(self) -> None:
        print("Running")
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![The Project tab shows the Study and Geometry groups of large buttons](../images/guide/ribbon-qt.png) | ![The open Project list shows New, Check, a line, and Mesh](../images/guide/ribbon-textual.png) | ![The open Project menu shows the Study and Geometry headings](../images/guide/ribbon-web.png) |

- `triggered` emits when the user picks an action, or presses its `shortcut`.
- A shortcut works whatever tab shows.
- When code hides or disables a group, a tab, or the ribbon, its actions and their shortcuts
  stop until it is shown and enabled again.
- While a checkable action is checked, its button looks pressed on Qt. The web and Textual show
  a "✓" before its text.

Each backend shows the ribbon in its own way:

- **Qt** docks a `QTabWidget` at the top of the window, on a row of its own. Each group is a
  row of `QToolButton`s, the text under the icon, with the group's title under them and a
  line after the group.
- **The web** shows each tab as a menu of the page header, with the toolbars, in the order of
  the main view's fields. The menu lists each group under its title, with a line between two
  groups.
- **Textual** shows a row of buttons at the top, one per tab, such as "Project ▾". A button
  lists its tab's actions, with a line between two groups, without the groups' titles. F10 opens
  the list of the first tab. In a list, Left opens the list of the tab before it, Right the list
  of the tab after it, and Escape or F10 closes it. These keys skip a tab that is hidden,
  disabled, or without an action to list. Some terminals keep F10 for their own menu, such as
  GNOME Terminal: turn that off in the terminal's preferences.

The `icon` of an action is the path of an image file, as in a toolbar (see
[Toolbars](#toolbars)). Qt shows it at 32 by 32 pixels above the text, the web beside the text,
and a terminal shows the text only.

## Sidebar

A `SidebarView` is a column of views beside the pages. It shows on every page, for example
a form that creates a record. Its view fields are its content, under its `title`. Make it a
field of the main view, not of its router:

```python
import composeui as cui


@cui.define_view
class NewRecordForm(cui.FormView):
    name: cui.FormInputView = cui.child(cui.FormInputView, label="Name")


@cui.define_view
class NewRecordSidebar(cui.SidebarView):
    form: NewRecordForm = cui.child(NewRecordForm)
    create: cui.ButtonView = cui.child(cui.ButtonView, text="Create")


@cui.define_view
class RecordsPage(cui.PageView):
    route = "records"
    page_title = "Records"

    records: cui.TableView = cui.child(cui.TableView, headers=["Name"], rows=[["Main pipe"]])


@cui.define_view
class Pages(cui.Router):
    records: RecordsPage = cui.child(RecordsPage)


@cui.define_view
class AppMainView(cui.MainView):
    sidebar: NewRecordSidebar = cui.child(NewRecordSidebar, title="New record")
    pages: Pages = cui.child(Pages)
```

| Qt | Textual | Desktop web |
| --- | --- | --- |
| ![The New record sidebar is docked to the window](../images/guide/sidebar-qt.png) | ![New record and Create appear in the terminal sidebar](../images/guide/sidebar-textual.png) | ![New record and Create appear beside the page](../images/guide/sidebar-web.png) |

Qt docks the sidebar on the left of the window, where the user cannot close or move it.
Textual shows it on the left of the content, and the web as a column on the left of the
pages.

The user retracts the sidebar and expands it again with a button that `toggle_text` names:

- On Qt and Textual, the button is an arrow in the header of the sidebar. A retracted
  sidebar leaves a narrow strip.
- On the web, the button is in the page header.

Code does the same with `is_expanded`, and reacts to the user's toggles through `toggled`.
Whether the sidebar is retracted is layout, not study data. The
[session](../user-guide/saving-and-loading-state.md#what-a-session-keeps) keeps it.

On a phone, the web shows the sidebar as a drawer over the page. The button in the header
opens it. A tap beside it, or Escape, closes it.

![The New record drawer opens over the narrow page](../images/guide/mobile-sidebar-web.png)

In [`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py), the form of the
sidebar adds pipes to the catalog beside it.

### Pages in a side list

A router with many pages lists them in a column, grouped in sections, rather than in a
toolbar. Set its `navigation` to `PageNavigation.SIDE_LIST`, and give each page a
`page_section`. The list goes at the top of the main view's sidebar, above its content:

```python
import composeui as cui


@cui.define_view
class InputsPage(cui.PageView):
    route = "inputs"
    page_title = "Inputs"
    page_section = "Study"


@cui.define_view
class ResultsPage(cui.PageView):
    route = "results"
    page_title = "Results"
    page_section = "Analysis"

    summary: cui.TableView = cui.child(cui.TableView, headers=["Pipe", "Radius"])


@cui.define_view
class ChartsPage(cui.PageView):
    route = "charts"
    page_title = "Charts"
    page_section = "Analysis"


@cui.define_view
class Pages(cui.Router):
    navigation = cui.PageNavigation.SIDE_LIST

    inputs: InputsPage = cui.child(InputsPage)
    results: ResultsPage = cui.child(ResultsPage)
    charts: ChartsPage = cui.child(ChartsPage)


@cui.define_view
class AppMainView(cui.MainView):
    sidebar: cui.SidebarView = cui.child(cui.SidebarView)  # the list needs one
    pages: Pages = cui.child(Pages)
```

| Qt | Textual | Desktop web |
| --- | --- | --- |
| ![Inputs under Study, then Results and Charts under Analysis, in the docked sidebar](../images/guide/side-list-qt.png) | ![The same sections and pages in the terminal sidebar](../images/guide/side-list-textual.png) | ![The pages listed under their sections beside the Results page](../images/guide/side-list-web.png) |

- **Sections.** The pages that follow one another with the same section go under one heading.
  A page without a section has no heading. Code changes a page's section with `section`, and
  `page_section` translates as `page_title` does.
- **Hidden entries.** A section whose pages' entries are all hidden (`page.action.is_visible`)
  hides its heading too.
- **A sidebar is needed.** A main view whose router has `SIDE_LIST` without a `SidebarView`
  raises `ValueError`. The list shows and retracts with the sidebar: on a phone, it is in the
  drawer, which closes once the user picks a page.
- **The rest is as in a toolbar.** A click on an entry shows its page, the entry of the page
  shown is marked, and a page's [badge](#a-badge-on-a-pages-entry) shows after its title. On
  the web, the header has no row of pages, and each page keeps its address.

Qt shows a column of buttons at the top of the docked sidebar. Textual shows a column of
buttons at the top of its sidebar. The web shows a menu at the top of the sidebar's column.
In [`src/examples/kelmarsh_study.py`](../../src/examples/kelmarsh_study.py), the pages are
listed above the filters, and the Anomalies page shows the number of anomalies left to review.

## Dialogs

A `DialogView` is a modal message, or a confirmation with an accept button and a reject
button (`kind=DialogKind.CONFIRM`). It starts closed, and `open()` shows it.

| Qt | Textual | Web |
| --- | --- | --- |
| ![A confirmation asks to clear the form](../images/guide/dialog-qt.png) | ![A terminal modal asks to clear the form](../images/guide/dialog-textual.png) | ![The browser highlights the destructive Clear action](../images/guide/dialog-web.png) |

Nothing waits for the answer, because a web request cannot wait. Connect to `accepted` and
`rejected` instead. They emit once the dialog is closed.

```python
import composeui as cui


@cui.define_view
class ClearDialog(cui.DialogView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.kind = cui.DialogKind.CONFIRM
        self.title = "Clear the form"
        self.text = "Every field will be emptied."
        self.accept_text = "Clear"  # "OK" otherwise; the other button is `reject_text`
        self.is_destructive = True  # Enter rejects it


@cui.define_view
class AppMainView(cui.MainView):
    confirm_clear: ClearDialog = cui.child(ClearDialog)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.confirm_clear.accepted.connect(self.reset_state)
        # ... and something calls `self.confirm_clear.open()`, e.g. an action
```

Escape, or closing the window of the dialog, rejects a confirmation. It accepts a message,
which has only one answer.

When the answer must know what the dialog asked, call `ask(on_accept, on_reject=None)`
instead of `open()`, for example
`self.confirm_delete.ask(functools.partial(delete_folder, folder))`. The dialog opens. Once
the user answers, it calls `on_accept()` or `on_reject()`, before `accepted` or `rejected`
emits. It calls only one of them, and only once. A new `ask` before the answer replaces
both functions. `forget()` closes the dialog without calling either, for example when the
study closes. A [button of the dialog's own](#buttons-and-checks-of-a-dialog) that closes it
also calls neither.

A confirmation that loses something once accepted, such as deleting files, sets
`is_destructive`. The focus then goes to the reject button, so Enter rejects the dialog.
The accept button shows as dangerous: red on Qt, Textual and the web. A message and a form
dialog ignore `is_destructive`. The main view's own questions before they replace a file,
discard unsaved changes or stop a calculation are destructive.

A dialog is not study data: saving, opening, and New leave it alone.

A dialog can be a field of any view: the main view, a page, a tab, a row, a column, a grid,
a splitter, an expander, a form, or a list's record. It opens over the window and takes no
room in its holder: no share of a row, no pane of a splitter, and no cell of a grid.

Qt shows a `QMessageBox`, Textual a modal screen, and the web a modal `<dialog>`, wherever
the view is in the tree. On macOS, a message box has no title: Qt shows the `title` as its
bold text, and the `text` under it. In [`src/examples/pipeform.py`](../../src/examples/pipeform.py),
Reset Dimensions in the Pipe menu asks for a confirmation first.

### Form dialogs

A form dialog holds a form with OK and Cancel, for example to edit a record from its
Edit button. Its `text` shows above the form. A `FormDialogView` holds an empty `FormView`
by default. For a form of your own, subclass `TypedFormDialogView[PipeForm]`:

```python
import composeui as cui


@cui.define_view
class PipeForm(cui.FormView):
    name: cui.FormInputView = cui.child(cui.FormInputView, label="Name")


@cui.define_view
class EditPipeDialog(cui.TypedFormDialogView[PipeForm]):
    form: PipeForm = cui.child(PipeForm)


dialog = EditPipeDialog()
dialog.form.name.text = "Main pipe"
```

![The Name field contains Main pipe](../images/guide/form-dialog-web.png)

- **The form's type.** A `TypedFormDialogView` needs `form=...`, unless its subclass gives
  a default, as above. A type checker then refuses a form of another type, in the
  constructor or in an assignment. A subclass of `FormDialogView` with its own `form`
  works too, but a type checker reads its `form` as a `FormView`.
- **The same dialog.** Both classes have the same renderers and the same behavior.
- **OK follows the checks.** The user cannot press OK while a check of the form fails.
  `is_accept_enabled` follows the checks as they run.
- **OK runs every check.** Accepting runs every check first, even a check that the user
  has not triggered yet. The dialog stays open while a check fails. `FormView.check` runs
  all the checks, and `is_valid` tells whether they pass.
- **Every row counts.** The form checks the rows inside its other views too, such as
  [tabs](#tabs), a column, or an expander. When OK refuses and no failing field shows, the
  dialog shows the tab of the first failing field, or expands its section. A hidden view
  stays hidden.
- **The answer** comes through `accepted` or `rejected`.
- **The form can hold other views.** A table or a button in the form shows in the dialog.
  A click on such a button leaves the dialog open, for example to show the files of
  another folder in the table.
- **The form keeps its values.** The app reads them once the user accepts, or fills them
  before `open()`.
- **Opening checks the errors again.** A value set by code runs no check. So `open()` runs
  again each check that shows an error, and the error goes if the new value is good. The
  other checks do not run: an empty form opens without errors. To check every value at the
  opening, call `form.check()` before `open()`.

In [`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py), the Edit button of
each pipe changes the pipe in a form dialog.

### Content dialogs

A content dialog holds any view with OK and Cancel, for example a table to pick a file
from. Use it when the dialog shows something other than a form. Subclass
`ContentDialogView[YourView]`, and give it its `content`. `OkCancelDialogView` is the base of
`ContentDialogView` and `TypedFormDialogView`:

```python
import composeui as cui


@cui.define_view
class FolderView(cui.VerticalView):
    up: cui.ButtonView = cui.child(cui.ButtonView, text="Parent folder")
    entries: cui.TableView = cui.child(cui.TableView, headers=["Name"])


@cui.define_view
class OpenStudyDialog(cui.ContentDialogView[FolderView]):
    content: FolderView = cui.child(FolderView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Open a study"
        self.is_accept_enabled = False  # until the user selects a row
        self.content.entries.selection_changed.connect(self._follow_selection)

    def _follow_selection(self, rows: list[int]) -> None:
        self.is_accept_enabled = len(rows) == 1

    def accept(self) -> None:
        # `selects_a_folder` and `show_selected_folder` are the app's own methods
        if self.is_accept_enabled and self.selects_a_folder():
            self.show_selected_folder()  # the dialog stays open
            return
        super().accept()  # closes the dialog, then `accepted` emits
```

![Open a study shows Parent folder and a list of entries](../images/guide/content-dialog-web.png)

- **The content.** Any view: a `VerticalView` of a table and buttons, tabs, or a chart.
  The dialog's `text` shows above it. A `ContentDialogView` needs `content=...`, unless its
  subclass gives a default, as above. A type checker then reads `content` as a `FolderView`.
- **OK follows the app.** The app sets `is_accept_enabled`. While it is `False`, the user
  cannot press OK, and `accept()` does nothing.
- **The buttons of the content** act without closing the dialog, for example to show the
  parent folder in the table.
- **OK can keep the dialog open.** A subclass overrides `accept()`, and calls
  `super().accept()` only to close the dialog. Above, OK on a folder shows that folder.
- **The answer** comes through `accepted` or `rejected`. Escape, Cancel, or closing the
  window of the dialog rejects it.
- **A view to read only.** When the user has nothing to answer, for example a read-only text
  editor, set `kind=DialogKind.MESSAGE`. The dialog then shows OK alone, and Escape or
  closing its window accepts it. Give OK a name such as `accept_text="Close"`. While OK is
  disabled, Escape leaves the dialog open. A form dialog is always a confirmation: it
  refuses `DialogKind.MESSAGE`.
- **The content is not study data.** As for any dialog, saving, opening, and New leave it
  alone, the rows of a table too.

Each backend shows a content dialog as it shows a form dialog: Qt a `QDialog`, Textual a
modal screen, and the web a modal `<dialog>`, with the view above the OK and Cancel buttons.

### Buttons and checks of a dialog

A form or content dialog can have buttons of its own between Cancel and OK, for example
Apply, which saves the changes and leaves the dialog open. It can also check any view it
shows, not only a form. Declare each button as a `DialogButtonView` field of the dialog, and
add each check with `add_check`:

```python
from typing import Optional

import composeui as cui


@cui.define_view
class SettingsPanel(cui.VerticalView):
    folder: cui.InputView = cui.child(cui.InputView, text="results")


@cui.define_view
class SettingsDialog(cui.ContentDialogView[SettingsPanel]):
    content: SettingsPanel = cui.child(SettingsPanel)
    apply: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Apply")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.accept_text = "Save"
        self.add_check(self._has_folder, self.content.folder.text_changed)

    def _has_folder(self) -> Optional[str]:
        return None if self.content.folder.text else "Choose an output folder."


dialog = SettingsDialog()
dialog.apply.clicked.connect(lambda: print("Applied"))  # the app's own work
dialog.accepted.connect(lambda: print("Saved"))
```

![The settings dialog shows the results folder and offers Apply and Save](../images/guide/dialog-buttons-web.png)

- **The buttons.** Each `DialogButtonView` field shows between Cancel and OK, in the order
  of the fields (`buttons`). A click emits its `clicked`, and the dialog stays open.
- **A button that closes.** With `closes=True`, `clicked` emits, then the dialog closes.
  Neither `accepted` nor `rejected` emits, for example for "Close without saving".
- **A button that checks.** By default (`checks=True`), a click runs every check first, as
  OK does. While a check fails, the button does nothing, and the user cannot press it
  (`is_blocked`). With `checks=False`, it acts whatever the checks say.
- **The checks.** A check returns the message to show, or `None` when it passes. It runs
  again whenever one of the signals given to `add_check` emits, and `validate` runs the
  checks now. A value set by code emits no signal, but OK and the checking buttons run the
  checks anyway. If a check failed, the next `open()` runs the checks again too.
- **The message stays in the dialog.** While a check fails, its message shows above the
  buttons (`log_view`), and the user cannot press OK. The message goes once the value is
  fixed: the dialog does not close and open again.
- **With a form.** In a form dialog, the dialog's checks come in addition to the form's. Use
  them for what the form cannot know, for example a name that another record already has.
  The form shows its own messages.

The model can still refuse what the checks let through, for example a value that only the
database checks. Do the work in the dialog's `refusing`, rather than in the view's, and
connect it to `accepting` for OK. With the `dialog` of the example above:

```python
# `save_settings` is the app's own work: it raises `RefusedError` (`composeui.core.model`) to
# refuse it
def save(dialog: SettingsDialog) -> None:
    with dialog.refusing("Can't save the settings: {error}."):
        save_settings(dialog.content.folder.text)


dialog.accepting.connect(lambda: save(dialog))
dialog.apply.clicked.connect(lambda: save(dialog))
```

- **`accepting`** emits when the user presses OK and every check passes, while the dialog
  is still open. Then the dialog closes, and `accepted` emits.
- **A refusal keeps the dialog open.** In `accepting`, or in the `clicked` of one of the
  dialog's buttons, a `RefusedError` in `refusing` shows its message above the buttons, as a
  failing check's. The dialog stays open, with the user's values. The next click, or the next
  opening, takes the message away.
- **Say a success in the dialog while it is open.** The status bar is out of sight behind
  the open dialog. After Apply, call `dialog.show_message("Saved")`: the message shows above
  the buttons as information, not as an error, and does not stop OK. It goes on the next
  click, the next run of a check, or the next opening. After OK, show "Saved" in the status
  bar from `accepted`, once the dialog is closed.

Qt shows the buttons in the dialog's `QDialogButtonBox`, Textual and the web in the row of
the dialog's buttons. In [`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py),
Apply in the Edit dialog saves the pipe, says so in the dialog, and leaves the dialog open.
The dialog also checks that no other pipe has the name, and shows why the database refuses a
pipe, for example a wall thicker than the radius.

### Replacing a file

The save path input's "…" button asks before the user picks a file that exists. A path
typed in the field never goes through the picker. When the user saves, write the file with
the main view's `write_file`, which asks first:

```python
import functools
from pathlib import Path

import composeui as cui


def write_report(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


@cui.define_view
class ReportMainView(cui.MainView):
    report: cui.SavePathInputView = cui.child(cui.SavePathInputView, extensions={"Text": (".txt",)})
    save: cui.ButtonView = cui.child(cui.ButtonView, text="Save")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.save.clicked.connect(self.save_report)

    def save_report(self) -> None:
        text = "..."  # what the user sees now, e.g. built from the views
        self.write_file(self.report, functools.partial(write_report, text=text))
```

![The confirmation highlights Replace and focuses Cancel](../images/guide/replace-file-web.png)

- **`write_file(field, write)`** calls `write(path)` at once when no file is at the field's
  path. Otherwise it asks "report.txt already exists. Replace it?", and calls `write` only on
  Replace. Cancel, or Escape, writes nothing: the file stays as it is. While the field is
  empty, nothing happens.
- **One question per file.** When the user already agreed in the field's picker to replace
  the file, `write_file` writes at once. The agreement is lost once the field holds another
  path, for example typed since. `is_replace_agreed` tells whether the user agreed.
- **The app writes the file.** `write_file` only decides when. The app chooses how, for
  example through a temporary file that then replaces the old one.
- **The data written is the data the user saw.** Give `write` the data as it is when the
  user saves, as `functools.partial` does above. The answer comes later, and the views may
  have changed by then.
- **The texts** are the field's: `browse_text` as the title, `replace_question_text`, and
  `replace_text`. A path rather than a field, `write_file(path, write)`, asks with the
  main view's texts, in its language.

Each backend shows the question as any confirmation: Qt a `QMessageBox`, Textual a modal
screen, and the web a modal `<dialog>`. In
[`src/examples/studyinputs.py`](../../src/examples/studyinputs.py), "Save summary" writes the
table's rows to the file of the field beside it.
