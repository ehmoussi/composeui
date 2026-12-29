# Pages, dialogs, and the header on the web

These sections explain how the web backend serves the pages of an app, its tabs and dialogs, the
pages that a session frees and builds again, and the header, icons, and images of the page.
[Design of the web backend](web-backend.md) explains the requests and the widget ids.

## Pages, tabs, and dialogs

- **The backend's own addresses** are under `/_composeui/` (`INTERNAL_ROUTE`), one `Mount` in
  `create_starlette_app`, and the pages have the rest. So a page can take any other name, and a
  new route of the backend does not take a name from an app's pages. A page's route can't be
  `_composeui` (`check_routes`).
- **Pages and tabs.** The router sends only the shown page. A change on another page is not
  sent: the page brings it once shown, as navigating swaps the router. Tabs send only the shown
  tab's views, and the other panels stay empty. The browser shows the tab picked at once. Then
  the answer to its post fills the tab picked and empties the tab left.
- **A tab's label swapped alone.** A change of a tab's title or badge swaps only its label, a
  `<span>` in the tab. A badge is often a count that a job changes while the user works in the
  tab shown. A swap of the tabs would send that tab's views again, and an answer that left
  before a pick would show the tab left again. A change of a tab's visibility or enabled
  state still swaps the tabs, with their panels.
- **A side list of pages** (`PageNavigation.SIDE_LIST`) is in the sidebar's `<aside>`, which
  the main renderer gives the router to list (`WebSidebarRenderer.listed_router`). A change of a
  page's badge or title swaps only its entry, an `<li>`: a badge is often a count that a job
  changes while the user types in the sidebar's form. A change of a section swaps the whole
  aside, as it moves headings that no entry holds. The browser hides the heading of a section
  whose entries are all hidden (`.cui-page-list` in the stylesheet), so a change of an entry's
  visibility swaps only that entry too. On a phone, `page.js` closes the drawer once a link in
  it is followed, as the page it shows is under the drawer.
- **Pages inside a page.** The outermost router holds the whole route: only it navigates, answers
  to addresses, and keeps the history. The rows of the inner entries are a fragment of their own
  (`WebPageBarsRenderer`), below the header and apart from the router's fragment. A navigation swaps
  it whole, as its links hold the page's query. A badge or a title of an inner page swaps it too,
  without the page's fields. The fragment is there on each page, empty without inner pages, so
  that a swap finds it. The server refuses an entry whose row the page shown doesn't have. A
  breadcrumb's title posts the route that it showed: when it is no longer one of the breadcrumb's,
  the server swaps the breadcrumb and shows no other page.
- **Links.** A link to a page (`LinkView`, a crumb, a link cell, a toolbar entry) is an `<a>`
  with its page's address, whose htmx post waits for the custom event `cui-follow`
  (`link_attributes`). htmx calls `preventDefault` on each click of an `<a>` it posts from,
  before any filter of its trigger, so a click with Ctrl would never reach the browser.
  `page.js` triggers `cui-follow` on a plain click only, and leaves a click with a key held to
  the browser, as a middle click, which fires no click: a new tab at the address. The post's
  answer pushes the address with its query (`HX-Push-Url`) when the page or the query changed.
  A link's address has no `tab=`: the new tab gets a session of its own. A post from a link
  names its address too, and a link's or a crumb's text: a stale page's link, crumb at the same
  index, or link cell in the same row may no longer go to the same page. The server then swaps
  the view back instead of following it.
- **Views in the address.** `ViewsAddress` (`core/_views/address.py`) holds the views that
  `address_views` names, with what each showed as the app started (the first `_mark_saved`). After
  each request, `_moved_to` compares the address with the page's. When only the views changed,
  the answer names the new address in `X-ComposeUI-Address`, and not in `HX-Replace-Url`:
  `page.js` puts it in the current entry, and still shows such an answer early, as it does any
  answer that brings no other page. A browser can refuse the change, as Safari does past 100 of
  them in 30 seconds: `page.js` then tries again a second later.
- **An address that sets the views.** The load of a page sets the views from its query in the
  GET. It is an exception to the rule that a GET only reads: as the router's query, it changes only
  what the page shows, on views that the app named. A page loaded without any of their keys goes to
  the address that holds them (`_completed_address`), so that a copy of it shows the same. A value
  that can't show yet waits in `ViewsAddress`, and the address keeps it meanwhile. One
  function (`_show_asked`) runs after all the reactive methods. It reads the choices, limits and
  columns of what waits, and sets each value once it can. When a reactive method replaces a value as
  it runs for the others, such as the city once the country is set, the function shows the value
  again. It does so once per view of the address at most, so an app that always replaces a value has
  the last word. Later, a view that shows something else within the same limits drops its value: the
  app chose. A signal of the user's choice drops it too, as the app can also change the choices
  then.
- **Pages and tabs built once shown.** As Qt does, the router and the tabs build the views of a
  page or a tab the first time it shows: by an address, a link, a tab picked, or the app's code.
  Each session of an app with many pages then takes less memory, and its first page comes
  sooner. A page or a tab not built has a renderer of its own, without its views. Until it's
  built, it adopts the dialogs inside it, which the app opens whatever is shown, so they follow
  its enabled state. They follow the views around them too, which have no renderer yet: the page
  or the tab keeps these views for each dialog, open or closed
  (`_BuiltWhenShown.child_is_enabled`). So no post acts on a dialog in a disabled container, nor
  on a view in it, as soon as the container is disabled. The browser shows the container's change
  at the dialog's next swap, as no renderer hears the change. A post to a view not built finds no
  widget in the session, and is refused as any unknown widget is.
- **A dialog moved before its page is built.** No renderer hears that the app put a dialog in
  another container, on a page or a tab not built yet. A post to the dialog, or to a view in it,
  thus first checks the views that were around it (`WebRenderer.follow_view`), as does the swap
  of an open dialog, once for all its widgets. If the dialog is no longer there, a walk of the
  app's views finds its new place, and the page not built that holds it now takes it over
  (`_BuiltWhenShown._hand_over`). So does the build of the page that the dialog left, whichever
  page the user shows first.
- **A dialog replaced before its page is built.** The app can also replace a dialog there, or delete
  its record: the walk then finds it nowhere, and the page keeps it. A post to it, or to a view in
  it, asks the page whether it still holds it (`_BuiltWhenShown.holds`), and is refused with 400.
  The app may put the dialog back meanwhile: it takes posts again. The build drops a dialog gone as
  a list drops a record's ([`_forget`](web-backend.md#widget-ids)): its answer deletes the dialog
  from the browser's page, and adds the new one. A later view that holds the dropped dialog
  registers it again as it renders it (`WebRenderer.render`), under the same id.
- **Dialogs** render at the end of the page, outside the shown page's slot: a page not shown
  is not sent, and would take them with it. The browser opens a modal `<dialog>` only from a
  script: `page.js` opens each one swapped in shown, once. A button closes its dialog in the
  browser first, so the focus returns where it was, then posts its answer. The server swaps it
  closed.
- **Fields in a narrow grid or row** (`_holds_only_fields`). Below 42rem, a grid or a row stacks its
  views, but one of form rows alone keeps several columns, each at least 11rem wide, as in a group
  form. A row (`cui-field-row`) wraps its fields onto lines that they fill. A grid
  (`cui-field-grid`) puts them in reading order, in no more columns than its own. In reading order,
  a hidden field or an empty cell shifts the fields after it. In a grid with a column of minimums
  beside a column of maximums, a maximum would then go under the minimums. A grid of two or three
  columns that all fit therefore puts each field in its cell (`data-columns`). With more
  columns, a grid takes its own columns from 42rem only, where they can be narrower than 11rem. The
  rules read the width of the layout, not of the window, so a phone and a panel as narrow look the
  same. 11rem keeps one column on a phone held upright, in a page's card: two columns need 23.5rem.
  The threshold is not a setting of the view, as a container query reads no CSS variable, and the
  page's policy refuses a `<style>` element.
- **A view that fills the window** (`FILL`) is in a box of its own (`.cui-fill`, see
  `_column_html`), which a swap of the view leaves in place. The stylesheet gives the window
  its height through `:has(.cui-fill)`: each element from `#app` down to the box is a column
  that grows, whatever the page shown, as navigating swaps only the router. A tab or a pane
  gets a box only in a view that fills (`WebRenderer.fills`), so the page grows only for a box
  that it can fill: a tab's field with `FILL`, in tabs that don't fill, gets none. Its view
  still checks the field (`filled_view`), as on the other backends. The box keeps 16rem, and
  the page scrolls when less room is left. Tabs that fill, whose shown tab holds a view that
  fills, have the boxes down to that view's own box as tall as their content instead: the
  view keeps its 16rem under the tab bar, inside the page's card. A splitter that fills keeps
  its 16rem in the box of its panes, which can query the splitter's width: stacked, in a
  narrow splitter, each pane that fills keeps 16rem and the boxes around them grow with them.
  A `VerticalView` that fills gives its view a box too, and a `HorizontalView` that fills marks
  the cell of each view that fills (`data-fill`), as tall as the row and at least 16rem. Their
  boxes are as tall as their content too: a row's views that don't fill, or its cells stacked
  on a narrow screen, make the page scroll rather than overflow the card. The view at the end
  of the boxes scrolls on its own (`min-height: 0`), so a long log never grows the page.
  A `Fill` writes its least height in the style of the view's box or cell, marked
  `data-fill-minimum`. That replaces the 16rem, and also the `min-height: auto` of a box as tall
  as its content: such a box starts from its content's height and doesn't shrink
  (`flex: 1 0 auto`), so it is at least as tall as both.
- **An enlarged view** (`can_enlarge`) is enlarged by the browser alone: the server never knows it,
  and sends the view as it does in its place. `page.js` makes the view's element a manual popover
  (`showPopover`), in the top layer, over the whole window (`[data-enlarged]` in the stylesheet). A
  `fixed` element would stay under a later sibling with a `z-index`, such as the sticky header. The
  view never leaves its parent, so a swap of the view, or of a view around it, still finds it. An
  empty box of the view's size takes its place, so the page keeps its layout and its scroll
  position. At each swap (`htmx:afterSwap`, `htmx:oobAfterSwap`), and once it settled, `page.js`
  finds the enlarged view again by its id. It enlarges the element swapped in its place, or puts the
  view back when it is gone, in a hidden view, or no longer `data-enlargeable`. Escape puts the view
  back, unless the event comes from a text field, a list, a dialog, or another popover, such as a
  table's search that empties its text.

### Pages freed and built again

A session keeps the widgets of the last pages that each router showed, three by default
(`WebSettings.kept_pages`). It frees the renderers of the others, and builds them again from their
views as the page shows. The views stay, with their values, signals and connections. A freed page is
in the state of a page not built yet, with three things more: its ids are taken
([Widget ids](web-backend.md#widget-ids)), a post to one of them reloads the tab, and some renderers
left a state.

- **When.** As an answer goes out: `WebSession._settle_pages`, before the fragments are rendered.
  The page that the browser shows until then stays, though a click's callback went through other
  pages (`WebRouterRenderer.note_answered`): its posts may be on their way. Nothing is freed while
  another request holds the session outside its lock
  (`WebSession.held`), such as an upload that arrives: it may
  name one of the widgets. A later answer frees them.
- **What stays.** The dialogs of the page, which the app opens whatever is shown, the views that
  another page or the window shows too, and the toolbar entries of a router inside the page. Two
  renderers then adopted the view (`RenderTarget.shared`),
  and the one left keeps it.
- **The renderers go at once,** not when the garbage collector of the server runs, which may be
  much later. Nothing holds a renderer but its view, its parent, its children and the session, and
  the free breaks each of these links (`leave_children`, `_drop_renderer`, `RenderTarget.free`). So
  a renderer must not be in a reference cycle of its own: it keeps no closure over itself, such as
  a nested function in its `_refresh_dispatcher`.
- **A post to a widget freed.** Another tab of the session may still show the page. Its event, its
  upload or its fragment's refresh gets a reload (`FreedWidgetError`,
  [`ReloadReason.OUTDATED`](web-sessions.md#reloaded-pages)), and the page that comes back says that
  the action was lost. A Save action says that nothing was saved. A link, such as a table's CSV,
  gets 404, as htmx doesn't read its answer.
- **What a renderer keeps.** A renderer's state that its view doesn't hold goes with it, but for
  what `WebRenderer.kept_state` returns: the next renderer of the view takes it in `restore_state`,
  if the page still holds the view. [Add a widget](extending.md#add-a-widget) says when to write the
  two. They hold what the user would lose: the filter being written in a table's bar with its error,
  the cell being edited, the server's files being browsed, the window of a large table. They also
  hold the numbers that the browser compares with those it kept: a chart's region, the number of a
  chart's points and the opening of a row's menu. Two results long to make again stay too: the
  colored text of a `TextEditorView`, and what the server made of a mesh (`_MeshResults`), if the
  view still shows the same mesh. A page with a read-only text of 216 KiB then shows again in about
  25 ms rather than 460, for 0.7 MiB kept, and one with a mesh of 216,000 cells and a field in 5 ms
  rather than 110, for 3.5 MiB. They stay in their session: results shared between the sessions
  would outlive the one whose data they show. The text last posted from a field isn't kept: a text
  that the field can't read, typed again after the page came back, emits `text_changed` again.
- **A `kept_state` that raises doesn't stop the free,** which would fail the answer and leave half
  of the page's widgets. The error of one, such as another package's, is logged, and its state is
  lost.
- **A cell being edited, after New or Open.** On a page freed, it closes. On a page kept, it stays
  open if the new rows equal the old ones.
- **An upload whose field is gone.** The app can replace a file field while its page is freed. The
  session keeps the field's upload until the page shows again, or until the session ends, as for
  a record that a list removed.
- **The counts of rows are the view's.** A post names a row by its place in the rows of a
  version (`_rows_version`). `tables.js` keeps where the user scrolled a large table for one sort,
  search, set of filters and source (`_asked_version`, see
  [Tables on the web](web-backend.md#tables-on-the-web)). Both can change while the page is freed,
  with no renderer to count them. So the view counts them, as a console counts the lines it showed
  (`_mark_shows`). After a build, a large table with the same settings and source goes back where
  the user scrolled it, also with new data. With fewer rows than those scrolled to, it shows the
  last ones. Other rows never have an older version, whose posts are refused.
- **A build that raises** leaves the page freed: its ids and the states kept wait for the next one.

`test_an_example_s_pages_show_the_same_once_freed_and_built_again` compares each page of the
examples, built again, with the same page of a session that frees nothing. It finds a renderer whose
state is lost, or that stays in memory.

## The header, icons, and images

- **Header.** A web app's header, not a desktop menu bar: File's New, Open, and Save are buttons
  of their own (Save As and Exit left out). Any other menu is a drop-down under its title, marked
  with a chevron so it reads apart from the buttons. A `ToolBar`'s buttons go before the menus.
  So do a `Ribbon`'s tabs, each a drop-down too: large buttons would take the height of the page
  on a phone. A group of the ribbon that shows or hides swaps its whole tab, which draws the
  lines between the groups shown.
  A drop-down is as wide as its longest item, the shortcut a faded hint beside it. On a phone,
  the buttons with an icon keep only their icon, and the app's title is cut short. So the header
  holds on one line. The pages' toolbar has a row of its own.
- **A `ThemeMenu` draws nothing.** The header's own Theme menu offers the same choice, and the
  browser applies it before the body renders, so a reload never shows the other theme first.
  The server never learns the choice: `WebThemeMenuRenderer` ignores `scheme`, and refuses a post
  that names one of its actions (`passes_events`).
- **The header's Theme menu in a new language.** The answer that changes the language swaps its
  button and the texts of its options (`hx-swap-oob="innerHTML"`), not the options: `page.js`
  marks the choice on them (`aria-pressed`), and the server doesn't know it.
- **A button with a menu.** A `MenuButtonView` is the header's drop-down in a page: its entries
  are the menu items that `WebActionRenderer` draws, and its renderer adopts them, so the server
  refuses an entry of a disabled or hidden button. daisyUI's drop-down opens from the button's
  left edge and never flips, and the renderer doesn't know where the row puts the button. So
  `page.js` measures the list each time it opens (`data-fit-dropdown`), and opens it from the
  button's right edge instead where the window is too narrow, as at a row's end on a phone.
- **A drop-down list's open list.** The open list of a `MultiComboBoxView`, and of a
  `ComboBoxView` with a search, is as wide as its choices (`w-max`), never narrower than the
  closed list and never wider than the window. The closed list can be narrower than its choices:
  in a row without shares, it is as wide as its summary. Its list uses `data-fit-dropdown` too.
  A list wider than its closed list can go past the window's left edge when it opens from the
  right edge: then `page.js` moves it left from the left edge only as far as the window needs.
- **Notification.** The main view's `notification` is drawn above the page's views
  (`data-cui="card"`), not with them: it isn't the page's content. It is sticky below the header,
  so a long page doesn't scroll it away. Its close button posts the number of the message it
  shows (`NotificationBar.number`): a job's callback can replace the message before the page
  shows the new one, and a close of the old one must not close a message that the user never
  saw. The same message shown again keeps its number. An information fetches the bar again after
  its timeout, as the status bar does.
- **Status bar zones.** The main view draws its `StatusZones` beside the status bar's footer, in a
  line that holds both (`data-cui="status_line"`), not in the footer. A message, and its fetch
  after the timeout, swap the footer alone: a swap of the zones would restart the animation of a
  progress bar of unknown length. The footer is a live region (`aria-live`), so a screen reader
  would also read out a duration in it at each change.
- **Icons.** An action's `icon` is a file path, as Qt reads it: `icons.py` serves the file at
  `/_composeui/icon/<digest><suffix>`, an address naming its content, cached for good. Only
  image files that a view has named are served, and `icon` is never loaded from a study, so no
  request can name a file. An SVG is drawn as a CSS mask in the text's color, so it follows the
  theme like the built-in New, Open, and Save icons. Another image shows as it is.
- **Images.** An `ImageView` has its own route, `/_composeui/widget/{id}/picture`, that answers
  its session only: an image can be private, so it stays out of the process's registry of icons. A
  `data:` address would send it again with each swap. The address names the content by its digest,
  so a browser can keep it, and an older digest answers 404, never another image. The route serves
  only what starts as an image, as an app may set a path that a user typed. `image` is never
  loaded from a study, as `icon` is not.
- **Drawings.** A `DrawingView` is SVG that the server makes from validated shapes, with no
  script. The element keeps the proportions of `bounds`, so a percentage of it places a point.
  Each shape is in a nested `<svg>` with a `viewBox`, which clips it to `bounds`, and its stroke
  does not scale. A text, an arrow head, and a dimension's ticks stand at a percentage and are sized
  in pixels, so they keep their size. They stay outside the nested `<svg>`: a text near the edge
  is not cut. Only the browser knows the scale on the page, so an arrow's line stops inside its head
  by a length computed at the largest size that the view can have. A hatch's `<pattern>` in the
  `viewBox` would scale with the drawing: it is in pixels instead, on a rectangle over the whole
  drawing. A `<clipPath>` in shares of that rectangle (`objectBoundingBox`) cuts it to the shape.
  A `<mask>` that holds the shape in a nested `viewBox` paints about ten times slower.
- **An app's look.** A `WebStyle`'s theme is a stylesheet that `style.py` writes as the server
  starts, served at `/_composeui/style/theme.css` by its digest, as the page's policy refuses a
  `<style>` element. It sets daisyUI's variables under the selectors of ComposeUI's own themes in
  `css/app.css` and loads after it, so it wins by order, not by a new theme name. So the Theme menu,
  the browser's preference and a chart's image (`data-theme="composeui"` in `charts.js`) need no
  change. The app's stylesheets are read and checked once, there too: an `@import` or a `url(...)`
  that the folder doesn't serve stops the server, as the browser would drop it without an error. The
  folder's route serves only stylesheets, fonts and images, never a hidden file or one out of the
  folder. The stylesheets' addresses name no digest, and the route answers `no-cache`: a file edited
  while the server runs shows at the next page, unchecked until the server starts again. Each part
  of the page carries a `data-cui`, its renderer's `_role` for a widget, set by
  [`_root_attributes`](web-backend.md#requests-and-updates): the hooks that an app's stylesheet
  selects, which stay when the classes change. The contrast check judges only the pairs that a
  palette sets: ComposeUI's own light palette has four pairs below 4.5:1 (secondary, info, success
  and error).
- **By design:** `Menu.is_visible` is ignored (a drop-down is always shown). An action's `data`
  is not displayed. Ctrl shortcuts become Alt+Shift, by the letter typed, or by the key's
  position when it types no letter from A to Z, as with Option on macOS. An unknown
  page address is a 404, not a redirect: browsers ask for addresses of their own, like
  `/favicon.ico`.
