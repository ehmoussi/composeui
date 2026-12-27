"""Tests of the order of the user's keys on Textual: to delete with `textualcore/keyorder.py`.

Each test sends its keys at once, on the app's thread: the app takes none before the last, as
when a callback kept it busy meanwhile.
"""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import asyncio
import time
from typing import TYPE_CHECKING, Any

from textual import events
from textual.app import App
from textual.screen import ModalScreen
from textual.widgets import Input
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ButtonView,
    DialogView,
    FloatInputView,
    FormInputView,
    FormView,
    InputView,
    MainView,
    Menu,
    TypedFormDialogView,
    child,
    define_view,
)
from composeui.textualcore import keyorder
from composeui.textualcore.widgets.composeinput import ComposeInput
from tests.textualcore.support import _app_of, _type_at_once, _wait_until, _widget

if TYPE_CHECKING:
    from collections.abc import Callable

    from textual.app import ComposeResult
    from textual.pilot import Pilot
    from textual.widget import Widget


@define_view
class _NameForm(FormView):
    name: FormInputView = child(FormInputView, text="old")


@define_view
class _NameDialog(TypedFormDialogView[_NameForm]):
    form: _NameForm = child(_NameForm)


@define_view
class _KeysMenu(Menu):
    act: ActionView = child(ActionView, text="Act", shortcut="F2")


@define_view
class _KeysMainView(MainView):
    menu: _KeysMenu = child(_KeysMenu)
    first: InputView = child(InputView, text="x")
    second: FloatInputView = child(FloatInputView, value=1.234)
    button: ButtonView = child(ButtonView, text="Go")
    last: InputView = child(InputView, text="z")
    dialog: _NameDialog = child(_NameDialog)
    question: DialogView = child(DialogView)


async def _focus(pilot: Pilot[Any], widget: Widget) -> None:
    widget.focus()
    await _wait_until(pilot, lambda: pilot.app.focused is widget)
    await pilot.pause()  # its text selected, as it got the focus


async def _sleep_until(condition: Callable[[], bool]) -> None:
    """Wait until `condition` holds, as `_wait_until` does, while a widget's handler doesn't end.

    `_wait_until` can't: the pilot's pause waits until each widget has handled its messages.
    """
    for _ in range(200):
        if condition():
            return
        await asyncio.sleep(0.05)
    assert condition()


def _click(widget: Widget) -> list[events.Event]:
    x, y = widget.region.center
    where = (None, int(x), int(y), 0, 0, 1, False, False, False)
    return [events.MouseDown(*where), events.MouseUp(*where)]


class _PlainApp(App[None]):
    @override
    def compose(self) -> ComposeResult:
        yield Input("x", id="first")
        yield Input("1.234", id="second")


@pytest.mark.asyncio
async def test_textual_alone_still_mixes_the_keys_up() -> None:
    # once the "5" lands in the second field, delete the workaround, as `keyorder.py` says
    app = _PlainApp()
    async with app.run_test() as pilot:
        first = app.query_one("#first", Input)
        second = app.query_one("#second", Input)
        await _focus(pilot, first)
        _type_at_once(app, "tab", "end", "5")
        await _wait_until(pilot, lambda: "5" in first.value + second.value)

        assert "5" in first.value
        assert second.value == "1.234"


@pytest.mark.asyncio
async def test_a_key_typed_after_tab_goes_to_the_next_field() -> None:
    view = _KeysMainView()
    app = _app_of(view)
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        _type_at_once(app, "tab", "end", "5", "tab", "tab", "end", "6")
        await _wait_until(pilot, lambda: "6" in view.first.text + view.last.text)

        assert (view.first.text, view.second.value, view.last.text) == ("x", 1.2345, "z6")


@pytest.mark.asyncio
async def test_a_paste_and_a_click_wait_for_the_key_before_them() -> None:
    view = _KeysMainView()
    app = _app_of(view)
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        _type_at_once(app, "tab")
        app.post_message(events.Paste("7"))
        _type_at_once(app, "tab")
        for event in _click(_widget(view.last)):
            app.post_message(event)
        _type_at_once(app, "end", "8")
        await _wait_until(pilot, lambda: "8" in view.first.text + view.last.text)

        assert (view.first.text, view.second.value, view.last.text) == ("x", 7.0, "z8")


@pytest.mark.asyncio
@pytest.mark.parametrize("opens_with", ["shortcut", "button"])
async def test_keys_typed_as_a_dialog_opens_and_closes_go_to_the_screen_on_top(
    opens_with: str,
) -> None:
    view = _KeysMainView()
    view.menu.act.triggered.connect(view.dialog.open)
    view.button.clicked.connect(view.dialog.open)
    app = _app_of(view)
    is_button = opens_with == "button"
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.button if is_button else view.last))
        # the first Tab goes to the dialog's field, one more from the button to the last field
        back = ["escape", "tab"] if is_button else ["escape"]
        _type_at_once(app, "enter" if is_button else "f2", "tab", "5", *back, "end", "6")
        await _wait_until(pilot, lambda: "6" in view.last.text)

        assert not view.dialog.is_visible
        assert (view.dialog.form.name.text, view.last.text) == ("5", "z6")


@pytest.mark.asyncio
async def test_a_key_typed_after_enter_waits_for_what_the_field_reports() -> None:
    view = _KeysMainView()
    view.first.editing_finished.connect(view.dialog.open)
    app = _app_of(view)
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        # the dialog opens once the field handled its own message of the Enter key
        _type_at_once(app, "y", "enter", "7", "tab", "5")
        await _wait_until(pilot, lambda: "5" in view.first.text + view.dialog.form.name.text)

        assert (view.first.text, view.dialog.form.name.text) == ("y", "5")


class _NameScreen(ModalScreen[None]):
    @override
    def compose(self) -> ComposeResult:
        yield Input(id="name")


@pytest.mark.asyncio
async def test_a_key_typed_after_an_answer_goes_to_the_screen_that_the_answer_opens() -> None:
    view = _KeysMainView()
    app = _app_of(view)

    def ask_name() -> None:
        app.push_screen(_NameScreen())

    view.first.editing_finished.connect(view.question.open)
    view.question.accepted.connect(ask_name)
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        # the question closes first, then its answer reaches the field that asked it
        _type_at_once(app, "y", "enter", "enter", "5", "6")
        await _wait_until(
            pilot,
            lambda: "6" in view.first.text + "".join(i.value for i in app.screen.query(Input)),
        )

        assert view.first.text == "y"
        assert app.screen.query_one("#name", Input).value == "56"


@pytest.mark.asyncio
async def test_a_key_typed_after_a_paste_waits_for_what_the_field_reports() -> None:
    view = _KeysMainView()
    view.first.text_changed.connect(view.dialog.open)
    app = _app_of(view)
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        app.post_message(events.Paste("7"))
        _type_at_once(app, "8", "tab", "5")
        await _wait_until(pilot, lambda: "5" in view.first.text + view.dialog.form.name.text)

        assert (view.first.text, view.dialog.form.name.text) == ("7", "5")


@pytest.mark.asyncio
async def test_keys_keep_their_order_when_their_callbacks_take_long(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # more checks pass than those that tell a stuck key, in all and during the first callback
    monkeypatch.setattr(keyorder, "_CHECK_SECONDS", 0.01)
    delays = iter([0.2])
    view = _KeysMainView()
    view.first.text_changed.connect(lambda: time.sleep(next(delays, 0.02)))
    app = _app_of(view)
    digits = "0123456789" * 2
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        _type_at_once(app, *(key for digit in digits for key in (digit, "home")))
        await _wait_until(pilot, lambda: len(view.first.text) == len(digits))

        assert view.first.text == digits[::-1]


@pytest.mark.asyncio
async def test_a_key_whose_handler_waits_does_not_block_the_next_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []
    answers = {"f5": asyncio.Event(), "f6": asyncio.Event()}

    async def wait_for_answer(_widget: ComposeInput, event: events.Key) -> None:
        if event.key in answers:
            seen.append(event.key)
            await answers[event.key].wait()
            seen.append(f"{event.key} answered")

    monkeypatch.setattr(ComposeInput, "on_key", wait_for_answer, raising=False)
    view = _KeysMainView()
    view.menu.act.triggered.connect(lambda: seen.append("acted"))
    app = _app_of(view)
    async with app.run_test() as pilot:
        await _focus(pilot, _widget(view.first))
        try:
            _type_at_once(app, "f5")
            await _sleep_until(lambda: seen == ["f5"])
            app.screen.set_focus(_widget(view.last))  # the first field handles nothing more
            _type_at_once(app, "f2")
            await _sleep_until(lambda: seen == ["f5", "acted"])

            # the late end of a key doesn't let one go that waits for another
            monkeypatch.setattr(keyorder, "_STUCK_CHECKS", 10_000)
            _type_at_once(app, "f6", "f2")
            await _sleep_until(lambda: seen[-1] == "f6")
            app.screen.set_focus(_widget(view.button))  # nor does the last one
            answers["f5"].set()
            await _sleep_until(lambda: seen[-1] == "f5 answered")
            await asyncio.sleep(0.5)  # time for a wrong key to act
        finally:
            for answer in answers.values():
                answer.set()  # the app can't end before
        await _wait_until(pilot, lambda: seen.count("acted") == 2)

        assert seen == ["f5", "acted", "f6", "f5 answered", "f6 answered", "acted"]


@pytest.mark.asyncio
async def test_a_key_acts_after_one_that_removes_the_focused_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(keyorder, "_STUCK_CHECKS", 10_000)  # not once it gave up waiting
    view = _KeysMainView()
    seen: list[str] = []
    app = _app_of(view)
    first = _widget(view.first)

    def remove() -> None:
        seen.append("acted")
        first.remove()

    view.menu.act.triggered.connect(remove)
    async with app.run_test() as pilot:
        await _focus(pilot, first)
        _type_at_once(app, "f2", "f2")
        await _wait_until(pilot, lambda: seen == ["acted", "acted"])

        assert not first.is_attached
