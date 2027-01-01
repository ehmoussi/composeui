# Basic widgets

This page covers the smallest widgets: a label, a button, a progress bar, an expander, and a tree.
[Widgets](../widgets.md) lists the pages of the other widgets, and shows every view on each backend.

## Label

A `LabelView` shows read-only `text`, for example a caption or a result. Code sets the text.
The user cannot edit it. On every backend, each line break (`\n`) in the text starts a new line,
and a line too long for the page wraps to the next line. A word longer than a line, such as a
path, breaks where the line ends.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The read-only label says No pipe yet](../images/guide/label-web.png) | ![The read-only label says No pipe yet, on Qt](../images/guide/label-qt.png) | ![The read-only label says No pipe yet, in a terminal](../images/guide/label-textual.png) |

```python
import composeui as cui

summary: cui.LabelView = cui.child(cui.LabelView, text="No pipe yet")
```

Its `role` (`TextRole`) says what the text is, and each backend shows the role in its own way:

- **`BODY`,** the default, is ordinary text.
- **`TITLE`** and **`SUBTITLE`** name a part of a page.
- **`CAPTION`** and **`MUTED`** are secondary text. A caption is smaller on Qt and the web.
- **`ERROR`,** **`WARNING`**, and **`SUCCESS`** report a result.

```python
import composeui as cui

heading: cui.LabelView = cui.child(cui.LabelView, text="Results", role=cui.TextRole.TITLE)
```

Qt shows a `QLabel`, Textual a `Label`, and the web a line of text. On the web, a title is an
`<h2>` heading and a subtitle an `<h3>`. A terminal has one text size, so Textual shows a title
in bold and a subtitle in bold and a muted color. For several lines with headings and links, use
a [Markdown view](showing-results.md#markdown). The state saves neither the `text` nor the `role`:
the app's code sets them.

## Buttons

A `ButtonView` is a button that the user clicks (`clicked`), for example under a form to
submit it. `text` names it.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Apply filters appears as a primary button](../images/widgets/ButtonView-web.png) | ![Apply filters is a desktop push button](../images/widgets/ButtonView-qt.png) | ![Apply filters appears as a focused terminal button](../images/widgets/ButtonView-textual.png) |

Its `variant` (`ButtonVariant`) tells the actions apart:

- **`PRIMARY`,** the default, is the main action of the page, for example to submit its form.
- **`SECONDARY`** is an action beside the main one.
- **`DANGER`** is an action that destroys something, for example to remove rows.

In a [`HorizontalView`](../user-guide/laying-out-views.md#rows-columns-and-grids), a button keeps
the width of its text.

Qt shows a `QPushButton`: a primary button is the default button, and a danger button has
red text. Textual and the web color the button by its variant.

### A button with an icon

The `icon` of a button is the path of an image file, shown before its text. With
`icon_only`, the button shows the icon alone, for example a plus that adds a row. The text
still names the button: the tooltip shows it, unless the button has a `tooltip`, and a screen
reader reads it. So give such a button a text too.

```python
import composeui as cui


@cui.define_view
class RowsView(cui.MainView):
    add: cui.ButtonView = cui.child(
        cui.ButtonView, text="Add a row", icon="icons/plus.svg", icon_only=True
    )
    remove: cui.ButtonView = cui.child(
        cui.ButtonView, text="Remove", icon="icons/trash.svg", variant=cui.ButtonVariant.DANGER
    )
```

- **An SVG takes the color of the text,** on Qt and the web: only its shape counts, so the
  icon follows the theme and the red of a danger button. Another image shows as it is.
- **A file that can't be read shows the text,** also with `icon_only`.
- **Textual shows the text,** as a terminal shows no image.
- **The app's code sets the icon,** so `icon` and `icon_only` are not
  [study](../user-guide/core-concepts.md#studies) data: they are never saved, loaded, or reset.

## Progress bar

A `ProgressBarView` shows how far a long task has gone: `value` steps out of `maximum`.
While `maximum` is `None`, the bar shows only that the task runs.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser draws a blue progress bar](../images/widgets/ProgressBarView-web.png) | ![A filled bar shows the work at 65 percent](../images/widgets/ProgressBarView-qt.png) | ![The terminal bar shows completed and remaining work](../images/widgets/ProgressBarView-textual.png) |

The bar shows the task that runs now, not the study. A study doesn't save its `value` and
`maximum`: Open keeps them, and New sets them back to the values of the app's code. A reload and
an idle web session keep them. To show what a study holds, such as the runs that it saved, use a
[metric](showing-results.md#metric), whose `value` a study saves, or set the bar in a callback of
`loaded`.

Qt shows a `QProgressBar`, Textual a `ProgressBar`, and the web a `<progress>` bar.

[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) shows with a progress bar
how many points of a study a [task](../user-guide/tasks.md) has computed.

## Expander

An `ExpanderView` is a collapsible section, for example the details of a record with its
Edit and Delete buttons. The view fields of a subclass are its content, one above the
other. They show only while `is_expanded` is true. The user clicks the `title` to expand
or collapse the section (`toggled`). Whether it's expanded is layout: a study doesn't save it,
and New and Open leave it as it is. A session keeps it (see
[What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).

| Web | Qt | Textual |
| --- | --- | --- |
| ![The expanded Room details section reveals a sentence about the windows](../images/widgets/ExpanderView-web.png) | ![The expanded Room details section reveals a sentence about the windows, on Qt](../images/widgets/ExpanderView-qt.png) | ![The expanded Room details section reveals a sentence about the windows, in a terminal](../images/widgets/ExpanderView-textual.png) |

Qt shows a header button with an arrow, Textual a `Collapsible`, and the web a `<details>`
element.

## Tree

A `TreeView` shows `nodes` in a tree, for example the buildings, floors, and rooms of a site.
Each node is a `TreeNode` with its `label` and `children`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The expanded study shows the two marked analyses](../images/guide/tree-web.png) | ![Study 1 expands to show Monte Carlo completed and Sobol failed](../images/guide/tree-qt.png) | ![Terminal marks show Monte Carlo completed and Sobol failed](../images/guide/tree-textual.png) |

A path identifies a node: the `key`s from its top-level node down to it, for example
`("Building A", "Floor 1")`. The key of a node is its label, unless you give one.

The user expands and collapses the nodes (`expanded`, `toggled`), and selects one node
(`selected`, `selection_changed`). When code sets new `nodes`, the tree keeps the expanded
and selected paths that are still in them. A tree holds at most 400 levels of nodes: deeper
`nodes` raise a `ValueError`.

A node can also show the kind and the state of what it stands for, as a study tree does:

```python
import composeui as cui

cui.TreeNode(
    "Study 1",
    [
        cui.TreeNode("Monte Carlo", mark=cui.NodeMark.DONE),
        cui.TreeNode("Sobol", mark=cui.NodeMark.ERROR),
    ],
    icon="icons/study.svg",
    is_bold=True,
)
```

- **`icon`** is the path of an image file before the label, as the `icon` of an action is
  (see [Toolbars](menus-and-toolbars.md#toolbars)). Qt and the web show it, a terminal does
  not. The app's code sets it, so it is never saved or loaded: build the nodes again from
  the model after a load.
- **`mark`** is a `NodeMark` after the label: `DONE` (a green check), `WARNING` (an orange
  "!"), `ERROR` (a red cross), `RUNNING` (a blue circle that turns) or `QUEUED` (a gray
  clock). The tree's `done_text`, `warning_text`, `error_text`, `running_text`, and
  `queued_text` name the marks. Qt shows the name as the mark's tooltip and gives it to screen
  readers after the label. The web gives it to screen readers as the node's description.
- **`is_bold`** and **`is_underlined`** style the label.

Qt shows the marks in a second column of the `QTreeWidget`, Textual as a colored glyph
(✓, !, ✗, ◌, ◷), and the web as an icon in the node's button. On Qt and the web, a running
mark turns as it does in a table (see
[Running and queued cells](tables.md#running-and-queued-cells)). On Textual, unlike a table's, a
tree's running mark turns, as a spinner (⠋⠙⠹…), while the app animates fully. With
`TEXTUAL_ANIMATIONS=basic` or `none`, it stands still.

On the web, a label that is too long for the tree ends in an ellipsis.

By default, the web shows every node, Qt gives the tree the spare height of its column, and
Textual shows 20 lines at most. Set `max_height`, in pixels, for another limit, for example
`max_height=300`. The tree then scrolls its other nodes, under its search field if it has one.
On Textual, a line is about 16 pixels. On the web, the tree keeps its scroll when the user
selects or expands a node, and shows the nodes of a new search from the top. A study does not
save `max_height`.

[`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py) shows its pipes in a
tree, under their material. It builds the tree again from the database whenever the pipes
change.

### Searching a tree

With `has_search`, a `TreeView` shows a search field above its nodes, for a large tree such as
the parts of an assembly. The tree then shows only the nodes whose label holds the text of the
search, in any case, with the nodes under them and the nodes above them:

```python
import composeui as cui

site = cui.TreeView(
    nodes=[
        cui.TreeNode("Building A", [cui.TreeNode("Floor 1", [cui.TreeNode("Room 101")])]),
        cui.TreeNode("Building B", [cui.TreeNode("Lobby")]),
    ],
    has_search=True,
)
site.search = "room"
assert site.found is not None
assert site.found.opened == {("Building A",), ("Building A", "Floor 1")}
assert ("Building B",) not in site.found.shown
```

- **What the search shows.** `found` gives the paths of the nodes shown (`shown`) and of the
  nodes above those found (`opened`), as a `TreeFound`. It is `None` without a search field or
  without text in it. The tree shows the nodes of `opened` expanded. A node that the search finds
  shows its children as the user left them. When the search finds no node, the tree shows
  `no_match_text` ("No node matches the search") instead.
- **The user's tree stays.** The search changes neither `expanded` nor `selected`, and emits
  neither `toggled` nor `selection_changed`. When the user empties the search, the tree shows
  the nodes expanded and selected as before. While the search lasts, the arrow of a node in
  `opened` does nothing, and a selected node that the search hides stays selected.
- **The search.** `search` holds the text of the search field. Code can set it too. A study does not
  save it, but a session keeps it (see
  [What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)). The tree
  searches once the user pauses typing, as a table does, or at once on Enter. A button in the field
  empties it. Escape empties it too on Qt and Textual, and on the web in the browsers that clear a
  search field on Escape, such as Chrome. `search_text` is the field's placeholder ("Search"), and
  `clear_search_text` names the button ("Clear the search").

Qt shows a `QLineEdit` above the `QTreeWidget` and hides the items that the search does not
find. Textual shows an `Input` and a button above its `Tree`, which it builds again with only
the nodes found. The web shows a search field above the nodes, and disables the arrow of each
node in `opened`.

## More widgets

[Widgets](../widgets.md) lists every page. These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Text, number, and date fields](text-number-and-date-fields.md)
  - <a id="text-area" name="text-area"></a>
    [Text area](text-number-and-date-fields.md#text-area)
  - <a id="integer-input" name="integer-input"></a>
    [Integer input](text-number-and-date-fields.md#integer-input)
  - <a id="text-read-by-the-app" name="text-read-by-the-app"></a>
    [Text read by the app](text-number-and-date-fields.md#text-read-by-the-app)
  - <a id="date-input" name="date-input"></a>
    [Date input](text-number-and-date-fields.md#date-input)
  - <a id="date-range" name="date-range"></a>
    [Date range](text-number-and-date-fields.md#date-range)
  - <a id="slider" name="slider"></a>
    [Slider](text-number-and-date-fields.md#slider)
  - <a id="decimal-slider" name="decimal-slider"></a>
    [Decimal slider](text-number-and-date-fields.md#decimal-slider)
  - <a id="range-slider" name="range-slider"></a>
    [Range slider](text-number-and-date-fields.md#range-slider)
- [Choices](choices.md)
  - <a id="switch" name="switch"></a>
    [Switch](choices.md#switch)
  - <a id="drop-down-list-with-a-search" name="drop-down-list-with-a-search"></a>
    [Drop-down list with a search](choices.md#drop-down-list-with-a-search)
  - <a id="choices-of-several-values" name="choices-of-several-values"></a>
    [Choices of several values](choices.md#choices-of-several-values)
- [Text editor and console](text-editor-and-console.md)
  - <a id="text-editor" name="text-editor"></a>
    [Text editor](text-editor-and-console.md#text-editor)
  - <a id="console" name="console"></a>
    [Console](text-editor-and-console.md#console)
- [File and folder paths](file-and-folder-paths.md)
  - <a id="file-path-input" name="file-path-input"></a>
    [File path input](file-and-folder-paths.md#file-path-input)
  - <a id="files-on-the-server" name="files-on-the-server"></a>
    [Files on the server](file-and-folder-paths.md#files-on-the-server)
  - <a id="relative-paths" name="relative-paths"></a>
    [Relative paths](file-and-folder-paths.md#relative-paths)
  - <a id="typed-text-rewritten" name="typed-text-rewritten"></a>
    [Typed text rewritten](file-and-folder-paths.md#typed-text-rewritten)
  - <a id="folder-path-input" name="folder-path-input"></a>
    [Folder path input](file-and-folder-paths.md#folder-path-input)
  - <a id="save-path-input" name="save-path-input"></a>
    [Save path input](file-and-folder-paths.md#save-path-input)
- <a id="file-upload" name="file-upload"></a>
  [File upload](file-upload.md)
  - <a id="several-files-at-once" name="several-files-at-once"></a>
    [Several files at once](file-upload.md#several-files-at-once)
  - <a id="files-dropped-on-an-area" name="files-dropped-on-an-area"></a>
    [Files dropped on an area](file-upload.md#files-dropped-on-an-area)
  - <a id="when-the-copy-is-deleted" name="when-the-copy-is-deleted"></a>
    [When the copy is deleted](file-upload.md#when-the-copy-is-deleted)
- <a id="download" name="download"></a>
  [Download](download.md)
  - <a id="large-files" name="large-files"></a>
    [Large files](download.md#large-files)
- [Showing results](showing-results.md)
  - <a id="metric" name="metric"></a>
    [Metric](showing-results.md#metric)
  - <a id="log-message" name="log-message"></a>
    [Log message](showing-results.md#log-message)
  - <a id="markdown" name="markdown"></a>
    [Markdown](showing-results.md#markdown)
  - <a id="image" name="image"></a>
    [Image](showing-results.md#image)
  - <a id="drawing" name="drawing"></a>
    [Drawing](showing-results.md#drawing)
- [Forms](../user-guide/forms.md)
  - <a id="help-on-a-form-row" name="help-on-a-form-row"></a>
    [Help on a form row](../user-guide/forms.md#help-on-a-form-row)
- [The main view](../user-guide/main-view.md)
  - <a id="the-file-menu-and-picking-a-file" name="the-file-menu-and-picking-a-file"></a>
    [The File menu and picking a file](../user-guide/main-view.md#the-file-menu-and-picking-a-file)
