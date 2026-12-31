# Writing a JavaScript widget

A script of your own can draw a view on the web, for a widget that ComposeUI doesn't have. The view
stays a Python class, and the script gets its fields. This page shows such a widget, then how the
values go between the script and Python. It then shows how a script places views of ComposeUI, and
draws the field of a form row or the cells of a table, and how to share the widget in a package.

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
[replace a view of ComposeUI](#show-a-widget-of-composeui-on-qt-and-textual), or
[give it your own Qt and Textual widgets](../technical-guide/extending.md#give-a-view-your-own-qt-and-textual-widgets).

## Exchange values with the script

- **`mount(element, view)`** draws the widget in `element`, an empty `<div>`. It can be `async`,
  such as to load data first. It returns an object with the two functions below. You can leave out
  each one.
- **`update(view, changed)`** runs when Python changes fields of the view, or enables or disables
  it, and when the page changes theme. `changed` is a `Set` of the names of the fields, with
  `"is_enabled"` for the second case and `"is_dark"` for the third. It doesn't run for the values
  that the script itself set.
- **`remove()`** runs when the widget leaves the page. Stop there what the script started, such as a
  timer or a listener on `window`.
- **`view`** holds the view's fields, as JSON values, and `view.is_enabled`. The fields that every
  view has, such as `tooltip`, stay on the server, and so does a field whose name starts with `_`. A
  list or a tuple is an array. A dict or an `attrs` class is an object. A NumPy array is an array
  too. A number that isn't finite, such as a NaN for a missing measure, is `null`: a list that the
  script sets with a `null` in it needs a type such as `list[Optional[float]]`. A value that JSON
  can't hold, such as `bytes`, raises `TypeError` in Python. The page has the fields even when the
  view is hidden.
- **`view.is_dark`** is `true` while the page shows its dark theme: the one picked in the Theme
  menu, else the browser's preference. Use it for a library that takes its theme as an option, such
  as `view.is_dark ? "dark" : "light"`. A drawing in `currentColor` follows the theme without it.
- **`view.set(name, value)`** changes a field from the script. Python then sets the field, and emits
  its signal. For a field that the script can't change, `set` raises an error in the script.
- **`view.emit(name, value)`** emits a signal of the view, such as for a click: see
  [Tell the app what the user did](#tell-the-app-what-the-user-did).
- **`view.views`** holds the views of ComposeUI in the fields of the view: see
  [Put views of ComposeUI in the widget](#put-views-of-composeui-in-the-widget).
- **A field of the view can't have the name `emit`, `is_dark`, `set` or `views`:** ComposeUI raises
  `TypeError`.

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

When the validator refuses a value, the script gets the view's value again through `update`, and the
log has the error.

A script can call `set` many times in a row, such as during a drag. The page sends one value at a
time, and always sends the last one. The signal can skip values between them. Keep such a field
small, such as a selection: the server gets and checks the whole value at each change. While the
view is disabled or hidden, `set` changes nothing, and `update` gives the view's value again.

Python gets the fields in the order in which the script last set them. Values that go together, such
as the two ends of a range, belong in one field, such as a list: one signal then brings them both.

### Tell the app what the user did

`set` is for a value that the view keeps. A second `set` with the same value does nothing. For a
click, the app must know each one, also the second one on the same bar of a chart. Mark a signal of
the view with `cui.JS_EVENT`, and the script can emit it. Here, each click on a bar adds a sentence
to the label below the chart:

```python
from pathlib import Path

import attrs

import composeui as cui


@cui.define_view(
    renderer_key="my_app.day",
    web=cui.WebWidget(folder=Path(__file__).parent / "static", script="day.js"),
)
class DayView(cui.View):
    """The temperatures of a day, a bar for each hour."""

    temperatures: list[float] = attrs.field(factory=list)
    hour_clicked: cui.Signal[int] = attrs.field(
        factory=cui.Signal, metadata={cui.JS_EVENT: True}
    )


@cui.define_view
class DayMainView(cui.MainView):
    day: DayView = cui.child(DayView, temperatures=[2.0, 5.0, 3.0, 8.0])
    details: cui.LabelView = cui.child(cui.LabelView, text="Click a bar.")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.day.hour_clicked.connect(self._show)

    def _show(self, hour: int) -> None:
        if 0 <= hour < len(self.day.temperatures):
            self.details.text += f" {hour}:00: {self.day.temperatures[hour]} °C."


if __name__ == "__main__":
    cui.run(DayMainView, default_backend=cui.RendererType.WEB)
```

The script calls `emit` with the name of the signal, and its value:

```javascript
/* static/day.js */
export function mount(element, view) {
  element.style.cssText = "display: flex; align-items: end; gap: 4px";

  function show() {
    element.replaceChildren(
      ...view.temperatures.map((temperature, hour) => {
        const bar = document.createElement("button");
        bar.type = "button";
        bar.setAttribute("aria-label", `${hour}:00, ${temperature} °C`);
        bar.style.cssText = `width: 2rem; height: ${temperature}rem; background: teal`;
        bar.disabled = !view.is_enabled;
        bar.addEventListener("click", () => view.emit("hour_clicked", hour));
        return bar;
      }),
    );
  }
  show();

  return { update: show };
}
```

The page once the user clicked the third bar twice:

![Four bars stand above the text Click a bar. 2:00: 3.0 °C. 2:00: 3.0 °C.](../images/guide/javascript-day-web.png)

- **The signal has one value, or none.** For several values, use an `attrs` class or a list. For a
  signal without a value, type the field `cui.Signal[()]`, or `cui.Signal` before Python 3.11, and
  call `view.emit(name)`.
- **ComposeUI checks the type of the value,** as it does for `set`. It refuses a value of another
  type, and the browser's console says why. No validator checks the value: check its limits in your
  callback, as `_show` does here, because the user can send any number.
- **For a signal without `JS_EVENT`,** `emit` raises an error in the script.
- **The order stays the same.** A value that the script set before an event reaches Python before
  it.
- **While the view is disabled or hidden,** `emit` does nothing.
- **On Qt and Textual,** the script doesn't run, so nothing emits the signal.
- **An event that the network loses doesn't go again,** as with a click on a button.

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

## Put views of ComposeUI in the widget

A widget of your own can hold views of ComposeUI. For example, a dashboard shows a chart, a button
and other views in cards, and each user moves to the top the card that they look at most. The views
are ComposeUI's, and the cards are yours.

![Clicks on Measure add bars to the chart. Move to top puts a card above the other, and Measure still adds bars](../images/guide/javascript-board-web.gif)

This board has two cards: a chart of a pump's pressure, and a button that adds a measurement to it.
"Move to top" puts a card above the other. The views are fields, as in a layout:

```python
import random
from pathlib import Path
from typing import Dict, List

import attrs

import composeui as cui


@cui.define_view(
    renderer_key="my_app.board",
    web=cui.WebWidget(
        folder=Path(__file__).parent / "static", script="board.js", stylesheets=("board.css",)
    ),
)
class BoardView(cui.VerticalView):
    """Views in cards that the user puts in order."""

    titles: Dict[str, str] = attrs.field(
        factory=lambda: {"chart": "Pump pressure", "measure": "New measurement"}
    )
    order: List[str] = attrs.field(factory=list, metadata={cui.JS_TWO_WAY: True})
    order_changed: cui.Signal[List[str]] = attrs.field(factory=cui.Signal)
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


if __name__ == "__main__":
    cui.run(BoardMainView, default_backend=cui.RendererType.WEB)
```

In the script, `view.views` has an element for each view, by the name of its field: here,
`view.views.chart` and `view.views.measure`. The view is already drawn in it. Its `data-cui-view`
attribute holds the field's name. Put the element where you want the view:

```javascript
/* static/board.js */
export function mount(element, view) {
  element.className = "board";
  const cards = {};
  const moves = [];
  for (const [name, place] of Object.entries(view.views)) {
    const card = document.createElement("section");
    card.dataset.name = name;
    const title = document.createElement("h2");
    title.textContent = view.titles[name];
    const move = document.createElement("button");
    move.type = "button";
    move.className = "btn btn-sm";
    move.textContent = "Move to top";
    move.addEventListener("click", () => {
      element.prepend(card);
      move.focus(); // a button that moves loses the focus
      view.set("order", [...element.children].map((child) => child.dataset.name));
    });
    card.append(title, move, place);
    cards[name] = card;
    moves.push(move);
  }

  function show() {
    const names = new Set([...view.order, ...Object.keys(cards)]);
    element.append(...[...names].filter((name) => name in cards).map((name) => cards[name]));
  }
  function disable() {
    for (const move of moves) move.disabled = !view.is_enabled;
  }
  show();
  disable();

  return {
    update(_view, changed) {
      if (changed.has("order")) show(); // such as after New or Open
      disable();
    },
  };
}
```

```css
/* static/board.css */
.board { display: grid; gap: 1rem; }
.board section { border: 1px solid #8888; border-radius: 0.5rem; padding: 1rem; }
.board section { display: grid; gap: 1rem; justify-items: start; }
.board section > [data-cui-view] { width: 100%; }
.board section:has(> [data-cui-view-hidden]) { display: none; } /* a view that the app hides */
.board h2 { font-weight: 600; }
```

- **The views work as elsewhere.** "Measure" still adds a bar to the chart after the user moves a
  card. The page finds each view wherever the script put it.
- **Move the elements, don't copy them.** Two copies of a view would have the same id. Don't change
  what is in them either: ComposeUI draws it again when the view changes.
- **A view that the script puts nowhere stays hidden.** Once `mount` is over, a warning in the
  browser's console names it.
- **A view in an element that the script takes out of the page,** such as the card of a closed tab,
  goes on following the app. It comes back with its element. Meanwhile, the page keeps the view
  elsewhere: to put it in another card, move `view.views.<field>`, not what the closed card holds.
- **No shadow root.** The page can't find a view in a shadow root, so it doesn't show there.
- **A view that the app hides** hides its element in `view.views` too, which gets the
  `data-cui-view-hidden` attribute. The stylesheet above then hides the card. The script can hide
  the element itself, with `hidden`.
- **A disabled or hidden widget** disables or hides its views, as a layout does. The script keeps
  its cards.
- **Only views in fields typed with their view.** Views in a list, such as the items of a
  `ListView`, don't show: those in the list from the start raise `TypeError`. So do a `TabPage`,
  which only a `TabView` shows, and views in a form row with a script. A subclass of the board that
  adds a field with a view gives it to the script. The web doesn't show a view in a field whose name
  starts with `_`. A dialog opens as elsewhere, and isn't in `view.views`.
- **When the script fails,** the views show one above the other, below the message. The user can go
  on with them. While the app doesn't agree to
  [what the script needs](#ask-for-what-the-page-refuses), only the message shows.
- **Qt and Textual show the views one above the other,** as `BoardView` subclasses `VerticalView`.
  They don't follow `order`.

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

## Draw the cells of a table

A script can also draw the cells of a column, such as a small curve of the last measures. Give a
`WebCell` to the `web` of a `Column`, in a
[table of records](../widgets/tables.md#a-table-of-records):

```python
from pathlib import Path

import attrs

import composeui as cui

SPARKLINE = cui.WebCell(
    "my_app.sparkline", folder=Path(__file__).parent / "static", script="sparkline.js"
)


@attrs.frozen
class Sensor:
    name: str
    history: list[float]


def last_value(history: list[float]) -> str:
    return f"{history[-1]} bar"


@cui.define_view
class SensorsMainView(cui.MainView):
    sensors: cui.RecordTableView[Sensor] = cui.child(
        cui.RecordTableView[Sensor],
        columns=[
            cui.Column("name", "Sensor"),
            cui.Column("history", "Last day", text=last_value, web=SPARKLINE),
        ],
        records=[
            Sensor("Inlet", [2.1, 2.4, 2.2, 2.9, 3.4, 3.1]),
            Sensor("Outlet", [1.9, 1.8, 1.8, 1.5, 1.2, 1.3]),
        ],
    )


if __name__ == "__main__":
    cui.run(SensorsMainView)
```

The script, `static/sparkline.js`, exports `mount(element, cell)`. `cell.value` holds the value of
the record's field as JSON: a list, a `set` or a NumPy array is an array, and an `attrs` class an
object. A value that JSON can't hold, such as `bytes`, raises `TypeError` in Python. `cell.text`
holds the text of the cell:

```javascript
/* static/sparkline.js */
const SVG = "http://www.w3.org/2000/svg";

export function mount(element, cell) {
  const low = Math.min(...cell.value);
  const height = Math.max(...cell.value) - low || 1;
  const points = cell.value.map(
    (value, index) => `${index * 16},${22 - 20 * (value - low) / height}`,
  );
  const curve = document.createElementNS(SVG, "svg");
  curve.setAttribute("role", "img");
  curve.setAttribute("aria-label", cell.text);
  curve.setAttribute("width", "90");
  curve.setAttribute("height", "24");
  const line = document.createElementNS(SVG, "polyline");
  line.setAttribute("points", points.join(" "));
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "2");
  curve.append(line);
  element.append(curve);
}
```

![A table with a curve in each row, under the header Last day](../images/guide/javascript-cells-web.png)

- **Qt and Textual show the cell's text,** here `"3.1 bar"`. So does the web until the script draws,
  and when it fails. Without the `text` of the column, it is the value as Python writes it.
- **The script only shows the cell, unless the column is `editable`:** see
  [Change the value of a cell](#change-the-value-of-a-cell). Such a column can't have a `widget`.
  The user still sorts and filters it by the value. The search finds the cell's text, which the
  drawing hides on the web.
- **The drawing takes the place of the text.** Give the text to a screen reader, as `role="img"` and
  `aria-label` do here.
- **A drawing stays as long as its cell shows the same value and text, in the same theme.** A click
  on the row doesn't draw it again. For another value or another theme, the page calls `mount` again
  in a new element: there is no `update`. `mount` can return an object whose `remove()` ends what it
  started, such as a timer.
- **`cell.is_dark`** is `true` while the page shows its dark theme.
- **Give the script only what it draws.** The page gets the values of the column again each time the
  table shows again, such as after a click on a row. For a small curve, 50 points are enough: keep
  the thousands of measures behind it in another field.
- **A number that isn't finite,** such as a NaN for a missing measure, reaches the script as
  `null`.
- **The key** names the script's files, such as `"my_app.sparkline"`. It needs a dot. In a
  package, start it with the package's name. Two folders can't share a key, nor can a cell and a
  view. A `WebCell` also takes the `stylesheets` and the `needs` of a `WebWidget`.
  While the app doesn't agree to the needs, the cells show their text.
- **Only a `RecordTableView`** has such columns: the cells of the other tables hold text alone.

### Change the value of a cell

In an `editable` column, the script can also change the value, such as a score that the user gives
by a click on a star:

```python
from pathlib import Path

import attrs

import composeui as cui

STARS = cui.WebCell("my_app.stars", folder=Path(__file__).parent / "static", script="stars.js")


@attrs.frozen
class Sensor:
    name: str
    score: int = attrs.field(validator=attrs.validators.le(5))


@cui.define_view
class ScoresMainView(cui.MainView):
    sensors: cui.RecordTableView[Sensor] = cui.child(
        cui.RecordTableView[Sensor],
        columns=[
            cui.Column("name", "Sensor"),
            cui.Column("score", "Score", editable=True, web=STARS),
        ],
        records=[Sensor("Inlet", 3), Sensor("Outlet", 5)],
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.sensors.record_edited.connect(self.show_score)

    def show_score(self, old: Sensor, new: Sensor) -> None:
        self.notify(f"{new.name}: {old.score} to {new.score}")


if __name__ == "__main__":
    cui.run(ScoresMainView)
```

The script, `static/stars.js`, calls `cell.set(value)`:

```javascript
/* static/stars.js */
export function mount(element, cell) {
  const stars = [1, 2, 3, 4, 5].map((score) => {
    const star = document.createElement("button");
    star.type = "button";
    star.style.cssText = "font-size: 1.75rem; line-height: 1; padding: 0.25rem; cursor: pointer";
    star.setAttribute("aria-label", `${score} out of 5`);
    star.addEventListener("click", () => {
      cell.set(score);
      show();
    });
    return star;
  });
  function show() {
    stars.forEach((star, index) => {
      star.textContent = index < cell.value ? "\u2605" : "\u2606";
      star.setAttribute("aria-pressed", String(index + 1 === cell.value));
      star.disabled = !cell.is_editable;
    });
  }
  element.append(...stars);
  show();
  return { update: show };
}
```

![A table with five stars in each row, under the header Score](../images/guide/javascript-cells-set-web.png)

- **`cell.set(value)` changes the field of the record,** as a text typed in a cell does: the table
  emits `cell_edited` and `record_edited`. The value must be JSON of the field's type. The app
  refuses another one, such as 2.5 for an `int`, and the browser's console says it. When the
  record's validator refuses the value, the user reads a message, and the cell goes back to the
  record's value.
- **The drawing stays on its record** as the rows change, move or sort, also while the user drags in
  it. `mount` can return an `update(cell, changed)`, which the page calls when the app changes the
  cell. `changed` is a `Set` that holds `"value"`, `"is_editable"` or `"is_dark"`. The page doesn't
  call it for the value that the script set. Without an `update`, the page calls `mount` again.
- **`cell.is_editable`** is `false` in a column that isn't `editable`, in a disabled table, and in a
  cell whose [`CellStyle`](../widgets/tables.md#how-cells-and-headers-look) isn't enabled. In such a
  disabled cell, `cell.set` changes nothing, and the page shows the record's value again. In a
  column that isn't `editable`, it raises an error.
- **Each value that the script sets draws its row again,** not the table, unless the edit changes
  other rows, such as their order or the colors of a scale. The page shows a message when the
  record refuses the value: keep the user within the limits of the field.
- **The clicks and the keys in the cell go to the script.** They don't select the row. When the
  script fails, the cell shows its text, and a click on it selects the row again.
- **Give the table a `detail_key` when the app makes its records again while the user edits,** such
  as when it reads them from a database. In a subclass of `RecordTableView`, override
  `detail_key(record)` to return what stays the same, such as an id. The page knows a record by its
  object: an app that sorts, moves or filters the same objects needs no key. Without a key, the
  page knows a new object by its other cells. When one of them changed, or when records that look
  alike moved, the page draws the cell again, and a value on its way is lost.
- **On Qt and Textual, the user types the value** in the cell, as in any `editable` column. Such a
  column can't have a `text`: the cell shows the value as Python writes it.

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
  [Give a view your own Qt and Textual widgets](../technical-guide/extending.md#give-a-view-your-own-qt-and-textual-widgets).
- **Pin ComposeUI to one minor version,** such as `composeui>=0.8,<0.9`: before 1.0, a minor version
  can change what the script gets.
