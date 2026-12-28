# Writing a JavaScript widget

A script of your own can draw a view on the web, for a widget that ComposeUI doesn't have. The view
stays a Python class, and the script gets its fields. This page shows such a widget, then how the
values go between the script and Python, and how to share the widget in a package.

## Draw a view with your script

The app below has a dial. The user turns it to pick a whole number. Its folder holds two files:

```text
app.py
static/dial.js
```

In `app.py`, `define_view` names the script with a `WebWidget`:

```python
from pathlib import Path

import attrs

import composeui as cui


@cui.define_view(
    renderer_key="my_app.dial",
    web=cui.WebWidget(folder=Path(__file__).parent / "static", script="dial.js"),
)
class DialView(cui.View):
    """A dial that the user turns to pick a whole number."""

    value: int = attrs.field(default=0, metadata={cui.JS_TWO_WAY: True})
    maximum: int = 10
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


@cui.define_view
class DialMainView(cui.MainView):
    dial: DialView = cui.child(DialView, value=3)
    answer: cui.LabelView = cui.child(cui.LabelView, text="Turn the dial")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.dial.value_changed.connect(self._show)

    def _show(self, value: int) -> None:
        self.answer.text = f"You picked {value}"


if __name__ == "__main__":
    cui.run(DialMainView, default_backend=cui.RendererType.WEB)
```

The script, `static/dial.js`, is a JavaScript module that exports `mount`:

```javascript
/* static/dial.js */
export function mount(element, view) {
  const dial = document.createElement("input");
  dial.type = "range";
  dial.setAttribute("aria-label", "Dial");
  element.append(dial);

  function show() {
    dial.max = view.maximum;
    dial.value = view.value;
    dial.disabled = !view.is_enabled;
  }
  show();
  dial.addEventListener("input", () => view.set("value", Number(dial.value)));

  return { update: show, remove: () => dial.remove() };
}
```

Here, the dial is a plain slider of the browser. The page once the user turned it to 7:

![A slider stands above the text You picked 7](../images/guide/javascript-dial-web.png)

ComposeUI serves the folder, and loads the script when the page first shows the view. You add no
route and no `<script>` tag.

The `renderer_key` is a name that you choose, with a dot in it. In a package, start it with the name
of the package's top-level module.

Only the web runs the script. On Qt and Textual, this view doesn't show and the log has a warning.
`cui.renders(DialView)` tells the app whether the backend shows it. To show the view there too,
[replace a view of ComposeUI](#show-a-widget-of-composeui-on-qt-and-textual), or give it a renderer
in a package (see [Share the widget in a package](#share-the-widget-in-a-package)).

## Exchange values with the script

- **`mount(element, view)`** draws the widget in `element`, an empty `<div>`. It can be `async`,
  such as to load data first. It returns an object with the two functions below. You can leave out
  each one.
- **`update(view, changed)`** runs when Python changes fields of the view, or enables or disables
  it. `changed` is a `Set` of the names of the fields, with `"is_enabled"` for the second case. It
  doesn't run for the values that the script itself set.
- **`remove()`** runs when the widget leaves the page. Stop there what the script started, such as a
  timer or a listener on `window`.
- **`view`** holds the view's fields, as JSON values, and `view.is_enabled`. The fields that every
  view has, such as `tooltip`, stay on the server, and so does a field whose name starts with `_`. A
  list or a tuple is an array. A dict or an `attrs` class is an object. A value that JSON can't
  hold, such as NaN, raises `TypeError` in Python. The page has the fields even when the view is
  hidden.
- **`view.set(name, value)`** changes a field from the script. Python then sets the field, and emits
  its signal. For a field that the script can't change, `set` raises an error in the script.

The page gets the values of all the fields once, then only the fields that change. A large field,
such as the data of a figure, doesn't go again when a small one changes. As with every view, give a
list or a dict field a new value: a change inside it raises an error.

### Fields that the script changes

Mark each field that the script can change with `cui.JS_TWO_WAY` in its metadata. Give the view a
signal named after it: `value_changed` for `value`. Without the signal, the class raises `TypeError`
when Python defines it.

The browser belongs to the user, who can send any value. ComposeUI refuses a value for another
field, and a value that isn't of the field's type, such as `"3"` or `3.5` for an `int`. The view
then keeps its value, and the browser's console says why. For a limit on the value, add a validator
to the field, here in `DialView`:

```python
# in the class DialView
value: int = attrs.field(
    default=0,
    validator=attrs.validators.and_(attrs.validators.ge(0), attrs.validators.le(10)),
    metadata={cui.JS_TWO_WAY: True},
)
```

When the validator refuses a value, the script gets the view's value again through `update`.

A script can call `set` many times in a row, such as during a drag. The page sends one value at a
time, and always sends the last one. The signal can skip values between them. Keep such a field
small, such as a selection: the server gets and checks the whole value at each change. While the
view is disabled or hidden, `set` changes nothing, and `update` gives the view's value again.

Python gets the fields in the order in which the script last set them. Values that go together, such
as the two ends of a range, belong in one field, such as a list: one signal then brings them both.

### Keep what the user did in the widget

A user zooms in a figure, goes to another page of the app, then comes back. The script draws the
figure again, from the fields that Python has. When no field holds the zoom, it is lost. A
`JS_TWO_WAY` field keeps it:

```python
from pathlib import Path

import attrs

import composeui as cui


@cui.define_view(
    renderer_key="my_app.figure",
    web=cui.WebWidget(folder=Path(__file__).parent / "static", script="figure.js"),
)
class FigureView(cui.View):
    title: str = "Sales"  # from Python to the script only
    zoom: float = attrs.field(default=1.0, metadata={cui.JS_TWO_WAY: True})  # both ways
    zoom_changed: cui.Signal[float] = attrs.field(factory=cui.Signal)
```

The script starts from the zoom that Python has, and sends each new one:

```javascript
/* static/figure.js */
export function mount(element, view) {
  const figure = document.createElement("p");
  element.append(figure);

  function show() {
    figure.textContent = view.title;
    figure.style.fontSize = `${view.zoom}rem`;
  }
  show();
  figure.addEventListener("click", () => {
    view.set("zoom", view.zoom + 1);
    show();
  });

  return { update: show };
}
```

Here, a click on the title makes it larger. It keeps its size when the user comes back to the page.

## Draw the field of a form row

A script can draw the field of a [form](forms.md) row. Subclass the row whose field it replaces,
such as `FormSliderView`:

```python
from pathlib import Path
from typing import Optional

import attrs
from typing_extensions import override

import composeui as cui


@cui.define_view(
    renderer_key="my_app.angle",
    web=cui.WebWidget(folder=Path(__file__).parent / "static", script="angle.js"),
)
class AngleRow(cui.FormSliderView):
    """A form row whose angle turns a needle."""

    value: int = attrs.field(default=45, metadata={cui.JS_TWO_WAY: True})
    color: str = "teal"


@cui.define_view
class PipeForm(cui.FormView):
    angle: AngleRow = cui.child(AngleRow, label="Angle", maximum=360)


@cui.define_view
class PipeMainView(cui.MainView):
    form: PipeForm = cui.child(PipeForm)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        angle = self.form.angle
        angle.set_validator(self._check_angle, angle.value_changed)

    def _check_angle(self) -> Optional[str]:
        return "At most 90 degrees" if self.form.angle.value > 90 else None


if __name__ == "__main__":
    cui.run(cui.Application(build_main_view=PipeMainView), default_backend="web")
```

The script turns a needle with the value, and colors it in red when the row refuses the value:

```javascript
/* static/angle.js */
export function mount(element, view) {
  const input = document.createElement("input");
  input.type = "range";
  input.setAttribute("aria-label", "Degrees");
  const needle = document.createElement("div");
  needle.style.cssText = "width: 4rem; height: 4px; margin: 2rem";
  element.append(input, needle);

  function show() {
    input.min = view.minimum;
    input.max = view.maximum;
    input.step = view.step;
    input.value = view.value;
    input.disabled = !view.is_enabled;
    input.setAttribute("aria-invalid", view.is_invalid);
    needle.style.transform = `rotate(${view.value}deg)`;
    needle.style.background = view.is_invalid ? "red" : view.color;
  }
  show();
  input.addEventListener("input", () => {
    view.set("value", Number(input.value));
    show();
  });

  return { update: show };
}
```

The row once the user picked 120 degrees, which its validator refuses:

![The Angle row shows a slider, a red needle and At most 90 degrees](../images/guide/javascript-form-row-web.png)

- **ComposeUI draws the row.** The label, its help and the error show as for the other rows. For a
  screen reader, they name and describe the widget as a group. Still name each control that the
  script draws, as `aria-label` does here.
- **The script gets the field's values.** Here, `view` has `value`, `minimum`, `maximum`, `step` and
  `color`. The label and the validator stay on the server, and so does what the study leaves out,
  such as `is_filled` or `server_roots`. To give the script such a field, declare it again in your
  class.
- **`view.is_invalid`** is `true` while the row shows its value as refused, such as to color the
  widget in red. When it changes, `changed` holds `"is_invalid"`. Give it to the control as
  `aria-invalid` too: only the script knows which of its elements holds the value for a screen
  reader.

### Show a widget of ComposeUI on Qt and Textual

The view that you subclass is also the one that shows on Qt and Textual. There, `AngleRow` is
ComposeUI's slider, with the same label, the same error and the same `value`. This also works
outside a form, such as with a subclass of `SliderView`.

- **Your own fields.** Qt and Textual don't show a field that you add, such as `color`. Setting it
  there is safe, and the study keeps it.
- **The signals.** Connect the app to a signal that both widgets emit. A slider and a drop-down list
  have `value_changed`, and a text field has `text_changed` for its `text`. A number field has no
  signal for its `value`: declare `value_changed` for the script, and connect the field's
  `text_changed` too for Qt and Textual.
- **Nothing to replace.** Subclass `FormRowView` itself when no widget of ComposeUI fits. Qt and
  Textual then leave out the whole row, and the log has a warning. Its validator still runs: give
  the row one only when `cui.renders` is true for your class, or the user can't see what the form
  refuses.

## Serve the script's files

The page can load each script, stylesheet, JSON, font and image file of the folder. **Anyone who can
open the app can read them**, so keep nothing else in the folder. The server doesn't send a hidden
file, or a file of another type.

- **Other scripts:** import them by their path, such as `import { scale } from "./scale.js"`.
- **Stylesheets:** name them in `cui.WebWidget(..., stylesheets=("dial.css",))`. The page loads them
  before it calls `mount`. They apply to the whole page, so start each selector with a class of your
  own.
- **Other files:** find their address with `new URL("./needle.svg", import.meta.url)`.

### Ask for what the page refuses

By default, the page refuses to load anything from another site. It also refuses `eval`,
`new Function`, WebAssembly, and a `<style>` element. A script can set the `style` of an element.

The first choice is to do without: copy the libraries that you use into the folder. Some of them
have a version or an option without `eval`, or with their styles in a file.

When the script can't do without, say what it needs with a `PageNeeds`. Here, a map shows images of
another site:

```python
from pathlib import Path

import composeui as cui


@cui.define_view(
    renderer_key="acme_map.map",
    web=cui.WebWidget(
        folder=Path(__file__).parent / "static",
        script="map.js",
        needs=cui.PageNeeds(images_from=["https://tiles.example.org"]),
    ),
)
class MapView(cui.View):
    zoom: int = 3
```

The script, `static/map.js`, shows an image of that site:

```javascript
/* static/map.js */
export function mount(element, view) {
  const tile = document.createElement("img");
  tile.alt = "Map";
  tile.src = `https://tiles.example.org/${view.zoom}/0/0.png`;
  element.append(tile);
}
```

**The app has to agree.** Its developer writes the same needs in the settings of the web server:

```python
web_settings = cui.WebSettings(
    page_needs=cui.PageNeeds(images_from=["https://tiles.example.org"]),
)
cui.run(MapMainView, web_settings=web_settings)
```

Until then, a message takes the widget's place, and the rest of the page works. The log gives the
line to copy. When a new version of a package needs more, the same message shows. So the page allows
nothing more without the app's developer.

| Need | What a script can then do | What to know before you agree |
| --- | --- | --- |
| `images_from=[...]` | Show images of these sites | Each site sees the IP address of the user |
| `data_from=[...]` | Ask these sites for data | A script can also send them what the page shows |
| `scripts_from=[...]` | Run the scripts of these sites | They can do all that the user can in the app |
| `styles_from=[...]` | Use their stylesheets | They can change the look of the whole page |
| `fonts_from=[...]` | Use their fonts | Each site sees the IP address of the user |
| `frames_from=[...]` | Show their pages in a frame | The user can take the frame for a part of the app |
| `webassembly=True` | Run WebAssembly | |
| `eval=True` | Run a text as code, with `eval` or `new Function` | A user's text that reaches it runs as code |
| `workers=True` | Start a worker from code that it makes | A worker from a file of the folder needs nothing |

- **A site is an address without a path,** such as `"https://tiles.example.org"`. Give the port if
  it isn't the usual one. `"https://*.example.org"` stands for every site under `example.org`, and
  `"https://*"` for every site. In `scripts_from`, `"https://*"` ends the protection against scripts
  that aren't yours. `data_from` also takes a `wss://` address, for a WebSocket.
- **The app agrees to each need as the widget writes it.** `"https://*.example.org"` in the settings
  doesn't agree to a widget's `"https://tiles.example.org"`, nor `eval` to its `webassembly`.
- **The agreement holds for the whole page.** A browser has one policy for a page, so every script
  of the page can use what the app agreed to for one widget.
- **The other site has its say too.** To give data, fonts or modules to the page, it must allow
  other sites, with the `Access-Control-Allow-Origin` header. A site can also refuse to show in a
  frame.
- **No need allows a `<style>` element.** Put the styles in a stylesheet of the folder.

## Write the script in TypeScript

A browser doesn't run TypeScript, and ComposeUI doesn't compile it. Compile the script yourself, and
put the JavaScript file in the widget's folder. Describe the view's fields in an interface, so that
the compiler checks the values that the script sets:

```typescript
/* dial.ts */
interface DialView {
  readonly value: number;
  readonly maximum: number;
  readonly is_enabled: boolean;
  set(name: "value", value: number): void;
}

export function mount(element: HTMLElement, view: DialView) {
  const dial = document.createElement("input");
  dial.type = "range";
  dial.setAttribute("aria-label", "Dial");
  element.append(dial);

  function show(): void {
    dial.max = String(view.maximum);
    dial.value = String(view.value);
    dial.disabled = !view.is_enabled;
  }
  show();
  dial.addEventListener("input", () => view.set("value", Number(dial.value)));

  return { update: show, remove: () => dial.remove() };
}
```

This command writes `static/dial.js`:

```bash
tsc --strict --target es2022 --module es2022 --outDir static dial.ts
```

The compiler doesn't read the Python class: when a field changes there, change the interface too. In
a package, ship the JavaScript file, so that the app that installs it compiles nothing.

## Know what the page does with the widget

- **A script that fails.** When the script or a stylesheet doesn't load, such as after a short cut
  of the network, the page asks for it again, up to three times in a few seconds. When the script
  still doesn't load, or when `mount` or `update` raises an error, a message takes the widget's
  place. The rest of the page works, and the browser's console shows the error.
- **A widget drawn again.** When the user comes back to the widget's page, or when the app draws
  again what holds it, `mount` runs again with the view's values. What only the script knows, such
  as a zoom, is lost, unless a field [keeps it](#keep-what-the-user-did-in-the-widget).
- **A hidden widget.** `mount` also runs for a view that isn't visible yet. Its element then has no
  size. Use a `ResizeObserver` when the drawing depends on it.
- **Saved values.** The view's fields go in a study, as for every view (see
  [Saving and loading state](saving-and-loading-state.md)).
- **No views inside.** A view with a script can't hold other views.

## Share the widget in a package

Put the view and its folder in a Python package. An app that installs the package imports the view,
and needs nothing else:

```python
from acme_dial import DialView
```

- **Tell what the app has to agree to.** When the script has
  [needs](#ask-for-what-the-page-refuses), give the line to copy in the package's README.
- **Include the scripts in the wheel.** Some build tools leave out the files that aren't Python.
- **Start the `renderer_key` with the package's name,** such as `"acme_dial.dial"`. A second class
  that gives another script for the same key raises `ValueError`.
- **Show a widget of your own on Qt or Textual** with a renderer. It comes before the view that
  yours [replaces](#show-a-widget-of-composeui-on-qt-and-textual). See
  [Extend ComposeUI](../technical-guide/extending.md#add-a-widget-from-another-package).
- **Pin ComposeUI to one minor version,** such as `composeui>=0.8,<0.9`: before 1.0, a minor version
  can change what the script gets.
