# Text, number, and date fields

These fields take what a one-line text field can't: a long text, a text to hide, a number, a value
in the app's own format, a date, or a number picked with a handle.
[Forms](../user-guide/forms.md#forms-and-their-fields) lists every field.

## Text area

A `TextAreaView` takes several lines of text, for example a comment. Its `text` holds the
lines, separated by `"\n"`. In a form, use `FormTextAreaView`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A labeled text area holds two lines about a room](../images/widgets/FormTextAreaView-web.png) | ![A labeled text area holds two lines about a room, on Qt](../images/widgets/FormTextAreaView-qt.png) | ![A labeled text area holds two lines about a room, in a terminal](../images/widgets/FormTextAreaView-textual.png) |

- **Enter** starts a new line. The field emits `editing_finished` when it loses the focus after
  a change.
- **Tab** goes to the next field, and does not go into the text.
- **A callback** can correct the text being typed, as in a
  [text editor](text-editor-and-console.md#text-editor).

Qt shows a `QPlainTextEdit`, Textual a `TextArea`, and the web a `<textarea>`. Each one
is four lines high.

The comment of a sequence's annotation in
[`src/examples/earthquakes/application.py`](../../src/examples/earthquakes/application.py) is a text
area.

## Password

A `PasswordInputView` takes a text that nobody else must read, for example a password or the token
of a service. Dots replace the text. A button beside the field shows it, then hides it again. The
view's `text` holds what the user typed. It has the fields and the signals of an `InputView`. In a
form, use `FormPasswordInputView`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A browser field says Already entered, before a button with an eye](../images/widgets/PasswordInputView-web.png) | ![Dots replace a password, before a button with an eye](../images/widgets/PasswordInputView-qt.png) | ![Dots replace a password in a terminal, before a Show button](../images/widgets/PasswordInputView-textual.png) |

```python
from __future__ import annotations

import composeui as cui


def connect(token: str) -> bool:
    """Log in to the service with the token: here, any token passes."""
    return token != ""


@cui.define_view
class ServerForm(cui.FormView):
    token: cui.FormPasswordInputView = cui.child(cui.FormPasswordInputView, label="Token")


@cui.define_view
class ServerMainView(cui.MainView):
    form: ServerForm = cui.child(ServerForm)
    log_in: cui.ButtonView = cui.child(cui.ButtonView, text="Log in")
    state: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.log_in.clicked.connect(self._log_in)

    def _log_in(self) -> None:
        if connect(self.form.token.text):
            self.state.text = "Connected"
            self.form.token.text = ""  # the app no longer needs it


main_view = cui.Application(build_main_view=ServerMainView).main_view
main_view.form.token.text = "hf_1"
main_view.log_in.clicked.emit()
print(main_view.state.text)  # Connected
assert main_view.form.token.text == ""
```

- **A study never holds the text.** Save leaves it out, and typing it is no unsaved change. New and
  Open set it back to the text that a new study has, most often an empty text. They leave as it is
  a field in a view that the app tags
  [`OMIT`](../user-guide/saving-and-loading-state.md#what-a-session-keeps).
- **ComposeUI writes the text in no log.** The `repr` of the view leaves it out, and `--log-signals`
  and `--debug` write `***` in its place. A callback that gives the text to another signal, or
  prints it, shows it. On Textual, when a callback raises, the error shown in the terminal gives the
  callback's local variables: read it before you share it.
- **The app keeps the text in memory** until the user empties the field, New or Open sets it back,
  or the app closes. On the web, it stays in the server's memory until the session ends or goes to
  disk. Empty the field once the app no longer needs the text, as in the example.
- **On the web, the server never sends the text to the page.** When the page shows the field again,
  for example after a reload or when the user comes back to its page, the field is empty and says
  "Already entered" (`entered_text`): the app still has the text. It says so too for a text that the
  app sets. The button can't show such a text. What the user types replaces it.
- **An idle session loses the text.** When the server saves a session to disk (`session_idle` or
  `session_folder`, see
  [Keep sessions on disk](../deploying/serving-the-app.md#keep-sessions-on-disk)), it leaves the
  text out: the user types it again.
- **An address never holds the text.** The app raises `TypeError` for a password field in
  [`address_views`](organizing-the-window.md#links-that-keep-the-state).
- **Serve the app over HTTPS.** The browser sends the text to the server as it is typed. Over plain
  HTTP, anyone on the network can read it (see
  [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx)).

The user can paste a text, and a browser can offer to remember it. While the text is hidden, the
user can't copy it. A click on the button doesn't end the edit: `editing_finished` comes when the
user leaves the field or presses Enter. The text is hidden again when the
app sets another one, or disables the field or its form.

Qt shows a `QLineEdit` in its password mode and a `QToolButton`, Textual an `Input` in its password
mode and a `Button`, and the web an `<input type="password">` with a button in its frame. On Qt and
the web, the button shows an eye, and `show_text` and `hide_text` are its tooltip and its name for a
screen reader. On Textual, they are its text.

The widget gallery ([`src/examples/gallery.py`](../../src/examples/gallery.py)) shows a password
field.

## Integer input

An `IntInputView` takes a whole number between its `minimum` and `maximum`, for example
an hour of the day. Its [`unit`](../user-guide/forms.md#a-numbers-unit) shows at its right, such as
"h". When the user empties the field, it stays empty and its `value` is `None`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The number 12 appears in a browser field](../images/widgets/IntInputView-web.png) | ![The number 12 has spin buttons beside it](../images/widgets/IntInputView-qt.png) | ![The number 12 appears in a terminal text field](../images/widgets/IntInputView-textual.png) |

The field [refuses](../user-guide/forms.md#values-that-a-field-refuses) a number out of its range,
and a text that isn't a whole number, such as a lone `-`: the text stays, and the field shows as
invalid. A `FormIntInputView` says why.

- **Qt** shows a spin box. Its arrows stay in the range. From a number out of it, both arrows go to
  the nearest limit.
- **The other backends** show a text field for digits. On the web, the field shows no message about
  a number half typed while the user is in another window, as a
  [decimal field](../user-guide/forms.md#decimal-numbers) does.

## Text read by the app

A `ParsedInputView` takes a value that the user types in the app's own format, for example a
memory typed as "4 GB" or "4096 MB". The app gives two functions:

- **`parse`** reads a text into a value. It raises `ValueError` for a text that it can't read.
- **`format`** writes a value as text. `parse` must read that text back.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The input displays a numeric value with its MB unit](../images/guide/parsed-input-web.png) | ![The input displays a numeric value with its MB unit, on Qt](../images/guide/parsed-input-qt.png) | ![The input displays a numeric value with its MB unit, in a terminal](../images/guide/parsed-input-textual.png) |

```python
from __future__ import annotations

from typing import Optional

import composeui as cui


def memory_mb(text: str) -> int:
    number, factor = text.strip().upper(), 1
    if number.endswith("GB"):
        number, factor = number[:-2], 1000
    elif number.endswith("MB"):
        number = number[:-2]
    return int(number) * factor  # int() raises ValueError, e.g. for "4 XB"


def memory_text(value: int) -> str:
    return f"{value // 1000} GB" if value % 1000 == 0 else f"{value} MB"


@cui.define_view
class LimitsForm(cui.FormView):
    memory: cui.FormParsedInputView[int] = cui.child(
        cui.FormParsedInputView,
        label="Memory",
        parse=memory_mb,
        format=memory_text,
        value=4096,
        invalid_text="Type a memory, e.g. 4 GB",
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.memory.set_validator(self._check_memory, self.memory.editing_finished)

    def _check_memory(self) -> Optional[str]:
        if self.memory.text.strip() == "":
            return "Required"
        value = self.memory.value  # None for a text that `parse` can't read
        return "At least 128 MB" if value is not None and value < 128 else None
```

The view keeps the `text` as the user types it. `value` is what `parse` reads from the text:
`None` while the field is empty, or while `parse` can't read the text. Each read of `value`
runs `parse` again, so keep `parse` quick. Set `value`, or give it when the view is built, and
the field shows the text that `format` writes.

When the user finishes editing, the field writes the value again with `format`: "4gb" becomes
"4 GB". A text that `parse` can't read stays in the field, which
[refuses it](../user-guide/forms.md#values-that-a-field-refuses) with the message `invalid_text`, or
"Not a valid value". The view has no `minimum` or `maximum`: check the range with
[a row's own check](../user-guide/forms.md#check-a-form), and `text` for a required field.

A study saves the `text`, not `value`, and reads `value` from it when it loads. Give `parse`
and `format` when the view is built: they can't change after.

Every backend shows a text field: a `QLineEdit` on Qt, an `Input` on Textual, and a text field
on the web.

## Date input

A `DateInputView` takes a `datetime.date`, for example the first day of a booking, or no
date (`None`).

| Web | Qt | Textual |
| --- | --- | --- |
| ![A calendar icon sits at the end of the field](../images/widgets/DateInputView-web.png) | ![A date field has a calendar button](../images/widgets/DateInputView-qt.png) | ![The date is typed in a terminal field](../images/widgets/DateInputView-textual.png) |

The user types the date in the format that `date_format` gives (`dd`, `MM`, `yyyy`).
ISO 8601 is always understood. The catalogs translate `date_format` as text, so the format
follows the main view's language: "MM/dd/yyyy" in English, "dd/MM/yyyy" in French.

The user can also pick the date from a calendar beside the field:

- **Qt** shows its own calendar. It names the months and days in the system's language.
- **The web** shows [Cally](https://wicky.nillia.ms/cally/), in the colors of the theme and in
  the page's language.
- **Textual** shows ComposeUI's own calendar. It names the months and days with the view's
  `month_names` and `day_names`.

The calendar offers only the dates from `minimum` to `maximum`. The field
[refuses](../user-guide/forms.md#values-that-a-field-refuses) a date typed out of them, and a text
that isn't a date, such as February 31: the text stays, and the field shows as invalid. A form row
says why. `value_changed` reports the dates that the user enters, also out of the limits. It reports
`None` for a field emptied, and once the user leaves the field on a text that isn't a date. On
Textual and the web, the field shows no message about a date half typed while the user is in another
window, as a [decimal field](../user-guide/forms.md#decimal-numbers) does.

### Date range

A `DateRangeInputView` takes a range of dates, for example the days of the trips to show. Its
`value` is a pair: the first and the last day. Either can be `None`, for a range open on that
side. It shows two date fields, each typed or picked as a [date input](#date-input)'s, named by
`start_text` ("Start") and `end_text` ("End").

| Web | Qt | Textual |
| --- | --- | --- |
| ![The first date is September 1, 2014, and the end date is empty](../images/guide/date-range-web.png) | ![The first date is September 1, 2014, and the end date is empty, on Qt](../images/guide/date-range-qt.png) | ![The first date is September 1, 2014, and the end date is empty, in a terminal](../images/guide/date-range-textual.png) |

```python
import datetime

import composeui as cui

days = cui.DateRangeInputView(
    minimum=datetime.date(2014, 9, 1),
    maximum=datetime.date(2014, 9, 30),
    value=(datetime.date(2014, 9, 1), None),
)
# an end set before the start: the start moves to it
first = datetime.date(2014, 8, 31)
assert cui.DateRangeInputView.with_end(days.value, 1, first) == (first, first)
```

- **An end set past the other.** When the user types or picks a date past the other end, the
  other end moves to it, as the user means the date set (`with_end`).
- **In code.** A `value` that ends before it starts raises `ValueError`. `value_changed`
  reports the user's changes only, with both ends.
- **The limits.** As for a date input, the calendars offer only the dates from `minimum` to
  `maximum`, and the view refuses a date typed out of them, for either end.

Qt shows two of its date fields, with a dash between them, as Textual does with its own. The
web shows two daisyUI fields, each with its Cally calendar.

## Slider

A `SliderView` picks a whole number when the user drags a handle, for example a number of
workers. The number goes from `minimum` to `maximum` by `step`. The handle stops only on a
step. The value shows beside the track, so the row is no taller than the other rows.
`value_changed` reports the user's moves. A drag reports its value once the handle rests for
150 ms (`DRAG_REPORT_DELAY_MS`), and on release: the app's work on each step, such as a dashboard
drawn again, would make the handle lag. A key or a click reports at once.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A filled track and a handle set 40 on the web](../images/widgets/SliderView-web.png) | ![A track and a handle set 40 on Qt](../images/widgets/SliderView-qt.png) | ![A terminal slider displays the selected whole number](../images/widgets/SliderView-textual.png) |

Qt shows a horizontal `QSlider`, Textual ComposeUI's own slider, which the arrow keys
move, and the web a range input.

A slider takes at most 2,147,483,647 steps from `minimum` to `maximum`, as many as Qt's sliders
count. A range of more steps raises `ValueError`. To widen a range that way, set a larger `step`
first, then the new `maximum`. This applies to every slider, the range sliders too.

The app's code can't set a `value` out of the limits: it raises `ValueError`. When the code sets a
limit that leaves the value out, the value moves to that limit, without `value_changed`:

```python
import composeui as cui

workers = cui.SliderView(minimum=2, maximum=16, value=12)
workers.maximum = 8
print(workers.value)  # 8

# to set a value out of the limits, change them first
workers.maximum = 32
workers.value = 24
```

Without a `value`, a slider starts at 0, or at the limit nearest to 0.

A [reactive method](../user-guide/reactive-methods.md) that sets a limit of a slider must read the
slider's `value` after that. When it reads the value first, and the limit then moves the value, it
raises `ReactiveLoopError`: the method changed a field that it had read. Set a limit and a value
that depends on it in the same method, the limit first. In two methods, the one that sets the value
can run before the limit fits it.

The track is filled up to the handle. Set `is_filled` to `False` when the value is
a position and not an amount, for example a balance from -1 to 1. The track then shows the same
on both sides of the handle. On Qt, a style that never fills the track, such as `Windows`, looks
the same with both values.

A study saves `value`, `minimum`, `maximum`, and `step`, not `is_filled`. So a study opens with
the range that it was saved with, even when the app sets the range from its data. A saved value out
of the saved range moves to its nearest limit
(see [Versions of the state](../user-guide/saving-and-loading-state.md#versions-of-the-state)).

### Decimal slider

A `FloatSliderView` is a slider for a decimal number, for example an opacity from 0 to 1. It has
the same fields and signal as a `SliderView`, as `float` values.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The opacity slider shows 0.5](../images/guide/decimal-slider-web.png) | ![The opacity slider shows 0.5, on Qt](../images/guide/decimal-slider-qt.png) | ![The opacity slider shows 0.5, in a terminal](../images/guide/decimal-slider-textual.png) |

```python
import composeui as cui

opacity = cui.FloatSliderView(minimum=0.0, maximum=1.0, step=0.1, value=0.5)
assert cui.FloatSliderView.value_at(3, opacity.minimum, opacity.step) == 0.3
```

The steps are exact: three steps of `0.1` give `0.3`, not `0.30000000000000004`. Every value shows
with the same number of decimals: the larger of those of `step` and `minimum`. A `value` that is not
on a step shows at its nearest step. A `nan` or infinite number raises `ValueError`.

### Range slider

A `RangeSliderView` picks a range of whole numbers with two handles, for example the hours
to show. Its `value` is a pair, the low and the high end, from `minimum` to `maximum` by
`step`. A `FloatRangeSliderView` does the same with decimal numbers, with the exact steps of a
[decimal slider](#decimal-slider).

| Values | Web | Qt | Textual |
| --- | --- | --- | --- |
| Whole number | ![The range covers hour 8 to hour 18](../images/guide/integer-range-web.png) | ![The range covers hour 8 to hour 18, on Qt](../images/guide/integer-range-qt.png) | ![The range covers hour 8 to hour 18, in a terminal](../images/guide/integer-range-textual.png) |
| Decimal | ![The distance ranges from 2.5 to 12.0](../images/guide/decimal-range-web.png) | ![The distance ranges from 2.5 to 12.0, on Qt](../images/guide/decimal-range-qt.png) | ![The distance ranges from 2.5 to 12.0, in a terminal](../images/guide/decimal-range-textual.png) |

```python
import composeui as cui

hours = cui.RangeSliderView(minimum=0, maximum=23, value=(8, 18))
distance = cui.FloatRangeSliderView(minimum=0.0, maximum=30.0, step=0.5, value=(2.5, 12.0))
assert distance.value == (2.5, 12.0)
```

- **The handles.** A handle stops on the other: the two never cross. On one another, a press on
  them takes the one that can move away from the end that they are near: the low one in the
  upper half of the track. The ends show beside the track, as a slider's value does.
  `value_changed` reports the user's moves, with both ends: a drag's once the handle rests, as a
  [slider](#slider) does.
- **In code.** A `value` whose low end is above its high end raises `ValueError`, as does a
  decimal end that is not finite, or an end out of the limits. A limit that leaves an end out moves
  it, as a [slider](#slider)'s value. Each end shows at its nearest step. Without a `value`, the
  range is `(0, 100)`, or `(0.0, 1.0)` for decimals, each end moved within the limits: give a
  `value` with other limits.
- **The keys.** On Qt and Textual, a click moves the nearest handle, and the arrow keys move
  the last one pressed, the low one at first. Home moves the low one to the start, and End the
  high one to the end. On the web, each handle is a range input of its own, which the Tab key
  reaches: its keys move it, End as far as the other handle.

Qt paints the two handles on the style's groove, and Textual draws them on ComposeUI's own
slider. The web stacks two range inputs on one track, named by `low_text` ("From") and
`high_text` ("To").
