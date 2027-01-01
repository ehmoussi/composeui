# Menus and toolbars

These views give the user actions to run: the menus of the window, a button with a menu,
toolbars, and a ribbon.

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
        self.reset_dimensions.shortcut = "Ctrl+l"


@cui.define_view
class AppMainView(cui.MainView):
    pipe_menu: PipeMenu = cui.child(PipeMenu)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.pipe_menu.reset_dimensions.triggered.connect(self.reset_state)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The open Pipe menu shows Reset Dimensions](../images/guide/pipe-menu-web.png) | ![The Pipe menu has a Reset Dimensions action](../images/guide/pipe-menu-qt.png) | ![The terminal shows the Reset Dimensions shortcut](../images/guide/pipe-menu-textual.png) |

- `triggered` emits when the user picks the entry, or presses its `shortcut`.
- The shortcut of a hidden or disabled entry does nothing. Two entries can share a shortcut
  when only one of them is shown and enabled at a time, such as Run and Stop: it runs that one.
- While the menu is disabled, its entries are disabled too, their shortcuts included.
- A checkable entry (`is_checkable`) changes `is_checked` before `triggered` emits, so the
  callbacks see the new state.

Qt shows the menu in the menu bar of the window, as a `QMenu`. The web shows it as a
drop-down list in the page header. Browsers keep the Ctrl shortcuts, so a shortcut of Ctrl
and a letter or a digit becomes Alt+Shift: Ctrl+l becomes Alt+Shift+L. The web has no
equivalent for other shortcuts, such as Ctrl+Shift+s. Textual has no menu bar: an
entry with a `shortcut` is a key binding, which the footer lists. On Textual, the user
cannot reach an entry without a shortcut. Ctrl+Q quits the app even while its File menu is
disabled.

On the web, a shortcut follows the letter that the user's keyboard types. On macOS, it follows the
position of the key on a QWERTY keyboard, because Option changes the letter typed. On a French Mac,
the user presses the key of Q for Alt+Shift+A.

For an app that runs on the web, avoid Ctrl+r and Ctrl+z. Another program can take a shortcut
before the browser gets it. On Windows, NVIDIA's overlay has the shortcuts Alt+R and Alt+Z. This
overlay can open on Alt+Shift+R too, and possibly on Alt+Shift+Z.

The File menu is built in (see
[The File menu and picking a file](../user-guide/main-view.md#the-file-menu-and-picking-a-file)),
and a [`LanguageMenu`](../user-guide/translation.md) lets the user switch languages, and a
[`ThemeMenu`](../user-guide/apps-look.md#let-the-user-pick-light-or-dark) between light and
dark. In [`src/examples/gallery.py`](../../src/examples/gallery.py), the Messages menu shows a
notification, which its shortcut also shows (Ctrl+N on Qt), or a message in the status bar.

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

| Web | Qt | Textual |
| --- | --- | --- |
| ![More opens Reload original study and Save or load profiles](../images/guide/menu-button-web.png) | ![More opens Reload original study and Save or load profiles, on Qt](../images/guide/menu-button-qt.png) | ![More opens Reload original study and Save or load profiles, in a terminal](../images/guide/menu-button-textual.png) |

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
        self.run.shortcut = "Ctrl+g"


@cui.define_view
class AppMainView(cui.MainView):
    toolbar: RunToolBar = cui.child(RunToolBar)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser header has a Run button](../images/guide/toolbar-web.png) | ![The Qt toolbar has a Run action](../images/guide/toolbar-qt.png) | ![The terminal toolbar shows Run](../images/guide/toolbar-textual.png) |

- A click on an entry triggers its action.
- A checkable entry shows as pressed while it is checked.
- While the toolbar is disabled or hidden, its entries are disabled too, their shortcuts
  included.

Qt docks the toolbar as a `QToolBar`. Textual shows a row of buttons at the top, above the buttons
of a [router](organizing-the-window.md#pages). The web puts its buttons in the page header, before
the menus.

The `icon` of an action is the path of an image file. Qt and the web show it, and a
terminal shows the text. On the web, an SVG icon takes the color of the text (see
[How the web differs from a window](../user-guide/web-backend.md#how-the-web-differs-from-a-window)). The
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
        self.run.shortcut = "Ctrl+g"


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

| Web | Qt | Textual |
| --- | --- | --- |
| ![The open Project menu shows the Study and Geometry headings](../images/guide/ribbon-web.png) | ![The Project tab shows the Study and Geometry groups of large buttons](../images/guide/ribbon-qt.png) | ![The open Project list shows New, Check, a line, and Mesh](../images/guide/ribbon-textual.png) |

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
