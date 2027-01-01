# Test your widget

`composeui.testing` has ready-made tests for a widget that shows a value and lets the user change
it, such as a slider, a field or a row of stars. You describe your widget once per backend, and the
same tests run on each one.

For another widget, such as a gauge or a table, write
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
        return fields["value"].attributes["value"]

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

## What the tests check

| Test | What it checks |
| --- | --- |
| `test_it_shows_the_app_s_value_and_reports_only_the_user_s` | The widget shows the value that the app sets, and the signal doesn't report it. On the web, the page is sent the widget. The signal reports the user's change once. |
| `test_it_takes_no_change_while_disabled` | The user can't change a disabled widget. Once enabled again, it works. |
| `test_it_shows_the_view_s_value_again_when_the_view_refuses_the_user_s` | When a validator refuses the user's value, the widget shows the value from before, and the signal reports nothing. |
| `test_it_shows_and_reports_the_value_that_a_converter_gives` | When a converter changes the user's value, the widget shows the converted value, and the signal reports it. With two values only, the converter takes the change back, and the signal reports nothing. |
| `test_it_shows_the_value_of_a_study_that_the_user_opens` | A study saved, then opened, gives the value back, and the signal doesn't report it. It is skipped for a field with `omit`, which a study doesn't hold. |
| `test_it_shows_the_view_s_value_after_a_change_of_another_field` | After a change of a field of `also_set`, the widget shows the value of the view, and the signal reports nothing. It is skipped when `also_set` is empty. |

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
- **What is special to your widget,** such as the step of a slider. Write a test for it.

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
