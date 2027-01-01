# Organizing the window

These views organize the window into pages, with a sidebar beside them. The other views that
organize the window have their own pages: [tabs, panes, and a list of views](tabs-and-panes.md),
[menus and toolbars](menus-and-toolbars.md), and [dialogs](dialogs.md). To place views in rows,
columns, and grids, see [Laying out views](../user-guide/laying-out-views.md).

## Pages

A `Router` shows one page at a time. It adds a toolbar with an entry per page, or a side list
(see [Pages in a side list](#pages-in-a-side-list)). A page can hold pages too (see
[Pages inside a page](#pages-inside-a-page)). Each page is a `PageView` with:

- a `route`: a name, unique in its router, made of letters, digits, `_`, and `-`;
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
[`src/examples/earthquakes/application.py`](../../src/examples/earthquakes/application.py) is an
app with three pages: Overview, Sequences, and Report.

### Links between pages

A page can show one record of many, such as one run among the runs. A query says which one:
`navigate("run", {"run": "42"})` shows the page on the route `run`, and the page reads the
query in its router's `current_query`. A new query on the same page is a change too:
`route_changed` emits the route again. The main toolbar's entries show their pages without a
query. A key that the page names in `address_views` sets its view instead (see
[Links that keep the state](#links-that-keep-the-state)).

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
[Widgets in cells](table-cells.md#widgets-in-cells)), with a query of values that the table doesn't
show (see [A link's query from the record](table-cells.md#a-links-query-from-the-record)).

On the web, a link has its page's address, such as `/run?run=42`. A click shows the page in the tab,
and puts the address in the browser's history. A middle click, or a click with Ctrl, opens the
address in a new tab. The address shows the page with its query in the new tab. Give each tab a
session of its own with `WebSettings(session_per_tab=True)` (see
[A session per tab](../user-guide/web-backend.md#a-session-per-tab)): without it, the new tab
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

### Links that keep the state

On the web, a page's address can hold what its views show, such as the filters and the sort of a
table. The user copies the address, and the person who opens it sees the same view. Name these
views in `address_views`, each by the key that the address uses:

```python
from collections.abc import Mapping

import composeui as cui


@cui.define_view
class EventsPage(cui.PageView):
    route = "events"
    page_title = "Events"

    kind: cui.ComboBoxView[str] = cui.child(
        cui.ComboBoxView[str],
        values={"All": "all", "Volcano": "volcano", "Earthquake": "earthquake"},
        value="all",
    )
    table: cui.TableView = cui.child(
        cui.TableView,
        headers=["Place", "Magnitude"],
        rows=[["Etna", "3.1"], ["Lima", "5.6"]],
        sortable_columns=[0, 1],
    )

    def address_views(self) -> Mapping[str, cui.View]:
        return {"kind": self.kind, "table": self.table}


@cui.define_view
class Pages(cui.Router):
    events: EventsPage = cui.child(EventsPage)


@cui.define_view
class EventsMainView(cui.MainView):
    pages: Pages = cui.child(Pages)
```

The user chooses "Volcano", then sorts the table by magnitude, the largest first. The address
becomes `/events?kind=volcano&table.sort=-1`.

- **The keys.** A key is made of letters, digits, `_`, and `-`, and is never `tab`. Two views of one
  address can't have the same key. The app raises `ValueError` for a wrong key as it starts, or as
  the first page loads on the web.
- **The views that it takes.** A field of one line, a number, a date, a choice, a check box, a
  slider, tabs, and a table. Another view, a file path, or a password raises `TypeError` then too.
- **The values.** A choice is a text, a number or a date itself, or the name of an enum member, so
  the address works in another language. Several choices have a comma between them, and `*` is all
  of them. A comma inside a choice is written `\,`. A choice of another type is its position in
  `values`, from 0: an old link can then name another choice once the list changes. A check box is
  `1` or `0`, a tab its index from 0, and a date `2026-12-31`. A range is `50..300`, and an end left
  out is the limit. An empty text is no value.
- **A table.** The address holds its sort (`table.sort`, with a `-` for a descending one), its
  search (`table.search`), and each filter (`table.<column>`). A column is the field of a record,
  the name of a source's column, or the position of a `TableView`'s column, from 0: `table.sort=-1`
  sorts the second column, the largest first. A column named `sort` or `search` takes two dots, such
  as `table..sort`.
- **What differs from the start.** The address leaves out a view that shows what it showed as the
  app started. For a choice without `values` at that time, the start is what the app chose with the
  first ones. An address with one key or more sets the declared views that it leaves out back to
  their start. An address without any key leaves them all as they are, and the browser then goes to
  the address that holds them.
- **The main view.** `address_views` of a `MainView` holds the views that show beside every page,
  and those of an app without pages, whose address is then `/?kind=volcano`. The address holds the
  main view's, and those of the page shown.
- **The history.** A choice of the user replaces the address: Back leaves the page in one step.
- **Data that a job loads.** A value whose choices, limits, or columns are not there yet waits for
  them. Another choice in that view cancels it, by the user or by the app's code. New and Open
  cancel it too. While a value waits, the other values of its address show again when the choices or
  the limits of their views change.
- **A value that the view can't take.** For a choice that no longer exists, the view shows its
  start, or the other choices that the address has for it. The address keeps the missing choice
  until another one, as it may come back with other data. For a number past the limits of a slider,
  the slider shows the limit. A number or date field takes a value out of its limits, as when the
  user types it: check it before you use it. The app ignores any other wrong value, such as a text
  for a number.

The query of a `LinkView` or of `navigate` takes these keys on every backend, such as
`query={"kind": "volcano"}`. A link with one key or more sets the views of its page, and sets those
that it leaves out back to their start. A link without any key leaves them as they are. The same
rule applies to the views of the main view, apart from those of the page. `current_query` holds only
the rest of the query. On the web, a link opened in a new tab is an address: it sets the views of
the main view too.

On the web, Back restores what the views showed, except to an address without any key: the views
then stay as they are. Qt and Textual show no address, and Back there does not restore what the
views showed.

A `reactive` method runs again when an address or a link sets a view that it reads. The signals of
the views, such as `value_changed`, only report what the user does. An app that filters its rows in
a callback must therefore connect it to `route_changed` too. The router emits this signal when a
link or an address sets these views. It emits it again when a value that waited shows. An app
without pages has no `route_changed`: use a `reactive` method.

The address holds neither the data nor the open study: another user sees the same choices, applied
to the data of their own session. When the values take more than 2,000 characters, the address holds
none of them.

Any site can link to an address of the app, so choose the views with care:

- Declare what the page shows, such as its filters, and not the inputs of a study. An address
  changes a view even while it is disabled or hidden, and doesn't mark the study as changed.
- Leave out what is private: the values show in the browser's history and in the server's logs.
- An address sets no `/regex/` filter of a table, as a costly one can stop the server: a copy of the
  address opens the table without it. A click on a link of the app sets it, but not a link opened in
  a new tab.

[`src/examples/earthquakes/dashboard.py`](../../src/examples/earthquakes/dashboard.py) keeps its
filters and its table in its address.

### Page width

On the web, the page shown sets how wide the content grows. A subclass sets the `width` of its
`web`, a `WebPage`:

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
    web = cui.WebPage(width=cui.PageWidth.WIDE)
```

An app without pages sets `web` on its `MainView` subclass:

```python
import composeui as cui


@cui.define_view
class WideMainView(cui.MainView):
    web = cui.WebPage(width=cui.PageWidth.WIDE)
```

The width of the main view is the default of its pages, `NARROW` unless it sets one. A
page shown with `WIDE` or `FULL` replaces this default, and a `NARROW` page keeps it. The
[Uber pickups example](../../src/examples/uberpickups.py) has a wide main view without pages.

A subclass that sets `web` replaces the whole `web` of its base class. A `DashboardView`
is wide: a subclass that removes its card writes the width again, as
`web = cui.WebPage(width=cui.PageWidth.WIDE, has_card=False)`.

`web` changes nothing on Qt and Textual, where the content fills the window. To set the size of the
window on Qt, see [The window's size](../user-guide/main-view.md#the-windows-size).

### Sections without a page card

On the web, the content of each page is in a card: on the page's surface, a margin around the
content. A page whose sections are cards of their own, such as a home page, sets
`web = cui.WebPage(has_card=False)`. Its content then goes to the edges of the page's column, and
each section with `Frame(card=True)` is a card (see
[Frame a layout](../user-guide/laying-out-views.md#frame-a-layout)):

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
    web = cui.WebPage(has_card=False)

    new_study: NewStudyView = cui.child(NewStudyView, frame=cui.Frame(title="New study", card=True))
    studies: StudiesView = cui.child(StudiesView, frame=cui.Frame(title="My studies", card=True))
```

The card comes back when the user goes to a page that has one. An app without pages sets
`web = cui.WebPage(has_card=False)` on its `MainView` subclass. When the main view has no card, no
page shows one, whatever its own `web` is.

On Qt and Textual, a page has no card, and `web` changes nothing.

### A badge on a page's entry

A page's `badge` shows after its title, in its entry, for example the number of runs left to
review in a page `anomalies`:

```python
main_view.pages.anomalies.badge = "3"  # an empty text shows no badge
```

The page's entry is its `action`, a `PageAction`: the [`ActionView`](menus-and-toolbars.md#menus)
that also holds its `badge` and its `section` (see [Pages in a side list](#pages-in-a-side-list)).
The badge shows on the page's entry also before the page is shown for the first time. The app sets
it, and it is never translated. It shows what the app counts now, not study data: saving, opening,
and New leave it alone. A session keeps it (see
[What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).

Qt shows it in a gray rounded label after the entry's button, as on a tab. Textual shows it in
reverse colors, and the web in a small rounded badge.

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
In [`src/examples/earthquakes/application.py`](../../src/examples/earthquakes/application.py),
the pages are listed above the filters, under the sections Catalogue and Review, and the Sequences
page shows the number of sequences left to review.

### Pages inside a page

A page can hold a router of its own, for example the tables and the charts of the results. Declare
it as any other view of the page:

```python
import composeui as cui


@cui.define_view
class TablesPage(cui.PageView):
    route = "tables"
    page_title = "Tables"

    summary: cui.TableView = cui.child(
        cui.TableView,
        headers=["Pipe", "Flow"],
        rows=[["Main pipe", "12.4"], ["Branch pipe", "3.1"]],
    )


@cui.define_view
class ChartsPage(cui.PageView):
    route = "charts"
    page_title = "Charts"

    flow: cui.ChartView = cui.child(cui.ChartView, title="Flow")


@cui.define_view
class ResultPages(cui.Router):
    tables: TablesPage = cui.child(TablesPage)  # Results opens on it
    charts: ChartsPage = cui.child(ChartsPage)


@cui.define_view
class ResultsPage(cui.PageView):
    route = "results"
    page_title = "Results"

    pages: ResultPages = cui.child(ResultPages)


@cui.define_view
class HomePage(cui.PageView):
    route = "home"
    page_title = "Home"

    latest: cui.LinkView = cui.child(
        cui.LinkView, text="Charts of run 42", route="results/charts", query={"run": "42"}
    )


@cui.define_view
class Pages(cui.Router):
    home: HomePage = cui.child(HomePage)
    results: ResultsPage = cui.child(ResultsPage)


@cui.define_view
class AppMainView(cui.MainView):
    pages: Pages = cui.child(Pages)
```

The entries of the inner pages show in a second row, below the entries of the main pages, while
Results is shown:

| Qt | Textual | Web |
| --- | --- | --- |
| ![Tables and Charts in a second toolbar, below Home and Results](../images/guide/inner-pages-qt.png) | ![The same two entries in a second row of the terminal](../images/guide/inner-pages-textual.png) | ![Tables and Charts as underlined tabs below the page header](../images/guide/inner-pages-web.png) |

- **A route with several parts.** `results/charts` is the route of an inner page, for `navigate` on
  the main router, a `LinkView`, a `Crumb` and a cell's link. On the web, its address is
  `/results/charts?run=42`. The route `results` alone opens the first inner page.
- **`navigate` of the inner router** takes the route inside it, such as `charts`, and shows the
  pages around it too. The main router's `current_path` gives the whole route shown.
- **One query for all.** The routers of the page shown have the same `current_query`. An entry of
  an inner page keeps it: the user stays on run 42 from the charts to the tables. An entry of a main
  page clears it. `navigate` of an inner router keeps it too while its page shows, unless you give
  another one.
- **`route_changed`** emits on each router whose page changed, the outer one first. A new query
  emits on each router of the page shown.
- **Back and Forward** show the inner pages again too.

Two layers of pages are enough for most apps. With more, the user has more places to look at before
the content. When an inner page holds a router too, one row replaces the inner toolbars: a
breadcrumb. It shows on every page of Results, also on those without a third layer. A click on the
title of an inner page lists the pages beside it. A click on the first title, the main page's, shows
its first inner page:

| Qt | Textual | Web |
| --- | --- | --- |
| ![Results, Charts, Flow in a row below Home and Results, in place of the second toolbar](../images/guide/page-trail-qt.png) | ![The same breadcrumb in the terminal](../images/guide/page-trail-textual.png) | ![The breadcrumb below the page header, with the list of Pressure and Flow open](../images/guide/page-trail-web.png) |

Qt docks each row as a toolbar below the window's toolbars, and opens the list of a title as a menu.
Textual shows a row of texts below its toolbar. The web shows the rows below the page header. On a
wide screen, they stay there while the page scrolls.

To choose another display, set `navigation` on the first router inside the page:

- **`PageNavigation.AUTO`,** the default, shows a toolbar with two layers, and the breadcrumb with
  three or more.
- **`PageNavigation.TOOLBAR`** always shows a toolbar for each inner router.
- **`PageNavigation.BREADCRUMB`** always shows the breadcrumb, also with two layers.
- **`PageNavigation.NONE`** shows nothing. The app's own links show the pages. The main view's
  router can use it too.

```python
import composeui as cui


@cui.define_view
class ResultPages(cui.Router):
    navigation = cui.PageNavigation.BREADCRUMB
```

The deeper routers follow this choice. A deeper router can only hide its entries, with `NONE`: then
its page's title stays in the breadcrumb, without a list. The main view's router can't be a
`BREADCRUMB`, and only it can be a `SIDE_LIST`.

A page has at most one router, in its views or in their rows and columns. A second one raises
`ValueError`. A router in a tab or in a dialog is apart: its pages have no such route, and no
address on the web.

## More about organizing the window

These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Tabs, panes, and a list of views](tabs-and-panes.md)
  - <a id="tabs" name="tabs"></a>
    [Tabs](tabs-and-panes.md#tabs)
  - <a id="resizable-panes" name="resizable-panes"></a>
    [Resizable panes](tabs-and-panes.md#resizable-panes)
  - <a id="panes-one-above-the-other" name="panes-one-above-the-other"></a>
    [Panes one above the other](tabs-and-panes.md#panes-one-above-the-other)
  - <a id="a-list-of-views" name="a-list-of-views"></a>
    [A list of views](tabs-and-panes.md#a-list-of-views)
- [Menus and toolbars](menus-and-toolbars.md)
  - <a id="menus" name="menus"></a>
    [Menus](menus-and-toolbars.md#menus)
  - <a id="a-button-with-a-menu" name="a-button-with-a-menu"></a>
    [A button with a menu](menus-and-toolbars.md#a-button-with-a-menu)
  - <a id="toolbars" name="toolbars"></a>
    [Toolbars](menus-and-toolbars.md#toolbars)
  - <a id="ribbon" name="ribbon"></a>
    [Ribbon](menus-and-toolbars.md#ribbon)
- <a id="dialogs" name="dialogs"></a>
  [Dialogs](dialogs.md)
  - <a id="form-dialogs" name="form-dialogs"></a>
    [Form dialogs](dialogs.md#form-dialogs)
  - <a id="content-dialogs" name="content-dialogs"></a>
    [Content dialogs](dialogs.md#content-dialogs)
  - <a id="buttons-and-checks-of-a-dialog" name="buttons-and-checks-of-a-dialog"></a>
    [Buttons and checks of a dialog](dialogs.md#buttons-and-checks-of-a-dialog)
  - <a id="replacing-a-file" name="replacing-a-file"></a>
    [Replacing a file](dialogs.md#replacing-a-file)
