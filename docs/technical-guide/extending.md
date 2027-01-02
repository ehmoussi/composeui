# Extend ComposeUI

This page explains how to add a widget or a backend to ComposeUI, how an app gives a view its own
Qt and Textual widgets, and how a package outside ComposeUI adds a widget or a backend.

## Add a widget

1. Define the view in the module of its family in `core/_views/`, and add it to the imports and
   the `__all__` of `core/view.py`. See [Views and renderers](architecture.md#views-and-renderers).
   Set its `_renderer_key` and give it a class docstring: the
   [widget catalog](docs-site-ci-and-releases.md#documentation-site) shows its first paragraph.
   A view that adds fields to another view of ComposeUI sets the same `_renderer_key` again.
   Without it, a handler that a backend forgot raises no error.

   The examples below show only parts of `LabelView` and its Qt renderer. They omit imports,
   style handling, and line wrapping.

   ```python
   @define_view
   class LabelView(LabelMixin, View):
       """A label that shows text."""

       _renderer_key = "label"
   ```

2. In each backend, add a renderer and its `RENDERERS` entry (`"label": QtLabelRenderer`).
   Put it in its family's module in the backend's `_renderers/` package, and its entry in
   that backend's `renderers.py`.
   The renderer registers a handler per view attribute in `__init__`, and creates its rendered
   object in `render`. After `__init__`, `_refresh_dispatcher` is read-only:

   ```python
   class QtLabelRenderer(QtWidgetRenderer[LabelViewLike, QLabel]):
       def __init__(self, view: LabelViewLike) -> None:
           super().__init__(view)
           self._refresh_dispatcher.update(
               {
                   "text": self._refresh_text,
               }
           )

       @override
       def render(self) -> None:
           if self._rendered_object is None:
               self._rendered_object = plain_label()
               self.refresh()

       @staticmethod
       def _refresh_text(_view: LabelViewLike, rendered_object: QLabel, value: str) -> None:
           rendered_object.setText(value)
   ```

   `plain_label()` tells Qt to display text as plain text, not as rich text. A button, a check
   box, a menu, an action, a tab or a group box takes its text through `plain_title(...)`, so that
   Qt shows the `&` of "R&D". See the
   implementations for [Qt](../../src/composeui/qtcore/_renderers/content.py),
   [Textual](../../src/composeui/textualcore/_renderers/content.py), and
   [the web](../../src/composeui/webcore/_renderers/content.py).

   When the user can change the widget, `render` also connects the widget's signal to a method.
   The method sets the view attribute inside `stop_refresh()`, as `QtSliderRenderer` does for the
   value of a slider, through `take_value`. For a text being typed, it uses `taking_text()`, as
   `QtInputRenderer` does (see [Views and renderers](architecture.md#views-and-renderers)). A Qt
   renderer connects a widget's signal with `self._connect(widget.signal, method, ...)`, and a
   view's signal with `self._relay(...)`, not with a bare `connect`.

   A web renderer has no widget to keep. It renders its fragment in `to_html`, and applies the
   browser's events to the view in `dispatch`. Its handlers mark it dirty (`_mark_dirty`). See
   [A button click on the web](web-backend.md#a-button-click-on-the-web). Put it in the module of
   its family in `webcore/_renderers/`, or in a new module for a new family, and its entry in
   `webcore/renderers.py`, not in `webrenderer.py` (see
   [Requests and updates](web-backend.md#requests-and-updates)). Its `_role` ends the id of the
   widget's element, and is in the address that its events post to: write it with letters, digits,
   hyphens and underscores, such as `"gauge"`.

   The session frees a web renderer when the user leaves its page for enough other pages, and makes
   a new one from the view when the page shows again
   ([Pages freed and built again](web-pages-and-header.md#pages-freed-and-built-again)). So keep
   what the widget shows in the view. When the renderer holds something that the view doesn't,
   return it from `kept_state`, and take it back in `restore_state`. Do it in these cases only:

   - **The user would lose it,** such as a text being written or a list being browsed.
   - **The browser keeps something by it,** such as the number of a chart's region.
   - **It is a result long to make again.** Measure how long the page takes to show without it.

   The view can change while it has no renderer. `restore_state` drops what no longer fits it, such
   as a cell being edited once the rows changed. What `kept_state` returns stays in the memory of
   each session until the page shows again: measure its size, and return `None` when there is
   nothing to keep. Never put the renderer itself in it, nor a method of it. When `kept_state`
   raises, the server logs the error, and the widget comes back without its state.

3. Add tests for each backend that exercise the real rendered widgets. Put them in the module
   of the widget's family in `tests/qtcore/`, `tests/textualcore/` and `tests/webcore/`. See
   [Where a test goes](development.md#where-a-test-goes). For example,
   `test_a_label_s_role_sets_its_look_and_body_takes_it_back` in
   [`tests/qtcore/test_content.py`](../../tests/qtcore/test_content.py) checks that changing a
   label's `role` changes the widget's font and color. A rule that every backend follows, such as "a
   field reports the user's text, not the text code sets", goes once in `tests/contracts/` instead.
   For a new view, add an action that works it to the module of its family in
   `tests/contracts/driver/`, its key to that module's `VIEWS`, and the action to each backend's
   driver. `tests/contracts/test_driver.py` fails for a view in no `VIEWS`. A run of all the shared
   tests fails for a view in a `VIEWS` that no test works (`tests/contracts/worked_views.py`).
   A new family needs a module in each package, and its class among the bases of the drivers.
4. Document the widget in its page of [Widgets](../widgets.md), or of the
   [user guide](../user-guide.md) when a page there owns its topic: the form and its basic fields,
   a layout, a part of the main view, the language or theme menu.
   Add its section to `docs/_ext/widgetguide.py`, which the catalog links to, and its card to the
   [widget gallery](../examples-guide.md#widget-gallery), from which `make widget-screenshots`
   takes its screenshot. Add a line under "Unreleased" in [`CHANGELOG.md`](../../CHANGELOG.md),
   and add it to the summary of its page in `docs/_site/llms.txt`. Delete its item in
   [`ROADMAP.md`](../../ROADMAP.md). When an example app uses the widget, update the
   [examples guide](../examples-guide.md) too.

## Give a view your own Qt and Textual widgets

An app can show a view with its own Qt or Textual widget, without a package to install. Name the
renderer classes in `define_view`, in `my_app/angle.py`:

```python
import attrs

import composeui as cui


@cui.define_view(
    renderer_key="my_app.angle",
    qt="my_app.qt_widgets:QtAngle",
    textual="my_app.textual_widgets:TextualAngle",
)
class AngleView(cui.View):
    """An angle in degrees that the user turns."""

    value: int = 0
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)
```

Each string names a module, then a class in it, with a colon between them. ComposeUI imports the
module only when the app runs on that backend, so the web app needs no Qt. Keep the renderers out of
the module that defines the view, and out of the script that starts the app.

For a [backend that a package adds](#add-a-backend-from-another-package), name the class in
`others`, by the name that `--backend` takes: `others={"tk": "my_app.tk_widgets:TkAngle"}`. A wrong
name, such as `tkk`, raises no error, as the backend may not be installed. On Tk, the view then
shows as if you named no class for it, and a warning in the log gives the wrong name.

The `renderer_key` is a name that you choose, with a dot in it. Two views can't give different
classes for one key: a subclass with a class of its own takes a new key.

A Qt renderer makes the widget in `render`. Its handlers show the view's fields, and `_connect`
sends the user's changes to the view. In `my_app/qt_widgets.py`:

```python
from qtpy.QtWidgets import QDial
from typing_extensions import override

from composeui.qtcore.qtrenderer import QtWidgetRenderer
from my_app.angle import AngleView


class QtAngle(QtWidgetRenderer[AngleView, QDial]):
    def __init__(self, view: AngleView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDial()
            self._rendered_object.setRange(0, 360)
            self._connect(self._rendered_object.valueChanged, self._update_value)
            self.refresh()

    @staticmethod
    def _refresh_value(_view: AngleView, dial: QDial, value: int) -> None:
        dial.setValue(value)

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
        self._view.value_changed.emit(self._view.value)
```

This Textual widget emits a signal of its own, `turned`, which the renderer connects. In
`my_app/textual_widgets.py`:

```python
from textual.binding import Binding
from textual.widgets import Static
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from my_app.angle import AngleView


class AngleWidget(Static, can_focus=True):
    """An angle that the left and right keys turn."""

    BINDINGS = [Binding("left", "turn(-5)", "Less"), Binding("right", "turn(5)", "More")]

    def __init__(self) -> None:
        super().__init__()
        self.angle = 0
        self.turned: Signal[int] = Signal()

    def show(self, angle: int) -> None:
        self.angle = angle
        self.update(f"< {angle}° >")

    def action_turn(self, step: int) -> None:
        self.show(min(max(self.angle + step, 0), 360))
        self.turned.emit(self.angle)


class TextualAngle(TextualWidgetRenderer[AngleView, AngleWidget]):
    def __init__(self, view: AngleView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = AngleWidget()
            self._rendered_object.turned.connect(self._update_value)

    @staticmethod
    def _refresh_value(_view: AngleView, widget: AngleWidget, value: int) -> None:
        widget.show(value)

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
        self._view.value_changed.emit(self._view.value)
```

Show the view in the main view of a script, such as `my_app/app.py`. Start it from the folder that
holds `my_app`, with `python -m my_app.app --backend qt`, so that Python finds the modules.

- **A class for the web too.** `web="my_app.web_widgets:WebAngle"` names a web renderer class, such
  as the one of [Add scripts to a web renderer](#add-scripts-to-a-web-renderer), without its
  `RENDERERS`. For most widgets, give a `WebWidget` with a script instead (see
  [Writing a JavaScript widget](../user-guide/javascript-widgets.md)).
- **The view that yours subclasses.** On a backend that you give no class for, a subclass of
  `SliderView` shows as a slider. A direct subclass of `View` doesn't show there, and the log has a
  warning. Your class comes before the renderer of an installed package.
- **What a subclass adds for Qt stays on the server.** When a script draws your view on the web, a
  subclass with a `renderer_key` of its own can add fields for its Qt or Textual widget. The page
  doesn't get them, also in a class below that takes the script's key again. To give one to the
  script, declare the field again in that class. A class below with a script of its own gives it all
  the fields.
- **The field of a form row.** Subclass a form row, such as `FormSliderView`: your widget replaces
  its field, and ComposeUI still shows the label and the error.
- **A handler for each field that changes.** Without one, the field raises
  `MissingRefreshAttributeFunctionError`, also a field of the view that yours subclasses, such as
  the `maximum` of a `SliderView`. In two cases, nothing raises and the widget keeps the old value:
  a field that you add to such a view, and any field of a form row.
- **OpenGL and slow imports, on Qt.** A Qt app imports the module as it starts, also for a view on a
  page that the user never opens. The rules on OpenGL and on slow libraries of
  [a package](#add-a-widget-from-another-package) apply to your class too.
- **Wrong names.** `define_view` raises `ValueError` for a string that doesn't name a module and a
  class. A module or a class that can't be imported raises `ImportError`, with the name of the view,
  once the view shows or `renders` checks it.

Follow the [rules for a widget of your own](#rules-for-a-widget-of-your-own) too.

### Put views in a widget of your own

On the web, a script can place views of ComposeUI, without a renderer class: see
[Put views of ComposeUI in the widget](../user-guide/javascript-widgets.md#put-views-of-composeui-in-the-widget).
Write a web renderer class when the server must write the HTML around the views. This one writes
each view in a card. Give `web="my_app.web_widgets:WebCards"` to the `define_view` of a subclass of
`VerticalView`, which Qt and Textual show as a column:

```python
from __future__ import annotations

from markupsafe import Markup

import composeui as cui
from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer


class WebCards(WebRenderer[cui.VerticalView]):
    _role = "cards"

    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    def to_html(self, *, oob: bool = False) -> Markup:
        renderers = [view.renderer for view in self._view.children_views]
        cards = [
            Html("<section>{}</section>").format(renderer.to_html())
            for renderer in renderers
            # the page draws a dialog itself
            if isinstance(renderer, WebRenderer) and not renderer.is_drawn_apart
        ]
        return Html("<div {}>{}</div>").format(
            self._root_attributes(oob=oob), Markup("").join(cards)
        )
```

- **Call `_adopt` in `render`.** The views are then disabled and hidden with the widget.
- **An answer that changes the widget brings every view in it.** What the user did there and that
  Python doesn't know, such as a scroll, is lost.
- **Put a form row in a form.** A form row alone, such as `FormInputView`, has several renderers, so
  it has no card here. A `FormView` that holds it has one.

## Rules for a widget of your own

These rules hold for the renderers of an app and of a package, on Qt and Textual. On the web, a
renderer writes HTML from the view, so only the rules on a refused and on a converted value apply.

### Show the value that code sets

A view's signals report the user's changes only, on every backend. While a renderer shows a value
that code set, ComposeUI keeps your widget from reporting it:

- **On Qt,** the widget's own signals are blocked. The signals of a widget inside it still reach the
  slots of your widget, but not the methods connected with `_connect`. With Qt's own `connect`, your
  renderer would take the value for the user's.
- **On Textual,** the messages that the class of the widget and its bases define are blocked, such
  as `Input.Changed`, and those of the widgets inside it. A widget of Textual still hears its own
  parts, as a `RadioSet` its buttons.

So your widget can miss its own change. When it shows the value in a second place, set both in the
method that shows the value, and where the widget takes the user's change: the view doesn't show
that value back. This Textual widget holds a field and a label. Its renderer is `TextualAngle`
above, with `submitted` in place of `turned`, and `int(text)` inside `stop_refresh()`:

```python
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Input, Static

import composeui as cui


class AngleField(Horizontal):
    """An angle typed in a field, with its unit in a label beside it."""

    DEFAULT_CSS = """
    AngleField { height: auto; }
    AngleField Input {
        width: 1fr; padding: 0 1; border: round $frame; background: transparent;
    }
    AngleField Input:focus { border: round $foreground; }
    AngleField Static { width: auto; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.field = Input()
        self.label = Static(markup=False)
        self.submitted: cui.Signal[str] = cui.Signal()

    def compose(self) -> ComposeResult:
        yield self.field
        yield self.label

    def show(self, angle: int) -> None:
        self.field.value = str(angle)
        self.label.update(f"{angle}°")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.label.update(f"{event.value}°")
        self.submitted.emit(event.value)
```

- **Use the value that the handler gets.** `_refresh_value(view, widget, value)` runs before the
  view holds the new value: `view.value` is still the old one, and the screen would show it.
- **Show the selection again after new rows.** When the app gives other rows, the view still holds
  the selection, and doesn't send it again. A widget that makes its rows again forgets which ones
  were selected, as `QListWidget.clear()` does. Select them in the method that shows the rows.
- **Don't emit a composeui `Signal` from the method that shows the value,** such as `submitted`
  above: it is not blocked.
- **A report that comes later counts as the user's,** such as one that your widget sends from a
  timer. Stop the timer in the method that shows the value.
- **On Textual, mount a field inside `prevent`.** A field that the method itself mounts reports its
  first text: write `with self.prevent(Input.Changed): self.mount(Input(text))`.
- **On Textual, a `Static` reads `[...]` in a text as markup.** A text such as "[/x]" stops the app.
  Give it `markup=False`, as above.
- **On Textual, frame a field of your own.** The fields of ComposeUI have a thin frame of `$frame`,
  a color that ComposeUI adds to every theme. A plain `Input` keeps Textual's gray block: give it
  the border and the background above. The buttons take their frame without it.

### Take the user's change

- **A value that the view refuses.** Give the limits to the field, such as
  `value: int = attrs.field(default=0, validator=attrs.validators.le(360))`. When the user passes
  one, the widget shows the view's value again, the log has the error, and no callback runs. This
  needs a renderer that sets the field inside `stop_refresh()`, or `giving_back()` when the widget
  must also show the view's new value, as on the web. Read the user's text before `giving_back()`:
  it gives back only what a field refuses, not the error of `int(text)`. On Qt, connect the widget
  with `_connect`: with Qt's own `connect`, the other slots of the signal still run, so a callback
  can get the refused value, and Qt reports the error. Code that sets such a value gets the
  `ValueError`. Without a validator, a widget with limits of its own can show 360 while the view
  holds 500.
- **A text that the user types.** `stop_refresh()` gives a refused text back at once: with a minimum
  of 10, the user can't type the 2 of 25. Set the field once the edit ends, from Qt's
  `editingFinished` or Textual's `Input.Submitted`. On Textual, `Input.Changed` arrives after the
  key: the field can show another text by then, such as the view's. Skip the message when
  `event.value != self.value`.
- **A value that the view changes.** With a `converter` on the field, the view can hold another
  value than the user's. The widget then shows the view's value. Emit that value too:
  `self._view.value_changed.emit(self._view.value)`. Set a field that holds a list or a dict,
  such as the rows selected, inside `giving_back()`: `stop_refresh()` doesn't show a list or a dict
  that the converter changed.

### The names that you can use

These names are public, also those that start with an underscore, which a subclass uses. A release
that changes one says so in the changelog. Every other name of a backend's modules can change in any
release, without a word there.

| From | Names |
| --- | --- |
| `Renderer`, the base of the three classes below | `_view`, `_rendered_object`, `_refresh_dispatcher`, `render`, `refresh`, `stop_refresh`, `giving_back` |
| `composeui.qtcore.qtrenderer.QtWidgetRenderer` | `_connect`, `qt_object`, `needs_opengl` |
| `composeui.textualcore.textualrenderer.TextualWidgetRenderer` | `widget` |
| `composeui.webcore.webrenderer.WebRenderer` | `_role`, `_mark_dirty`, `_root_attributes`, `_adopt`, `page_files`, `widget_id`, `is_enabled`, `is_drawn_apart`, `to_html`, `dispatch`, `data_at`, `text_at`, `kept_state`, `restore_state` |

`composeui.webcore` also has `webrenderer.is_index`, `webrenderer.OutdatedDataError`,
`webrenderer.UnknownPlaceError`, `markup.Html` and `pagefiles.WebFiles`. A script can use
`ComposeUI.fetch`, `ComposeUI.loadScenes` and the names of [Show a 3D scene](#show-a-3d-scene),
which are new, and more likely to change than the others.

Before 1.0, a minor version can change these names: pin ComposeUI to one, such as
`composeui>=0.8,<0.9`.

## Add a widget from another package

A package outside ComposeUI can add a view and its renderers without a change to ComposeUI. For
example, a view of CAD files needs a large native library that ComposeUI doesn't install.

1. Define the view with `define_view(renderer_key=...)`. The key starts with the name of the
   package's top-level module and a dot.

   ```python
   @define_view(renderer_key="composeui_cad.geometry")
   class GeometryView(View):
       """A CAD model read from a STEP file."""

       path: Optional[Path] = None
   ```

2. For each backend that shows the view, write a renderer as in
   [Give a view your own Qt and Textual widgets](#give-a-view-your-own-qt-and-textual-widgets), or
   as in [Add scripts to a web renderer](#add-scripts-to-a-web-renderer) for the web. Put it in a
   module that only that backend imports, with a mapping like `RENDERERS`:

   ```python
   RENDERERS = {"composeui_cad.geometry": QtGeometryRenderer}
   ```

3. Declare each mapping with an entry point of the `composeui.renderers` group in the package's
   `pyproject.toml`. The name of the entry point is the backend: `qt`, `textual` or `web`.

   ```toml
   [project.entry-points."composeui.renderers"]
   qt = "composeui_cad.composeui.qt:RENDERERS"
   web = "composeui_cad.composeui.web:RENDERERS"
   ```

[Test your widget](testing-a-widget.md) gives the package ready-made tests, which run on each of
these backends.

The backends then find the view's renderer:

- **ComposeUI's keys first.** A backend looks for a key in its own renderers first, then takes the
  script or the class that the view names. Else it loads the renderers of the package that the key's
  first part names, such as `composeui_cad`.
  A view of ComposeUI never loads a package's renderers.
- **Only the package of the view.** When a package's renderers fail to import, the error stops
  the rendering of its own views and their check by `renders`, not of other views. To make a
  native library optional, the package leaves the key out of its mapping when the library is
  missing: the backend then doesn't show the view, and `renders` returns `False`.
- **A handler for each field of a view with a key.** A field that changes without one raises
  `MissingRefreshAttributeFunctionError`, as for ComposeUI's views. For a field of the view that
  holds data and that no widget shows, set `on_setattr=attrs.setters.NO_OP`:
  `count: int = attrs.field(default=0, on_setattr=attrs.setters.NO_OP)`. The reactive methods
  that read it still run again. A list or a dict in such a field still changes by a new one only.
- **Data in a subclass without a key.** A subclass of the view can add plain fields for its data,
  such as `count: int = 0`, which need no handler. When the renderer must show a field that the
  subclass adds, write its handler, and give the subclass the same `renderer_key`. Without the
  key, a forgotten handler raises no error: the screen keeps the old value.
- **A Qt widget that draws with OpenGL.** Set `needs_opengl = True` on its renderer class. The main
  window then has an OpenGL surface before it shows. Without it, Qt makes the window again when the
  user first opens the page or the tab of the widget: the window disappears and comes back, often
  elsewhere. The default format of Qt's OpenGL widgets is then desktop OpenGL 3.2, core profile, as
  for a mesh. When the widget calls `setFormat`, keep the core profile: macOS can't show a widget of
  another profile in the window.
- **Loaded before the first widget, on Qt.** At its start, a Qt app imports the packages of the
  views that its main view holds, and the modules that these views name with `qt`, also for a page
  that the user never opens. So a package can choose how Qt uses OpenGL as it is imported, such as
  with the environment variable `QT_XCB_GL_INTEGRATION=xcb_egl`, which selects EGL on X11. Qt reads
  this choice only once, before its first OpenGL widget. Two packages that need different choices
  can't work in one app. Import a library that is slow to load, and that doesn't change how Qt
  starts, when the renderer first needs it.
- **Too late for a view that comes after the start.** The app imports the package of a view built
  later, such as an item that the user adds to a list, only then. With `--reload`, a view of a new
  package in the changed code comes after the start too. If a mesh was already shown, the package's
  choice then has no effect: start the app again.
- **Loaded again for each lookup.** The backend finds the entry points once, but it loads the
  package's renderers again for each lookup. So a reload shows a package installed from the
  program's folder as changed.
- **A partial package.** A backend that no package gives the key to doesn't show the view, as
  Textual doesn't show a `MapView`. `renders` tells the app. A view with a script or a class of its
  own, and a form row, show as the view that they subclass instead, if any. For a row without
  either, the log has a warning.
- **Refused keys.** When the backend loads a package's renderers, it raises `ValueError` for a
  key that ComposeUI has, for a key that doesn't start with the name of the entry point's
  top-level module, and for a key that two distributions add. Only the first copy of a
  distribution on the path counts, as for an import.
- **A script of its own on the web, without a web renderer.** Give the view's script to
  `define_view(web=WebWidget(...))`, and leave out the `web` entry point (see
  [Writing a JavaScript widget](../user-guide/javascript-widgets.md)). The script comes before a web
  renderer of the same key. On Qt and Textual, the package's renderer comes before
  the one of the view that the class subclasses. As the fields that the class adds are then data, a
  forgotten handler raises no error.
- **Scripts and stylesheets for a web renderer.** The class names them in `page_files`. See
  [Add scripts to a web renderer](#add-scripts-to-a-web-renderer).
- **No `hx-sync` on a control that acts.** The page sends each `hx-post` at once, and the server
  handles them in the order of the user's clicks. With `hx-sync="this:queue all"`, a button holds a
  click until the answer to the one before it. A click elsewhere, such as on a table's row,
  overtakes it, and the button acts on another row than the one that the user chose. Keep
  `hx-sync="this:queue last"` for a value of which only the last one counts, such as a search.
- **The same rules for the values,** and the same public names, as for a widget of an app: see
  [Rules for a widget of your own](#rules-for-a-widget-of-your-own).

### Move a web renderer to htmx 4

The page used htmx 2 before. Besides
[what htmx 4 changes](https://four.htmx.org/docs/#migrating-from-htmx-2x-to-4x), ComposeUI's page
has its own rules:

- **Write `hx-post`, not `data-hx-post`.** The page reads no `data-hx-` attribute.
- **Give each element that sends a request its own `hx-swap`,** such as `hx-swap="none"`. It no
  longer takes the one of an element around it, and an empty answer would empty it.
- **Put a part of a table in an `<hx-partial>`.** A `<tr>`, `<tbody>` or `<td>` that replaces
  another goes in `<hx-partial hx-target="#its-id" hx-swap="outerHTML">`, not in a `<template>`.
- **Name only elements that the page has.** An `hx-swap-oob` fragment can't name an element that
  the same answer adds: htmx drops it without a word.
- **Listen to `ComposeUI.BEFORE_PART`** in place of `htmx:oobBeforeSwap`. The document gets this
  event for each fragment, and `preventDefault` refuses it.
- **Read the request in `event.detail.ctx.xhr`,** not in `event.detail.xhr`.
- **Listen on the document for what comes after `htmx:config:request`.** For a post, the events of
  the request, such as `htmx:before:request` and `htmx:finally:request`, go to the document, not to
  your element, which is in `event.detail.ctx.element`. The attributes `hx-indicator`,
  `hx-disable` and `hx-status:` do nothing on it, and the event `htmx:abort` stops nothing. An
  element with an `hx-sync` of its own works as in htmx.
- **A container posts its own values only.** To post a field, put the `hx-post` on the field, or on
  an element without fields whose `hx-include` names it. A container with an `hx-include` posts all
  its fields, a password included.
- **A filter in `hx-trigger` sends nothing.** Before, htmx sent the request at each event.

### Add scripts to a web renderer

For most widgets, a script with `define_view(web=WebWidget(...))` is enough, and its contract is
smaller (see [Writing a JavaScript widget](../user-guide/javascript-widgets.md)). Write a web
renderer when the server must write the widget's HTML, or answer events of its own.

The renderer names its files in `page_files`. This one shows a knob that a click turns. The example
is in one block to be short. In a package, put the view in its own module, and the renderer and
`RENDERERS` in the module that the `web` entry point names. Then an app without the `web` extra can
import the view.

```python
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import attrs
from markupsafe import Markup

import composeui as cui
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webrenderer import WebRenderer, is_index


@cui.define_view(renderer_key="acme_knob.knob")
class KnobView(cui.View):
    """A knob that the user turns to pick a number, up to 10."""

    value: int = attrs.field(default=0, validator=attrs.validators.le(10))
    turned: cui.Signal[int] = attrs.field(factory=cui.Signal)


class KnobRenderer(WebRenderer[KnobView]):
    _role = "knob"
    page_files = WebFiles(
        folder=Path(__file__).parent / "static",
        scripts=("knob.js",),
        stylesheets=("knob.css",),
    )

    def __init__(self, view: KnobView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"value": self._mark_dirty})

    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            '<div {}><acme-knob><input type="hidden" name="value" value="{}"'
            ' hx-post="/_composeui/widget/{}" hx-trigger="knob-moved"'
            ' data-post-event hx-swap="none"{}></acme-knob></div>'
        ).format(
            self._root_attributes(oob=oob),
            self._view.value,
            self.widget_id,
            Markup("" if self.is_enabled else " disabled"),
        )

    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        value = form.get("value", "")
        if event != "knob-moved" or not is_index(value):
            super().dispatch(event, form)  # refuses the post
        with self.giving_back():
            self._view.value = int(value)
        self._view.turned.emit(self._view.value)


RENDERERS = {"acme_knob.knob": KnobRenderer}
```

Its script, `static/knob.js`, defines the element `<acme-knob>`:

```javascript
/* static/knob.js */
customElements.define("acme-knob", class extends HTMLElement {
  connectedCallback() {
    const input = this.querySelector("input");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn";
    button.id = this.parentElement.id + "-button";
    button.disabled = input.disabled;
    button.textContent = input.value;
    button.onclick = () => {
      input.value = Number(input.value) + 1;
      input.dispatchEvent(new Event("knob-moved"));
    };
    this.append(button);
  }
});
```

Its stylesheet, `static/knob.css`, gives it a shape:

```css
/* static/knob.css */
acme-knob .btn { border-radius: 50%; width: 4rem; height: 4rem; }
```

- **The page loads the files itself,** when it shows the first widget that needs them, and once for
  all of them: the stylesheets, then the scripts in their order. A script is a JavaScript module.
- **Write the root tag with `_root_attributes`.** It names the files to the page. Use a tag that can
  hold others, such as `<div>`: a message takes the place of its content when a script doesn't load.
  Put each text in a tag of its own: the page can't hide a text directly in the root.
- **Use a custom element.** Each answer that changes the widget replaces its HTML, also what the
  script drew there. The browser then calls `connectedCallback` for the new element, and
  `disconnectedCallback` for the old one. Code that runs once, as the page loads, misses the new
  HTML.
- **Give an id to what takes the focus.** The answer to a key press replaces the button too. The
  page gives the focus back to the element of the same id.
- **Show a disabled view as disabled.** `is_enabled` also counts the containers around the view. The
  server refuses the events of a disabled view.
- **Name only the first script when the scripts import each other.** The scripts of the list share
  what they define through custom elements or `window`.
- **`data-post-event` posts the event's name,** here `knob-moved`, which `dispatch` gets.
- **Check what the browser sends.** The user can post any text: here, `dispatch` refuses what isn't
  a whole number.
- **Set the view inside `giving_back()`.** After 10, the view refuses the next number, and the
  answer brings the knob back to 10. Without the block, the server answers with an error.
- **Anyone who reaches the server can read the scripts, styles, JSON, fonts and images of
  `folder`.** Keep nothing else in it, and include it in the wheel.

The page runs no code written in the HTML. The security policy refuses inline scripts, handlers and
`<style>` elements. The page lets htmx evaluate no code, also when the app agrees to `eval`. The
browser's console shows an error. Put the code in the script instead:

| In the HTML | Instead |
| --- | --- |
| `<script>`, with code or a `src` | Put the code in `knob.js`, or name the file in `scripts`. |
| `onclick="..."`, `hx-on:click="..."` | Listen in `connectedCallback`, as above. |
| `hx-vals="js:..."` | Set the value of a hidden `<input>` before the event. |
| A filter in `hx-trigger`, such as `click[ctrlKey]` | Test it in the script, then dispatch an event of your own. |
| `<style>` | Put the rules in `knob.css`. A `style="..."` attribute works. |

With `js:`, htmx still sends the request, without the values. With a filter, it sends nothing.

When the script needs more, such as images of another site, give `needs` to `WebFiles`, as for a
[`WebWidget`](../user-guide/javascript-widgets.md#ask-for-what-the-page-refuses):

```python
page_files = WebFiles(
    folder=Path(__file__).parent / "static",
    scripts=("knob.js",),
    needs=cui.PageNeeds(images_from=["https://images.acme.com"]),
)
```

The app agrees with the same `PageNeeds` in `WebSettings(page_needs=...)`. Until then, a message
takes the widget's place, the server refuses its events, and the log gives the line to write. The
agreement opens the policy of the whole page, not of the widget alone.

### Show a 3D scene

On the web, the script of a web renderer can draw in 3D with the scenes that draw `MeshView`. It
gives the points, the faces and the lines. The scene brings the camera, the user's gestures, the
text at the mouse and the saved image. The page loads the 3D scripts at the first call only.

This view shows a box, and says which side the user clicks:

```python
from __future__ import annotations

import struct
from collections.abc import Callable, Mapping
from itertools import product
from pathlib import Path
from typing import Optional

import attrs
from markupsafe import Markup

import composeui as cui
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webrenderer import OutdatedDataError, WebRenderer, is_index


@cui.define_view(renderer_key="acme_box.box")
class BoxView(cui.View):
    """A box in 3D, whose sides the user clicks."""

    height: float = 1.0
    side_clicked: cui.Signal[int] = attrs.field(factory=cui.Signal)


def box_points(height: float) -> bytes:
    """Get x, y and z of the eight corners, as 32-bit floats."""
    corners = product((0.0, 1.0), (0.0, 1.0), (0.0, height))
    return b"".join(struct.pack("<3f", *corner) for corner in corners)


class BoxRenderer(WebRenderer[BoxView]):
    _role = "box"
    page_files = WebFiles(folder=Path(__file__).parent / "static", scripts=("box.js",))

    def __init__(self, view: BoxView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"height": self._mark_dirty})

    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            '<div {}><acme-box class="bg-base-100" data-version="{}" tabindex="0"'
            ' role="region" aria-label="Box"'
            ' style="display: block; position: relative; height: 24rem">'
            '<input type="hidden" name="side"'
            ' hx-post="/_composeui/widget/{}" hx-trigger="side-clicked" data-post-event'
            ' hx-swap="none"></acme-box></div>'
        ).format(self._root_attributes(oob=oob), self._view.height, self.widget_id)

    def data_at(self, name: str, version: str) -> Optional[Callable[[], bytes]]:
        if name != "points":
            return None
        height = self._view.height
        if version != str(height):
            raise OutdatedDataError
        return lambda: box_points(height)

    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        side = form.get("side", "")
        if event != "side-clicked" or not is_index(side) or int(side) > 5:
            super().dispatch(event, form)  # refuses the post
        self._view.side_clicked.emit(int(side))


RENDERERS = {"acme_box.box": BoxRenderer}
```

Its script, `static/box.js`, reads the points and fills the scene:

```javascript
/* static/box.js */
const { ComposeUI } = window;
// two triangles per side, by the places of their corners
const SIDES = new Uint32Array([
  0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1,
  2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3,
]);
const EDGES = new Uint32Array([
  0, 1, 2, 3, 4, 5, 6, 7, 0, 2, 1, 3, 4, 6, 5, 7, 0, 4, 1, 5, 2, 6, 3, 7,
]);

customElements.define("acme-box", class extends HTMLElement {
  connectedCallback() {
    this.show().catch((error) => { this.append(error.message); });
  }

  disconnectedCallback() {
    this.scene?.remove();
  }

  async show() {
    const scenes = await ComposeUI.loadScenes();
    const answer = await ComposeUI.fetch(
      "/_composeui/widget/" + this.parentElement.id + "/data/points?version=" +
        encodeURIComponent(this.dataset.version));
    // 200 alone has the points: with 204, the next answer shows the new version
    if (answer.status !== 200) return;
    const values = new Float32Array(await answer.arrayBuffer());
    if (!this.isConnected) return; // the page replaced the element meanwhile
    const scene = this.scene = scenes.create(this, { ambient: 0.3, lamp: [0, 0, 1] }, {
      clicked: (x, y) => {
        const hit = scenes.nearestTriangle(values, SIDES, scene.rayAt(x, y));
        if (hit === null) return;
        const input = this.querySelector("input");
        input.value = Math.floor(hit.index / 2);
        input.dispatchEvent(new Event("side-clicked"));
      },
      themed: () => paint(),
    });
    const paint = () => {
      scene.setBackground(scenes.backgroundOf(this).map((value) => value / 255));
      scene.draw();
    };
    const points = scenes.newPoints(values);
    scene.addFaces(points, SIDES).setColor(scenes.rgb("#7aa2d6"), 1);
    scene.addLines(points, EDGES).setColor(scenes.rgb("#20304a"), 1);
    scene.setVertical({ up: [0, 0, 1], back: [0, 1, 0] });
    scene.setCamera(
      scene.fitted({ direction: [2, -3, 2], viewUp: [0, 0, 1], angle: 30 }), 30);
    paint();
  }
});
```

- **`data_at` gives the data of the view's widget.** The page reads it at
  `/_composeui/widget/{id}/data/{name}?version=...`. Only the user's own session gets it, also while
  the view is hidden or disabled.
- **The version names all that the data depend on.** The browser keeps the data for good, and the
  address is the same for each user and session of this browser. Use a digest of what the data are
  made from, never a counter. Here, the height is enough: nothing else changes the points.
- **`data_at` runs under the session's lock.** Read the view and the model there. The function that
  it returns makes the bytes outside the lock, and reads neither. Raise `OutdatedDataError` for a
  version that the view no longer shows (the page gets 204), and return `None` for an unknown name
  (404).
- **Read with `ComposeUI.fetch`.** It names the page's session, which the browser's `fetch` doesn't.
- **Give the scene's element a height, `position: relative` and a background.** The scene fills the
  element. A custom element also needs `display: block`. The class `bg-base-100` gives the theme's
  background. Without one, `backgroundOf` gives black.
- **Give it `tabindex="0"` for the keys.** The arrow keys turn the camera, + and - zoom, and Enter
  clicks the middle of the scene.
- **Call `draw` after a change that your script makes.** The scene draws the user's moves itself.
- **Write the points near the origin.** A 32-bit float has about seven digits: subtract the middle
  of a shape that is far away.
- **Call `remove` when the element leaves.** A browser keeps about 16 canvases with 3D at once.
- **An answer that changes the widget replaces its HTML,** and the new element makes a new scene.
  Here, a click changes nothing that the HTML shows, so the camera stays. To keep the scene and its
  camera, hold it outside of the element, such as in a `Map` by the widget's id. Give the new
  element to `scene.moveInto`, and call `remove` once the page has no element of this id.
- **Expect a failure.** `loadScenes` fails when a file doesn't arrive: the next call asks again, and
  after five failures, the user must reload the page. `create` fails in a browser without 3D
  (WebGL 2), as `scenes.isAvailable()` tells.

What else a scene does:

| To | Use |
| --- | --- |
| Draw a smooth surface | The third argument of `addFaces`: a normal per point, as 32-bit floats or as 8-bit or 16-bit integers. Without it, each triangle is flat. |
| Draw points as disks | `scene.addDots(points, places)`, with its `width` in pixels. |
| Keep a direction upright | `scene.setVertical`, as above. Without it, the user can lean the camera. |
| Turn around the point under the mouse | `pivotAt: (x, y) => point` in the events, or `null` for what the camera looks at. |
| Pan with the middle button | `hasMiddlePan: true` in the settings. |
| Follow the user's camera | `moveStarted` and `moved` in the events, and `scene.camera()`. |
| Show the axes in the corner | `scene.showAxes(["#d04040", "#40a040", "#4060d0"])`, for x, y and z. |
| Disable the scene | `scene.setEnabled(false)`. |
| Show a text where the mouse rests | `textAt: (x, y, signal) => promise` in the events, or `null` for no text. |
| Put labels over the scene | Add elements to `scene.overlay()`, and place them with `scene.spotAt(point)` in the event `drawn`. |
| Save an image | `scene.saveImage({title, name, dress})`. The scene calls `dress(background)` with the light theme's background, then with that of the scene's element: set the colors there. `over` draws the labels again, as the image doesn't hold the page's elements. |

For a text that the server makes, write `text_at` in the renderer. It gets the query that your
script sends to `/_composeui/widget/{id}/place-text`, and returns a function that makes the text, as
`data_at` does. Raise `UnknownPlaceError` for a place that the view lacks. Show the answer's text
only when `answer.ok`.

[`js/composeui.d.ts`](../../js/composeui.d.ts) has the type of each name. The package of the tests,
[`tests/solid.py`](../../tests/solid.py) and
[`tests/solid_files/solid.js`](../../tests/solid_files/solid.js), shows a smooth cylinder with dots,
a label, a text at the mouse and a saved image. These files are in the repository, not in the
installed package.

## Add a backend

1. Add one `RendererType` in `core/registry.py`, with the `Backend` paths of the new modules. Add it
   to the loop over the class (`_OwnBackends`) too. Add the extra that installs its dependencies to
   `pyproject.toml`.
2. In the renderers module of the new backend, add a `RENDERERS` mapping. Its renderers take what
   every backend needs of the core, besides the public names, from `core/backend.py`.
3. In its application module, add its application classes as `APPLICATION` and
   `MODEL_APPLICATION`. They are built from `build_main_view=`, plus `build_model=` and
   `setup_model=` for the model application.
4. Add the new backend's `RENDERERS` to
   `test_every_backend_registers_the_same_renderer_keys_except_graphical_views` in
   `tests/test_renderer_registry.py`. Register each supported view; Textual omits maps and
   meshes. Then add tests for its renderers and its application, and a driver for the tests of
   `tests/contracts/`: a package beside `qtdriver/`, with the same modules, one per family of
   views, and a branch for it in the `driver` fixture of `tests/contracts/conftest.py`, with its
   name in `params`. The driver has every action of `Driver` (`tests/contracts/driver/`). Its `open`
   first calls `skip_unless_shown`, which skips the test when the backend lacks a view that the
   test adds to the main view: an action that works only such views can raise
   `NotImplementedError`. See
   [Where a test goes](development.md#where-a-test-goes).
5. Add the backend and its extra to the "Backends" table of the
   [user guide](../user-guide/running-the-app.md#backends). In each section of the user guide and
   the widget pages, say what the new backend shows, as the section does for Qt, Textual, and the
   web.

The views (`core/view.py` and `core/_views/`) should not need changes. `run` reads the `--backend`
choices from `RendererType`, so the new backend is one of them.

## Add a backend from another package

A package outside ComposeUI can add a whole backend. For example, `composeui-tk` shows an app with
Tk, the toolkit that comes with Python: `python app.py --backend tk`.

**Any release of ComposeUI can break such a backend.** Its renderers need the handlers of each view,
and often names of `composeui.core.backend`, which change without a word in the changelog. Pin one
exact version of ComposeUI, such as `composeui==0.8.0`, and try each new one before you allow it.

1. Make the backend's `RendererType` in the package's first module, `composeui_tk/__init__.py`. Its
   name is in capitals. Its `Backend` names the two modules below, which ComposeUI imports only when
   the app runs on this backend, and the modules that the backend needs:

   ```python
   from composeui.core.registry import Backend, RendererType

   TK = RendererType(
       "TK",
       Backend(
           "composeui_tk.renderers",
           "composeui_tk.application",
           packages=("tkinter", "_tkinter"),  # a Python built without Tk lacks `_tkinter`
       ),
   )
   ```

2. Declare it in the package's `pyproject.toml`. The entry point has the same name, in lower case:

   ```toml
   [project.entry-points."composeui.backends"]
   tk = "composeui_tk:TK"
   ```

3. Write a renderer per view, and the mapping `RENDERERS`, in `composeui_tk/renderers.py`. Its keys
   are the `_renderer_key` of ComposeUI's views:

   ```python
   import queue
   import tkinter as tk
   from pathlib import Path
   from tkinter import filedialog

   from composeui.core.renderer import MainRenderer, Renderer


   class TkRenderer(Renderer):
       """Makes its widget once the one around it is there, as Tk needs."""

       def __init__(self, view):
           super().__init__(view)
           self._refresh_dispatcher.update(
               {"is_visible": self._show, "is_enabled": self._enable, "tooltip": self._ignore}
           )

       def render(self):
           """Wait for `make`: ComposeUI renders the views inside a container first."""

       def refresh_attribute(self, attr_name, value):
           if self._rendered_object is not None:  # else `make` shows it
               super().refresh_attribute(attr_name, value)

       def make(self, parent):
           self._rendered_object = self.widget(parent)
           self._rendered_object.grid(row=len(parent.winfo_children()), sticky="w")
           self.refresh()

       def _show(self, _view, widget, is_visible):
           widget.grid() if is_visible else widget.grid_remove()

       def _enable(self, _view, widget, is_enabled):
           widget.configure(state="normal" if is_enabled else "disabled")

       def _ignore(self, _view, _widget, _value):
           """Leave out what Tk doesn't show."""


   class TkLabelRenderer(TkRenderer):
       def __init__(self, view):
           super().__init__(view)
           self._refresh_dispatcher.update({"text": self._refresh_text, "role": self._ignore})

       def widget(self, parent):
           return tk.Label(parent)

       def _refresh_text(self, _view, label, text):
           label.configure(text=text)


   class TkMainRenderer(MainRenderer):
       def __init__(self, view):
           super().__init__(view)
           ignored = ("title", "state_filepath", "is_visible", "is_enabled", "tooltip")
           self._refresh_dispatcher.update(dict.fromkeys(ignored, self._ignore))
           self._calls = queue.Queue()

       def call_on_main_thread(self, callback):
           """Keep what a job's thread reports for Tk's own thread."""
           self._calls.put(callback)

       def _run_calls(self):
           self._rendered_object.after(20, self._run_calls)
           while not self._calls.empty():
               self._calls.get()()

       def render(self):
           self._rendered_object = tk.Tk()
           self._rendered_object.after(20, self._run_calls)
           for view in self._view.children_views:
               if view.renderer is not None:  # a view that this backend doesn't show has none
                   view.renderer.make(self._rendered_object)

       def _ignore(self, _view, _widget, _value):
           """Leave out what this window doesn't show."""

       def close(self):
           self._rendered_object.destroy()

       def open_file(self):
           path = filedialog.askopenfilename()
           return Path(path) if path else None

       def save_file(self):
           path = filedialog.asksaveasfilename()
           return Path(path) if path else None

       def download(self, file):
           raise NotImplementedError


   RENDERERS = {"main": TkMainRenderer, "label": TkLabelRenderer}
   ```

4. Write the application classes in `composeui_tk/application.py`, as `APPLICATION` and
   `MODEL_APPLICATION`. ComposeUI builds them as its own (see [Add a backend](#add-a-backend)), and
   also gives them the `theme` and the `services` of `run`, when the app has some:

   ```python
   import tkinter  # noqa: F401 (`run` says that it is missing when this module can't import it)

   from composeui.core.application import Application, ModelApplication
   from composeui_tk import TK


   class _RunsTk:
       backend = TK

       def __init__(self, *, theme=None, **options):
           super().__init__(**options)
           self.theme = theme

       def run(self):
           super().run()  # reads the command line, and opens the study that it names
           self.render(TK)
           with self:  # the app's services
               self.main_view.renderer._rendered_object.mainloop()


   class TkApplication(_RunsTk, Application):
       """The Tk app."""


   class TkModelApplication(_RunsTk, ModelApplication):
       """The Tk app with a model."""


   APPLICATION, MODEL_APPLICATION = TkApplication, TkModelApplication
   ```

Then add a renderer per view. The mapping of ComposeUI's Textual backend,
[`textualcore/renderers.py`](../../src/composeui/textualcore/renderers.py), lists the keys of the
widgets that every backend of ComposeUI shows. To go on:

- **A handler for each field.** A field that the app changes without one raises
  `MissingRefreshAttributeFunctionError`. The [view's API](../api/view.md) lists its fields. Give
  `_ignore` to those that the toolkit can't show.
- **A view without a renderer** doesn't show, and the log has a warning. `renders` tells the app.
  The example has such warnings for the main view's own parts, such as its menu, its status bar and
  its dialogs: none of these shows until the backend has their renderers.
- **The user's changes.** A renderer gives them to the view as
  [Rules for a widget of your own](#rules-for-a-widget-of-your-own) says.
- **Jobs.** They report from another thread, through `call_on_main_thread` of the main view's
  renderer. A backend with an event loop must override it, as the example does: otherwise, a job's
  callback runs in the job's thread, and a result can be lost. If yours waits for the callback,
  override `post_on_main_thread` too, without waiting. The renderer of a status bar needs
  `call_on_main_thread` too, as a timer clears its message.
- **What the example leaves out.** It shows no theme, has no autosave and no `--reload`, and
  doesn't stop the jobs and close the model as the app ends: a job that writes a file is cut short.
  [`textualcore/textualapplication.py`](../../src/composeui/textualcore/textualapplication.py) does.
- **Widgets of other packages.** They add renderers to your backend with an entry point of the
  `composeui.renderers` group that has its name, such as `tk`.
- **Widgets of an app.** An app names its renderer class for your backend in `define_view`:
  `others={"tk": "my_app.tk_widgets:TkAngle"}` (see
  [Give a view your own Qt and Textual widgets](#give-a-view-your-own-qt-and-textual-widgets)).
- **The name is taken.** ComposeUI's own backends keep their names. Two installed packages that add
  the same name raise a `ValueError` when the app asks for it.
- **Without an entry point.** An app can give the backend itself:
  `run(MainViewClass, default_backend=TK)`. In a job that runs in another process, `TK` is then a
  copy, which `is` doesn't recognize: only an entry point makes it the same object there.
