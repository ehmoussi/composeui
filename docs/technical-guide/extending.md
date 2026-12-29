# Extend ComposeUI

This page explains how to add a widget or a backend to ComposeUI, how an app gives a view its own
Qt and Textual widgets, and how a package outside ComposeUI adds a widget.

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

   `plain_label()` tells Qt to display text as plain text, not as rich text. See the
   implementations for [Qt](../../src/composeui/qtcore/_renderers/content.py),
   [Textual](../../src/composeui/textualcore/_renderers/content.py), and
   [the web](../../src/composeui/webcore/_renderers/content.py).

   When the user can change the widget, `render` also connects the widget's signal to a
   method. The method sets the view attribute inside `stop_refresh()`, as `QtInputRenderer`
   does for the text of a `QLineEdit`. A Qt renderer connects a widget's signal with
   `self._connect(widget.signal, method, ...)`, and a view's signal with `self._relay(...)`,
   not with a bare `connect`.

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
   `test_label_renderer_pushes_view_state_to_the_widget`
   in [`tests/qtcore/test_content.py`](../../tests/qtcore/test_content.py) checks that changing
   the view updates the widget. A rule that every backend follows, such as "a field reports the
   user's text, not the text code sets", goes once in `tests/contracts/` instead.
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
            self._connect(
                self._rendered_object.valueChanged,
                self._update_value,
                self._view.value_changed.call_callbacks,
            )
            self.refresh()

    @staticmethod
    def _refresh_value(_view: AngleView, dial: QDial, value: int) -> None:
        dial.setValue(value)

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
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
        self._view.value_changed.emit(value)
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
- **One minor version.** The renderers' base classes are not in the API and can change in any
  release. Pin ComposeUI to one minor version, such as `composeui>=0.8,<0.9`.

### Put views in a widget of your own

A widget of your own can also hold views of ComposeUI. For example, a dashboard shows a chart, a
button and other views in cards, and each user moves to the top the card that they look at most. The
views are ComposeUI's, and the cards are yours.

A script of a [`WebWidget`](../user-guide/javascript-widgets.md) can't hold views: write a web
renderer class. [Add scripts to a web renderer](#add-scripts-to-a-web-renderer) explains its files,
its root tag, its custom element and the event that it posts.

![Clicks on Measure add bars to the chart. Move to top puts a card above the other, and Measure still adds bars](../images/guide/web-board-web.gif)

This board has two cards: a chart of a pump's pressure, and a button that adds a measurement to it.
"Move to top" puts a card above the other. The app is in
`my_app/board.py`:

```python
import random
from typing import List, Tuple

import attrs

import composeui as cui


@cui.define_view(renderer_key="my_app.board", web="my_app.web_widgets:WebBoard")
class BoardView(cui.VerticalView):
    """Views in cards that the user puts in order."""

    titles: Tuple[str, ...] = ("Pump pressure", "New measurement")
    order: List[int] = attrs.field(factory=list)
    chart: cui.ChartView = cui.child(cui.ChartView, y=cui.Axis("Pressure", unit="kPa"))
    measure: cui.ButtonView = cui.child(cui.ButtonView, text="Measure")


@cui.define_view
class BoardMainView(cui.MainView):
    board: BoardView = cui.child(BoardView)
    pressures: List[float] = attrs.field(factory=lambda: [3.0, 6.0])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.board.measure.clicked.connect(self.add_pressure)
        self.show_pressures()

    def add_pressure(self) -> None:
        self.pressures = [*self.pressures, random.randint(2, 9)]  # an example of a measurement
        self.show_pressures()

    def show_pressures(self) -> None:
        self.board.chart.categories = [str(i + 1) for i in range(len(self.pressures))]
        self.board.chart.series = [cui.Series.bars("Pump", self.pressures)]
```

The renderer writes the HTML of each view in a card with its title, in the order of `order`. In
`my_app/web_widgets.py`:

```python
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from markupsafe import Markup
from typing_extensions import override

from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webrenderer import WebRenderer
from my_app.board import BoardView


class WebBoard(WebRenderer[BoardView]):
    _role = "board"
    page_files = WebFiles(
        folder=Path(__file__).parent / "static",
        scripts=("board.js",),
        stylesheets=("board.css",),
    )

    def __init__(self, view: BoardView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"order": self._mark_dirty, "titles": self._mark_dirty})

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    def _cards(self) -> dict[int, WebRenderer[Any]]:
        """Get the renderer of each view that has a card, by the view's position."""
        renderers = [view.renderer for view in self._view.children_views]
        return {
            index: renderer
            for index, renderer in enumerate(renderers)
            # the page draws a dialog itself
            if isinstance(renderer, WebRenderer) and not renderer.is_drawn_apart
        }

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        cards = self._cards()
        order = self._view.order
        shown = sorted(cards, key=lambda index: order.index(index) if index in order else len(order))
        titles = dict(enumerate(self._view.titles))
        disabled = Markup("" if self.is_enabled else " disabled")
        return Html(
            '<div {}><my-board><input type="hidden" name="order"'
            ' hx-post="/_composeui/widget/{}" hx-trigger="board-moved"'
            ' data-post-event hx-swap="none"{}><div>{}</div></my-board></div>'
        ).format(
            self._root_attributes(oob=oob),
            self.widget_id,
            disabled,
            Markup("").join(
                Html(
                    '<section data-card="{}"><header><h2>{}</h2>'
                    '<button type="button" class="btn btn-sm" data-move{}>Move to top</button>'
                    "</header>{}</section>"
                ).format(index, titles.get(index, ""), disabled, cards[index].to_html())
                for index in shown
            ),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        order = form.get("order", "").split(",")
        if event != "board-moved" or sorted(order) != sorted(str(index) for index in self._cards()):
            super().dispatch(event, form)  # refuses the post
        with self.stop_refresh():  # the page has moved the card already
            self._view.order = [int(index) for index in order]
```

The script moves the card, then posts the new order:

```javascript
/* my_app/static/board.js */
customElements.define("my-board", class extends HTMLElement {
  connectedCallback() {
    this.onclick = (event) => {
      const button = event.target.closest("[data-move]");
      // a click on another button of a card, or in a board that a card holds
      if (button?.closest("my-board") !== this) return;
      const card = button.closest("[data-card]");
      const cards = card.parentElement;
      cards.prepend(card);
      button.focus();
      const input = this.querySelector(":scope > input");
      input.value = [...cards.children].map((child) => child.dataset.card).join(",");
      input.dispatchEvent(new Event("board-moved"));
    };
  }
});
```

```css
/* my_app/static/board.css */
my-board > div, my-board section { display: grid; gap: 1rem; }
my-board section { border: 1px solid #8888; border-radius: 0.5rem; padding: 1rem; }
my-board section > button { justify-self: start; }
my-board section:has(> [hidden]) { display: none; } /* a view that the app hides */
my-board header { display: flex; justify-content: space-between; align-items: center; }
my-board h2 { font-weight: 600; }
```

- **The views work as elsewhere.** "Measure" still adds a bar to the chart after the user moves a
  card: the page finds each view by its id, wherever the script put it.
- **Call `_adopt` in `render`.** A view in a disabled board is then disabled too.
- **Keep the user's order in a field.** The board shows it again after a reload of the page, and it
  goes in a study. `stop_refresh` keeps the server from sending the board again, with every view in
  it.
- **Move the cards, don't copy them.** Two copies of a view would have the same id.
- **Put a form row in a form.** A form row alone, such as `FormInputView`, has no card in this
  example. A `FormView` that holds it has one.
- **Mark the button that moves a card,** here with `data-move`. A view in a card can be a button
  too, such as "Measure".
- **Qt and Textual show the views one above the other,** as `BoardView` subclasses `VerticalView`.
  They don't follow `order`.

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

2. For each backend that shows the view, write a renderer as in [Add a widget](#add-a-widget).
   Put it in a module that only that backend imports, with a mapping like `RENDERERS`:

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
- **No `hx-sync` on a control that acts, nor on an element around it.** htmx reads it from the
  closest one that has it. The page sends each `hx-post` at once, and the server handles them in the
  order of the user's clicks. With `hx-sync="this:queue all"`, a button holds a click until the
  answer to the one before it. A click elsewhere, such as on a table's row, overtakes it, and the
  button acts on another row than the one that the user chose. Keep `hx-sync="this:queue last"` for
  a value of which only the last one counts, such as a search.
- **One minor version.** The renderers' base classes, such as `QtWidgetRenderer` and
  `WebRenderer`, are not in the API and can change in any release. Pin ComposeUI to one minor
  version, such as `composeui>=0.8,<0.9`.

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
    """A knob that the user turns to pick a number."""

    value: int = 0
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
- **Anyone who reaches the server can read the scripts, styles, JSON, fonts and images of
  `folder`.** Keep nothing else in it, and include it in the wheel.

The page runs no code written in the HTML. The security policy refuses inline scripts, handlers and
`<style>` elements. htmx refuses the code that it would evaluate, also when the app agrees to
`eval`. The browser's console shows an error. Put the code in the script instead:

| In the HTML | Instead |
| --- | --- |
| `<script>`, with code or a `src` | Put the code in `knob.js`, or name the file in `scripts`. |
| `onclick="..."`, `hx-on:click="..."` | Listen in `connectedCallback`, as above. |
| `hx-vals="js:..."` | Set the value of a hidden `<input>` before the event. |
| A filter in `hx-trigger`, such as `click[ctrlKey]` | Test it in the script, then dispatch an event of your own. |
| `<style>` | Put the rules in `knob.css`. A `style="..."` attribute works. |

With `js:` or a filter, htmx still sends the request: without the values, or at each event.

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

## Add a backend

1. Add one `RendererType` member in `core/registry.py`, with the `Backend` paths of the new
   modules, and the extra in `pyproject.toml` that installs its dependencies.
2. In the renderers module of the new backend, add a `RENDERERS` mapping.
3. In its application module, add its application classes as `APPLICATION` and
   `MODEL_APPLICATION`. They are built from `build_main_view=`, plus `build_model=` and
   `setup_model=` for the model application.
4. Add the new backend's `RENDERERS` to
   `test_every_backend_registers_the_same_renderer_keys_except_graphical_views` in
   `tests/test_renderer_registry.py`. Register each supported view; Textual omits maps and
   meshes. Then add tests for its renderers and its application, and a driver for the tests of
   `tests/contracts/`: a module beside `qtdriver.py`, and a branch for it in the `driver`
   fixture of `tests/contracts/conftest.py`, with its name in `params`. See
   [Where a test goes](development.md#where-a-test-goes).
5. Add the backend and its extra to the "Backends" table of the
   [user guide](../user-guide/running-the-app.md#backends). In each section of the user guide and
   the widget pages, say what the new backend shows, as the section does for Qt, Textual, and the
   web.

The views (`core/view.py` and `core/_views/`) should not need changes. `run` reads the `--backend`
choices from `RendererType`, so the new backend is one of them.
