# Test your widget

`composeui.testing` has ready-made tests for two kinds of widgets. You describe your widget once per
backend, and the same tests run on each one:

- **A widget that shows a value** and lets the user change it, such as a slider, a field or a row of
  stars: see [Describe your widget](#describe-your-widget).
- **A widget that shows rows** and lets the user select them with a click, such as a list or a
  table: see
  [Describe a widget whose user selects rows](#describe-a-widget-whose-user-selects-rows).

For another widget, such as a gauge, write
[your own tests](#write-your-own-tests) with the same tools.

## Install the test tools

```bash
uv add --dev "composeui[testing]"     # or: pip install "composeui[testing]"
```

The `testing` extra installs pytest, pytest-asyncio, pytest-qt and the HTTP client of Starlette's
test client. Install the extras of the backends that your widget supports too, such as `pyside6`.
Set the environment variable `QT_QPA_PLATFORM=offscreen` to run the tests of Qt without a display.

pytest-qt stops pytest when no Qt is installed. For a widget without Qt, add
`addopts = "-p no:pytest-qt"` to the `[tool.pytest.ini_options]` table of `pyproject.toml`.

## Describe your widget

For each backend, write a class that says how to read the value and how to change it. Then write a
class of tests that names these classes, and gives the values to try. This example tests a row of
stars on the web:

```python
from __future__ import annotations

from collections.abc import Mapping

import attrs
from markupsafe import Markup

import composeui as cui
from composeui.testing import ValueWidgetTests
from composeui.testing.web import Element, WebTools
from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer, is_index


@cui.define_view(renderer_key="acme_stars.stars", web=f"{__name__}:StarsRenderer")
class StarsView(cui.View):
    """A note that the user gives, up to 5 stars."""

    stars: int = 0
    noted: cui.Signal[int] = attrs.field(factory=cui.Signal)


class StarsRenderer(WebRenderer[StarsView]):
    _role = "stars"

    def __init__(self, view: StarsView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"stars": self._mark_dirty})

    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            '<div {}><input type="range" max="5" name="stars" value="{}"'
            ' hx-post="/_composeui/widget/{}" hx-trigger="change" data-post-event'
            ' hx-swap="none"{}><span>{}</span></div>'
        ).format(
            self._root_attributes(oob=oob),
            self._view.stars,
            self.widget_id,
            Markup("" if self.is_enabled else " disabled"),
            self._view.stars,
        )

    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        stars = form.get("stars", "")
        if event != "change" or not is_index(stars) or int(stars) > 5:
            super().dispatch(event, form)  # refuses the post
        before = self._view.stars
        with self.giving_back():
            self._view.stars = int(stars)
        if self._view.stars != before:
            self._view.noted.emit(self._view.stars)


class StarsOnWeb(WebTools):
    def shown(self, widget: Element) -> str:
        return widget.text

    async def change(self, widget: Element) -> None:
        await self.send(event="change", stars="4")


class TestStars(ValueWidgetTests):
    backends = {"web": StarsOnWeb}
    field = "stars"
    signal = "noted"
    code_value = 2
    user_value = 4

    def build(self) -> StarsView:
        return StarsView(stars=1)
```

- **`shown`** reads the value as the user sees it. Read the text drawn, not a field of the widget
  that can differ from it.
- **`change`** does what the user does. It must give `user_value` in one change: three presses of an
  arrow report three values. When the widget reports later, wait for the end of its delay in
  `change`, such as its timer stopped. Don't wait for the value or the signal: some tests check that
  none comes.
- **`backends`** names each backend that must show your widget. A backend without a renderer fails.
  It isn't skipped: a mistake in an entry point shows here.
- **`field`** names the field that holds the value, and **`signal`** the signal that reports the
  user's change. The signal must give the field's value, and nothing else.
- **`code_value`** is a value that the app sets. `build` gives a view with a third value. When the
  widget has only two values, such as a check box, give `code_value` and `user_value` the same one.
- **`also_set`** gives a value for each other field that can change the value shown, such as
  `{"maximum": 3}` for a slider. It is empty by default.
- **`text_of`** gives the text that your widget shows for a value. Write it when `str(value)` isn't
  that text, such as for "4 / 5".

For a view that a script draws with a [`WebWidget`](../user-guide/javascript-widgets.md), the page
holds each field in an input, as JSON. `change` posts the field as the page does, and `shown` reads
that input:

```python
from composeui.testing.web import Element, WebTools


class DialOnWeb(WebTools):
    def shown(self, widget: Element) -> str:
        fields = {part.attributes.get("data-field"): part for part in widget.descendants}
        return fields["value"].attributes["value"] or ""

    async def change(self, widget: Element) -> None:
        await self.send(event="input", field="value", value="4")
```

On Qt and Textual, `press` and `click` do the gesture. `press` gives the focus to the widget first:

```python
from qtpy.QtCore import Qt

from composeui.testing.qt import QtTools
from composeui.testing.textual import TextualTools


class StarsOnQt(QtTools):
    def shown(self, widget):
        return widget.label.text()

    async def change(self, widget):
        await self.press(widget.slider, Qt.Key.Key_4)


class StarsOnTextual(TextualTools):
    def shown(self, widget):
        return str(widget.render())

    async def change(self, widget):
        await self.press(widget, "4")
```

Here, `widget` is the widget that your renderer makes. It takes the key 4 as 4 stars, and on Qt it
has its own `label` and `slider`. A plain `QSlider` takes only the arrows, Home and End. For another
gesture, such as a drag, use `self.qtbot` of pytest-qt or `self.pilot` of Textual.

## Describe a widget whose user selects rows

Base your class of tests on `SelectionWidgetTests`. In the tools of each backend, write `select`
and `selected` in place of `change` and `shown`. This example tests a list of rooms on the web:

```python
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import attrs
from markupsafe import Markup

import composeui as cui
from composeui.testing import SelectionWidgetTests
from composeui.testing.web import Element, WebTools
from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer, is_index


@cui.define_view(renderer_key="acme_rooms.rooms", web=f"{__name__}:RoomsRenderer")
class RoomsView(cui.View):
    """Rooms, one of which the user picks."""

    rooms: list[str] = attrs.field(factory=list)
    room: str = ""
    picked: cui.Signal[str] = attrs.field(factory=cui.Signal)


class RoomsRenderer(WebRenderer[RoomsView]):
    _role = "rooms"

    def __init__(self, view: RoomsView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"rooms": self._mark_dirty, "room": self._mark_dirty})

    def to_html(self, *, oob: bool = False) -> Markup:
        row = Html(
            '<button type="button" name="row" value="{}" aria-pressed="{}"'
            ' hx-post="/_composeui/widget/{}" data-post-event hx-swap="none"{}>{}</button>'
        )
        disabled = Markup("" if self.is_enabled else " disabled")
        rows = [
            row.format(
                position,
                "true" if room == self._view.room else "false",
                self.widget_id,
                disabled,
                room,
            )
            for position, room in enumerate(self._view.rooms)
        ]
        return Html("<div {}>{}</div>").format(self._root_attributes(oob=oob), Markup("").join(rows))

    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        row = form.get("row", "")
        if event != "click" or not is_index(row) or int(row) >= len(self._view.rooms):
            super().dispatch(event, form)  # refuses the post
        before = self._view.room
        with self.giving_back():
            self._view.room = self._view.rooms[int(row)]
        if self._view.room != before:
            self._view.picked.emit(self._view.room)


class RoomsOnWeb(WebTools):
    def selected(self, widget: Element) -> list[str]:
        rows = widget.descendants
        return [row.text for row in rows if row.attributes.get("aria-pressed") == "true"]

    async def select(self, widget: Element, position: int) -> None:
        rows = [part for part in widget.descendants if part.tag == "button"]
        await self.send(event="click", row=rows[position].attributes["value"] or "")


class TestRooms(SelectionWidgetTests):
    backends = {"web": RoomsOnWeb}
    field = "room"
    signal = "picked"
    rows = "rooms"
    other_rows = ["Attic", "Bedroom", "Hall"]

    def build(self) -> RoomsView:
        return RoomsView(rooms=["Hall", "Kitchen", "Attic"], room="Hall")

    def selection_of(self, view: Any, positions: Sequence[int]) -> Any:
        return view.rooms[positions[0]]
```

- **`selected`** reads the texts of the rows that look selected, in any order.
- **`select`** clicks the row at a position, from 0. The tests call it while the widget is disabled
  too. On the web, post what the click posts, even when the disabled row no longer holds it in an
  attribute, such as `hx-vals`.
- **`build`** gives a view of three rows or more, with the first one alone selected.
- **`field`** names the field that holds the selection, and **`signal`** the signal that reports
  the user's selection. The signal must give the field's value, and nothing else.
- **`rows`** names the field that holds the rows. **`other_rows`** holds two rows or
  more that the app gives in their place, with another text for the first two.
- **`selection_of`** gives the field's value for the rows at `positions`, the lowest first. There is
  one position, or any number with `selects_several`, none included. Don't write it for a field that
  holds the list of positions, such as `[0, 2]`.
- **`text_of(view, position)`** gives the text that `selected` reads for a row. Write it when the
  row isn't that text itself: `return view.rooms[position].name`.
- **`selects_several`** is `True` for a widget where a click adds a row to those selected, and a
  second click removes it. Without it, a click on a row takes the place of the row selected.
- **`also_set`** and **`backends`** are those of a widget that shows a value.

On Qt and Textual, click the row itself. Here, the widget is a `QListWidget` on Qt, and a container
with a `Static` per row on Textual:

```python
from composeui.testing.qt import QtTools
from composeui.testing.textual import TextualTools


class RoomsOnQt(QtTools):
    def selected(self, widget):
        return [item.text() for item in widget.selectedItems()]

    async def select(self, widget, position):
        place = widget.visualItemRect(widget.item(position)).center()
        await self.click(widget, widget.viewport().mapTo(widget, place))


class RoomsOnTextual(TextualTools):
    def selected(self, widget):
        return [str(row.content) for row in widget.children if row.has_class("-selected")]

    async def select(self, widget, position):
        await self.click(widget.children[position])
```

## What the tests check

Both kinds of widgets have these tests. For a widget whose user selects rows, the value is the
selection:

| Test | What it checks |
| --- | --- |
| `test_it_shows_the_app_s_value_and_reports_only_the_user_s` | The widget shows the value that the app sets, and the signal doesn't report it. On the web, the page is sent the widget. The signal reports the user's change once. |
| `test_it_takes_no_change_while_disabled` | The user can't change a disabled widget. Once enabled again, it works. |
| `test_it_shows_the_view_s_value_again_when_the_view_refuses_the_user_s` | When a validator refuses the user's value, the widget shows the value from before, and the signal reports nothing. |
| `test_it_shows_and_reports_the_value_that_a_converter_gives` | When a converter changes the user's value, the widget shows the converted value, and the signal reports it. With two values only, the converter takes the change back, and the signal reports nothing. |
| `test_it_shows_the_value_of_a_study_that_the_user_opens` | A study saved, then opened, gives the value back, and the signal doesn't report it. It is skipped for a field with `omit`, which a study doesn't hold. |
| `test_it_shows_the_view_s_value_after_a_change_of_another_field` | After a change of a field of `also_set`, the widget shows the value of the view, and the signal reports nothing. It is skipped when `also_set` is empty. |

A widget whose user selects rows has these tests too:

| Test | What it checks |
| --- | --- |
| `test_each_click_takes_the_place_of_the_row_selected_or_adds_and_removes_it` | A click takes the place of the row selected or, with `selects_several`, adds its row and then removes it. The signal reports each click once, also after the app changed the selection. With `selects_several`, the app selects several rows too, then none. |
| `test_a_click_selects_the_row_shown_there_once_the_app_gave_other_rows` | Once the app gave other rows, the rows that look selected are still those of the view, and the signal reports nothing. A click then selects the new row at its place, not the old one. |

When a test fails, [Rules for a widget of your own](extending.md#rules-for-a-widget-of-your-own)
says what the renderer must do.

The tests don't see everything:

- **The JavaScript of a page.** No browser runs: `send` posts what the page's script would post.
  Test the script in a browser, such as with [Playwright](https://playwright.dev/python/).
- **What the page shows right after the user's change,** on the web. The tests read the page again,
  as a reload does. When no script shows the new value, set the field inside `giving_back()`, which
  sends it to the page.
- **A drawing,** such as a 3D view. Compare images in a browser, or on a virtual display for Qt.
- **What a disabled widget looks like.** On the web, the tests check that the server refuses the
  change, not that the element has the `disabled` attribute.
- **A change that changes nothing,** such as a click on the star already chosen. The signal must
  report nothing then.
- **The rows that aren't selected.** A widget that leaves an old row on the screen, once the app
  gave fewer rows, passes.
- **An empty selection** of a widget that selects one row: from the app, or from a second click.
- **What is special to your widget,** such as the step of a slider, or a table's sort, its filters,
  a double click or Shift and a click. Write a test for it.

## Write your own tests

A test that takes `tools` runs on each backend of `backends`. Add it to your class of tests, or to a
class based on `WidgetTests`, which has no ready-made test. This one tests a label, which the user
can't change:

```python
import pytest

import composeui as cui
from composeui.testing import WidgetTests
from composeui.testing.web import WebTools


class LabelOnWeb(WebTools):
    def shown(self, widget):
        return widget.text


class TestLabel(WidgetTests):
    backends = {"web": LabelOnWeb}

    @pytest.mark.asyncio
    async def test_the_label_follows_the_app(self, tools):
        view = cui.LabelView(text="Running")
        async with tools.open(view):
            async with tools.by_code():
                view.text = "Done"
            assert tools.read() == "Done"
```

- **`open`** shows the view in a window until the block ends. It takes a main view too.
  For a test that opens a study with `tools.main_view.load_state`, give it `build=`, a function that
  makes the view of a new study, such as `self.build` of `ValueWidgetTests`.
- **`by_code`** waits until the widget has taken what the block sets. On the web, it also checks
  that the page is sent the widget when it changes.
- **`read`** calls your `shown` with the widget shown now, and **`work`** calls your `change`.
- **`widget`** gives the widget, or the element of the page on the web.

The [API reference](../api/testing.md) lists the other tools, such as the `attributes` and the
`descendants` of an `Element`.
