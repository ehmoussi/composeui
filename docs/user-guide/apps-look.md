# The app's look

Set the app's colors for every backend, let the user pick light or dark, and style the Qt app and
the web app.

## Give the app its own colors

Give a `Theme` to `run` as `theme` to show the app in your colors on each backend. A `Palette`
holds the colors of the light theme or of the dark theme.

```python
import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        StudioMainView,
        theme=cui.Theme(
            light=cui.Palette(primary="#0b5cad", primary_content="#ffffff", error="#b42318"),
            dark=cui.Palette(primary="#6ea8ff", primary_content="#0a1a2f"),
            font='"Inter", sans-serif',
        ),
    )
```

- **The colors.** Each color is `#rrggbb` or `oklch(L C H)`. A `*_content` color is the text on
  its color, such as a primary button's text on `primary`. `error`, `warning`, `success` and
  `info` color the invalid fields, the danger buttons, the labels of these roles, and the logs.
  On Qt and the web, they color the badges and the marks of the tables and the trees too.
  Each value that you leave out keeps ComposeUI's.
- **Readable colors.** When a palette sets a text color or its background, the two must have a
  contrast of at least 4.5:1, the WCAG AA level for text. If one of the two is left out,
  ComposeUI's color is used for it. A pair below 4.5:1 raises `ValueError` and names the two
  colors.

Each backend shows what it can of the theme:

- **Qt** takes the colors and the font, ComposeUI's Hanken Grotesk when the theme sets none. With
  a theme, it draws the widgets in its Fusion style:
  the native styles of Windows and macOS leave out some of the colors. It takes the dark palette
  when the system's color scheme is dark, else the light one, and changes it when the scheme
  changes, unless the user picks Light or Dark (see
  [Let the user pick light or dark](#let-the-user-pick-light-or-dark)). Error labels use the
  base text color if the error color has too little contrast. Danger buttons use
  `error_content` on `error`, with black or white text if needed for contrast. The window
  takes `base_200`, but nearer `base_content` when `base_200` is too dark for Fusion's
  outlines and too near `base_100` for the fields to stand out, as in ComposeUI's dark
  palette: the drop-down lists, the checkboxes, the progress bars and the sliders would then
  blend in. It stays on `base_200` when `base_100` is nearer `base_content`, and goes no
  further than the text, and each color of a text that reads on `base_200` (`error`,
  `warning`, `success`, `primary`, `secondary`), reads on it at 4.5:1.
- **Qt's corners and borders.** When the theme sets a corner or `border`, Qt takes them too, and
  ComposeUI's web values for the ones left out. `radius_field` rounds the fields, the drop-down
  lists and the buttons, `radius_box` the groups, and `radius_selector` the checkboxes, also
  those of the lists and the tables. A `rem` or an `em` is the size of the app's font. The
  checkboxes are smaller than on the web, and their corners are smaller in proportion. The
  menus and the windows keep square corners. The theme then gives Qt a stylesheet for the whole
  app, and Qt takes about twice as long to make each widget.
- **Textual** takes the colors of each palette as two themes of its own, `app-dark` and `app-light`.
  The app starts in `app-dark`, and the user picks `app-light`, or one of Textual's own themes, in
  the command palette (Ctrl+P). The page and its boxes are on `base_100`, and thin frames in a faint
  `base_content` set the fields, the buttons and the dialogs apart. `base_300` is behind the headers
  of the tables and the `NEUTRAL` frames. The main button has a frame of `primary`, and a danger
  button one of `error`. Textual picks the color of a text on a colored background itself: it reads
  no `*_content` color but `base_content`. It has one surface and no neutral color, so it reads no
  `base_200` or `neutral`. A terminal has no font or corners to change.
- **The web** takes all of the theme, the corners and borders too. See
  [Change the look of the web app](#change-the-look-of-the-web-app).

Without a theme, Qt keeps its native style and colors, and Textual and the web take ComposeUI's
colors. The API reference of [`Theme`](../api/theme.md) describes each field.

## Let the user pick light or dark

A `ThemeMenu` field of the main view lets the user show the app in its light or dark colors, or
in the system's scheme. Its entries are Light, Dark and System, the one shown checked:

```python
import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    theme_menu: cui.ThemeMenu = cui.child(cui.ThemeMenu)


if __name__ == "__main__":
    cui.run(StudioMainView)
```

- **The choice.** `scheme` holds it, a `ColorScheme` of `composeui.core.view`: `LIGHT`, `DARK`,
  or `SYSTEM`, the default. The user's entry sets it, and the app can set it too, for example
  `main_view.theme_menu.scheme = ColorScheme.DARK`.
- **Not study data.** The scheme is not saved, loaded, or reset with the study. The app starts
  in the system's scheme each time.

Each backend shows the choice in its own way:

- **Qt** shows the menu in the menu bar. Light and Dark stay when the system's scheme changes,
  and System follows the system again. With a `Theme`, the app takes the palette of the scheme
  on every platform. Without one, Qt's own widgets take it where the platform lets the app
  choose, as on Windows and macOS, but not on every Linux desktop.
- **Textual** has no menu bar: the user picks a theme in the command palette (Ctrl+P), and
  `scheme` follows it. A `scheme` set by the app shows `app-light` or `app-dark`. A terminal tells
  no scheme of its own: System shows the dark theme, which the app starts in.
- **The web** shows nothing for it: the header always has a Theme menu, and the browser keeps
  the user's choice. A `scheme` set by the app changes nothing there.

| Web | Qt |
| --- | --- |
| ![The browser menu offers Light, Dark and System with System selected](../images/widgets/ThemeMenu-web.png) | ![The menu offers Light, Dark and System with System selected](../images/widgets/ThemeMenu-qt.png) |

## Change the look of the Qt app

Give the rest of the Qt app's look to `run` as a `QtStyle`: its `stylesheets` add Qt style
sheet (QSS) rules of your own, from a `folder` that holds them with their fonts and images.
Textual and the web ignore the `QtStyle`. The colors, the corners and the font of every backend
stay in the `theme` (see [Give the app its own colors](#give-the-app-its-own-colors)).

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        StudioMainView,
        theme=cui.Theme(radius_field="0.25rem", font='"Inter", sans-serif'),
        qt_style=cui.QtStyle(folder=Path("style"), stylesheets=("studio.qss",)),
    )
```

with `style/studio.qss`:

```css
QPushButton { padding: 6px 16px; font-weight: bold; }
QLineEdit { background-image: url("images/field.png"); }
```

- **The stylesheets.** Qt takes them after the theme's stylesheet, in their order, so their
  rules win. They select the widgets by their Qt class, such as `QPushButton`, and a frame of
  a `Tone` by its tone, such as `QGroupBox[cuiTone="error"]`. A widget's own stylesheet still
  wins over them: an invalid field and a danger button keep the theme's error color. A color
  that they give to a widget wins over the color that ComposeUI gives to it through the
  palette, such as a caption's muted text.
- **The color scheme.** Qt reads a `palette(...)` color, such as `palette(highlight)`, once.
  So the app sets its stylesheets again when the system's color scheme changes, and a
  `palette(...)` color follows the light or the dark palette.
- **The files of the folder.** A stylesheet names an image of the folder by its path from the
  stylesheet's own folder, such as `url("images/field.png")`. Qt would read a relative path
  from the folder where the app runs, so the app gives Qt the image's full path. The app loads
  each `.ttf` and `.otf` font file of the folder before it starts, for a `font-family` rule or
  the theme's `font`. It loads no hidden file.
- **The checks at start.** Qt leaves out what it can't load without a message. So the app
  refuses to start when a stylesheet or a font file is missing or broken, when a stylesheet
  uses `@import`, or when it names in `url(...)` an address, a full path, or a file out of
  the folder. List each stylesheet in `stylesheets` instead of importing it.
- **A change of the stylesheets.** The app reads them as it starts. With `--reload`, it reads
  them again when a Python file changes, and starts in a new process if they changed.
- **The cost.** With a stylesheet for the whole app, Qt takes about twice as long to make each
  widget, as with a theme's corners.

A `QtApplication` or a `QtModelApplication` takes the style as `style=`. The API reference of
[`QtStyle`](../api/qtstyle.md) describes each field.

## Change the look of the web app

The web app takes the colors and the font of the app's `theme` (see
[Give the app its own colors](#give-the-app-its-own-colors)), and the corners and the borders
too. Give the rest of its look to `run` as a `WebStyle`: its `stylesheets` add CSS rules of
your own, from a `folder` that holds them with their fonts and images. Qt and Textual ignore
the `WebStyle`.

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        StudioMainView,
        theme=cui.Theme(
            light=cui.Palette(primary="#0b5cad", primary_content="#ffffff"),
            dark=cui.Palette(primary="#6ea8ff", primary_content="#0a1a2f"),
            radius_field="0.125rem",
            radius_box="0.25rem",
            font='"Inter", sans-serif',
        ),
        web_style=cui.WebStyle(folder=Path("style"), stylesheets=("studio.css",)),
    )
```

- **The theme.** The header's Theme menu still picks Light, Dark, or the browser's preference,
  and the charts take their colors from the theme. A theme for the web only goes in
  `WebStyle(theme=...)`, which Qt and Textual ignore. If you pass `theme` to `run`, leave
  the theme in `WebStyle` at its default. A customized theme in both places raises
  `ValueError`.
- **The stylesheets.** The page loads them after ComposeUI's stylesheet and the theme, in their
  order, so their rules win. The server serves `folder` at `/_composeui/style/files/`. A
  stylesheet names a font or an image of the folder by its relative path, such as
  `url("fonts/inter.woff2")` in an `@font-face` rule. The server serves no hidden file, no file
  outside the folder, and only stylesheets, fonts, and images.
- **The checks at start.** The page loads the files of a stylesheet only from the folder. So the
  server refuses to start when a stylesheet is missing, uses `@import`, or names in `url(...)` an
  address or a file that the folder doesn't serve. It refuses the address even if the app agreed to
  it for a widget. List each stylesheet in `stylesheets`
  instead of importing it. A stylesheet that you edit while the server runs shows at the next
  page load, and the server checks it again when it starts again.
- **The parts to select.** Select a part of the page by its `data-cui` attribute, such as
  `[data-cui="header"] { border-bottom-width: 4px; }`. ComposeUI keeps these attributes. Its
  classes and the rest of its markup are not part of the API.
- **The speed of the page.** After `:has()`, name the part that the rule styles, by its `data-cui`
  or another attribute. In Chrome and Edge, a rule such as `[data-cui="card"]:has(:checked) *` makes
  the browser compute the style of the whole page again each time the page adds or removes an
  element. Write `[data-cui="card"]:has(:checked) [data-cui="chart"]` instead. A `div` or a `span`
  names too little: most of the page is made of them. Name a part that
  the page has few of: the browser computes the style of each part that has the name, such as each
  field for `input`. A rule that has `:has()` and `::placeholder` slows the page in the same way.
  With a rule such as `* + *`, the browser computes the style of all that is around the element:
  write `:not(:first-child)` instead.

These are the parts that carry a `data-cui`:

| `data-cui` | Part of the page |
| --- | --- |
| `header` | The header, with the brand, the pages' tabs, the toolbars, and the menus |
| `brand` | The app's icon and title, in the header |
| `page_tabs` | The tabs of the router's pages, in the header |
| `page_list` | The list of the router's pages, at the top of the sidebar, with `PageNavigation.SIDE_LIST` |
| `page_bars` | The rows below the header, of the [pages inside the page shown](../widgets/organizing-the-window.md#pages-inside-a-page); empty for a page without any |
| `inner_page_tabs` | A row of tabs in `page_bars`, for each router inside the page shown |
| `page_trail` | The breadcrumb in `page_bars`, in place of the rows of tabs |
| `sidebar` | The sidebar |
| `content` | The page's column, under the header |
| `card` | The page's views, in the column, on the page itself: it has no box of its own |
| `status_line` | The line of the status bar and its zones, at the bottom, when the main view has a `StatusZones` |
| `row` | A form row, in a form or alone: its label, its field, and its message |
| `reloaded` | What the page says after a reload, such as "Your session ended" |
| `connection` | The notice that the server doesn't answer, that the page may be out of date, or that an action didn't reach the server |
| The kind of widget | Each widget, such as `button`, `input`, `combobox`, `form`, `group_form`, `table`, `chart`, or `tabs` |

A button also has a `data-variant` that gives its `variant`: `primary`, `secondary`, or
`danger`. A frame of a `Tone` has a `data-cui-tone` that gives its tone, such as `error`, and a
frame with `card=True` has a `data-cui-card`.

A `WebApplication` or a `WebModelApplication` takes the style as `style=`. The API reference of
[`WebStyle`](../api/webstyle.md) describes each field.
