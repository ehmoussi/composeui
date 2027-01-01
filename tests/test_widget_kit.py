"""The tests that `composeui.testing` gives the author of a widget, on widgets of ComposeUI."""

from __future__ import annotations

import enum
import inspect
import json
import sys
from typing import TYPE_CHECKING, Any, ClassVar, Optional

import pytest

pytest.importorskip("qtpy")
pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")
pytest.importorskip("starlette")
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import attrs
from qtpy.QtCore import QPoint, Qt
from qtpy.QtWidgets import QCheckBox, QWidget
from textual.containers import Container
from textual.widgets import Button
from typing_extensions import override

import composeui as cui
from composeui.core.backend import take_value
from composeui.testing import ValueWidgetTests, WidgetTests
from composeui.testing.qt import QtTools
from composeui.testing.textual import TextualTools
from composeui.testing.web import Element, WebTools, find_element
from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer
from tests.knob import KnobView

if TYPE_CHECKING:
    from collections.abc import Mapping
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from markupsafe import Markup
    from qtpy.QtWidgets import QLineEdit
    from textual.widgets import Input

    from composeui.qtcore.widgets.qchecklist import QCheckList
    from composeui.qtcore.widgets.qvalueslider import QValueSlider
    from composeui.testing.base import Tools
    from composeui.textualcore.widgets.composechecklist import ComposeCheckList


class _SliderOnQt(QtTools):
    @override
    def shown(self, widget: QValueSlider) -> str:
        return widget.shown_text()

    @override
    async def change(self, widget: QValueSlider) -> None:
        await self.press(widget, Qt.Key.Key_End)


class _SliderOnTextual(TextualTools):
    @override
    def shown(self, widget: Any) -> str:
        # the track's ─━●, then the value
        return str(widget.render()).lstrip("\u2500\u2501\u25cf").strip()

    @override
    async def change(self, widget: Any) -> None:
        await self.press(widget, "end")


class _SliderOnWeb(WebTools):
    @override
    def shown(self, widget: Element) -> str:
        return widget.text

    @override
    async def change(self, widget: Element) -> None:
        await self.send(event="change", value="10")


class TestSlider(ValueWidgetTests):
    backends: ClassVar = {"qt": _SliderOnQt, "textual": _SliderOnTextual, "web": _SliderOnWeb}
    field = "value"
    signal = "value_changed"
    code_value = 7
    user_value = 10
    also_set: ClassVar = {"maximum": 3, "minimum": 6}

    @override
    def build(self) -> cui.SliderView:
        return cui.SliderView(maximum=10, value=5)

    def test_a_backend_without_a_renderer_fails(self, request: pytest.FixtureRequest) -> None:
        with pytest.raises(pytest.fail.Exception, match=r"QT .*'tests_kit\.dial'"):
            _SliderOnQt(request).open(_DialView())


class _FieldOnQt(QtTools):
    @override
    def shown(self, widget: QLineEdit) -> str:
        return widget.text()

    @override
    async def change(self, widget: QLineEdit) -> None:
        widget.selectAll()
        self.qtbot.keyClicks(widget, "9")
        await self.press(widget, Qt.Key.Key_Return)


class _FieldOnTextual(TextualTools):
    @override
    def shown(self, widget: Input) -> str:
        return widget.value

    @override
    async def change(self, widget: Input) -> None:
        await self.press(widget, "ctrl+shift+a", "9", "enter")


class _FieldOnWeb(WebTools):
    @override
    def shown(self, widget: Element) -> str:
        return widget.attributes["value"] or ""

    @override
    async def change(self, widget: Element) -> None:
        for event in ("input", "change"):
            await self.send(event=event, value="9")


class TestTextField(ValueWidgetTests):
    backends: ClassVar = {"qt": _FieldOnQt, "textual": _FieldOnTextual, "web": _FieldOnWeb}
    field = "text"
    signal = "text_edited"
    code_value = "seven"
    user_value = "9"

    @override
    def build(self) -> cui.InputView:
        return cui.InputView(text="five")


class _BoxOnQt(QtTools):
    @override
    def shown(self, widget: QCheckBox) -> str:
        return str(widget.isChecked())

    @override
    async def change(self, widget: QCheckBox) -> None:
        await self.press(widget, Qt.Key.Key_Space)


class _BoxOnTextual(TextualTools):
    @override
    def shown(self, widget: Any) -> str:
        return str(widget.value)

    @override
    async def change(self, widget: Any) -> None:
        await self.press(widget, "space")


class _BoxOnWeb(WebTools):
    @override
    def shown(self, widget: Element) -> str:
        return str(any("checked" in part.attributes for part in widget.descendants))

    @override
    async def change(self, widget: Element) -> None:
        await self.send(event="change", checked="on")


class TestCheckBox(ValueWidgetTests):
    """A widget of two values only."""

    backends: ClassVar = {"qt": _BoxOnQt, "textual": _BoxOnTextual, "web": _BoxOnWeb}
    field = "is_checked"
    signal = "toggled"
    code_value = True
    user_value = True

    @override
    def build(self) -> cui.CheckBoxView:
        return cui.CheckBoxView(text="Sound")


class _ChecksOnQt(QtTools):
    @override
    def shown(self, widget: QCheckList) -> str:
        return " ".join(box.text() for box in widget.boxes if box.isChecked())

    @override
    async def change(self, widget: QCheckList) -> None:
        box = widget.boxes[-1]
        await self.click(box, QPoint(box.width() - 4, box.height() // 2))


class _ChecksOnTextual(TextualTools):
    @override
    def shown(self, widget: ComposeCheckList) -> str:
        choices = widget.choices
        return " ".join(
            str(choice.prompt)
            for choice in choices.options
            if choice.value in choices.selected  # type: ignore[attr-defined]  # ty: ignore[unresolved-attribute]
        )

    @override
    async def change(self, widget: ComposeCheckList) -> None:
        await self.press(widget.choices, "end", "space")


class _ChecksOnWeb(WebTools):
    @override
    def shown(self, widget: Element) -> str:
        return " ".join(
            label.text.strip()
            for label in _labels(widget)
            if any("checked" in part.attributes for part in label.descendants)
        )

    @override
    async def change(self, widget: Element) -> None:
        (box,) = [part for part in _labels(widget)[-1].descendants if part.tag == "input"]
        posted: dict[str, str] = json.loads(box.attributes["hx-vals"] or "")
        await self.send(**posted, checked="on")


def _labels(check_list: Element) -> list[Element]:
    return [part for part in check_list.descendants if part.tag == "label"]


class TestCheckList(ValueWidgetTests):
    backends: ClassVar = {"qt": _ChecksOnQt, "textual": _ChecksOnTextual, "web": _ChecksOnWeb}
    field = "selected"
    signal = "selected_changed"
    code_value: ClassVar = ["steel", "wood"]
    user_value: ClassVar = ["steel", "glass"]
    also_set: ClassVar = {"values": {"Wood": "wood", "Glass": "glass"}}

    @override
    def build(self) -> cui.CheckListView[str]:
        values = {"Steel": "steel", "Wood": "wood", "Glass": "glass"}
        return cui.CheckListView(values=values, selected=["steel"])

    @override
    def text_of(self, value: Any) -> str:
        return " ".join(text.capitalize() for text in value)


class _ScriptOnWeb(WebTools):
    """The tools of a view that a script draws: the page holds each field in an input."""

    @override
    def shown(self, widget: Element) -> str:
        (held,) = [
            part for part in widget.descendants if part.attributes.get("data-field") == "value"
        ]
        return held.attributes["value"] or ""

    @override
    async def change(self, widget: Element) -> None:
        await self.send(event="input", field="value", value="10")


class TestScript(ValueWidgetTests):
    backends: ClassVar = {"web": _ScriptOnWeb}
    field = "value"
    signal = "value_changed"
    code_value = 7
    user_value = 10
    also_set: ClassVar = {"maximum": 8}

    @override
    def build(self) -> KnobView:
        return KnobView(value=5)


class _ClicksOnQt(QtTools):
    pass


class _ClicksOnTextual(TextualTools):
    pass


class TestButton(WidgetTests):
    """A test of the author's own, with the tools alone."""

    backends: ClassVar = {"qt": _ClicksOnQt, "textual": _ClicksOnTextual}

    @pytest.mark.asyncio
    async def test_each_click_is_reported_once(self, tools: Any) -> None:
        view = cui.ButtonView(text="Run")
        clicks: list[None] = []
        view.clicked.connect(lambda: clicks.append(None))
        async with tools.open(view):
            await tools.click(tools.widget())
            assert len(clicks) == 1
            await tools.click(tools.widget())  # soon after, which a user does too
            assert len(clicks) == 2


class _Defect(enum.Enum):
    """What the dial below does wrong."""

    REPORTS_THE_APP = enum.auto()
    REPORTS_NOTHING = enum.auto()
    REPORTS_WHAT_THE_VIEW_REFUSED = enum.auto()
    REPORTS_BEFORE_THE_CONVERTER = enum.auto()
    WORKS_WHILE_DISABLED = enum.auto()
    KEEPS_THE_USER_S = enum.auto()
    SHOWS_ITS_LIMIT = enum.auto()
    SENDS_NOTHING = enum.auto()
    IGNORES_THE_APP = enum.auto()
    STAYS_DISABLED = enum.auto()


@cui.define_view(renderer_key="tests_kit.dial", web="tests.test_widget_kit:_Dial")
class _DialView(cui.View):
    defect: Optional[_Defect] = attrs.field(default=None, on_setattr=attrs.setters.NO_OP)
    value: int = 5
    limit: int = 10
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


class _Dial(WebRenderer[_DialView]):
    """A dial that shows its value."""

    _role = "dial"

    def __init__(self, view: _DialView) -> None:
        super().__init__(view)
        self._shown = str(view.value)
        self._refresh_dispatcher.update({"value": self._show, "limit": self._show_limit})

    def _show(self, view: _DialView, widget: str, value: int) -> None:
        if view.defect is not _Defect.IGNORES_THE_APP:
            self._shown = str(value)
        if view.defect is not _Defect.SENDS_NOTHING:
            self._mark_dirty(view, widget, value)
        if view.defect is _Defect.REPORTS_THE_APP:
            view.value_changed.emit(value)

    def _show_limit(self, view: _DialView, widget: str, limit: int) -> None:
        if view.defect is _Defect.SHOWS_ITS_LIMIT:
            self._shown = str(limit)
            self._mark_dirty(view, widget, limit)
        elif view.defect is _Defect.REPORTS_THE_APP:
            view.value_changed.emit(view.value)

    @property
    @override
    def takes_events(self) -> bool:
        return self._view.defect is _Defect.WORKS_WHILE_DISABLED or super().takes_events

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return Html("<p {}>{}</p>").format(self._root_attributes(oob=oob), self._shown)

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        defect, value = self._view.defect, int(form["value"])
        if defect is _Defect.STAYS_DISABLED:
            return
        if defect is _Defect.REPORTS_NOTHING:
            self._view.value = value
            return
        if defect in (_Defect.REPORTS_WHAT_THE_VIEW_REFUSED, _Defect.REPORTS_BEFORE_THE_CONVERTER):
            self._view.value_changed.emit(value)
            with self.stop_refresh():
                self._view.value = value
            self._shown = str(self._view.value)
            return
        take_value(self, self._view, value)
        self._shown = str(value) if defect is _Defect.KEEPS_THE_USER_S else str(self._view.value)


class _DialOnWeb(WebTools):
    @override
    def shown(self, widget: Element) -> str:
        return widget.text

    @override
    async def change(self, widget: Element) -> None:
        await self.send(event="change", value="10")


class _DialRules(ValueWidgetTests):
    field = "value"
    signal = "value_changed"
    code_value = 7
    user_value = 10
    also_set: ClassVar = {"limit": 3}

    def __init__(self, defect: _Defect | None) -> None:
        self._defect = defect

    @override
    def build(self) -> _DialView:
        return _DialView(defect=self._defect)


_SHOWS = "test_it_shows_the_app_s_value_and_reports_only_the_user_s"
_DISABLED = "test_it_takes_no_change_while_disabled"
_REFUSED = "test_it_shows_the_view_s_value_again_when_the_view_refuses_the_user_s"
_CONVERTED = "test_it_shows_and_reports_the_value_that_a_converter_gives"
_STUDY = "test_it_shows_the_value_of_a_study_that_the_user_opens"
_OTHER_FIELD = "test_it_shows_the_view_s_value_after_a_change_of_another_field"


async def _run(
    rule: str, defect: _Defect | None, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    test, tools = getattr(_DialRules(defect), rule), _DialOnWeb(request)
    await (test(tools, tmp_path) if rule == _STUDY else test(tools))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rule", [name for name in dir(ValueWidgetTests) if name.startswith("test_")]
)
async def test_a_widget_without_a_defect_passes_each_rule(
    rule: str, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    await _run(rule, None, request, tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("defect", "rule", "message"),
    [
        (_Defect.REPORTS_THE_APP, _SHOWS, "app's change is reported"),
        (_Defect.IGNORES_THE_APP, _SHOWS, "doesn't show the view's value"),
        (_Defect.SENDS_NOTHING, _SHOWS, "isn't sent it"),
        (_Defect.REPORTS_NOTHING, _SHOWS, "isn't reported once"),
        (_Defect.WORKS_WHILE_DISABLED, _DISABLED, "the app's answer"),
        (_Defect.STAYS_DISABLED, _DISABLED, "the view holds another value"),
        (_Defect.REPORTS_WHAT_THE_VIEW_REFUSED, _REFUSED, "the view refuses is reported"),
        (_Defect.REPORTS_BEFORE_THE_CONVERTER, _CONVERTED, "reported isn't the view's"),
        (_Defect.KEEPS_THE_USER_S, _CONVERTED, "doesn't show the view's value"),
        (_Defect.REPORTS_THE_APP, _STUDY, "study's value is reported"),
        (_Defect.IGNORES_THE_APP, _STUDY, "doesn't show the view's value"),
        (_Defect.REPORTS_THE_APP, _OTHER_FIELD, "change of 'limit' is reported"),
        (_Defect.SHOWS_ITS_LIMIT, _OTHER_FIELD, "doesn't show the view's value"),
    ],
)
async def test_a_rule_catches_its_defect(
    defect: _Defect, rule: str, message: str, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    with pytest.raises(AssertionError, match=message):
        await _run(rule, defect, request, tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize("sound", [_SliderOnQt, _SliderOnTextual])
async def test_the_tools_see_a_widget_that_ignores_the_app(
    sound: type[Tools], request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = sound(request)
    by_code = tools.by_code

    def ignoring() -> AbstractAsyncContextManager[None]:
        window: Any = tools.main_view
        monkeypatch.setattr(window.tested.renderer, "refresh_attribute", lambda *_change: None)
        return by_code()

    monkeypatch.setattr(tools, "by_code", ignoring)
    with pytest.raises(AssertionError, match="doesn't show the view's value"):
        await getattr(TestSlider(), _SHOWS)(tools)


def test_an_element_ends_where_a_browser_ends_it() -> None:
    page = '<p id="w"><select><option>A<option>B</select><wbr><b>4</b></p><i>after</i>'
    element = find_element(page, "w")
    assert element is not None
    assert element.text == "AB4"
    assert [part.tag for part in element.descendants] == ["select", "option", "option", "wbr", "b"]


@cui.define_view
class _PinView(cui.InputView):
    text: str = attrs.field(default="", metadata={cui.OMIT: True})


class _PinRules(TestTextField):
    __test__ = False

    @override
    def build(self) -> _PinView:
        return _PinView(text="five")


@pytest.mark.asyncio
async def test_a_rule_without_what_it_needs_is_skipped(
    request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    tools = _FieldOnWeb(request)
    with pytest.raises(pytest.skip.Exception, match="doesn't hold 'text'"):
        await getattr(_PinRules(), _STUDY)(tools, tmp_path)
    with pytest.raises(pytest.skip.Exception, match="names no other field"):
        await getattr(_PinRules(), _OTHER_FIELD)(tools)


class _NoBuild(ValueWidgetTests):
    backends: ClassVar = {"web": _FieldOnWeb}
    field = "text"
    signal = "text_changed"
    code_value = "seven"
    user_value = "ten"


class _SameValue(TestTextField):
    __test__ = False
    code_value = "five"


class _NoSuchField(TestTextField):
    __test__ = False
    also_set: ClassVar = {"placehodler": "Name"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rules", "rule", "error", "message"),
    [
        (_NoBuild, _SHOWS, NotImplementedError, "write `build` in _NoBuild"),
        (_SameValue, _SHOWS, AssertionError, "`build` gives `code_value`"),
        (_NoSuchField, _OTHER_FIELD, AssertionError, "names 'placehodler': not a field"),
    ],
)
async def test_a_mistake_in_the_description_of_a_widget_is_told(
    rules: type[ValueWidgetTests],
    rule: str,
    error: type[Exception],
    message: str,
    request: pytest.FixtureRequest,
) -> None:
    # pytest leaves out an abstract class without a word: its rules would never run
    assert not inspect.isabstract(rules)
    with pytest.raises(error, match=message):
        await getattr(rules(), rule)(_FieldOnWeb(request))


@pytest.mark.asyncio
async def test_a_part_of_a_qt_widget_gets_the_keys_and_the_click_of_a_user(
    request: pytest.FixtureRequest,
) -> None:
    tools = _SliderOnQt(request)
    async with tools.open(cui.LabelView(text="Here")):
        window = tools.widget().window()
        whole = QWidget(window)
        box = QCheckBox("Sound", whole)
        whole.setFocusProxy(box)
        whole.resize(box.sizeHint())
        box.resize(whole.size())
        whole.show()
        await tools.press(whole, Qt.Key.Key_Space)
        assert box.isChecked()
        await tools.click(whole, QPoint(8, box.height() // 2))
        assert not box.isChecked()
    assert not window.isVisible()


class _Player(Container):
    presses = 0

    def on_button_pressed(self) -> None:
        self.presses += 1


@pytest.mark.asyncio
async def test_a_part_of_a_textual_widget_gets_the_click_and_a_covered_one_is_refused(
    request: pytest.FixtureRequest,
) -> None:
    tools = _SliderOnTextual(request)
    async with tools.open(cui.LabelView(text="Here")):
        screen = tools.widget().screen
        whole = _Player(Button("Play"))
        whole.styles.width = whole.styles.height = "auto"
        async with tools.by_code():  # laid out after it
            await screen.mount(whole)
            whole.display = False
        whole.display = True  # no place on the screen yet: the click waits for it
        for _ in range(2):  # the second one waits until the button takes it
            await tools.click(whole)
        assert whole.presses == 2
        cover = Container()
        screen.styles.layers = "default above"
        cover.styles.layer = "above"
        async with tools.by_code():
            await screen.mount(cover)
        with pytest.raises(AssertionError, match="covers"):
            await tools.click(whole)
